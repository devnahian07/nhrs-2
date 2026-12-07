import 'package:flutter/material.dart';

import '../models/clinical_models.dart';
import '../models/medical_record.dart';
import '../services/api_service.dart';
import '../services/live_sync.dart';
import '../theme/palette.dart';
import '../widgets/fade_slide_in.dart';
import 'record_detail_screen.dart';
import 'notifications_screen.dart';

class OrdersCentersScreen extends StatelessWidget {
  const OrdersCentersScreen({super.key});

  @override
  Widget build(BuildContext context) {
    return DefaultTabController(
      length: 3,
      child: Scaffold(
        appBar: AppBar(
          title: const Text('Care & Orders'),
          actions: const [NotificationBell(), SizedBox(width: 4)],
          bottom: const TabBar(
            tabs: [
              Tab(icon: Icon(Icons.biotech_outlined, size: 20), text: 'Diagnostics'),
              Tab(icon: Icon(Icons.medication_outlined, size: 20), text: 'Medicines'),
              Tab(icon: Icon(Icons.healing_outlined, size: 20), text: 'Surgeries'),
            ],
          ),
        ),
        body: const TabBarView(
          children: [
            _DiagnosticsTab(),
            _MedicinesTab(),
            _SurgeriesTab(),
          ],
        ),
      ),
    );
  }
}

Future<void> _openRecord(BuildContext context, int recordId) {
  return Navigator.of(context).push<void>(
    MaterialPageRoute<void>(builder: (_) => RecordDetailScreen(recordId: recordId)),
  );
}

String _doctorLabel(String? name, String? specialty) {
  if (name == null) return 'Not recorded';
  return specialty == null ? name : '$name ($specialty)';
}

mixin _TabLoader<T extends StatefulWidget> on LiveRefreshMixin<T> {
  bool loading = true;
  bool loadedOnce = false;
  String? error;

  Future<void> fetch();

  @override
  Future<void> reloadSilently() async {
    if (!loadedOnce || loading) return;
    try {
      await fetch();
      if (!mounted) return;
      setState(() => error = null);
    } on ApiException catch (_) {}
  }

  Future<void> reload() async {
    setState(() {
      error = null;
      if (!loadedOnce) loading = true;
    });
    try {
      await fetch();
      if (!mounted) return;
      setState(() {
        loading = false;
        loadedOnce = true;
      });
    } on ApiException catch (e) {
      if (!mounted) return;
      setState(() {
        error = e.message;
        loading = false;
      });
      if (loadedOnce) {
        ScaffoldMessenger.maybeOf(context)?.showSnackBar(SnackBar(content: Text(e.message)));
      }
    }
  }

  Widget? buildPlaceholder({required String loadingMessage, required String errorTitle}) {
    if (loading) return _TabSkeleton(key: const ValueKey<String>('loading'), message: loadingMessage);
    final message = error;
    if (message != null && !loadedOnce) {
      return RefreshIndicator(
        key: const ValueKey<String>('error'),
        onRefresh: reload,
        child: StateMessageView.error(title: errorTitle, message: message, onRetry: reload),
      );
    }
    return null;
  }
}

Widget _scrollableList(Future<void> Function() onRefresh, List<Widget> children) {
  return RefreshIndicator(
    key: const ValueKey<String>('content'),
    onRefresh: onRefresh,
    child: ListView.builder(
      physics: const AlwaysScrollableScrollPhysics(parent: BouncingScrollPhysics()),
      padding: const EdgeInsets.fromLTRB(16, 16, 16, 32),
      itemCount: children.length,
      itemBuilder: (context, index) => FadeSlideIn.staggered(index: index, child: children[index]),
    ),
  );
}

class _DiagnosticsTab extends StatefulWidget {
  const _DiagnosticsTab();

  @override
  State<_DiagnosticsTab> createState() => _DiagnosticsTabState();
}

