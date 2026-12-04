import 'package:flutter/material.dart';

import '../models/medical_record.dart';
import '../models/patient.dart';
import '../services/api_service.dart';
import '../services/live_sync.dart';
import '../theme/palette.dart';
import '../widgets/fade_slide_in.dart';
import 'login_screen.dart';
import 'notifications_screen.dart';

/// Profile tab: Health ID and ID type, minor badge, demographics, the blockchain security note
/// and Sign Out.
class ProfileScreen extends StatefulWidget {
  const ProfileScreen({super.key});

  @override
  State<ProfileScreen> createState() => _ProfileScreenState();
}

class _ProfileScreenState extends State<ProfileScreen> with LiveRefreshMixin<ProfileScreen> {
  Patient? _patient;
  bool _loading = true;
  String? _error;

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  Future<void> reloadSilently() => _load(silent: true);

  /// Loads the profile. A [silent] reload (live update) keeps the current profile on screen
  /// and ignores errors.
  Future<void> _load({bool silent = false}) async {
    if (!silent) {
      setState(() {
        _error = null;
        if (_patient == null) _loading = true;
      });
    }
    try {
      final patient = await apiService.getProfile();
      if (!mounted) return;
      setState(() {
        _patient = patient;
        _loading = false;
        _error = null;
      });
    } on ApiException catch (e) {
      if (!mounted || silent) return;
      setState(() {
        _error = e.message;
        _loading = false;
      });
      if (_patient != null) {
        ScaffoldMessenger.maybeOf(context)?.showSnackBar(SnackBar(content: Text(e.message)));
      }
    }
  }

  Future<void> _signOut() async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (dialogContext) => AlertDialog(
        title: const Text('Sign out?'),
        content: const Text('Your access token and saved identity will be removed from this device.'),
        actions: [
          TextButton(onPressed: () => Navigator.of(dialogContext).pop(false), child: const Text('Cancel')),
          TextButton(
            key: const Key('confirm-sign-out'),
            onPressed: () => Navigator.of(dialogContext).pop(true),
            style: TextButton.styleFrom(foregroundColor: Palette.error),
            child: const Text('Sign Out'),
          ),
        ],
      ),
    );
    if (confirmed != true) return;
    await apiService.logout();
    if (!mounted) return;
    Navigator.of(context, rootNavigator: true).pushAndRemoveUntil<void>(
      MaterialPageRoute<void>(builder: (_) => const LoginScreen()),
      (route) => false,
    );
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        title: const Text('My Profile'),
        actions: [
          const NotificationBell(),
          IconButton(
            tooltip: 'Sign out',
            onPressed: _signOut,
            icon: const Icon(Icons.logout_rounded),
          ),
        ],
      ),
      body: AnimatedSwitcher(
        duration: Motion.medium,
        switchInCurve: Motion.emphasized,
        transitionBuilder: fadeScaleTransition,
        child: _buildBody(),
      ),
    );
  }

  Widget _buildBody() {
    if (_loading) {
      return const _ProfileSkeleton(key: ValueKey<String>('loading'), message: 'Loading your profile...');
    }
    final patient = _patient;
    if (patient == null) {
      return RefreshIndicator(
        key: const ValueKey<String>('error'),
        onRefresh: _load,
        child: StateMessageView.error(
          title: 'Could not load your profile',
          message: _error ?? 'Please try again.',
          onRetry: _load,
        ),
      );
    }

    final children = <Widget>[
      _ProfileHeader(patient: patient),
      const SizedBox(height: 20),
      _DetailsCard(patient: patient),
      const SizedBox(height: 16),
      const _SecurityNoteCard(),
      const SizedBox(height: 16),
      Row(
        mainAxisAlignment: MainAxisAlignment.center,
        children: [
          const Icon(Icons.dns_outlined, size: 16, color: Palette.textFaint),
          const SizedBox(width: 6),
          Flexible(
            child: Text(
              'Connected to ${apiService.baseUrl}',
              overflow: TextOverflow.ellipsis,
              style: const TextStyle(color: Palette.textFaint, fontSize: 12),
            ),
          ),
        ],
      ),
      const SizedBox(height: 16),
      _PressScale(
        child: OutlinedButton.icon(
          key: const Key('sign-out'),
          onPressed: _signOut,
          style: OutlinedButton.styleFrom(
            foregroundColor: Palette.error,
            minimumSize: const Size.fromHeight(52),
            side: const BorderSide(color: Palette.fieldBorder),
          ),
          icon: const Icon(Icons.logout_rounded),
          label: const Text('Sign Out'),
        ),
      ),
    ];

    return RefreshIndicator(
      key: const ValueKey<String>('content'),
      onRefresh: _load,
      child: ListView.builder(
        physics: const AlwaysScrollableScrollPhysics(parent: BouncingScrollPhysics()),
        padding: const EdgeInsets.fromLTRB(16, 20, 16, 32),
        itemCount: children.length,
        itemBuilder: (context, index) => FadeSlideIn.staggered(index: index, child: children[index]),
      ),
    );
  }
}

