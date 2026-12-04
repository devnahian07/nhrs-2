import 'dart:ui' as ui;

import 'package:flutter/material.dart';
import 'package:intl/intl.dart';
import 'package:url_launcher/url_launcher.dart';

import '../models/medical_record.dart';
import '../services/api_service.dart';
import '../services/live_sync.dart';
import '../theme/palette.dart';
import '../widgets/fade_slide_in.dart';

/// Full view of one medical record: metadata, linked diagnostic tests, prescribed medicines,
/// recommended surgeries, the document itself and on-demand blockchain verification.
class RecordDetailScreen extends StatefulWidget {
  final int recordId;

  /// Optional summary from the records list, shown while the full detail loads.
  final MedicalRecord? initialRecord;

  const RecordDetailScreen({super.key, required this.recordId, this.initialRecord});

  @override
  State<RecordDetailScreen> createState() => _RecordDetailScreenState();
}

class _RecordDetailScreenState extends State<RecordDetailScreen> with LiveRefreshMixin<RecordDetailScreen> {
  MedicalRecord? _record;
  String? _token;
  String? _error;
  bool _loading = true;

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  Future<void> reloadSilently() async {
    // Skip while a visible load is running or before the first load succeeded.
    if (_loading || _record == null) return;
    await _load(silent: true);
  }

  /// Loads the record. A [silent] reload (live update) keeps the current detail on screen and
  /// ignores errors.
  Future<void> _load({bool silent = false}) async {
    if (!silent) {
      setState(() {
        _loading = true;
        _error = null;
      });
    }
    try {
      final record = await apiService.getRecordDetail(widget.recordId);
      final token = await apiService.getToken();
      if (!mounted) return;
      setState(() {
        _record = record;
        _token = token;
        _loading = false;
        _error = null;
      });
    } on ApiException catch (e) {
      if (!mounted || silent) return;
      setState(() {
        _error = e.isNotFound ? 'This record was not found or does not belong to your account.' : e.message;
        _loading = false;
      });
    }
  }

  Future<void> _openExternally() async {
    final record = _record;
    final token = _token;
    if (record == null || token == null) return;
    final messenger = ScaffoldMessenger.of(context);
    final uri = Uri.parse(apiService.getFileDownloadUrl(record.id, token));
    bool opened;
    try {
      opened = await launchUrl(uri, mode: LaunchMode.externalApplication);
    } on Exception {
      opened = false;
    }
    if (!opened) {
      messenger.showSnackBar(
        SnackBar(
          content: Text(
            record.isPdf
                ? 'No application is available to open this PDF.'
                : 'No application is available to open this file.',
          ),
        ),
      );
    }
  }

  void _openImageViewer() {
    final record = _record;
    final token = _token;
    if (record == null || token == null) return;
    Navigator.of(context).push<void>(
      MaterialPageRoute<void>(
        fullscreenDialog: true,
        builder: (_) => _ImageViewerScreen(
          title: record.recordTypeLabel,
          url: apiService.getFileUrl(record.id),
          headers: apiService.authorizationHeaders(token),
        ),
      ),
    );
  }

