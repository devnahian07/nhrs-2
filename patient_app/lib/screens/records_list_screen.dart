import 'package:flutter/material.dart';

import '../models/medical_record.dart';
import '../models/patient.dart';
import '../services/api_service.dart';
import '../services/live_sync.dart';
import '../theme/palette.dart';
import '../widgets/fade_slide_in.dart';
import 'record_detail_screen.dart';
import 'notifications_screen.dart';

class RecordsListScreen extends StatefulWidget {
  const RecordsListScreen({super.key});

  @override
  State<RecordsListScreen> createState() => _RecordsListScreenState();
}

class _RecordsListScreenState extends State<RecordsListScreen> with LiveRefreshMixin<RecordsListScreen> {
  SessionIdentity? _identity;
  List<MedicalRecord> _records = const <MedicalRecord>[];
  bool _loading = true;
  bool _loadedOnce = false;
  String? _error;

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  Future<void> reloadSilently() => _load(silent: true);

  Future<void> _load({bool silent = false}) async {
    if (!silent) {
      setState(() {
        _error = null;
        if (!_loadedOnce) _loading = true;
      });
    }
    try {
      final identity = await apiService.getSessionIdentity();
      final records = await apiService.getRecords();
      if (!mounted) return;
      setState(() {
        _identity = identity;
        _records = records;
        _loading = false;
        _loadedOnce = true;
        _error = null;
      });
    } on ApiException catch (e) {
      if (!mounted || silent) return;
      setState(() {
        _error = e.message;
        _loading = false;
      });
      if (_loadedOnce) _showRefreshError(e.message);
    }
  }

  void _showRefreshError(String message) {
    ScaffoldMessenger.maybeOf(context)?.showSnackBar(SnackBar(content: Text(message)));
  }

  Future<void> _openRecord(MedicalRecord record) async {
    await Navigator.of(context).push<void>(
      MaterialPageRoute<void>(builder: (_) => RecordDetailScreen(recordId: record.id, initialRecord: record)),
    );
  }

  @override
  Widget build(BuildContext context) {
    final identity = _identity;
    return Scaffold(
      appBar: AppBar(
        titleSpacing: 20,
        title: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Text(
              'Records',
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: TextStyle(fontWeight: FontWeight.w500, fontSize: 18, color: Palette.text),
            ),
            AnimatedSwitcher(
              duration: Motion.medium,
              transitionBuilder: fadeScaleTransition,
              child: Text(
                identity?.fullName ?? 'NHRS patient',
                key: ValueKey<String?>(identity?.fullName),
                style: const TextStyle(fontSize: 12, color: Palette.textMuted),
                overflow: TextOverflow.ellipsis,
              ),
            ),
          ],
        ),
        actions: [
          if (identity?.healthId != null)
            Padding(
              padding: const EdgeInsets.only(right: 2),
              child: Tooltip(
                message: identity?.idType ?? 'Health ID',
                child: Container(
                  padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
                  decoration: BoxDecoration(
                    border: Border.all(color: Palette.divider),
                    borderRadius: BorderRadius.circular(6),
                  ),
                  child: Text(
                    identity?.healthId ?? '',
                    style: const TextStyle(
                      color: Palette.textFaint,
                      fontFamily: Palette.mono,
                      fontSize: 12,
                    ),
                  ),
                ),
              ),
            ),
          const NotificationBell(),
          const SizedBox(width: 4),
        ],
      ),
      body: AnimatedSwitcher(
        duration: Motion.medium,
        switchInCurve: Motion.emphasized,
        switchOutCurve: Motion.standard,
        transitionBuilder: fadeScaleTransition,
        child: _buildBody(),
      ),
    );
  }

  Widget _buildBody() {
    if (_loading) {
      return const _RecordsSkeleton(key: ValueKey<String>('loading'));
    }
    if (_error != null && !_loadedOnce) {
      return RefreshIndicator(
        key: const ValueKey<String>('error'),
        onRefresh: _load,
        child: StateMessageView.error(
          title: 'Could not load your records',
          message: _error!,
          onRetry: _load,
        ),
      );
    }
    if (_records.isEmpty) {
      return RefreshIndicator(
        key: const ValueKey<String>('empty'),
        onRefresh: _load,
        child: const StateMessageView(
          icon: Icons.folder_open_rounded,
          title: 'No medical records yet',
          message: 'Prescriptions, lab reports, scans and diagnostic images added by your doctor or a '
              'diagnostic center will appear here. Pull down to refresh.',
        ),
      );
    }
    return RefreshIndicator(
      key: const ValueKey<String>('content'),
      onRefresh: _load,
      child: ListView.separated(
        physics: const AlwaysScrollableScrollPhysics(parent: BouncingScrollPhysics()),
        padding: const EdgeInsets.fromLTRB(16, 16, 16, 24),
        itemCount: _records.length + 1,
        separatorBuilder: (context, index) => const SizedBox(height: 12),
        itemBuilder: (context, index) {
          if (index == 0) return FadeSlideIn(child: _SummaryHeader(records: _records));
          final record = _records[index - 1];
          return FadeSlideIn.staggered(
            key: ValueKey<int>(record.id),
            index: index,
            child: _RecordCard(record: record, onTap: () => _openRecord(record)),
          );
        },
      ),
    );
  }
}

