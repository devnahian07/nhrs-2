import 'package:flutter/material.dart';

import 'medical_record.dart';

/// An important update for the signed-in patient (NotificationResponse).
///
/// [target] says where the update lives in the app: `appointments`, `orders`, `records/{id}` or
/// `bills/{id}`.
class AppNotification {
  final int id;
  final String kind;
  final String kindLabel;
  final String title;
  final String? body;
  final String? target;
  final DateTime? createdAt;
  final bool read;

  const AppNotification({
    required this.id,
    required this.kind,
    required this.kindLabel,
    required this.title,
    this.body,
    this.target,
    this.createdAt,
    this.read = false,
  });

  factory AppNotification.fromJson(Map<String, dynamic> json) {
    final kind = json.readNonEmptyString('kind') ?? 'update';
    return AppNotification(
      id: json.readInt('id'),
      kind: kind,
      kindLabel: json.readNonEmptyString('kind_label') ?? humanizeCode(kind),
      title: json.readNonEmptyString('title') ?? 'Update',
      body: json.readNonEmptyString('body'),
      target: json.readNonEmptyString('target'),
      createdAt: json.readDateTime('created_at'),
      read: json.readBool('read'),
    );
  }

  AppNotification markedRead() => AppNotification(
        id: id,
        kind: kind,
        kindLabel: kindLabel,
        title: title,
        body: body,
        target: target,
        createdAt: createdAt,
        read: true,
      );

  IconData get icon {
    switch (kind) {
      case 'appointment':
        return Icons.event_available_outlined;
      case 'consultation':
        return Icons.medical_services_outlined;
      case 'test_order':
        return Icons.biotech_outlined;
      case 'report':
        return Icons.description_outlined;
      case 'prescription':
        return Icons.medication_outlined;
      case 'surgery':
        return Icons.healing_outlined;
      case 'bill':
        return Icons.receipt_long_outlined;
      default:
        return Icons.notifications_outlined;
    }
  }
}

/// Response of GET /api/patients/me/notifications.
class NotificationFeed {
  final int unreadCount;
  final List<AppNotification> notifications;

  const NotificationFeed({required this.unreadCount, required this.notifications});

  factory NotificationFeed.fromJson(Map<String, dynamic> json) {
    final items = json.readObjectList('notifications', AppNotification.fromJson);
    return NotificationFeed(
      unreadCount: json.readIntOrNull('unread_count') ?? items.where((n) => !n.read).length,
      notifications: items,
    );
  }
}
