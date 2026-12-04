import 'dart:async';

import 'package:flutter/material.dart';

import '../models/app_notification.dart';
import '../models/pharmacy_bill.dart';
import '../services/api_service.dart';
import '../services/live_sync.dart';
import '../services/notification_center.dart';
import '../theme/palette.dart';
import 'bills_screen.dart';
import 'orders_centers_screen.dart';
import 'profile_screen.dart';
import 'record_detail_screen.dart';
import 'records_list_screen.dart';
import 'symptoms_screen.dart';

/// Signed-in home: bottom NavigationBar with Records, Symptoms, Care & Orders, Bills and Profile.
///
/// The shell owns the live-update lifecycle: it starts [liveSync] when the patient arrives
/// signed in and stops it when it is disposed (sign-out or an expired session). Every screen
/// reloads itself silently when [liveSync] reports a change; the shell additionally refreshes
/// [notificationCenter], announces newly arrived notifications (doctor booked, report delivered,
/// pharmacy bill, ...) with a SnackBar whose View action opens the right tab, and badges the
/// Bills tab with the number of unpaid bills.
///
/// Tabs are built the first time they are opened and then kept alive, so switching
/// tabs never reloads data or loses scroll position. The switch itself is a gentle
/// Material "fade-through" (the leaving tab fades out while the arriving tab fades in
/// and settles up a few pixels); offstage tabs have their animations paused with
/// [TickerMode]. Every tab is wrapped in the same fixed set of widgets in every
/// state, so a tab's Element — and its loaded data and scroll offset — is preserved
/// across switches. The transition collapses to an instant swap when the platform
/// requests reduced motion.
class HomeShell extends StatefulWidget {
  final int initialIndex;

  const HomeShell({super.key, this.initialIndex = 0});

  @override
  State<HomeShell> createState() => _HomeShellState();
}

