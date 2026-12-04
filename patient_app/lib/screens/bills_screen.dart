import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';

import '../models/medical_record.dart';
import '../models/pharmacy_bill.dart';
import '../services/api_service.dart';
import '../services/live_sync.dart';
import '../theme/palette.dart';
import '../widgets/fade_slide_in.dart';
import 'notifications_screen.dart';

/// Bills tab: pharmacy bills for medicines and other items handed over at a pharmacy counter,
/// with an outstanding-balance summary and an itemised receipt for each bill. Bills are paid
/// at the counter; this screen shows their paid / unpaid status and updates live.
class BillsScreen extends StatefulWidget {
  const BillsScreen({super.key});

  @override
  State<BillsScreen> createState() => _BillsScreenState();
}

class _BillsScreenState extends State<BillsScreen> with LiveRefreshMixin<BillsScreen> {
  /// Shared with an open receipt sheet so it follows live updates (e.g. a bill marked paid).
  final ValueNotifier<List<PharmacyBill>> _bills = ValueNotifier<List<PharmacyBill>>(const <PharmacyBill>[]);
  bool _loading = true;
  bool _loadedOnce = false;
  String? _error;

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void dispose() {
    _bills.dispose();
    super.dispose();
  }

  @override
  Future<void> reloadSilently() async {
    if (_loading) return;
    await _load(silent: true);
  }

  /// Loads the bills. A [silent] reload (live update) keeps the current list on screen, never
  /// shows the loading state and does not report errors.
  Future<void> _load({bool silent = false}) async {
    if (!silent) {
      setState(() {
        _error = null;
        if (!_loadedOnce) _loading = true;
      });
    }
    try {
      final bills = await apiService.getBills();
      if (!mounted) return;
      _bills.value = bills;
      setState(() {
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
      if (_loadedOnce) {
        ScaffoldMessenger.maybeOf(context)?.showSnackBar(SnackBar(content: Text(e.message)));
      }
    }
  }

  void _openBill(PharmacyBill bill) {
    showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      useSafeArea: true,
      builder: (sheetContext) => _BillReceiptSheet(billId: bill.id, initialBill: bill, bills: _bills),
    );
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Pharmacy Bills'), actions: const [NotificationBell(), SizedBox(width: 4)]),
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
    if (_loading) return const _BillsSkeleton(key: ValueKey<String>('loading'));
    final error = _error;
    if (error != null && !_loadedOnce) {
      return RefreshIndicator(
        key: const ValueKey<String>('error'),
        onRefresh: _load,
        child: StateMessageView.error(title: 'Could not load your bills', message: error, onRetry: _load),
      );
    }
    final bills = _bills.value;
    if (bills.isEmpty) {
      return RefreshIndicator(
        key: const ValueKey<String>('empty'),
        onRefresh: _load,
        child: const StateMessageView(
          icon: Icons.receipt_long_outlined,
          title: 'No pharmacy bills yet',
          message: 'When a pharmacy hands you medicines, the bill appears here automatically.',
        ),
      );
    }
    return RefreshIndicator(
      key: const ValueKey<String>('content'),
      onRefresh: _load,
      child: ListView.separated(
        physics: const AlwaysScrollableScrollPhysics(parent: BouncingScrollPhysics()),
        padding: const EdgeInsets.fromLTRB(16, 16, 16, 24),
        itemCount: bills.length + 2,
        separatorBuilder: (context, index) => SizedBox(height: index == 0 ? 8 : 12),
        itemBuilder: (context, index) {
          if (index == 0) return FadeSlideIn(child: _BillsSummaryCard(bills: bills));
          if (index == 1) {
            return const SectionHeader(
              title: 'Your bills',
              subtitle: 'Tap a bill to see the itemised receipt',
              icon: Icons.receipt_long_outlined,
            );
          }
          final bill = bills[index - 2];
          return FadeSlideIn.staggered(
            key: ValueKey<int>(bill.id),
            index: index,
            child: _BillCard(bill: bill, onTap: () => _openBill(bill)),
          );
        },
      ),
    );
  }
}

// ---------------------------------------------------------------------------------------------
// Summary
// ---------------------------------------------------------------------------------------------

class _BillsSummaryCard extends StatelessWidget {
  final List<PharmacyBill> bills;

  const _BillsSummaryCard({required this.bills});

