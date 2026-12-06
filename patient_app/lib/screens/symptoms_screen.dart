import 'dart:async';

import 'package:flutter/material.dart';

import '../models/clinical_models.dart';
import '../models/medical_record.dart';
import '../services/api_service.dart';
import '../services/live_sync.dart';
import '../theme/palette.dart';
import '../widgets/fade_slide_in.dart';
import 'notifications_screen.dart';

/// Symptoms tab: describe symptoms -> suggested specialties and approved doctors with their
/// BMDC number and daily chamber schedule. The PATIENT chooses whom to see (any approved doctor;
/// the triage list is only a suggestion) and can change the choice until the consultation starts.
/// Status: awaiting doctor choice -> doctor booked -> in consultation -> completed.
class SymptomsScreen extends StatefulWidget {
  const SymptomsScreen({super.key});

  @override
  State<SymptomsScreen> createState() => _SymptomsScreenState();
}

class _SymptomsScreenState extends State<SymptomsScreen> with LiveRefreshMixin<SymptomsScreen> {
  static const List<String> _examples = <String>[
    'Chest pain and palpitations when climbing stairs',
    'High fever, sore throat and ear pain for three days',
    'Severe headache with dizziness and blurred vision',
    'Persistent dry cough and shortness of breath',
    'Itchy skin rash on both arms',
    'Knee pain and joint swelling after a fall',
  ];

  final _formKey = GlobalKey<FormState>();
  final TextEditingController _symptomsController = TextEditingController();
  final GlobalKey _resultsKey = GlobalKey();

  bool _submitting = false;
  String? _submitError;
  SymptomTriageResponse? _triage;

  List<MedicalCenterModel> _centers = const <MedicalCenterModel>[];
  int _centersVersion = 0;
  int? _selectedCenterId;

  List<AppointmentModel> _appointments = const <AppointmentModel>[];
  int? _bookingAppointmentId;
  bool _appointmentsLoading = true;
  bool _appointmentsLoaded = false;
  String? _appointmentsError;

  @override
  void initState() {
    super.initState();
    _loadAppointments();
    _loadCenters();
  }

  @override
  void dispose() {
    _symptomsController.dispose();
    super.dispose();
  }

  Future<void> _refresh() => Future.wait<void>([_loadAppointments(), _loadCenters()]);

  /// Live update: only the patient's own appointments change; the center directory does not.
  @override
  Future<void> reloadSilently() => _loadAppointments(silent: true);

  /// Loads the appointment requests. A [silent] reload keeps the current list on screen and
  /// ignores errors.
  Future<void> _loadAppointments({bool silent = false}) async {
    if (!silent) {
      setState(() {
        _appointmentsError = null;
        if (!_appointmentsLoaded) _appointmentsLoading = true;
      });
    }
    try {
      final appointments = await apiService.getAppointments();
      if (!mounted) return;
      setState(() {
        _appointments = appointments;
        _appointmentsLoading = false;
        _appointmentsLoaded = true;
        _appointmentsError = null;
      });
    } on ApiException catch (e) {
      if (!mounted || silent) return;
      setState(() {
        _appointmentsError = e.message;
        _appointmentsLoading = false;
      });
    }
  }

  Future<void> _loadCenters() async {
    try {
      final centers = await apiService.getCenters();
      if (!mounted) return;
      final visitable = centers.where((center) => !center.isPharmacy).toList();
      setState(() {
        _centers = visitable;
        _centersVersion++;
        if (!visitable.any((center) => center.id == _selectedCenterId)) _selectedCenterId = null;
      });
    } on ApiException {
      // The preferred-center picker is optional; without the directory it is simply hidden.
    }
  }

  Future<void> _submit() async {
    final form = _formKey.currentState;
    if (form == null || !form.validate()) return;
    FocusScope.of(context).unfocus();
    setState(() {
      _submitting = true;
      _submitError = null;
    });
    try {
      final triage = await apiService.submitSymptoms(_symptomsController.text, centerId: _selectedCenterId);
      if (!mounted) return;
      setState(() {
        _triage = triage;
        _submitting = false;
        _appointments = <AppointmentModel>[
          triage.appointment,
          ..._appointments.where((appointment) => appointment.id != triage.appointment.id),
        ];
        _appointmentsLoaded = true;
        _appointmentsLoading = false;
      });
      WidgetsBinding.instance.addPostFrameCallback((_) {
        final resultsContext = _resultsKey.currentContext;
        if (resultsContext != null && resultsContext.mounted) {
          Scrollable.ensureVisible(resultsContext, duration: Motion.long, curve: Motion.emphasized);
        }
      });
      unawaited(_loadAppointments());
    } on ApiException catch (e) {
      if (!mounted) return;
      setState(() {
        _submitError = e.message;
        _submitting = false;
      });
    }
  }

  /// Books [doctor] for [appointment] (the patient's own choice).
  Future<void> _book(AppointmentModel appointment, DoctorSuggestion doctor) async {
    if (_bookingAppointmentId != null) return;
    setState(() => _bookingAppointmentId = appointment.id);
    final messenger = ScaffoldMessenger.maybeOf(context);
    try {
      final booked = await apiService.bookDoctor(appointment.id, doctor.id);
      if (!mounted) return;
      setState(() {
        _bookingAppointmentId = null;
        _appointments = <AppointmentModel>[
          for (final existing in _appointments) existing.id == booked.id ? booked : existing,
          if (!_appointments.any((existing) => existing.id == booked.id)) booked,
        ];
      });
      messenger?.showSnackBar(
        SnackBar(
          key: const Key('booked-snackbar'),
          content: Text('Booked ${doctor.fullName}${booked.centerName == null ? '' : ' at ${booked.centerName}'}'),
          persist: false,
        ),
      );
    } on ApiException catch (e) {
      if (!mounted) return;
      setState(() => _bookingAppointmentId = null);
      messenger?.showSnackBar(SnackBar(content: Text(e.message), persist: false));
    }
  }