  void _verify() {
    final record = _record;
    if (record == null) return;
    showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      useSafeArea: true,
      sheetAnimationStyle: const AnimationStyle(
        duration: Duration(milliseconds: 420),
        reverseDuration: Duration(milliseconds: 280),
      ),
      builder: (_) => _VerificationSheet(recordId: record.id),
    );
  }

  @override
  Widget build(BuildContext context) {
    final title = _record?.recordTypeLabel ?? widget.initialRecord?.recordTypeLabel ?? 'Medical Record';
    return Scaffold(
      appBar: AppBar(
        title: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              title,
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 18, color: Palette.text),
            ),
            Text(
              'Record #${widget.recordId}',
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: const TextStyle(fontSize: 12, color: Palette.textMuted, fontWeight: FontWeight.w500),
            ),
          ],
        ),
        actions: [
          IconButton(
            tooltip: 'Reload',
            onPressed: _loading ? null : _load,
            icon: const Icon(Icons.refresh),
          ),
        ],
      ),
      body: AnimatedSwitcher(
        duration: Motion.medium,
        switchInCurve: Motion.emphasized,
        transitionBuilder: fadeScaleTransition,
        child: _buildBody(),
      ),
    );
  }

  Widget _buildBody() {
    if (_loading && _record == null) {
      return const _DetailSkeleton(key: ValueKey<String>('loading'));
    }
    if (_error != null && _record == null) {
      return StateMessageView.error(
        key: const ValueKey<String>('error'),
        title: 'Could not load this record',
        message: _error!,
        onRetry: _load,
      );
    }

    final record = _record!;
    final children = <Widget>[
      _MetadataCard(record: record),
      if (record.linkedTestNames.isNotEmpty) ...[
        const SizedBox(height: 16),
        _LinkedTestsCard(testNames: record.linkedTestNames),
      ],
      if (record.prescriptionItems.isNotEmpty) ...[
        const SizedBox(height: 12),
        const SectionHeader(
          title: 'Prescribed Medicines',
          subtitle: 'Structured medicines on this digitally signed prescription',
          icon: Icons.medication_outlined,
        ),
        for (final item in record.prescriptionItems)
          Padding(padding: const EdgeInsets.only(bottom: 10), child: _MedicineTile(item: item)),
      ],
      if (record.surgeryOrders.isNotEmpty) ...[
        const SizedBox(height: 12),
        const SectionHeader(
          title: 'Recommended Surgeries',
          subtitle: 'Procedures recommended on this prescription',
          icon: Icons.healing_outlined,
        ),
        for (final surgery in record.surgeryOrders)
          Padding(padding: const EdgeInsets.only(bottom: 10), child: _SurgeryTile(surgery: surgery)),
      ],
      const SizedBox(height: 12),
      const SectionHeader(title: 'Document', icon: Icons.description_outlined),
      _buildPreview(record),
      const SizedBox(height: 24),
      _PressableScale(
        child: FilledButton.icon(
          key: const Key('verify-record'),
          onPressed: _verify,
          style: FilledButton.styleFrom(minimumSize: const Size.fromHeight(58)),
          icon: const Icon(Icons.shield_outlined, size: 24),
          label: const Text('Verify Document Integrity on Blockchain', textAlign: TextAlign.center),
        ),
      ),
      const SizedBox(height: 10),
      const Text(
        'The server re-computes the SHA-256 fingerprint of the stored file and compares it with the hash '
        'sealed in the blockchain block, then checks the block hash and its link to the previous block.',
        textAlign: TextAlign.center,
        style: TextStyle(color: Palette.textMuted, fontSize: 12),
      ),
    ];

    return RefreshIndicator(
      key: const ValueKey<String>('content'),
      onRefresh: _load,
      child: ListView.builder(
        physics: const AlwaysScrollableScrollPhysics(parent: BouncingScrollPhysics()),
        padding: const EdgeInsets.fromLTRB(16, 16, 16, 32),
        itemCount: children.length,
        itemBuilder: (context, index) => FadeSlideIn.staggered(index: index, child: children[index]),
      ),
    );
  }

  Widget _buildPreview(MedicalRecord record) {
    final token = _token;
    if (token == null) {
      return const InlineStateCard(icon: Icons.lock_outline, message: 'Sign in again to view this document.');
    }

    if (record.isImage) {
      return Card(
        clipBehavior: Clip.antiAlias,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            InkWell(
              onTap: _openImageViewer,
              child: Container(
                color: Palette.surfaceMuted,
                constraints: const BoxConstraints(minHeight: 220, maxHeight: 420),
                child: Image.network(
                  apiService.getFileUrl(record.id),
                  headers: apiService.authorizationHeaders(token),
                  fit: BoxFit.contain,
                  frameBuilder: (context, child, frame, wasSynchronouslyLoaded) {
                    if (wasSynchronouslyLoaded) return child;
                    return AnimatedOpacity(
                      opacity: frame == null ? 0 : 1,
                      duration: Motion.long,
                      curve: Motion.emphasized,
                      child: child,
                    );
                  },
                  loadingBuilder: (context, child, progress) {
                    if (progress == null) return child;
                    final expected = progress.expectedTotalBytes;
                    return SizedBox(
                      height: 240,
                      child: Center(
                        child: CircularProgressIndicator(
                          value: expected != null && expected > 0 ? progress.cumulativeBytesLoaded / expected : null,
                        ),
                      ),
                    );
                  },
                  errorBuilder: (context, error, stackTrace) => const SizedBox(
                    height: 220,
                    child: Center(
                      child: Column(
                        mainAxisSize: MainAxisSize.min,
                        children: [
                          Icon(Icons.broken_image_outlined, size: 44, color: Palette.textFaint),
                          SizedBox(height: 8),
                          Text('Unable to load image', style: TextStyle(color: Palette.textMuted)),
                        ],
                      ),
                    ),
                  ),
                ),
              ),
            ),
            Padding(
              padding: const EdgeInsets.fromLTRB(12, 8, 12, 8),
              child: Row(
                children: [
                  const Icon(Icons.touch_app_outlined, size: 16, color: Palette.textFaint),
                  const SizedBox(width: 6),
                  const Expanded(
                    child: Text('Tap the image to zoom', style: TextStyle(color: Palette.textMuted, fontSize: 12.5)),
                  ),
                  TextButton.icon(
                    onPressed: _openExternally,
                    icon: const Icon(Icons.open_in_new, size: 18),
                    label: const Text('Open original'),
                  ),
                ],
              ),
            ),
          ],
        ),
      );
    }

    if (record.isPdf) {
      return Card(
        child: Padding(
          padding: const EdgeInsets.all(20),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Center(
                child: Container(
                  width: 64,
                  height: 64,
                  decoration: const BoxDecoration(color: Palette.ice, shape: BoxShape.circle),
                  child: const Icon(Icons.picture_as_pdf_outlined, size: 32, color: Palette.blue),
                ),
              ),
              const SizedBox(height: 12),
              const Text(
                'PDF medical document',
                textAlign: TextAlign.center,
                style: TextStyle(fontWeight: FontWeight.w600, color: Palette.text),
              ),
              const SizedBox(height: 4),
              const Text(
                'Opens in your PDF viewer or browser.',
                textAlign: TextAlign.center,
                style: TextStyle(color: Palette.textMuted, fontSize: 12.5),
              ),
              const SizedBox(height: 16),
              OutlinedButton.icon(
                key: const Key('open-pdf'),
                onPressed: _openExternally,
                icon: const Icon(Icons.open_in_new),
                label: const Text('Open PDF'),
              ),
            ],
          ),
        ),
      );
    }

    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Row(
          children: [
            const Icon(Icons.insert_drive_file_outlined, color: Palette.textFaint),
            const SizedBox(width: 12),
            Expanded(
              child: Text(
                'Preview is not available for ${record.fileType}.',
                style: const TextStyle(color: Palette.textMuted),
              ),
            ),
            TextButton(onPressed: _openExternally, child: const Text('Open')),
          ],
        ),
      ),
    );
  }
}

