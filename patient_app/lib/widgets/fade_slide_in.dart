import 'package:flutter/material.dart';
import 'package:url_launcher/url_launcher.dart';

import '../theme/palette.dart';

class FadeSlideIn extends StatefulWidget {
  final Widget child;
  final Duration delay;
  final Duration duration;
  final double offsetY;

  const FadeSlideIn({
    super.key,
    required this.child,
    this.delay = Duration.zero,
    this.duration = Motion.medium,
    this.offsetY = 8,
  });

  factory FadeSlideIn.staggered({Key? key, required int index, required Widget child}) {
    final step = index.clamp(0, 8);
    return FadeSlideIn(key: key, delay: Duration(milliseconds: 45 * step), child: child);
  }

  @override
  State<FadeSlideIn> createState() => _FadeSlideInState();
}

class _FadeSlideInState extends State<FadeSlideIn> with SingleTickerProviderStateMixin {
  late final AnimationController _controller;
  late final Animation<double> _progress;
  bool _started = false;

  @override
  void initState() {
    super.initState();
    final total = widget.delay + widget.duration;
    final start = total.inMicroseconds == 0 ? 0.0 : widget.delay.inMicroseconds / total.inMicroseconds;
    _controller = AnimationController(vsync: this, duration: total);
    _progress = CurvedAnimation(parent: _controller, curve: Interval(start, 1.0, curve: Curves.easeOut));
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_started) return;
    _started = true;
    final reduceMotion = MediaQuery.maybeOf(context)?.disableAnimations ?? false;
    if (reduceMotion) {
      _controller.value = 1.0;
    } else {
      _controller.forward();
    }
  }

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return FadeTransition(
      opacity: _progress,
      child: AnimatedBuilder(
        animation: _progress,
        builder: (context, child) => Transform.translate(
          offset: Offset(0, widget.offsetY * (1 - _progress.value)),
          child: child,
        ),
        child: widget.child,
      ),
    );
  }
}

Widget fadeScaleTransition(Widget child, Animation<double> animation) {
  final curved = CurvedAnimation(parent: animation, curve: Curves.easeOut);
  return FadeTransition(opacity: curved, child: child);
}

class LoadingView extends StatelessWidget {
  final String? message;

  const LoadingView({super.key, this.message});

  @override
  Widget build(BuildContext context) {
    final caption = message;
    return Center(
      child: Padding(
        padding: const EdgeInsets.all(32),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            const CircularProgressIndicator(),
            if (caption != null) ...[
              const SizedBox(height: 16),
              Text(caption, textAlign: TextAlign.center, style: const TextStyle(color: Palette.textMuted)),
            ],
          ],
        ),
      ),
    );
  }
}

class StateMessageView extends StatelessWidget {
  final IconData icon;
  final Color iconColor;
  final String title;
  final String? message;
  final String? actionLabel;
  final IconData actionIcon;
  final VoidCallback? onAction;

  const StateMessageView({
    super.key,
    required this.icon,
    required this.title,
    this.message,
    this.iconColor = Palette.textFaint,
    this.actionLabel,
    this.actionIcon = Icons.refresh,
    this.onAction,
  });

  const StateMessageView.error({
    super.key,
    required String this.message,
    required VoidCallback onRetry,
    this.title = 'Something went wrong',
  })  : icon = Icons.cloud_off_rounded,
        iconColor = Palette.textFaint,
        actionLabel = 'Retry',
        actionIcon = Icons.refresh,
        onAction = onRetry;