class _DiagnosticsTabState extends State<_DiagnosticsTab>
    with AutomaticKeepAliveClientMixin<_DiagnosticsTab>, LiveRefreshMixin<_DiagnosticsTab>, _TabLoader<_DiagnosticsTab> {
  List<DiagnosticOrderModel> _orders = const <DiagnosticOrderModel>[];
  List<MedicalCenterModel> _centers = const <MedicalCenterModel>[];
  String? _centersError;

  @override
  bool get wantKeepAlive => true;

  @override
  void initState() {
    super.initState();
    reload();
  }

  Future<(List<MedicalCenterModel>, String?)> _fetchCenters() async {
    try {
      return (await apiService.getCenters(centerType: 'diagnostic_center'), null);
    } on ApiException catch (e) {
      return (const <MedicalCenterModel>[], e.message);
    }
  }

  @override
  Future<void> fetch() async {
    final centersFuture = _fetchCenters();
    final orders = await apiService.getDiagnosticOrders();
    final (centers, centersError) = await centersFuture;
    if (!mounted) return;
    setState(() {
      _orders = orders;
      _centers = centers;
      _centersError = centersError;
    });
  }

  @override
  Widget build(BuildContext context) {
    super.build(context);
    return AnimatedSwitcher(
      duration: Motion.medium,
      transitionBuilder: fadeScaleTransition,
      child: buildPlaceholder(
            loadingMessage: 'Loading your diagnostic orders...',
            errorTitle: 'Could not load diagnostic orders',
          ) ??
          _scrollableList(reload, _buildContent()),
    );
  }

  List<Widget> _buildContent() {
    final pending = _orders.where((order) => !order.isCompleted).toList();
    final completed = _orders.where((order) => order.isCompleted).toList();
    final centersError = _centersError;
    return [
      Row(
        children: [
          Expanded(
            child: _StatTile(
              label: 'Pending tests',
              value: pending.length,
              tone: StatusTone.diagnosticOrder('ordered'),
            ),
          ),
          const SizedBox(width: 12),
          Expanded(
            child: _StatTile(
              label: 'Completed tests',
              value: completed.length,
              tone: StatusTone.diagnosticOrder('completed'),
            ),
          ),
        ],
      ),
      const SizedBox(height: 12),
      const SectionHeader(
        title: 'Pending tests',
        subtitle: 'Visit an approved diagnostic center below with your Health ID',
        icon: Icons.pending_actions_outlined,
      ),
      if (pending.isEmpty)
        const InlineStateCard(icon: Icons.task_alt, message: 'No pending diagnostic tests.')
      else
        for (final order in pending)
          Padding(padding: const EdgeInsets.only(bottom: 10), child: _DiagnosticOrderCard(order: order)),
      const SizedBox(height: 12),
      const SectionHeader(
        title: 'Completed tests',
        subtitle: 'Reports are sealed on the ledger and emailed to you',
        icon: Icons.assignment_turned_in_outlined,
      ),
      if (completed.isEmpty)
        const InlineStateCard(icon: Icons.inbox_outlined, message: 'No completed tests yet.')
      else
        for (final order in completed)
          Padding(padding: const EdgeInsets.only(bottom: 10), child: _DiagnosticOrderCard(order: order)),
      const SizedBox(height: 12),
      const SectionHeader(
        title: 'Approved diagnostic centers',
        subtitle: 'Facilities approved by the NHRS administrator',
        icon: Icons.local_hospital_outlined,
      ),
      if (centersError != null)
        InlineStateCard(icon: Icons.cloud_off_rounded, message: centersError, onRetry: reload)
      else if (_centers.isEmpty)
        const InlineStateCard(icon: Icons.apartment_outlined, message: 'No approved diagnostic centers are listed.')
      else
        for (final center in _centers)
          Padding(padding: const EdgeInsets.only(bottom: 10), child: _CenterCard(center: center)),
    ];
  }
}

