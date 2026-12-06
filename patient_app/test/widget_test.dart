import 'dart:convert';
import 'dart:math' as math;

import 'package:flutter/material.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import 'package:nhrs_patient_app/main.dart';
import 'package:nhrs_patient_app/models/clinical_models.dart';
import 'package:nhrs_patient_app/models/medical_record.dart';
import 'package:nhrs_patient_app/models/patient.dart';
import 'package:nhrs_patient_app/models/pharmacy_bill.dart';
import 'package:nhrs_patient_app/screens/home_shell.dart';
import 'package:nhrs_patient_app/screens/login_screen.dart';
import 'package:nhrs_patient_app/screens/record_detail_screen.dart';
import 'package:nhrs_patient_app/screens/register_screen.dart';
import 'package:nhrs_patient_app/services/api_service.dart';
import 'package:nhrs_patient_app/services/live_sync.dart';
import 'package:nhrs_patient_app/services/notification_center.dart';
import 'package:nhrs_patient_app/models/app_notification.dart';
import 'package:nhrs_patient_app/screens/notifications_screen.dart';

// ---------------------------------------------------------------------------------------------
// Fake NHRS patient API (JSON shaped exactly like fastapi_patient_api/schemas.py)
// ---------------------------------------------------------------------------------------------

const String _testBaseUrl = 'http://nhrs.test';
const String _minorBanner = 'Under 18 — Unique Health ID will be auto-generated';

final String _hashA = 'a1' * 32;
final String _hashB = 'b2' * 32;
final String _hashC = 'c3' * 32;
final String _hashD = 'd4' * 32;

Map<String, Object?> _tokenResponse({bool minor = false}) => <String, Object?>{
      'access_token': minor ? 'test-token-minor' : 'test-token-adult',
      'token_type': 'bearer',
      'patient_id': minor ? 2 : 1,
      'health_id': minor ? 'UID-2026-482913' : 'NID-0001-DEMO',
      'id_type': minor ? 'Unique ID (Under 18)' : 'NID',
      'national_id': minor ? null : 'NID-0001-DEMO',
      'unique_id': minor ? 'UID-2026-482913' : null,
      'full_name': minor ? 'Rafi Hasan' : 'Al Nahian',
      'is_minor': minor,
    };

final Map<String, Object?> _profile = <String, Object?>{
  'id': 1,
  'health_id': 'NID-0001-DEMO',
  'id_type': 'NID',
  'national_id': 'NID-0001-DEMO',
  'unique_id': null,
  'full_name': 'Al Nahian',
  'date_of_birth': '1998-05-12',
  'age': 28,
  'is_minor': false,
  'gender': 'Male',
  'phone': '+8801700000000',
  'email': 'nahian.demo@nhrs.local',
  'created_at': '2026-01-01T10:00:00',
};

final Map<String, Object?> _recordSummary = <String, Object?>{
  'id': 1,
  'record_type': 'prescription',
  'record_type_label': 'Prescription',
  'description': 'Initial consultation: acute pharyngitis',
  'file_type': 'application/pdf',
  'uploaded_at': '2026-01-02T09:30:00.123456',
  'uploaded_by_name': 'Dr. John Doe',
  'blockchain_block_index': 1,
  'email_sent': false,
};

final Map<String, Object?> _medicine = <String, Object?>{
  'id': 1,
  'record_id': 1,
  'medicine_name': 'Amoxicillin 500mg',
  'dosage': '1 capsule',
  'frequency': '3 times daily',
  'duration': '7 days',
  'instructions': 'Take after meals',
  'is_dispensed': true,
  'dispensed_at': '2026-01-03T08:00:00',
  'dispensed_by_name': 'Rahim Uddin',
  'doctor_name': 'Dr. John Doe',
  'prescribed_at': '2026-01-02T09:30:00',
  'created_at': '2026-01-02T09:30:00',
};

final Map<String, Object?> _surgery = <String, Object?>{
  'id': 1,
  'procedure_name': 'Tonsillectomy',
  'urgency': 'urgent',
  'urgency_label': 'Urgent',
  'notes': 'Recurrent tonsillitis',
  'scheduled_date': '2026-02-10',
  'status': 'scheduled',
  'status_label': 'Scheduled',
  'doctor_name': 'Dr. John Doe',
  'doctor_specialty': 'Cardiologist',
  'record_id': 1,
  'created_at': '2026-01-02T09:30:00',
};

Map<String, Object?> _recordDetail() => <String, Object?>{
      ..._recordSummary,
      'patient_id': 1,
      'file_url': '/api/files/1',
      'email_sent_at': null,
      'email_recipient': null,
      'linked_test_names': <String>['Complete Blood Count'],
      'prescription_items': <Object?>[
        _medicine,
        <String, Object?>{
          ..._medicine,
          'id': 2,
          'medicine_name': 'Paracetamol 500mg',
          'is_dispensed': false,
          'dispensed_at': null,
          'dispensed_by_name': null,
        },
      ],
      'surgery_orders': <Object?>[_surgery],
    };

Map<String, Object?> _verification({required bool valid}) => <String, Object?>{
      'valid': valid,
      'record_id': 1,
      'block_index': 1,
      'stored_data_hash': _hashA,
      'computed_file_hash': valid ? _hashA : _hashB,
      'block_hash': _hashC,
      'previous_hash': _hashD,
      'checked_at': '2026-01-05T12:00:00.000001',
      'file_intact': valid,
      'block_intact': true,
      'link_intact': true,
      'message': valid
          ? 'Record #1 is authentic: its SHA-256 fingerprint matches block #1.'
          : 'TAMPERING DETECTED: the file no longer matches block #1.',
    };

Map<String, Object?> _center(int id, String name, String type, String label) => <String, Object?>{
      'id': id,
      'name': name,
      'center_type': type,
      'center_type_label': label,
      'address': 'House $id, Road 5, Dhanmondi, Dhaka',
      'phone': '+880 2 96610$id',
      'email': 'center$id@nhrs.local',
    };

final List<Map<String, Object?>> _centers = <Map<String, Object?>>[
  _center(1, 'Dhaka Central Medical & Diagnostic Center', 'medical_center', 'Medical Center'),
  _center(2, 'Popular Approved Diagnostic Hub', 'diagnostic_center', 'Diagnostic Center'),
  _center(4, 'CarePlus Pharmacy', 'pharmacy', 'Pharmacy'),
];

Map<String, Object?> _chamber(int id, String day, String start, String end, int centerId) {
  final center = _centers.firstWhere((entry) => entry['id'] == centerId);
  return <String, Object?>{
    'id': id,
    'day_of_week': day,
    'start_time': start,
    'end_time': end,
    'room_or_floor': 'Room 20$id',
    'center_id': centerId,
    'center_name': center['name'],
    'center_type': center['center_type'],
    'center_address': center['address'],
    'center_phone': center['phone'],
  };
}

final Map<String, Object?> _doctor = <String, Object?>{
  'id': 2,
  'full_name': 'Dr. John Doe',
  'specialty': 'Cardiologist',
  'bmdc_number': 'BMDC-A-10421',
  'qualification': 'MBBS, MD (Cardiology)',
  'center_id': 1,
  'center_name': 'Dhaka Central Medical & Diagnostic Center',
  'center_type': 'medical_center',
  'center_address': 'House 1, Road 5, Dhanmondi, Dhaka',
  'center_phone': '+880 2 9661001',
  // Deliberately out of order: the app sorts chambers Saturday -> Friday.
  'chambers': <Object?>[
    _chamber(4, 'Tuesday', '17:00', '20:00', 2),
    _chamber(1, 'Saturday', '16:00', '20:00', 1),
  ],
};

Map<String, Object?> _appointment({
  required int id,
  required String status,
  required String label,
  bool withDoctor = false,
}) =>
    <String, Object?>{
      'id': id,
      'symptoms': 'Chest pain and palpitations when climbing stairs',
      'suggested_specialties': <String>['Cardiologist'],
      'status': status,
      'status_label': label,
      'center_id': withDoctor ? 1 : null,
      'center_name': withDoctor ? 'Dhaka Central Medical & Diagnostic Center' : null,
      'doctor_id': withDoctor ? 2 : null,
      'doctor_name': withDoctor ? 'Dr. John Doe' : null,
      'doctor_specialty': withDoctor ? 'Cardiologist' : null,
      'created_at': '2026-01-04T10:00:00',
      'assigned_at': withDoctor ? '2026-01-04T11:00:00' : null,
      'completed_at': null,
    };

