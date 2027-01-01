import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:yuva_owner/command_center.dart';

String profile(String url) => jsonEncode({
  'version': 1, 'purpose': 'owner-command', 'url': url,
  'cert': '-----BEGIN CERTIFICATE-----\nfixture',
  'device_id': 'test-phone',
});

void main() {
  test('owner profile rejects public, insecure and redirected origins', () {
    expect(parseCommandProfile(profile('https://192.168.1.4:18768'))['device_id'], 'test-phone');
    for (final url in [
      'http://192.168.1.4:18768', 'https://8.8.8.8:18768',
      'https://192.168.1.4:18768/other', 'https://user@192.168.1.4:18768',
    ]) {
      expect(() => parseCommandProfile(profile(url)), throwsFormatException);
    }
  });

  testWidgets('owner signs in and sees observed counters and checks', (tester) async {
    final calls = <String>[];
    await tester.pumpWidget(MaterialApp(home: CommandCenter(
      profileLoader: () async => profile('https://192.168.1.4:18768'),
      request: (method, path, token, body) async {
        calls.add('$method $path');
        if (path == '/session') return {'access_token': 'fixture-token'};
        expect(token, 'fixture-token');
        return {
          'captured_at': '2026-12-26T10:00:00Z',
          'registered_counters': [
            {'id': 'c1', 'label': 'Counter 1', 'section': 'Sales'},
          ],
          'sessions': [],
          'checks': [{'code': 'negative_product_stock', 'count': 1, 'reason': 'Review stock'}],
        };
      },
    )));
    await tester.tap(find.text('Open owner server profile'));
    await tester.pumpAndSettle();
    await tester.enterText(find.byType(TextField).first, 'owner');
    await tester.enterText(find.byType(TextField).at(1), 'fixture');
    await tester.enterText(find.byType(TextField).last, 'fixture-device-token');
    await tester.tap(find.text('Owner sign in'));
    await tester.pumpAndSettle();
    expect(calls, ['POST /session', 'GET /overview']);
    expect(find.text('Counter 1'), findsOneWidget);
    expect(find.textContaining('No sessions observed'), findsOneWidget);
    expect(find.textContaining('negative_product_stock'), findsOneWidget);
  });
}
