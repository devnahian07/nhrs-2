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
    final slide = Tween<Offset>(begin: const Offset(0, 0.01), end: Offset.zero).animate(
      CurvedAnimation(parent: animation, curve: Curves.easeOut, reverseCurve: Curves.easeIn),
    );
    return FadeTransition(
      opacity: fade,
      child: SlideTransition(position: slide, child: child),
    );
  }
}

ThemeData buildNhrsTheme() {
  final colorScheme = ColorScheme.fromSeed(seedColor: Palette.blue).copyWith(
    primary: Palette.blue,
    onPrimary: Colors.white,
    primaryContainer: Palette.accentTint,
    onPrimaryContainer: Palette.blue,
    secondary: Palette.textMuted,
    onSecondary: Colors.white,
    secondaryContainer: Palette.surfaceMuted,
    onSecondaryContainer: Palette.text,
    tertiary: Palette.textMuted,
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

  final rounded8 = RoundedRectangleBorder(borderRadius: BorderRadius.circular(8));
  final fieldRadius = BorderRadius.circular(8);
  const tabular = <FontFeature>[FontFeature.tabularFigures()];
  const textTheme = TextTheme(
    headlineSmall: TextStyle(fontWeight: FontWeight.w500, color: Palette.text),
    titleLarge: TextStyle(fontWeight: FontWeight.w500, color: Palette.text),
    titleMedium: TextStyle(fontWeight: FontWeight.w500, letterSpacing: 0),
    titleSmall: TextStyle(fontWeight: FontWeight.w500, letterSpacing: 0),
    bodyLarge: TextStyle(fontFeatures: tabular, letterSpacing: 0),
    bodyMedium: TextStyle(fontFeatures: tabular, letterSpacing: 0),
    bodySmall: TextStyle(fontFeatures: tabular, letterSpacing: 0),
    labelLarge: TextStyle(fontWeight: FontWeight.w500, letterSpacing: 0),
    labelMedium: TextStyle(fontWeight: FontWeight.w500, letterSpacing: 0),
    labelSmall: TextStyle(fontWeight: FontWeight.w500, letterSpacing: 0),
  );

  return ThemeData(
    useMaterial3: true,
    brightness: Brightness.light,
    colorScheme: colorScheme,
    textTheme: textTheme,
    scaffoldBackgroundColor: Palette.background,
    splashFactory: InkRipple.splashFactory,
    dividerTheme: const DividerThemeData(color: Palette.divider, thickness: 1, space: 1),
    appBarTheme: const AppBarThemeData(
      backgroundColor: Colors.white,
      foregroundColor: Palette.text,
      surfaceTintColor: Colors.transparent,
      elevation: 0,
      scrolledUnderElevation: 0,
      shape: Border(bottom: BorderSide(color: Palette.divider)),
      centerTitle: false,
      titleTextStyle: TextStyle(color: Palette.text, fontSize: 18, fontWeight: FontWeight.w500),
    ),
    cardTheme: CardThemeData(
      color: Colors.white,
      surfaceTintColor: Colors.transparent,
      elevation: 0,
      margin: EdgeInsets.zero,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(12),
        side: const BorderSide(color: Palette.divider),
      ),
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
        borderSide: const BorderSide(color: Palette.blue, width: 1.5),
      ),
      errorBorder: OutlineInputBorder(
        borderRadius: fieldRadius,
        borderSide: const BorderSide(color: Palette.error),
      ),
      focusedErrorBorder: OutlineInputBorder(
        borderRadius: fieldRadius,
        borderSide: const BorderSide(color: Palette.error, width: 1.5),
      ),
      errorMaxLines: 3,
    ),
    filledButtonTheme: FilledButtonThemeData(
      style: FilledButton.styleFrom(
        backgroundColor: Palette.blue,
        foregroundColor: Colors.white,
        minimumSize: const Size(64, 48),
        elevation: 0,
        shape: rounded8,
        textStyle: const TextStyle(fontWeight: FontWeight.w500, fontSize: 15),
      ),
    ),
    outlinedButtonTheme: OutlinedButtonThemeData(
      style: OutlinedButton.styleFrom(
        foregroundColor: Palette.text,
        minimumSize: const Size(64, 44),
        side: const BorderSide(color: Palette.fieldBorder),
        shape: rounded8,
        textStyle: const TextStyle(fontWeight: FontWeight.w500, fontSize: 14),
      ),
    ),
    textButtonTheme: TextButtonThemeData(
      style: TextButton.styleFrom(
        foregroundColor: Palette.blue,
        shape: rounded8,
        textStyle: const TextStyle(fontWeight: FontWeight.w500),
      ),
    ),
    segmentedButtonTheme: SegmentedButtonThemeData(
      style: SegmentedButton.styleFrom(
        foregroundColor: Palette.textMuted,
        selectedForegroundColor: Palette.blue,
        selectedBackgroundColor: Palette.accentTint,
        side: const BorderSide(color: Palette.fieldBorder),
        shape: rounded8,
        textStyle: const TextStyle(fontWeight: FontWeight.w500),
      ),
    ),
    chipTheme: ChipThemeData(
      backgroundColor: Palette.surfaceMuted,
      side: BorderSide.none,
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(8)),
      labelStyle: const TextStyle(color: Palette.textMuted, fontSize: 12.5, fontWeight: FontWeight.w500),
      iconTheme: const IconThemeData(color: Palette.textFaint, size: 16),
    ),
    navigationBarTheme: NavigationBarThemeData(
      backgroundColor: Colors.white,
      surfaceTintColor: Colors.transparent,
      indicatorColor: Palette.accentTint,
      indicatorShape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(8)),
      elevation: 0,
      height: 64,
      labelTextStyle: WidgetStateProperty.resolveWith((states) {
        final selected = states.contains(WidgetState.selected);
        return TextStyle(
          fontSize: 12,
          fontWeight: FontWeight.w500,
          color: selected ? Palette.blue : Palette.textFaint,
        );
      }),
      iconTheme: WidgetStateProperty.resolveWith((states) {
        final selected = states.contains(WidgetState.selected);
        return IconThemeData(size: 20, color: selected ? Palette.blue : Palette.textFaint);
      }),
    ),
    tabBarTheme: const TabBarThemeData(
      labelColor: Palette.blue,
      unselectedLabelColor: Palette.textMuted,
      indicatorColor: Palette.blue,
      indicatorSize: TabBarIndicatorSize.tab,
      dividerColor: Palette.divider,
      labelStyle: TextStyle(fontWeight: FontWeight.w500, fontSize: 14),
      unselectedLabelStyle: TextStyle(fontWeight: FontWeight.w500, fontSize: 14),
    ),
    listTileTheme: const ListTileThemeData(iconColor: Palette.textFaint),
    iconTheme: const IconThemeData(color: Palette.textMuted, size: 20),
    progressIndicatorTheme: const ProgressIndicatorThemeData(color: Palette.blue),
    snackBarTheme: SnackBarThemeData(
      behavior: SnackBarBehavior.floating,
      backgroundColor: Palette.text,
      elevation: 0,
      actionTextColor: Palette.sky,
      contentTextStyle: const TextStyle(color: Colors.white),
      shape: rounded8,
    ),
    bottomSheetTheme: const BottomSheetThemeData(
      backgroundColor: Colors.white,
      surfaceTintColor: Colors.transparent,
      showDragHandle: true,
      dragHandleColor: Palette.divider,
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.vertical(top: Radius.circular(16))),
    ),
    dialogTheme: DialogThemeData(
      backgroundColor: Colors.white,
      surfaceTintColor: Colors.transparent,
      elevation: 0,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(16),
        side: const BorderSide(color: Palette.divider),
      ),
      titleTextStyle: const TextStyle(fontSize: 18, fontWeight: FontWeight.w500, color: Palette.text),
    ),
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
