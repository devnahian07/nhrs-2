import 'medical_record.dart';

// ---------------------------------------------------------------------------------------------
// Vocabularies shared with the server (shared/models.py)
// ---------------------------------------------------------------------------------------------

/// Bangladesh working week order used for every chamber schedule.
const List<String> kWeekdays = <String>[
  'Saturday',
  'Sunday',
  'Monday',
  'Tuesday',
  'Wednesday',
  'Thursday',
  'Friday',
];

int weekdaySortKey(String dayOfWeek) {
  final index = kWeekdays.indexWhere((day) => day.toLowerCase() == dayOfWeek.trim().toLowerCase());
  return index < 0 ? kWeekdays.length : index;
}

const Map<String, String> kCenterTypeLabels = {
  'medical_center': 'Medical Center',
  'diagnostic_center': 'Diagnostic Center',
  'pharmacy': 'Pharmacy',
};

String centerTypeLabelFor(String? centerType) {
  if (centerType == null || centerType.trim().isEmpty) return 'Facility';
  return kCenterTypeLabels[centerType] ?? humanizeCode(centerType);
}

/// Medical specialties recognised by the triage engine (shared/symptom_triage.py).
const List<String> kSpecialties = <String>[
  'Cardiologist',
  'Pulmonologist',
  'Neurologist',
  'Gastroenterologist',
  'Dermatologist',
  'Orthopedic Surgeon',
  'ENT Specialist',
  'Pediatrician',
  'General Physician',
];

/// Appointment lifecycle, in order.
const List<String> kAppointmentFlow = <String>[
  'pending_assignment',
  'assigned',
  'in_consultation',
  'completed',
];

const Map<String, String> kAppointmentStatusLabels = {
  'pending_assignment': 'Awaiting Doctor Choice',
  'assigned': 'Doctor Booked',
  'in_consultation': 'In Consultation',
  'completed': 'Completed',
};

const Map<String, String> kDiagnosticOrderStatusLabels = {
  'ordered': 'Ordered',
  'completed': 'Completed',
};

// ---------------------------------------------------------------------------------------------
// Symptom triage
// ---------------------------------------------------------------------------------------------

/// One ranked specialty suggested by the triage engine.
class SpecialtySuggestion {
  final String specialty;
  final int score;
  final List<String> matchedKeywords;
  final String reason;

  const SpecialtySuggestion({
    required this.specialty,
    required this.score,
    required this.reason,
    this.matchedKeywords = const <String>[],
  });

  factory SpecialtySuggestion.fromJson(Map<String, dynamic> json) {
    final specialty = json.readNonEmptyString('specialty') ?? 'General Physician';
    return SpecialtySuggestion(
      specialty: specialty,
      score: json.readInt('score'),
      matchedKeywords: json.readStringList('matched_keywords'),
      reason: json.readNonEmptyString('reason') ?? 'Suggested specialty: $specialty.',
    );
  }
}

/// A day on which a doctor sits in a chamber at a medical or diagnostic center.
class DoctorChamberInfo {
  final int? id;
  final String dayOfWeek;
  final String startTime;
  final String endTime;
  final String? roomOrFloor;
  final int? centerId;
  final String? centerName;
  final String? centerType;
  final String? centerAddress;
  final String? centerPhone;

  const DoctorChamberInfo({
    required this.dayOfWeek,
    required this.startTime,
    required this.endTime,
    this.id,
    this.roomOrFloor,
    this.centerId,
    this.centerName,
    this.centerType,
    this.centerAddress,
    this.centerPhone,
  });

  factory DoctorChamberInfo.fromJson(Map<String, dynamic> json) {
    return DoctorChamberInfo(
      id: json.readIntOrNull('id'),
      dayOfWeek: json.readNonEmptyString('day_of_week') ?? 'Day not set',
      startTime: json.readString('start_time'),
      endTime: json.readString('end_time'),
      roomOrFloor: json.readNonEmptyString('room_or_floor'),
      centerId: json.readIntOrNull('center_id'),
      centerName: json.readNonEmptyString('center_name'),
      centerType: json.readNonEmptyString('center_type'),
      centerAddress: json.readNonEmptyString('center_address'),
      centerPhone: json.readNonEmptyString('center_phone'),
    );
  }

  /// "4:00 PM - 8:00 PM" (falls back to the raw values when they are not HH:MM).
  String get hoursLabel {
    final start = startTime.trim().isEmpty ? '' : formatClockTime(startTime);
    final end = endTime.trim().isEmpty ? '' : formatClockTime(endTime);
    if (start.isEmpty && end.isEmpty) return 'Hours not published';
    if (end.isEmpty) return 'From $start';
    if (start.isEmpty) return 'Until $end';
    return '$start - $end';
  }

