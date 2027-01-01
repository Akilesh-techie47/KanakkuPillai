import 'package:material_ui/material_ui.dart';
import 'dart:math' as math;
import 'theme_materials.dart';

/// Semantic colors that adapt to light and dark burgundy/cream themes.
@immutable
class YuvaColors extends ThemeExtension<YuvaColors> {
  const YuvaColors({
    required this.success,
    required this.onSuccess,
    required this.successContainer,
    required this.warning,
    required this.warningContainer,
    required this.danger,
    required this.dangerContainer,
    required this.heroStart,
    required this.heroEnd,
    required this.onHero,
    required this.cardBorder,
    required this.mutedSurface,
  });

  final Color success;
  final Color onSuccess;
  final Color successContainer;
  final Color warning;
  final Color warningContainer;
  final Color danger;
  final Color dangerContainer;
  final Color heroStart;
  final Color heroEnd;
  final Color onHero;
  final Color cardBorder;
  final Color mutedSurface;

  static const light = YuvaColors(
    success: Color(0xFF1B6B42),
    onSuccess: Color(0xFFFFFFFF),
    successContainer: Color(0xFFE4F4EB),
    warning: Color(0xFF94560F),
    warningContainer: Color(0xFFFEF1DF),
    danger: Color(0xFFA61E2B),
    dangerContainer: Color(0xFFFDE8EA),
    heroStart: Color(0xFF6B1222),
    heroEnd: Color(0xFF8C1D32),
    onHero: Color(0xFFFFF8F2),
    cardBorder: Color(0xFFDCD0C0),
    mutedSurface: Color(0xFFF2EAE0),
  );

  static const dark = YuvaColors(
    success: Color(0xFF72D69E),
    onSuccess: Color(0xFF0A2E1B),
    successContainer: Color(0xFF173826),
    warning: Color(0xFFF3BA6B),
    warningContainer: Color(0xFF3A2710),
    danger: Color(0xFFF48D96),
    dangerContainer: Color(0xFF42171D),
    heroStart: Color(0xFF4B0D19),
    heroEnd: Color(0xFF6B1526),
    onHero: Color(0xFFFFF4EC),
    cardBorder: Color(0xFF473A3C),
    mutedSurface: Color(0xFF282022),
  );

  @override
  YuvaColors copyWith({
    Color? success,
    Color? onSuccess,
    Color? successContainer,
    Color? warning,
    Color? warningContainer,
    Color? danger,
    Color? dangerContainer,
    Color? heroStart,
    Color? heroEnd,
    Color? onHero,
    Color? cardBorder,
    Color? mutedSurface,
  }) {
    return YuvaColors(
      success: success ?? this.success,
      onSuccess: onSuccess ?? this.onSuccess,
      successContainer: successContainer ?? this.successContainer,
      warning: warning ?? this.warning,
      warningContainer: warningContainer ?? this.warningContainer,
      danger: danger ?? this.danger,
      dangerContainer: dangerContainer ?? this.dangerContainer,
      heroStart: heroStart ?? this.heroStart,
      heroEnd: heroEnd ?? this.heroEnd,
      onHero: onHero ?? this.onHero,
      cardBorder: cardBorder ?? this.cardBorder,
      mutedSurface: mutedSurface ?? this.mutedSurface,
    );
  }

  @override
  YuvaColors lerp(ThemeExtension<YuvaColors>? other, double t) {
    if (other is! YuvaColors) return this;
    return YuvaColors(
      success: Color.lerp(success, other.success, t)!,
      onSuccess: Color.lerp(onSuccess, other.onSuccess, t)!,
      successContainer:
          Color.lerp(successContainer, other.successContainer, t)!,
      warning: Color.lerp(warning, other.warning, t)!,
      warningContainer:
          Color.lerp(warningContainer, other.warningContainer, t)!,
      danger: Color.lerp(danger, other.danger, t)!,
      dangerContainer: Color.lerp(dangerContainer, other.dangerContainer, t)!,
      heroStart: Color.lerp(heroStart, other.heroStart, t)!,
      heroEnd: Color.lerp(heroEnd, other.heroEnd, t)!,
      onHero: Color.lerp(onHero, other.onHero, t)!,
      cardBorder: Color.lerp(cardBorder, other.cardBorder, t)!,
      mutedSurface: Color.lerp(mutedSurface, other.mutedSurface, t)!,
    );
  }
}

enum AssistantPalette {
  classic, paper, ink, ezhuththaani, chalkwood, traditionalWood, stonedWood,
  desktopLight, desktopDark, burgundy, midnight, slateIndigo, forestTeal, assistantClassicDark,
  blackboardChalk
}