// ---------------------------------------------------------------------------------------------
// Detail cards
// ---------------------------------------------------------------------------------------------

class _MetadataCard extends StatelessWidget {
  final MedicalRecord record;

  const _MetadataCard({required this.record});

  @override
  Widget build(BuildContext context) {
    final style = RecordTypeStyle.of(record.recordType, label: record.recordTypeLabel);
    final uploadedAt = record.uploadedAt;
    final blockIndex = record.blockchainBlockIndex;
    final String emailStatus;
    if (record.emailSent) {
      final recipient = record.emailRecipient;
      final sentAt = record.emailSentAt;
      emailStatus = [
        'Delivered',
        if (recipient != null) 'to $recipient',
        if (sentAt != null) 'on ${formatDateTimeLabel(sentAt)}',
      ].join(' ');
    } else {
      emailStatus = 'Not emailed';
    }

    return Card(
      child: Padding(
        padding: const EdgeInsets.all(18),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Hero(
                  tag: 'record-type-${record.id}',
                  child: Container(
                    width: 40,
                    height: 40,
                    decoration: BoxDecoration(color: style.background, borderRadius: BorderRadius.circular(12)),
                    child: Icon(style.icon, color: style.foreground, size: 22),
                  ),
                ),
                const SizedBox(width: 12),
                Expanded(
                  child: Text(
                    style.label,
                    style: const TextStyle(color: Palette.text, fontWeight: FontWeight.w700, fontSize: 16),
                  ),
                ),
                StatusBadge(
                  label: blockIndex == null ? 'Not anchored' : 'Block #$blockIndex',
                  tone: blockIndex == null
                      ? StatusTone.danger
                      : const StatusTone(Palette.surfaceMuted, Palette.navy, Icons.link_rounded),
                ),
              ],
            ),
            const SizedBox(height: 16),
            Text(
              record.description.isEmpty ? 'No description' : record.description,
              style: const TextStyle(fontSize: 16.5, height: 1.45, color: Palette.text),
            ),
            const Padding(padding: EdgeInsets.symmetric(vertical: 14), child: Divider()),
            DetailRow(
              icon: Icons.event_outlined,
              label: 'Date',
              value: uploadedAt == null ? '-' : DateFormat('EEEE, d MMMM yyyy, h:mm a').format(uploadedAt),
            ),
            DetailRow(icon: Icons.person_outline, label: 'Issued by', value: record.uploadedByName),
            DetailRow(icon: Icons.insert_drive_file_outlined, label: 'File', value: record.fileKindLabel),
            DetailRow(
              icon: record.emailSent ? Icons.mark_email_read_outlined : Icons.mail_outline,
              label: 'Email',
              value: emailStatus,
            ),
          ],
        ),
      ),
    );
  }
}

