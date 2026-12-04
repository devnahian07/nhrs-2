import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:flutter/widgets.dart';

import 'api_service.dart';

/// Returns the server's current change stamp for the signed-in patient.
typedef LiveStampFetcher = Future<String> Function();

/// Keeps every screen up to date without manual refreshes.
///
/// While started (the patient is signed in and the home shell is on screen) it polls
/// `GET /api/patients/me/live` every [interval]. The first stamp of a session is only
/// remembered; every later stamp that differs from the previous one bumps [value] (a
/// "generation" counter) and notifies listeners, which reload their data silently.
///
/// * Polling pauses while the app is in the background and runs immediately on resume.
/// * Network errors are swallowed: the next tick simply tries again.
/// * A 401 (session ended) stops polling; [stop] is also called when the home shell goes away
///   (sign-out, session expiry), which forgets the last stamp.
class LiveSync extends ChangeNotifier with WidgetsBindingObserver implements ValueListenable<int> {
  LiveSync({
    LiveStampFetcher? fetchStamp,
    this.interval = defaultInterval,
    this.observeLifecycle = true,
  }) : _fetchStamp = fetchStamp ?? (() => apiService.getLiveStamp());

  static const Duration defaultInterval = Duration(seconds: 6);

  /// Time between two polls while the app is in the foreground.
  final Duration interval;

  /// Whether to follow the app lifecycle (pause in background). Plain unit tests that run
  /// without a [WidgetsBinding] pass false.
  final bool observeLifecycle;

  final LiveStampFetcher _fetchStamp;

  Timer? _timer;
  int _generation = 0;
  String? _lastStamp;
  bool _running = false;
  bool _foreground = true;
  bool _inFlight = false;
  bool _observing = false;
  bool _disposed = false;

  /// Bumped by [start] and [stop] so a poll that started in an earlier session is ignored.
  int _session = 0;

  @override
  int get value => _generation;

  /// True between [start] and [stop].
  bool get isRunning => _running;

  /// True while a periodic timer is armed (running and in the foreground).
  bool get isPolling => _timer?.isActive ?? false;

  /// The last stamp seen in this session, or null before the first successful poll.
  String? get lastStamp => _lastStamp;

  /// Starts polling (no-op when already running). The returned future completes when the
  /// initial poll, which records the baseline stamp, has finished.
  Future<void> start() {
    if (_disposed || _running) return Future<void>.value();
    _running = true;
    _session++;
    _lastStamp = null;
    if (observeLifecycle) {
      final binding = WidgetsBinding.instance;
      binding.addObserver(this);
      _observing = true;
      final state = binding.lifecycleState;
      _foreground = state == null || state == AppLifecycleState.resumed || state == AppLifecycleState.inactive;
    } else {
      _foreground = true;
    }
    if (!_foreground) return Future<void>.value();
    _arm();
    return checkNow();
  }

  /// Stops polling and forgets the last stamp, so the next [start] begins a fresh baseline.
  void stop() {
    _running = false;
    _session++;
    _lastStamp = null;
    _disarm();
    if (_observing) {
      WidgetsBinding.instance.removeObserver(this);
      _observing = false;
    }
  }

  /// Polls once right now. Returns true when a change was detected (and listeners notified).
  /// Overlapping calls are dropped; errors are swallowed.
  Future<bool> checkNow() async {
    if (!_running || _inFlight) return false;
    final session = _session;
    _inFlight = true;
    String stamp;
    try {
      stamp = await _fetchStamp();
    } on ApiException catch (error) {
      if (error.isUnauthorized && session == _session) stop();
      return false;
    } on Object {
      return false;
    } finally {
      _inFlight = false;
    }
    if (!_running || session != _session || _disposed) return false;
    final previous = _lastStamp;
    _lastStamp = stamp;
    if (previous == null || previous == stamp) return false;
    _generation++;
    notifyListeners();
    return true;
  }

  void _arm() {
    _timer?.cancel();
    _timer = Timer.periodic(interval, (_) => checkNow());
  }

  void _disarm() {
    _timer?.cancel();
    _timer = null;
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (!_running) return;
    switch (state) {
      case AppLifecycleState.resumed:
        final wasBackground = !_foreground;
        _foreground = true;
        if (wasBackground || !isPolling) {
          _arm();
          unawaited(checkNow());
        }
      case AppLifecycleState.inactive:
        // Briefly obscured (dialog, app switcher, notification shade): keep polling.
        break;
      case AppLifecycleState.hidden:
      case AppLifecycleState.paused:
      case AppLifecycleState.detached:
        _foreground = false;
        _disarm();
    }
  }

  @override
  void dispose() {
    stop();
    _disposed = true;
    super.dispose();
  }
}

/// The app-wide live-update source. The home shell starts it after sign-in and stops it when
/// it is disposed; screens listen to it through [LiveRefreshMixin].
LiveSync liveSync = LiveSync();

/// Reloads a screen's data silently whenever [liveSync] reports a change.
///
/// Changes that arrive while a reload is still running are coalesced into one more reload
/// once it finishes, so a burst of updates never queues up requests.
mixin LiveRefreshMixin<T extends StatefulWidget> on State<T> {
  ValueListenable<int>? _liveSource;
  bool _liveBusy = false;
  bool _livePending = false;

  /// Refetches the screen's data without showing a loading state and without surfacing
  /// errors (the current data simply stays on screen).
  Future<void> reloadSilently();

  @override
  void initState() {
    super.initState();
    final source = liveSync;
    _liveSource = source;
    source.addListener(_onLiveChange);
  }

  void _onLiveChange() {
    if (!mounted) return;
    if (_liveBusy) {
      _livePending = true;
      return;
    }
    unawaited(_runLiveReload());
  }

  Future<void> _runLiveReload() async {
    _liveBusy = true;
    try {
      do {
        _livePending = false;
        try {
          await reloadSilently();
        } on Object {
          // A failed background refresh keeps the data already on screen.
        }
      } while (_livePending && mounted);
    } finally {
      _liveBusy = false;
    }
  }

  @override
  void dispose() {
    _liveSource?.removeListener(_onLiveChange);
    _liveSource = null;
    super.dispose();
  }
}