// Canonical IDs match the desktop preset registry. Existing enum names stay stable.
const themeCatalog = <String, AssistantPalette>{
  'assistant_classic': AssistantPalette.classic,
  'assistant_classic_dark': AssistantPalette.assistantClassicDark,
  'light': AssistantPalette.desktopLight, 'dark': AssistantPalette.desktopDark,
  'burgundy': AssistantPalette.burgundy, 'midnight': AssistantPalette.midnight,
  'slate_indigo': AssistantPalette.slateIndigo, 'forest_teal': AssistantPalette.forestTeal,
  'paper': AssistantPalette.paper, 'ink': AssistantPalette.ink,
  'ezhuththaani': AssistantPalette.ezhuththaani, 'chalkwood': AssistantPalette.chalkwood,
  'traditional_wood': AssistantPalette.traditionalWood, 'stoned_wood': AssistantPalette.stonedWood,
  'blackboard_chalk': AssistantPalette.blackboardChalk,
};

bool isBlackboardPalette(AssistantPalette palette) => palette == AssistantPalette.blackboardChalk;

bool isCatalogCounterpart(AssistantPalette palette) =>
    materialSwatches.containsKey(themeCatalog.entries.firstWhere((e) => e.value == palette).key);

bool isWoodPalette(AssistantPalette palette) =>
    palette == AssistantPalette.ezhuththaani || palette == AssistantPalette.chalkwood ||
    isCarvedWoodPalette(palette);

bool isCarvedWoodPalette(AssistantPalette palette) =>
    palette == AssistantPalette.traditionalWood || palette == AssistantPalette.stonedWood;

MaterialSwatch _swatch(AssistantPalette palette) => materialSwatches[
    themeCatalog.entries.firstWhere((e) => e.value == palette).key]!;

/// Material grain is decorative and stays behind solid cards and input surfaces.
class CarvedWoodPainter extends CustomPainter {
  const CarvedWoodPainter(this.palette);
  final AssistantPalette palette;

  @override
  void paint(Canvas canvas, Size size) {
    if (size.isEmpty) return;
    final s = _swatch(palette);
    final stone = palette == AssistantPalette.stonedWood;
    final bounds = Offset.zero & size;
    final p = Paint()..shader = LinearGradient(
      begin: Alignment.topLeft, end: Alignment.bottomRight,
      colors: [Color.lerp(s.background, s.grainLight, .32)!, s.background,
        Color.lerp(s.background, s.grain, .32)!],
    ).createShader(bounds);
    canvas.drawRect(bounds, p);
    p.shader = null;
    p..style = PaintingStyle.stroke..strokeWidth = stone ? .9 : .7;
    final random = math.Random(47);
    double y = 0;
    for (var i = 0; y < size.height; i++) {
      y += (stone ? 3 : 2) + random.nextDouble() * (stone ? 4 : 3);
      final path = Path()..moveTo(0, y);
      for (double x = 10; x <= size.width + 10; x += 10) {
        final knot = math.exp(-math.pow((x - size.width * .78) / 65, 2));
        path.lineTo(x, y + math.sin(x / (stone ? 26 : 90) + i * 1.7) *
            (stone ? 2.3 : 1.2) + math.sin(x / 43 + i * .6) +
            knot * math.sin(y / 12) * (stone ? 5 : 3));
      }
      p.color = Color.lerp(s.background, (i.isEven ? s.grain : s.grainLight) ?? s.edge, .7)!;
      canvas.drawPath(path, p);
    }
    if (stone) {
      p..style = PaintingStyle.fill..color = s.grainLight ?? s.edge;
      for (var i = 0; i < size.width * size.height / 360; i++) {
        final x = random.nextDouble() * size.width;
        final y = random.nextDouble() * size.height;
        canvas.drawOval(Rect.fromCenter(center: Offset(x, y),
            width: 1 + random.nextDouble() * 4, height: .5 + random.nextDouble()), p);
      }
      p.style = PaintingStyle.stroke;
      p..color = s.edge.withValues(alpha: .55)..strokeWidth = 1.1;
      for (var i = 0; i < size.width * size.height / 22000; i++) {
        final x = random.nextDouble() * size.width;
        final y = random.nextDouble() * size.height;
        final crack = Path()..moveTo(x, y)
          ..lineTo(x + 9, y + 3)..lineTo(x + 15, y + 2)
          ..lineTo(x + 25, y + 8)..lineTo(x + 34, y + 7);
        canvas.drawPath(crack, p);
      }
    }
  }

  @override
  bool shouldRepaint(CarvedWoodPainter oldDelegate) => oldDelegate.palette != palette;
}

/// A restrained bevel, drawn inside the outline to preserve touch geometry.
class CarvedBorder extends OutlinedBorder {
  const CarvedBorder({required this.highlight, required this.shadow, this.recessed = false, super.side});
  final Color highlight, shadow;
  final bool recessed;

  RoundedRectangleBorder get _shape => RoundedRectangleBorder(
      borderRadius: BorderRadius.circular(10), side: side);