class _LinkedTestsCard extends StatelessWidget {
  final List<String> testNames;

  const _LinkedTestsCard({required this.testNames});

  @override
  Widget build(BuildContext context) {
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Row(
              children: [
                Icon(Icons.biotech_outlined, color: Palette.blue, size: 20),
                SizedBox(width: 8),
                Expanded(
                  child: Text(
                    'Result for ordered diagnostic tests',
                    style: TextStyle(fontWeight: FontWeight.w700, color: Palette.text),
                  ),
                ),
              ],
            ),
            const SizedBox(height: 10),
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: [
                for (final name in testNames)
                  Chip(
                    avatar: const Icon(Icons.science_outlined, size: 16, color: Palette.blue),
                    label: Text(name),
                  ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}

class _MedicineTile extends StatelessWidget {
  final PrescriptionItemModel item;

  const _MedicineTile({required this.item});

  @override
  Widget build(BuildContext context) {
    final instructions = item.instructions;
    final dispensedAt = item.dispensedAt;
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(14),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                const Icon(Icons.medication_outlined, color: Palette.blue),
                const SizedBox(width: 10),
                Expanded(
                  child: Text(
                    item.medicineName,
                    style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 15, color: Palette.text),
                  ),
                ),
                StatusBadge(
                  label: item.isDispensed ? 'Dispensed' : 'Not dispensed',
                  tone: StatusTone.dispensed(item.isDispensed),
                ),
              ],
            ),
            const SizedBox(height: 8),
            Text(
              [item.dosage, item.frequency, item.duration].where((part) => part.trim().isNotEmpty).join('  •  '),
              style: const TextStyle(color: Palette.textMuted, fontSize: 13.5),
            ),
            if (instructions != null) ...[
              const SizedBox(height: 6),
              Text(instructions, style: const TextStyle(color: Palette.text, fontSize: 13.5, height: 1.35)),
            ],
            if (item.isDispensed) ...[
              const SizedBox(height: 6),
              Text(
                [
                  'Dispensed',
                  if (item.dispensedByName != null) 'by ${item.dispensedByName}',
                  if (dispensedAt != null) 'on ${formatDateTimeLabel(dispensedAt)}',
                ].join(' '),
                style: const TextStyle(color: Palette.verified, fontSize: 12.5),
              ),
            ],
          ],
        ),
      ),
    );
  }
}

class _SurgeryTile extends StatelessWidget {
  final SurgeryOrderModel surgery;

  const _SurgeryTile({required this.surgery});

  @override
  Widget build(BuildContext context) {
    final notes = surgery.notes;
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(14),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              surgery.procedureName,
              style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 15, color: Palette.text),
            ),
            const SizedBox(height: 8),
            Wrap(
              spacing: 8,
              runSpacing: 6,
              children: [
                StatusBadge(label: surgery.urgencyLabel, tone: StatusTone.surgeryUrgency(surgery.urgency)),
                StatusBadge(label: surgery.statusLabel, tone: StatusTone.surgeryStatus(surgery.status)),
              ],
            ),
            const SizedBox(height: 8),
            DetailRow(
              icon: Icons.calendar_month_outlined,
              label: 'Scheduled',
              value: surgery.isScheduled ? formatCalendarDate(surgery.scheduledDate) : 'Not yet scheduled',
            ),
            if (notes != null) DetailRow(icon: Icons.notes_rounded, label: 'Notes', value: notes),
          ],
        ),
      ),
    );
  }
}

// ---------------------------------------------------------------------------------------------
// Full-screen image viewer
// ---------------------------------------------------------------------------------------------