  @override
  Widget build(BuildContext context) {
    final unpaid = bills.where((bill) => !bill.isPaid).toList();
    final unpaidTotal = unpaid.fold<int>(0, (sum, bill) => sum + bill.totalPaisa);
    final paidTotal = bills.where((bill) => bill.isPaid).fold<int>(0, (sum, bill) => sum + bill.totalPaisa);
    final count = bills.length;
    final allPaid = unpaid.isEmpty;

    return Container(
      key: const Key('bills-summary'),
      padding: const EdgeInsets.all(18),
      decoration: BoxDecoration(
        borderRadius: BorderRadius.circular(16),
        gradient: const LinearGradient(
          colors: <Color>[Palette.navy, Palette.blue],
          begin: Alignment.topLeft,
          end: Alignment.bottomRight,
        ),
        boxShadow: const <BoxShadow>[BoxShadow(color: Color(0x22000000), blurRadius: 12, offset: Offset(0, 4))],
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              const Icon(Icons.account_balance_wallet_outlined, color: Palette.sky, size: 20),
              const SizedBox(width: 8),
              const Expanded(
                child: Text(
                  'Outstanding at pharmacies',
                  style: TextStyle(color: Palette.ice, fontWeight: FontWeight.w600, fontSize: 13),
                ),
              ),
              Container(
                padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
                decoration: BoxDecoration(color: const Color(0x26FFFFFF), borderRadius: BorderRadius.circular(20)),
                child: Text(
                  allPaid ? 'All paid' : '${unpaid.length} unpaid',
                  style: const TextStyle(color: Colors.white, fontWeight: FontWeight.w700, fontSize: 11.5),
                ),
              ),
            ],
          ),
          const SizedBox(height: 10),
          AnimatedSwitcher(
            duration: Motion.medium,
            transitionBuilder: fadeScaleTransition,
            child: Text(
              formatTaka(unpaidTotal),
              key: ValueKey<int>(unpaidTotal),
              style: const TextStyle(color: Colors.white, fontWeight: FontWeight.w800, fontSize: 30, letterSpacing: 0.2),
            ),
          ),
          const SizedBox(height: 4),
          Text(
            allPaid ? 'Nothing to pay right now.' : 'Pay at the pharmacy counter; the bill updates here automatically.',
            style: const TextStyle(color: Palette.ice, fontSize: 12.5, height: 1.35),
          ),
          const SizedBox(height: 14),
          const Divider(color: Color(0x33FFFFFF), height: 1),
          const SizedBox(height: 12),
          Row(
            children: [
              Expanded(
                child: _SummaryFigure(label: 'Bills', value: '$count'),
              ),
              Expanded(
                child: _SummaryFigure(label: 'Paid to date', value: formatTaka(paidTotal)),
              ),
            ],
          ),
        ],
      ),
    );
  }
}

class _SummaryFigure extends StatelessWidget {
  final String label;
  final String value;

  const _SummaryFigure({required this.label, required this.value});

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(value, style: const TextStyle(color: Colors.white, fontWeight: FontWeight.w700, fontSize: 16)),
        const SizedBox(height: 2),
        Text(label, style: const TextStyle(color: Palette.sky, fontSize: 12)),
      ],
    );
  }
}

// ---------------------------------------------------------------------------------------------
// Bill card
// ---------------------------------------------------------------------------------------------

class _BillCard extends StatelessWidget {
  final PharmacyBill bill;
  final VoidCallback onTap;

  const _BillCard({required this.bill, required this.onTap});

  @override
  Widget build(BuildContext context) {
    final tone = StatusTone.bill(bill.isPaid);
    return Card(
      key: Key('bill-card-${bill.id}'),
      clipBehavior: Clip.antiAlias,
      child: InkWell(
        onTap: onTap,
        child: Padding(
          padding: const EdgeInsets.all(16),
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Container(
                width: 44,
                height: 44,
                decoration: BoxDecoration(color: Palette.ice, borderRadius: BorderRadius.circular(12)),
                child: const Icon(Icons.local_pharmacy_outlined, color: Palette.blue),
              ),
              const SizedBox(width: 12),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      bill.pharmacyName,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 15.5, color: Palette.text),
                    ),
                    const SizedBox(height: 2),
                    Text(
                      bill.billNumber,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: const TextStyle(
                        color: Palette.textMuted,
                        fontFamily: 'monospace',
                        fontSize: 12,
                        fontWeight: FontWeight.w600,
                      ),
                    ),
                    const SizedBox(height: 6),
                    Text(
                      '${formatDateTimeLabel(bill.createdAt)}  ·  ${bill.itemCountLabel}',
                      style: const TextStyle(color: Palette.textMuted, fontSize: 12.5),
                    ),
                  ],
                ),
              ),
              const SizedBox(width: 10),
              Column(
                crossAxisAlignment: CrossAxisAlignment.end,
                children: [
                  Text(
                    bill.totalLabel,
                    style: const TextStyle(fontWeight: FontWeight.w800, fontSize: 16, color: Palette.navy),
                  ),
                  const SizedBox(height: 6),
                  AnimatedSwitcher(
                    duration: Motion.medium,
                    transitionBuilder: fadeScaleTransition,
                    child: StatusBadge(key: ValueKey<String>(bill.status), label: bill.statusLabel, tone: tone),
                  ),
                ],
              ),
            ],
          ),
        ),
      ),
    );
  }
}