  @override
  CarvedBorder copyWith({BorderSide? side}) => CarvedBorder(
      highlight: highlight, shadow: shadow, recessed: recessed, side: side ?? this.side);
  @override
  CarvedBorder scale(double t) => copyWith(side: side.scale(t));
  @override
  Path getInnerPath(Rect rect, {TextDirection? textDirection}) =>
      _shape.getInnerPath(rect, textDirection: textDirection);
  @override
  Path getOuterPath(Rect rect, {TextDirection? textDirection}) =>
      _shape.getOuterPath(rect, textDirection: textDirection);
  @override
  void paint(Canvas canvas, Rect rect, {TextDirection? textDirection}) {
    if (rect.shortestSide < 12) return;
    final rim = RRect.fromRectAndRadius(rect.deflate(.8), const Radius.circular(10));
    final bevel = Paint()
      ..style = PaintingStyle.stroke
      ..strokeWidth = 1.6
      ..shader = LinearGradient(
        begin: Alignment.topLeft, end: Alignment.bottomRight,
        colors: recessed
          ? [shadow, shadow, highlight, highlight]
          : [Color.lerp(highlight, Colors.white, .16)!, highlight,
            shadow, Color.lerp(shadow, highlight, .12)!],
        stops: const [0, .35, .64, 1],
      ).createShader(rect);
    canvas.save();
    canvas.clipRRect(rim);
    canvas.drawRRect(rim.deflate(1), bevel);
    final lip = Paint()..style = PaintingStyle.stroke..strokeWidth = .7
      ..color = shadow.withValues(alpha: .35);
    canvas.drawRRect(rim.deflate(2.5), lip);
    final sheen = Paint()..shader = LinearGradient(
      begin: Alignment.topCenter, end: Alignment.bottomCenter,
      colors: [Colors.white.withValues(alpha: .13), Colors.transparent,
        Colors.black.withValues(alpha: .08)],
    ).createShader(rect);
    canvas.drawRRect(rim.deflate(5), sheen);
    canvas.restore();
  }
}

class CarvedInputBorder extends OutlineInputBorder {
  const CarvedInputBorder({required this.light, required this.dark, super.borderSide,
    super.borderRadius});
  final Color light, dark;

  @override
  CarvedInputBorder copyWith({BorderSide? borderSide, BorderRadius? borderRadius,
      double? gapPadding}) => CarvedInputBorder(
    light: light, dark: dark, borderSide: borderSide ?? this.borderSide,
    borderRadius: borderRadius ?? this.borderRadius, 
  );

  @override
  void paint(Canvas canvas, Rect rect, {double? gapStart, double gapExtent = 0,
      double gapPercentage = 0, TextDirection? textDirection}) {
    super.paint(canvas, rect, gapStart: gapStart, gapExtent: gapExtent,
      gapPercentage: gapPercentage, textDirection: textDirection);
    if (rect.shortestSide < 12) return;
    canvas.save();
    canvas.clipRRect(borderRadius.toRRect(rect.deflate(1)));
    final paint = Paint()..style = PaintingStyle.stroke..strokeWidth = 3
      ..shader = LinearGradient(begin: Alignment.topLeft, end: Alignment.bottomRight,
        colors: [dark.withValues(alpha: .8), Colors.transparent, light.withValues(alpha: .85)],
        stops: const [0, .52, 1]).createShader(rect);
    canvas.drawRRect(borderRadius.toRRect(rect.deflate(3)), paint);
    canvas.restore();
  }
}

/// Decorative grain lives behind solid content surfaces.
class WoodGrainPainter extends CustomPainter {
  const WoodGrainPainter(this.palette);
  final AssistantPalette palette;

  @override
  void paint(Canvas canvas, Size size) {
    final chalk = palette == AssistantPalette.chalkwood;
    final base = chalk ? const Color(0xFF352318) : const Color(0xFFE6C694);
    final line = chalk ? const Color(0xFF412B1D) : const Color(0xFFD5AE78);
    canvas.drawRect(Offset.zero & size, Paint()..color = base);
    final paint = Paint()..color = line..style = PaintingStyle.stroke..strokeWidth = .8;
    for (int i = 0; i * 7 < size.height; i++) {
      final y = 3 + i * 7 + math.sin(i * 1.7) * 1.5;
      final path = Path()..moveTo(0, y);
      for (double x = 24; x <= size.width + 24; x += 24) {
        final knot = math.exp(-math.pow((x - size.width * .82) / 55, 2));
        path.lineTo(x, y + math.sin(x / 95 + y * .24) * 2.7
            + knot * math.sin(y / 14) * 5);
      }
      canvas.drawPath(path, paint);
    }
    if (size.width > 180 && size.height > 100) {
      final mark = Paint()
        ..color = chalk ? const Color(0xFF896D53) : const Color(0xFFAE8859)
        ..style = PaintingStyle.stroke
        ..strokeWidth = 1.2;
      final y = size.height - 12;
      final stylus = Path()
        ..moveTo(10, y)
        ..lineTo(39, y - 5)
        ..lineTo(45, y - 2)
        ..lineTo(39, y + 1)
        ..lineTo(10, y + 4)
        ..close();
      canvas.drawPath(stylus, mark);
      canvas.drawLine(Offset(45, y - 2), Offset(49, y - 2), mark);
      for (final x in [58.0, 70.0, 82.0, 94.0]) {
        canvas.drawLine(Offset(x - 3, y), Offset(x + 3, y), mark);
      }
      canvas.drawLine(Offset(58, y - 3), Offset(58, y + 3), mark);
      canvas.drawCircle(Offset(82, y - 3), 1, mark);
      canvas.drawCircle(Offset(82, y + 3), 1, mark);
      canvas.drawLine(Offset(91, y - 3), Offset(97, y + 3), mark);
      canvas.drawLine(Offset(91, y + 3), Offset(97, y - 3), mark);
    }
  }