  String get centerTypeLabel => centerTypeLabelFor(centerType);

  /// "Sat", "Sun" ...
  String get dayShort => dayOfWeek.length > 3 ? dayOfWeek.substring(0, 3) : dayOfWeek;
}

/// An approved doctor returned by triage or the public doctor directory.
class DoctorSuggestion {
  final int id;
  final String fullName;
  final String? specialty;
  final String? bmdcNumber;
  final String? qualification;
  final int? centerId;
  final String? centerName;
  final String? centerType;
  final String? centerAddress;
  final String? centerPhone;
  final List<DoctorChamberInfo> chambers;

  const DoctorSuggestion({
    required this.id,
    required this.fullName,
    this.specialty,
    this.bmdcNumber,
    this.qualification,
    this.centerId,
    this.centerName,
    this.centerType,
    this.centerAddress,
    this.centerPhone,
    this.chambers = const <DoctorChamberInfo>[],
  });

  factory DoctorSuggestion.fromJson(Map<String, dynamic> json) {
    final chambers = json.readObjectList('chambers', DoctorChamberInfo.fromJson)
      ..sort((a, b) {
        final byDay = weekdaySortKey(a.dayOfWeek).compareTo(weekdaySortKey(b.dayOfWeek));
        return byDay != 0 ? byDay : a.startTime.compareTo(b.startTime);
      });
    return DoctorSuggestion(
      id: json.readInt('id'),
      fullName: json.readNonEmptyString('full_name') ?? 'Doctor',
      specialty: json.readNonEmptyString('specialty'),
      bmdcNumber: json.readNonEmptyString('bmdc_number'),
      qualification: json.readNonEmptyString('qualification'),
      centerId: json.readIntOrNull('center_id'),
      centerName: json.readNonEmptyString('center_name'),
      centerType: json.readNonEmptyString('center_type'),
      centerAddress: json.readNonEmptyString('center_address'),
      centerPhone: json.readNonEmptyString('center_phone'),
      chambers: chambers,
    );
  }

  String get centerTypeLabel => centerTypeLabelFor(centerType);

  String get initials {
    final parts = fullName
        .replaceAll(RegExp(r'^(dr\.?\s+)', caseSensitive: false), '')
        .trim()
        .split(RegExp(r'\s+'))
        .where((part) => part.isNotEmpty)
        .toList();
    if (parts.isEmpty) return 'DR';
    if (parts.length == 1) return parts.first[0].toUpperCase();
    return (parts[0][0] + parts[1][0]).toUpperCase();
  }
}

/// A symptom intake / appointment request (AppointmentResponse).
class AppointmentModel {
  final int id;
  final String symptoms;
  final List<String> suggestedSpecialties;
  final String status;
  final String statusLabel;
  final int? centerId;
  final String? centerName;
  final int? doctorId;
  final String? doctorName;
  final String? doctorSpecialty;
  final DateTime? createdAt;
  final DateTime? assignedAt;
  final DateTime? completedAt;

  const AppointmentModel({
    required this.id,
    required this.symptoms,
    required this.status,
    required this.statusLabel,
    this.suggestedSpecialties = const <String>[],
    this.centerId,
    this.centerName,
    this.doctorId,
    this.doctorName,
    this.doctorSpecialty,
    this.createdAt,
    this.assignedAt,
    this.completedAt,
  });

  factory AppointmentModel.fromJson(Map<String, dynamic> json) {
    final status = json.readNonEmptyString('status') ?? 'pending_assignment';
    return AppointmentModel(
      id: json.readInt('id'),
      symptoms: json.readString('symptoms'),
      suggestedSpecialties: json.readStringList('suggested_specialties'),
      status: status,
      statusLabel: json.readNonEmptyString('status_label') ?? kAppointmentStatusLabels[status] ?? humanizeCode(status),
      centerId: json.readIntOrNull('center_id'),
      centerName: json.readNonEmptyString('center_name'),
      doctorId: json.readIntOrNull('doctor_id'),
      doctorName: json.readNonEmptyString('doctor_name'),
      doctorSpecialty: json.readNonEmptyString('doctor_specialty'),
      createdAt: json.readDateTime('created_at'),
      assignedAt: json.readDateTime('assigned_at'),
      completedAt: json.readDateTime('completed_at'),
    );
  }

  bool get isCompleted => status == 'completed';

  bool get hasDoctor => doctorName != null;

  /// The patient may choose (or change) the doctor until the consultation starts.
  bool get canChooseDoctor => status == 'pending_assignment' || status == 'assigned';

