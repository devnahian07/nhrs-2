import 'dart:async';
import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:http/http.dart' as http;

import '../models/app_notification.dart';
import '../models/clinical_models.dart';
import '../models/medical_record.dart';
import '../models/patient.dart';
import '../models/pharmacy_bill.dart';

/// Typed error raised by every [ApiService] call.
class ApiException implements Exception {
  /// HTTP status code, or null when the server could not be reached at all.
  final int? statusCode;

  /// Human-readable message, safe to show to the patient.
  final String message;

  const ApiException(this.statusCode, this.message);

  bool get isUnauthorized => statusCode == 401;

  bool get isNetworkError => statusCode == null;

  bool get isNotFound => statusCode == 404;

  bool get isConflict => statusCode == 409;

  bool get isValidationError => statusCode == 400 || statusCode == 422;

  @override
  String toString() => message;
}

enum _AuthMode {
  /// Public endpoint: never sends the token (login, register).
  none,

  /// Sends the token when one is stored (directory endpoints that may be public).
  optional,

  /// Patient endpoint: a token is mandatory and a 401 ends the session.
  required,
}

class _Payload {
  final int statusCode;
  final Object? data;

  const _Payload(this.statusCode, this.data);
}

/// REST client for the NHRS FastAPI patient API (port 8000).
///
/// * Base URL: the hosted production server `https://nhrs.pythonanywhere.com` by default.
///   `--dart-define=NHRS_API_BASE_URL=<url>` overrides it with any server (e.g. a LAN IP), and
///   `--dart-define=NHRS_USE_LOCAL=true` targets a locally running API (`http://10.0.2.2:8000` on
///   the Android emulator, `http://127.0.0.1:8000` on iOS simulator / web / desktop).
/// * The JWT and the patient's identity are persisted with [FlutterSecureStorage].
/// * Every request has a timeout and fails with a typed [ApiException].
/// * A 401 on an authenticated call clears the session and emits on [sessionExpired]; the app
///   root listens to it and returns to the login screen.
class ApiService {
  ApiService({
    http.Client? client,
    FlutterSecureStorage? storage,
    String? baseUrl,
    this.timeout = defaultTimeout,
  })  : _client = client ?? http.Client(),
        _storage = storage ?? const FlutterSecureStorage(),
        baseUrl = normalizeBaseUrl(baseUrl ?? resolveDefaultBaseUrl());

  /// Compile-time override: `flutter run --dart-define=NHRS_API_BASE_URL=http://<LAN-IP>:8000`.
  static const String configuredBaseUrl = String.fromEnvironment('NHRS_API_BASE_URL');

  /// The hosted NHRS production server (PythonAnywhere), used when nothing overrides it.
  static const String productionBaseUrl = 'https://nhrs.pythonanywhere.com';

  /// Opt into a locally running API during development:
  /// `flutter run --dart-define=NHRS_USE_LOCAL=true`.
  static const bool useLocalBackend = bool.fromEnvironment('NHRS_USE_LOCAL', defaultValue: false);

  /// The Android emulator reaches the host machine through this alias.
  static const String androidEmulatorBaseUrl = 'http://10.0.2.2:8000';

  /// iOS simulator, web browser and desktop builds run on the host itself.
  static const String localhostBaseUrl = 'http://127.0.0.1:8000';

  static const Duration defaultTimeout = Duration(seconds: 20);

  static const String sessionExpiredMessage = 'Your session has expired. Please sign in again.';

  static const String _tokenKey = 'nhrs_access_token';
  static const String _healthIdKey = 'nhrs_health_id';
  static const String _fullNameKey = 'nhrs_full_name';
  static const String _idTypeKey = 'nhrs_id_type';
  static const String _isMinorKey = 'nhrs_is_minor';
  static const List<String> _sessionKeys = <String>[_tokenKey, _healthIdKey, _fullNameKey, _idTypeKey, _isMinorKey];