  /// Lets the patient pick any approved doctor for [appointment] from the directory.
  Future<void> _chooseDoctor(AppointmentModel appointment) async {
    final suggested = appointment.suggestedSpecialties;
    final doctor = await Navigator.of(context).push<DoctorSuggestion>(
      MaterialPageRoute<DoctorSuggestion>(
        builder: (_) => _DoctorDirectoryScreen(
          pickFor: appointment,
          initialSpecialty: suggested.isNotEmpty && kSpecialties.contains(suggested.first) ? suggested.first : null,
        ),
      ),
    );
    if (doctor != null && mounted) await _book(appointment, doctor);
  }

  AppointmentModel _current(AppointmentModel appointment) =>
      _appointments.firstWhere((existing) => existing.id == appointment.id, orElse: () => appointment);

  void _startOver() {
    setState(() {
      _triage = null;
      _submitError = null;
      _symptomsController.clear();
    });
  }

  void _openDirectory() {
    Navigator.of(context).push<void>(MaterialPageRoute<void>(builder: (_) => const _DoctorDirectoryScreen()));
  }

  @override
  Widget build(BuildContext context) {
    final triage = _triage;
    return Scaffold(
      appBar: AppBar(
        title: const Text('Symptom Checker'),
        actions: [
          IconButton(
            tooltip: 'Doctor directory',
            onPressed: _openDirectory,
            icon: const Icon(Icons.person_search_outlined),
          ),
          const NotificationBell(),
          const SizedBox(width: 4),
        ],
      ),
      body: RefreshIndicator(
        onRefresh: _refresh,
        child: ListView(
          physics: const AlwaysScrollableScrollPhysics(parent: BouncingScrollPhysics()),
          padding: const EdgeInsets.fromLTRB(16, 16, 16, 32),
          children: [
            FadeSlideIn(child: _buildInputCard()),
            AnimatedSize(
              duration: Motion.medium,
              curve: Motion.emphasized,
              alignment: Alignment.topCenter,
              child: _submitError == null
                  ? const SizedBox(width: double.infinity)
                  : Padding(
                      padding: const EdgeInsets.only(top: 12),
                      child: MessageBanner(
                        title: 'Could not analyse your symptoms',
                        message: _submitError!,
                        tone: BannerTone.error,
                      ),
                    ),
            ),
            if (triage != null)
              KeyedSubtree(
                key: _resultsKey,
                child: _TriageResults(
                  triage: triage,
                  appointment: _current(triage.appointment),
                  booking: _bookingAppointmentId == triage.appointment.id,
                  onBook: (doctor) => _book(_current(triage.appointment), doctor),
                  onStartOver: _startOver,
                ),
              ),
            const SizedBox(height: 20),
            const SectionHeader(
              title: 'My Appointment Requests',
              subtitle: 'Status of the symptoms you have submitted',
              icon: Icons.event_note_outlined,
            ),
            ..._buildAppointments(),
          ],
        ),
      ),
    );
  }