class _HomeShellState extends State<HomeShell>
    with SingleTickerProviderStateMixin, LiveRefreshMixin<HomeShell> {
  /// Index of the Bills tab.
  static const int billsIndex = 3;
  static const int recordsIndex = 0;
  static const int symptomsIndex = 1;
  static const int ordersIndex = 2;

  static const List<NavigationDestination> _destinations = <NavigationDestination>[
    NavigationDestination(
      icon: Icon(Icons.folder_shared_outlined),
      selectedIcon: Icon(Icons.folder_shared),
      label: 'Records',
    ),
    NavigationDestination(
      icon: Icon(Icons.healing_outlined),
      selectedIcon: Icon(Icons.healing),
      label: 'Symptoms',
    ),
    NavigationDestination(
      icon: Icon(Icons.medical_services_outlined),
      selectedIcon: Icon(Icons.medical_services),
      label: 'Care & Orders',
    ),
    NavigationDestination(
      icon: Icon(Icons.receipt_long_outlined),
      selectedIcon: Icon(Icons.receipt_long),
      label: 'Bills',
    ),
    NavigationDestination(
      icon: Icon(Icons.person_outline),
      selectedIcon: Icon(Icons.person),
      label: 'Profile',
    ),
  ];

  // Constant, shared "no motion" animations for settled / hidden tabs, so swapping
  // them in never rebuilds a tab's subtree.
  static const Animation<double> _shown = AlwaysStoppedAnimation<double>(1);
  static const Animation<double> _hidden = AlwaysStoppedAnimation<double>(0);
  static const Animation<Offset> _noSlide = AlwaysStoppedAnimation<Offset>(Offset.zero);
  static const Animation<double> _noScale = AlwaysStoppedAnimation<double>(1);

  late int _index;
  late int _previousIndex;
  late final List<bool> _built;

  late final AnimationController _switch;
  late final Animation<double> _incomingFade;
  late final Animation<Offset> _incomingSlide;
  late final Animation<double> _incomingScale;
  late final Animation<double> _outgoingFade;

  int _unpaidBills = 0;

  @override
  void initState() {
    super.initState();
    _index = widget.initialIndex.clamp(0, _destinations.length - 1);
    _previousIndex = _index;
    _built = List<bool>.generate(_destinations.length, (i) => i == _index);

    _switch = AnimationController(vsync: this, duration: Motion.medium, value: 1)
      ..addStatusListener(_onSwitchStatus);
    _incomingFade = CurvedAnimation(
      parent: _switch,
      curve: const Interval(0.30, 1, curve: Motion.emphasizedDecelerate),
    );
    _incomingSlide = Tween<Offset>(begin: const Offset(0, 0.02), end: Offset.zero)
        .animate(CurvedAnimation(parent: _switch, curve: Motion.emphasizedDecelerate));
    _incomingScale = Tween<double>(begin: 0.98, end: 1)
        .animate(CurvedAnimation(parent: _switch, curve: Motion.emphasizedDecelerate));
    _outgoingFade = Tween<double>(begin: 1, end: 0)
        .animate(CurvedAnimation(parent: _switch, curve: const Interval(0, 0.45, curve: Motion.emphasizedAccelerate)));

    notificationCenter.reset();
    notificationCenter.openTarget = _openTarget;
    unawaited(liveSync.start());
    unawaited(_checkBills());
    unawaited(notificationCenter.refresh()); // baseline: never announced
  }

  @override
  Future<void> reloadSilently() => Future.wait<void>(<Future<void>>[_checkBills(), _checkNotifications()]);

  /// Fetches the bills and updates the unpaid badge of the Bills tab.
  Future<void> _checkBills() async {
    final List<PharmacyBill> bills;
    try {
      bills = await apiService.getBills();
    } on ApiException {
      return;
    }
    if (!mounted) return;
    setState(() => _unpaidBills = bills.where((bill) => !bill.isPaid).length);
  }

  /// Refreshes the notifications and announces the ones that just arrived.
  Future<void> _checkNotifications() async {
    final arrived = await notificationCenter.refresh();
    if (!mounted || arrived.isEmpty) return;
    final AppNotification newest = arrived.first; // the server lists newest first
    final message = arrived.length == 1 ? newest.title : '${newest.title} (+${arrived.length - 1} more)';
    final messenger = ScaffoldMessenger.maybeOf(context);
    messenger?.hideCurrentSnackBar();
    messenger?.showSnackBar(
      SnackBar(
        key: const Key('notification-snackbar'),
        content: Row(
          children: [
            Icon(newest.icon, color: Palette.sky, size: 20),
            const SizedBox(width: 10),
            Expanded(child: Text(message)),
          ],
        ),
        duration: const Duration(seconds: 6),
        persist: false,
        action: SnackBarAction(
          label: 'View',
          textColor: Palette.sky,
          onPressed: () => notificationCenter.open(newest),
        ),
      ),
    );
  }

  /// Opens a notification target: `appointments`, `orders`, `records/{id}` or `bills/{id}`.
  /// Any screen pushed on top of the shell is closed first.
  void _openTarget(String target) {
    if (!mounted) return;
    final parts = target.split('/');
    final navigator = Navigator.of(context);
    navigator.popUntil((route) => route.isFirst);
    switch (parts.first) {
      case 'appointments':
        _select(symptomsIndex);
      case 'orders':
        _select(ordersIndex);
      case 'bills':
        _select(billsIndex);
      case 'records':
        _select(recordsIndex);
        final id = parts.length > 1 ? int.tryParse(parts[1]) : null;
        if (id != null) {
          navigator.push<void>(MaterialPageRoute<void>(builder: (_) => RecordDetailScreen(recordId: id)));
        }
    }
  }

  void _onSwitchStatus(AnimationStatus status) {
    // When the fade-through finishes, drop the tab we left offstage (keeping it alive).
    if (status == AnimationStatus.completed && mounted && _previousIndex != _index) {
      setState(() => _previousIndex = _index);
    }
  }

  @override
  void dispose() {
    liveSync.stop();
    if (notificationCenter.openTarget == _openTarget) notificationCenter.openTarget = null;
    notificationCenter.reset();
    _switch.dispose();
    super.dispose();
  }

  void _select(int index) {
    if (index == _index) return;
    final reduceMotion = MediaQuery.maybeOf(context)?.disableAnimations ?? false;
    setState(() {
      _previousIndex = reduceMotion ? index : _index;
      _index = index;
      _built[index] = true;
    });
    if (reduceMotion) {
      _switch.value = 1;
    } else {
      _switch.forward(from: 0);
    }
  }

  Widget _buildTab(int index) {
    switch (index) {
      case 0:
        return const RecordsListScreen();
      case 1:
        return const SymptomsScreen();
      case 2:
        return const OrdersCentersScreen();
      case billsIndex:
        return const BillsScreen();
      default:
        return const ProfileScreen();
    }
  }

  Widget _buildLayer(int index, bool transitioning) {
    final isCurrent = index == _index;
    final isOutgoing = transitioning && index == _previousIndex;
    // The tab is painted only while it is the current tab or the one fading out
    // during a switch. Everything else is Offstage: kept alive (so data and scroll
    // survive) but skipped by layout, painting, hit-testing and semantics — exactly
    // as the previous IndexedStack behaved.
    final onstage = isCurrent || isOutgoing;

    Animation<double> opacity;
    Animation<Offset> slide = _noSlide;
    Animation<double> scale = _noScale;
    if (transitioning && isCurrent) {
      opacity = _incomingFade;
      slide = _incomingSlide;
      scale = _incomingScale;
    } else if (isOutgoing) {
      opacity = _outgoingFade;
    } else {
      opacity = isCurrent ? _shown : _hidden;
    }

    // The wrapper widget types below are identical for every tab in every state,
    // so each tab's Element (and its screen State, scroll position and loaded data)
    // survives the switch; only the driving animations and flags change.
    return Offstage(
      offstage: !onstage,
      child: TickerMode(
        enabled: isCurrent,
        child: IgnorePointer(
          ignoring: !isCurrent,
          child: FadeTransition(
            opacity: opacity,
            child: SlideTransition(
              position: slide,
              child: ScaleTransition(
                scale: scale,
                child: _built[index] ? _buildTab(index) : const SizedBox.shrink(),
              ),
            ),
          ),
        ),
      ),
    );
  }

  /// The Bills destination, badged with the number of unpaid bills.
  Widget _billsDestination() {
    final base = _destinations[billsIndex];
    final count = _unpaidBills;
    Widget badged(Widget icon) => Badge(
          isLabelVisible: count > 0,
          backgroundColor: Palette.warning,
          label: Text(count > 9 ? '9+' : '$count'),
          child: icon,
        );
    return NavigationDestination(
      icon: badged(base.icon),
      selectedIcon: badged(base.selectedIcon ?? base.icon),
      label: base.label,
      tooltip: count > 0 ? 'Bills, $count unpaid' : null,
    );
  }

  @override
  Widget build(BuildContext context) {
    final reduceMotion = MediaQuery.maybeOf(context)?.disableAnimations ?? false;
    final transitioning = !reduceMotion && _previousIndex != _index && !_switch.isCompleted;

    return Scaffold(
      body: Stack(
        fit: StackFit.expand,
        children: <Widget>[
          for (var i = 0; i < _destinations.length; i++) _buildLayer(i, transitioning),
        ],
      ),
      bottomNavigationBar: NavigationBar(
        selectedIndex: _index,
        onDestinationSelected: _select,
        labelBehavior: NavigationDestinationLabelBehavior.alwaysShow,
        destinations: <Widget>[
          for (var i = 0; i < _destinations.length; i++)
            if (i == billsIndex) _billsDestination() else _destinations[i],
        ],
      ),
    );
  }
}
