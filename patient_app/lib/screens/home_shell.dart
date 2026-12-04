import 'package:flutter/material.dart';

import '../theme/palette.dart';
import 'orders_centers_screen.dart';
import 'profile_screen.dart';
import 'records_list_screen.dart';
import 'symptoms_screen.dart';

/// Signed-in home: bottom NavigationBar with Records, Symptoms, Care & Orders and Profile.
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

class _HomeShellState extends State<HomeShell> with SingleTickerProviderStateMixin {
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
  }

  void _onSwitchStatus(AnimationStatus status) {
    // When the fade-through finishes, drop the tab we left offstage (keeping it alive).
    if (status == AnimationStatus.completed && mounted && _previousIndex != _index) {
      setState(() => _previousIndex = _index);
    }
  }

  @override
  void dispose() {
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
        destinations: _destinations,
      ),
    );
  }
}
