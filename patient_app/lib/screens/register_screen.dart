import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:intl/intl.dart';

import '../models/patient.dart';
import '../services/api_service.dart';
import '../theme/palette.dart';
import '../widgets/fade_slide_in.dart';
import 'home_shell.dart';

// Client-side checks mirror shared/auth_utils.py so most mistakes are caught before the request;
// the server re-validates everything and its messages are shown when it disagrees.
final RegExp _nidPattern = RegExp(r'^[A-Za-z0-9][A-Za-z0-9-]{2,49}$');
final RegExp _emailPattern = RegExp(r"^[A-Za-z0-9._%+'-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$");
final RegExp _phonePattern = RegExp(r'^\+?[0-9 ()-]{6,30}$');
const int _minPasswordLength = 8;
const List<String> _genders = <String>['Male', 'Female', 'Other'];

/// Patient self-registration.
///
/// Adults (18+) register with their National ID. For patients under 18 the NID field is
/// replaced by a banner: the server issues a Unique Health ID (UID-YYYY-NNNNNN), which is shown
/// in a confirmation dialog after registration.
class RegisterScreen extends StatefulWidget {
  const RegisterScreen({super.key});

  @override
  State<RegisterScreen> createState() => _RegisterScreenState();
}

class _RegisterScreenState extends State<RegisterScreen> {
  final _formKey = GlobalKey<FormState>();
  final TextEditingController _nameController = TextEditingController();
  final TextEditingController _dobController = TextEditingController();
  final TextEditingController _nidController = TextEditingController();
  final TextEditingController _phoneController = TextEditingController();
  final TextEditingController _emailController = TextEditingController();
  final TextEditingController _passwordController = TextEditingController();
  final TextEditingController _confirmController = TextEditingController();

  DateTime? _dateOfBirth;
  String? _gender;
  bool _obscure = true;
  bool _submitting = false;
  String? _error;

  int? get _age {
    final dob = _dateOfBirth;
    return dob == null ? null : calculateAge(dob);
  }

  bool get _isAdult => (_age ?? 0) >= kAdultAge;

  @override
  void dispose() {
    _nameController.dispose();
    _dobController.dispose();
    _nidController.dispose();
    _phoneController.dispose();
    _emailController.dispose();
    _passwordController.dispose();
    _confirmController.dispose();
    super.dispose();
  }

  Future<void> _pickDateOfBirth() async {
    final now = DateTime.now();
    final today = DateTime(now.year, now.month, now.day);
    final picked = await showDatePicker(
      context: context,
      initialDate: _dateOfBirth ?? DateTime(today.year - 25, today.month, today.day),
      firstDate: DateTime(1900),
      lastDate: today,
      helpText: 'Select your date of birth',
      fieldLabelText: 'Date of birth',
      initialDatePickerMode: DatePickerMode.year,
    );
    if (picked == null || !mounted) return;
    setState(() {
      _dateOfBirth = picked;
      _dobController.text = DateFormat('d MMMM yyyy').format(picked);
      _error = null;
    });
  }

  String? _validateName(String? value) {
    final name = value?.trim() ?? '';
    if (name.isEmpty) return 'Please enter your full name';
    if (name.length < 3 || name.length > 100) return 'Full name must be between 3 and 100 characters';
    return null;
  }

  String? _validateNid(String? value) {
    final nid = value?.trim() ?? '';
    if (nid.isEmpty) return 'National ID is required for patients aged 18 or older';
    if (!_nidPattern.hasMatch(nid)) return 'Use 3-50 letters, digits and hyphens only';
    if (nid.toUpperCase().startsWith('UID-')) return "National ID cannot start with 'UID-'";
    return null;
  }

  String? _validatePhone(String? value) {
    final phone = value?.trim() ?? '';
    if (phone.isEmpty) return null;
    if (!_phonePattern.hasMatch(phone)) return 'Digits, spaces, +, -, ( and ) only (6-30 characters)';
    return null;
  }

  String? _validateEmail(String? value) {
    final email = value?.trim() ?? '';
    if (email.isEmpty) return 'Email is required: diagnostic reports are delivered by email';
    if (email.length > 120 || !_emailPattern.hasMatch(email)) return 'Please enter a valid email address';
    return null;
  }

  String? _validatePassword(String? value) {
    final password = value ?? '';
    if (password.length < _minPasswordLength) return 'Password must be at least $_minPasswordLength characters';
    if (password.length > 256) return 'Password must be at most 256 characters';
    return null;
  }

  String? _validateConfirm(String? value) {
    if ((value ?? '').isEmpty) return 'Please confirm your password';
    if (value != _passwordController.text) return 'Passwords do not match';
    return null;
  }

