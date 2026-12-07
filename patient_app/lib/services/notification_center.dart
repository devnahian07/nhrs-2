import 'dart:async';

import 'package:flutter/foundation.dart';

import '../models/app_notification.dart';
import 'api_service.dart';

typedef NotificationTargetOpener = void Function(String target);

class NotificationCenter extends ChangeNotifier {
  List<AppNotification> _items = const <AppNotification>[];
  int _unread = 0;
  bool _loaded = false;
  Set<int>? _known;

  NotificationTargetOpener? openTarget;

  List<AppNotification> get items => _items;
  int get unreadCount => _unread;
  bool get isLoaded => _loaded;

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
    } on ApiException catch (_) {}
  }

  Future<void> markAllRead() async {
    if (_unread == 0) return;
    _items = <AppNotification>[for (final n in _items) n.read ? n : n.markedRead()];
    _unread = 0;
    notifyListeners();
    try {
      _unread = await apiService.markNotificationsRead();
      notifyListeners();
    } on ApiException catch (_) {}
  }

  void open(AppNotification notification) {
    unawaited(markRead(notification));
    final target = notification.target;
    if (target != null) openTarget?.call(target);
  }

  void reset() {
    _items = const <AppNotification>[];
    _unread = 0;
    _loaded = false;
    _known = null;
    notifyListeners();
  }
}

NotificationCenter notificationCenter = NotificationCenter();