  @override
  Widget build(BuildContext context) {
    final details = message;
    final label = actionLabel;
    final content = Column(
      mainAxisSize: MainAxisSize.min,
      children: [
        Icon(icon, size: 28, color: iconColor),
        const SizedBox(height: 16),
        Text(
          title,
          textAlign: TextAlign.center,
          style: const TextStyle(fontWeight: FontWeight.w500, fontSize: 16, color: Palette.text),
        ),
        if (details != null && details.isNotEmpty) ...[
          const SizedBox(height: 8),
          Text(details, textAlign: TextAlign.center, style: const TextStyle(color: Palette.textMuted, height: 1.4)),
        ],
        if (label != null && onAction != null) ...[
          const SizedBox(height: 20),
          FilledButton.icon(
            onPressed: onAction,
            style: FilledButton.styleFrom(minimumSize: const Size(160, 44)),
            icon: Icon(actionIcon, size: 18),
            label: Text(label),
          ),
        ],
      ],
    );

    return LayoutBuilder(
      builder: (context, constraints) {
        final minHeight = constraints.hasBoundedHeight ? constraints.maxHeight : 0.0;
        return ListView(
          physics: const AlwaysScrollableScrollPhysics(),
          children: [
            ConstrainedBox(
              constraints: BoxConstraints(minHeight: minHeight),
              child: Center(
                child: Padding(
                  padding: const EdgeInsets.symmetric(horizontal: 32, vertical: 40),
                  child: ConstrainedBox(constraints: const BoxConstraints(maxWidth: 420), child: content),
                ),
              ),
            ),
          ],
        );
      },
    );
  }
}

class InlineStateCard extends StatelessWidget {
  final IconData icon;
  final String message;
  final bool loading;
  final VoidCallback? onRetry;

  const InlineStateCard({super.key, required this.icon, required this.message, this.onRetry})
      : loading = false;

  const InlineStateCard.loading({super.key, required this.message})
      : icon = Icons.hourglass_empty_rounded,
        loading = true,
        onRetry = null;

  @override
  Widget build(BuildContext context) {
    final retry = onRetry;
    return Card(
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 14),
        child: Row(
          children: [
            if (loading)
              const SizedBox(width: 20, height: 20, child: CircularProgressIndicator(strokeWidth: 2))
            else
              Icon(icon, size: 20, color: Palette.textFaint),
            const SizedBox(width: 12),
            Expanded(child: Text(message, style: const TextStyle(color: Palette.textMuted, height: 1.35))),
            if (retry != null)
              TextButton.icon(onPressed: retry, icon: const Icon(Icons.refresh, size: 18), label: const Text('Retry')),
          ],
        ),
      ),
    );
  }
}

enum BannerTone { info, success, warning, error }

class MessageBanner extends StatelessWidget {
  final String message;
  final String? title;
  final BannerTone tone;
  final IconData? icon;

  const MessageBanner({super.key, required this.message, this.title, this.tone = BannerTone.info, this.icon});

  @override
  Widget build(BuildContext context) {
    final Color background;
    final Color foreground;
    final IconData defaultIcon;
    switch (tone) {
      case BannerTone.info:
        background = Palette.surfaceMuted;
        foreground = Palette.text;
        defaultIcon = Icons.info_outline;
      case BannerTone.success:
        background = Palette.verifiedContainer;
        foreground = Palette.verified;
        defaultIcon = Icons.check_circle_outline;
      case BannerTone.warning:
        background = Palette.warningContainer;
        foreground = Palette.warning;
        defaultIcon = Icons.info_outline;
      case BannerTone.error:
        background = Palette.tamperedContainer;
        foreground = Palette.error;
        defaultIcon = Icons.error_outline;
    }
    final heading = title;
    return Container(
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(color: background, borderRadius: BorderRadius.circular(10)),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Icon(icon ?? defaultIcon, size: 20, color: foreground),
          const SizedBox(width: 10),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                if (heading != null) ...[
                  Text(heading, style: TextStyle(color: foreground, fontWeight: FontWeight.w500, fontSize: 14)),
                  const SizedBox(height: 4),
                ],
                Text(message, style: TextStyle(color: foreground, height: 1.4)),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

class StatusBadge extends StatelessWidget {
  final String label;
  final StatusTone tone;
  final bool showIcon;

  const StatusBadge({super.key, required this.label, required this.tone, this.showIcon = true});

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
      decoration: BoxDecoration(color: tone.background, borderRadius: BorderRadius.circular(6)),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          if (showIcon) ...[
            Icon(tone.icon, size: 14, color: tone.foreground),
            const SizedBox(width: 4),
          ],
          Flexible(
            child: Text(
              label,
              overflow: TextOverflow.ellipsis,
              style: TextStyle(
                color: tone.foreground,
                fontSize: 12,
                fontWeight: FontWeight.w500,
                letterSpacing: 0,
              ),
            ),
          ),
        ],
      ),
    );
  }
}