  Widget _buildInputCard() {
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(18),
        child: Form(
          key: _formKey,
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              const Row(
                children: [
                  Icon(Icons.healing_outlined, color: Palette.blue),
                  SizedBox(width: 10),
                  Expanded(
                    child: Text(
                      'How are you feeling?',
                      style: TextStyle(fontWeight: FontWeight.w700, fontSize: 17, color: Palette.text),
                    ),
                  ),
                ],
              ),
              const SizedBox(height: 6),
              const Text(
                'Describe your symptoms in your own words. NHRS suggests the right specialists and shows '
                'where and when approved doctors hold their chambers.',
                style: TextStyle(color: Palette.textMuted, fontSize: 13, height: 1.4),
              ),
              const SizedBox(height: 14),
              TextFormField(
                key: const Key('symptoms-input'),
                controller: _symptomsController,
                enabled: !_submitting,
                minLines: 4,
                maxLines: 8,
                maxLength: 2000,
                keyboardType: TextInputType.multiline,
                textCapitalization: TextCapitalization.sentences,
                decoration: const InputDecoration(
                  labelText: 'Symptoms',
                  hintText: 'e.g. I have had chest pain and palpitations since yesterday evening...',
                  alignLabelWithHint: true,
                ),
                validator: (value) {
                  final text = value?.trim() ?? '';
                  if (text.isEmpty) return 'Please describe your symptoms';
                  if (text.length < 3) return 'Please describe your symptoms in at least 3 characters';
                  return null;
                },
              ),
              const SizedBox(height: 4),
              const Text('Try an example:', style: TextStyle(color: Palette.textMuted, fontSize: 12.5)),
              const SizedBox(height: 8),
              Wrap(
                spacing: 8,
                runSpacing: 8,
                children: [
                  for (final example in _examples)
                    ActionChip(
                      label: Text(example),
                      onPressed: _submitting
                          ? null
                          : () => setState(() {
                                _symptomsController.text = example;
                                _submitError = null;
                              }),
                    ),
                ],
              ),
              // Reveal the optional preferred-center picker with a smooth height expansion
              // once the center directory has loaded, instead of popping in abruptly.
              AnimatedSize(
                duration: Motion.medium,
                curve: Motion.emphasized,
                alignment: Alignment.topCenter,
                child: _centers.isEmpty
                    ? const SizedBox(width: double.infinity)
                    : Padding(
                        padding: const EdgeInsets.only(top: 16),
                        child: DropdownButtonFormField<int?>(
                          key: ValueKey<int>(_centersVersion),
                          initialValue: _selectedCenterId,
                          isExpanded: true,
                          decoration: const InputDecoration(
                            labelText: 'Center you plan to visit (optional)',
                            prefixIcon: Icon(Icons.apartment_outlined),
                          ),
                          hint: const Text('No preference'),
                          items: [
                            const DropdownMenuItem<int?>(value: null, child: Text('No preference')),
                            for (final center in _centers)
                              DropdownMenuItem<int?>(
                                value: center.id,
                                child:
                                    Text('${center.name} (${center.centerTypeLabel})', overflow: TextOverflow.ellipsis),
                              ),
                          ],
                          onChanged: _submitting ? null : (value) => setState(() => _selectedCenterId = value),
                        ),
                      ),
              ),
              const SizedBox(height: 16),
              _PressScale(
                child: FilledButton.icon(
                  key: const Key('symptoms-submit'),
                  onPressed: _submitting ? null : _submit,
                  icon: _submitting
                      ? const SizedBox(width: 20, height: 20, child: CircularProgressIndicator(strokeWidth: 2.5))
                      : const Icon(Icons.manage_search_rounded),
                  label: Text(_submitting ? 'Analysing symptoms...' : 'Find the Right Specialist'),
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }

  List<Widget> _buildAppointments() {
    if (_appointmentsLoading) {
      return const [
        _AppointmentSkeleton(),
        SizedBox(height: 12),
        _AppointmentSkeleton(),
      ];
    }
    final error = _appointmentsError;
    if (error != null && _appointments.isEmpty) {
      return [InlineStateCard(icon: Icons.cloud_off_rounded, message: error, onRetry: _loadAppointments)];
    }
    if (_appointments.isEmpty) {
      return const [
        InlineStateCard(
          icon: Icons.inbox_outlined,
          message: 'No appointment requests yet. Describe your symptoms above to create one.',
        ),
      ];
    }
    return [
      for (var i = 0; i < _appointments.length; i++)
        Padding(
          padding: const EdgeInsets.only(bottom: 12),
          child: FadeSlideIn.staggered(
            key: ValueKey<int>(_appointments[i].id),
            index: i,
            child: _AppointmentCard(
              appointment: _appointments[i],
              booking: _bookingAppointmentId == _appointments[i].id,
              onChooseDoctor: () => _chooseDoctor(_appointments[i]),
            ),
          ),
        ),
    ];
  }
}

// ---------------------------------------------------------------------------------------------
// Triage results
// ---------------------------------------------------------------------------------------------

class _TriageResults extends StatelessWidget {
  final SymptomTriageResponse triage;

  /// The request as it is now (it changes when the patient books a doctor).
  final AppointmentModel appointment;
  final bool booking;
  final ValueChanged<DoctorSuggestion> onBook;
  final VoidCallback onStartOver;

  const _TriageResults({
    required this.triage,
    required this.appointment,
    required this.booking,
    required this.onBook,
    required this.onStartOver,
  });

  @override
  Widget build(BuildContext context) {
    final centerName = appointment.centerName;
    final children = <Widget>[
      const SizedBox(height: 16),
      if (triage.emergency) ...[
        _EmergencyBanner(triage: triage),
        const SizedBox(height: 12),
      ],
      Card(
        color: Palette.verifiedContainer,
        child: Padding(
          padding: const EdgeInsets.all(16),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Row(
                children: [
                  const Icon(Icons.check_circle_outline, color: Palette.verified),
                  const SizedBox(width: 10),
                  Expanded(
                    child: Text(
                      appointment.id > 0 ? 'Request #${appointment.id} saved' : 'Request saved',
                      style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 16, color: Palette.verified),
                    ),
                  ),
                  Flexible(child: StatusBadge(label: appointment.statusLabel, tone: StatusTone.appointment(appointment.status))),
                ],
              ),
              const SizedBox(height: 8),
              Text(triage.message, style: const TextStyle(color: Palette.text, height: 1.4)),
              if (centerName != null) ...[
                const SizedBox(height: 6),
                Text('Preferred center: $centerName', style: const TextStyle(color: Palette.textMuted)),
              ],
            ],
          ),
        ),
      ),
      const SizedBox(height: 16),
      const SectionHeader(
        title: 'Suggested Specialties',
        subtitle: 'Ranked by how closely your symptoms match',
        icon: Icons.auto_awesome_outlined,
      ),
      for (var i = 0; i < triage.suggestedSpecialties.length; i++)
        Padding(
          padding: const EdgeInsets.only(bottom: 10),
          child: _SpecialtyCard(rank: i + 1, suggestion: triage.suggestedSpecialties[i]),
        ),
      const SizedBox(height: 8),
      SectionHeader(
        title: 'Choose Your Doctor',
        subtitle: triage.doctors.isEmpty
            ? 'Approved, BMDC-verified doctors'
            : 'Suggested for you - or pick anyone from the directory',
        icon: Icons.medical_services_outlined,
      ),
      if (triage.fallbackUsed)
        const Padding(
          padding: EdgeInsets.only(bottom: 10),
          child: MessageBanner(
            tone: BannerTone.warning,
            message: 'No approved doctor of the suggested specialties is available right now, so all approved '
                'doctors are listed.',
          ),
        ),
      if (triage.doctors.isEmpty)
        const InlineStateCard(
          icon: Icons.person_search_outlined,
          message: 'No approved doctors are listed yet. Check the doctor directory later.',
        )
      else
        for (final doctor in triage.doctors)
          Padding(
            padding: const EdgeInsets.only(bottom: 12),
            child: _DoctorCard(
              doctor: doctor,
              action: appointment.canChooseDoctor
                  ? _BookButton(
                      booked: appointment.doctorId == doctor.id,
                      busy: booking,
                      onPressed: () => onBook(doctor),
                    )
                  : null,
            ),
          ),
      Align(
        alignment: Alignment.centerLeft,
        child: TextButton.icon(
          onPressed: onStartOver,
          icon: const Icon(Icons.edit_note_outlined),
          label: const Text('Check other symptoms'),
        ),
      ),
    ];

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        for (var i = 0; i < children.length; i++) FadeSlideIn.staggered(index: i, child: children[i]),
      ],
    );
  }
}

