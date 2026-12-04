import 'dart:async';

import 'package:flutter/material.dart';

import 'screens/home_shell.dart';
import 'screens/login_screen.dart';
import 'services/api_service.dart';
import 'theme/palette.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  final loggedIn = await apiService.isLoggedIn();
  runApp(NhrsApp(startLoggedIn: loggedIn));
}

/// A calm, consistent page transition used on every platform so that pushing and
/// popping screens glides instead of snapping. The incoming route fades in while
/// settling up a few pixels (Material 3 "emphasized decelerate"); the route below
/// stays put, so there is never an edge-reveal flicker. Collapses to a plain fade
/// when the platform requests reduced motion.
class SmoothPageTransitionsBuilder extends PageTransitionsBuilder {
  const SmoothPageTransitionsBuilder();

  @override
  Widget buildTransitions<T>(
    PageRoute<T> route,
    BuildContext context,
    Animation<double> animation,
    Animation<double> secondaryAnimation,
    Widget child,
  ) {
    final fade = CurvedAnimation(parent: animation, curve: Curves.easeOut, reverseCurve: Curves.easeIn);
    final reduceMotion = MediaQuery.maybeOf(context)?.disableAnimations ?? false;
    if (reduceMotion) {
      return FadeTransition(opacity: fade, child: child);
    }
    final slide = Tween<Offset>(begin: const Offset(0, 0.035), end: Offset.zero).animate(
      CurvedAnimation(
        parent: animation,
        curve: Motion.emphasizedDecelerate,
        reverseCurve: Motion.emphasizedAccelerate,
      ),
    );
    return FadeTransition(
      opacity: fade,
      child: SlideTransition(position: slide, child: child),
    );
  }
}

/// Material 3 clinical light theme built from the NHRS [Palette].
ThemeData buildNhrsTheme() {
  final colorScheme = ColorScheme.fromSeed(seedColor: Palette.blue).copyWith(
    primary: Palette.blue,
    onPrimary: Colors.white,
    primaryContainer: Palette.ice,
    onPrimaryContainer: Palette.navy,
    secondary: Palette.cyan,
    onSecondary: Colors.white,
    secondaryContainer: Palette.ice,
    onSecondaryContainer: Palette.navy,
    tertiary: Palette.navy,
    onTertiary: Colors.white,
    surface: Palette.surface,
    onSurface: Palette.text,
    onSurfaceVariant: Palette.textMuted,
    surfaceContainerLowest: Colors.white,
    surfaceContainerLow: Palette.background,
    surfaceContainer: Palette.background,
    surfaceContainerHigh: Palette.surfaceMuted,
    surfaceContainerHighest: Palette.surfaceMuted,
    surfaceTint: Colors.transparent,
    outline: Palette.fieldBorder,
    outlineVariant: Palette.divider,
    error: Palette.error,
    onError: Colors.white,
  );

  final rounded12 = RoundedRectangleBorder(borderRadius: BorderRadius.circular(12));
  final fieldRadius = BorderRadius.circular(12);

  return ThemeData(
    useMaterial3: true,
    brightness: Brightness.light,
    colorScheme: colorScheme,
    scaffoldBackgroundColor: Palette.background,
    // A single, smooth radial ripple everywhere, so taps feel calm and consistent.
    splashFactory: InkRipple.splashFactory,
    dividerTheme: const DividerThemeData(color: Palette.divider, thickness: 1, space: 1),
    appBarTheme: const AppBarThemeData(
      backgroundColor: Colors.white,
      foregroundColor: Palette.text,
      surfaceTintColor: Colors.transparent,
      elevation: 0,
      scrolledUnderElevation: 2,
      shadowColor: Color(0x1F000000),
      centerTitle: false,
      titleTextStyle: TextStyle(color: Palette.text, fontSize: 20, fontWeight: FontWeight.w700),
    ),
    cardTheme: CardThemeData(
      color: Colors.white,
      surfaceTintColor: Colors.transparent,
      elevation: 1,
      shadowColor: const Color(0x1A000000),
      margin: EdgeInsets.zero,
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(16)),
    ),
    inputDecorationTheme: InputDecorationThemeData(
      filled: true,
      fillColor: Colors.white,
      prefixIconColor: Palette.textMuted,
      border: OutlineInputBorder(borderRadius: fieldRadius),
      enabledBorder: OutlineInputBorder(
        borderRadius: fieldRadius,
        borderSide: const BorderSide(color: Palette.fieldBorder),
      ),
      focusedBorder: OutlineInputBorder(
        borderRadius: fieldRadius,
        borderSide: const BorderSide(color: Palette.blue, width: 2),
      ),
      errorBorder: OutlineInputBorder(
        borderRadius: fieldRadius,
        borderSide: const BorderSide(color: Palette.error),
      ),
      focusedErrorBorder: OutlineInputBorder(
        borderRadius: fieldRadius,
        borderSide: const BorderSide(color: Palette.error, width: 2),
      ),
      errorMaxLines: 3,
    ),
    filledButtonTheme: FilledButtonThemeData(
      style: FilledButton.styleFrom(
        backgroundColor: Palette.blue,
        foregroundColor: Colors.white,
        minimumSize: const Size(64, 52),
        shape: rounded12,
        textStyle: const TextStyle(fontWeight: FontWeight.w600, fontSize: 16),
      ),
    ),
    outlinedButtonTheme: OutlinedButtonThemeData(
      style: OutlinedButton.styleFrom(
        foregroundColor: Palette.blue,
        minimumSize: const Size(64, 48),
        side: const BorderSide(color: Palette.fieldBorder),
        shape: rounded12,
        textStyle: const TextStyle(fontWeight: FontWeight.w600, fontSize: 15),
      ),
    ),
    textButtonTheme: TextButtonThemeData(
      style: TextButton.styleFrom(
        foregroundColor: Palette.blue,
        textStyle: const TextStyle(fontWeight: FontWeight.w600),
      ),
    ),
    segmentedButtonTheme: SegmentedButtonThemeData(
      style: SegmentedButton.styleFrom(
        foregroundColor: Palette.textMuted,
        selectedForegroundColor: Palette.navy,
        selectedBackgroundColor: Palette.ice,
        side: const BorderSide(color: Palette.fieldBorder),
        textStyle: const TextStyle(fontWeight: FontWeight.w600),
      ),
    ),
    chipTheme: const ChipThemeData(
      backgroundColor: Palette.surfaceMuted,
      side: BorderSide.none,
      shape: StadiumBorder(),
      labelStyle: TextStyle(color: Palette.navy, fontSize: 12.5, fontWeight: FontWeight.w600),
    ),
    navigationBarTheme: NavigationBarThemeData(
      backgroundColor: Colors.white,
      surfaceTintColor: Colors.transparent,
      indicatorColor: Palette.ice,
      indicatorShape: const StadiumBorder(),
      elevation: 3,
      shadowColor: const Color(0x14000000),
      height: 68,
      labelTextStyle: WidgetStateProperty.resolveWith((states) {
        final selected = states.contains(WidgetState.selected);
        return TextStyle(
          fontSize: 12,
          fontWeight: selected ? FontWeight.w700 : FontWeight.w500,
          color: selected ? Palette.navy : Palette.textMuted,
        );
      }),
      iconTheme: WidgetStateProperty.resolveWith((states) {
        final selected = states.contains(WidgetState.selected);
        return IconThemeData(color: selected ? Palette.blue : Palette.textMuted);
      }),
    ),
    tabBarTheme: const TabBarThemeData(
      labelColor: Palette.blue,
      unselectedLabelColor: Palette.textMuted,
      indicatorColor: Palette.blue,
      indicatorSize: TabBarIndicatorSize.tab,
      dividerColor: Palette.divider,
      labelStyle: TextStyle(fontWeight: FontWeight.w700, fontSize: 14),
      unselectedLabelStyle: TextStyle(fontWeight: FontWeight.w500, fontSize: 14),
    ),
    listTileTheme: const ListTileThemeData(iconColor: Palette.blue),
    progressIndicatorTheme: const ProgressIndicatorThemeData(color: Palette.blue),
    snackBarTheme: SnackBarThemeData(
      behavior: SnackBarBehavior.floating,
      backgroundColor: Palette.navy,
      contentTextStyle: const TextStyle(color: Colors.white),
      shape: rounded12,
    ),
    bottomSheetTheme: const BottomSheetThemeData(
      backgroundColor: Colors.white,
      surfaceTintColor: Colors.transparent,
      showDragHandle: true,
      dragHandleColor: Palette.divider,
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.vertical(top: Radius.circular(28))),
    ),
    dialogTheme: const DialogThemeData(backgroundColor: Colors.white, surfaceTintColor: Colors.transparent),
    datePickerTheme: const DatePickerThemeData(
      backgroundColor: Colors.white,
      surfaceTintColor: Colors.transparent,
      headerBackgroundColor: Palette.blue,
      headerForegroundColor: Colors.white,
    ),
    pageTransitionsTheme: const PageTransitionsTheme(
      builders: {
        TargetPlatform.android: SmoothPageTransitionsBuilder(),
        TargetPlatform.iOS: SmoothPageTransitionsBuilder(),
        TargetPlatform.macOS: SmoothPageTransitionsBuilder(),
        TargetPlatform.windows: SmoothPageTransitionsBuilder(),
        TargetPlatform.linux: SmoothPageTransitionsBuilder(),
      },
    ),
  );
}