Map<String, Object?> _notification({
  required int id,
  required String kind,
  required String title,
  String? target,
  bool read = false,
}) =>
    <String, Object?>{
      'id': id,
      'kind': kind,
      'kind_label': kind == 'bill' ? 'Pharmacy bill' : 'Appointment',
      'title': title,
      'body': 'Details of $title',
      'target': target,
      'created_at': '2026-01-05T09:00:00',
      'read': read,
      'read_at': read ? '2026-01-05T09:05:00' : null,
    };

final List<Map<String, Object?>> _diagnosticOrders = <Map<String, Object?>>[
  <String, Object?>{
    'id': 3,
    'test_name': 'Lipid Profile',
    'instructions': 'Fasting for 10 hours',
    'status': 'ordered',
    'status_label': 'Ordered',
    'doctor_name': 'Dr. John Doe',
    'doctor_specialty': 'Cardiologist',
    'appointment_id': 7,
    'result_record_id': null,
    'created_at': '2026-01-04T12:00:00',
    'completed_at': null,
  },
  <String, Object?>{
    'id': 2,
    'test_name': 'Complete Blood Count',
    'instructions': null,
    'status': 'completed',
    'status_label': 'Completed',
    'doctor_name': 'Dr. John Doe',
    'doctor_specialty': 'Cardiologist',
    'appointment_id': 7,
    'result_record_id': 1,
    'created_at': '2026-01-03T12:00:00',
    'completed_at': '2026-01-04T09:00:00',
  },
];

Map<String, Object?> _bill({
  int id = 3,
  String pharmacy = 'CarePlus Pharmacy',
  bool paid = false,
  int subtotalPaisa = 45000,
  int discountPaisa = 2000,
}) {
  String taka(int paisa) => (paisa / 100).toStringAsFixed(2);
  final total = subtotalPaisa - discountPaisa;
  return <String, Object?>{
    'id': id,
    'bill_number': 'PH2-20261204-0000$id',
    'pharmacy_id': 4,
    'pharmacy_name': pharmacy,
    'pharmacy_address': 'House 4, Road 5, Dhanmondi, Dhaka',
    'pharmacy_phone': '+8801711000000',
    'pharmacist_name': 'Rahim Uddin',
    'subtotal': taka(subtotalPaisa),
    'discount': taka(discountPaisa),
    'total': taka(total),
    'subtotal_paisa': subtotalPaisa,
    'discount_paisa': discountPaisa,
    'total_paisa': total,
    'status': paid ? 'paid' : 'unpaid',
    'status_label': paid ? 'Paid' : 'Unpaid',
    'payment_method': paid ? 'mobile_banking' : null,
    'payment_method_label': paid ? 'Mobile Banking' : null,
    'note': null,
    'created_at': '2026-12-04T10:15:00',
    'paid_at': paid ? '2026-12-04T10:20:00' : null,
    'items': <Object?>[
      <String, Object?>{
        'id': 7,
        'product_id': 4,
        'product_name': 'Napa 500 mg',
        'category': 'medicine',
        'category_label': 'Medicine',
        'unit': 'strip',
        'unit_price': '12.00',
        'quantity': 3,
        'line_total': '36.00',
        'prescription_item_id': 12,
        'prescribed_medicine': 'Paracetamol',
        'prescription_record_id': 5,
      },
      <String, Object?>{
        'id': 8,
        'product_id': 9,
        'product_name': 'Digital Thermometer',
        'category': 'medical_device',
        'category_label': 'Medical Device',
        'unit': 'piece',
        'unit_price': '414.00',
        'quantity': 1,
        'line_total': '414.00',
        'prescription_item_id': null,
        'prescribed_medicine': null,
        'prescription_record_id': null,
      },
    ],
  };
}

http.Response _json(Object? body, [int status = 200]) => http.Response.bytes(
      utf8.encode(jsonEncode(body)),
      status,
      headers: const <String, String>{'content-type': 'application/json; charset=utf-8'},
    );

/// In-memory stand-in for the FastAPI patient API that records every request it receives.
class _FakeBackend {
  _FakeBackend({this.tampered = false});

  final bool tampered;
  final List<http.Request> requests = <http.Request>[];

  /// Pharmacy bills served by /api/patients/me/bills (newest first); tests mutate it.
  List<Map<String, Object?>> bills = <Map<String, Object?>>[_bill()];

  /// Change stamp served by /api/patients/me/live; tests change it to simulate server updates.
  String stamp = '0' * 32;

  /// Notifications served by /api/patients/me/notifications (newest first); tests mutate it.
  List<Map<String, Object?>> notifications = <Map<String, Object?>>[
    _notification(id: 1, kind: 'appointment', title: 'Appointment booked with Dr. John Doe', target: 'appointments'),
  ];

  int get unread => notifications.where((n) => n['read'] != true).length;

  late final MockClient client = MockClient(_handle);

  Future<http.Response> _handle(http.Request request) async {
    requests.add(request);
    final path = request.url.path;
    final isPost = request.method == 'POST';
    if (isPost && path == '/api/auth/login') return _json(_tokenResponse());
    if (isPost && path == '/api/auth/register') return _json(_tokenResponse(minor: true), 201);
    if (isPost && path == '/api/patients/me/notifications/read') {
      final ids = (jsonDecode(request.body) as Map<String, dynamic>)['ids'] as List<dynamic>?;
      var updated = 0;
      notifications = <Map<String, Object?>>[
        for (final n in notifications)
          if (n['read'] != true && (ids == null || ids.contains(n['id'])))
            <String, Object?>{...n, 'read': true}
          else
            n,
      ];
      updated = ids == null ? 0 : ids.length;
      return _json(<String, Object?>{'updated': updated, 'unread_count': unread});
    }
    final booking = RegExp(r'^/api/patients/me/appointments/(\d+)/doctor$').firstMatch(path);
    if (isPost && booking != null) {
      final id = int.parse(booking.group(1)!);
      return _json(<String, Object?>{
        ..._appointment(id: id, status: 'assigned', label: 'Doctor Booked', withDoctor: true),
      });
    }
    if (!request.headers.containsKey('Authorization') && path.startsWith('/api/patients/')) {
      return _json(<String, Object?>{'detail': 'Not authenticated'}, 401);
    }
    switch (path) {
      case '/api/patients/me':
        return _json(_profile);
      case '/api/patients/me/records':
        return _json(<Object?>[_recordSummary]);
      case '/api/patients/me/records/1':
        return _json(_recordDetail());
      case '/api/patients/me/records/1/verify':
        return _json(_verification(valid: !tampered));
      case '/api/patients/me/appointments':
        return _json(<Object?>[_appointment(id: 7, status: 'assigned', label: 'Doctor Booked', withDoctor: true)]);
      case '/api/patients/me/symptoms':
        return _json(
          <String, Object?>{
            'appointment': _appointment(id: 8, status: 'pending_assignment', label: 'Awaiting Doctor Choice'),
            'suggested_specialties': <Object?>[
              <String, Object?>{
                'specialty': 'Cardiologist',
                'score': 6,
                'matched_keywords': <String>['chest pain', 'palpitations'],
                'reason': 'Your symptoms (chest pain, palpitations) are commonly assessed by a Cardiologist.',
              },
            ],
            'doctors': <Object?>[_doctor],
            'fallback_used': false,
            'emergency': true,
            'red_flags': <String>['chest pain'],
            'emergency_message': 'Some of your symptoms (chest pain) can be signs of a medical emergency. '
                'Call 999 or go to the nearest hospital emergency department now.',
            'message': 'Your symptoms were recorded. Choose the doctor you want to see from the list below.',
          },
          201,
        );
      case '/api/patients/me/diagnostic-orders':
        return _json(_diagnosticOrders);
      case '/api/patients/me/prescriptions':
        return _json(<Object?>[_medicine]);
      case '/api/patients/me/surgeries':
        return _json(<Object?>[_surgery]);
      case '/api/patients/me/bills':
        return _json(bills);
      case '/api/patients/me/live':
        return _json(<String, Object?>{'stamp': stamp});
      case '/api/patients/me/notifications':
        return _json(<String, Object?>{'unread_count': unread, 'notifications': notifications});
      case '/api/centers':
        final type = request.url.queryParameters['center_type'];
        return _json(_centers.where((center) => type == null || center['center_type'] == type).toList());
      case '/api/doctors':
        return _json(<Object?>[_doctor]);
    }
    return _json(<String, Object?>{'detail': 'Not Found'}, 404);
  }
}