class _ImageViewerScreen extends StatelessWidget {
  final String title;
  final String url;
  final Map<String, String> headers;

  const _ImageViewerScreen({required this.title, required this.url, required this.headers});

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: Colors.black,
      appBar: AppBar(
        backgroundColor: Colors.black,
        foregroundColor: Colors.white,
        title: Text(title, style: const TextStyle(color: Colors.white)),
      ),
      body: InteractiveViewer(
        minScale: 1,
        maxScale: 5,
        child: Center(
          child: Image.network(
            url,
            headers: headers,
            fit: BoxFit.contain,
            loadingBuilder: (context, child, progress) =>
                progress == null ? child : const Center(child: CircularProgressIndicator(color: Colors.white)),
            errorBuilder: (context, error, stackTrace) => const Text(
              'Unable to load image',
              style: TextStyle(color: Colors.white70),
            ),
          ),
        ),
      ),
    );
  }
}

// ---------------------------------------------------------------------------------------------
// Blockchain verification bottom sheet
// ---------------------------------------------------------------------------------------------

class _VerificationSheet extends StatefulWidget {
  final int recordId;

  const _VerificationSheet({required this.recordId});

  @override
  State<_VerificationSheet> createState() => _VerificationSheetState();
}

class _VerificationSheetState extends State<_VerificationSheet> with SingleTickerProviderStateMixin {
  late final AnimationController _pulse;
  late final Animation<double> _pulseCurve;
  IntegrityResult? _result;
  String? _error;

  @override
  void initState() {
    super.initState();
    _pulse = AnimationController(vsync: this, duration: const Duration(milliseconds: 1600));
    _pulseCurve = CurvedAnimation(parent: _pulse, curve: Curves.easeInOutSine);
    _run();
  }

  @override
  void dispose() {
    _pulse.dispose();
    super.dispose();
  }

  Future<void> _run() async {
    if (_result != null || _error != null) {
      setState(() {
        _result = null;
        _error = null;
      });
    }
    _pulse.stop();
    try {
      final result = await apiService.verifyRecordIntegrity(widget.recordId);
      if (!mounted) return;
      if (!result.valid) _pulse.repeat(reverse: true);
      setState(() => _result = result);
    } on ApiException catch (e) {
      if (mounted) setState(() => _error = e.message);
    }
  }

  String _formatCheckedAt(IntegrityResult result) {
    final checkedAt = result.checkedAt;
    if (checkedAt != null) return DateFormat('d MMM yyyy, h:mm:ss a').format(checkedAt);
    return result.checkedAtRaw ?? '-';
  }

  @override
  Widget build(BuildContext context) {
    final Widget content;
    final result = _result;
    if (_error != null) {
      content = _buildError(_error!);
    } else if (result == null) {
      content = _buildLoading();
    } else {
      content = result.valid ? _buildValid(result) : _buildTampered(result);
    }

    return ConstrainedBox(
      constraints: BoxConstraints(maxHeight: MediaQuery.sizeOf(context).height * 0.9),
      child: SingleChildScrollView(
        padding: const EdgeInsets.fromLTRB(20, 0, 20, 24),
        child: AnimatedSize(
          duration: Motion.long,
          curve: Motion.emphasized,
          alignment: Alignment.topCenter,
          child: AnimatedSwitcher(
            duration: Motion.medium,
            switchInCurve: Motion.emphasized,
            switchOutCurve: Motion.standard,
            transitionBuilder: fadeScaleTransition,
            layoutBuilder: (current, previous) => Stack(
              alignment: Alignment.topCenter,
              children: [...previous, if (current != null) current],
            ),
            child: content,
          ),
        ),
      ),
    );
  }

  Widget _buildLoading() {
    return const SizedBox(
      key: ValueKey<String>('loading'),
      height: 220,
      child: Column(
        mainAxisAlignment: MainAxisAlignment.center,
        children: [
          CircularProgressIndicator(),
          SizedBox(height: 16),
          Text(
            'Re-hashing the document and checking the blockchain ledger...',
            textAlign: TextAlign.center,
            style: TextStyle(color: Palette.textMuted),
          ),
        ],
      ),
    );
  }