/// Root widget. Shows [HomeShell] when a valid session is stored, otherwise [LoginScreen],
/// and returns to [LoginScreen] whenever the API reports that the session has expired.
class NhrsApp extends StatefulWidget {
  final bool startLoggedIn;

  const NhrsApp({super.key, required this.startLoggedIn});

  @override
  State<NhrsApp> createState() => _NhrsAppState();
}

class _NhrsAppState extends State<NhrsApp> {
  final GlobalKey<NavigatorState> _navigatorKey = GlobalKey<NavigatorState>();
  final GlobalKey<ScaffoldMessengerState> _messengerKey = GlobalKey<ScaffoldMessengerState>();
  late final StreamSubscription<String> _sessionSubscription;

  @override
  void initState() {
    super.initState();
    _sessionSubscription = apiService.sessionExpired.listen(_handleSessionExpired);
  }

  @override
  void dispose() {
    _sessionSubscription.cancel();
    super.dispose();
  }

  void _handleSessionExpired(String message) {
    final navigator = _navigatorKey.currentState;
    if (navigator == null) return;
    navigator.pushAndRemoveUntil<void>(
      MaterialPageRoute<void>(builder: (_) => const LoginScreen()),
      (route) => false,
    );
    final messenger = _messengerKey.currentState;
    if (messenger != null) {
      messenger.hideCurrentSnackBar();
      messenger.showSnackBar(SnackBar(content: Text(message)));
    }
  }

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'NHRS Patient',
      debugShowCheckedModeBanner: false,
      navigatorKey: _navigatorKey,
      scaffoldMessengerKey: _messengerKey,
      theme: buildNhrsTheme(),
      themeMode: ThemeMode.light,
      home: widget.startLoggedIn ? const HomeShell() : const LoginScreen(),
    );
  }
}