  /// The base URL used when none is passed to the constructor. Resolution order:
  /// 1. `--dart-define=NHRS_API_BASE_URL=<url>` always wins (any server / LAN IP).
  /// 2. `--dart-define=NHRS_USE_LOCAL=true` targets a locally running API
  ///    (`http://10.0.2.2:8000` on the Android emulator, `http://127.0.0.1:8000` elsewhere).
  /// 3. In a browser served over HTTPS (the web/iPhone home-screen build hosted by the NHRS
  ///    server at `/app/`), the page's own origin — the API lives on the same site, so calls
  ///    are same-origin and need no CORS.
  /// 4. Otherwise the hosted production server [productionBaseUrl].
  static String resolveDefaultBaseUrl() {
    final configured = configuredBaseUrl.trim();
    if (configured.isNotEmpty) return configured;
    if (useLocalBackend) {
      if (!kIsWeb && defaultTargetPlatform == TargetPlatform.android) return androidEmulatorBaseUrl;
      return localhostBaseUrl;
    }
    if (kIsWeb && Uri.base.scheme == 'https' && Uri.base.host.isNotEmpty) return Uri.base.origin;
    return productionBaseUrl;
  }

  /// Matches an explicit `scheme://` prefix such as `http://` or `https://`.
  static final RegExp _schemePrefix = RegExp(r'^[a-zA-Z][a-zA-Z0-9+.-]*://');

  /// Trims the value, removes trailing slashes and prepends `http://` when no scheme is given,
  /// so a common LAN mistake such as `192.168.0.105:8000` or `localhost:8765` still works.
  static String normalizeBaseUrl(String value) {
    var url = value.trim();
    if (url.isNotEmpty && !_schemePrefix.hasMatch(url)) {
      url = 'http://$url';
    }
    while (url.endsWith('/') && !url.endsWith('://')) {
      url = url.substring(0, url.length - 1);
    }
    return url;
  }

  /// True when [value] parses as an `http`/`https` URL with a non-empty host.
  static bool isUsableBaseUrl(String value) {
    final uri = Uri.tryParse(value);
    if (uri == null) return false;
    return (uri.scheme == 'http' || uri.scheme == 'https') && uri.host.isNotEmpty;
  }

  /// True when [baseUrl] can be used to build request URLs.
  bool get hasUsableBaseUrl => isUsableBaseUrl(baseUrl);

  /// Message shown when the configured server address cannot be used.
  String get invalidBaseUrlMessage =>
      'Invalid NHRS server address "$baseUrl" - use e.g. http://192.168.0.105:8000';

  final http.Client _client;
  final FlutterSecureStorage _storage;

  /// Root of the patient API, without a trailing slash.
  final String baseUrl;

  /// Maximum time to wait for any single request.
  final Duration timeout;

  final StreamController<String> _sessionExpiredController = StreamController<String>.broadcast();
  String? _token;
  bool _tokenLoaded = false;

  /// Emits a user-facing message whenever the server rejects the stored token (HTTP 401).
  Stream<String> get sessionExpired => _sessionExpiredController.stream;

  // ------------------------------------------------------------------------------- session

  /// The stored access token, or null when signed out.
  Future<String?> getToken() async {
    if (!_tokenLoaded) {
      final stored = await _safeRead(_tokenKey);
      // A login that finished while storage was being read wins over the stored value.
      if (!_tokenLoaded) {
        _token = (stored == null || stored.trim().isEmpty) ? null : stored.trim();
        _tokenLoaded = true;
      }
    }
    return _token;
  }

  /// True when a non-expired token is stored. An expired token is removed.
  Future<bool> isLoggedIn() async {
    final token = await getToken();
    if (token == null) return false;
    if (isJwtExpired(token)) {
      await _clearSession();
      return false;
    }
    return true;
  }