/// Red warning shown above the triage results when the symptoms contain emergency red flags.
/// The patient can still book a doctor, but is told not to wait and can call 999 directly.
class _EmergencyBanner extends StatelessWidget {
  static const String emergencyNumber = '999';

  final SymptomTriageResponse triage;

  const _EmergencyBanner({required this.triage});

  @override
  Widget build(BuildContext context) {
    final message = triage.emergencyMessage ??
        'Some of your symptoms can be signs of a medical emergency. Call $emergencyNumber or go to the '
            'nearest hospital emergency department now. Do not wait for an appointment.';
    return Semantics(
      container: true,
      liveRegion: true,
      child: Card(
        key: const Key('emergency-banner'),
        color: Palette.tamperedContainer,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(16),
          side: const BorderSide(color: Palette.tampered, width: 1.5),
        ),
        child: Padding(
          padding: const EdgeInsets.all(16),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              const Row(
                children: [
                  Icon(Icons.emergency_outlined, color: Palette.tampered),
                  SizedBox(width: 10),
                  Expanded(
                    child: Text(
                      'This may be an emergency',
                      style: TextStyle(fontWeight: FontWeight.w800, fontSize: 16, color: Palette.tampered),
                    ),
                  ),
                ],
              ),
              const SizedBox(height: 8),
              Text(message, style: const TextStyle(color: Palette.text, height: 1.4)),
              if (triage.redFlags.isNotEmpty) ...[
                const SizedBox(height: 10),
                Wrap(
                  spacing: 6,
                  runSpacing: 6,
                  children: [
                    for (final flag in triage.redFlags)
                      Chip(
                        label: Text(flag),
                        labelStyle: const TextStyle(color: Palette.tampered, fontWeight: FontWeight.w600),
                        backgroundColor: Colors.white,
                        side: const BorderSide(color: Palette.tampered),
                        visualDensity: VisualDensity.compact,
                      ),
                  ],
                ),
              ],
              const SizedBox(height: 12),
              FilledButton.icon(
                key: const Key('call-emergency'),
                style: FilledButton.styleFrom(backgroundColor: Palette.tampered, foregroundColor: Colors.white),
                onPressed: () => launchPhoneCall(context, emergencyNumber),
                icon: const Icon(Icons.call),
                label: const Text('Call $emergencyNumber'),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class _SpecialtyCard extends StatelessWidget {
  final int rank;
  final SpecialtySuggestion suggestion;

  const _SpecialtyCard({required this.rank, required this.suggestion});

  @override
  Widget build(BuildContext context) {
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Container(
                  width: 30,
                  height: 30,
                  alignment: Alignment.center,
                  decoration: BoxDecoration(color: rank == 1 ? Palette.blue : Palette.ice, shape: BoxShape.circle),
                  child: Text(
                    '$rank',
                    style: TextStyle(
                      color: rank == 1 ? Colors.white : Palette.navy,
                      fontWeight: FontWeight.w800,
                    ),
                  ),
                ),
                const SizedBox(width: 12),
                Expanded(
                  child: Text(
                    suggestion.specialty,
                    style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 16, color: Palette.text),
                  ),
                ),
                if (suggestion.score > 0)
                  StatusBadge(label: 'Match ${suggestion.score}', tone: StatusTone.info, showIcon: false),
              ],
            ),
            const SizedBox(height: 10),
            Text(suggestion.reason, style: const TextStyle(color: Palette.textMuted, height: 1.4)),
            if (suggestion.matchedKeywords.isNotEmpty) ...[
              const SizedBox(height: 10),
              Wrap(
                spacing: 6,
                runSpacing: 6,
                children: [
                  for (final keyword in suggestion.matchedKeywords)
                    Chip(
                      visualDensity: VisualDensity.compact,
                      avatar: const Icon(Icons.check_rounded, size: 14, color: Palette.blue),
                      label: Text(keyword),
                      backgroundColor: Palette.ice,
                    ),
                ],
              ),
            ],
          ],
        ),
      ),
    );
  }
}

// ---------------------------------------------------------------------------------------------
// Doctors & chambers
// ---------------------------------------------------------------------------------------------

