import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:yuva_owner/main.dart';
import 'package:yuva_owner/report_guard.dart';

void main() {
  const payload = {'products': [], 'sales': []};
  const latest = {'shop_id': 'one', 'revision': 3, 'payload': payload};
  test('LAN and initial empty cloud responses remain supported', () {
    expect(checkedReport({'payload': payload}, null)['payload'], payload);
    expect(
      checkedReport({'revision': 0, 'payload': null}, null)['revision'],
      0,
    );
    expect(checkedReport(latest, latest), latest);
  });
  test('Reject missing, cross-shop and broken snapshots', () {
    for (final bad in [
      {...latest, 'shop_id': 'two'},
      {...latest, 'revision': 0, 'payload': null},
      {'shop_id': 'one', 'payload': payload},
      {
        ...latest,
        'payload': {
          'products': [null],
          'sales': [],
        },
      },
      {
        ...latest,
        'payload': {
          'products': [],
          'sales': [
            {'day': 'x', 'profit': 0, 'revenue': 'bad'},
          ],
        },
      },
    ]) {
      expect(() => checkedReport(bad, latest), throwsFormatException);
    }
  });
  testWidgets(
    'Late cloud result cannot replace recent stock and recovery works',
    (tester) async {
      final revisions = [3, 2, 4].iterator;
      await tester.pumpWidget(
        MaterialApp(
          home: Owner(
            transport: (method, path, data) async {
              if (method == 'POST') return {'access_token': 'fake'};
              revisions.moveNext();
              final rev = revisions.current;
              return {
                ...latest,
                'revision': rev,
                'payload': {
                  'products': [
                    {'name': 'Stock $rev', 'quantity': rev},
                  ],
                  'sales': [],
                },
              };
            },
          ),
        ),
      );
      await tester.tap(find.text('Sign in'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Refresh'));
      await tester.pumpAndSettle();
      expect(find.text('Stock 3'), findsOneWidget);
      expect(find.text('Stock 2'), findsNothing);
      expect(find.textContaining('Refresh failed'), findsOneWidget);
      await tester.tap(find.text('Refresh'));
      await tester.pumpAndSettle();
      expect(find.text('Stock 4'), findsOneWidget);
      expect(find.textContaining('Refresh failed'), findsNothing);
      await tester.pumpWidget(const SizedBox());
    },
  );
}