class _ProfileHeader extends StatelessWidget {
  final Patient patient;

  const _ProfileHeader({required this.patient});

  @override
  Widget build(BuildContext context) {
    final reduce = MediaQuery.maybeDisableAnimationsOf(context) ?? false;
    return Column(
      children: [
        TweenAnimationBuilder<double>(
          tween: Tween<double>(begin: reduce ? 1.0 : 0.85, end: 1.0),
          duration: reduce ? Duration.zero : Motion.long,
          curve: Motion.emphasized,
          builder: (context, scale, child) => Transform.scale(scale: scale, child: child),
          child: CircleAvatar(
            radius: 42,
            backgroundColor: Palette.ice,
            foregroundColor: Palette.navy,
            child: Text(patient.initials, style: const TextStyle(fontSize: 28, fontWeight: FontWeight.w700)),
          ),
        ),
        const SizedBox(height: 14),
        Text(
          patient.fullName,
          textAlign: TextAlign.center,
          style: Theme.of(context).textTheme.titleLarge?.copyWith(fontWeight: FontWeight.w700, color: Palette.text),
        ),
        const SizedBox(height: 8),
        Wrap(
          alignment: WrapAlignment.center,
          spacing: 8,
          runSpacing: 6,
          crossAxisAlignment: WrapCrossAlignment.center,
          children: [
            Container(
              padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 5),
              decoration: BoxDecoration(color: Palette.surfaceMuted, borderRadius: BorderRadius.circular(20)),
              child: Text(
                '${patient.idLabel}  ${patient.healthId}',
                key: const Key('profile-health-id'),
                style: const TextStyle(color: Palette.navy, fontFamily: 'monospace', fontWeight: FontWeight.w700),
              ),
            ),
            if (patient.isMinor)
              const StatusBadge(
                key: Key('minor-badge'),
                label: 'Minor (under 18)',
                tone: StatusTone(Palette.warningContainer, Palette.warning, Icons.child_care_outlined),
              ),
          ],
        ),
      ],
    );
  }
}

class _DetailsCard extends StatelessWidget {
  final Patient patient;

  const _DetailsCard({required this.patient});

  @override
  Widget build(BuildContext context) {
    final createdAt = patient.createdAt;
    final tiles = <Widget>[
      _ProfileTile(icon: Icons.badge_outlined, label: 'Health ID', value: patient.healthId, monospace: true),
      _ProfileTile(icon: Icons.fingerprint, label: 'ID Type', value: patient.idType),
      _ProfileTile(icon: Icons.email_outlined, label: 'Email', value: patient.email ?? 'Not provided'),
      _ProfileTile(icon: Icons.cake_outlined, label: 'Date of Birth', value: formatCalendarDate(patient.dateOfBirth)),
      _ProfileTile(
        icon: Icons.hourglass_bottom_rounded,
        label: 'Age',
        value: '${patient.age} ${patient.age == 1 ? 'year' : 'years'}${patient.isMinor ? ' (minor)' : ''}',
      ),
      _ProfileTile(icon: Icons.wc_outlined, label: 'Gender', value: patient.gender.isEmpty ? '-' : patient.gender),
      _ProfileTile(icon: Icons.phone_outlined, label: 'Phone', value: patient.phone ?? 'Not provided'),
      if (createdAt != null)
        _ProfileTile(icon: Icons.how_to_reg_outlined, label: 'Registered', value: formatDateLabel(createdAt)),
    ];
    return Card(
      child: Column(
        children: [
          for (var i = 0; i < tiles.length; i++) ...[
            if (i > 0) const Divider(indent: 56),
            tiles[i],
          ],
        ],
      ),
    );
  }
}

class _ProfileTile extends StatelessWidget {
  final IconData icon;
  final String label;
  final String value;
  final bool monospace;

  const _ProfileTile({required this.icon, required this.label, required this.value, this.monospace = false});