  Future<void> _submit() async {
    final form = _formKey.currentState;
    if (form == null || !form.validate()) return;
    final dob = _dateOfBirth;
    final gender = _gender;
    if (dob == null || gender == null) return;
    FocusScope.of(context).unfocus();
    setState(() {
      _submitting = true;
      _error = null;
    });
    try {
      final session = await apiService.register(
        fullName: _nameController.text,
        dateOfBirth: DateFormat('yyyy-MM-dd').format(dob),
        gender: gender,
        email: _emailController.text,
        password: _passwordController.text,
        phone: _phoneController.text,
        nationalId: _isAdult ? _nidController.text : null,
      );
      if (!mounted) return;
      setState(() => _submitting = false);
      await showDialog<void>(
        context: context,
        barrierDismissible: false,
        builder: (dialogContext) => _RegistrationSuccessDialog(session: session),
      );
      if (!mounted) return;
      Navigator.of(context).pushAndRemoveUntil<void>(
        MaterialPageRoute<void>(builder: (_) => const HomeShell()),
        (route) => false,
      );
    } on ApiException catch (e) {
      if (!mounted) return;
      setState(() {
        _error = e.message;
        _submitting = false;
      });
    } on Object catch (e) {
      if (!mounted) return;
      setState(() {
        _error = 'Registration failed unexpectedly: $e';
        _submitting = false;
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Create Patient Account')),
      body: SafeArea(
        child: Center(
          child: SingleChildScrollView(
            padding: const EdgeInsets.fromLTRB(16, 16, 16, 32),
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 520),
              child: Form(
                key: _formKey,
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    const FadeSlideIn(
                      child: MessageBanner(
                        icon: Icons.verified_user_outlined,
                        message: 'Register once to view your prescriptions, lab reports and scans, and verify '
                            'every document against the blockchain ledger.',
                      ),
                    ),
                    const SizedBox(height: 16),
                    FadeSlideIn(delay: const Duration(milliseconds: 60), child: _buildIdentityCard()),
                    const SizedBox(height: 16),
                    FadeSlideIn(delay: const Duration(milliseconds: 120), child: _buildContactCard()),
                    AnimatedSize(
                      duration: Motion.medium,
                      curve: Motion.emphasized,
                      alignment: Alignment.topCenter,
                      child: _error == null
                          ? const SizedBox(width: double.infinity)
                          : Padding(
                              padding: const EdgeInsets.only(top: 16),
                              child: MessageBanner(
                                title: 'Registration failed',
                                message: _error!,
                                tone: BannerTone.error,
                              ),
                            ),
                    ),
                    const SizedBox(height: 20),
                    FadeSlideIn(
                      delay: const Duration(milliseconds: 180),
                      child: _PressableScale(
                        child: FilledButton.icon(
                          key: const Key('register-submit'),
                          onPressed: _submitting ? null : _submit,
                          icon: _submitting
                              ? const SizedBox(width: 20, height: 20, child: CircularProgressIndicator(strokeWidth: 2.5))
                              : const Icon(Icons.how_to_reg_outlined),
                          label: Text(_submitting ? 'Creating account...' : 'Create Account'),
                        ),
                      ),
                    ),
                    const SizedBox(height: 8),
                    TextButton(
                      onPressed: _submitting ? null : () => Navigator.of(context).maybePop(),
                      child: const Text('Already registered? Sign in'),
                    ),
                  ],
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }

  Widget _buildIdentityCard() {
    final age = _age;
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(18),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            const SectionHeader(title: 'Personal details', icon: Icons.person_outline),
            TextFormField(
              key: const Key('register-name'),
              controller: _nameController,
              enabled: !_submitting,
              textCapitalization: TextCapitalization.words,
              textInputAction: TextInputAction.next,
              autofillHints: const [AutofillHints.name],
              decoration: const InputDecoration(labelText: 'Full name', prefixIcon: Icon(Icons.badge_outlined)),
              validator: _validateName,
            ),
            const SizedBox(height: 14),
            TextFormField(
              key: const Key('register-dob'),
              controller: _dobController,
              readOnly: true,
              enabled: !_submitting,
              onTap: _pickDateOfBirth,
              decoration: InputDecoration(
                labelText: 'Date of birth',
                hintText: 'Tap to choose',
                prefixIcon: const Icon(Icons.cake_outlined),
                suffixIcon: const Icon(Icons.calendar_month_outlined),
                helperText: age == null ? null : 'Age: $age ${age == 1 ? 'year' : 'years'}',
              ),
              validator: (_) => _dateOfBirth == null ? 'Please select your date of birth' : null,
            ),
            const SizedBox(height: 14),
            AnimatedSize(
              duration: Motion.medium,
              curve: Motion.emphasized,
              alignment: Alignment.topCenter,
              child: AnimatedSwitcher(
                duration: Motion.medium,
                transitionBuilder: fadeScaleTransition,
                child: _buildIdSection(age),
              ),
            ),
            const SizedBox(height: 14),
            FormField<String>(
              key: const Key('register-gender'),
              initialValue: _gender,
              validator: (value) => value == null ? 'Please select a gender' : null,
              builder: (field) {
                final selected = field.value;
                return Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    const Padding(
                      padding: EdgeInsets.only(left: 4, bottom: 8),
                      child: Text('Gender', style: TextStyle(color: Palette.textMuted, fontSize: 13)),
                    ),
                    SegmentedButton<String>(
                      segments: [
                        for (final option in _genders)
                          ButtonSegment<String>(value: option, label: Text(option, overflow: TextOverflow.ellipsis)),
                      ],
                      selected: selected == null ? <String>{} : <String>{selected},
                      emptySelectionAllowed: true,
                      showSelectedIcon: false,
                      onSelectionChanged: _submitting
                          ? null
                          : (selection) {
                              final value = selection.isEmpty ? null : selection.first;
                              field.didChange(value);
                              setState(() => _gender = _genders.contains(value) ? value : null);
                            },
                    ),
                    if (field.hasError)
                      Padding(
                        padding: const EdgeInsets.only(left: 12, top: 6),
                        child: Text(
                          field.errorText ?? '',
                          style: const TextStyle(color: Palette.error, fontSize: 12),
                        ),
                      ),
                  ],
                );
              },
            ),
          ],
        ),
      ),
    );
  }

  Widget _buildIdSection(int? age) {
    if (age == null) {
      return const MessageBanner(
        key: ValueKey<String>('id-unknown'),
        icon: Icons.help_outline_rounded,
        message: 'Choose your date of birth first: patients aged 18 or older register with their '
            'National ID, younger patients receive a system-generated Unique Health ID.',
      );
    }
    if (age >= kAdultAge) {
      return TextFormField(
        key: const ValueKey<String>('register-nid'),
        controller: _nidController,
        enabled: !_submitting,
        autocorrect: false,
        enableSuggestions: false,
        textCapitalization: TextCapitalization.characters,
        textInputAction: TextInputAction.next,
        decoration: const InputDecoration(
          labelText: 'National ID (NID)',
          hintText: 'Required for patients aged 18 or older',
          prefixIcon: Icon(Icons.badge_outlined),
        ),
        validator: _validateNid,
      );
    }
    return const MessageBanner(
      key: ValueKey<String>('id-minor'),
      icon: Icons.child_care_outlined,
      title: 'Under 18 — Unique Health ID will be auto-generated',
      message: 'No National ID is needed. After registration you receive a Unique ID '
          '(for example UID-2026-123456) to sign in and to show at clinics and pharmacies.',
    );
  }

  Widget _buildContactCard() {
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(18),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            const SectionHeader(
              title: 'Contact & security',
              subtitle: 'Diagnostic reports are emailed to you',
              icon: Icons.lock_outline,
            ),
            TextFormField(
              key: const Key('register-email'),
              controller: _emailController,
              enabled: !_submitting,
              keyboardType: TextInputType.emailAddress,
              autocorrect: false,
              textInputAction: TextInputAction.next,
              autofillHints: const [AutofillHints.email],
              decoration: const InputDecoration(labelText: 'Email', prefixIcon: Icon(Icons.email_outlined)),
              validator: _validateEmail,
            ),
            const SizedBox(height: 14),
            TextFormField(
              key: const Key('register-phone'),
              controller: _phoneController,
              enabled: !_submitting,
              keyboardType: TextInputType.phone,
              textInputAction: TextInputAction.next,
              autofillHints: const [AutofillHints.telephoneNumber],
              decoration: const InputDecoration(
                labelText: 'Phone (optional)',
                hintText: '+8801XXXXXXXXX',
                prefixIcon: Icon(Icons.phone_outlined),
              ),
              validator: _validatePhone,
            ),
            const SizedBox(height: 14),
            TextFormField(
              key: const Key('register-password'),
              controller: _passwordController,
              enabled: !_submitting,
              obscureText: _obscure,
              textInputAction: TextInputAction.next,
              autofillHints: const [AutofillHints.newPassword],
              decoration: InputDecoration(
                labelText: 'Password',
                helperText: 'At least $_minPasswordLength characters',
                prefixIcon: const Icon(Icons.lock_outline),
                suffixIcon: IconButton(
                  tooltip: _obscure ? 'Show password' : 'Hide password',
                  icon: Icon(_obscure ? Icons.visibility_outlined : Icons.visibility_off_outlined),
                  onPressed: () => setState(() => _obscure = !_obscure),
                ),
              ),
              validator: _validatePassword,
            ),
            const SizedBox(height: 14),
            TextFormField(
              key: const Key('register-confirm'),
              controller: _confirmController,
              enabled: !_submitting,
              obscureText: _obscure,
              textInputAction: TextInputAction.done,
              onFieldSubmitted: (_) => _submit(),
              decoration: const InputDecoration(
                labelText: 'Confirm password',
                prefixIcon: Icon(Icons.lock_reset_outlined),
              ),
              validator: _validateConfirm,
            ),
          ],
        ),
      ),
    );
  }
}