class _StatTile extends StatelessWidget {
  final String label;
  final int value;
  final StatusTone tone;

  const _StatTile({required this.label, required this.value, required this.tone});

  @override
  Widget build(BuildContext context) {
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Row(
          children: [
            Icon(tone.icon, color: Palette.textFaint, size: 20),
            const SizedBox(width: 12),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    '$value',
                    style: const TextStyle(
                      fontWeight: FontWeight.w500,
                      fontSize: 20,
                      color: Palette.text,
                      fontFeatures: <FontFeature>[FontFeature.tabularFigures()],
                    ),
                  ),
                  Text(label, style: const TextStyle(color: Palette.textMuted, fontSize: 12.5)),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _DiagnosticOrderCard extends StatelessWidget {
  final DiagnosticOrderModel order;

  const _DiagnosticOrderCard({required this.order});

  @override
  Widget build(BuildContext context) {
    final instructions = order.instructions;
    final completedAt = order.completedAt;
    final reportId = order.resultRecordId;
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                const Padding(
                  padding: EdgeInsets.only(top: 2),
                  child: Icon(Icons.science_outlined, size: 20, color: Palette.textFaint),
                ),
                const SizedBox(width: 12),
                Expanded(
                  child: Text(
                    order.testName,
                    style: const TextStyle(fontWeight: FontWeight.w500, fontSize: 15, color: Palette.text),
                  ),
                ),
                const SizedBox(width: 8),
                StatusBadge(label: order.statusLabel, tone: StatusTone.diagnosticOrder(order.status)),
              ],
            ),
            if (instructions != null) ...[
              const SizedBox(height: 8),
              Text(instructions, style: const TextStyle(color: Palette.text, height: 1.4)),
            ],
            const SizedBox(height: 8),
            DetailRow(
              icon: Icons.person_outline,
              label: 'Ordered by',
              value: _doctorLabel(order.doctorName, order.doctorSpecialty),
            ),
            DetailRow(icon: Icons.schedule, label: 'Ordered on', value: formatDateTimeLabel(order.createdAt)),
            if (completedAt != null)
              DetailRow(icon: Icons.task_alt, label: 'Completed', value: formatDateTimeLabel(completedAt)),
            if (reportId != null) ...[
              const SizedBox(height: 8),
              Align(
                alignment: Alignment.centerRight,
                child: _PressScale(
                  child: FilledButton.tonalIcon(
                    onPressed: () => _openRecord(context, reportId),
                    style: FilledButton.styleFrom(minimumSize: const Size(0, 40)),
                    icon: const Icon(Icons.description_outlined, size: 18),
                    label: const Text('View report'),
                  ),
                ),
              ),
            ] else if (order.isCompleted) ...[
              const SizedBox(height: 8),
              const Text(
                'The report has not been linked to this order yet',
                style: TextStyle(color: Palette.textMuted, fontSize: 12.5),
              ),
            ],
          ],
        ),
      ),
    );
  }
}

class _CenterCard extends StatelessWidget {
  final MedicalCenterModel center;

  const _CenterCard({required this.center});

  @override
  Widget build(BuildContext context) {
    final phone = center.phone;
    final email = center.email;
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                const Icon(Icons.local_hospital_outlined, size: 20, color: Palette.textFaint),
                const SizedBox(width: 12),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        center.name,
                        style: const TextStyle(fontWeight: FontWeight.w500, fontSize: 15, color: Palette.text),
                      ),
                      const SizedBox(height: 4),
                      StatusBadge(
                        label: '${center.centerTypeLabel} · Approved',
                        tone: StatusTone.neutral,
                        showIcon: false,
                      ),
                    ],
                  ),
                ),
              ],
            ),
            const SizedBox(height: 12),
            if (center.address.isNotEmpty)
              DetailRow(icon: Icons.place_outlined, label: 'Address', value: center.address, labelWidth: 72),
            if (email != null) DetailRow(icon: Icons.email_outlined, label: 'Email', value: email, labelWidth: 72),
            if (phone != null) PhoneLink(phone: phone, label: 'Call'),
          ],
        ),
      ),
    );
  }
}

