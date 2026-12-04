import 'dart:async';

import 'package:flutter/foundation.dart';

import '../models/app_notification.dart';
import 'api_service.dart';

/// Opens the part of the app a notification points to (set by the home shell).
typedef NotificationTargetOpener = void Function(String target);

/// The signed-in patient's notifications, shared by the bell, the list screen and the home shell.
///
/// [refresh] is called on start and on every live update; it returns the unread notifications
/// that arrived since the previous refresh (never the first batch of a session), so the home
/// shell can announce them.
class NotificationCenter extends ChangeNotifier {
  List<AppNotification> _items = const <AppNotification>[];
  int _unread = 0;
  bool _loaded = false;
  Set<int>? _known;

  /// Set by the home shell while it is on screen.
  NotificationTargetOpener? openTarget;

  List<AppNotification> get items => _items;
  int get unreadCount => _unread;
  bool get isLoaded => _loaded;

  /// Fetches the feed. Errors are swallowed (the previous list stays) and yield no arrivals.
  Future<List<AppNotification>> refresh() async {
    final NotificationFeed feed;
    try {
      feed = await apiService.getNotifications();
    } on ApiException {
      return const <AppNotification>[];
    }
    final known = _known;
    final arrived = known == null
        ? const <AppNotification>[]
        : feed.notifications.where((n) => !n.read && !known.contains(n.id)).toList();
    _known = <int>{...?known, for (final n in feed.notifications) n.id};
    _items = feed.notifications;
    _unread = feed.unreadCount;
    _loaded = true;
    notifyListeners();
    return arrived;
  }

  /// Marks one notification read (optimistically) and tells the server.
  Future<void> markRead(AppNotification notification) async {
    if (notification.read) return;
    _items = <AppNotification>[
      for (final n in _items) n.id == notification.id ? n.markedRead() : n,
    ];
    _unread = _unread > 0 ? _unread - 1 : 0;
    notifyListeners();
    try {
      _unread = await apiService.markNotificationsRead(ids: <int>[notification.id]);
      notifyListeners();
    } on ApiException {
      // The next refresh restores the server's view.
    }
  }

  Future<void> markAllRead() async {
    if (_unread == 0) return;
    _items = <AppNotification>[for (final n in _items) n.read ? n : n.markedRead()];
    _unread = 0;
    notifyListeners();
    try {
      _unread = await apiService.markNotificationsRead();
      notifyListeners();
    } on ApiException {
      // The next refresh restores the server's view.
    }
  }

  /// Marks [notification] read and opens its target.
  void open(AppNotification notification) {
    unawaited(markRead(notification));
    final target = notification.target;
    if (target != null) openTarget?.call(target);
  }

  /// Forgets everything (sign-out / new session).
  void reset() {
    _items = const <AppNotification>[];
    _unread = 0;
    _loaded = false;
    _known = null;
    notifyListeners();
  }
}

/// The app-wide notification state (a variable so tests can install a fresh one).
NotificationCenter notificationCenter = NotificationCenter();
