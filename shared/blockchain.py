"""Single-node, SHA-256 hash-linked ledger used for medical document tamper detection.

Block header hash:  SHA-256(f"{index}{timestamp.isoformat()}{data_hash}{previous_hash}")
Document hash:      SHA-256(raw file bytes)

Every MedicalRecord is anchored by exactly one BlockchainBlock written in the SAME database
transaction, so a record can never exist without its block (or vice versa). The chain tip is
re-read from the database (MAX(index)) on every append, so it survives server restarts.
"""

import hashlib
import threading
from datetime import datetime
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional, Tuple

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from shared.database import patient_upload_dir, resolve_storage_path, to_storage_path, utcnow
from shared.models import BlockchainBlock, MedicalRecord, Patient

ZERO_HASH = "0" * 64
GENESIS_TIME = datetime(2026, 1, 1, 10, 0, 0)

# Serialises chain appends inside one process so two uploads never race for the same block index.
# Across processes the PRIMARY KEY on blockchain_blocks.index rejects a duplicate index instead.
CHAIN_LOCK = threading.RLock()


def compute_block_hash(index: int, timestamp: datetime, data_hash: str, previous_hash: str) -> str:
    raw_string = f"{index}{timestamp.isoformat()}{data_hash}{previous_hash}"
    return hashlib.sha256(raw_string.encode("utf-8")).hexdigest()


def sha256_bytes(file_bytes: bytes) -> str:
    return hashlib.sha256(file_bytes).hexdigest()


def _build_genesis() -> BlockchainBlock:
    return BlockchainBlock(
        index=0,
        timestamp=GENESIS_TIME,
        record_id=None,
        data_hash=ZERO_HASH,
        previous_hash=ZERO_HASH,
        block_hash=compute_block_hash(0, GENESIS_TIME, ZERO_HASH, ZERO_HASH),
    )


def ensure_genesis_block(db: Session, commit: bool = True) -> BlockchainBlock:
    """Return block 0, creating it if missing.

    With commit=False the genesis block joins the caller's open transaction instead of
    committing it, so add_block() never commits a half-finished upload.
    """
    genesis = db.query(BlockchainBlock).filter(BlockchainBlock.index == 0).first()
    if genesis is not None:
        return genesis

    genesis = _build_genesis()
    if not commit:
        db.add(genesis)
        db.flush()
        return genesis

    db.add(genesis)
    try:
        db.commit()
    except IntegrityError:
        # Another process (Flask and FastAPI both call this at startup) created it first.
        db.rollback()
        genesis = db.query(BlockchainBlock).filter(BlockchainBlock.index == 0).one()
    db.refresh(genesis)
    return genesis


def get_chain_tip(db: Session) -> Optional[BlockchainBlock]:
    """The block with the highest index (MAX(index)), or None for an empty chain."""
    return db.query(BlockchainBlock).order_by(BlockchainBlock.index.desc()).first()


def add_block(db: Session, record_id: int, file_bytes: bytes) -> BlockchainBlock:
    """Append a block for record_id and flush it. The caller commits (record + block = one transaction)."""
    data_hash = sha256_bytes(file_bytes)

    # The tip is re-read from the database on every call, so it survives server restarts.
    latest_block = get_chain_tip(db)
    if latest_block is None:
        ensure_genesis_block(db, commit=False)
        latest_block = get_chain_tip(db)

    new_index = latest_block.index + 1
    previous_hash = latest_block.block_hash
    now = utcnow()
    block_hash = compute_block_hash(new_index, now, data_hash, previous_hash)

    block = BlockchainBlock(
        index=new_index,
        timestamp=now,
        record_id=record_id,
        data_hash=data_hash,
        previous_hash=previous_hash,
        block_hash=block_hash,
    )
    db.add(block)
    db.flush()
    return block