// ---------------------------------------------------------------------------------------------
// Receipt sheet
// ---------------------------------------------------------------------------------------------

class _BillReceiptSheet extends StatelessWidget {
  final int billId;
  final PharmacyBill initialBill;
  final ValueListenable<List<PharmacyBill>> bills;

  const _BillReceiptSheet({required this.billId, required this.initialBill, required this.bills});

  @override
  Widget build(BuildContext context) {
    return DraggableScrollableSheet(
      expand: false,
      initialChildSize: 0.85,
      minChildSize: 0.4,
      maxChildSize: 0.95,
      builder: (context, controller) {
        return ValueListenableBuilder<List<PharmacyBill>>(
          valueListenable: bills,
          builder: (context, list, _) {
            PharmacyBill bill = initialBill;
            for (final candidate in list) {
              if (candidate.id == billId) bill = candidate;
            }
            return ListView(
              key: const Key('bill-receipt'),
              controller: controller,
              padding: const EdgeInsets.fromLTRB(20, 0, 20, 28),
              children: _buildReceipt(bill),
            );
          },
        );
      },
    );
  }

  List<Widget> _buildReceipt(PharmacyBill bill) {
    final tone = StatusTone.bill(bill.isPaid);
    final paidAt = bill.paidAt;
    final method = bill.paymentMethodLabel;
    final note = bill.note;
    final address = bill.pharmacyAddress;
    final phone = bill.pharmacyPhone;
    final pharmacist = bill.pharmacistName;

    final String paymentText;
    if (bill.isPaid) {
      final parts = <String>[
        if (method != null) 'Paid by $method',
        if (method == null) 'Paid',
        if (paidAt != null) 'on ${formatDateTimeLabel(paidAt)}',
      ];
      paymentText = '${parts.join(' ')}.';
    } else {
      paymentText = 'Please pay ${bill.totalLabel} at the pharmacy counter. This bill updates automatically once '
          'the pharmacist records your payment.';
    }

    return <Widget>[
      Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  bill.pharmacyName,
                  style: const TextStyle(fontWeight: FontWeight.w800, fontSize: 19, color: Palette.text),
                ),
                const SizedBox(height: 3),
                Text(
                  bill.billNumber,
                  style: const TextStyle(
                    color: Palette.textMuted,
                    fontFamily: 'monospace',
                    fontWeight: FontWeight.w600,
                    fontSize: 12.5,
                  ),
                ),
              ],
            ),
          ),
          const SizedBox(width: 10),
          StatusBadge(label: bill.statusLabel, tone: tone),
        ],
      ),
      const SizedBox(height: 14),
      MessageBanner(
        tone: bill.isPaid ? BannerTone.success : BannerTone.warning,
        icon: bill.isPaid ? Icons.check_circle_outline : Icons.schedule_rounded,
        title: bill.isPaid ? 'Paid' : 'Unpaid',
        message: paymentText,
      ),
      const SizedBox(height: 16),
      SectionHeader(
        title: 'Items',
        subtitle: bill.itemCountLabel,
        icon: Icons.shopping_bag_outlined,
      ),
      Card(
        child: Padding(
          padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 6),
          child: Column(
            children: [
              if (bill.items.isEmpty)
                const Padding(
                  padding: EdgeInsets.symmetric(vertical: 12),
                  child: Text('No items are listed on this bill.', style: TextStyle(color: Palette.textMuted)),
                ),
              for (var i = 0; i < bill.items.length; i++) ...[
                if (i > 0) const Divider(),
                _BillItemRow(item: bill.items[i]),
              ],
            ],
          ),
        ),
      ),
      const SizedBox(height: 12),
      Card(
        child: Padding(
          padding: const EdgeInsets.all(14),
          child: Column(
            children: [
              _AmountRow(label: 'Subtotal', value: formatTaka(bill.subtotalPaisa)),
              if (bill.hasDiscount) _AmountRow(label: 'Discount', value: '- ${formatTaka(bill.discountPaisa)}'),
              const Padding(padding: EdgeInsets.symmetric(vertical: 6), child: Divider()),
              _AmountRow(label: 'Total', value: bill.totalLabel, emphasized: true),
            ],
          ),
        ),
      ),
      if (note != null) ...[
        const SizedBox(height: 12),
        MessageBanner(message: note, title: 'Note from the pharmacy', icon: Icons.sticky_note_2_outlined),
      ],
      const SizedBox(height: 16),
      const SectionHeader(title: 'Pharmacy', icon: Icons.storefront_outlined),
      Card(
        child: Padding(
          padding: const EdgeInsets.all(14),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              DetailRow(icon: Icons.local_pharmacy_outlined, label: 'Pharmacy', value: bill.pharmacyName),
              if (address != null) DetailRow(icon: Icons.place_outlined, label: 'Address', value: address),
              if (pharmacist != null) DetailRow(icon: Icons.badge_outlined, label: 'Pharmacist', value: pharmacist),
              DetailRow(icon: Icons.event_outlined, label: 'Issued', value: formatDateTimeLabel(bill.createdAt)),
              if (bill.isPaid && method != null)
                DetailRow(icon: Icons.payments_outlined, label: 'Payment', value: method),
              if (paidAt != null) DetailRow(icon: Icons.task_alt, label: 'Paid at', value: formatDateTimeLabel(paidAt)),
              if (phone != null) ...[
                const SizedBox(height: 4),
                PhoneLink(phone: phone, label: 'Call'),
              ],
            ],
          ),
        ),
      ),
    ];
  }
}