class _DoctorCard extends StatelessWidget {
  final DoctorSuggestion doctor;

  /// Optional button under the card (Book / Choose).
  final Widget? action;

  const _DoctorCard({required this.doctor, this.action});

  @override
  Widget build(BuildContext context) {
    final specialty = doctor.specialty;
    final qualification = doctor.qualification;
    final centerName = doctor.centerName;
    final centerAddress = doctor.centerAddress;
    final centerPhone = doctor.centerPhone;
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                CircleAvatar(
                  radius: 24,
                  backgroundColor: Palette.ice,
                  foregroundColor: Palette.navy,
                  child: Text(doctor.initials, style: const TextStyle(fontWeight: FontWeight.w700)),
                ),
                const SizedBox(width: 12),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        doctor.fullName,
                        style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 16, color: Palette.text),
                      ),
                      const SizedBox(height: 4),
                      StatusBadge(
                        label: specialty ?? 'Specialty not listed',
                        tone: const StatusTone(Palette.ice, Palette.blue, Icons.medical_services_outlined),
                      ),
                    ],
                  ),
                ),
              ],
            ),
            const SizedBox(height: 12),
            DetailRow(
              icon: Icons.verified_outlined,
              label: 'BMDC Reg. No.',
              value: doctor.bmdcNumber ?? 'Not provided',
              monospace: doctor.bmdcNumber != null,
              labelWidth: 108,
            ),
            if (qualification != null)
              DetailRow(
                icon: Icons.workspace_premium_outlined,
                label: 'Qualification',
                value: qualification,
                labelWidth: 108,
              ),
            if (centerName != null) ...[
              DetailRow(
                icon: Icons.apartment_outlined,
                label: 'Primary center',
                value: '$centerName (${doctor.centerTypeLabel})',
                labelWidth: 108,
              ),
              if (centerAddress != null)
                DetailRow(icon: Icons.place_outlined, label: 'Address', value: centerAddress, labelWidth: 108),
              if (centerPhone != null)
                Padding(
                  padding: const EdgeInsets.only(left: 136, top: 2),
                  child: PhoneLink(phone: centerPhone),
                ),
            ],
            const Padding(padding: EdgeInsets.symmetric(vertical: 12), child: Divider()),
            const Row(
              children: [
                Icon(Icons.calendar_month_outlined, size: 18, color: Palette.blue),
                SizedBox(width: 8),
                Expanded(
                  child: Text(
                    'Daily Chamber Availability',
                    style: TextStyle(fontWeight: FontWeight.w700, color: Palette.text),
                  ),
                ),
              ],
            ),
            const SizedBox(height: 10),
            if (doctor.chambers.isEmpty)
              const Text(
                'No chamber schedule has been published yet.',
                style: TextStyle(color: Palette.textMuted),
              )
            else
              for (final chamber in doctor.chambers)
                Padding(padding: const EdgeInsets.only(bottom: 8), child: _ChamberTile(chamber: chamber)),
            if (action != null) ...[const SizedBox(height: 6), action!],
          ],
        ),
      ),
    );
  }
}

/// "Book this doctor" (or "Booked" once chosen) under a doctor card.
class _BookButton extends StatelessWidget {
  final bool booked;
  final bool busy;
  final VoidCallback onPressed;
  final String label;

  const _BookButton({required this.booked, required this.busy, required this.onPressed, this.label = 'Book this doctor'});

  @override
  Widget build(BuildContext context) {
    if (booked) {
      return const Align(
        alignment: Alignment.centerLeft,
        child: StatusBadge(label: 'Booked', tone: StatusTone.success),
      );
    }
    return SizedBox(
      width: double.infinity,
      child: FilledButton.icon(
        onPressed: busy ? null : onPressed,
        icon: busy
            ? const SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2.2))
            : const Icon(Icons.event_available_outlined),
        label: Text(label),
      ),
    );
  }
}

class _ChamberTile extends StatelessWidget {
  final DoctorChamberInfo chamber;

  const _ChamberTile({required this.chamber});

  @override
  Widget build(BuildContext context) {
    final address = chamber.centerAddress;
    final room = chamber.roomOrFloor;
    final phone = chamber.centerPhone;
    return Container(
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(
        color: Palette.background,
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: Palette.divider),
      ),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Container(
            width: 56,
            padding: const EdgeInsets.symmetric(vertical: 8),
            decoration: BoxDecoration(color: Palette.ice, borderRadius: BorderRadius.circular(10)),
            child: Column(
              children: [
                Text(
                  chamber.dayShort.toUpperCase(),
                  style: const TextStyle(color: Palette.navy, fontWeight: FontWeight.w800, letterSpacing: 0.8),
                ),
              ],
            ),
          ),
          const SizedBox(width: 12),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  '${chamber.dayOfWeek}  ·  ${chamber.hoursLabel}',
                  style: const TextStyle(fontWeight: FontWeight.w700, color: Palette.text),
                ),
                const SizedBox(height: 4),
                Wrap(
                  spacing: 6,
                  runSpacing: 4,
                  crossAxisAlignment: WrapCrossAlignment.center,
                  children: [
                    Text(
                      chamber.centerName ?? 'Center not listed',
                      style: const TextStyle(color: Palette.navy, fontWeight: FontWeight.w600),
                    ),
                    StatusBadge(label: chamber.centerTypeLabel, tone: StatusTone.neutral, showIcon: false),
                  ],
                ),
                if (address != null) ...[
                  const SizedBox(height: 4),
                  _IconText(icon: Icons.place_outlined, text: address),
                ],
                if (room != null) ...[
                  const SizedBox(height: 2),
                  _IconText(icon: Icons.meeting_room_outlined, text: 'Room / floor: $room'),
                ],
                if (phone != null) PhoneLink(phone: phone),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

class _IconText extends StatelessWidget {
  final IconData icon;
  final String text;