ApiService _installFakeApi(_FakeBackend backend) {
  final api = ApiService(client: backend.client, baseUrl: _testBaseUrl);
  apiService = api;
  return api;
}

// ---------------------------------------------------------------------------------------------
// Widget-test helpers
// ---------------------------------------------------------------------------------------------

/// A 360 x 780 dp phone screen, so layout overflows on narrow devices fail the tests.
void _usePhoneViewport(WidgetTester tester) {
  tester.view.physicalSize = const Size(1080, 2340);
  tester.view.devicePixelRatio = 3.0;
  addTearDown(tester.view.reset);
}

String _fieldText(WidgetTester tester, String key) {
  final field = tester.widget<TextField>(
    find.descendant(of: find.byKey(Key(key)), matching: find.byType(TextField)),
  );
  return field.controller?.text ?? '';
}

final Finder _verticalScrollable = find.byWidgetPredicate(
  (widget) => widget is Scrollable && widget.axisDirection == AxisDirection.down,
);

/// Scrolls the visible vertical list down until [finder] is on screen, then aligns it to the top.
///
/// Targets must be visited top to bottom. The list is moved with jumpTo instead of drag
/// gestures so text fields and buttons under the pointer can never swallow the scroll.
Future<void> _scrollTo(WidgetTester tester, Finder finder) async {
  final position = tester.state<ScrollableState>(_verticalScrollable.first).position;
  for (var step = 0; step < 80 && finder.evaluate().isEmpty; step++) {
    if (position.pixels >= position.maxScrollExtent) break;
    position.jumpTo(math.min(position.pixels + 200, position.maxScrollExtent));
    await tester.pump();
  }
  await tester.ensureVisible(finder);
  await tester.pumpAndSettle();
}

/// Brings [finder] into view (inside its scrollable) and taps it.
Future<void> _tapVisible(WidgetTester tester, Finder finder) async {
  await tester.ensureVisible(finder);
  await tester.pumpAndSettle();
  await tester.tap(finder);
  await tester.pumpAndSettle();
}

Finder _destination(String label) => find.widgetWithText(NavigationDestination, label);

/// Opens the date-of-birth picker, switches it to text input and enters [usDate] (MM/DD/YYYY).
Future<void> _enterDateOfBirth(WidgetTester tester, String usDate) async {
  await _tapVisible(tester, find.byKey(const Key('register-dob')));
  await tester.tap(find.byTooltip('Switch to input'));
  await tester.pumpAndSettle();
  final input = find.descendant(of: find.byType(Dialog), matching: find.byType(TextField));
  await tester.enterText(input, usDate);
  await tester.tap(find.text('OK'));
  await tester.pumpAndSettle();
}

