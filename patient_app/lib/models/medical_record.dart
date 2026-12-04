import 'package:intl/intl.dart';

// ---------------------------------------------------------------------------------------------
// Server date/time helpers
// ---------------------------------------------------------------------------------------------

final RegExp _timeZoneSuffix = RegExp(r'(?:[Zz]|[+-]\d{2}(?::?\d{2})?)$');
final RegExp _dateTimeSeparator = RegExp('[Tt ]');

/// Parses a timestamp sent by the NHRS API and returns it in the device's local time.
///
/// The API stores naive UTC datetimes and serialises them as ISO-8601 strings WITHOUT an
/// offset (e.g. `2026-01-02T09:30:00.123456`), so a value with no `Z` / `+hh:mm` suffix is
/// treated as UTC. A value that already carries an offset is honoured as-is. Returns null for
/// null, empty or malformed input.
DateTime? tryParseServerDateTime(Object? value) {
  if (value == null) return null;
  final text = value.toString().trim();
  if (text.isEmpty) return null;
  final separator = text.indexOf(_dateTimeSeparator);
  if (separator < 0) {
    // A bare calendar date (YYYY-MM-DD) has no time of day, so it is not shifted.
    return DateTime.tryParse(text);
  }
  final timePart = text.substring(separator + 1);
  final normalized = _timeZoneSuffix.hasMatch(timePart) ? text : '${text}Z';
  return DateTime.tryParse(normalized)?.toLocal();
}

/// Strict variant of [tryParseServerDateTime]; throws [FormatException] for invalid input.
DateTime parseServerDateTime(String value) {
  final parsed = tryParseServerDateTime(value);
  if (parsed == null) {
    throw FormatException('Invalid server timestamp', value);
  }
  return parsed;
}

/// "3 Dec 2026, 4:05 PM" in local time, or [fallback] when the value is missing.
String formatDateTimeLabel(DateTime? value, {String fallback = '-'}) {
  if (value == null) return fallback;
  return DateFormat('d MMM yyyy, h:mm a').format(value);
}

/// "3 Dec 2026", or [fallback] when the value is missing.
String formatDateLabel(DateTime? value, {String fallback = '-'}) {
  if (value == null) return fallback;
  return DateFormat('d MMM yyyy').format(value);
}

/// Formats a YYYY-MM-DD calendar date (date of birth, scheduled surgery date) as "15 June 2014".
/// Unparseable values are returned unchanged.
String formatCalendarDate(String? isoDate, {String fallback = '-'}) {
  final raw = isoDate?.trim() ?? '';
  if (raw.isEmpty) return fallback;
  final parsed = DateTime.tryParse(raw);
  if (parsed == null) return raw;
  return DateFormat('d MMMM yyyy').format(parsed);
}

/// Formats a 24-hour "HH:MM" clock value (chamber hours) as "4:00 PM". Unparseable values are
/// returned unchanged.
String formatClockTime(String value) {
  final match = RegExp(r'^\s*(\d{1,2}):(\d{2})').firstMatch(value);
  if (match == null) return value.trim();
  final hour = int.parse(match.group(1)!);
  final minute = int.parse(match.group(2)!);
  if (hour > 23 || minute > 59) return value.trim();
  return DateFormat('h:mm a').format(DateTime(2000, 1, 1, hour, minute));
}

/// "pending_assignment" -> "Pending Assignment" (fallback when the server sends no label).
String humanizeCode(String code) {
  return code
      .split(RegExp(r'[_\s]+'))
      .where((word) => word.isNotEmpty)
      .map((word) => word[0].toUpperCase() + word.substring(1).toLowerCase())
      .join(' ');
}

// ---------------------------------------------------------------------------------------------
// Tolerant JSON readers
// ---------------------------------------------------------------------------------------------

/// Null-safe, type-tolerant accessors for decoded JSON objects.
///
/// Every reader accepts a missing key or an unexpected type and falls back instead of
/// throwing, so a newer or older API version never crashes the app.
extension JsonReader on Map<String, dynamic> {
  int? readIntOrNull(String key) {
    final Object? value = this[key];
    if (value is int) return value;
    if (value is num) return value.toInt();
    if (value is String) return int.tryParse(value.trim());
    return null;
  }