  const _IconText({required this.icon, required this.text});

  @override
  Widget build(BuildContext context) {
    return Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Padding(padding: const EdgeInsets.only(top: 2), child: Icon(icon, size: 15, color: Palette.textFaint)),
        const SizedBox(width: 6),
        Expanded(child: Text(text, style: const TextStyle(color: Palette.textMuted, fontSize: 13))),
      ],
    );
  }
}

// ---------------------------------------------------------------------------------------------
// Appointment status
// ---------------------------------------------------------------------------------------------

class _AppointmentCard extends StatelessWidget {
  final AppointmentModel appointment;
  final bool booking;
  final VoidCallback onChooseDoctor;

  const _AppointmentCard({required this.appointment, required this.booking, required this.onChooseDoctor});

  @override
  Widget build(BuildContext context) {
    final doctorName = appointment.doctorName;
    final doctorSpecialty = appointment.doctorSpecialty;
    final centerName = appointment.centerName;
    final assignedAt = appointment.assignedAt;
    final completedAt = appointment.completedAt;
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Expanded(
                  child: Text(
                    'Request #${appointment.id}',
                    style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 15.5, color: Palette.text),
                  ),
                ),
                Flexible(child: StatusBadge(label: appointment.statusLabel, tone: StatusTone.appointment(appointment.status))),
              ],
            ),
            const SizedBox(height: 8),
            Text(
              appointment.symptoms.isEmpty ? 'No symptoms recorded' : appointment.symptoms,
              maxLines: 3,
              overflow: TextOverflow.ellipsis,
              style: const TextStyle(color: Palette.text, height: 1.4),
            ),
            if (appointment.suggestedSpecialties.isNotEmpty) ...[
              const SizedBox(height: 8),
              Wrap(
                spacing: 6,
                runSpacing: 6,
                children: [
                  for (final specialty in appointment.suggestedSpecialties)
                    StatusBadge(label: specialty, tone: StatusTone.info, showIcon: false),
                ],
              ),
            ],
            const SizedBox(height: 14),
            _ProgressTracker(step: appointment.progressStep, completed: appointment.isCompleted),
            const SizedBox(height: 12),
            if (doctorName != null)
              DetailRow(
                icon: Icons.person_outline,
                label: 'Doctor',
                value: doctorSpecialty == null ? doctorName : '$doctorName ($doctorSpecialty)',
              ),
            if (centerName != null) DetailRow(icon: Icons.apartment_outlined, label: 'Center', value: centerName),
            DetailRow(icon: Icons.schedule, label: 'Submitted', value: formatDateTimeLabel(appointment.createdAt)),
            if (assignedAt != null)
              DetailRow(icon: Icons.event_available_outlined, label: 'Booked', value: formatDateTimeLabel(assignedAt)),
            if (completedAt != null)
              DetailRow(icon: Icons.task_alt, label: 'Completed', value: formatDateTimeLabel(completedAt)),
            if (appointment.canChooseDoctor) ...[
              const SizedBox(height: 10),
              Align(
                alignment: Alignment.centerLeft,
                child: appointment.hasDoctor
                    ? OutlinedButton.icon(
                        key: Key('change-doctor-${appointment.id}'),
                        onPressed: booking ? null : onChooseDoctor,
                        icon: const Icon(Icons.swap_horiz_rounded),
                        label: const Text('Change doctor'),
                      )
                    : FilledButton.icon(
                        key: Key('choose-doctor-${appointment.id}'),
                        onPressed: booking ? null : onChooseDoctor,
                        icon: const Icon(Icons.person_search_outlined),
                        label: const Text('Choose a doctor'),
                      ),
              ),
            ],
          ],
        ),
      ),
    );
  }
}

class _ProgressTracker extends StatelessWidget {
  static const List<String> _labels = <String>['Submitted', 'Booked', 'Consultation', 'Completed'];

  final int step;
  final bool completed;

  const _ProgressTracker({required this.step, required this.completed});

  @override
  Widget build(BuildContext context) {
    final activeColor = completed ? Palette.verified : Palette.blue;
    return Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        for (var i = 0; i < _labels.length; i++)
          Expanded(
            child: Column(
              children: [
                Row(
                  children: [
                    Expanded(
                      child: Container(
                        height: 2,
                        color: i == 0 ? Colors.transparent : (i <= step ? activeColor : Palette.divider),
                      ),
                    ),
                    AnimatedContainer(
                      duration: Motion.medium,
                      width: 16,
                      height: 16,
                      decoration: BoxDecoration(
                        shape: BoxShape.circle,
                        color: i <= step ? activeColor : Colors.white,
                        border: Border.all(color: i <= step ? activeColor : Palette.fieldBorder, width: 2),
                      ),
                      child: i <= step ? const Icon(Icons.check_rounded, size: 10, color: Colors.white) : null,
                    ),
                    Expanded(
                      child: Container(
                        height: 2,
                        color: i == _labels.length - 1
                            ? Colors.transparent
                            : (i < step ? activeColor : Palette.divider),
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: 4),
                Text(
                  _labels[i],
                  textAlign: TextAlign.center,
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: TextStyle(
                    fontSize: 11,
                    fontWeight: i == step ? FontWeight.w700 : FontWeight.w500,
                    color: i <= step ? Palette.navy : Palette.textFaint,
                  ),
                ),
              ],
            ),
          ),
      ],
    );
  }
}

// ---------------------------------------------------------------------------------------------
// Doctor directory (GET /api/doctors?specialty=)
// ---------------------------------------------------------------------------------------------

class _DoctorDirectoryScreen extends StatefulWidget {
  /// When set, every doctor gets a "Choose" button that returns the doctor to the caller.
  final AppointmentModel? pickFor;
  final String? initialSpecialty;