class _MedicinesTab extends StatefulWidget {
  const _MedicinesTab();

  @override
  State<_MedicinesTab> createState() => _MedicinesTabState();
}

class _MedicinesTabState extends State<_MedicinesTab>
    with AutomaticKeepAliveClientMixin<_MedicinesTab>, LiveRefreshMixin<_MedicinesTab>, _TabLoader<_MedicinesTab> {
  List<PrescriptionItemModel> _items = const <PrescriptionItemModel>[];

  @override
  bool get wantKeepAlive => true;

  @override
  void initState() {
    super.initState();
    reload();
  }

  @override
  Future<void> fetch() async {
    final items = await apiService.getPrescriptions();
    if (!mounted) return;
    setState(() => _items = items);
  }

  @override
  Widget build(BuildContext context) {
    super.build(context);
    final placeholder = buildPlaceholder(
      loadingMessage: 'Loading your medicines...',
      errorTitle: 'Could not load prescribed medicines',
    );
    final Widget body;
    if (placeholder != null) {
      body = placeholder;
    } else if (_items.isEmpty) {
      body = RefreshIndicator(
        key: const ValueKey<String>('empty'),
        onRefresh: reload,
        child: const StateMessageView(
          icon: Icons.medication_outlined,
          title: 'No prescribed medicines',
          message: 'Medicines from your prescriptions will appear here with their dispense status.',
        ),
      );
    } else {
      body = _scrollableList(reload, _buildContent());
    }
    return AnimatedSwitcher(duration: Motion.medium, transitionBuilder: fadeScaleTransition, child: body);
  }

  List<Widget> _buildContent() {
    final groups = <int, List<PrescriptionItemModel>>{};
    for (final item in _items) {
      groups.putIfAbsent(item.recordId, () => <PrescriptionItemModel>[]).add(item);
    }
    final dispensed = _items.where((item) => item.isDispensed).length;
    return [
      Row(
        children: [
          Expanded(
            child: _StatTile(label: 'Awaiting pharmacy', value: _items.length - dispensed, tone: StatusTone.dispensed(false)),
          ),
          const SizedBox(width: 12),
          Expanded(
            child: _StatTile(label: 'Dispensed', value: dispensed, tone: StatusTone.dispensed(true)),
          ),
        ],
      ),
      const SizedBox(height: 12),
      const MessageBanner(
        icon: Icons.local_pharmacy_outlined,
        message: 'Show your Health ID at an approved pharmacy. The pharmacist checks each prescription against '
            'the ledger before dispensing.',
      ),
      const SizedBox(height: 12),
      for (final entry in groups.entries)
        Padding(
          padding: const EdgeInsets.only(bottom: 12),
          child: _PrescriptionGroupCard(recordId: entry.key, items: entry.value),
        ),
    ];
  }
}

class _PrescriptionGroupCard extends StatelessWidget {
  final int recordId;
  final List<PrescriptionItemModel> items;

  const _PrescriptionGroupCard({required this.recordId, required this.items});

