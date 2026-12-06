"""Pydantic v2 request/response models for the NHRS patient API.

Response field names match the ``to_dict()`` output of the ORM models in shared/models.py and
shared/symptom_triage.py, so routers can build responses with ``Schema.model_validate(obj.to_dict())``
(or directly from ORM objects via ``from_attributes``).
"""

from datetime import datetime
from typing import List, Optional

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, field_validator, model_validator

from shared.auth_utils import ADULT_AGE, NID_PATTERN, UNIQUE_ID_PREFIX
from shared.models import GENDERS, calculate_age

# --------------------------------------------------------------------------- authentication


class RegisterRequest(BaseModel):
    """Patient self-registration (mobile app).

    Adults (>= 18) must supply national_id. For minors (< 18) national_id is ignored and the
    server issues a Unique ID (UID-<year>-<6 digits>).
    """

    full_name: str = Field(..., min_length=3, max_length=100)
    date_of_birth: str = Field(..., description="YYYY-MM-DD", pattern=r"^\d{4}-\d{2}-\d{2}$")
    gender: str = Field(..., description="Male, Female or Other")
    phone: Optional[str] = Field(default=None, max_length=30)
    email: str = Field(..., min_length=5, max_length=120)
    password: str = Field(..., min_length=8, max_length=256)
    national_id: Optional[str] = Field(default=None, max_length=50)

    @field_validator("full_name", "email", "gender")
    @classmethod
    def _strip_required(cls, value: str) -> str:
        return value.strip()

    @field_validator("phone", "national_id")
    @classmethod
    def _strip_optional(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        value = value.strip()
        return value or None

    @field_validator("gender")
    @classmethod
    def _valid_gender(cls, value: str) -> str:
        for option in GENDERS:
            if option.lower() == value.lower():
                return option
        raise ValueError(f"gender must be one of: {', '.join(GENDERS)}")

    @model_validator(mode="after")
    def _age_based_identity(self) -> "RegisterRequest":
        try:
            age = calculate_age(self.date_of_birth)
        except ValueError as exc:
            raise ValueError("date_of_birth must be a real past date in YYYY-MM-DD format") from exc
        if age >= ADULT_AGE:
            if not self.national_id:
                raise ValueError("national_id is required for patients aged 18 or older")
            if not NID_PATTERN.match(self.national_id):
                raise ValueError("national_id must be 3-50 characters: letters, digits and hyphens only")
            if self.national_id.upper().startswith(f"{UNIQUE_ID_PREFIX}-"):
                raise ValueError("national_id cannot start with 'UID-' (reserved for system-generated Unique IDs)")
        else:
            self.national_id = None  # minors receive a system-generated Unique ID
        return self


class LoginRequest(BaseModel):
    """Login with a National ID or a Unique ID. Accepts {"identifier": ...} or legacy {"national_id": ...}."""

    model_config = ConfigDict(populate_by_name=True)

    identifier: str = Field(
        ...,
        min_length=1,
        max_length=50,
        validation_alias=AliasChoices("identifier", "national_id"),
    )
    password: str = Field(..., min_length=1, max_length=256)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    patient_id: int
    health_id: str
    id_type: str
    national_id: Optional[str] = None
    unique_id: Optional[str] = None
    full_name: str
    is_minor: bool


# --------------------------------------------------------------------------- patient profile & records


class PatientProfileResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    health_id: str
    id_type: str
    national_id: Optional[str] = None
    unique_id: Optional[str] = None
    full_name: str
    date_of_birth: str
    age: int
    is_minor: bool
    gender: str
    phone: Optional[str] = None
    email: Optional[str] = None
    created_at: datetime


class MedicalRecordSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    record_type: str
    record_type_label: str
    description: str
    file_type: str
    uploaded_at: datetime
    uploaded_by_name: str
    blockchain_block_index: Optional[int] = None
    email_sent: bool = False


class PrescriptionItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    record_id: int
    medicine_name: str
    dosage: str
    frequency: str
    duration: str
    instructions: Optional[str] = None
    is_dispensed: bool
    dispensed_at: Optional[datetime] = None
    dispensed_by_name: Optional[str] = None
    doctor_name: Optional[str] = None
    prescribed_at: Optional[datetime] = None
    created_at: datetime


class SurgeryOrderResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    procedure_name: str
    urgency: str
    urgency_label: str
    notes: Optional[str] = None
    scheduled_date: Optional[str] = None
    status: str
    status_label: str
    doctor_name: Optional[str] = None
    doctor_specialty: Optional[str] = None
    record_id: Optional[int] = None
    created_at: datetime


class MedicalRecordDetail(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    patient_id: int
    record_type: str
    record_type_label: str
    description: str
    file_type: str
    file_url: str
    uploaded_at: datetime
    uploaded_by_name: str
    blockchain_block_index: Optional[int] = None
    email_sent: bool = False
    email_sent_at: Optional[datetime] = None
    email_recipient: Optional[str] = None
    linked_test_names: List[str] = Field(default_factory=list)
    prescription_items: List[PrescriptionItemResponse] = Field(default_factory=list)
    surgery_orders: List[SurgeryOrderResponse] = Field(default_factory=list)


class IntegrityVerificationResponse(BaseModel):
    valid: bool
    record_id: int
    block_index: Optional[int] = None
    stored_data_hash: Optional[str] = None
    computed_file_hash: Optional[str] = None
    block_hash: Optional[str] = None
    previous_hash: Optional[str] = None
    checked_at: str
    file_intact: Optional[bool] = None
    block_intact: Optional[bool] = None
    link_intact: Optional[bool] = None
    message: str


# --------------------------------------------------------------------------- symptom triage & directory


class SymptomSubmissionRequest(BaseModel):
    symptoms: str = Field(..., min_length=3, max_length=2000)
    center_id: Optional[int] = None

    @field_validator("symptoms")
    @classmethod
    def _strip_symptoms(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 3:
            raise ValueError("Please describe your symptoms in at least 3 characters")
        return value


class SpecialtySuggestion(BaseModel):
    specialty: str
    score: int
    matched_keywords: List[str] = Field(default_factory=list)
    reason: str


class DoctorChamberInfo(BaseModel):
    id: Optional[int] = None
    day_of_week: str
    start_time: str
    end_time: str
    room_or_floor: Optional[str] = None
    center_id: int
    center_name: Optional[str] = None
    center_type: Optional[str] = None
    center_address: Optional[str] = None
    center_phone: Optional[str] = None


class DoctorSuggestion(BaseModel):
    id: int
    full_name: str
    specialty: Optional[str] = None
    bmdc_number: Optional[str] = None
    qualification: Optional[str] = None
    center_id: Optional[int] = None
    center_name: Optional[str] = None
    center_type: Optional[str] = None
    center_address: Optional[str] = None
    center_phone: Optional[str] = None
    chambers: List[DoctorChamberInfo] = Field(default_factory=list)


class AppointmentResponse(BaseModel):
    id: int
    symptoms: str
    suggested_specialties: List[str] = Field(default_factory=list)
    status: str
    status_label: str
    center_id: Optional[int] = None
    center_name: Optional[str] = None
    doctor_id: Optional[int] = None
    doctor_name: Optional[str] = None
    doctor_specialty: Optional[str] = None
    created_at: datetime
    assigned_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None


class SymptomTriageResponse(BaseModel):
    appointment: AppointmentResponse
    suggested_specialties: List[SpecialtySuggestion]
    doctors: List[DoctorSuggestion]
    fallback_used: bool = False
    emergency: bool = False
    red_flags: List[str] = Field(default_factory=list)
    emergency_message: Optional[str] = None
    message: str


class MedicalCenterResponse(BaseModel):
    id: int
    name: str
    center_type: str
    center_type_label: str
    address: str
    phone: Optional[str] = None
    email: Optional[str] = None


class DiagnosticOrderResponse(BaseModel):
    id: int
    test_name: str
    instructions: Optional[str] = None
    status: str
    status_label: str
    doctor_name: Optional[str] = None
    doctor_specialty: Optional[str] = None
    appointment_id: Optional[int] = None
    result_record_id: Optional[int] = None
    created_at: datetime
    completed_at: Optional[datetime] = None


# --------------------------------------------------------------------------- pharmacy bills & live updates


class PharmacyBillItemResponse(BaseModel):
    id: int
    product_id: Optional[int] = None
    product_name: str
    category: str
    category_label: str
    unit: str
    unit_price: str
    quantity: int
    line_total: str
    prescription_item_id: Optional[int] = None
    prescribed_medicine: Optional[str] = None
    prescription_record_id: Optional[int] = None


class PharmacyBillResponse(BaseModel):
    """A pharmacy sale: amounts are decimal Taka strings ("123.50"); *_paisa are the exact integers."""

    id: int
    bill_number: Optional[str] = None
    pharmacy_id: int
    pharmacy_name: Optional[str] = None
    pharmacy_address: Optional[str] = None
    pharmacy_phone: Optional[str] = None
    pharmacist_name: Optional[str] = None
    subtotal: str
    discount: str
    total: str
    subtotal_paisa: int
    discount_paisa: int
    total_paisa: int
    status: str
    status_label: str
    payment_method: Optional[str] = None
    payment_method_label: Optional[str] = None
    note: Optional[str] = None
    created_at: datetime
    paid_at: Optional[datetime] = None
    items: List[PharmacyBillItemResponse]


class LiveStampResponse(BaseModel):
    """Changes whenever anything visible to the signed-in patient changes (poll it, then refetch)."""

    stamp: str


# --------------------------------------------------------------------------- doctor choice & notifications


class BookDoctorRequest(BaseModel):
    """The doctor the patient wants to see (any approved doctor from /api/doctors)."""

    doctor_id: int = Field(..., ge=1)


class NotificationResponse(BaseModel):
    id: int
    kind: str
    kind_label: str
    title: str
    body: Optional[str] = None
    target: Optional[str] = Field(
        default=None,
        description='Where the update lives in the app: "appointments", "orders", "records/<id>" or "bills/<id>".',
    )
    created_at: Optional[datetime] = None
    read: bool = False
    read_at: Optional[datetime] = None


class NotificationFeedResponse(BaseModel):
    unread_count: int
    notifications: List[NotificationResponse] = Field(default_factory=list)


class MarkNotificationsReadRequest(BaseModel):
    """ids to mark as read; omit (or send null) to mark every notification as read."""

    ids: Optional[List[int]] = Field(default=None, max_length=500)


class MarkNotificationsReadResponse(BaseModel):
    updated: int
    unread_count: int