  /// Position in [kAppointmentFlow] (0 = awaiting doctor choice ... 3 = completed).
  int get progressStep {
    final index = kAppointmentFlow.indexOf(status);
    return index < 0 ? 0 : index;
  }
}

/// Response of POST /api/patients/me/symptoms.
class SymptomTriageResponse {
  final AppointmentModel appointment;
  final List<SpecialtySuggestion> suggestedSpecialties;
  final List<DoctorSuggestion> doctors;
  final bool fallbackUsed;
  final String message;

  /// True when the symptoms contain emergency red flags (chest pain, stroke signs, ...).
  final bool emergency;
  final List<String> redFlags;
  final String? emergencyMessage;

  const SymptomTriageResponse({
    required this.appointment,
    required this.suggestedSpecialties,
    required this.doctors,
    required this.fallbackUsed,
    required this.message,
    this.emergency = false,
    this.redFlags = const <String>[],
    this.emergencyMessage,
  });

  factory SymptomTriageResponse.fromJson(Map<String, dynamic> json) {
    return SymptomTriageResponse(
      appointment: AppointmentModel.fromJson(json.readObjectOrNull('appointment') ?? <String, dynamic>{}),
      suggestedSpecialties: json.readObjectList('suggested_specialties', SpecialtySuggestion.fromJson),
      doctors: json.readObjectList('doctors', DoctorSuggestion.fromJson),
      fallbackUsed: json.readBool('fallback_used'),
      message: json.readNonEmptyString('message') ?? 'Your symptoms were recorded. Choose the doctor you want to see.',
      emergency: json.readBool('emergency'),
      redFlags: json.readStringList('red_flags'),
      emergencyMessage: json.readNonEmptyString('emergency_message'),
    );
  }
}

// ---------------------------------------------------------------------------------------------
// Directory & orders
// ---------------------------------------------------------------------------------------------

/// An approved medical center, diagnostic center or pharmacy (MedicalCenterResponse).
class MedicalCenterModel {
  final int id;
  final String name;
  final String centerType;
  final String centerTypeLabel;
  final String address;
  final String? phone;
  final String? email;

  const MedicalCenterModel({
    required this.id,
    required this.name,
    required this.centerType,
    required this.centerTypeLabel,
    required this.address,
    this.phone,
    this.email,
  });

  factory MedicalCenterModel.fromJson(Map<String, dynamic> json) {
    final centerType = json.readNonEmptyString('center_type') ?? 'medical_center';
    return MedicalCenterModel(
      id: json.readInt('id'),
      name: json.readNonEmptyString('name') ?? 'Facility',
      centerType: centerType,
      centerTypeLabel: json.readNonEmptyString('center_type_label') ?? centerTypeLabelFor(centerType),
      address: json.readString('address'),
      phone: json.readNonEmptyString('phone'),
      email: json.readNonEmptyString('email'),
    );
  }

  bool get isPharmacy => centerType == 'pharmacy';
}

/// A diagnostic test ordered by a doctor (DiagnosticOrderResponse).
class DiagnosticOrderModel {
  final int id;
  final String testName;
  final String? instructions;
  final String status;
  final String statusLabel;
  final String? doctorName;
  final String? doctorSpecialty;
  final int? appointmentId;
  final int? resultRecordId;
  final DateTime? createdAt;
  final DateTime? completedAt;

  const DiagnosticOrderModel({
    required this.id,
    required this.testName,
    required this.status,
    required this.statusLabel,
    this.instructions,
    this.doctorName,
    this.doctorSpecialty,
    this.appointmentId,
    this.resultRecordId,
    this.createdAt,
    this.completedAt,
  });

  factory DiagnosticOrderModel.fromJson(Map<String, dynamic> json) {
    final status = json.readNonEmptyString('status') ?? 'ordered';
    return DiagnosticOrderModel(
      id: json.readInt('id'),
      testName: json.readNonEmptyString('test_name') ?? 'Diagnostic test',
      instructions: json.readNonEmptyString('instructions'),
      status: status,
      statusLabel: json.readNonEmptyString('status_label') ?? kDiagnosticOrderStatusLabels[status] ?? humanizeCode(status),
      doctorName: json.readNonEmptyString('doctor_name'),
      doctorSpecialty: json.readNonEmptyString('doctor_specialty'),
      appointmentId: json.readIntOrNull('appointment_id'),
      resultRecordId: json.readIntOrNull('result_record_id'),
      createdAt: json.readDateTime('created_at'),
      completedAt: json.readDateTime('completed_at'),
    );
  }

  bool get isCompleted => status == 'completed';

  bool get hasReport => resultRecordId != null;
}