class _SummaryHeader extends StatelessWidget {
  final List<MedicalRecord> records;

  const _SummaryHeader({required this.records});

  @override
  Widget build(BuildContext context) {
    final anchored = records.where((record) => record.isAnchored).length;
    final count = records.length;
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Row(
          children: [
            const Icon(Icons.inventory_2_outlined, size: 20, color: Palette.textFaint),
            const SizedBox(width: 12),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    '$count record${count == 1 ? '' : 's'} on file',
                    style: const TextStyle(fontWeight: FontWeight.w500, fontSize: 16, color: Palette.text),
                  ),
                  const SizedBox(height: 4),
                  Text(
                    '$anchored sealed on the ledger with a SHA-256 fingerprint. Open a record to verify it.',
                    style: const TextStyle(color: Palette.textMuted, fontSize: 13),
                  ),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _RecordCard extends StatefulWidget {
  final MedicalRecord record;
  final VoidCallback onTap;

  const _RecordCard({required this.record, required this.onTap});

  @override
  State<_RecordCard> createState() => _RecordCardState();
}

class _RecordCardState extends State<_RecordCard> {
  bool _pressed = false;

  void _setPressed(bool value) {
    if (_pressed != value && mounted) setState(() => _pressed = value);
  }

  @override
  Widget build(BuildContext context) {
    final record = widget.record;
    final style = RecordTypeStyle.of(record.recordType, label: record.recordTypeLabel);
    final blockIndex = record.blockchainBlockIndex;
    return AnimatedScale(
      scale: _pressed ? 0.985 : 1,
      duration: Motion.short,
      curve: Motion.standard,
      child: Card(
        clipBehavior: Clip.antiAlias,
        child: InkWell(
          onTap: widget.onTap,
          onHighlightChanged: _setPressed,
          child: Padding(
            padding: const EdgeInsets.all(16),
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Hero(
                  tag: 'record-type-${record.id}',
                  child: Container(
                    width: 40,
                    height: 40,
                    decoration: BoxDecoration(color: style.background, borderRadius: BorderRadius.circular(10)),
                    child: Icon(style.icon, size: 20, color: style.foreground),
                  ),
                ),
              const SizedBox(width: 12),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      children: [
                        Flexible(child: _TypeChip(style: style)),
                        const SizedBox(width: 8),
                        Icon(
                          record.isPdf ? Icons.picture_as_pdf_outlined : Icons.image_outlined,
                          size: 18,
                          color: Palette.textFaint,
                        ),
                        if (record.emailSent) ...[
                          const SizedBox(width: 6),
                          const Tooltip(
                            message: 'Delivered to your email',
                            child: Icon(Icons.mark_email_read_outlined, size: 18, color: Palette.textFaint),
                          ),
                        ],
                      ],
                    ),
                    const SizedBox(height: 8),
                    Text(
                      record.description.isEmpty ? 'No description' : record.description,
                      maxLines: 2,
                      overflow: TextOverflow.ellipsis,
                      style: const TextStyle(fontSize: 15, height: 1.35, color: Palette.text),
                    ),
                    const SizedBox(height: 8),
                    Wrap(
                      spacing: 12,
                      runSpacing: 4,
                      crossAxisAlignment: WrapCrossAlignment.center,
                      children: [
                        Row(
                          mainAxisSize: MainAxisSize.min,
                          children: [
                            const Icon(Icons.schedule, size: 14, color: Palette.textFaint),
                            const SizedBox(width: 4),
                            Flexible(
                              child: Text(
                                formatDateTimeLabel(record.uploadedAt),
                                overflow: TextOverflow.ellipsis,
                                style: const TextStyle(color: Palette.textMuted, fontSize: 12),
                              ),
                            ),
                          ],
                        ),
                        Row(
                          mainAxisSize: MainAxisSize.min,
                          children: [
                            Icon(
                              blockIndex == null ? Icons.link_off_rounded : Icons.link_rounded,
                              size: 14,
                              color: blockIndex == null ? Palette.tampered : Palette.verified,
                            ),
                            const SizedBox(width: 4),
                            Flexible(
                              child: Text(
                                blockIndex == null ? 'Not anchored' : 'Block #$blockIndex',
                                overflow: TextOverflow.ellipsis,
                                style: TextStyle(
                                  color: blockIndex == null ? Palette.tampered : Palette.textFaint,
                                  fontSize: 12,
                                  fontFamily: Palette.mono,
                                ),
                              ),
                            ),
                          ],
                        ),
                      ],
                    ),
                  ],
                ),
              ),
                const SizedBox(width: 4),
                const Icon(Icons.chevron_right, color: Palette.textFaint),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

class _TypeChip extends StatelessWidget {
  final RecordTypeStyle style;

  const _TypeChip({required this.style});

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
      decoration: BoxDecoration(color: style.background, borderRadius: BorderRadius.circular(6)),
      child: Text(
        style.label,
        overflow: TextOverflow.ellipsis,
        style: TextStyle(color: style.foreground, fontSize: 12, fontWeight: FontWeight.w500),
      ),
    );
  }
}

class _Bone extends StatelessWidget {
  const _Bone({
    this.width,
    this.height = 14,
    this.radius = 8,
    this.shape = BoxShape.rectangle,
  });

  final double? width;
  final double height;
  final double radius;
  final BoxShape shape;

  @override
  Widget build(BuildContext context) {
    return Container(
      width: width,
      height: height,
      decoration: BoxDecoration(
        shape: shape,
        color: Palette.surfaceMuted,
        borderRadius: shape == BoxShape.rectangle ? BorderRadius.circular(radius) : null,
      ),
    );
  }
}

class _RecordsSkeleton extends StatelessWidget {
  const _RecordsSkeleton({super.key});

  @override
  Widget build(BuildContext context) {
    return ListView(
      physics: const NeverScrollableScrollPhysics(),
      padding: const EdgeInsets.fromLTRB(16, 16, 16, 24),
      children: [
        _summaryBone(),
        const SizedBox(height: 12),
        for (var i = 0; i < 4; i++) ...[
          _cardBone(),
          if (i < 3) const SizedBox(height: 12),
        ],
      ],
    );
  }

  Widget _summaryBone() {
    return const Card(
      child: Padding(
        padding: EdgeInsets.all(16),
        child: Row(
          children: [
            _Bone(width: 20, height: 20, shape: BoxShape.circle),
            SizedBox(width: 12),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  _Bone(width: 150, height: 15),
                  SizedBox(height: 10),
                  _Bone(width: double.infinity, height: 11),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }

  Widget _cardBone() {
    return const Card(
      child: Padding(
        padding: EdgeInsets.all(16),
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            _Bone(width: 40, height: 40, radius: 10),
            SizedBox(width: 12),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  _Bone(width: 96, height: 20, radius: 6),
                  SizedBox(height: 12),
                  _Bone(width: double.infinity, height: 13),
                  SizedBox(height: 8),
                  _Bone(width: 170, height: 13),
                  SizedBox(height: 12),
                  Row(
                    children: [
                      _Bone(width: 92, height: 11),
                      SizedBox(width: 12),
                      _Bone(width: 72, height: 11),
                    ],
                  ),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}