void main() {
  setUp(() {
    // Mutable map: the test platform writes into it.
    FlutterSecureStorage.setMockInitialValues(<String, String>{});
    notificationCenter = NotificationCenter();
  });

  group('LoginScreen', () {
    testWidgets('renders its fields and the demo buttons fill both demo patients', (tester) async {
      _usePhoneViewport(tester);
      _installFakeApi(_FakeBackend());
      await tester.pumpWidget(const NhrsApp(startLoggedIn: false));
      await tester.pumpAndSettle();

      expect(find.text('National Digital Health Record System'), findsOneWidget);
      expect(find.text('National ID or Unique ID'), findsOneWidget);
      expect(find.text('Password'), findsOneWidget);
      expect(find.text('Sign In'), findsOneWidget);
      expect(find.text('Adult demo'), findsOneWidget);
      expect(find.text('Minor demo'), findsOneWidget);
      expect(find.text('Create an account'), findsOneWidget);

      await _tapVisible(tester, find.byKey(const Key('demo-adult')));
      expect(_fieldText(tester, 'login-identifier'), 'NID-0001-DEMO');
      expect(_fieldText(tester, 'login-password'), 'NID-0001-DEMO');

      await _tapVisible(tester, find.byKey(const Key('demo-minor')));
      expect(_fieldText(tester, 'login-identifier'), 'UID-2026-0001');
      expect(_fieldText(tester, 'login-password'), 'UID-2026-0001');
    });

    testWidgets('validates empty fields without calling the API', (tester) async {
      _usePhoneViewport(tester);
      final backend = _FakeBackend();
      _installFakeApi(backend);
      await tester.pumpWidget(const NhrsApp(startLoggedIn: false));
      await tester.pumpAndSettle();

      await _tapVisible(tester, find.byKey(const Key('login-submit')));

      expect(find.text('Please enter your National ID or Unique ID'), findsOneWidget);
      expect(find.text('Please enter your password'), findsOneWidget);
      expect(backend.requests, isEmpty);
    });

    testWidgets('shows the server message when the credentials are rejected', (tester) async {
      _usePhoneViewport(tester);
      apiService = ApiService(
        client: MockClient(
          (request) async => _json(<String, Object?>{'detail': 'Invalid ID or password'}, 401),
        ),
        baseUrl: _testBaseUrl,
      );
      await tester.pumpWidget(const NhrsApp(startLoggedIn: false));
      await tester.pumpAndSettle();

      await _tapVisible(tester, find.byKey(const Key('demo-adult')));
      await _tapVisible(tester, find.byKey(const Key('login-submit')));

      expect(find.text('Invalid ID or password'), findsOneWidget);
      expect(find.byType(LoginScreen), findsOneWidget);
      expect(find.byType(HomeShell), findsNothing);
    });
  });

  group('RegisterScreen', () {
    testWidgets('shows the NID field for adults and the Unique ID banner for minors', (tester) async {
      _usePhoneViewport(tester);
      _installFakeApi(_FakeBackend());
      await tester.pumpWidget(const NhrsApp(startLoggedIn: false));
      await tester.pumpAndSettle();
      await _tapVisible(tester, find.byKey(const Key('open-register')));

      expect(find.byType(RegisterScreen), findsOneWidget);
      expect(find.byKey(const ValueKey<String>('id-unknown')), findsOneWidget);

      await _enterDateOfBirth(tester, '06/15/2014');
      expect(find.text(_minorBanner), findsOneWidget);
      expect(find.byKey(const ValueKey<String>('register-nid')), findsNothing);

      await _enterDateOfBirth(tester, '05/12/1998');
      expect(find.byKey(const ValueKey<String>('register-nid')), findsOneWidget);
      expect(find.text(_minorBanner), findsNothing);
    });

    testWidgets('registering a minor shows the generated Health ID, then opens the home shell', (tester) async {
      _usePhoneViewport(tester);
      final backend = _FakeBackend();
      _installFakeApi(backend);
      await tester.pumpWidget(MaterialApp(theme: buildNhrsTheme(), home: const RegisterScreen()));
      await tester.pumpAndSettle();

      await tester.enterText(find.byKey(const Key('register-name')), 'Rafi Hasan');
      await _enterDateOfBirth(tester, '03/09/2013');
      await _tapVisible(tester, find.text('Male'));
      await tester.enterText(find.byKey(const Key('register-email')), 'rafi@nhrs.local');
      await tester.enterText(find.byKey(const Key('register-password')), 'StrongPass1');
      await tester.enterText(find.byKey(const Key('register-confirm')), 'StrongPass1');
      await _tapVisible(tester, find.byKey(const Key('register-submit')));

      final registerCall = backend.requests.singleWhere((request) => request.url.path == '/api/auth/register');
      final body = jsonDecode(registerCall.body) as Map<String, dynamic>;
      expect(body['full_name'], 'Rafi Hasan');
      expect(body['date_of_birth'], '2013-03-09');
      expect(body['gender'], 'Male');
      expect(body['email'], 'rafi@nhrs.local');
      expect(body.containsKey('national_id'), isFalse);
      expect(body.containsKey('phone'), isFalse);

      expect(find.text('Registration Successful'), findsOneWidget);
      expect(find.text('UID-2026-482913'), findsOneWidget);
      expect(find.text('ID type: Unique ID (Under 18)'), findsOneWidget);

      await tester.tap(find.text('Continue to My Records'));
      await tester.pumpAndSettle();
      expect(find.byType(HomeShell), findsOneWidget);
      expect(await apiService.getToken(), 'test-token-minor');
    });
  });

  group('Signed-in app', () {
    testWidgets('signs in and walks through every tab with a mocked API', (tester) async {
      _usePhoneViewport(tester);
      final backend = _FakeBackend();
      _installFakeApi(backend);
      await tester.pumpWidget(const NhrsApp(startLoggedIn: false));
      await tester.pumpAndSettle();

      await _tapVisible(tester, find.byKey(const Key('demo-adult')));
      await _tapVisible(tester, find.byKey(const Key('login-submit')));

      // Records tab.
      expect(find.byType(HomeShell), findsOneWidget);
      expect(find.text('Al Nahian'), findsOneWidget);
      expect(find.text('1 record on file'), findsOneWidget);
      expect(find.text('Block #1'), findsOneWidget);

      // Record detail: linked test, medicines, surgery, PDF button and blockchain verification.
      await tester.tap(find.text('Initial consultation: acute pharyngitis'));
      await tester.pumpAndSettle();
      expect(find.byType(RecordDetailScreen), findsOneWidget);
      expect(find.text('Complete Blood Count'), findsOneWidget);
      await _scrollTo(tester, find.text('Amoxicillin 500mg'));
      await _scrollTo(tester, find.text('Paracetamol 500mg'));
      expect(find.text('Not dispensed'), findsOneWidget);
      await _scrollTo(tester, find.text('Tonsillectomy'));
      await _scrollTo(tester, find.byKey(const Key('open-pdf')));
      await _scrollTo(tester, find.byKey(const Key('verify-record')));
      await tester.tap(find.byKey(const Key('verify-record')));
      await tester.pumpAndSettle();
      expect(find.text('VERIFIED'), findsOneWidget);
      expect(find.text('#1'), findsOneWidget);
      expect(find.text(_hashC), findsOneWidget);
      expect(find.text('PASS'), findsNWidgets(3));
      final verifyCall = backend.requests.last;
      expect(verifyCall.url.path, '/api/patients/me/records/1/verify');
      expect(verifyCall.headers['Authorization'], 'Bearer test-token-adult');
      Navigator.of(tester.element(find.text('VERIFIED'))).pop();
      await tester.pumpAndSettle();
      await tester.pageBack();
      await tester.pumpAndSettle();

      // Symptoms tab: triage results with BMDC number and the chamber schedule.
      await tester.tap(_destination('Symptoms'));
      await tester.pumpAndSettle();
      await tester.enterText(find.byKey(const Key('symptoms-input')), 'Chest pain and palpitations');
      await _scrollTo(tester, find.byKey(const Key('symptoms-submit')));
      await tester.tap(find.byKey(const Key('symptoms-submit')));
      await tester.pumpAndSettle();
      final symptomsCall = backend.requests.lastWhere((request) => request.url.path == '/api/patients/me/symptoms');
      expect((jsonDecode(symptomsCall.body) as Map<String, dynamic>)['symptoms'], 'Chest pain and palpitations');
      expect(find.text('Request #8 saved'), findsOneWidget);
      // Red-flag symptoms: an emergency banner with a Call 999 button above the suggestions.
      expect(find.byKey(const Key('emergency-banner')), findsOneWidget);
      expect(find.text('This may be an emergency'), findsOneWidget);
      expect(find.text('Call 999'), findsOneWidget);
      await _scrollTo(tester, find.text('chest pain').last); // the specialty's matched keyword (the first is the red-flag chip)
      await _scrollTo(tester, find.text('BMDC-A-10421'));
      expect(find.text('BMDC Reg. No.'), findsOneWidget);
      await _scrollTo(tester, find.text('Saturday  ·  4:00 PM - 8:00 PM'));
      await _scrollTo(tester, find.text('Tuesday  ·  5:00 PM - 8:00 PM'));
      // Nothing is booked automatically: the patient chooses the doctor.
      final bookCallsBefore = backend.requests.where((r) => r.url.path.endsWith('/doctor')).length;
      expect(bookCallsBefore, 0);
      await _scrollTo(tester, find.text('Book this doctor'));
      await tester.tap(find.text('Book this doctor'));
      await tester.pumpAndSettle();
      final bookCall = backend.requests.lastWhere((r) => r.url.path == '/api/patients/me/appointments/8/doctor');
      expect((jsonDecode(bookCall.body) as Map<String, dynamic>)['doctor_id'], 2);
      expect(find.text('Booked'), findsWidgets);
      expect(find.text('Book this doctor'), findsNothing);
      await _scrollTo(tester, find.text('Request #7'));
      expect(find.text('Doctor Booked'), findsWidgets);
      expect(find.byKey(const Key('change-doctor-7')), findsOneWidget);

      // Care & Orders tab: diagnostics + centers, medicines and surgeries.
      await tester.tap(_destination('Care & Orders'));
      await tester.pumpAndSettle();
      expect(find.text('Lipid Profile'), findsOneWidget);
      await _scrollTo(tester, find.text('View report'));
      await _scrollTo(tester, find.text('Popular Approved Diagnostic Hub'));
      expect(find.text('CarePlus Pharmacy'), findsNothing);
      final centersCall = backend.requests.lastWhere((request) => request.url.path == '/api/centers');
      expect(centersCall.url.queryParameters['center_type'], 'diagnostic_center');
      await tester.tap(find.widgetWithText(Tab, 'Medicines'));
      await tester.pumpAndSettle();
      expect(find.text('Amoxicillin 500mg'), findsOneWidget);
      expect(find.text('Prescription #1'), findsOneWidget);
      await tester.tap(find.widgetWithText(Tab, 'Surgeries'));
      await tester.pumpAndSettle();
      expect(find.text('Tonsillectomy'), findsOneWidget);
      expect(find.text('Urgent'), findsOneWidget);
      expect(find.text('Scheduled'), findsWidgets);

      // Bills tab.
      await tester.tap(_destination('Bills'));
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('bills-summary')), findsOneWidget);
      expect(find.byKey(const Key('bill-card-3')), findsOneWidget);
      expect(liveSync.isRunning, isTrue);

      // Profile tab and sign-out.
      await tester.tap(_destination('Profile'));
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('profile-health-id')), findsOneWidget);
      expect(find.text('nahian.demo@nhrs.local'), findsOneWidget);
      expect(find.byKey(const Key('minor-badge')), findsNothing);
      await _scrollTo(tester, find.byKey(const Key('sign-out')));
      await tester.tap(find.byKey(const Key('sign-out')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('confirm-sign-out')));
      await tester.pumpAndSettle();
      expect(find.byType(LoginScreen), findsOneWidget);
      expect(find.byType(HomeShell), findsNothing);
      expect(await apiService.getToken(), isNull);
      expect(liveSync.isRunning, isFalse);
      expect(liveSync.isPolling, isFalse);
    });

    testWidgets('a tampered document shows the red TAMPERED sheet', (tester) async {
      _usePhoneViewport(tester);
      FlutterSecureStorage.setMockInitialValues(<String, String>{'nhrs_access_token': 'test-token-adult'});
      _installFakeApi(_FakeBackend(tampered: true));
      await tester.pumpWidget(MaterialApp(theme: buildNhrsTheme(), home: const RecordDetailScreen(recordId: 1)));
      await tester.pumpAndSettle();

      await _scrollTo(tester, find.byKey(const Key('verify-record')));
      await tester.tap(find.byKey(const Key('verify-record')));
      // The warning icon pulses forever, so the sheet is pumped for a fixed time instead of settled.
      for (var i = 0; i < 8; i++) {
        await tester.pump(const Duration(milliseconds: 200));
      }

      expect(find.text('TAMPERED'), findsOneWidget);
      expect(find.text('Warning: tampering detected'), findsOneWidget);
      expect(find.text(_hashB), findsOneWidget);
      expect(find.text('FAIL'), findsOneWidget);
      expect(find.text('PASS'), findsNWidgets(2));
    });

    testWidgets('an expired session (401) returns the app to the login screen', (tester) async {
      _usePhoneViewport(tester);
      FlutterSecureStorage.setMockInitialValues(<String, String>{'nhrs_access_token': 'expired-token'});
      apiService = ApiService(
        client: MockClient(
          (request) async => _json(<String, Object?>{'detail': 'Could not validate credentials'}, 401),
        ),
        baseUrl: _testBaseUrl,
      );
      await tester.pumpWidget(const NhrsApp(startLoggedIn: true));
      await tester.pumpAndSettle();

      expect(find.byType(LoginScreen), findsOneWidget);
      expect(find.byType(HomeShell), findsNothing);
      expect(find.text(ApiService.sessionExpiredMessage), findsOneWidget);
      expect(await apiService.getToken(), isNull);
    });

    testWidgets('the Bills tab shows a bill, its receipt, and live paid / new-bill updates', (tester) async {
      _usePhoneViewport(tester);
      FlutterSecureStorage.setMockInitialValues(<String, String>{'nhrs_access_token': 'test-token-adult'});
      final backend = _FakeBackend();
      _installFakeApi(backend);
      await tester.pumpWidget(const NhrsApp(startLoggedIn: true));
      await tester.pumpAndSettle();

      await tester.tap(_destination('Bills'));
      await tester.pumpAndSettle();
      final card = find.byKey(const Key('bill-card-3'));
      expect(find.descendant(of: card, matching: find.text('CarePlus Pharmacy')), findsOneWidget);
      expect(find.descendant(of: card, matching: find.text('PH2-20261204-00003')), findsOneWidget);
      expect(find.descendant(of: card, matching: find.text('৳430.00')), findsOneWidget);
      expect(find.descendant(of: card, matching: find.text('Unpaid')), findsOneWidget);
      expect(find.descendant(of: card, matching: find.textContaining('2 items')), findsOneWidget);
      final summary = find.byKey(const Key('bills-summary'));
      expect(find.descendant(of: summary, matching: find.text('৳430.00')), findsOneWidget);
      expect(find.descendant(of: summary, matching: find.text('1 unpaid')), findsOneWidget);
      final billsCall = backend.requests.lastWhere((request) => request.url.path == '/api/patients/me/bills');
      expect(billsCall.headers['Authorization'], 'Bearer test-token-adult');

      // Itemised receipt.
      await tester.tap(card);
      await tester.pumpAndSettle();
      final receipt = find.byKey(const Key('bill-receipt'));
      expect(find.descendant(of: receipt, matching: find.text('Napa 500 mg')), findsOneWidget);
      expect(find.descendant(of: receipt, matching: find.text('3 strip x ৳12.00')), findsOneWidget);
      expect(find.descendant(of: receipt, matching: find.text('৳36.00')), findsOneWidget);
      expect(
        find.descendant(of: receipt, matching: find.text('Prescribed: Paracetamol (Prescription #5)')),
        findsOneWidget,
      );
      final receiptScroll = find.descendant(of: receipt, matching: find.byType(Scrollable)).first;
      await tester.scrollUntilVisible(
        find.descendant(of: receipt, matching: find.text('- ৳20.00')),
        200,
        scrollable: receiptScroll,
      );
      expect(find.descendant(of: receipt, matching: find.text('Subtotal')), findsOneWidget);
      tester.state<ScrollableState>(receiptScroll).position.jumpTo(0);
      await tester.pumpAndSettle();

      // The pharmacist marks the bill paid: the open receipt, the list and a SnackBar follow
      // within one polling interval, with no manual refresh.
      final recordsCallsBefore =
          backend.requests.where((request) => request.url.path == '/api/patients/me/records').length;
      backend.bills = <Map<String, Object?>>[_bill(paid: true)];
      backend.notifications = <Map<String, Object?>>[
        _notification(id: 2, kind: 'bill', title: 'Bill PH2-20261204-00003 paid: ৳430.00', target: 'bills/3'),
        ...backend.notifications,
      ];
      backend.stamp = '1' * 32;
      await tester.pump(LiveSync.defaultInterval);
      await tester.pumpAndSettle();
      expect(find.descendant(of: receipt, matching: find.textContaining('Paid by Mobile Banking')), findsOneWidget);
      expect(find.text('Bill PH2-20261204-00003 paid: ৳430.00'), findsOneWidget);
      // Other tabs refreshed silently too.
      expect(
        backend.requests.where((request) => request.url.path == '/api/patients/me/records').length,
        greaterThan(recordsCallsBefore),
      );
      Navigator.of(tester.element(receipt)).pop();
      await tester.pumpAndSettle();
      expect(find.descendant(of: card, matching: find.text('Paid')), findsOneWidget);
      expect(find.descendant(of: summary, matching: find.text('All paid')), findsOneWidget);

      // A new bill arrives.
      backend.bills = <Map<String, Object?>>[
        _bill(id: 4, pharmacy: 'Lazz Pharma', subtotalPaisa: 12000, discountPaisa: 0),
        _bill(paid: true),
      ];
      backend.notifications = <Map<String, Object?>>[
        _notification(id: 3, kind: 'bill', title: 'New bill from Lazz Pharma: ৳120.00', target: 'bills/4'),
        ...backend.notifications,
      ];
      backend.stamp = '2' * 32;
      await tester.pump(LiveSync.defaultInterval);
      await tester.pumpAndSettle();
      expect(find.text('New bill from Lazz Pharma: ৳120.00'), findsOneWidget);
      expect(find.byKey(const Key('bill-card-4')), findsOneWidget);

      // An unchanged stamp does not trigger another refetch.
      final billCalls = backend.requests.where((request) => request.url.path == '/api/patients/me/bills').length;
      await tester.pump(LiveSync.defaultInterval);
      await tester.pumpAndSettle();
      expect(backend.requests.where((request) => request.url.path == '/api/patients/me/bills').length, billCalls);
    });

    testWidgets('the bell counts unread notifications; opening one marks it read and shows its tab', (tester) async {
      _usePhoneViewport(tester);
      FlutterSecureStorage.setMockInitialValues(<String, String>{'nhrs_access_token': 'test-token-adult'});
      final backend = _FakeBackend()
        ..notifications = <Map<String, Object?>>[
          _notification(id: 5, kind: 'appointment', title: 'Appointment booked with Dr. John Doe', target: 'appointments'),
          _notification(id: 4, kind: 'bill', title: 'Old receipt', target: 'bills/3', read: true),
        ];
      _installFakeApi(backend);
      await tester.pumpWidget(const NhrsApp(startLoggedIn: true));
      await tester.pumpAndSettle();

      final bell = find.byKey(const Key('notification-bell'));
      expect(bell, findsOneWidget);
      expect(find.descendant(of: bell, matching: find.text('1')), findsOneWidget);

      await tester.tap(bell);
      await tester.pumpAndSettle();
      expect(find.byType(NotificationsScreen), findsOneWidget);
      expect(find.text('Appointment booked with Dr. John Doe'), findsOneWidget);
      expect(find.text('Old receipt'), findsOneWidget);

      await tester.tap(find.byKey(const Key('notification-5')));
      await tester.pumpAndSettle();
      final readCall = backend.requests.lastWhere((r) => r.url.path == '/api/patients/me/notifications/read');
      expect((jsonDecode(readCall.body) as Map<String, dynamic>)['ids'], <int>[5]);
      expect(find.byType(NotificationsScreen), findsNothing);
      expect(find.text('Symptom Checker'), findsOneWidget);
      expect(notificationCenter.unreadCount, 0);
      expect(find.descendant(of: find.byKey(const Key('notification-bell')).first, matching: find.text('1')), findsNothing);
    });

    testWidgets('a new notification arrives live with a SnackBar whose View opens the record', (tester) async {
      _usePhoneViewport(tester);
      FlutterSecureStorage.setMockInitialValues(<String, String>{'nhrs_access_token': 'test-token-adult'});
      final backend = _FakeBackend();
      _installFakeApi(backend);
      await tester.pumpWidget(const NhrsApp(startLoggedIn: true));
      await tester.pumpAndSettle();
      // The first feed of a session is never announced.
      expect(find.byKey(const Key('notification-snackbar')), findsNothing);

      backend.notifications = <Map<String, Object?>>[
        _notification(id: 9, kind: 'report', title: 'Lab Report ready: Lipid Profile', target: 'records/1'),
        ...backend.notifications,
      ];
      backend.stamp = '9' * 32;
      await tester.pump(LiveSync.defaultInterval);
      await tester.pumpAndSettle();
      expect(find.text('Lab Report ready: Lipid Profile'), findsOneWidget);
      expect(notificationCenter.unreadCount, 2);

      await tester.tap(find.text('View'));
      await tester.pumpAndSettle();
      expect(find.byType(RecordDetailScreen), findsOneWidget);
      final readCall = backend.requests.lastWhere((r) => r.url.path == '/api/patients/me/notifications/read');
      expect((jsonDecode(readCall.body) as Map<String, dynamic>)['ids'], <int>[9]);
    });

    testWidgets('the Bills tab shows its empty state', (tester) async {
      _usePhoneViewport(tester);
      FlutterSecureStorage.setMockInitialValues(<String, String>{'nhrs_access_token': 'test-token-adult'});
      _installFakeApi(_FakeBackend()..bills = <Map<String, Object?>>[]);
      await tester.pumpWidget(const NhrsApp(startLoggedIn: true));
      await tester.pumpAndSettle();
      await tester.tap(_destination('Bills'));
      await tester.pumpAndSettle();
      expect(find.text('No pharmacy bills yet'), findsOneWidget);
      expect(find.text('When a pharmacy hands you medicines, the bill appears here automatically.'), findsOneWidget);
    });
  });

  group('LiveSync', () {
    test('notifies only when the stamp changes, swallows errors and stops after logout', () async {
      final responses = <Object>['a', 'a', 'b', const ApiException(null, 'offline'), 'b', 'c'];
      var calls = 0;
      final sync = LiveSync(
        interval: const Duration(hours: 1),
        observeLifecycle: false,
        fetchStamp: () async {
          final next = responses[calls++];
          if (next is ApiException) throw next;
          return next as String;
        },
      );
      var notifications = 0;
      sync.addListener(() => notifications++);

      await sync.start(); // 'a' is the baseline.
      expect(sync.isRunning, isTrue);
      expect(sync.lastStamp, 'a');
      expect(notifications, 0);
      expect(await sync.checkNow(), isFalse); // 'a' again.
      expect(await sync.checkNow(), isTrue); // 'b'.
      expect(sync.value, 1);
      expect(await sync.checkNow(), isFalse); // network error, swallowed.
      expect(await sync.checkNow(), isFalse); // still 'b'.
      expect(notifications, 1);

      sync.stop();
      expect(sync.isRunning, isFalse);
      expect(sync.isPolling, isFalse);
      expect(sync.lastStamp, isNull);
      expect(await sync.checkNow(), isFalse);
      expect(calls, 5, reason: 'no request is made after stop()');
      expect(sync.value, 1);
      sync.dispose();
    });

    test('a rejected session (401) stops polling', () async {
      final sync = LiveSync(
        interval: const Duration(hours: 1),
        observeLifecycle: false,
        fetchStamp: () async => throw const ApiException(401, ApiService.sessionExpiredMessage),
      );
      await sync.start();
      expect(sync.isRunning, isFalse);
      expect(sync.isPolling, isFalse);
      sync.dispose();
    });

    testWidgets('polls on its interval, pauses in the background and polls at once on resume', (tester) async {
      var calls = 0;
      final sync = LiveSync(fetchStamp: () async => 'stamp-${calls++ < 2 ? 0 : 1}');
      var notifications = 0;
      sync.addListener(() => notifications++);

      await sync.start();
      expect(calls, 1);
      await tester.pump(LiveSync.defaultInterval);
      expect(calls, 2);
      expect(notifications, 0);

      tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
      tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.hidden);
      tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.paused);
      expect(sync.isPolling, isFalse);
      await tester.pump(LiveSync.defaultInterval * 3);
      expect(calls, 2, reason: 'no polling in the background');

      tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.hidden);
      tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
      tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
      await tester.pump();
      expect(calls, 3, reason: 'resuming polls immediately');
      expect(notifications, 1);
      expect(sync.isPolling, isTrue);

      sync.dispose();
      expect(sync.isPolling, isFalse);
    });
  });

  group('ApiService', () {
    test('login posts the identifier, stores the session and caches the identity', () async {
      final backend = _FakeBackend();
      final api = ApiService(client: backend.client, baseUrl: 'http://nhrs.test:8000/');

      final session = await api.login('  NID-0001-DEMO ', 'NID-0001-DEMO');

      final request = backend.requests.single;
      expect(request.url.toString(), 'http://nhrs.test:8000/api/auth/login');
      expect(request.headers.containsKey('Authorization'), isFalse);
      expect(jsonDecode(request.body), <String, Object?>{'identifier': 'NID-0001-DEMO', 'password': 'NID-0001-DEMO'});
      expect(session.healthId, 'NID-0001-DEMO');
      expect(session.idType, 'NID');
      expect(session.isMinor, isFalse);
      expect(await api.getToken(), 'test-token-adult');
      expect(await api.isLoggedIn(), isTrue);
      final identity = await api.getSessionIdentity();
      expect(identity?.fullName, 'Al Nahian');
      expect(identity?.healthId, 'NID-0001-DEMO');
      expect(identity?.initials, 'AN');

      await api.logout();
      expect(await api.getToken(), isNull);
      expect(await api.getSessionIdentity(), isNull);
    });

    test('FastAPI 422 validation errors become one readable message', () async {
      final api = ApiService(
        client: MockClient(
          (request) async => _json(<String, Object?>{
            'detail': <Object?>[
              <String, Object?>{
                'type': 'value_error',
                'loc': <Object?>['body'],
                'msg': 'Value error, national_id is required for patients aged 18 or older',
              },
              <String, Object?>{
                'type': 'string_too_short',
                'loc': <Object?>['body', 'password'],
                'msg': 'String should have at least 8 characters',
              },
            ],
          }, 422),
        ),
        baseUrl: _testBaseUrl,
      );

      await expectLater(
        api.register(
          fullName: 'Adult Patient',
          dateOfBirth: '1990-01-01',
          gender: 'Female',
          email: 'adult@nhrs.local',
          password: 'short',
        ),
        throwsA(
          isA<ApiException>().having((e) => e.statusCode, 'statusCode', 422).having(
                (e) => e.message,
                'message',
                'National ID is required for patients aged 18 or older\n'
                    'Password: String should have at least 8 characters',
              ),
        ),
      );
    });

    test('a plain detail string and a non-JSON body are both reported', () async {
      final conflict = ApiService(
        client: MockClient(
          (request) async => _json(
            <String, Object?>{'detail': 'The e-mail address a@b.co is already registered to another patient.'},
            409,
          ),
        ),
        baseUrl: _testBaseUrl,
      );
      await expectLater(
        conflict.login('X-1', 'secret'),
        throwsA(
          isA<ApiException>()
              .having((e) => e.isConflict, 'isConflict', isTrue)
              .having((e) => e.message, 'message', contains('already registered')),
        ),
      );
      expect(ApiService.describeErrorBody(502, '<html>Bad gateway</html>'), contains('HTTP 502'));
      expect(ApiService.describeErrorBody(404, ''), 'The requested information was not found.');
    });

    test('concurrent 401 responses clear the session and notify exactly once', () async {
      FlutterSecureStorage.setMockInitialValues(<String, String>{
        'nhrs_access_token': 'stale-token',
        'nhrs_full_name': 'Al Nahian',
      });
      final seenAuthHeaders = <String?>[];
      final api = ApiService(
        client: MockClient((request) async {
          seenAuthHeaders.add(request.headers['Authorization']);
          return _json(<String, Object?>{'detail': 'Could not validate credentials'}, 401);
        }),
        baseUrl: _testBaseUrl,
      );
      final events = <String>[];
      final subscription = api.sessionExpired.listen(events.add);

      final outcomes = await Future.wait<Object?>([
        api.getRecords().then<Object?>((value) => value, onError: (Object error) => error),
        api.getProfile().then<Object?>((value) => value, onError: (Object error) => error),
      ]);
      await Future<void>.delayed(Duration.zero);

      expect(seenAuthHeaders, <String?>['Bearer stale-token', 'Bearer stale-token']);
      expect(outcomes, everyElement(isA<ApiException>().having((e) => e.isUnauthorized, 'isUnauthorized', isTrue)));
      expect(events, <String>[ApiService.sessionExpiredMessage]);
      expect(await api.getToken(), isNull);
      expect(await api.isLoggedIn(), isFalse);
      expect(await api.getSessionIdentity(), isNull);
      await subscription.cancel();
      api.dispose();
    });

    test('network failures and timeouts become ApiException without a status code', () async {
      final offline = ApiService(
        client: MockClient((request) async => throw http.ClientException('Connection refused')),
        baseUrl: _testBaseUrl,
      );
      await expectLater(
        offline.getCenters(),
        throwsA(isA<ApiException>().having((e) => e.isNetworkError, 'isNetworkError', isTrue)),
      );

      final slow = ApiService(
        client: MockClient((request) async {
          await Future<void>.delayed(const Duration(milliseconds: 300));
          return _json(<Object?>[]);
        }),
        baseUrl: _testBaseUrl,
        timeout: const Duration(milliseconds: 50),
      );
      await expectLater(
        slow.getDoctors(specialty: 'Cardiologist'),
        throwsA(
          isA<ApiException>()
              .having((e) => e.isNetworkError, 'isNetworkError', isTrue)
              .having((e) => e.message, 'message', contains('did not respond within 50 ms')),
        ),
      );
    });

    test('scheme-less server addresses are normalised to http://', () async {
      expect(ApiService.normalizeBaseUrl('localhost:8765'), 'http://localhost:8765');
      expect(ApiService.normalizeBaseUrl(' 192.168.0.105:8000/ '), 'http://192.168.0.105:8000');
      expect(ApiService.normalizeBaseUrl('nhrs.local:8000'), 'http://nhrs.local:8000');
      expect(ApiService.normalizeBaseUrl('https://nhrs.example.org/'), 'https://nhrs.example.org');

      for (final address in <String>['localhost:8765', '192.168.0.105:8000']) {
        final requested = <Uri>[];
        final api = ApiService(
          client: MockClient((request) async {
            requested.add(request.url);
            return _json(<Object?>[]);
          }),
          baseUrl: address,
        );
        expect(api.hasUsableBaseUrl, isTrue);
        expect(await api.getCenters(), isEmpty);
        expect(requested.single.toString(), startsWith('http://$address/api/'));
      }
    });

    test('an unusable server address becomes an ApiException, not an uncaught error', () async {
      for (final address in <String>['http://', 'ftp://files.nhrs.local', ':8000', 'http://[::zz]:8000', '']) {
        var contacted = false;
        final api = ApiService(
          client: MockClient((request) async {
            contacted = true;
            return _json(<Object?>[]);
          }),
          baseUrl: address,
        );
        expect(api.hasUsableBaseUrl, isFalse, reason: address);
        await expectLater(
          api.login('NID-0001-DEMO', 'NID-0001-DEMO'),
          throwsA(
            isA<ApiException>()
                .having((e) => e.isNetworkError, 'isNetworkError', isTrue)
                .having((e) => e.message, 'message', startsWith('Invalid NHRS server address'))
                .having((e) => e.message, 'message', contains('http://192.168.0.105:8000')),
          ),
          reason: address,
        );
        await expectLater(api.getCenters(), throwsA(isA<ApiException>()), reason: address);
        expect(contacted, isFalse, reason: address);
      }
    });

    test('errors that are not Exceptions while building a request become ApiException', () async {
      final api = ApiService(
        client: MockClient((request) async => throw ArgumentError('No host specified in URI ${request.url}')),
        baseUrl: _testBaseUrl,
      );
      await expectLater(
        api.getCenters(),
        throwsA(
          isA<ApiException>()
              .having((e) => e.isNetworkError, 'isNetworkError', isTrue)
              .having((e) => e.message, 'message', startsWith('Invalid NHRS server address')),
        ),
      );
      final broken = ApiService(
        client: MockClient((request) async => throw StateError('socket closed')),
        baseUrl: _testBaseUrl,
      );
      await expectLater(
        broken.getCenters(),
        throwsA(isA<ApiException>().having((e) => e.message, 'message', contains('Network error while contacting'))),
      );
    });

    test('patient endpoints refuse to run without a stored token', () async {
      final backend = _FakeBackend();
      final api = ApiService(client: backend.client, baseUrl: _testBaseUrl);

      await expectLater(
        api.getRecords(),
        throwsA(isA<ApiException>().having((e) => e.isUnauthorized, 'isUnauthorized', isTrue)),
      );
      expect(backend.requests, isEmpty);
    });

    test('directory filters are sent as query parameters and file URLs carry the token', () async {
      final backend = _FakeBackend();
      final api = ApiService(client: backend.client, baseUrl: _testBaseUrl);

      final diagnosticCenters = await api.getCenters(centerType: 'diagnostic_center');
      final doctors = await api.getDoctors(specialty: 'ENT Specialist');

      expect(diagnosticCenters.map((center) => center.name), <String>['Popular Approved Diagnostic Hub']);
      expect(backend.requests[0].url.queryParameters, <String, String>{'center_type': 'diagnostic_center'});
      expect(backend.requests[1].url.queryParameters, <String, String>{'specialty': 'ENT Specialist'});
      expect(doctors.single.bmdcNumber, 'BMDC-A-10421');
      expect(api.getFileUrl(5), '$_testBaseUrl/api/files/5');
      expect(api.getFileDownloadUrl(5, 'a b+c'), '$_testBaseUrl/api/files/5?token=a+b%2Bc');
      expect(api.authorizationHeaders('abc'), <String, String>{'Authorization': 'Bearer abc'});
    });

    test('getBills and getLiveStamp send the bearer token and parse the responses', () async {
      FlutterSecureStorage.setMockInitialValues(<String, String>{'nhrs_access_token': 'test-token-adult'});
      final backend = _FakeBackend()..stamp = 'f' * 32;
      final api = ApiService(client: backend.client, baseUrl: _testBaseUrl);

      final bills = await api.getBills();
      final stamp = await api.getLiveStamp();

      expect(backend.requests.map((request) => request.url.path), <String>[
        '/api/patients/me/bills',
        '/api/patients/me/live',
      ]);
      for (final request in backend.requests) {
        expect(request.method, 'GET');
        expect(request.headers['Authorization'], 'Bearer test-token-adult');
      }
      expect(bills.single.billNumber, 'PH2-20261204-00003');
      expect(bills.single.totalPaisa, 43000);
      expect(stamp, 'f' * 32);

      final blankStamp = ApiService(
        client: MockClient((request) async => _json(<String, Object?>{'stamp': ''})),
        baseUrl: _testBaseUrl,
      );
      await expectLater(blankStamp.getLiveStamp(), throwsA(isA<ApiException>()));
    });

    test('expired JWTs are detected from their exp claim', () {
      String jwt(int exp) {
        final header = base64Url.encode(utf8.encode('{"alg":"HS256","typ":"JWT"}')).replaceAll('=', '');
        final payload = base64Url.encode(utf8.encode('{"sub":"NID-0001-DEMO","exp":$exp}')).replaceAll('=', '');
        return '$header.$payload.signature';
      }

      final now = DateTime.utc(2026, 12, 3, 12);
      final nowSeconds = now.millisecondsSinceEpoch ~/ 1000;
      expect(ApiService.isJwtExpired(jwt(nowSeconds - 60), now: now), isTrue);
      expect(ApiService.isJwtExpired(jwt(nowSeconds + 3600), now: now), isFalse);
      expect(ApiService.isJwtExpired('opaque-token', now: now), isFalse);
    });
  });

  group('Models', () {
    test('naive server timestamps are treated as UTC', () {
      final record = MedicalRecord.fromJson(_recordSummary);
      expect(record.uploadedAt?.toUtc(), DateTime.utc(2026, 1, 2, 9, 30, 0, 123, 456));
      expect(tryParseServerDateTime('2026-01-02T09:30:00+06:00')?.toUtc(), DateTime.utc(2026, 1, 2, 3, 30));
      expect(tryParseServerDateTime('2026-01-02T09:30:00Z')?.toUtc(), DateTime.utc(2026, 1, 2, 9, 30));
      expect(tryParseServerDateTime('not a date'), isNull);
      expect(tryParseServerDateTime(null), isNull);
      expect(record.isPdf, isTrue);
      expect(record.isAnchored, isTrue);
      expect(record.blockchainBlockIndex, 1);
    });

    test('record detail parses linked tests, medicines and surgeries', () {
      final record = MedicalRecord.fromJson(_recordDetail());
      expect(record.linkedTestNames, <String>['Complete Blood Count']);
      expect(record.prescriptionItems.map((item) => item.medicineName), <String>[
        'Amoxicillin 500mg',
        'Paracetamol 500mg',
      ]);
      expect(record.prescriptionItems.first.isDispensed, isTrue);
      expect(record.prescriptionItems.last.isDispensed, isFalse);
      expect(record.surgeryOrders.single.urgencyLabel, 'Urgent');
      expect(formatCalendarDate(record.surgeryOrders.single.scheduledDate), '10 February 2026');
    });

    test('models tolerate missing optional keys and loose types', () {
      final record = MedicalRecord.fromJson(<String, dynamic>{'id': '3', 'record_type': 'lab_report', 'file_type': 'image/png'});
      expect(record.id, 3);
      expect(record.recordTypeLabel, 'Lab Report');
      expect(record.isImage, isTrue);
      expect(record.isAnchored, isFalse);
      expect(record.uploadedAt, isNull);
      expect(record.prescriptionItems, isEmpty);

      final patient = Patient.fromJson(<String, dynamic>{
        'id': 2,
        'unique_id': 'UID-2026-0001',
        'full_name': 'Minor Demo',
        'date_of_birth': '2014-06-15',
        'gender': 'Female',
      });
      expect(patient.healthId, 'UID-2026-0001');
      expect(patient.idType, kUniqueIdType);
      expect(patient.idLabel, 'UID');
      expect(patient.isMinor, isTrue);

      final integrity = IntegrityResult.fromJson(<String, dynamic>{'valid': 0, 'record_id': 9, 'checked_at': 'x'});
      expect(integrity.valid, isFalse);
      expect(integrity.fileIntact, isNull);
      expect(integrity.message, contains('Tampering detected'));
    });

    test('triage response sorts chambers Saturday to Friday and formats hours', () {
      final triage = SymptomTriageResponse.fromJson(<String, dynamic>{
        'appointment': _appointment(id: 8, status: 'pending_assignment', label: 'Awaiting Doctor Choice'),
        'suggested_specialties': <Object?>[
          <String, Object?>{'specialty': 'Pediatrician', 'score': 1, 'reason': 'Under 18.'},
        ],
        'doctors': <Object?>[_doctor],
        'message': 'Recorded.',
      });
      final chambers = triage.doctors.single.chambers;
      expect(chambers.map((chamber) => chamber.dayOfWeek), <String>['Saturday', 'Tuesday']);
      expect(chambers.first.hoursLabel, '4:00 PM - 8:00 PM');
      expect(chambers.first.centerTypeLabel, 'Medical Center');
      expect(triage.suggestedSpecialties.single.matchedKeywords, isEmpty);
      expect(triage.appointment.progressStep, 0);
      expect(triage.fallbackUsed, isFalse);
      expect(triage.emergency, isFalse);
      expect(triage.redFlags, isEmpty);
      expect(triage.emergencyMessage, isNull);
      expect(triage.doctors.single.initials, 'JD');
    });

    test('notification feeds parse targets, read flags and the unread count', () {
      final feed = NotificationFeed.fromJson(<String, dynamic>{
        'unread_count': 1,
        'notifications': <Object?>[
          _notification(id: 2, kind: 'bill', title: 'New bill', target: 'bills/7'),
          _notification(id: 1, kind: 'report', title: 'Report', read: true),
        ],
      });
      expect(feed.unreadCount, 1);
      expect(feed.notifications.first.target, 'bills/7');
      expect(feed.notifications.first.icon, Icons.receipt_long_outlined);
      expect(feed.notifications.last.read, isTrue);
      expect(feed.notifications.first.markedRead().read, isTrue);
      final loose = NotificationFeed.fromJson(<String, dynamic>{
        'notifications': <Object?>[<String, Object?>{'id': 3}],
      });
      expect(loose.unreadCount, 1);
      expect(loose.notifications.single.title, 'Update');
    });

    test('pharmacy bills parse amounts, items and naive UTC timestamps', () {
      final bill = PharmacyBill.fromJson(_bill(paid: true));
      expect(bill.id, 3);
      expect(bill.pharmacyName, 'CarePlus Pharmacy');
      expect(bill.pharmacistName, 'Rahim Uddin');
      expect(bill.subtotalPaisa, 45000);
      expect(bill.discountPaisa, 2000);
      expect(bill.totalPaisa, 43000);
      expect(bill.totalLabel, '৳430.00');
      expect(bill.isPaid, isTrue);
      expect(bill.statusLabel, 'Paid');
      expect(bill.paymentMethodLabel, 'Mobile Banking');
      expect(bill.createdAt?.toUtc(), DateTime.utc(2026, 12, 4, 10, 15));
      expect(bill.paidAt?.toUtc(), DateTime.utc(2026, 12, 4, 10, 20));
      expect(bill.itemCountLabel, '2 items');
      final napa = bill.items.first;
      expect(napa.unitPricePaisa, 1200);
      expect(napa.lineTotalPaisa, 3600);
      expect(napa.quantityLabel, '3 strip x ৳12.00');
      expect(napa.prescribedMedicine, 'Paracetamol');
      expect(napa.prescriptionRecordId, 5);
      expect(napa.isPrescribed, isTrue);
      expect(bill.items.last.isPrescribed, isFalse);
      expect(bill.items.last.categoryLabel, 'Medical Device');
    });

    test('pharmacy bills tolerate missing optional keys and decimal-only amounts', () {
      final bill = PharmacyBill.fromJson(<String, dynamic>{
        'id': '9',
        'total': '1,250.5',
        'payment_method': 'cash',
        'items': <Object?>[
          <String, Object?>{'id': 1, 'product_name': 'Bandage', 'category': 'surgical', 'unit_price': '20', 'quantity': 2},
          'not an item',
        ],
      });
      expect(bill.id, 9);
      expect(bill.billNumber, 'Bill #9');
      expect(bill.pharmacyName, 'Pharmacy');
      expect(bill.pharmacyAddress, isNull);
      expect(bill.pharmacyPhone, isNull);
      expect(bill.pharmacistName, isNull);
      expect(bill.status, 'unpaid');
      expect(bill.statusLabel, 'Unpaid');
      expect(bill.isPaid, isFalse);
      expect(bill.paymentMethodLabel, 'Cash');
      expect(bill.createdAt, isNull);
      expect(bill.paidAt, isNull);
      expect(bill.note, isNull);
      expect(bill.totalPaisa, 125050);
      expect(bill.totalLabel, '৳1,250.50');
      expect(bill.discountPaisa, 0);
      expect(bill.hasDiscount, isFalse);
      expect(bill.items.single.categoryLabel, 'Surgical');
      expect(bill.items.single.lineTotalPaisa, 4000);
      expect(bill.items.single.quantityLabel, '2 x ৳20.00');
      expect(bill.subtotalPaisa, 4000, reason: 'falls back to the sum of the item lines');
      expect(bill.items.single.prescribedMedicine, isNull);

      final empty = PharmacyBill.fromJson(<String, dynamic>{});
      expect(empty.items, isEmpty);
      expect(empty.totalPaisa, 0);
      expect(empty.itemCountLabel, '0 items');

      expect(parseTakaToPaisa('0.29'), 29);
      expect(parseTakaToPaisa('12.345'), 1235);
      expect(parseTakaToPaisa('abc'), isNull);
      expect(parseTakaToPaisa(null), isNull);
      expect(formatTaka(-2000), '-৳20.00');
    });

    test('age calculation matches the server rule (UTC calendar date)', () {
      final today = DateTime(2026, 12, 3);
      expect(calculateAge(DateTime(2008, 12, 4), today: today), 17);
      expect(calculateAge(DateTime(2008, 12, 3), today: today), 18);
      expect(calculateAge(DateTime(2014, 6, 15), today: today), 12);
      expect(DiagnosticOrderModel.fromJson(_diagnosticOrders.last).hasReport, isTrue);
      expect(AppointmentModel.fromJson(<String, dynamic>{'id': 1, 'status': 'completed'}).statusLabel, 'Completed');
    });
  });
}