  int readInt(String key, {int fallback = 0}) => readIntOrNull(key) ?? fallback;

  String? readStringOrNull(String key) {
    final Object? value = this[key];
    if (value == null) return null;
    if (value is String) return value;
    return value.toString();
  }

  String readString(String key, {String fallback = ''}) => readStringOrNull(key) ?? fallback;

  /// The trimmed string value, or null when it is missing or blank.
  String? readNonEmptyString(String key) {
    final value = readStringOrNull(key)?.trim();
    if (value == null || value.isEmpty) return null;
    return value;
  }

  bool? readBoolOrNull(String key) {
    final Object? value = this[key];
    if (value is bool) return value;
    if (value is num) return value != 0;
    if (value is String) {
      final normalized = value.trim().toLowerCase();
      if (normalized == 'true' || normalized == '1' || normalized == 'yes') return true;
      if (normalized == 'false' || normalized == '0' || normalized == 'no') return false;
    }
    return null;
  }

  bool readBool(String key, {bool fallback = false}) => readBoolOrNull(key) ?? fallback;

  DateTime? readDateTime(String key) => tryParseServerDateTime(this[key]);

  List<String> readStringList(String key) {
    final Object? value = this[key];
    if (value is! List<Object?>) return <String>[];
    final result = <String>[];
    for (final entry in value) {
      if (entry == null) continue;
      final text = entry.toString().trim();
      if (text.isNotEmpty) result.add(text);
    }
    return result;
  }

  Map<String, dynamic>? readObjectOrNull(String key) => asJsonObject(this[key]);

  List<T> readObjectList<T>(String key, T Function(Map<String, dynamic> json) fromJson) {
    return decodeObjectList(this[key], fromJson);
  }
}

/// Returns [value] as a JSON object, or null when it is not a map.
Map<String, dynamic>? asJsonObject(Object? value) {
  if (value is Map<String, dynamic>) return value;
  if (value is Map<Object?, Object?>) {
    return value.map((key, entry) => MapEntry(key.toString(), entry));
  }
  return null;
}

/// Decodes a JSON array of objects, skipping entries that are not objects.
List<T> decodeObjectList<T>(Object? value, T Function(Map<String, dynamic> json) fromJson) {
  if (value is! List<Object?>) return <T>[];
  final result = <T>[];
  for (final entry in value) {
    final object = asJsonObject(entry);
    if (object != null) result.add(fromJson(object));
  }
  return result;
}

// ---------------------------------------------------------------------------------------------
// Medical records
// ---------------------------------------------------------------------------------------------

const Map<String, String> kRecordTypeLabels = {
  'prescription': 'Prescription',
  'lab_report': 'Lab Report',
  'scan': 'Scan',
  'diagnostic_image': 'Diagnostic Image',
};

String recordTypeLabelFor(String recordType) => kRecordTypeLabels[recordType] ?? humanizeCode(recordType);

/// A blockchain-anchored medical document.
///
/// Built from both `MedicalRecordSummary` (list endpoint) and `MedicalRecordDetail` (detail
/// endpoint); detail-only fields default to empty values when parsing a summary.
class MedicalRecord {
  final int id;
  final int? patientId;
  final String recordType;
  final String recordTypeLabel;
  final String description;
  final String fileType;
  final String? fileUrl;
  final DateTime? uploadedAt;
  final String uploadedByName;
  final int? blockchainBlockIndex;
  final bool emailSent;
  final DateTime? emailSentAt;
  final String? emailRecipient;
  final List<String> linkedTestNames;
  final List<PrescriptionItemModel> prescriptionItems;
  final List<SurgeryOrderModel> surgeryOrders;

  const MedicalRecord({
    required this.id,
    required this.recordType,
    required this.recordTypeLabel,
    required this.description,
    required this.fileType,
    required this.uploadedByName,
    this.patientId,
    this.fileUrl,
    this.uploadedAt,
    this.blockchainBlockIndex,
    this.emailSent = false,
    this.emailSentAt,
    this.emailRecipient,
    this.linkedTestNames = const <String>[],
    this.prescriptionItems = const <PrescriptionItemModel>[],
    this.surgeryOrders = const <SurgeryOrderModel>[],
  });

