import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:yuva_owner/main.dart';
import 'package:yuva_owner/owner_api.dart';
import 'package:yuva_owner/theme.dart';

void main() {
  for (final action in ['sign out', 'login rejection', 'session rejection', 'shop', 'server']) {
    testWidgets('Password masking resets after $action', (tester) async {
      await tester.pumpWidget(MaterialApp(
        theme: buildYuvaTheme(Brightness.light),
        home: Owner(transport: (method, path, data) async {
          if (method == 'POST') {
            if (action == 'login rejection') throw const SessionRejected();
            return {'access_token': 'test'};
          }
          if (method == 'DELETE') return {};
          if (action == 'session rejection') throw const SessionRejected();
          return {'shop_id': 'demo', 'revision': 0, 'payload': null};
        }),
      ));
      await tester.pumpAndSettle();
      final inputs = find.byType(TextField);
      TextField password() => tester.widget<TextField>(inputs.last);
      await tester.enterText(inputs.last, 'synthetic');
      await tester.tap(find.byTooltip('Show password'));
      await tester.pumpAndSettle();
      expect(password().obscureText, isFalse);
      if (action == 'shop' || action == 'server') {
        await tester.enterText(inputs.at(action == 'server' ? 0 : 1), 'other');
        await tester.pumpAndSettle();
      } else {
        await tester.tap(find.text('Sign in'));
        await tester.pumpAndSettle();
        if (action == 'sign out') {
          await tester.tap(find.text('Sign out'));
          await tester.pumpAndSettle();
        }
        expect(password().controller!.text, isEmpty);
      }
      expect(password().obscureText, isTrue);
      await tester.enterText(inputs.last, 'next-test');
      expect(password().obscureText, isTrue);
      expect(find.byTooltip('Show password'), findsOneWidget);
    });
  }

  testWidgets('Burgundy/cream light and dark themes and toggle work', (
    tester,
  ) async {
    await tester.pumpWidget(const YuvaOwnerApp());
    await tester.pumpAndSettle();

    MaterialApp appWidget() =>
        tester.widget<MaterialApp>(find.byType(MaterialApp));

    expect(appWidget().theme?.colorScheme.primary, const Color(0xFF731626));
    expect(appWidget().theme?.colorScheme.surface, const Color(0xFFFAF6F0));
    expect(
      appWidget().darkTheme?.colorScheme.primary,
      const Color(0xFFE58A99),
    );
    expect(
      appWidget().darkTheme?.colorScheme.surface,
      const Color(0xFF171213),
    );
    expect(appWidget().themeMode, ThemeMode.system);

    await tester.tap(find.byTooltip('Switch theme'));
    await tester.pumpAndSettle();
    expect(appWidget().themeMode, ThemeMode.light);

    await tester.tap(find.byTooltip('Switch theme'));
    await tester.pumpAndSettle();
    expect(appWidget().themeMode, ThemeMode.dark);

    await tester.tap(find.byTooltip('Switch theme'));
    await tester.pumpAndSettle();
    expect(appWidget().themeMode, ThemeMode.system);
  });

  testWidgets('Sign-in has accessible touch targets and password toggle', (
    tester,
  ) async {
    await tester.pumpWidget(
      MaterialApp(
        theme: buildYuvaTheme(Brightness.light),
        home: const Owner(),
      ),
    );
    await tester.pumpAndSettle();

    final signInSize = tester.getSize(find.widgetWithText(FilledButton, 'Sign in'));
    expect(signInSize.height, greaterThanOrEqualTo(48));

    final passwordFieldBefore = tester
        .widgetList<TextField>(find.byType(TextField))
        .last;
    expect(passwordFieldBefore.obscureText, isTrue);

    await tester.tap(find.byTooltip('Show password'));
    await tester.pumpAndSettle();

    final passwordFieldAfter = tester
        .widgetList<TextField>(find.byType(TextField))
        .last;
    expect(passwordFieldAfter.obscureText, isFalse);
  });

  testWidgets('Freshness, empty states, and filter reset work', (
    tester,
  ) async {
    var mode = 'empty_report';
    await tester.pumpWidget(
      MaterialApp(
        theme: buildYuvaTheme(Brightness.light),
        home: Owner(
          transport: (method, path, data) async {
            if (method == 'POST') return {'access_token': 'tok'};
            if (mode == 'empty_report') {
              return {'shop_id': 'demo', 'revision': 0, 'payload': null};
            }
            if (mode == 'empty_lists') {
              return {
                'shop_id': 'demo',
                'revision': 1,
                'payload': {
                  'captured_at': '2026-12-21T10:48:11+00:00',
                  'products': [],
                  'sales': [],
                },
              };
            }
            if (mode == 'offline') {
              throw const SocketException('offline');
            }
            return jsonDecode(File('test/owner1.json').readAsStringSync())
                as Map;
          },
        ),
      ),
    );

    await tester.tap(find.text('Sign in'));
    await tester.pumpAndSettle();
    expect(find.text('No reports synced yet.'), findsOneWidget);

    mode = 'empty_lists';
    await tester.tap(find.text('Refresh'));
    await tester.pumpAndSettle();
    expect(find.text('No sales recorded.'), findsOneWidget);
    expect(find.text('No stock items.'), findsOneWidget);
    expect(find.text('15s'), findsOneWidget);
    expect(find.text('HTTPS'), findsOneWidget);

    mode = 'data';
    await tester.tap(find.text('Refresh'));
    await tester.pumpAndSettle();
    expect(find.text('USB cable'), findsOneWidget);

    await tester.enterText(find.byKey(const ValueKey('stock-search')), 'xyz');
    await tester.pumpAndSettle();
    expect(find.text('No matching products.'), findsOneWidget);
    expect(find.text('Reset filters'), findsOneWidget);

    await tester.tap(find.text('Reset filters'));
    await tester.pumpAndSettle();
    expect(find.text('USB cable'), findsOneWidget);

    mode = 'offline';
    await tester.tap(find.text('Refresh'));
    await tester.pumpAndSettle();
    expect(find.text('Cached'), findsOneWidget);
    expect(find.textContaining('Refresh failed'), findsOneWidget);
  });

  testWidgets('Renders cleanly on compact phone and tablet viewports', (
    tester,
  ) async {
    final snapshot =
        jsonDecode(File('test/owner1.json').readAsStringSync()) as Map;

    for (final size in [const Size(360, 640), const Size(900, 700)]) {
      tester.view.physicalSize = size;
      tester.view.devicePixelRatio = 1.0;

      await tester.pumpWidget(
        MaterialApp(
          theme: buildYuvaTheme(Brightness.dark),
          home: Owner(
            key: ValueKey(size),
            transport: (method, path, data) async {
              if (method == 'POST') return {'access_token': 'tok'};
              return snapshot;
            },
          ),
        ),
      );
      await tester.pumpAndSettle();
      await tester.tap(find.text('Sign in'));
      await tester.pumpAndSettle();

      expect(find.text('USB cable'), findsOneWidget);
      expect(tester.takeException(), isNull);
    }

    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
  });
}
