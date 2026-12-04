import 'medical_record.dart' show JsonReader;

/// Patients aged 18 or older register with a National ID; younger patients receive a
/// system-generated Unique ID (UID-YYYY-NNNNNN). Mirrors ADULT_AGE in shared/auth_utils.py.
const int kAdultAge = 18;

/// The ID type the server reports for minors.
const String kUniqueIdType = 'Unique ID (Under 18)';

/// Whole years between [dateOfBirth] and [today].
///
/// [today] defaults to the current UTC calendar date, which is exactly what the server uses
/// (`utcnow().date()`), so the app and the API always agree on whether a patient is a minor.
int calculateAge(DateTime dateOfBirth, {DateTime? today}) {
  final nowUtc = DateTime.now().toUtc();
  final reference = today ?? DateTime(nowUtc.year, nowUtc.month, nowUtc.day);
  var age = reference.year - dateOfBirth.year;
  final birthdayPending = reference.month < dateOfBirth.month ||
      (reference.month == dateOfBirth.month && reference.day < dateOfBirth.day);
  if (birthdayPending) age -= 1;
  return age < 0 ? 0 : age;
}

/// Age from a YYYY-MM-DD string, or null when it cannot be parsed.
int? ageFromIsoDate(String? isoDate) {
  final parsed = DateTime.tryParse(isoDate?.trim() ?? '');
  if (parsed == null) return null;
  return calculateAge(parsed);
}

String _initialsOf(String fullName) {
  final parts = fullName.trim().split(RegExp(r'\s+')).where((part) => part.isNotEmpty).toList();
  if (parts.isEmpty) return '?';
  if (parts.length == 1) return parts.first[0].toUpperCase();
  return (parts[0][0] + parts[1][0]).toUpperCase();
}

/// The signed-in patient's profile (PatientProfileResponse).
class Patient {
  final int id;
  final String healthId;
  final String idType;
  final String? nationalId;
  final String? uniqueId;
  final String fullName;
  final String dateOfBirth;
  final int age;
  final bool isMinor;
  final String gender;
  final String? phone;
  final String? email;
  final DateTime? createdAt;

  const Patient({
    required this.id,
    required this.healthId,
    required this.idType,
    required this.fullName,
    required this.dateOfBirth,
    required this.age,
    required this.isMinor,
    required this.gender,
    this.nationalId,
    this.uniqueId,
    this.phone,
    this.email,
    this.createdAt,
  });

  factory Patient.fromJson(Map<String, dynamic> json) {
    final nationalId = json.readNonEmptyString('national_id');
    final uniqueId = json.readNonEmptyString('unique_id');
    final dateOfBirth = json.readString('date_of_birth');
    final age = json.readIntOrNull('age') ?? ageFromIsoDate(dateOfBirth) ?? 0;
    return Patient(
      id: json.readInt('id'),
      healthId: json.readNonEmptyString('health_id') ?? nationalId ?? uniqueId ?? '',
      idType: json.readNonEmptyString('id_type') ?? (nationalId != null ? 'NID' : kUniqueIdType),
      nationalId: nationalId,
      uniqueId: uniqueId,
      fullName: json.readNonEmptyString('full_name') ?? 'Patient',
      dateOfBirth: dateOfBirth,
      age: age,
      isMinor: json.readBoolOrNull('is_minor') ?? age < kAdultAge,
      gender: json.readString('gender'),
      phone: json.readNonEmptyString('phone'),
      email: json.readNonEmptyString('email'),
      createdAt: json.readDateTime('created_at'),
    );
  }

  bool get hasNationalId => nationalId != null;

  /// Short badge text: "NID" or "UID".
  String get idLabel => hasNationalId ? 'NID' : 'UID';

  String get initials => _initialsOf(fullName);
}

/// Result of POST /api/auth/login and POST /api/auth/register (TokenResponse).
class AuthSession {
  final String accessToken;
  final String tokenType;
  final int patientId;
  final String healthId;
  final String idType;
  final String? nationalId;
  final String? uniqueId;
  final String fullName;
  final bool isMinor;

  const AuthSession({
    required this.accessToken,
    required this.tokenType,
    required this.patientId,
    required this.healthId,
    required this.idType,
    required this.fullName,
    required this.isMinor,
    this.nationalId,
    this.uniqueId,
  });

  factory AuthSession.fromJson(Map<String, dynamic> json) {
    final nationalId = json.readNonEmptyString('national_id');
    final uniqueId = json.readNonEmptyString('unique_id');
    return AuthSession(
      accessToken: json.readString('access_token').trim(),
      tokenType: json.readNonEmptyString('token_type') ?? 'bearer',
      patientId: json.readInt('patient_id'),
      healthId: json.readNonEmptyString('health_id') ?? nationalId ?? uniqueId ?? '',
      idType: json.readNonEmptyString('id_type') ?? (nationalId != null ? 'NID' : kUniqueIdType),
      nationalId: nationalId,
      uniqueId: uniqueId,
      fullName: json.readNonEmptyString('full_name') ?? 'Patient',
      isMinor: json.readBool('is_minor', fallback: nationalId == null),
    );
  }

  /// True when the patient was issued a system-generated Unique ID (under 18).
  bool get usesUniqueId => nationalId == null && uniqueId != null;
}

/// Identity details cached in secure storage next to the token, so screens can greet the
/// patient instantly without an extra network round-trip.
class SessionIdentity {
  final String? healthId;
  final String? fullName;
  final String? idType;
  final bool isMinor;

  const SessionIdentity({this.healthId, this.fullName, this.idType, this.isMinor = false});

  String get initials => _initialsOf(fullName ?? '');
}