  @override
  bool shouldRepaint(WoodGrainPainter oldDelegate) => oldDelegate.palette != palette;
}

/// A slightly irregular graphite outline, kept deterministic between frames.
class PencilBorder extends OutlinedBorder {
  const PencilBorder({this.ink = const Color(0xFF77746C), super.side});
  final Color ink;

  @override
  EdgeInsetsGeometry get dimensions => const EdgeInsets.all(2);

  @override
  Path getInnerPath(Rect rect, {TextDirection? textDirection}) =>
      getOuterPath(rect.deflate(2), textDirection: textDirection);

  @override
  Path getOuterPath(Rect r, {TextDirection? textDirection}) => Path()
    ..moveTo(r.left + 8, r.top + 1)
    ..lineTo(r.left + r.width * .48, r.top + 2)
    ..lineTo(r.right - 8, r.top + 1)
    ..quadraticBezierTo(r.right, r.top, r.right - 1, r.top + 9)
    ..lineTo(r.right - 2, r.bottom - 8)
    ..quadraticBezierTo(r.right, r.bottom, r.right - 9, r.bottom - 1)
    ..lineTo(r.left + r.width * .45, r.bottom - 2)
    ..lineTo(r.left + 8, r.bottom - 1)
    ..quadraticBezierTo(r.left, r.bottom, r.left + 1, r.bottom - 9)
    ..lineTo(r.left + 2, r.top + 8)
    ..quadraticBezierTo(r.left, r.top, r.left + 8, r.top + 1)
    ..close();

  @override
  void paint(Canvas canvas, Rect rect, {TextDirection? textDirection}) {
    final paint = Paint()
      ..color = ink
      ..style = PaintingStyle.stroke
      ..strokeWidth = 1.2;
    canvas.drawPath(getOuterPath(rect), paint);
    paint
      ..color = ink.withValues(alpha: .35)
      ..strokeWidth = .7;
    canvas.drawPath(getOuterPath(rect.deflate(2)), paint);
  }

  @override
  PencilBorder copyWith({BorderSide? side}) => PencilBorder(ink: ink, side: side ?? this.side);

  @override
  PencilBorder scale(double t) => PencilBorder(ink: ink, side: side.scale(t));
}

/// Two lightly broken chalk strokes, kept inside the control's hit area.
class ChalkBorder extends OutlinedBorder {
  const ChalkBorder({required this.ink, super.side});
  final Color ink;
  @override
  EdgeInsetsGeometry get dimensions => const EdgeInsets.all(2);
  @override
  Path getOuterPath(Rect rect, {TextDirection? textDirection}) =>
      const PencilBorder().getOuterPath(rect, textDirection: textDirection);
  @override
  Path getInnerPath(Rect rect, {TextDirection? textDirection}) =>
      getOuterPath(rect.deflate(2), textDirection: textDirection);
  @override
  void paint(Canvas canvas, Rect rect, {TextDirection? textDirection}) {
    if (rect.shortestSide < 12) return;
    final path = getOuterPath(rect);
    final paint = Paint()..style = PaintingStyle.stroke..strokeWidth = 1.2
      ..color = ink.withValues(alpha: .75);
    canvas.drawPath(path, paint);
    paint..strokeWidth = .8..color = ink.withValues(alpha: .42);
    for (final metric in getInnerPath(rect).computeMetrics()) {
      for (double x = 0; x < metric.length; x += 5) {
        canvas.drawPath(metric.extractPath(x, math.min(x + 2, metric.length)), paint);
      }
    }
  }
  @override
  ChalkBorder copyWith({BorderSide? side}) => ChalkBorder(ink: ink, side: side ?? this.side);
  @override
  ChalkBorder scale(double t) => ChalkBorder(ink: ink, side: side.scale(t));
}