def store_record_with_block(
    db: Session,
    *,
    patient: Patient,
    uploaded_by_id: int,
    record_type: str,
    description: str,
    file_bytes: bytes,
    filename: str,
    mime_type: str,
    on_before_commit: Optional[Callable[[MedicalRecord, BlockchainBlock], None]] = None,
) -> Tuple[MedicalRecord, BlockchainBlock]:
    """Write the file to uploads/<HEALTH_ID>/<filename>, then create MedicalRecord + BlockchainBlock
    (and anything ``on_before_commit`` adds, e.g. PrescriptionItem / SurgeryOrder rows or a
    completed DiagnosticOrder) and COMMIT them as ONE transaction.

    On any failure the transaction is rolled back and the written file is deleted, so the
    database, the ledger and the document repository never disagree.
    """
    target = patient_upload_dir(patient.health_id) / filename
    if target.exists():
        raise FileExistsError(f"Refusing to overwrite existing document {target.name}")
    target.write_bytes(file_bytes)
    try:
        with CHAIN_LOCK:
            record = MedicalRecord(
                patient_id=patient.id,
                uploaded_by_id=uploaded_by_id,
                record_type=record_type,
                description=description,
                file_path=to_storage_path(target),
                file_type=mime_type,
                uploaded_at=utcnow(),
            )
            db.add(record)
            db.flush()
            block = add_block(db, record.id, file_bytes)
            if on_before_commit is not None:
                on_before_commit(record, block)
                db.flush()
            db.commit()
    except Exception:
        db.rollback()
        target.unlink(missing_ok=True)
        raise
    return record, block


def _link_status(db: Session, block: BlockchainBlock) -> bool:
    """True when block.previous_hash equals the block_hash of block #(index - 1)."""
    if block.index == 0:
        return block.previous_hash == ZERO_HASH
    previous = db.query(BlockchainBlock).filter(BlockchainBlock.index == block.index - 1).first()
    return previous is not None and previous.block_hash == block.previous_hash


def verify_record(db: Session, record_id: int) -> dict:
    """Re-hash the stored file and the block header and compare them with the ledger.

    Returns: valid, record_id, block_index, stored_data_hash, computed_file_hash, block_hash,
    previous_hash, checked_at, file_intact, block_intact, link_intact (+ error when applicable).
    valid == file_intact and block_intact and link_intact.
    """
    checked_at = utcnow().isoformat()
    record = db.query(MedicalRecord).filter(MedicalRecord.id == record_id).first()
    if record is None:
        return {
            "valid": False,
            "record_id": record_id,
            "checked_at": checked_at,
            "file_intact": False,
            "block_intact": False,
            "link_intact": False,
            "error": "Medical record not found",
        }

    block = record.blockchain_block
    if block is None:
        return {
            "valid": False,
            "record_id": record_id,
            "checked_at": checked_at,
            "file_intact": False,
            "block_intact": False,
            "link_intact": False,
            "error": "Blockchain block not found for this record",
        }

    recomputed_block_hash = compute_block_hash(block.index, block.timestamp, block.data_hash, block.previous_hash)
    block_intact = block.block_hash == recomputed_block_hash
    link_intact = _link_status(db, block)
    base = {
        "record_id": record_id,
        "block_index": block.index,
        "stored_data_hash": block.data_hash,
        "block_hash": block.block_hash,
        "previous_hash": block.previous_hash,
        "checked_at": checked_at,
        "block_intact": block_intact,
        "link_intact": link_intact,
    }

    try:
        file_path = resolve_storage_path(record.file_path)
    except ValueError:
        return {
            **base,
            "valid": False,
            "computed_file_hash": None,
            "file_intact": False,
            "error": "Stored file path is outside the document repository",
        }

    if not file_path.is_file():
        return {
            **base,
            "valid": False,
            "computed_file_hash": None,
            "file_intact": False,
            "error": "Physical document file missing from server storage",
        }

    try:
        file_bytes = file_path.read_bytes()
    except OSError as exc:
        return {
            **base,
            "valid": False,
            "computed_file_hash": None,
            "file_intact": False,
            "error": f"Unable to read document file: {exc.strerror}",
        }

    computed_file_hash = sha256_bytes(file_bytes)
    file_intact = computed_file_hash == block.data_hash
    return {
        **base,
        "valid": file_intact and block_intact and link_intact,
        "computed_file_hash": computed_file_hash,
        "file_intact": file_intact,
    }