  Widget _buildError(String message) {
    return Padding(
      key: const ValueKey<String>('error'),
      padding: const EdgeInsets.symmetric(vertical: 24),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          const Icon(Icons.cloud_off_rounded, size: 44, color: Palette.textFaint),
          const SizedBox(height: 12),
          const Text(
            'Verification could not be completed',
            textAlign: TextAlign.center,
            style: TextStyle(fontWeight: FontWeight.w700, fontSize: 16, color: Palette.text),
          ),
          const SizedBox(height: 6),
          Text(message, textAlign: TextAlign.center, style: const TextStyle(color: Palette.textMuted)),
          const SizedBox(height: 18),
          FilledButton.icon(
            onPressed: _run,
            style: FilledButton.styleFrom(minimumSize: const Size(160, 48)),
            icon: const Icon(Icons.refresh),
            label: const Text('Try again'),
          ),
        ],
      ),
    );
  }

  Widget _statusIcon({required IconData icon, required Color color, required Color background}) {
    return TweenAnimationBuilder<double>(
      tween: Tween<double>(begin: 0.6, end: 1),
      duration: const Duration(milliseconds: 520),
      curve: Curves.easeOutBack,
      builder: (context, scale, child) => Transform.scale(scale: scale, child: child),
      child: Container(
        width: 88,
        height: 88,
        decoration: BoxDecoration(shape: BoxShape.circle, color: background),
        child: Icon(icon, size: 48, color: color),
      ),
    );
  }

  Widget _checks(IntegrityResult result) {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 6),
      decoration: BoxDecoration(
        color: Palette.background,
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: Palette.divider),
      ),
      child: Column(
        children: [
          _CheckRow(label: 'File fingerprint matches the ledger', passed: result.fileIntact),
          _CheckRow(label: 'Block header hash is intact', passed: result.blockIntact),
          _CheckRow(label: 'Link to the previous block is intact', passed: result.linkIntact),
        ],
      ),
    );
  }

  List<Widget> _hashTiles(IntegrityResult result, {required bool highlightMismatch}) {
    final blockIndex = result.blockIndex;
    return [
      _HashTile(label: 'Block Index', value: blockIndex == null ? '-' : '#$blockIndex'),
      _HashTile(label: 'Stored SHA-256 (sealed in the block)', value: result.storedDataHash ?? '-'),
      _HashTile(
        label: 'Computed SHA-256 (current file)',
        value: result.computedFileHash ?? 'File unavailable',
        highlight: highlightMismatch && (result.fileHashMismatch || result.computedFileHash == null),
      ),
      _HashTile(label: 'Block Hash', value: result.blockHash ?? '-'),
      _HashTile(label: 'Previous Block Hash', value: result.previousHash ?? '-'),
      _HashTile(label: 'Checked At', value: _formatCheckedAt(result), monospace: false),
    ];
  }

  Widget _buildValid(IntegrityResult result) {
    return Column(
      key: const ValueKey<String>('valid'),
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Center(
          child: _statusIcon(
            icon: Icons.verified_user_rounded,
            color: Palette.verified,
            background: Palette.verifiedContainer,
          ),
        ),
        const SizedBox(height: 16),
        const Text(
          'VERIFIED',
          textAlign: TextAlign.center,
          style: TextStyle(color: Palette.verified, fontSize: 24, fontWeight: FontWeight.w800, letterSpacing: 1.5),
        ),
        const SizedBox(height: 4),
        const Text(
          'This document is 100% authentic',
          textAlign: TextAlign.center,
          style: TextStyle(color: Palette.verified, fontWeight: FontWeight.w600),
        ),
        const SizedBox(height: 8),
        Text(result.message, textAlign: TextAlign.center, style: const TextStyle(color: Palette.textMuted)),
        const SizedBox(height: 18),
        _checks(result),
        const SizedBox(height: 12),
        ..._hashTiles(result, highlightMismatch: false),
        const SizedBox(height: 4),
        OutlinedButton(onPressed: () => Navigator.of(context).maybePop(), child: const Text('Close')),
      ],
    );
  }

  Widget _buildTampered(IntegrityResult result) {
    return Column(
      key: const ValueKey<String>('tampered'),
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Center(
          child: AnimatedBuilder(
            animation: _pulseCurve,
            builder: (context, child) {
              final t = _pulseCurve.value;
              return DecoratedBox(
                decoration: BoxDecoration(
                  shape: BoxShape.circle,
                  boxShadow: [
                    BoxShadow(
                      color: Palette.tampered.withValues(alpha: 0.10 + 0.18 * t),
                      blurRadius: 10 + 18 * t,
                      spreadRadius: 1 + 7 * t,
                    ),
                  ],
                ),
                child: child,
              );
            },
            child: _statusIcon(
              icon: Icons.gpp_bad_rounded,
              color: Palette.tampered,
              background: Palette.tamperedContainer,
            ),
          ),
        ),
        const SizedBox(height: 16),
        const Text(
          'TAMPERED',
          textAlign: TextAlign.center,
          style: TextStyle(color: Palette.tampered, fontSize: 24, fontWeight: FontWeight.w800, letterSpacing: 1.5),
        ),
        const SizedBox(height: 4),
        const Text(
          'Warning: tampering detected',
          textAlign: TextAlign.center,
          style: TextStyle(color: Palette.tampered, fontWeight: FontWeight.w600),
        ),
        const SizedBox(height: 8),
        Text(result.message, textAlign: TextAlign.center, style: const TextStyle(color: Palette.tampered)),
        const SizedBox(height: 18),
        _checks(result),
        const SizedBox(height: 12),
        ..._hashTiles(result, highlightMismatch: true),
        const SizedBox(height: 4),
        const MessageBanner(
          tone: BannerTone.error,
          icon: Icons.report_gmailerrorred_outlined,
          message: 'Do not rely on this document. Contact your healthcare provider and report this record.',
        ),
        const SizedBox(height: 12),
        OutlinedButton(onPressed: () => Navigator.of(context).maybePop(), child: const Text('Close')),
      ],
    );
  }
}

