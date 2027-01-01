import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:yuva_owner/device_management.dart';

void main() {
  testWidgets('counter revocation submits version and owner confirmation', (tester) async {
    final changes = <Map>[];
    await tester.pumpWidget(MaterialApp(home: DeviceManagement(
      request: (method, path, [body]) async {
        if (method == 'GET') {
          return {'counters': [
            {'id': 'c1', 'label': 'Counter 1', 'section': 'Sales', 'active': 1, 'version': 2},
          ], 'devices': [], 'audit': []};
        }
        changes.add(Map.from(body!));
        return {'status': 'ok'};
      },
    )));
    await tester.pumpAndSettle();
    await tester.tap(find.byTooltip('Revoke counter'));
    await tester.pumpAndSettle();
    await tester.enterText(find.byType(TextField), 'fixture-password');
    await tester.tap(find.text('Confirm change'));
    await tester.pumpAndSettle();
    expect(changes.single['action'], 'revoke_counter');
    expect(changes.single['expected_version'], 2);
    expect(changes.single['target'], 'c1');
  });

  testWidgets('enrollment and counter registration are unavailable', (tester) async {
    await tester.pumpWidget(MaterialApp(home: DeviceManagement(request: (method, path, [body]) async {
      expect(method,'GET'); return {'counters': [], 'devices': [], 'audit': []};
    })));
    await tester.pumpAndSettle();
    expect(find.text('Enroll device'), findsNothing);
    expect(find.text('Register counter'), findsNothing);
  });
}
