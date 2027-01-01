import 'dart:async';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:yuva_owner/main.dart';

void main() {
  testWidgets('read-only report is hidden immediately when sign out is requested', (tester) async {
    final pending = Completer<Map>();
    final calls = <String>[];
    await tester.pumpWidget(MaterialApp(home: Owner(transport: (method,path,data) async {
      calls.add('$method $path');
      if (method == 'DELETE') return pending.future;
      if (method == 'POST') return {'access_token':'synthetic-test-token'};
      return {'shop_id':'synthetic', 'revision':1, 'payload':{
        'products':[{'name':'Synthetic private stock','quantity':4}], 'sales':[]
      }};
    })));
    await tester.tap(find.text('Sign in'));
    await tester.pumpAndSettle();
    expect(find.text('Synthetic private stock'),findsOneWidget);
    await tester.tap(find.text('Sign out'));
    await tester.pump();
    final reportVisibleWhilePending = find.text('Synthetic private stock').evaluate().isNotEmpty;
    pending.completeError(const FormatException('synthetic network failure'));
    await tester.pumpAndSettle();
    expect(find.text('Synthetic private stock'),findsNothing);
    expect(find.text('Sign in'),findsOneWidget);
    expect(calls,['POST /session','GET /snapshot','DELETE /session']);
    await tester.pumpWidget(const SizedBox());
    expect(reportVisibleWhilePending,isFalse,reason:'Previous shop report must be hidden before waiting for network sign-out');
    // The warning assertion belongs before tearing down the widget; see independent test below.
  });
  testWidgets('failed remote sign out still clears local data and warns', (tester) async {
    await tester.pumpWidget(MaterialApp(home: Owner(transport: (method,path,data) async {
      if(method=='DELETE') throw const FormatException('synthetic failure');
      if(method=='POST') return {'access_token':'synthetic-test-token'};
      return {'payload':{'products':[{'name':'Synthetic private stock','quantity':4}], 'sales':[]}};
    })));
    await tester.tap(find.text('Sign in'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Sign out'));
    await tester.pumpAndSettle();
    expect(find.text('Synthetic private stock'),findsNothing);
    expect(find.text('Sign in'),findsOneWidget);
    final warning = find.textContaining('Server sign-out not confirmed').evaluate().isNotEmpty;
    await tester.pumpWidget(const SizedBox());
    expect(warning,isTrue,reason:'The user must know whether the remote token was confirmed revoked');
  });
}