class ChalkInputBorder extends OutlineInputBorder {
  const ChalkInputBorder({required super.borderSide, super.borderRadius});
  @override
  ChalkInputBorder copyWith({BorderSide? borderSide, BorderRadius? borderRadius, double? gapPadding}) =>
      ChalkInputBorder(borderSide: borderSide ?? this.borderSide, borderRadius: borderRadius ?? this.borderRadius);
  @override
  void paint(Canvas canvas, Rect rect, {double? gapStart, double gapExtent = 0,
      double gapPercentage = 0, TextDirection? textDirection}) {
    super.paint(canvas, rect, gapStart: gapStart, gapExtent: gapExtent,
      gapPercentage: gapPercentage, textDirection: textDirection);
    if (rect.shortestSide < 12 || gapExtent > 0) return;
    final path = Path()..addRRect(borderRadius.toRRect(rect.deflate(2.5)));
    final paint = Paint()..color = borderSide.color.withValues(alpha: .45)
      ..style = PaintingStyle.stroke..strokeWidth = .7;
    for (final metric in path.computeMetrics()) {
      for (double x = 0; x < metric.length; x += 5) {
        canvas.drawPath(metric.extractPath(x, math.min(x + 2, metric.length)), paint);
      }
    }
  }
}

ThemeData buildYuvaTheme(Brightness brightness,
    {AssistantPalette palette = AssistantPalette.classic}) {
  if (isCatalogCounterpart(palette)) return _catalogTheme(palette);
  if (isWoodPalette(palette)) return _woodTheme(palette);
  if (palette != AssistantPalette.classic) {
    final ink = palette == AssistantPalette.ink;
    final base = buildYuvaTheme(ink ? Brightness.dark : Brightness.light);
    final scheme = (ink ? const ColorScheme.dark() : const ColorScheme.light())
        .copyWith(
      primary: ink ? const Color(0xFFFFFFFF) : const Color(0xFF30302D),
      onPrimary: ink ? const Color(0xFF000000) : const Color(0xFFFFFFFF),
      primaryContainer: ink ? const Color(0xFF303030) : const Color(0xFFE3E0D6),
      onPrimaryContainer: ink ? const Color(0xFFFFFFFF) : const Color(0xFF20201E),
      secondary: ink ? const Color(0xFFDDDDDD) : const Color(0xFF45443F),
      onSecondary: ink ? const Color(0xFF000000) : const Color(0xFFFFFFFF),
      secondaryContainer: ink ? const Color(0xFF303030) : const Color(0xFFE3E0D6),
      onSecondaryContainer: ink ? const Color(0xFFFFFFFF) : const Color(0xFF20201E),
      surface: ink ? const Color(0xFF000000) : const Color(0xFFF9F7EF),
      onSurface: ink ? const Color(0xFFFFFFFF) : const Color(0xFF20201E),
      onSurfaceVariant: ink ? const Color(0xFFDDDDDD) : const Color(0xFF45443F),
      surfaceContainerLowest: ink ? const Color(0xFF000000) : const Color(0xFFFFFEF9),
      surfaceContainerLow: ink ? const Color(0xFF101010) : const Color(0xFFFFFEF9),
      surfaceContainer: ink ? const Color(0xFF191919) : const Color(0xFFF0EEE7),
      surfaceContainerHigh: ink ? const Color(0xFF282828) : const Color(0xFFE4E1D8),
      outline: ink ? const Color(0xFFAAAAAA) : const Color(0xFF77746C),
      outlineVariant: ink ? const Color(0xFF777777) : const Color(0xFFA09E95),
    );
    final colors = (ink ? YuvaColors.dark : YuvaColors.light).copyWith(
      heroStart: ink ? const Color(0xFF101010) : const Color(0xFF30302D),
      heroEnd: ink ? const Color(0xFF282828) : const Color(0xFF45443F),
      onHero: const Color(0xFFFFFFFF),
      cardBorder: scheme.outlineVariant,
      mutedSurface: scheme.surfaceContainer,
    );
    return base.copyWith(
      colorScheme: scheme,
      scaffoldBackgroundColor: scheme.surface,
      extensions: [colors],
      textTheme: ink ? base.textTheme : base.textTheme.apply(fontFamily: 'serif'),
      primaryTextTheme: ink ? base.primaryTextTheme
          : base.primaryTextTheme.apply(fontFamily: 'serif'),
      appBarTheme: AppBarTheme(
        backgroundColor: scheme.surface,
        foregroundColor: scheme.onSurface,
        elevation: 0,
      ),
      cardTheme: CardThemeData(
        color: scheme.surfaceContainerLow,
        elevation: 0,
        margin: EdgeInsets.zero,
        shape: ink
            ? RoundedRectangleBorder(
                borderRadius: BorderRadius.circular(12),
                side: BorderSide(color: scheme.outlineVariant))
            : const PencilBorder(),
      ),
    );
  }
  final isDark = brightness == Brightness.dark;
  final yuva = isDark ? YuvaColors.dark : YuvaColors.light;

  final colorScheme = isDark
      ? const ColorScheme.dark(
          primary: Color(0xFFE58A99),
          onPrimary: Color(0xFF4B0B17),
          primaryContainer: Color(0xFF5F1322),
          onPrimaryContainer: Color(0xFFFFD9DF),
          secondary: Color(0xFFD6B28E),
          onSecondary: Color(0xFF3A2714),
          secondaryContainer: Color(0xFF4F3822),
          onSecondaryContainer: Color(0xFFF7E4D0),
          surface: Color(0xFF171213),
          onSurface: Color(0xFFF5ECE7),
          surfaceContainerLowest: Color(0xFF120D0E),
          surfaceContainerLow: Color(0xFF211A1B),
          surfaceContainer: Color(0xFF2A2123),
          surfaceContainerHigh: Color(0xFF342A2C),
          onSurfaceVariant: Color(0xFFC8B9B6),
          outline: Color(0xFF6B5B5E),
          outlineVariant: Color(0xFF473A3C),
          error: Color(0xFFF48D96),
          onError: Color(0xFF4D0C14),
          errorContainer: Color(0xFF5E1620),
          onErrorContainer: Color(0xFFFFD9DD),
        )
      : const ColorScheme.light(
          primary: Color(0xFF731626),
          onPrimary: Color(0xFFFFFFFF),
          primaryContainer: Color(0xFFFAE2E6),
          onPrimaryContainer: Color(0xFF3F0812),
          secondary: Color(0xFF8A5F36),
          onSecondary: Color(0xFFFFFFFF),
          secondaryContainer: Color(0xFFF4E6D6),
          onSecondaryContainer: Color(0xFF35210D),
          surface: Color(0xFFFAF6F0),
          onSurface: Color(0xFF23191B),
          surfaceContainerLowest: Color(0xFFFFFFFF),
          surfaceContainerLow: Color(0xFFFFFFFF),
          surfaceContainer: Color(0xFFF3ECE2),
          surfaceContainerHigh: Color(0xFFEBE1D3),
          onSurfaceVariant: Color(0xFF5E4E50),
          outline: Color(0xFF9E8D86),
          outlineVariant: Color(0xFFDCD0C0),
          error: Color(0xFFA61E2B),
          onError: Color(0xFFFFFFFF),
          errorContainer: Color(0xFFFDE8EA),
          onErrorContainer: Color(0xFF4A0810),
        );

  return ThemeData(
    useMaterial3: true,
    brightness: brightness,
    colorScheme: colorScheme,
    scaffoldBackgroundColor: colorScheme.surface,
    extensions: [yuva],
    appBarTheme: AppBarTheme(
      backgroundColor: colorScheme.surface,
      foregroundColor: colorScheme.onSurface,
      elevation: 0,
      scrolledUnderElevation: 1,
      surfaceTintColor: colorScheme.primary,
      titleTextStyle: TextStyle(
        color: colorScheme.onSurface,
        fontSize: 20,
        fontWeight: FontWeight.w700,
        letterSpacing: -0.2,
      ),
    ),
    cardTheme: CardThemeData(
      color: colorScheme.surfaceContainerLow,
      elevation: 0,
      margin: EdgeInsets.zero,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(16),
        side: BorderSide(color: yuva.cardBorder),
      ),
    ),
    inputDecorationTheme: InputDecorationTheme(
      filled: true,
      fillColor: isDark ? colorScheme.surfaceContainer : colorScheme.surfaceContainerLowest,
      contentPadding: const EdgeInsets.symmetric(horizontal: 16, vertical: 14),
      border: OutlineInputBorder(
        borderRadius: BorderRadius.circular(12),
        borderSide: BorderSide(color: yuva.cardBorder),
      ),
      enabledBorder: OutlineInputBorder(
        borderRadius: BorderRadius.circular(12),
        borderSide: BorderSide(color: yuva.cardBorder),
      ),
      focusedBorder: OutlineInputBorder(
        borderRadius: BorderRadius.circular(12),
        borderSide: BorderSide(color: colorScheme.primary, width: 1.8),
      ),
    ),
    filledButtonTheme: FilledButtonThemeData(
      style: FilledButton.styleFrom(
        minimumSize: const Size(48, 48),
        padding: const EdgeInsets.symmetric(horizontal: 20, vertical: 12),
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
        textStyle: const TextStyle(fontWeight: FontWeight.w600, fontSize: 15),
      ),
    ),
    outlinedButtonTheme: OutlinedButtonThemeData(
      style: OutlinedButton.styleFrom(
        minimumSize: const Size(48, 48),
        padding: const EdgeInsets.symmetric(horizontal: 18, vertical: 12),
        side: BorderSide(color: colorScheme.outline),
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
        textStyle: const TextStyle(fontWeight: FontWeight.w600, fontSize: 15),
      ),
    ),
    textButtonTheme: TextButtonThemeData(
      style: TextButton.styleFrom(
        minimumSize: const Size(48, 48),
        padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(10)),
        textStyle: const TextStyle(fontWeight: FontWeight.w600),
      ),
    ),
    chipTheme: ChipThemeData(
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(10)),
      side: BorderSide(color: yuva.cardBorder),
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 8),
      labelStyle: TextStyle(
        color: colorScheme.onSurface,
        fontWeight: FontWeight.w600,
        fontSize: 13,
      ),
    ),
  );
}

