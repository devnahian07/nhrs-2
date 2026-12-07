import 'package:flutter/material.dart';

class Palette {
  Palette._();

  static const Color blue = Color(0xFF0061A4);
  static const Color sky = Color(0xFFA9C9E6);
  static const Color accentTint = Color(0xFFE3ECF5);

  static const Color background = Color(0xFFF5F7FA);
  static const Color surface = Colors.white;
  static const Color surfaceMuted = Color(0xFFECEFF4);
  static const Color divider = Color(0x14111827);
  static const Color fieldBorder = Color(0x29111827);
  static const Color text = Color(0xFF111827);
  static const Color textMuted = Color(0xFF4B5565);
  static const Color textFaint = Color(0xFF6B7487);

  static const Color verified = Color(0xFF16793A);
  static const Color verifiedContainer = Color(0xFFE7F2EB);
  static const Color tampered = Color(0xFFC62828);
  static const Color tamperedContainer = Color(0xFFFBEAEA);
  static const Color error = Color(0xFFC62828);

  static const Color warning = Color(0xFF7A5200);
  static const Color warningContainer = Color(0xFFF7F0E1);

  static const String mono = 'monospace';
}

class Motion {
  Motion._();

  static const Duration short = Duration(milliseconds: 200);
  static const Duration medium = Duration(milliseconds: 300);
  static const Duration long = Duration(milliseconds: 480);
  static const Curve emphasized = Curves.easeOutCubic;
  static const Curve standard = Curves.easeInOutCubic;

  static const Curve emphasizedDecelerate = Cubic(0.05, 0.7, 0.1, 1.0);
  static const Curve emphasizedAccelerate = Cubic(0.3, 0.0, 0.8, 0.15);
}

class RecordTypeStyle {
  final String label;
  final IconData icon;
  final Color background;
  final Color foreground;

  const RecordTypeStyle(this.label, this.icon, this.background, this.foreground);

  static RecordTypeStyle of(String recordType, {String? label}) {
    switch (recordType) {
      case 'prescription':
        return RecordTypeStyle(label ?? 'Prescription', Icons.medication_outlined, Palette.surfaceMuted, Palette.textMuted);
      case 'lab_report':
        return RecordTypeStyle(label ?? 'Lab report', Icons.science_outlined, Palette.surfaceMuted, Palette.textMuted);
      case 'scan':
        return RecordTypeStyle(label ?? 'Scan', Icons.document_scanner_outlined, Palette.surfaceMuted, Palette.textMuted);
      case 'diagnostic_image':
        return RecordTypeStyle(
            label ?? 'Diagnostic image', Icons.image_search_outlined, Palette.surfaceMuted, Palette.textMuted);
      default:
        return RecordTypeStyle(
            label ?? 'Document', Icons.description_outlined, Palette.surfaceMuted, Palette.textMuted);
    }
  }
}

class StatusTone {
  final Color background;
  final Color foreground;
  final IconData icon;

  const StatusTone(this.background, this.foreground, this.icon);

  static const StatusTone neutral = StatusTone(Palette.surfaceMuted, Palette.textMuted, Icons.info_outline);
  static const StatusTone pending =
      StatusTone(Palette.warningContainer, Palette.warning, Icons.hourglass_top_rounded);
  static const StatusTone success = StatusTone(Palette.verifiedContainer, Palette.verified, Icons.task_alt);
  static const StatusTone danger =
      StatusTone(Palette.tamperedContainer, Palette.tampered, Icons.priority_high_rounded);
  static const StatusTone info = StatusTone(Palette.surfaceMuted, Palette.textMuted, Icons.info_outline);

  static StatusTone appointment(String status) {
    switch (status) {
      case 'pending_assignment':
        return pending;
      case 'assigned':
        return const StatusTone(Palette.surfaceMuted, Palette.textMuted, Icons.assignment_ind_outlined);
      case 'in_consultation':
        return const StatusTone(Palette.surfaceMuted, Palette.text, Icons.medical_services_outlined);
      case 'completed':
        return const StatusTone(Palette.verifiedContainer, Palette.verified, Icons.check_circle_outline);
      default:
        return neutral;
    }
  }

  static StatusTone diagnosticOrder(String status) {
    switch (status) {
      case 'ordered':
        return const StatusTone(Palette.warningContainer, Palette.warning, Icons.pending_actions_outlined);
      case 'completed':
        return const StatusTone(Palette.verifiedContainer, Palette.verified, Icons.assignment_turned_in_outlined);
      default:
        return neutral;
    }
  }

  static StatusTone surgeryUrgency(String urgency) {
    switch (urgency) {
      case 'elective':
        return const StatusTone(Palette.surfaceMuted, Palette.textMuted, Icons.event_available_outlined);
      case 'urgent':
        return const StatusTone(Palette.warningContainer, Palette.warning, Icons.priority_high_rounded);
      case 'emergency':
        return const StatusTone(Palette.tamperedContainer, Palette.tampered, Icons.emergency_outlined);
      default:
        return neutral;
    }
  }

  static StatusTone surgeryStatus(String status) {
    switch (status) {
      case 'recommended':
        return const StatusTone(Palette.surfaceMuted, Palette.text, Icons.assignment_outlined);
      case 'scheduled':
        return const StatusTone(Palette.surfaceMuted, Palette.text, Icons.calendar_month_outlined);
      case 'completed':
        return const StatusTone(Palette.verifiedContainer, Palette.verified, Icons.check_circle_outline);
      default:
        return neutral;
    }
  }

  static StatusTone bill(bool isPaid) {
    return isPaid
        ? const StatusTone(Palette.verifiedContainer, Palette.verified, Icons.check_circle_outline)
        : const StatusTone(Palette.warningContainer, Palette.warning, Icons.schedule_rounded);
  }

  static StatusTone dispensed(bool isDispensed) {
    return isDispensed
        ? const StatusTone(Palette.verifiedContainer, Palette.verified, Icons.check_circle_outline)
        : const StatusTone(Palette.warningContainer, Palette.warning, Icons.local_pharmacy_outlined);
  }
}
