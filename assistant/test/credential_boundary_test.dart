import 'dart:async';
import 'dart:convert';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:yuva_owner/command_center.dart';

void main() {
  testWidgets('Changing server drops old password and device proof', (tester) async {
    var server = 1;
    await tester.pumpWidget(MaterialApp(home: CommandCenter(
      profileLoader: () async => jsonEncode({
        'version': 1, 'purpose': 'owner-command', 'url': 'https://192.168.1.$server:18768',
        'cert': '-----BEGIN CERTIFICATE-----\nfixture', 'device_id': 'synthetic',
      }),
      request: (_, _, _, _) async => throw StateError('No request expected'),
    )));
    final choose = find.text('Open owner server profile');
    await tester.tap(choose);
    await tester.pumpAndSettle();
    final inputs = find.byType(TextField);
    for (var i = 0; i < 3; i++) {
      await tester.enterText(inputs.at(i), 'fixture');
    }
    server++;
    await tester.ensureVisible(choose);
    await tester.tap(choose);
    await tester.pumpAndSettle();
    for (final field in tester.widgetList<TextField>(inputs)) {
      expect(field.controller!.text, isEmpty);
    }
    expect(find.textContaining('192.168.1.2'), findsOneWidget);
  });

  testWidgets('Sign out hides data while DELETE is pending', (tester) async {
    final pending = Completer<Map>();
    await tester.pumpWidget(MaterialApp(home: CommandCenter(
      profileLoader: () async => jsonEncode({
        'version': 1, 'purpose': 'owner-command', 'url': 'https://192.168.1.4:18768',
        'cert': '-----BEGIN CERTIFICATE-----\nfixture', 'device_id': 'synthetic',
      }),
      request: (method, path, token, body) async {
        if (method == 'DELETE') {
          expect(token, 'fixture');
          return pending.future;
        }
        if (method == 'POST') return {'access_token': 'fixture'};
        return {
          'captured_at': '2026-12-31T13:00:00Z', 'registered_counters': [],
          'sessions': [], 'checks': [],
        };
      },
    )));
    await tester.tap(find.text('Open owner server profile'));
    await tester.pumpAndSettle();
    await tester.ensureVisible(find.text('Owner sign in'));
    await tester.tap(find.text('Owner sign in'));
    await tester.pumpAndSettle();
    await tester.ensureVisible(find.text('Sign out'));
    await tester.tap(find.text('Sign out'));
    await tester.pump();
    expect(find.text('Browse business records'), findsNothing);
    expect(find.text('Owner sign in'), findsOneWidget);
    pending.completeError(const FormatException());
    await tester.pumpAndSettle();
    expect(find.textContaining('not confirmed'), findsOneWidget);
  });
}
