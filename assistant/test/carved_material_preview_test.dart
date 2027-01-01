import 'dart:io';
import 'dart:ui' as ui;
import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:yuva_owner/business_browser.dart';
import 'package:yuva_owner/theme.dart';
import 'package:yuva_owner/main.dart' show Owner;

void main() {
  setUpAll(() async {
    final font = Platform.environment['KANAKKU_PREVIEW_FONT'];
    if (font != null) {
      final bytes = await File(font).readAsBytes();
      await (FontLoader('Roboto')..addFont(Future.value(ByteData.sublistView(bytes)))).load();
      final icons = await File('${File(font).parent.path}/materialicons-regular.otf').readAsBytes();
      await (FontLoader('MaterialIcons')..addFont(Future.value(ByteData.sublistView(icons)))).load();
    }
  });
  testWidgets('material business views render at phone and desktop sizes', (tester) async {
    final previousShadows = debugDisableShadows;
    debugDisableShadows = false;
    addTearDown(() => debugDisableShadows = previousShadows);
    final boundary = GlobalKey();
    for (final size in [const Size(390, 844), const Size(1024, 700)]) {
      tester.view.physicalSize = size;
      tester.view.devicePixelRatio = 1;
      for (final palette in [AssistantPalette.traditionalWood, AssistantPalette.stonedWood]) {
        final texture = await tester.runAsync(() async {
          final file = File(palette == AssistantPalette.stonedWood
              ? 'assets/materials/stoned.png' : 'assets/materials/traditional.png');
          final codec = await ui.instantiateImageCodec(await file.readAsBytes());
          final frame = await codec.getNextFrame();
          codec.dispose();
          return frame.image;
        });
        await tester.pumpWidget(RepaintBoundary(key: boundary, child: MaterialApp(
          debugShowCheckedModeBanner: false,
          theme: buildYuvaTheme(Brightness.light, palette: palette),
          builder: (context, child) => Stack(fit: StackFit.expand, children: [
            RawImage(image: texture, fit: BoxFit.cover),
            child!,
          ]),
          home: BusinessBrowser(request: (method, path, [body]) async => {}),
        )));
        await tester.pumpAndSettle();
        expect(find.text('Business records'), findsOneWidget);
        expect(find.text('Stock and lots'), findsOneWidget);
        expect(tester.takeException(), isNull);
        final directory = Platform.environment['KANAKKU_THEME_PREVIEW_DIR'];
        if (directory != null) {
          await tester.runAsync(() async {
            final render = boundary.currentContext!.findRenderObject()! as RenderRepaintBoundary;
            final image = await render.toImage();
            final bytes = await image.toByteData(format: ui.ImageByteFormat.png);
            await File('$directory/${palette.name}-business-${size.width.toInt()}.png')
                .writeAsBytes(bytes!.buffer.asUint8List());
            image.dispose();
          });
        }
        await tester.pumpWidget(RepaintBoundary(key: boundary, child: MaterialApp(
          debugShowCheckedModeBanner: false,
          theme: buildYuvaTheme(Brightness.light, palette: palette),
          builder: (context, child) => Stack(fit: StackFit.expand, children: [
            RawImage(image: texture, fit: BoxFit.cover),
            child!,
          ]),
          home: Owner(palette: palette),
        )));
        await tester.pumpAndSettle();
        expect(find.text('Owner Sign In'), findsOneWidget);
        if (directory != null) {
          await tester.runAsync(() async {
            final render = boundary.currentContext!.findRenderObject()! as RenderRepaintBoundary;
            final image = await render.toImage();
            final bytes = await image.toByteData(format: ui.ImageByteFormat.png);
            await File('$directory/${palette.name}-login-${size.width.toInt()}.png')
                .writeAsBytes(bytes!.buffer.asUint8List());
            image.dispose();
          });
        }
        await tester.pumpWidget(const SizedBox.shrink());
        texture?.dispose();
      }
    }
    tester.view.resetPhysicalSize();
    tester.view.resetDevicePixelRatio();
  });
}