ThemeData _woodTheme(AssistantPalette palette) {
  final chalk = palette == AssistantPalette.chalkwood;
  final base = buildYuvaTheme(chalk ? Brightness.dark : Brightness.light);
  final surface = chalk ? const Color(0xFF392A20) : const Color(0xFFFFF4DC);
  final panel = chalk ? const Color(0xFF453226) : const Color(0xFFF5E4C2);
  final text = chalk ? const Color(0xFFFFF4DE) : const Color(0xFF221B12);
  final muted = chalk ? const Color(0xFFE5D3B8) : const Color(0xFF51412E);
  final line = chalk ? const Color(0xFFC8AB88) : const Color(0xFF77552E);
  final accent = chalk ? const Color(0xFFF4D7A6) : const Color(0xFF62431F);
  final onAccent = chalk ? const Color(0xFF281B11) : const Color(0xFFFFFFFF);
  final scheme = base.colorScheme.copyWith(
    primary: accent, onPrimary: onAccent, secondary: accent, onSecondary: onAccent,
    primaryContainer: panel, onPrimaryContainer: text,
    secondaryContainer: panel, onSecondaryContainer: text,
    surface: surface, onSurface: text, onSurfaceVariant: muted,
    surfaceContainerLowest: surface, surfaceContainerLow: surface,
    surfaceContainer: panel, surfaceContainerHigh: panel,
    outline: line, outlineVariant: line,
  );
  final border = PencilBorder(ink: line);
  OutlineInputBorder input(Color color, double width) => OutlineInputBorder(
    borderRadius: BorderRadius.circular(10), borderSide: BorderSide(color: color, width: width));
  return base.copyWith(
    colorScheme: scheme,
    scaffoldBackgroundColor: Colors.transparent,
    textTheme: base.textTheme.apply(fontFamily: 'Roboto', bodyColor: text, displayColor: text),
    primaryTextTheme: base.primaryTextTheme.apply(fontFamily: 'Roboto', bodyColor: text, displayColor: text),
    appBarTheme: AppBarTheme(
      backgroundColor: surface, foregroundColor: text, elevation: 0,
      titleTextStyle: TextStyle(fontFamily: 'Roboto', color: text, fontSize: 20, fontWeight: FontWeight.w700),
    ),
    cardTheme: CardThemeData(color: surface, elevation: 0, margin: EdgeInsets.zero, shape: border),
    inputDecorationTheme: InputDecorationTheme(
      filled: true, fillColor: surface,
      contentPadding: const EdgeInsets.symmetric(horizontal: 16, vertical: 14),
      border: input(line, 1), enabledBorder: input(line, 1),
      focusedBorder: input(accent, 2.5),
      errorBorder: input(scheme.error, 2), focusedErrorBorder: input(scheme.error, 3),
      disabledBorder: input(line.withValues(alpha: .5), 1),
    ),
    filledButtonTheme: FilledButtonThemeData(style: FilledButton.styleFrom(
      backgroundColor: accent, foregroundColor: onAccent,
      minimumSize: const Size(48, 48), shape: border,
      textStyle: const TextStyle(fontFamily: 'Roboto', fontWeight: FontWeight.w600, fontSize: 15),
      disabledBackgroundColor: panel, disabledForegroundColor: muted,
    )),
    outlinedButtonTheme: OutlinedButtonThemeData(style: OutlinedButton.styleFrom(
      foregroundColor: text, minimumSize: const Size(48, 48), shape: border,
      side: BorderSide(color: line),
      textStyle: const TextStyle(fontFamily: 'Roboto', fontWeight: FontWeight.w600, fontSize: 15),
    )),
    textButtonTheme: TextButtonThemeData(style: TextButton.styleFrom(
      foregroundColor: text, minimumSize: const Size(48, 48),
      textStyle: const TextStyle(fontFamily: 'Roboto', fontWeight: FontWeight.w600, fontSize: 15),
    )),
  );
}

