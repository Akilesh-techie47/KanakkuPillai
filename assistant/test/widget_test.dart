import 'dart:convert';
import 'dart:io';

import 'package:material_ui/material_ui.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:yuva_owner/main.dart';

void main() {
  testWidgets('Recent sales expand on demand and reset after sign out', (
    tester,
  ) async {
    final snapshot =
        jsonDecode(File('test/owner1.json').readAsStringSync()) as Map;
    snapshot['payload']['sales'] = List.generate(
      4,
      (i) => {'day': 'Day $i', 'profit': 2, 'revenue': 10},
    );
    await tester.pumpWidget(
      MaterialApp(
        home: Owner(
          transport: (method, path, data) async {
            if (method == 'POST') return {'access_token': 'test'};
            return snapshot;
          },
        ),
      ),
    );
    Future<void> tap(String label) async {
      await tester.tap(find.text(label));
      await tester.pumpAndSettle();
    }

    await tap('Sign in');
    expect(find.text('Day 3'), findsOneWidget);
    expect(find.text('Day 0'), findsNothing);
    await tap('Show older sales');
    expect(find.text('Day 0'), findsOneWidget);
    await tap('Sign out');
    await tap('Sign in');
    expect(find.text('Day 0'), findsNothing);
  });
  testWidgets('Poll only while signed in and active', (tester) async {
    var reads = 0;
    await tester.pumpWidget(
      MaterialApp(
        home: Owner(
          transport: (method, path, data) async {
            if (method == 'POST') return {'access_token': 'test'};
            if (method == 'GET') reads++;
            return {};
          },
        ),
      ),
    );
    await tester.tap(find.text('Sign in'));
    await tester.pumpAndSettle();
    expect(reads, 1);
    await tester.pump(const Duration(seconds: 15));
    await tester.pumpAndSettle();
    expect(reads, 2);
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.paused);
    await tester.pump(const Duration(minutes: 1));
    expect(reads, 2);
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
    await tester.pumpAndSettle();
    expect(reads, 3);
    await tester.tap(find.text('Sign out'));
    await tester.pumpAndSettle();
    await tester.pump(const Duration(minutes: 1));
    expect(reads, 3);
  });
  testWidgets('Large catalog searches by name and code', (tester) async {
    final snapshot =
        jsonDecode(File('test/owner1.json').readAsStringSync()) as Map;
    snapshot['payload']['products'] = List.generate(
      5000,
      (i) => {'name': 'Cable $i', 'product_code': 'SKU-$i', 'quantity': 8},
    );
    await tester.pumpWidget(
      MaterialApp(
        home: Owner(
          transport: (method, path, data) async {
            if (method == 'POST') return {'access_token': 'test'};
            return snapshot;
          },
        ),
      ),
    );
    await tester.tap(find.text('Sign in'));
    await tester.pumpAndSettle();
    expect(find.text('Cable 4999'), findsNothing);
    await tester.ensureVisible(find.text('Sold out'));
    await tester.tap(find.text('Sold out'));
    await tester.pumpAndSettle();
    expect(find.text('No matching products.'), findsOneWidget);
    await tester.tap(find.text('In stock'));
    await tester.pumpAndSettle();
    for (final value in [' sku-4999 ', 'CABLE 4999', 'absent']) {
      await tester.enterText(find.byType(TextField), value);
      await tester.pumpAndSettle();
      expect(
        find.text(value == 'absent' ? 'No matching products.' : 'Cable 4999'),
        findsOneWidget,
      );
      expect(find.text('Cable 0'), findsNothing);
    }
  });
  testWidgets('Sale, offline refresh, recovery and logout', (tester) async {
    var attempt = 0;
    await tester.pumpWidget(
      MaterialApp(
        home: Owner(
          transport: (method, path, data) async {
            if (method == 'POST') return {'access_token': 'test'};
            if (method == 'DELETE') return {};
            attempt++;
            if (attempt == 2) throw const SocketException('offline');
            return jsonDecode(
              File('test/owner${attempt == 1 ? 1 : 2}.json').readAsStringSync(),
            ) as Map;
          },
        ),
      ),
    );
    Future<void> tap(String label) async {
      await tester.tap(find.text(label));
      await tester.pumpAndSettle();
    }

    await tap('Sign in');
    expect(find.text('8'), findsOneWidget);
    expect(find.text('₹200.0'), findsOneWidget);
    await tap('Refresh');
    expect(find.textContaining('Refresh failed'), findsOneWidget);
    expect(find.text('8'), findsOneWidget);
    await tap('Refresh');
    expect(find.text('9'), findsOneWidget);
    expect(find.text('₹100.0'), findsOneWidget);
    await tap('Sign out');
    expect(find.text('USB cable'), findsNothing);
  });
  testWidgets('Requires shop sign in before reports', (tester) async {
    await tester.pumpWidget(const MaterialApp(home: Owner()));
    expect(find.byType(TextField), findsNWidgets(4));
    await tester.tap(find.text('Sign in'));
    await tester.pumpAndSettle();
    expect(find.textContaining('Check the HTTPS'), findsOneWidget);
    expect(find.text('Stock'), findsNothing);
  });
}