  const _DoctorDirectoryScreen({this.pickFor, this.initialSpecialty});

  @override
  State<_DoctorDirectoryScreen> createState() => _DoctorDirectoryScreenState();
}

class _DoctorDirectoryScreenState extends State<_DoctorDirectoryScreen> {
  String? _specialty;
  List<DoctorSuggestion> _doctors = const <DoctorSuggestion>[];
  bool _loading = true;
  String? _error;
  int _requestId = 0;

  @override
  void initState() {
    super.initState();
    _specialty = widget.initialSpecialty;
    _load();
  }

  Future<void> _load() async {
    final requestId = ++_requestId;
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final doctors = await apiService.getDoctors(specialty: _specialty);
      if (!mounted || requestId != _requestId) return;
      setState(() {
        _doctors = doctors;
        _loading = false;
      });
    } on ApiException catch (e) {
      if (!mounted || requestId != _requestId) return;
      setState(() {
        _error = e.message;
        _loading = false;
      });
    }
  }

  void _selectSpecialty(String? specialty) {
    if (specialty == _specialty) return;
    setState(() => _specialty = specialty);
    _load();
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        title: Text(widget.pickFor == null ? 'Doctor Directory' : 'Choose a Doctor'),
      ),
      body: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Material(
            color: Colors.white,
            child: SingleChildScrollView(
              scrollDirection: Axis.horizontal,
              padding: const EdgeInsets.fromLTRB(16, 8, 16, 12),
              child: Row(
                children: [
                  for (final option in <String?>[null, ...kSpecialties])
                    Padding(
                      padding: const EdgeInsets.only(right: 8),
                      child: ChoiceChip(
                        label: Text(option ?? 'All specialties'),
                        selected: option == _specialty,
                        onSelected: (_) => _selectSpecialty(option),
                        selectedColor: Palette.ice,
                        showCheckmark: false,
                      ),
                    ),
                ],
              ),
            ),
          ),
          const Divider(),
          Expanded(
            child: AnimatedSwitcher(
              duration: Motion.medium,
              transitionBuilder: fadeScaleTransition,
              child: _buildBody(),
            ),
          ),
        ],
      ),
    );
  }

  Widget _buildBody() {
    if (_loading) {
      return const _DirectorySkeleton(key: ValueKey<String>('loading'), message: 'Loading approved doctors...');
    }
    final error = _error;
    if (error != null) {
      return RefreshIndicator(
        key: const ValueKey<String>('error'),
        onRefresh: _load,
        child: StateMessageView.error(title: 'Could not load doctors', message: error, onRetry: _load),
      );
    }
    if (_doctors.isEmpty) {
      return RefreshIndicator(
        key: ValueKey<String>('empty-$_specialty'),
        onRefresh: _load,
        child: StateMessageView(
          icon: Icons.person_search_outlined,
          title: 'No approved doctors found',
          message: _specialty == null
              ? 'No BMDC-verified doctors are listed yet.'
              : 'No approved ${_specialty!} is listed yet. Try another specialty.',
        ),
      );
    }
    return RefreshIndicator(
      key: ValueKey<String>('list-$_specialty'),
      onRefresh: _load,
      child: ListView.separated(
        physics: const AlwaysScrollableScrollPhysics(parent: BouncingScrollPhysics()),
        padding: const EdgeInsets.fromLTRB(16, 16, 16, 32),
        itemCount: _doctors.length,
        separatorBuilder: (context, index) => const SizedBox(height: 12),
        itemBuilder: (context, index) => FadeSlideIn.staggered(
          key: ValueKey<int>(_doctors[index].id),
          index: index,
          child: _DoctorCard(
            doctor: _doctors[index],
            action: widget.pickFor == null
                ? null
                : _BookButton(
                    booked: widget.pickFor!.doctorId == _doctors[index].id,
                    busy: false,
                    label: 'Choose this doctor',
                    onPressed: () => Navigator.of(context).pop(_doctors[index]),
                  ),
          ),
        ),
      ),
    );
  }
}

// ---------------------------------------------------------------------------------------------
// Motion helpers: a tactile press-scale and shimmer skeletons for loading states.
// All of them degrade to no-motion when the platform asks to reduce motion.
// ---------------------------------------------------------------------------------------------

/// Subtle scale-down while pressed. Uses a [Listener] (not a gesture recogniser) so it only
/// observes pointers and never competes with the child button's own tap handling.
class _PressScale extends StatefulWidget {
  final Widget child;

  const _PressScale({required this.child});

  @override
  State<_PressScale> createState() => _PressScaleState();
}

class _PressScaleState extends State<_PressScale> {
  bool _down = false;