def verify_records(db: Session, record_ids: Iterable[int]) -> Dict[int, dict]:
    """verify_record() for several records: {record_id: result}."""
    return {record_id: verify_record(db, record_id) for record_id in record_ids}


def is_chain_valid(db: Session) -> Tuple[bool, List[str]]:
    """Walk the whole chain: genesis must be canonical, every link and header hash must match."""
    blocks = db.query(BlockchainBlock).order_by(BlockchainBlock.index.asc()).all()
    if not blocks:
        return False, ["Blockchain is empty"]

    errors: List[str] = []

    genesis = blocks[0]
    expected_genesis = _build_genesis()
    if genesis.index != 0:
        errors.append(f"First block has index {genesis.index}, expected Genesis block #0")
    if genesis.data_hash != ZERO_HASH or genesis.previous_hash != ZERO_HASH:
        errors.append("Genesis block #0 has non-zero data_hash or previous_hash")
    if genesis.timestamp != GENESIS_TIME:
        errors.append("Genesis block #0 timestamp has been altered")
    if genesis.block_hash != expected_genesis.block_hash or genesis.block_hash != compute_block_hash(
        genesis.index, genesis.timestamp, genesis.data_hash, genesis.previous_hash
    ):
        errors.append("Genesis block #0 hash is invalid")

    for i in range(1, len(blocks)):
        current = blocks[i]
        previous = blocks[i - 1]
        if current.index != previous.index + 1:
            errors.append(f"Index gap: block #{previous.index} is followed by block #{current.index}")
        if current.previous_hash != previous.block_hash:
            errors.append(
                f"Block #{current.index}: previous_hash does not match block_hash of block #{previous.index}"
            )
        recomputed = compute_block_hash(current.index, current.timestamp, current.data_hash, current.previous_hash)
        if current.block_hash != recomputed:
            errors.append(f"Block #{current.index}: stored block_hash does not match recomputed header hash")

    return (len(errors) == 0), errors


def block_link_report(db: Session) -> List[dict]:
    """Per-block status rows for the staff blockchain explorer.

    Each row: block (BlockchainBlock), hash_ok, link_ok, recomputed_hash, is_genesis, record
    (MedicalRecord or None), patient_health_id, record_type_label.
    """
    blocks = db.query(BlockchainBlock).order_by(BlockchainBlock.index.asc()).all()
    report = []
    previous = None
    for block in blocks:
        recomputed = compute_block_hash(block.index, block.timestamp, block.data_hash, block.previous_hash)
        if previous is None:
            link_ok = block.index == 0 and block.previous_hash == ZERO_HASH
        else:
            link_ok = block.previous_hash == previous.block_hash and block.index == previous.index + 1
        hash_ok = block.block_hash == recomputed
        if block.index == 0:
            hash_ok = hash_ok and block.block_hash == _build_genesis().block_hash and block.timestamp == GENESIS_TIME
        record = block.record
        report.append(
            {
                "block": block,
                "hash_ok": hash_ok,
                "link_ok": link_ok,
                "recomputed_hash": recomputed,
                "is_genesis": block.index == 0,
                "record": record,
                "patient_health_id": record.patient.health_id if record is not None and record.patient else None,
                "record_type_label": record.record_type_label if record is not None else "Genesis",
            }
        )
        previous = block
    return report


def chain_summary(db: Session) -> dict:
    """Dashboard metrics: total_blocks, valid, errors, tip_index, tip_hash."""
    valid, errors = is_chain_valid(db)
    tip = get_chain_tip(db)
    total = db.query(BlockchainBlock).count()
    return {
        "total_blocks": total,
        "valid": valid,
        "errors": errors,
        "tip_index": tip.index if tip is not None else None,
        "tip_hash": tip.block_hash if tip is not None else None,
    }


def record_file_bytes(record: MedicalRecord) -> bytes:
    """Read a record's document bytes from the sandboxed repository (raises ValueError/OSError)."""
    path: Path = resolve_storage_path(record.file_path)
    return path.read_bytes()