  @override
  Widget build(BuildContext context) {
    return ListTile(
      leading: Icon(icon, color: Palette.blue),
      title: Text(label, style: const TextStyle(color: Palette.textMuted, fontSize: 12.5)),
      subtitle: SelectableText(
        value,
        style: TextStyle(
          color: Palette.text,
          fontSize: 15.5,
          fontWeight: FontWeight.w600,
          fontFamily: monospace ? 'monospace' : null,
        ),
      ),
    );
  }
}

class _SecurityNoteCard extends StatelessWidget {
  const _SecurityNoteCard();

  @override
  Widget build(BuildContext context) {
    return const Card(
      child: Padding(
        padding: EdgeInsets.all(18),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Icon(Icons.enhanced_encryption_outlined, color: Palette.blue),
                SizedBox(width: 10),
                Expanded(
                  child: Text(
                    'Protected by a SHA-256 Hash-Linked Blockchain',
                    style: TextStyle(fontWeight: FontWeight.w700, fontSize: 15, color: Palette.text),
                  ),
                ),
              ],
            ),
            SizedBox(height: 12),
            Text(
              'When a doctor or diagnostic center uploads a document, the server computes a SHA-256 fingerprint '
              'of the exact file and seals it in a new block in the same database transaction. Each block also '
              'stores the hash of the block before it, forming a chain.\n\n'
              'Changing even one byte of a document produces a completely different fingerprint, and changing '
              'a block breaks every link after it. Open any record and tap "Verify Document Integrity on '
              'Blockchain" to check it yourself.',
              style: TextStyle(color: Palette.textMuted, height: 1.5, fontSize: 13.5),
            ),
            SizedBox(height: 12),
            Row(
              children: [
                Icon(Icons.lock_outline, size: 16, color: Palette.textFaint),
                SizedBox(width: 6),
                Expanded(
                  child: Text(
                    'Only you can access your records: every request carries your signed access token and is '
                    'scoped to your Health ID.',
                    style: TextStyle(color: Palette.textFaint, fontSize: 12),
                  ),
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}

// ---------------------------------------------------------------------------------------------
// Motion helpers: a tactile press-scale and a shimmer skeleton for the loading state.
// Both degrade to no-motion when the platform asks to reduce motion.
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

/// Loading placeholder shaped like the profile: avatar, name, an identity chip, a details card
/// and a note card. Cross-faded into the real profile by the screen's [AnimatedSwitcher].
class _ProfileSkeleton extends StatelessWidget {
  final String message;

  const _ProfileSkeleton({super.key, required this.message});

  @override
  Widget build(BuildContext context) {
    return Semantics(
      label: message,
      liveRegion: true,
      child: ListView(
        physics: const NeverScrollableScrollPhysics(),
        padding: const EdgeInsets.fromLTRB(16, 20, 16, 32),
        children: [
          const _Shimmer(
            child: Column(
              children: [
                _SkeletonBox(width: 84, height: 84, radius: 42),
                SizedBox(height: 16),
                _SkeletonBox(width: 150, height: 18),
                SizedBox(height: 10),
                _SkeletonBox(width: 180, height: 26, radius: 20),
              ],
            ),
          ),
          const SizedBox(height: 24),
          Card(
            child: Padding(
              padding: const EdgeInsets.all(16),
              child: _Shimmer(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    for (var i = 0; i < 6; i++)
                      Padding(
                        padding: EdgeInsets.only(bottom: i == 5 ? 0 : 18),
                        child: const Row(
                          children: [
                            _SkeletonBox(width: 22, height: 22, radius: 6),
                            SizedBox(width: 16),
                            Expanded(
                              child: Column(
                                crossAxisAlignment: CrossAxisAlignment.start,
                                children: [
                                  _SkeletonBox(width: 70, height: 10),
                                  SizedBox(height: 7),
                                  _SkeletonBox(width: 150, height: 14),
                                ],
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
          const SizedBox(height: 16),
          const Card(
            child: Padding(
              padding: EdgeInsets.all(18),
              child: _Shimmer(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    _SkeletonBox(width: 220, height: 15),
                    SizedBox(height: 14),
                    _SkeletonBox(width: double.infinity),
                    SizedBox(height: 10),
                    _SkeletonBox(width: double.infinity),
                    SizedBox(height: 10),
                    _SkeletonBox(width: 160),
                  ],
                ),
              ),
            ),
          ),
        ],
      ),
    );
  }
}
