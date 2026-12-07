import 'package:intl/intl.dart';

final RegExp _timeZoneSuffix = RegExp(r'(?:[Zz]|[+-]\d{2}(?::?\d{2})?)$');
final RegExp _dateTimeSeparator = RegExp('[Tt ]');

DateTime? tryParseServerDateTime(Object? value) {
  if (value == null) return null;
  final text = value.toString().trim();
  if (text.isEmpty) return null;
  final separator = text.indexOf(_dateTimeSeparator);
  if (separator < 0) {
    return DateTime.tryParse(text);
  }
  final timePart = text.substring(separator + 1);
  final normalized = _timeZoneSuffix.hasMatch(timePart) ? text : '${text}Z';
  return DateTime.tryParse(normalized)?.toLocal();
}

DateTime parseServerDateTime(String value) {
  final parsed = tryParseServerDateTime(value);
  if (parsed == null) {
    throw FormatException('Invalid server timestamp', value);
  }
  return parsed;
}

String formatDateTimeLabel(DateTime? value, {String fallback = '-'}) {
  if (value == null) return fallback;
  return DateFormat('d MMM yyyy, h:mm a').format(value);
}

String formatDateLabel(DateTime? value, {String fallback = '-'}) {
  if (value == null) return fallback;
  return DateFormat('d MMM yyyy').format(value);
}

String formatCalendarDate(String? isoDate, {String fallback = '-'}) {
  final raw = isoDate?.trim() ?? '';
  if (raw.isEmpty) return fallback;
  final parsed = DateTime.tryParse(raw);
  if (parsed == null) return raw;
  return DateFormat('d MMMM yyyy').format(parsed);
}

String formatClockTime(String value) {
  final match = RegExp(r'^\s*(\d{1,2}):(\d{2})').firstMatch(value);
  if (match == null) return value.trim();
  final hour = int.parse(match.group(1)!);
  final minute = int.parse(match.group(2)!);
  if (hour > 23 || minute > 59) return value.trim();
  return DateFormat('h:mm a').format(DateTime(2000, 1, 1, hour, minute));
}

String humanizeCode(String code) {
  return code
      .split(RegExp(r'[_\s]+'))
      .where((word) => word.isNotEmpty)
      .map((word) => word[0].toUpperCase() + word.substring(1).toLowerCase())
      .join(' ');
}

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

Map<String, dynamic>? asJsonObject(Object? value) {
  if (value is Map<String, dynamic>) return value;
  if (value is Map<Object?, Object?>) {
    return value.map((key, entry) => MapEntry(key.toString(), entry));
  }
  return null;
}

List<T> decodeObjectList<T>(Object? value, T Function(Map<String, dynamic> json) fromJson) {
  if (value is! List<Object?>) return <T>[];
  final result = <T>[];
  for (final entry in value) {
    final object = asJsonObject(entry);
    if (object != null) result.add(fromJson(object));
  }
  return result;
}

const Map<String, String> kRecordTypeLabels = {
  'prescription': 'Prescription',
  'lab_report': 'Lab Report',
  'scan': 'Scan',
  'diagnostic_image': 'Diagnostic Image',
};

String recordTypeLabelFor(String recordType) => kRecordTypeLabels[recordType] ?? humanizeCode(recordType);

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

  String get fileKindLabel {
    final lower = fileType.toLowerCase();
    if (isPdf) return 'PDF document';
    if (lower == 'image/png') return 'PNG image';
    if (lower == 'image/jpeg' || lower == 'image/jpg') return 'JPEG image';
    if (isImage) return 'Image';
    return fileType;
  }
}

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

  bool get fileHashMismatch =>
      storedDataHash != null && computedFileHash != null && storedDataHash != computedFileHash;
}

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