  factory MedicalRecord.fromJson(Map<String, dynamic> json) {
    final recordType = json.readNonEmptyString('record_type') ?? 'document';
    return MedicalRecord(
      id: json.readInt('id'),
      patientId: json.readIntOrNull('patient_id'),
      recordType: recordType,
      recordTypeLabel: json.readNonEmptyString('record_type_label') ?? recordTypeLabelFor(recordType),
      description: json.readString('description'),
      fileType: json.readNonEmptyString('file_type') ?? 'application/octet-stream',
      fileUrl: json.readNonEmptyString('file_url'),
      uploadedAt: json.readDateTime('uploaded_at'),
      uploadedByName: json.readNonEmptyString('uploaded_by_name') ?? 'Unknown staff member',
      blockchainBlockIndex: json.readIntOrNull('blockchain_block_index'),
      emailSent: json.readBool('email_sent'),
      emailSentAt: json.readDateTime('email_sent_at'),
      emailRecipient: json.readNonEmptyString('email_recipient'),
      linkedTestNames: json.readStringList('linked_test_names'),
      prescriptionItems: json.readObjectList('prescription_items', PrescriptionItemModel.fromJson),
      surgeryOrders: json.readObjectList('surgery_orders', SurgeryOrderModel.fromJson),
    );
  }

  bool get isImage => fileType.toLowerCase().startsWith('image/');

  bool get isPdf => fileType.toLowerCase().contains('pdf');

  bool get isAnchored => blockchainBlockIndex != null;

  /// "PDF document", "PNG image", "JPEG image" ...
  String get fileKindLabel {
    final lower = fileType.toLowerCase();
    if (isPdf) return 'PDF document';
    if (lower == 'image/png') return 'PNG image';
    if (lower == 'image/jpeg' || lower == 'image/jpg') return 'JPEG image';
    if (isImage) return 'Image';
    return fileType;
  }
}

/// Result of GET /api/patients/me/records/{id}/verify (IntegrityVerificationResponse).
class IntegrityResult {
  final bool valid;
  final int recordId;
  final int? blockIndex;
  final String? storedDataHash;
  final String? computedFileHash;
  final String? blockHash;
  final String? previousHash;
  final String? checkedAtRaw;
  final DateTime? checkedAt;
  final bool? fileIntact;
  final bool? blockIntact;
  final bool? linkIntact;
  final String message;

  const IntegrityResult({
    required this.valid,
    required this.recordId,
    required this.message,
    this.blockIndex,
    this.storedDataHash,
    this.computedFileHash,
    this.blockHash,
    this.previousHash,
    this.checkedAtRaw,
    this.checkedAt,
    this.fileIntact,
    this.blockIntact,
    this.linkIntact,
  });

  factory IntegrityResult.fromJson(Map<String, dynamic> json) {
    final valid = json.readBool('valid');
    return IntegrityResult(
      valid: valid,
      recordId: json.readInt('record_id'),
      blockIndex: json.readIntOrNull('block_index'),
      storedDataHash: json.readNonEmptyString('stored_data_hash'),
      computedFileHash: json.readNonEmptyString('computed_file_hash'),
      blockHash: json.readNonEmptyString('block_hash'),
      previousHash: json.readNonEmptyString('previous_hash'),
      checkedAtRaw: json.readNonEmptyString('checked_at'),
      checkedAt: json.readDateTime('checked_at'),
      fileIntact: json.readBoolOrNull('file_intact'),
      blockIntact: json.readBoolOrNull('block_intact'),
      linkIntact: json.readBoolOrNull('link_intact'),
      message: json.readNonEmptyString('message') ??
          (valid
              ? 'Document is authentic: its SHA-256 fingerprint matches the blockchain ledger.'
              : 'Tampering detected: the document no longer matches the blockchain ledger.'),
    );
  }

  /// True when both hashes are known and differ (the stored file was modified).
  bool get fileHashMismatch =>
      storedDataHash != null && computedFileHash != null && storedDataHash != computedFileHash;
}