  /// Identity cached at sign-in (health ID, name, ID type), or null when signed out.
  Future<SessionIdentity?> getSessionIdentity() async {
    final token = await getToken();
    if (token == null) return null;
    final values = await Future.wait<String?>([
      _safeRead(_healthIdKey),
      _safeRead(_fullNameKey),
      _safeRead(_idTypeKey),
      _safeRead(_isMinorKey),
    ]);
    return SessionIdentity(
      healthId: values[0],
      fullName: values[1],
      idType: values[2],
      isMinor: values[3] == 'true',
    );
  }

  /// Signs out: removes the token and the cached identity from this device.
  Future<void> logout() => _clearSession();

  /// True when [token] is a JWT whose `exp` claim is in the past. Opaque or malformed tokens
  /// return false so the server stays the authority on their validity.
  static bool isJwtExpired(String token, {DateTime? now}) {
    final parts = token.split('.');
    if (parts.length != 3) return false;
    try {
      final payload = utf8.decode(base64Url.decode(base64Url.normalize(parts[1])));
      final Object? claims = jsonDecode(payload);
      if (claims is! Map<String, dynamic>) return false;
      final Object? exp = claims['exp'];
      if (exp is! num) return false;
      final expiry = DateTime.fromMillisecondsSinceEpoch((exp * 1000).round(), isUtc: true);
      return !(now ?? DateTime.now().toUtc()).isBefore(expiry);
    } on FormatException {
      return false;
    }
  }

  Future<void> _saveSession(AuthSession session) async {
    _token = session.accessToken;
    _tokenLoaded = true;
    await _safeWrite(_tokenKey, session.accessToken);
    await _safeWrite(_healthIdKey, session.healthId);
    await _safeWrite(_fullNameKey, session.fullName);
    await _safeWrite(_idTypeKey, session.idType);
    await _safeWrite(_isMinorKey, session.isMinor ? 'true' : 'false');
  }

  Future<void> _clearSession() async {
    _token = null;
    _tokenLoaded = true;
    for (final key in _sessionKeys) {
      await _safeDelete(key);
    }
  }

  /// Ends the session after the server rejected [usedToken]. Concurrent 401s (and a 401 for a
  /// token that has already been replaced by a new sign-in) are ignored, so the app is
  /// notified exactly once.
  Future<void> _expireSession(String usedToken) async {
    if (_token == null || _token != usedToken) return;
    _token = null;
    _tokenLoaded = true;
    if (!_sessionExpiredController.isClosed) {
      _sessionExpiredController.add(sessionExpiredMessage);
    }
    await _clearSession();
  }

  Future<String?> _safeRead(String key) async {
    try {
      return await _storage.read(key: key);
    } on Exception {
      return null;
    }
  }

  Future<void> _safeWrite(String key, String value) async {
    try {
      await _storage.write(key: key, value: value);
    } on Exception {
      // Secure storage can be unavailable (e.g. a reset Android keystore). The in-memory
      // token still keeps this session working; the patient simply signs in again next launch.
    }
  }

  Future<void> _safeDelete(String key) async {
    try {
      await _storage.delete(key: key);
    } on Exception {
      // Nothing more can be done if the platform store refuses the delete.
    }
  }

  // ------------------------------------------------------------------------------- HTTP

  Uri _uri(String path, [Map<String, String>? query]) {
    final uri = Uri.parse('$baseUrl$path');
    if (query == null || query.isEmpty) return uri;
    return uri.replace(queryParameters: query);
  }