class _CheckRow extends StatelessWidget {
  final String label;
  final bool? passed;

  const _CheckRow({required this.label, required this.passed});

  @override
  Widget build(BuildContext context) {
    final state = passed;
    final IconData icon;
    final Color color;
    if (state == null) {
      icon = Icons.remove_circle_outline;
      color = Palette.textFaint;
    } else if (state) {
      icon = Icons.check_circle_rounded;
      color = Palette.verified;
    } else {
      icon = Icons.cancel_rounded;
      color = Palette.tampered;
    }
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 5),
      child: Row(
        children: [
          Icon(icon, size: 20, color: color),
          const SizedBox(width: 10),
          Expanded(child: Text(label, style: const TextStyle(color: Palette.text, fontSize: 13.5))),
          Text(
            state == null ? 'N/A' : (state ? 'PASS' : 'FAIL'),
            style: TextStyle(color: color, fontWeight: FontWeight.w800, fontSize: 12, letterSpacing: 0.6),
          ),
        ],
      ),
    );
  }
}

class _HashTile extends StatelessWidget {
  final String label;
  final String value;
  final bool monospace;
  final bool highlight;

  const _HashTile({required this.label, required this.value, this.monospace = true, this.highlight = false});

  @override
  Widget build(BuildContext context) {
    return Container(
      margin: const EdgeInsets.only(bottom: 10),
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(
        color: highlight ? Palette.tamperedContainer : Palette.background,
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: highlight ? Palette.tampered : Palette.divider),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            label.toUpperCase(),
            style: const TextStyle(
              color: Palette.textMuted,
              fontSize: 10.5,
              letterSpacing: 0.8,
              fontWeight: FontWeight.w700,
            ),
          ),
          const SizedBox(height: 4),
          SelectableText(
            value,
            style: TextStyle(
              fontFamily: monospace ? 'monospace' : null,
              fontSize: monospace ? 12.5 : 14,
              color: highlight ? Palette.tampered : Palette.text,
              fontWeight: highlight ? FontWeight.w700 : FontWeight.w500,
            ),
          ),
        ],
      ),
    );
  }
}

// ---------------------------------------------------------------------------------------------
// Press feedback + loading skeleton
// ---------------------------------------------------------------------------------------------

/// Gives any tappable child a subtle press-in scale without intercepting its gesture.
class _PressableScale extends StatefulWidget {
  const _PressableScale({required this.child});

  final Widget child;

  @override
  State<_PressableScale> createState() => _PressableScaleState();
}

class _PressableScaleState extends State<_PressableScale> {
  bool _down = false;

  void _set(bool value) {
    if (_down != value && mounted) setState(() => _down = value);
  }

  @override
  Widget build(BuildContext context) {
    return Listener(
      behavior: HitTestBehavior.deferToChild,
      onPointerDown: (_) => _set(true),
      onPointerUp: (_) => _set(false),
      onPointerCancel: (_) => _set(false),
      child: AnimatedScale(
        scale: _down ? 0.97 : 1,
        duration: Motion.short,
        curve: Motion.standard,
        child: widget.child,
      ),
    );
  }
}