  @override
  Widget build(BuildContext context) {
    final first = items.first;
    final subtitle = [
      if (first.doctorName != null) first.doctorName!,
      if (first.issuedAt != null) 'Issued ${formatDateLabel(first.issuedAt)}',
    ].join('  ·  ');
    return Card(
      clipBehavior: Clip.antiAlias,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Container(
            color: Palette.background,
            padding: const EdgeInsets.fromLTRB(16, 12, 8, 12),
            child: Row(
              children: [
                const Icon(Icons.receipt_long_outlined, size: 20, color: Palette.textFaint),
                const SizedBox(width: 12),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        'Prescription #$recordId',
                        style: const TextStyle(fontWeight: FontWeight.w500, color: Palette.text),
                      ),
                      if (subtitle.isNotEmpty)
                        Text(subtitle, style: const TextStyle(color: Palette.textMuted, fontSize: 12.5)),
                    ],
                  ),
                ),
                TextButton(
                  onPressed: () => _openRecord(context, recordId),
                  child: const Text('View'),
                ),
              ],
            ),
          ),
          for (var i = 0; i < items.length; i++) ...[
            if (i > 0) const Divider(indent: 16, endIndent: 16),
            _MedicineRow(item: items[i]),
          ],
        ],
      ),
    );
  }
}

class _MedicineRow extends StatelessWidget {
  final PrescriptionItemModel item;

  const _MedicineRow({required this.item});

  @override
  Widget build(BuildContext context) {
    final instructions = item.instructions;
    final dispensedAt = item.dispensedAt;
    return Padding(
      padding: const EdgeInsets.all(16),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Expanded(
                child: Text(
                  item.medicineName,
                  style: const TextStyle(fontWeight: FontWeight.w500, fontSize: 15, color: Palette.text),
                ),
              ),
              const SizedBox(width: 8),
              StatusBadge(
                label: item.isDispensed ? 'Dispensed' : 'Not dispensed',
                tone: StatusTone.dispensed(item.isDispensed),
              ),
            ],
          ),
          const SizedBox(height: 8),
          Wrap(
            spacing: 8,
            runSpacing: 8,
            children: [
              _DoseChip(icon: Icons.medication_outlined, label: 'Dosage', value: item.dosage),
              _DoseChip(icon: Icons.schedule, label: 'Frequency', value: item.frequency),
              _DoseChip(icon: Icons.calendar_month_outlined, label: 'Duration', value: item.duration),
            ],
          ),
          if (instructions != null) ...[
            const SizedBox(height: 8),
            Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                const Icon(Icons.info_outline, size: 18, color: Palette.textFaint),
                const SizedBox(width: 8),
                Expanded(
                  child: Text(instructions, style: const TextStyle(color: Palette.text, fontSize: 13.5, height: 1.35)),
                ),
              ],
            ),
          ],
          if (item.isDispensed) ...[
            const SizedBox(height: 8),
            Text(
              [
                'Dispensed',
                if (item.dispensedByName != null) 'by ${item.dispensedByName}',
                if (dispensedAt != null) 'on ${formatDateTimeLabel(dispensedAt)}',
              ].join(' '),
              style: const TextStyle(color: Palette.textMuted, fontSize: 12.5),
            ),
          ],
        ],
      ),
    );
  }
}

class _DoseChip extends StatelessWidget {
  final IconData icon;
  final String label;
  final String value;

  const _DoseChip({required this.icon, required this.label, required this.value});

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
      decoration: BoxDecoration(
        color: Palette.background,
        borderRadius: BorderRadius.circular(8),
        border: Border.all(color: Palette.divider),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Icon(icon, size: 16, color: Palette.textFaint),
          const SizedBox(width: 8),
          Flexible(
            child: Text.rich(
              TextSpan(
                children: [
                  TextSpan(text: '$label: ', style: const TextStyle(color: Palette.textMuted)),
                  TextSpan(
                    text: value.trim().isEmpty ? '-' : value,
                    style: const TextStyle(color: Palette.text, fontWeight: FontWeight.w500),
                  ),
                ],
              ),
              style: const TextStyle(fontSize: 12.5),
            ),
          ),
        ],
      ),
    );
  }
}

class _SurgeriesTab extends StatefulWidget {
  const _SurgeriesTab();

  @override
  State<_SurgeriesTab> createState() => _SurgeriesTabState();
}