class _RegistrationSuccessDialog extends StatefulWidget {
  final AuthSession session;

  const _RegistrationSuccessDialog({required this.session});

  @override
  State<_RegistrationSuccessDialog> createState() => _RegistrationSuccessDialogState();
}

class _RegistrationSuccessDialogState extends State<_RegistrationSuccessDialog> {
  bool _copied = false;

  Future<void> _copy() async {
    await Clipboard.setData(ClipboardData(text: widget.session.healthId));
    if (mounted) setState(() => _copied = true);
  }

  @override
  Widget build(BuildContext context) {
    final session = widget.session;
    final explanation = session.usesUniqueId
        ? 'This Unique ID was generated for you because you are under 18. Use it to sign in, and show it '
            'at medical centers, diagnostic centers and pharmacies.'
        : 'Use your National ID to sign in, and show it at medical centers, diagnostic centers and pharmacies.';
    return AlertDialog(
      icon: const Icon(Icons.check_circle_rounded, color: Palette.verified, size: 48),
      title: const Text('Registration Successful', textAlign: TextAlign.center),
      content: SingleChildScrollView(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Text(
              'Welcome, ${session.fullName}.',
              textAlign: TextAlign.center,
              style: const TextStyle(color: Palette.textMuted),
            ),
            const SizedBox(height: 16),
            TweenAnimationBuilder<double>(
              tween: Tween<double>(begin: 0.92, end: 1),
              duration: (MediaQuery.maybeOf(context)?.disableAnimations ?? false)
                  ? Duration.zero
                  : const Duration(milliseconds: 380),
              curve: Curves.easeOutBack,
              builder: (context, value, child) => Transform.scale(scale: value, child: child),
              child: Container(
                padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 14),
                decoration: BoxDecoration(color: Palette.ice, borderRadius: BorderRadius.circular(14)),
                child: Column(
                  children: [
                    const Text(
                      'YOUR HEALTH ID',
                      style: TextStyle(
                        color: Palette.navy,
                        fontSize: 11,
                        letterSpacing: 1.1,
                        fontWeight: FontWeight.w700,
                      ),
                    ),
                    const SizedBox(height: 6),
                    SelectableText(
                      session.healthId,
                      key: const Key('registered-health-id'),
                      textAlign: TextAlign.center,
                      style: const TextStyle(
                        color: Palette.navy,
                        fontFamily: 'monospace',
                        fontSize: 22,
                        fontWeight: FontWeight.w800,
                      ),
                    ),
                    const SizedBox(height: 6),
                    Text(
                      'ID type: ${session.idType}',
                      style: const TextStyle(color: Palette.blue, fontWeight: FontWeight.w600),
                    ),
                  ],
                ),
              ),
            ),
            const SizedBox(height: 12),
            Text(explanation, style: const TextStyle(color: Palette.textMuted, fontSize: 13, height: 1.4)),
            const SizedBox(height: 4),
            Align(
              alignment: Alignment.centerLeft,
              child: TextButton.icon(
                onPressed: _copy,
                icon: Icon(_copied ? Icons.check_rounded : Icons.content_copy_rounded, size: 18),
                label: Text(_copied ? 'Copied' : 'Copy Health ID'),
              ),
            ),
          ],
        ),
      ),
      actions: [
        FilledButton(
          onPressed: () => Navigator.of(context).pop(),
          style: FilledButton.styleFrom(minimumSize: const Size(0, 46)),
          child: const Text('Continue to My Records'),
        ),
      ],
    );
  }
}

/// Gives any tappable child a subtle press-in scale without intercepting its gesture.
class _PressableScale extends StatefulWidget {
  const _PressableScale({required this.child});

  final Widget child;

  @override
  State<_PressableScale> createState() => _PressableScaleState();
}

class _PressableScaleState extends State<_PressableScale> {
  bool _down = false;

  void _set(bool value) {
    if (_down != value && mounted) setState(() => _down = value);
  }

  @override
  Widget build(BuildContext context) {
    return Listener(
      behavior: HitTestBehavior.deferToChild,
      onPointerDown: (_) => _set(true),
      onPointerUp: (_) => _set(false),
      onPointerCancel: (_) => _set(false),
      child: AnimatedScale(
        scale: _down ? 0.97 : 1,
        duration: Motion.short,
        curve: Motion.standard,
        child: widget.child,
      ),
    );
  }
}
