import 'package:flutter/material.dart';

import '../services/api_service.dart';
import '../theme/palette.dart';
import '../widgets/fade_slide_in.dart';
import 'home_shell.dart';
import 'register_screen.dart';

/// Demo credentials seeded by seed.py (password = ID).
const String kDemoAdultId = 'NID-0001-DEMO';
const String kDemoMinorId = 'UID-2026-0001';

/// Sign in with a National ID (adults) or a Unique ID (patients under 18).
class LoginScreen extends StatefulWidget {
  const LoginScreen({super.key});

  @override
  State<LoginScreen> createState() => _LoginScreenState();
}

class _LoginScreenState extends State<LoginScreen> {
  final _formKey = GlobalKey<FormState>();
  final TextEditingController _identifierController = TextEditingController();
  final TextEditingController _passwordController = TextEditingController();
  bool _loading = false;
  bool _obscure = true;
  String? _error;

  @override
  void dispose() {
    _identifierController.dispose();
    _passwordController.dispose();
    super.dispose();
  }

  void _fillDemo(String identifier) {
    setState(() {
      _identifierController.text = identifier;
      _passwordController.text = identifier;
      _error = null;
    });
  }

  Future<void> _signIn() async {
    final form = _formKey.currentState;
    if (form == null || !form.validate()) return;
    FocusScope.of(context).unfocus();
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      await apiService.login(_identifierController.text, _passwordController.text);
      if (!mounted) return;
      Navigator.of(context).pushAndRemoveUntil<void>(
        MaterialPageRoute<void>(builder: (_) => const HomeShell()),
        (route) => false,
      );
    } on ApiException catch (e) {
      if (mounted) setState(() => _error = e.message);
    } on Object catch (e) {
      if (mounted) setState(() => _error = 'Sign-in failed unexpectedly: $e');
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  void _openRegistration() {
    Navigator.of(context).push<void>(MaterialPageRoute<void>(builder: (_) => const RegisterScreen()));
  }

  @override
  Widget build(BuildContext context) {
    final textTheme = Theme.of(context).textTheme;
    return Scaffold(
      body: SafeArea(
        child: Center(
          child: SingleChildScrollView(
            padding: const EdgeInsets.symmetric(horizontal: 20, vertical: 28),
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 440),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  FadeSlideIn(
                    child: Column(
                      children: [
                        TweenAnimationBuilder<double>(
                          tween: Tween<double>(begin: 0.85, end: 1),
                          duration: (MediaQuery.maybeOf(context)?.disableAnimations ?? false)
                              ? Duration.zero
                              : const Duration(milliseconds: 420),
                          curve: Curves.easeOutBack,
                          builder: (context, value, child) => Transform.scale(scale: value, child: child),
                          child: Image.asset(
                            'assets/branding/logo.png',
                            width: 96,
                            height: 96,
                            filterQuality: FilterQuality.medium,
                            semanticLabel: 'NHRS logo',
                            errorBuilder: (context, error, stackTrace) => Container(
                              width: 84,
                              height: 84,
                              decoration: const BoxDecoration(shape: BoxShape.circle, color: Palette.ice),
                              child: const Icon(Icons.local_hospital_rounded, size: 44, color: Palette.blue),
                            ),
                          ),
                        ),
                        const SizedBox(height: 18),
                        Text(
                          'National Digital Health Record System',
                          textAlign: TextAlign.center,
                          style: textTheme.headlineSmall?.copyWith(fontWeight: FontWeight.w700, color: Palette.navy),
                        ),
                        const SizedBox(height: 8),
                        Text(
                          'Your medical records, secured by blockchain tamper detection',
                          textAlign: TextAlign.center,
                          style: textTheme.bodyMedium?.copyWith(color: Palette.textMuted),
                        ),
                      ],
                    ),
                  ),
                  const SizedBox(height: 24),
                  FadeSlideIn(
                    delay: const Duration(milliseconds: 90),
                    child: Card(
                      child: Padding(
                        padding: const EdgeInsets.all(20),
                        child: Form(
                          key: _formKey,
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.stretch,
                            children: [
                              const Text(
                                'Patient Sign In',
                                style: TextStyle(fontWeight: FontWeight.w700, fontSize: 18, color: Palette.text),
                              ),
                              const SizedBox(height: 4),
                              const Text(
                                'Adults sign in with their National ID; patients under 18 use their Unique ID.',
                                style: TextStyle(color: Palette.textMuted, fontSize: 13),
                              ),
                              const SizedBox(height: 18),
                              TextFormField(
                                key: const Key('login-identifier'),
                                controller: _identifierController,
                                textInputAction: TextInputAction.next,
                                autocorrect: false,
                                enableSuggestions: false,
                                enabled: !_loading,
                                autofillHints: const [AutofillHints.username],
                                decoration: const InputDecoration(
                                  labelText: 'National ID or Unique ID',
                                  hintText: 'e.g. NID-0001-DEMO or UID-2026-0001',
                                  prefixIcon: Icon(Icons.badge_outlined),
                                ),
                                validator: (value) => (value == null || value.trim().isEmpty)
                                    ? 'Please enter your National ID or Unique ID'
                                    : null,
                              ),
                              const SizedBox(height: 14),
                              TextFormField(
                                key: const Key('login-password'),
                                controller: _passwordController,
                                obscureText: _obscure,
                                enabled: !_loading,
                                textInputAction: TextInputAction.done,
                                autofillHints: const [AutofillHints.password],
                                onFieldSubmitted: (_) => _signIn(),
                                decoration: InputDecoration(
                                  labelText: 'Password',
                                  prefixIcon: const Icon(Icons.lock_outline),
                                  suffixIcon: IconButton(
                                    tooltip: _obscure ? 'Show password' : 'Hide password',
                                    icon: AnimatedSwitcher(
                                      duration: Motion.short,
                                      child: Icon(
                                        _obscure ? Icons.visibility_outlined : Icons.visibility_off_outlined,
                                        key: ValueKey<bool>(_obscure),
                                      ),
                                    ),
                                    onPressed: () => setState(() => _obscure = !_obscure),
                                  ),
                                ),
                                validator: (value) =>
                                    (value == null || value.isEmpty) ? 'Please enter your password' : null,
                              ),
                              AnimatedSize(
                                duration: Motion.medium,
                                curve: Motion.emphasized,
                                alignment: Alignment.topCenter,
                                child: AnimatedSwitcher(
                                  duration: Motion.medium,
                                  transitionBuilder: fadeScaleTransition,
                                  child: _error == null
                                      ? const SizedBox(width: double.infinity, key: ValueKey<String>('no-error'))
                                      : Padding(
                                          key: ValueKey<String>(_error!),
                                          padding: const EdgeInsets.only(top: 14),
                                          child: MessageBanner(message: _error!, tone: BannerTone.error),
                                        ),
                                ),
                              ),
                              const SizedBox(height: 20),
                              FilledButton(
                                key: const Key('login-submit'),
                                onPressed: _loading ? null : _signIn,
                                child: AnimatedSwitcher(
                                  duration: Motion.short,
                                  transitionBuilder: fadeScaleTransition,
                                  child: _loading
                                      ? const SizedBox(
                                          key: ValueKey<String>('loading'),
                                          height: 22,
                                          width: 22,
                                          child: CircularProgressIndicator(strokeWidth: 2.5),
                                        )
                                      : const Text('Sign In', key: ValueKey<String>('label')),
                                ),
                              ),
                            ],
                          ),
                        ),
                      ),
                    ),
                  ),
                  const SizedBox(height: 16),
                  FadeSlideIn(
                    delay: const Duration(milliseconds: 150),
                    child: Card(
                      child: Padding(
                        padding: const EdgeInsets.all(16),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.stretch,
                          children: [
                            const Row(
                              children: [
                                Icon(Icons.bolt_rounded, color: Palette.blue, size: 20),
                                SizedBox(width: 6),
                                Expanded(
                                  child: Text(
                                    'Demo Quick Fill',
                                    style: TextStyle(fontWeight: FontWeight.w700, color: Palette.text),
                                  ),
                                ),
                              ],
                            ),
                            const SizedBox(height: 4),
                            const Text(
                              'Seeded demo patients (the password is the same as the ID).',
                              style: TextStyle(color: Palette.textMuted, fontSize: 12.5),
                            ),
                            const SizedBox(height: 12),
                            Row(
                              children: [
                                Expanded(
                                  child: _DemoButton(
                                    key: const Key('demo-adult'),
                                    title: 'Adult demo',
                                    identifier: kDemoAdultId,
                                    icon: Icons.person_outline,
                                    onPressed: _loading ? null : () => _fillDemo(kDemoAdultId),
                                  ),
                                ),
                                const SizedBox(width: 10),
                                Expanded(
                                  child: _DemoButton(
                                    key: const Key('demo-minor'),
                                    title: 'Minor demo',
                                    identifier: kDemoMinorId,
                                    icon: Icons.child_care_outlined,
                                    onPressed: _loading ? null : () => _fillDemo(kDemoMinorId),
                                  ),
                                ),
                              ],
                            ),
                          ],
                        ),
                      ),
                    ),
                  ),
                  const SizedBox(height: 12),
                  FadeSlideIn(
                    delay: const Duration(milliseconds: 200),
                    child: Wrap(
                      alignment: WrapAlignment.center,
                      crossAxisAlignment: WrapCrossAlignment.center,
                      children: [
                        const Text('New patient?', style: TextStyle(color: Palette.textMuted)),
                        TextButton(
                          key: const Key('open-register'),
                          onPressed: _loading ? null : _openRegistration,
                          child: const Text('Create an account'),
                        ),
                      ],
                    ),
                  ),
                  const SizedBox(height: 8),
                  FadeSlideIn(
                    delay: const Duration(milliseconds: 240),
                    child: Row(
                      mainAxisAlignment: MainAxisAlignment.center,
                      children: [
                        const Icon(Icons.dns_outlined, size: 16, color: Palette.textFaint),
                        const SizedBox(width: 6),
                        Flexible(
                          child: Text(
                            'Server: ${apiService.baseUrl}',
                            style: const TextStyle(color: Palette.textFaint, fontSize: 12),
                            overflow: TextOverflow.ellipsis,
                          ),
                        ),
                      ],
                    ),
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}

class _DemoButton extends StatelessWidget {
  final String title;
  final String identifier;
  final IconData icon;
  final VoidCallback? onPressed;

  const _DemoButton({
    super.key,
    required this.title,
    required this.identifier,
    required this.icon,
    required this.onPressed,
  });

  @override
  Widget build(BuildContext context) {
    return _PressableScale(
      child: OutlinedButton(
        onPressed: onPressed,
        style: OutlinedButton.styleFrom(
          padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 10),
          minimumSize: const Size(0, 64),
        ),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                Icon(icon, size: 18),
                const SizedBox(width: 6),
                Flexible(child: Text(title, overflow: TextOverflow.ellipsis)),
              ],
            ),
            const SizedBox(height: 2),
            Text(
              identifier,
              overflow: TextOverflow.ellipsis,
              style: const TextStyle(
                fontFamily: 'monospace',
                fontSize: 11.5,
                fontWeight: FontWeight.w500,
                color: Palette.textMuted,
              ),
            ),
          ],
        ),
      ),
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