  Future<_Payload> _send(
    String method,
    String path, {
    Map<String, String>? query,
    Map<String, Object?>? body,
    _AuthMode auth = _AuthMode.required,
  }) async {
    if (!hasUsableBaseUrl) throw ApiException(null, invalidBaseUrlMessage);
    final headers = <String, String>{'Accept': 'application/json'};
    String? usedToken;
    if (auth != _AuthMode.none) {
      usedToken = await getToken();
      if (usedToken != null) {
        headers['Authorization'] = 'Bearer $usedToken';
      } else if (auth == _AuthMode.required) {
        throw const ApiException(401, 'You are not signed in. Please sign in to continue.');
      }
    }
    if (body != null) {
      headers['Content-Type'] = 'application/json; charset=utf-8';
    }

    http.Response response;
    try {
      final Uri uri;
      try {
        uri = _uri(path, query);
      } on Object {
        throw ApiException(null, invalidBaseUrlMessage);
      }
      final Future<http.Response> pending = method == 'POST'
          ? _client.post(uri, headers: headers, body: jsonEncode(body ?? const <String, Object?>{}))
          : _client.get(uri, headers: headers);
      response = await pending.timeout(timeout);
    } on TimeoutException {
      throw ApiException(
        null,
        'The NHRS server at $baseUrl did not respond within ${_describeDuration(timeout)}. Please try again.',
      );
    } on http.ClientException {
      throw ApiException(
        null,
        'Cannot reach the NHRS server at $baseUrl. Make sure the patient API is running and reachable '
        'from this device.',
      );
    } on ApiException {
      rethrow;
    } on FormatException {
      throw ApiException(null, invalidBaseUrlMessage);
    } on ArgumentError {
      throw ApiException(null, invalidBaseUrlMessage);
    } on Object catch (error) {
      throw ApiException(null, 'Network error while contacting $baseUrl: $error');
    }

    final status = response.statusCode;
    if (status == 401 && usedToken != null && auth == _AuthMode.required) {
      await _expireSession(usedToken);
      throw const ApiException(401, sessionExpiredMessage);
    }
    if (status < 200 || status >= 300) {
      throw ApiException(status, describeErrorBody(status, _bodyText(response)));
    }
    return _Payload(status, _decodeBody(response));
  }

  /// "20 seconds", "1 second" or "500 ms".
  static String _describeDuration(Duration value) {
    final seconds = value.inSeconds;
    if (seconds < 1) return '${value.inMilliseconds} ms';
    return seconds == 1 ? '1 second' : '$seconds seconds';
  }

  static String _bodyText(http.Response response) {
    try {
      return utf8.decode(response.bodyBytes, allowMalformed: true);
    } on FormatException {
      return '';
    }
  }

  Object? _decodeBody(http.Response response) {
    if (response.bodyBytes.isEmpty) return null;
    try {
      return jsonDecode(utf8.decode(response.bodyBytes, allowMalformed: true));
    } on FormatException {
      throw ApiException(response.statusCode, 'The server sent a response the app could not read.');
    }
  }

  static Map<String, dynamic> _expectObject(_Payload payload) {
    final object = asJsonObject(payload.data);
    if (object == null) {
      throw ApiException(payload.statusCode, 'Unexpected response format from the server.');
    }
    return object;
  }

  static List<T> _expectList<T>(_Payload payload, T Function(Map<String, dynamic> json) fromJson) {
    final Object? data = payload.data;
    if (data is List<Object?>) return decodeObjectList(data, fromJson);
    final wrapper = asJsonObject(data);
    if (wrapper != null) {
      for (final key in const <String>['items', 'results', 'data']) {
        final Object? inner = wrapper[key];
        if (inner is List<Object?>) return decodeObjectList(inner, fromJson);
      }
    }
    throw ApiException(payload.statusCode, 'Unexpected response format from the server.');
  }

  // ------------------------------------------------------------------------------- errors

  static const Map<String, String> _fieldLabels = {
    'identifier': 'National ID / Unique ID',
    'national_id': 'National ID',
    'unique_id': 'Unique ID',
    'full_name': 'Full name',
    'date_of_birth': 'Date of birth',
    'gender': 'Gender',
    'phone': 'Phone',
    'email': 'Email',
    'password': 'Password',
    'symptoms': 'Symptoms',
    'center_id': 'Preferred center',
    'center_type': 'Center type',
    'specialty': 'Specialty',
  };

  static const Set<String> _locationRoots = {'body', 'query', 'path', 'header', 'cookie'};

