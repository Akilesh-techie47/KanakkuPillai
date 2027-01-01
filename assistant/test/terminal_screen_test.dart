import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:yuva_owner/terminal_screen.dart';

class MemoryStore implements PendingStore {
  String? value;
  @override
  Future<String?> read() async => value;
  @override
  Future<void> write(String data) async { value = data; }
  @override
  Future<void> clear() async { value = null; }
}

void main() {
  testWidgets('tracked item requires a selected lot', (tester) async {
    await tester.pumpWidget(MaterialApp(home: TerminalScreen(
      server: 'https://192.168.1.4:18768', store: MemoryStore(),
      send: (method, path, token, body) async {
        if (path == '/session') return {'access_token': 'fixture'};
        if (path == '/terminal/v1/catalog') {
          return {'items': [
            {'product_id': 1, 'item_type': 'product', 'name': 'Batch fixture',
              'code': '123', 'quantity': 2, 'tracking': 'batch'},
          ]};
        }
        if (path == '/terminal/v1/lots') {
          return {'mode': 'batch', 'lots': [{'id': 7, 'label': 'Lot A', 'quantity': 2}]};
        }
        return {};
      },
    )));
    final fields = find.byType(TextField);
    for (var i = 0; i < 4; i++) {
      await tester.enterText(fields.at(i), ['c1', 'owner', 'fixture', 'token'][i]);
    }
    final login = find.text('Sign in to terminal');
    await tester.ensureVisible(login);
    await tester.pumpAndSettle();
    await tester.tap(login);
    await tester.pumpAndSettle();
    await tester.tap(find.byIcon(Icons.add_circle_outline));
    await tester.pumpAndSettle();
    await tester.tap(find.textContaining('Lot A'));
    await tester.pumpAndSettle();
    expect(find.textContaining('Lot A'), findsOneWidget);
  });

  testWidgets('failed commit retains exact request for safe retry', (tester) async {
    final store = MemoryStore();
    final commits = <Map>[];
    final item = {'product_id': 1, 'item_type': 'product', 'name': 'Fixture',
      'code': '123', 'quantity': 2};
    await tester.pumpWidget(MaterialApp(home: TerminalScreen(
      server: 'https://192.168.1.4:18768', store: store,
      send: (method, path, token, body) async {
        if (path == '/session') return {'access_token': 'fixture'};
        if (path == '/terminal/v1/catalog') return {'items': [item]};
        if (path == '/terminal/v1/quote') {
          return {
            'items': [{...item, 'quantity': 1, 'expected_paise': 100,
              'expected_tax_rate': 0}], 'total_paise': 100,
            'discount_paise': 0, 'gst_paise': 0,
          };
        }
        if (path == '/terminal/v1/commit') {
          commits.add(Map.from(body!));
          if (commits.length == 1) {
            throw Exception('connection lost');
          }
          return {'bill_id': 1, 'bill_no': '2026-1', 'total_amount': 1};
        }
        return {};
      },
    )));
    Future<void> tap(String label) async {
      final finder = find.text(label);
      await tester.ensureVisible(finder);
      await tester.pumpAndSettle();
      await tester.tap(finder);
      await tester.pumpAndSettle();
    }
    final fields = find.byType(TextField);
    for (var i = 0; i < 4; i++) {
      await tester.enterText(fields.at(i), ['c1', 'owner', 'fixture', 'fixture-token'][i]);
    }
    await tap('Sign in to terminal');
    await tester.tap(find.byIcon(Icons.add_circle_outline));
    await tester.pumpAndSettle();
    await tap('Get server quote');
    await tap('Review and finalize');
    await tap('Finalize');
    expect(store.value, isNotNull);
    await tap('Retry same bill');
    expect(commits.length, 2);
    expect(commits.first, commits.last);
    expect(store.value, isNull);
    expect(find.textContaining('Receipt 2026-1'), findsOneWidget);
  });
}