class _BillItemRow extends StatelessWidget {
  final PharmacyBillItem item;

  const _BillItemRow({required this.item});

  @override
  Widget build(BuildContext context) {
    final prescribed = item.prescribedMedicine;
    final recordId = item.prescriptionRecordId;
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 8),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Expanded(
                child: Text(
                  item.productName,
                  style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 14.5, color: Palette.text),
                ),
              ),
              const SizedBox(width: 10),
              Text(
                formatTaka(item.lineTotalPaisa),
                style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 14.5, color: Palette.text),
              ),
            ],
          ),
          const SizedBox(height: 4),
          Wrap(
            spacing: 8,
            runSpacing: 4,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: [
              StatusBadge(label: item.categoryLabel, tone: StatusTone.info, showIcon: false),
              Text(item.quantityLabel, style: const TextStyle(color: Palette.textMuted, fontSize: 12.5)),
            ],
          ),
          if (prescribed != null) ...[
            const SizedBox(height: 6),
            Row(
              children: [
                const Icon(Icons.medication_outlined, size: 15, color: Palette.verified),
                const SizedBox(width: 6),
                Expanded(
                  child: Text(
                    recordId == null
                        ? 'Prescribed: $prescribed'
                        : 'Prescribed: $prescribed (Prescription #$recordId)',
                    style: const TextStyle(color: Palette.verified, fontSize: 12.5, fontWeight: FontWeight.w600),
                  ),
                ),
              ],
            ),
          ],
        ],
      ),
    );
  }
}

class _AmountRow extends StatelessWidget {
  final String label;
  final String value;
  final bool emphasized;

  const _AmountRow({required this.label, required this.value, this.emphasized = false});

  @override
  Widget build(BuildContext context) {
    final style = emphasized
        ? const TextStyle(fontWeight: FontWeight.w800, fontSize: 17, color: Palette.navy)
        : const TextStyle(color: Palette.textMuted, fontSize: 14);
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 3),
      child: Row(
        children: [
          Expanded(child: Text(label, style: style)),
          Text(value, style: style.copyWith(color: emphasized ? Palette.navy : Palette.text)),
        ],
      ),
    );
  }
}

// ---------------------------------------------------------------------------------------------
// Loading skeleton (static, so it never keeps the frame scheduler busy)
// ---------------------------------------------------------------------------------------------

class _BillsSkeleton extends StatelessWidget {
  const _BillsSkeleton({super.key});

  @override
  Widget build(BuildContext context) {
    Widget bone(double width, double height, {double radius = 8}) => Container(
          width: width,
          height: height,
          decoration: BoxDecoration(color: Palette.surfaceMuted, borderRadius: BorderRadius.circular(radius)),
        );

    return ListView(
      physics: const NeverScrollableScrollPhysics(),
      padding: const EdgeInsets.fromLTRB(16, 16, 16, 24),
      children: [
        Semantics(
          label: 'Loading your pharmacy bills',
          child: bone(double.infinity, 150, radius: 16),
        ),
        const SizedBox(height: 20),
        for (var i = 0; i < 3; i++) ...[
          Card(
            child: Padding(
              padding: const EdgeInsets.all(16),
              child: Row(
                children: [
                  bone(44, 44, radius: 12),
                  const SizedBox(width: 12),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        bone(160, 14),
                        const SizedBox(height: 8),
                        bone(120, 11),
                        const SizedBox(height: 8),
                        bone(180, 11),
                      ],
                    ),
                  ),
                  bone(60, 18),
                ],
              ),
            ),
          ),
          const SizedBox(height: 12),
        ],
      ],
    );
  }
}
