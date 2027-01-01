import 'dart:async';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:kanakkupillai_mobile/main.dart';
import 'package:kanakkupillai_mobile/shop_api.dart' as shop;
class FakeRestore implements shop.ShopApi {
  FakeRestore({this.configured = false});
  bool configured;
  final calls = <String>[];
  final payloads = <shop.Row>[];
  Completer<Object?>? restore;
  @override
  Future<Object?> call(String method,[shop.Row args=const {}]) async {
    calls.add(method);
    if(method=='state')return {'configured':configured};
    if(method=='backupRestoreNew'){
      payloads.add(args);
      restore=Completer<Object?>();
      return restore!.future;
    }
    throw StateError('Unexpected method');
  }
}
void main(){
  final button=find.byKey(const ValueKey('restore-new-shop'));
  testWidgets('configured shop never sees restore replacement', (tester) async {
    final repo=FakeRestore(configured:true);
    await tester.pumpWidget(KanakkuPillaiMobile(api:repo));await tester.pumpAndSettle();
    expect(find.text('Welcome back'),findsOneWidget);
    expect(button,findsNothing);expect(repo.calls,['state']);
  });
  testWidgets('empty install cannot start live restore in early access', (tester) async {
    final repo=FakeRestore();
    await tester.pumpWidget(KanakkuPillaiMobile(api:repo));await tester.pumpAndSettle();
    expect(button,findsNothing);expect(repo.calls,['state']);
  });
}
