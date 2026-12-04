import 'dart:async';

import 'package:flutter/material.dart';

import '../models/app_notification.dart';
import '../models/medical_record.dart';
import '../services/notification_center.dart';
import '../theme/palette.dart';
import '../widgets/fade_slide_in.dart';

/// App-bar bell with the unread count; opens [NotificationsScreen].
class NotificationBell extends StatelessWidget {
  const NotificationBell({super.key});

  @override
  Widget build(BuildContext context) {
    return ListenableBuilder(
      listenable: notificationCenter,
      builder: (context, _) {
        final count = notificationCenter.unreadCount;
        return IconButton(
          key: const Key('notification-bell'),
          tooltip: count > 0 ? 'Notifications, $count unread' : 'Notifications',
          onPressed: () => Navigator.of(context).push<void>(
            MaterialPageRoute<void>(builder: (_) => const NotificationsScreen()),
          ),
          icon: Badge(
            isLabelVisible: count > 0,
            backgroundColor: Palette.error,
            label: Text(count > 9 ? '9+' : '$count'),
            child: Icon(count > 0 ? Icons.notifications_active_outlined : Icons.notifications_none_outlined),
          ),
        );
      },
    );
  }
}

/// Every notification, newest first. Tapping one marks it read and opens what it is about.
class NotificationsScreen extends StatefulWidget {
  const NotificationsScreen({super.key});

  @override
  State<NotificationsScreen> createState() => _NotificationsScreenState();
}

class _NotificationsScreenState extends State<NotificationsScreen> {
  @override
  void initState() {
    super.initState();
    unawaited(notificationCenter.refresh());
  }

  @override
  Widget build(BuildContext context) {
    return ListenableBuilder(
      listenable: notificationCenter,
      builder: (context, _) {
        final items = notificationCenter.items;
        return Scaffold(
          appBar: AppBar(
            title: const Text('Notifications'),
            actions: [
              if (notificationCenter.unreadCount > 0)
                TextButton(
                  key: const Key('notifications-read-all'),
                  onPressed: notificationCenter.markAllRead,
                  child: const Text('Mark all read'),
                ),
            ],
          ),
          body: RefreshIndicator(
            onRefresh: notificationCenter.refresh,
            child: !notificationCenter.isLoaded
                ? const LoadingView(message: 'Loading notifications...')
                : items.isEmpty
                    ? const StateMessageView(
                        icon: Icons.notifications_none_outlined,
                        title: 'No notifications yet',
                        message: 'Bookings, reports, prescriptions and bills will show up here.',
                      )
                    : ListView.separated(
                        physics: const AlwaysScrollableScrollPhysics(parent: BouncingScrollPhysics()),
                        padding: const EdgeInsets.symmetric(vertical: 8),
                        itemCount: items.length,
                        separatorBuilder: (context, index) => const Divider(height: 1, indent: 72),
                        itemBuilder: (context, index) => FadeSlideIn.staggered(
                          key: ValueKey<int>(items[index].id),
                          index: index,
                          child: _NotificationTile(notification: items[index]),
                        ),
                      ),
          ),
        );
      },
    );
  }
}

class _NotificationTile extends StatelessWidget {
  final AppNotification notification;

  const _NotificationTile({required this.notification});

  @override
  Widget build(BuildContext context) {
    final unread = !notification.read;
    final body = notification.body;
    return Material(
      color: unread ? Palette.ice.withValues(alpha: 0.45) : Colors.transparent,
      child: InkWell(
        key: Key('notification-${notification.id}'),
        onTap: () => notificationCenter.open(notification),
        child: Padding(
          padding: const EdgeInsets.fromLTRB(16, 12, 16, 12),
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              CircleAvatar(
                radius: 20,
                backgroundColor: unread ? Palette.blue : Palette.surfaceMuted,
                foregroundColor: unread ? Colors.white : Palette.navy,
                child: Icon(notification.icon, size: 20),
              ),
              const SizedBox(width: 14),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      notification.title,
                      style: TextStyle(
                        color: Palette.text,
                        fontSize: 14.5,
                        height: 1.3,
                        fontWeight: unread ? FontWeight.w700 : FontWeight.w500,
                      ),
                    ),
                    if (body != null) ...[
                      const SizedBox(height: 3),
                      Text(body, style: const TextStyle(color: Palette.textMuted, fontSize: 13, height: 1.35)),
                    ],
                    const SizedBox(height: 4),
                    Text(
                      '${notification.kindLabel} · ${formatDateTimeLabel(notification.createdAt)}',
                      style: const TextStyle(color: Palette.textFaint, fontSize: 12),
                    ),
                  ],
                ),
              ),
              if (unread)
                const Padding(
                  padding: EdgeInsets.only(left: 8, top: 6),
                  child: CircleAvatar(radius: 4, backgroundColor: Palette.blue),
                ),
            ],
          ),
        ),
      ),
    );
  }
}