  /// Turns a FastAPI error body into a readable message.
  ///
  /// Handles `{"detail": "text"}`, validation errors `{"detail": [{"loc": [...], "msg": "..."}]}`
  /// (HTTP 422), a list of plain strings, and non-JSON bodies.
  static String describeErrorBody(int statusCode, String body) {
    final text = body.trim();
    if (text.isNotEmpty) {
      try {
        final Object? decoded = jsonDecode(text);
        final object = asJsonObject(decoded);
        final String? message;
        if (object != null) {
          message = _describeDetail(object['detail'] ?? object['message'] ?? object['error']);
        } else {
          message = _describeDetail(decoded);
        }
        if (message != null && message.isNotEmpty) return message;
      } on FormatException {
        if (text.length <= 200 && !text.startsWith('<')) return text;
      }
    }
    return _defaultMessageFor(statusCode);
  }

  static String? _describeDetail(Object? detail) {
    if (detail == null) return null;
    if (detail is String) return _readable(detail);
    if (detail is List<Object?>) {
      final messages = <String>[];
      for (final entry in detail) {
        final object = asJsonObject(entry);
        String? line;
        if (object != null) {
          final Object? rawMessage = object['msg'] ?? object['message'];
          final msg = _readable(rawMessage == null ? '' : rawMessage.toString());
          if (msg.isEmpty) continue;
          final field = _fieldFromLocation(object['loc']);
          line = (field == null || msg.toLowerCase().startsWith(field.toLowerCase())) ? msg : '$field: $msg';
        } else if (entry != null) {
          line = _readable(entry.toString());
        }
        if (line != null && line.isNotEmpty && !messages.contains(line)) messages.add(line);
      }
      return messages.isEmpty ? null : messages.join('\n');
    }
    final object = asJsonObject(detail);
    if (object != null) {
      return _describeDetail(object['msg'] ?? object['message'] ?? object['detail']);
    }
    return _readable(detail.toString());
  }

  static String? _fieldFromLocation(Object? location) {
    if (location is! List<Object?>) return null;
    for (final part in location.reversed) {
      if (part is String && !_locationRoots.contains(part)) {
        return _fieldLabels[part] ?? humanizeCode(part);
      }
    }
    return null;
  }

  /// Strips Pydantic prefixes ("Value error, ...") and names raw field keys nicely.
  static String _readable(String message) {
    var text = message.trim();
    for (final prefix in const <String>['Value error, ', 'Assertion failed, ']) {
      if (text.startsWith(prefix)) text = text.substring(prefix.length);
    }
    for (final entry in _fieldLabels.entries) {
      if (entry.key.contains('_')) text = text.replaceAll(entry.key, entry.value);
    }
    if (text.isEmpty) return text;
    return text[0].toUpperCase() + text.substring(1);
  }

  static String _defaultMessageFor(int statusCode) {
    switch (statusCode) {
      case 400:
        return 'The request was invalid. Please check the details and try again.';
      case 401:
        return 'Invalid credentials. Please check your ID and password.';
      case 403:
        return 'You do not have permission to access this information.';
      case 404:
        return 'The requested information was not found.';
      case 409:
        return 'This information is already registered.';
      case 413:
        return 'The request is too large.';
      case 422:
        return 'Some of the information entered is not valid.';
      case 429:
        return 'Too many requests. Please wait a moment and try again.';
      default:
        if (statusCode >= 500) {
          return 'The NHRS server had a problem (HTTP $statusCode). Please try again later.';
        }
        return 'Request failed (HTTP $statusCode).';
    }
  }

  // ------------------------------------------------------------------------------- auth