class _SurgeriesTabState extends State<_SurgeriesTab>
    with AutomaticKeepAliveClientMixin<_SurgeriesTab>, LiveRefreshMixin<_SurgeriesTab>, _TabLoader<_SurgeriesTab> {
  List<SurgeryOrderModel> _surgeries = const <SurgeryOrderModel>[];

  @override
  bool get wantKeepAlive => true;

  @override
  void initState() {
    super.initState();
    reload();
  }

  @override
  Future<void> fetch() async {
    final surgeries = await apiService.getSurgeries();
    if (!mounted) return;
    setState(() => _surgeries = surgeries);
  }

  @override
  Widget build(BuildContext context) {
    super.build(context);
    final placeholder = buildPlaceholder(
      loadingMessage: 'Loading recommended surgeries...',
      errorTitle: 'Could not load surgeries',
    );
    final Widget body;
    if (placeholder != null) {
      body = placeholder;
    } else if (_surgeries.isEmpty) {
      body = RefreshIndicator(
        key: const ValueKey<String>('empty'),
        onRefresh: reload,
        child: const StateMessageView(
          icon: Icons.healing_outlined,
          title: 'No recommended surgeries',
          message: 'Procedures your doctor recommends will appear here with their urgency, schedule and status.',
        ),
      );
    } else {
      body = _scrollableList(reload, [
        for (final surgery in _surgeries)
          Padding(padding: const EdgeInsets.only(bottom: 12), child: _SurgeryCard(surgery: surgery)),
      ]);
    }
    return AnimatedSwitcher(duration: Motion.medium, transitionBuilder: fadeScaleTransition, child: body);
  }
}

class _SurgeryCard extends StatelessWidget {
  final SurgeryOrderModel surgery;

  const _SurgeryCard({required this.surgery});

  @override
  Widget build(BuildContext context) {
    final notes = surgery.notes;
    final recordId = surgery.recordId;
    final urgencyTone = StatusTone.surgeryUrgency(surgery.urgency);
    final isEmergency = surgery.urgency == 'emergency';
    return Card(
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(12),
        side: isEmergency ? const BorderSide(color: Palette.tampered, width: 1.5) : const BorderSide(color: Palette.divider),
      ),
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Padding(
                  padding: const EdgeInsets.only(top: 2),
                  child: Icon(
                    Icons.healing_outlined,
                    size: 20,
                    color: isEmergency ? Palette.tampered : Palette.textFaint,
                  ),
                ),
                const SizedBox(width: 12),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        surgery.procedureName,
                        style: const TextStyle(fontWeight: FontWeight.w500, fontSize: 16, color: Palette.text),
                      ),
                      const SizedBox(height: 8),
                      Wrap(
                        spacing: 8,
                        runSpacing: 8,
                        children: [
                          StatusBadge(label: surgery.urgencyLabel, tone: urgencyTone),
                          StatusBadge(label: surgery.statusLabel, tone: StatusTone.surgeryStatus(surgery.status)),
                        ],
                      ),
                    ],
                  ),
                ),
              ],
            ),
            const SizedBox(height: 12),
            DetailRow(
              icon: Icons.calendar_month_outlined,
              label: 'Scheduled',
              value: surgery.isScheduled ? formatCalendarDate(surgery.scheduledDate) : 'Not yet scheduled',
              labelWidth: 120,
            ),
            DetailRow(
              icon: Icons.person_outline,
              label: 'Recommended by',
              value: _doctorLabel(surgery.doctorName, surgery.doctorSpecialty),
              labelWidth: 120,
            ),
            DetailRow(
              icon: Icons.schedule,
              label: 'Recommended on',
              value: formatDateLabel(surgery.createdAt),
              labelWidth: 120,
            ),
            if (notes != null) DetailRow(icon: Icons.notes_rounded, label: 'Notes', value: notes, labelWidth: 120),
            if (recordId != null)
              Align(
                alignment: Alignment.centerRight,
                child: TextButton.icon(
                  onPressed: () => _openRecord(context, recordId),
                  icon: const Icon(Icons.receipt_long_outlined, size: 18),
                  label: const Text('View prescription'),
                ),
              ),
          ],
        ),
      ),
    );
  }
}

