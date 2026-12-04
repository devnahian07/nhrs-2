import 'package:flutter/material.dart';

/// NHRS brand palette: #03045E, #0077B6, #00B4D8, #90E0EF, #CAF0F8, used as accents on a
/// light Material surface (the same clinical theme as the staff web portal).
class Palette {
  Palette._();

  static const Color navy = Color(0xFF03045E);
  static const Color blue = Color(0xFF0077B6);
  static const Color cyan = Color(0xFF00B4D8);
  static const Color sky = Color(0xFF90E0EF);
  static const Color ice = Color(0xFFCAF0F8);

  // Neutral Material surfaces and text, so the blues stay accents.
  static const Color background = Color(0xFFF5F8FA);
  static const Color surface = Colors.white;
  static const Color surfaceMuted = Color(0xFFEFF4F7);
  static const Color divider = Color(0xFFE2E8EE);
  static const Color fieldBorder = Color(0xFFCFD8DE);
  static const Color text = Color(0xFF1C1D24);
  static const Color textMuted = Color(0xFF5F6170);
  static const Color textFaint = Color(0xFF8A8D99);

  // Integrity status colours stay green/red so their meaning is unmistakable.
  static const Color verified = Color(0xFF2E7D32);
  static const Color verifiedContainer = Color(0xFFE8F5E9);
  static const Color tampered = Color(0xFFC62828);
  static const Color tamperedContainer = Color(0xFFFDECEA);
  static const Color error = Color(0xFFB3261E);

  // Pending / attention states (awaiting assignment, urgent procedures, ordered tests).
  static const Color warning = Color(0xFF9A5B00);
  static const Color warningContainer = Color(0xFFFFF3DC);

  // Translucent brand tints used for badges and icon tiles.
  static const Color cyanTint = Color(0x3300B4D8);
  static const Color skyTint = Color(0x9990E0EF);
  static const Color navyTint = Color(0x1A03045E);
}

/// Motion tokens (Material 3 "emphasized" style easing).
class Motion {
  Motion._();

  static const Duration short = Duration(milliseconds: 200);
  static const Duration medium = Duration(milliseconds: 320);
  static const Duration long = Duration(milliseconds: 480);
  static const Curve emphasized = Curves.easeOutCubic;
  static const Curve standard = Curves.easeInOutCubic;

  // Material 3 "emphasized" accelerate / decelerate pair. Decelerate (fast in,
  // gentle settle) drives entrances, page and tab transitions; accelerate
  // (gentle start, quick exit) drives the matching outgoing fade. Additive only.
  static const Curve emphasizedDecelerate = Cubic(0.05, 0.7, 0.1, 1.0);
  static const Curve emphasizedAccelerate = Cubic(0.3, 0.0, 0.8, 0.15);
}

/// Badge colours and icon for each medical record type.
class RecordTypeStyle {
  final String label;
  final IconData icon;
  final Color background;
  final Color foreground;

  const RecordTypeStyle(this.label, this.icon, this.background, this.foreground);

  static RecordTypeStyle of(String recordType, {String? label}) {
    switch (recordType) {
      case 'prescription':
        return RecordTypeStyle(label ?? 'Prescription', Icons.medication_outlined, Palette.ice, Palette.blue);
      case 'lab_report':
        return RecordTypeStyle(label ?? 'Lab Report', Icons.science_outlined, Palette.skyTint, Palette.navy);
      case 'scan':
        return RecordTypeStyle(label ?? 'Scan', Icons.document_scanner_outlined, Palette.cyanTint, Palette.navy);
      case 'diagnostic_image':
        return RecordTypeStyle(
            label ?? 'Diagnostic Image', Icons.image_search_outlined, Palette.navyTint, Palette.navy);
      default:
        return RecordTypeStyle(
            label ?? 'Document', Icons.description_outlined, Palette.surfaceMuted, Palette.textMuted);
    }
  }
}

/// Colour + icon pairing for a status pill (appointments, orders, surgeries, dispensing).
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
  static const StatusTone info = StatusTone(Palette.ice, Palette.blue, Icons.info_outline);

  /// pending_assignment -> assigned -> in_consultation -> completed
  static StatusTone appointment(String status) {
    switch (status) {
      case 'pending_assignment':
        return pending;
      case 'assigned':
        return const StatusTone(Palette.ice, Palette.blue, Icons.assignment_ind_outlined);
      case 'in_consultation':
        return const StatusTone(Palette.cyanTint, Palette.navy, Icons.medical_services_outlined);
      case 'completed':
        return const StatusTone(Palette.verifiedContainer, Palette.verified, Icons.check_circle_outline);
      default:
        return neutral;
    }
  }

  /// ordered -> completed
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

  /// elective / urgent / emergency
  static StatusTone surgeryUrgency(String urgency) {
    switch (urgency) {
      case 'elective':
        return const StatusTone(Palette.ice, Palette.blue, Icons.event_available_outlined);
      case 'urgent':
        return const StatusTone(Palette.warningContainer, Palette.warning, Icons.priority_high_rounded);
      case 'emergency':
        return const StatusTone(Palette.tamperedContainer, Palette.tampered, Icons.emergency_outlined);
      default:
        return neutral;
    }
  }

  /// recommended -> scheduled -> completed
  static StatusTone surgeryStatus(String status) {
    switch (status) {
      case 'recommended':
        return const StatusTone(Palette.surfaceMuted, Palette.navy, Icons.assignment_outlined);
      case 'scheduled':
        return const StatusTone(Palette.cyanTint, Palette.navy, Icons.calendar_month_outlined);
      case 'completed':
        return const StatusTone(Palette.verifiedContainer, Palette.verified, Icons.check_circle_outline);
      default:
        return neutral;
    }
  }

  /// Pharmacy bill: paid (green) / unpaid (amber).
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