ThemeData _catalogTheme(AssistantPalette palette) {
  final s = _swatch(palette);
  final board = isBlackboardPalette(palette);
  final base = buildYuvaTheme(s.dark ? Brightness.dark : Brightness.light);
  final scheme = base.colorScheme.copyWith(
    primary: s.accent, onPrimary: s.onAccent, secondary: s.accent, onSecondary: s.onAccent,
    primaryContainer: s.panel, onPrimaryContainer: s.text,
    secondaryContainer: s.panel, onSecondaryContainer: s.text,
    surface: s.surface, onSurface: s.text, onSurfaceVariant: s.secondary,
    surfaceContainerLowest: s.surface, surfaceContainerLow: s.surface,
    surfaceContainer: s.panel, surfaceContainerHigh: s.panel,
    outline: s.edge, outlineVariant: s.edge,
  );
  final OutlinedBorder shape = board ? ChalkBorder(ink: s.edge)
      : isCarvedWoodPalette(palette)
      ? CarvedBorder(highlight: s.grainLight ?? s.surface, shadow: s.grain ?? s.edge,
          side: BorderSide(color: s.edge))
      : RoundedRectangleBorder(borderRadius: BorderRadius.circular(12), side: BorderSide(color: s.edge));
  OutlineInputBorder input(Color color, double width) => board
      ? ChalkInputBorder(borderRadius: BorderRadius.circular(10), borderSide: BorderSide(color: color, width: width))
      : isCarvedWoodPalette(palette)
      ? CarvedInputBorder(light: s.grainLight ?? s.edge, dark: s.grain ?? s.edge,
          borderRadius: BorderRadius.circular(10), borderSide: BorderSide(color: color, width: width))
      : OutlineInputBorder(borderRadius: BorderRadius.circular(10),
          borderSide: BorderSide(color: color, width: width));
  return base.copyWith(
    colorScheme: scheme,
    scaffoldBackgroundColor: isCarvedWoodPalette(palette) || board ? Colors.transparent : s.background,
    extensions: [(base.extension<YuvaColors>()!).copyWith(
      heroStart: s.dark ? s.surface : s.accent,
      heroEnd: s.dark ? s.panel : s.accent,
      onHero: s.dark ? s.text : s.onAccent,
      cardBorder: s.edge, mutedSurface: s.panel,
    )],
    textTheme: _catalogTextTheme(base.textTheme.apply(fontFamily: 'Roboto', bodyColor: s.text, displayColor: s.text), board),
    primaryTextTheme: base.primaryTextTheme.apply(fontFamily: 'Roboto', bodyColor: s.text, displayColor: s.text),
    appBarTheme: AppBarTheme(backgroundColor: isCarvedWoodPalette(palette) ? s.panel : s.surface,
      shape: isCarvedWoodPalette(palette) ? shape : null,
      foregroundColor: s.text, elevation: isCarvedWoodPalette(palette) ? 4 : 0,
      titleTextStyle: TextStyle(fontFamily: board ? 'KanakkuPillaiChalk' : 'Roboto', color: s.text, fontSize: 20, fontWeight: board ? FontWeight.w400 : FontWeight.w700)),
    cardTheme: CardThemeData(color: s.surface, elevation: isCarvedWoodPalette(palette) ? 5 : 0,
      margin: EdgeInsets.zero, shape: shape),
    inputDecorationTheme: InputDecorationTheme(filled: true, fillColor: s.surface,
      border: input(s.edge, 1), enabledBorder: input(s.edge, 1), focusedBorder: input(s.focus, 2.5),
      errorBorder: input(scheme.error, 2), focusedErrorBorder: input(scheme.error, 3),
      disabledBorder: input(s.edge, 1)),
    filledButtonTheme: FilledButtonThemeData(style: FilledButton.styleFrom(
      elevation: isCarvedWoodPalette(palette) ? 5 : null,
      backgroundColor: s.accent, foregroundColor: s.onAccent, minimumSize: const Size(48, 48),
      shape: shape, disabledBackgroundColor: s.panel, disabledForegroundColor: s.secondary,
      textStyle: const TextStyle(fontFamily: 'Roboto', fontWeight: FontWeight.w600, fontSize: 15))),
    outlinedButtonTheme: OutlinedButtonThemeData(style: OutlinedButton.styleFrom(
      foregroundColor: s.text, minimumSize: const Size(48, 48), shape: shape, side: BorderSide(color: s.edge),
      textStyle: const TextStyle(fontFamily: 'Roboto', fontWeight: FontWeight.w600, fontSize: 15))),
    textButtonTheme: TextButtonThemeData(style: TextButton.styleFrom(
      foregroundColor: s.text, minimumSize: const Size(48, 48),
      textStyle: const TextStyle(fontFamily: 'Roboto', fontWeight: FontWeight.w600, fontSize: 15))),
  );
}

TextTheme _catalogTextTheme(TextTheme base, bool board) {
  if (!board) return base;
  TextStyle? chalk(TextStyle? style) => style?.copyWith(
    fontFamily: 'KanakkuPillaiChalk', fontWeight: FontWeight.w400);
  return base.copyWith(
    displayLarge: chalk(base.displayLarge), displayMedium: chalk(base.displayMedium),
    displaySmall: chalk(base.displaySmall), headlineLarge: chalk(base.headlineLarge),
    headlineMedium: chalk(base.headlineMedium), headlineSmall: chalk(base.headlineSmall),
    titleLarge: chalk(base.titleLarge), titleMedium: chalk(base.titleMedium),
  );
}