  void _set(bool value) {
    if (_down != value) setState(() => _down = value);
  }

  @override
  Widget build(BuildContext context) {
    final reduce = MediaQuery.maybeDisableAnimationsOf(context) ?? false;
    return Listener(
      onPointerDown: reduce ? null : (_) => _set(true),
      onPointerUp: (_) => _set(false),
      onPointerCancel: (_) => _set(false),
      child: AnimatedScale(
        scale: _down ? 0.97 : 1.0,
        duration: _down ? const Duration(milliseconds: 90) : Motion.short,
        curve: Motion.standard,
        child: widget.child,
      ),
    );
  }
}

/// Slides a gradient horizontally so the shimmer highlight sweeps across the skeleton.
class _SlideGradient extends GradientTransform {
  final double slide;

  const _SlideGradient(this.slide);

  @override
  Matrix4? transform(Rect bounds, {TextDirection? textDirection}) =>
      Matrix4.translationValues(bounds.width * slide, 0, 0);
}

/// Sweeps a soft highlight across its (opaque) skeleton child. Static when motion is reduced.
class _Shimmer extends StatefulWidget {
  final Widget child;

  const _Shimmer({required this.child});

  @override
  State<_Shimmer> createState() => _ShimmerState();
}

class _ShimmerState extends State<_Shimmer> with SingleTickerProviderStateMixin {
  late final AnimationController _controller =
      AnimationController(vsync: this, duration: const Duration(milliseconds: 1250))..repeat();

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    if (MediaQuery.maybeDisableAnimationsOf(context) ?? false) return widget.child;
    return AnimatedBuilder(
      animation: _controller,
      child: widget.child,
      builder: (context, child) => ShaderMask(
        blendMode: BlendMode.srcATop,
        shaderCallback: (bounds) => LinearGradient(
          begin: Alignment.centerLeft,
          end: Alignment.centerRight,
          colors: const [Palette.surfaceMuted, Color(0xFFF8FBFD), Palette.surfaceMuted],
          stops: const [0.35, 0.5, 0.65],
          transform: _SlideGradient(_controller.value * 2 - 1),
        ).createShader(bounds),
        child: child,
      ),
    );
  }
}

/// A single rounded placeholder bar.
class _SkeletonBox extends StatelessWidget {
  final double? width;
  final double height;
  final double radius;

  const _SkeletonBox({this.width, this.height = 13, this.radius = 7});

  @override
  Widget build(BuildContext context) {
    return Container(
      width: width,
      height: height,
      decoration: BoxDecoration(color: Palette.surfaceMuted, borderRadius: BorderRadius.circular(radius)),
    );
  }
}

/// Appointment-card-shaped skeleton shown while the request list loads.
class _AppointmentSkeleton extends StatelessWidget {
  const _AppointmentSkeleton();

  @override
  Widget build(BuildContext context) {
    return const Card(
      child: Padding(
        padding: EdgeInsets.all(16),
        child: _Shimmer(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Row(
                children: [
                  Expanded(child: _SkeletonBox(width: 120, height: 14)),
                  SizedBox(width: 12),
                  _SkeletonBox(width: 90, height: 22, radius: 20),
                ],
              ),
              SizedBox(height: 14),
              _SkeletonBox(width: double.infinity),
              SizedBox(height: 10),
              _SkeletonBox(width: 220),
              SizedBox(height: 18),
              _SkeletonBox(width: double.infinity, height: 16, radius: 8),
              SizedBox(height: 18),
              _SkeletonBox(width: 180, height: 12),
              SizedBox(height: 10),
              _SkeletonBox(width: 150, height: 12),
            ],
          ),
        ),
      ),
    );
  }
}

/// Doctor-card-shaped skeleton shown while the directory loads.
class _DoctorSkeleton extends StatelessWidget {
  const _DoctorSkeleton();

  @override
  Widget build(BuildContext context) {
    return const Card(
      child: Padding(
        padding: EdgeInsets.all(16),
        child: _Shimmer(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Row(
                children: [
                  _SkeletonBox(width: 48, height: 48, radius: 24),
                  SizedBox(width: 12),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        _SkeletonBox(width: 150, height: 15),
                        SizedBox(height: 8),
                        _SkeletonBox(width: 100, height: 20, radius: 20),
                      ],
                    ),
                  ),
                ],
              ),
              SizedBox(height: 16),
              _SkeletonBox(width: double.infinity, height: 12),
              SizedBox(height: 10),
              _SkeletonBox(width: 240, height: 12),
              SizedBox(height: 16),
              _SkeletonBox(width: double.infinity, height: 56, radius: 12),
            ],
          ),
        ),
      ),
    );
  }
}

/// Loading placeholder for the doctor directory, cross-faded into the list by its
/// [AnimatedSwitcher].
class _DirectorySkeleton extends StatelessWidget {
  final String message;

  const _DirectorySkeleton({super.key, required this.message});

  @override
  Widget build(BuildContext context) {
    return Semantics(
      label: message,
      liveRegion: true,
      child: ListView(
        physics: const NeverScrollableScrollPhysics(),
        padding: const EdgeInsets.fromLTRB(16, 16, 16, 32),
        children: const [
          _DoctorSkeleton(),
          SizedBox(height: 12),
          _DoctorSkeleton(),
          SizedBox(height: 12),
          _DoctorSkeleton(),
          SizedBox(height: 12),
          _DoctorSkeleton(),
        ],
      ),
    );
  }
}