  /// POST /api/auth/register (201). Adults (18+) must pass [nationalId]; minors receive a
  /// system-generated Unique ID. The returned session is stored, so the patient is signed in.
  Future<AuthSession> register({
    required String fullName,
    required String dateOfBirth,
    required String gender,
    required String email,
    required String password,
    String? phone,
    String? nationalId,
  }) async {
    final trimmedPhone = phone?.trim() ?? '';
    final trimmedNid = nationalId?.trim() ?? '';
    final payload = await _send(
      'POST',
      '/api/auth/register',
      auth: _AuthMode.none,
      body: <String, Object?>{
        'full_name': fullName.trim(),
        'date_of_birth': dateOfBirth.trim(),
        'gender': gender.trim(),
        'email': email.trim(),
        'password': password,
        if (trimmedPhone.isNotEmpty) 'phone': trimmedPhone,
        if (trimmedNid.isNotEmpty) 'national_id': trimmedNid,
      },
    );
    return _startSession(payload);
  }

  /// POST /api/auth/login with a National ID or a Unique ID.
  Future<AuthSession> login(String identifier, String password) async {
    final payload = await _send(
      'POST',
      '/api/auth/login',
      auth: _AuthMode.none,
      body: <String, Object?>{'identifier': identifier.trim(), 'password': password},
    );
    return _startSession(payload);
  }

  Future<AuthSession> _startSession(_Payload payload) async {
    final session = AuthSession.fromJson(_expectObject(payload));
    if (session.accessToken.isEmpty) {
      throw ApiException(payload.statusCode, 'The server did not return an access token.');
    }
    await _saveSession(session);
    return session;
  }

  // ------------------------------------------------------------------------------- patient

  /// GET /api/patients/me
  Future<Patient> getProfile() async {
    final payload = await _send('GET', '/api/patients/me');
    return Patient.fromJson(_expectObject(payload));
  }

  /// GET /api/patients/me/records (newest first).
  Future<List<MedicalRecord>> getRecords() async {
    final payload = await _send('GET', '/api/patients/me/records');
    return _expectList(payload, MedicalRecord.fromJson);
  }

  /// GET /api/patients/me/records/{id} with linked tests, medicines and surgeries.
  Future<MedicalRecord> getRecordDetail(int id) async {
    final payload = await _send('GET', '/api/patients/me/records/$id');
    return MedicalRecord.fromJson(_expectObject(payload));
  }

  /// GET /api/patients/me/records/{id}/verify: re-hashes the stored file on the server and
  /// checks it against the blockchain ledger.
  Future<IntegrityResult> verifyRecordIntegrity(int id) async {
    final payload = await _send('GET', '/api/patients/me/records/$id/verify');
    return IntegrityResult.fromJson(_expectObject(payload));
  }

  /// POST /api/patients/me/symptoms (201): triage + a new appointment request.
  Future<SymptomTriageResponse> submitSymptoms(String symptoms, {int? centerId}) async {
    final payload = await _send(
      'POST',
      '/api/patients/me/symptoms',
      body: <String, Object?>{
        'symptoms': symptoms.trim(),
        if (centerId != null) 'center_id': centerId,
      },
    );
    return SymptomTriageResponse.fromJson(_expectObject(payload));
  }

  /// GET /api/patients/me/appointments (newest first).
  Future<List<AppointmentModel>> getAppointments() async {
    final payload = await _send('GET', '/api/patients/me/appointments');
    return _expectList(payload, AppointmentModel.fromJson);
  }

  /// POST /api/patients/me/appointments/{id}/doctor: the patient chooses (or changes) the doctor
  /// they want to see. Allowed until the consultation starts.
  Future<AppointmentModel> bookDoctor(int appointmentId, int doctorId) async {
    final payload = await _send(
      'POST',
      '/api/patients/me/appointments/$appointmentId/doctor',
      body: <String, Object?>{'doctor_id': doctorId},
    );
    return AppointmentModel.fromJson(_expectObject(payload));
  }

  /// GET /api/patients/me/notifications: newest first, with the unread count.
  Future<NotificationFeed> getNotifications() async {
    final payload = await _send('GET', '/api/patients/me/notifications');
    return NotificationFeed.fromJson(_expectObject(payload));
  }

  /// POST /api/patients/me/notifications/read: marks [ids] (or, when null, every notification)
  /// as read and returns the new unread count.
  Future<int> markNotificationsRead({List<int>? ids}) async {
    final payload = await _send(
      'POST',
      '/api/patients/me/notifications/read',
      body: <String, Object?>{if (ids != null) 'ids': ids},
    );
    return _expectObject(payload).readInt('unread_count');
  }

