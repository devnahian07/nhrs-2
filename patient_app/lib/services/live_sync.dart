import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:flutter/widgets.dart';

import 'api_service.dart';

typedef LiveStampFetcher = Future<String> Function();

class LiveSync extends ChangeNotifier with WidgetsBindingObserver implements ValueListenable<int> {
  LiveSync({
    LiveStampFetcher? fetchStamp,
    this.interval = defaultInterval,
    this.observeLifecycle = true,
  }) : _fetchStamp = fetchStamp ?? (() => apiService.getLiveStamp());

  static const Duration defaultInterval = Duration(seconds: 6);

  final Duration interval;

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

  int _session = 0;

  @override
  int get value => _generation;

  bool get isRunning => _running;

  bool get isPolling => _timer?.isActive ?? false;

  String? get lastStamp => _lastStamp;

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

LiveSync liveSync = LiveSync();

mixin LiveRefreshMixin<T extends StatefulWidget> on State<T> {
  ValueListenable<int>? _liveSource;
  bool _liveBusy = false;
  bool _livePending = false;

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
        } on Object catch (_) {}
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