// ---------------------------------------------------------------------------------------------
// Items anchored inside prescription records
// ---------------------------------------------------------------------------------------------

/// A structured medicine line of a digitally signed prescription (PrescriptionItemResponse).
class PrescriptionItemModel {
  final int id;
  final int recordId;
  final String medicineName;
  final String dosage;
  final String frequency;
  final String duration;
  final String? instructions;
  final bool isDispensed;
  final DateTime? dispensedAt;
  final String? dispensedByName;
  final String? doctorName;
  final DateTime? prescribedAt;
  final DateTime? createdAt;

  const PrescriptionItemModel({
    required this.id,
    required this.recordId,
    required this.medicineName,
    required this.dosage,
    required this.frequency,
    required this.duration,
    this.instructions,
    this.isDispensed = false,
    this.dispensedAt,
    this.dispensedByName,
    this.doctorName,
    this.prescribedAt,
    this.createdAt,
  });

  factory PrescriptionItemModel.fromJson(Map<String, dynamic> json) {
    return PrescriptionItemModel(
      id: json.readInt('id'),
      recordId: json.readInt('record_id'),
      medicineName: json.readNonEmptyString('medicine_name') ?? 'Medicine',
      dosage: json.readString('dosage'),
      frequency: json.readString('frequency'),
      duration: json.readString('duration'),
      instructions: json.readNonEmptyString('instructions'),
      isDispensed: json.readBool('is_dispensed'),
      dispensedAt: json.readDateTime('dispensed_at'),
      dispensedByName: json.readNonEmptyString('dispensed_by_name'),
      doctorName: json.readNonEmptyString('doctor_name'),
      prescribedAt: json.readDateTime('prescribed_at'),
      createdAt: json.readDateTime('created_at'),
    );
  }

  /// When the medicine was prescribed (prescription upload time, else row creation time).
  DateTime? get issuedAt => prescribedAt ?? createdAt;
}

const Map<String, String> kSurgeryUrgencyLabels = {
  'elective': 'Elective',
  'urgent': 'Urgent',
  'emergency': 'Emergency',
};

const Map<String, String> kSurgeryStatusLabels = {
  'recommended': 'Recommended',
  'scheduled': 'Scheduled',
  'completed': 'Completed',
};

/// A surgical procedure recommended by a doctor (SurgeryOrderResponse).
class SurgeryOrderModel {
  final int id;
  final String procedureName;
  final String urgency;
  final String urgencyLabel;
  final String? notes;
  final String? scheduledDate;
  final String status;
  final String statusLabel;
  final String? doctorName;
  final String? doctorSpecialty;
  final int? recordId;
  final DateTime? createdAt;

  const SurgeryOrderModel({
    required this.id,
    required this.procedureName,
    required this.urgency,
    required this.urgencyLabel,
    required this.status,
    required this.statusLabel,
    this.notes,
    this.scheduledDate,
    this.doctorName,
    this.doctorSpecialty,
    this.recordId,
    this.createdAt,
  });

  factory SurgeryOrderModel.fromJson(Map<String, dynamic> json) {
    final urgency = json.readNonEmptyString('urgency') ?? 'elective';
    final status = json.readNonEmptyString('status') ?? 'recommended';
    return SurgeryOrderModel(
      id: json.readInt('id'),
      procedureName: json.readNonEmptyString('procedure_name') ?? 'Procedure',
      urgency: urgency,
      urgencyLabel: json.readNonEmptyString('urgency_label') ?? kSurgeryUrgencyLabels[urgency] ?? humanizeCode(urgency),
      notes: json.readNonEmptyString('notes'),
      scheduledDate: json.readNonEmptyString('scheduled_date'),
      status: status,
      statusLabel: json.readNonEmptyString('status_label') ?? kSurgeryStatusLabels[status] ?? humanizeCode(status),
      doctorName: json.readNonEmptyString('doctor_name'),
      doctorSpecialty: json.readNonEmptyString('doctor_specialty'),
      recordId: json.readIntOrNull('record_id'),
      createdAt: json.readDateTime('created_at'),
    );
  }

  bool get isScheduled => scheduledDate != null;
}