/// Sweeps a gradient horizontally across a shimmer [_Bone].
class _SlideGradient extends GradientTransform {
  const _SlideGradient(this.dx);

  final double dx;

  @override
  Matrix4? transform(Rect bounds, {ui.TextDirection? textDirection}) =>
      Matrix4.translationValues(bounds.width * dx, 0, 0);
}

/// A single rounded placeholder block whose fill shimmers with the shared controller.
class _Bone extends StatelessWidget {
  const _Bone({
    required this.animation,
    this.width,
    this.height = 14,
    this.radius = 8,
    this.shape = BoxShape.rectangle,
  });

  final Animation<double> animation;
  final double? width;
  final double height;
  final double radius;
  final BoxShape shape;

  @override
  Widget build(BuildContext context) {
    return AnimatedBuilder(
      animation: animation,
      builder: (context, _) {
        final double t = animation.value;
        return Container(
          width: width,
          height: height,
          decoration: BoxDecoration(
            shape: shape,
            borderRadius: shape == BoxShape.rectangle ? BorderRadius.circular(radius) : null,
            gradient: LinearGradient(
              colors: const <Color>[Palette.surfaceMuted, Palette.ice, Palette.surfaceMuted],
              stops: const <double>[0.35, 0.5, 0.65],
              transform: _SlideGradient(t * 2 - 1),
            ),
          ),
        );
      },
    );
  }
}

/// Full-page shimmer stand-in for a record while its detail loads: a metadata card and a
/// document block, so the screen cross-fades into content instead of blanking behind a spinner.
class _DetailSkeleton extends StatefulWidget {
  const _DetailSkeleton({super.key});

  @override
  State<_DetailSkeleton> createState() => _DetailSkeletonState();
}

class _DetailSkeletonState extends State<_DetailSkeleton> with SingleTickerProviderStateMixin {
  late final AnimationController _controller =
      AnimationController(vsync: this, duration: const Duration(milliseconds: 1200));

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    // Degrade to a still placeholder when the platform asks for reduced motion.
    final bool reduceMotion = MediaQuery.maybeOf(context)?.disableAnimations ?? false;
    if (reduceMotion) {
      if (_controller.isAnimating) _controller.stop();
    } else if (!_controller.isAnimating) {
      _controller.repeat();
    }
    return ListView(
      physics: const NeverScrollableScrollPhysics(),
      padding: const EdgeInsets.fromLTRB(16, 16, 16, 32),
      children: [
        _metadataBone(),
        const SizedBox(height: 20),
        _Bone(animation: _controller, width: 140, height: 16),
        const SizedBox(height: 14),
        _documentBone(),
      ],
    );
  }

  Widget _row() {
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 7),
      child: Row(
        children: [
          _Bone(animation: _controller, width: 18, height: 18, radius: 5),
          const SizedBox(width: 12),
          _Bone(animation: _controller, width: 80, height: 12),
          const SizedBox(width: 16),
          Expanded(child: _Bone(animation: _controller, width: double.infinity, height: 12)),
        ],
      ),
    );
  }

  Widget _metadataBone() {
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(18),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                _Bone(animation: _controller, width: 40, height: 40),
                const SizedBox(width: 12),
                Expanded(child: _Bone(animation: _controller, width: double.infinity, height: 16)),
                const SizedBox(width: 12),
                _Bone(animation: _controller, width: 86, height: 24, radius: 20),
              ],
            ),
            const SizedBox(height: 18),
            _Bone(animation: _controller, width: double.infinity, height: 14),
            const SizedBox(height: 8),
            _Bone(animation: _controller, width: 220, height: 14),
            const Padding(padding: EdgeInsets.symmetric(vertical: 14), child: Divider()),
            _row(),
            _row(),
            _row(),
          ],
        ),
      ),
    );
  }

  Widget _documentBone() {
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(20),
        child: Column(
          children: [
            _Bone(animation: _controller, width: 64, height: 64, shape: BoxShape.circle),
            const SizedBox(height: 14),
            _Bone(animation: _controller, width: 180, height: 13),
            const SizedBox(height: 16),
            _Bone(animation: _controller, width: double.infinity, height: 150, radius: 12),
          ],
        ),
      ),
    );
  }
}