class SectionHeader extends StatelessWidget {
  final String title;
  final String? subtitle;
  final IconData? icon;
  final Widget? trailing;

  const SectionHeader({super.key, required this.title, this.subtitle, this.icon, this.trailing});

  @override
  Widget build(BuildContext context) {
    final leadingIcon = icon;
    final caption = subtitle;
    final end = trailing;
    return Padding(
      padding: const EdgeInsets.fromLTRB(4, 8, 4, 10),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.center,
        children: [
          if (leadingIcon != null) ...[
            Icon(leadingIcon, size: 20, color: Palette.textFaint),
            const SizedBox(width: 8),
          ],
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(title, style: const TextStyle(fontWeight: FontWeight.w500, fontSize: 16, color: Palette.text)),
                if (caption != null) ...[
                  const SizedBox(height: 2),
                  Text(caption, style: const TextStyle(color: Palette.textMuted, fontSize: 12.5)),
                ],
              ],
            ),
          ),
          if (end != null) end,
        ],
      ),
    );
  }
}

class DetailRow extends StatelessWidget {
  final IconData icon;
  final String label;
  final String value;
  final bool monospace;
  final double labelWidth;

  const DetailRow({
    super.key,
    required this.icon,
    required this.label,
    required this.value,
    this.monospace = false,
    this.labelWidth = 96,
  });

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 5),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Icon(icon, size: 18, color: Palette.textFaint),
          const SizedBox(width: 10),
          SizedBox(
            width: labelWidth,
            child: Text(label, style: const TextStyle(color: Palette.textMuted, fontSize: 13.5)),
          ),
          Expanded(
            child: Text(
              value,
              style: TextStyle(
                fontWeight: monospace ? FontWeight.w400 : FontWeight.w500,
                color: monospace ? Palette.textFaint : Palette.text,
                fontSize: monospace ? 13 : 14,
                fontFamily: monospace ? Palette.mono : null,
              ),
            ),
          ),
        ],
      ),
    );
  }
}

Future<void> launchPhoneCall(BuildContext context, String phone) async {
  final digits = phone.replaceAll(RegExp(r'[^0-9+]'), '');
  final messenger = ScaffoldMessenger.maybeOf(context);
  if (digits.isEmpty) {
    messenger?.showSnackBar(SnackBar(content: Text('"$phone" is not a valid phone number.')));
    return;
  }
  bool launched;
  try {
    launched = await launchUrl(Uri(scheme: 'tel', path: digits), mode: LaunchMode.externalApplication);
  } on Exception {
    launched = false;
  }
  if (!launched) {
    messenger?.showSnackBar(
      SnackBar(content: Text('Calling is not available on this device. Please dial $phone manually.')),
    );
  }
}

class PhoneLink extends StatelessWidget {
  final String phone;
  final String? label;

  const PhoneLink({super.key, required this.phone, this.label});

  @override
  Widget build(BuildContext context) {
    final prefix = label;
    return InkWell(
      onTap: () => launchPhoneCall(context, phone),
      borderRadius: BorderRadius.circular(8),
      child: Padding(
        padding: const EdgeInsets.symmetric(vertical: 4, horizontal: 2),
        child: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            const Icon(Icons.call_outlined, size: 18, color: Palette.blue),
            const SizedBox(width: 6),
            Flexible(
              child: Text(
                prefix == null ? phone : '$prefix $phone',
                style: const TextStyle(
                  color: Palette.blue,
                  fontWeight: FontWeight.w500,
                  decoration: TextDecoration.underline,
                  decorationColor: Palette.blue,
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}