class _PressScale extends StatefulWidget {
  final Widget child;

  const _PressScale({required this.child});

  @override
  State<_PressScale> createState() => _PressScaleState();
}

class _PressScaleState extends State<_PressScale> {
  bool _down = false;

  void _set(bool value) {
    if (_down != value) setState(() => _down = value);
  }

  @override
  Widget build(BuildContext context) {
    final reduce = MediaQuery.maybeDisableAnimationsOf(context) ?? false;
    return Listener(
      onPointerDown: reduce ? null : (_) => _set(true),
      onPointerUp: (_) => _set(false),
      onPointerCancel: (_) => _set(false),
      child: AnimatedScale(
        scale: _down ? 0.97 : 1.0,
        duration: _down ? const Duration(milliseconds: 90) : Motion.short,
        curve: Motion.standard,
        child: widget.child,
      ),
    );
  }
}

class _Shimmer extends StatelessWidget {
  final Widget child;

  const _Shimmer({required this.child});

  @override
  Widget build(BuildContext context) => child;
}

class _SkeletonBox extends StatelessWidget {
  final double? width;
  final double height;
  final double radius;
  final EdgeInsetsGeometry? margin;

  const _SkeletonBox({this.width, this.height = 13, this.radius = 7, this.margin});

  @override
  Widget build(BuildContext context) {
    return Container(
      width: width,
      height: height,
      margin: margin,
      decoration: BoxDecoration(color: Palette.surfaceMuted, borderRadius: BorderRadius.circular(radius)),
    );
  }
}

class _CardSkeleton extends StatelessWidget {
  final int lines;

  const _CardSkeleton({this.lines = 3});

  @override
  Widget build(BuildContext context) {
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: _Shimmer(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              const Row(
                children: [
                  _SkeletonBox(width: 20, height: 20, radius: 6),
                  SizedBox(width: 12),
                  Expanded(child: _SkeletonBox(width: 160, height: 15)),
                  SizedBox(width: 12),
                  _SkeletonBox(width: 64, height: 20, radius: 6),
                ],
              ),
              const SizedBox(height: 16),
              for (var i = 0; i < lines; i++)
                _SkeletonBox(
                  margin: const EdgeInsets.only(bottom: 10),
                  width: i == lines - 1 ? 180 : double.infinity,
                ),
            ],
          ),
        ),
      ),
    );
  }
}

class _StatSkeleton extends StatelessWidget {
  const _StatSkeleton();

  @override
  Widget build(BuildContext context) {
    return const Card(
      child: Padding(
        padding: EdgeInsets.all(16),
        child: _Shimmer(
          child: Row(
            children: [
              _SkeletonBox(width: 20, height: 20, radius: 6),
              SizedBox(width: 12),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    _SkeletonBox(width: 36, height: 18),
                    SizedBox(height: 8),
                    _SkeletonBox(width: 70, height: 11),
                  ],
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class _TabSkeleton extends StatelessWidget {
  final String message;

  const _TabSkeleton({super.key, required this.message});

  @override
  Widget build(BuildContext context) {
    return Semantics(
      label: message,
      liveRegion: true,
      child: ListView(
        physics: const NeverScrollableScrollPhysics(),
        padding: const EdgeInsets.fromLTRB(16, 16, 16, 32),
        children: const [
          Row(
            children: [
              Expanded(child: _StatSkeleton()),
              SizedBox(width: 12),
              Expanded(child: _StatSkeleton()),
            ],
          ),
          SizedBox(height: 16),
          _CardSkeleton(lines: 3),
          SizedBox(height: 10),
          _CardSkeleton(lines: 2),
          SizedBox(height: 10),
          _CardSkeleton(lines: 3),
        ],
      ),
    );
  }
}