  /// GET /api/patients/me/diagnostic-orders
  Future<List<DiagnosticOrderModel>> getDiagnosticOrders() async {
    final payload = await _send('GET', '/api/patients/me/diagnostic-orders');
    return _expectList(payload, DiagnosticOrderModel.fromJson);
  }

  /// GET /api/patients/me/prescriptions: every prescribed medicine with dispense status.
  Future<List<PrescriptionItemModel>> getPrescriptions() async {
    final payload = await _send('GET', '/api/patients/me/prescriptions');
    return _expectList(payload, PrescriptionItemModel.fromJson);
  }

  /// GET /api/patients/me/surgeries
  Future<List<SurgeryOrderModel>> getSurgeries() async {
    final payload = await _send('GET', '/api/patients/me/surgeries');
    return _expectList(payload, SurgeryOrderModel.fromJson);
  }

  /// GET /api/patients/me/bills: pharmacy bills for items handed over at a counter (newest first).
  Future<List<PharmacyBill>> getBills() async {
    final payload = await _send('GET', '/api/patients/me/bills');
    return _expectList(payload, PharmacyBill.fromJson);
  }

  /// GET /api/patients/me/live: an opaque fingerprint of everything the server holds for the
  /// signed-in patient. It changes whenever a record, appointment, order, dispense, surgery,
  /// bill or the profile changes, so polling it tells the app when to refetch.
  Future<String> getLiveStamp() async {
    final payload = await _send('GET', '/api/patients/me/live');
    final stamp = _expectObject(payload).readNonEmptyString('stamp');
    if (stamp == null) {
      throw ApiException(payload.statusCode, 'Unexpected response format from the server.');
    }
    return stamp;
  }

  // ------------------------------------------------------------------------------- directory

  /// GET /api/centers?center_type=medical_center|diagnostic_center|pharmacy (approved only).
  Future<List<MedicalCenterModel>> getCenters({String? centerType}) async {
    final type = centerType?.trim() ?? '';
    final payload = await _send(
      'GET',
      '/api/centers',
      auth: _AuthMode.optional,
      query: type.isEmpty ? null : <String, String>{'center_type': type},
    );
    return _expectList(payload, MedicalCenterModel.fromJson);
  }

  /// GET /api/doctors?specialty=... (approved doctors with BMDC number and chamber schedule).
  Future<List<DoctorSuggestion>> getDoctors({String? specialty}) async {
    final wanted = specialty?.trim() ?? '';
    final payload = await _send(
      'GET',
      '/api/doctors',
      auth: _AuthMode.optional,
      query: wanted.isEmpty ? null : <String, String>{'specialty': wanted},
    );
    return _expectList(payload, DoctorSuggestion.fromJson);
  }

  // ------------------------------------------------------------------------------- files

  /// File URL authenticated by the `Authorization` header (used for inline image previews).
  String getFileUrl(int recordId) => '$baseUrl/api/files/$recordId';

  /// File URL authenticated by the `?token=` query parameter, for external apps (PDF viewer,
  /// browser) that cannot send an Authorization header.
  String getFileDownloadUrl(int recordId, String token) =>
      '$baseUrl/api/files/$recordId?token=${Uri.encodeQueryComponent(token)}';

  /// Headers that authenticate a request made outside this service (e.g. Image.network).
  Map<String, String> authorizationHeaders(String token) => <String, String>{'Authorization': 'Bearer $token'};

  /// Releases the HTTP client and closes the session stream.
  void dispose() {
    _sessionExpiredController.close();
    _client.close();
  }
}

/// The app-wide API client.
///
/// It is a variable (not final) so widget tests can install an [ApiService] backed by a mock
/// HTTP client before pumping the app; production code never reassigns it.
ApiService apiService = ApiService();
