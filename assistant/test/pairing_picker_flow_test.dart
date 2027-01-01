import 'dart:async';
import 'dart:convert';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:yuva_owner/main.dart';

final invite = jsonEncode({'version':1,'url':'https://192.168.137.1:18767',
  'cert':'-----BEGIN CERTIFICATE----- synthetic fixture only','invitation':'a'*43});
class Fixture {
  final picker=Completer<String?>();
  final calls=<String>[];
  Map? saved;
  String? redeemedUrl;
  Map? recovered;
  bool recoveryEnabled = false;
  Widget widget({Key? key}) => MaterialApp(home: Owner(key:key,
    choosePairing:()=>picker.future,
    recoverPairing: recoveryEnabled ? () async {final v = recovered; recovered = null; return v;} : null,
    redeemPairing:(data) async {
      calls.add('redeem');
      redeemedUrl = data['url'] as String;
      return {'url':data['url'],'cert':data['cert'],'token':'b'*43};
    },
    savePairing:(profile) async {calls.add('save');saved=profile;},
    loadPairing:() async {calls.add('load');return saved==null?null:jsonEncode(saved);},
    transport:(method,path,data) async {
      calls.add('$method $path');
      return {'grant_expires':DateTime.now().millisecondsSinceEpoch~/1000+120,
        'payload':{'products':[{'name':'Synthetic stock only','quantity':3}],'sales':[]}};
    },
  ));
}
Future<void> tapOpen(WidgetTester tester) async {
  final button=find.text('Open pairing file');
  await tester.ensureVisible(button);await tester.tap(button);await tester.pump();
}
void main(){
  setUp(()=>TestWidgetsFlutterBinding.ensureInitialized().handleAppLifecycleStateChanged(AppLifecycleState.resumed));
  testWidgets('picker result delivered before resume waits; explicit confirmation redeems, saves and opens report',(tester) async {
    final f=Fixture();await tester.pumpWidget(f.widget());await tester.pumpAndSettle();
    await tapOpen(tester);
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);await tester.pump();
    f.picker.complete(invite);await tester.pump();
    expect(find.text('Pair with Windows?'),findsNothing);expect(f.calls,isEmpty);
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);await tester.pump();await tester.pump(const Duration(milliseconds:400));
    expect(find.text('Pair with Windows?'),findsOneWidget);expect(f.calls,isEmpty);
    await tester.tap(find.text('Pair phone'));await tester.pumpAndSettle();
    expect(f.calls,['redeem','save','load','GET /snapshot']);expect(f.saved!.containsKey('invitation'),isFalse);expect(f.redeemedUrl,'https://192.168.137.1:18767');
    expect(find.text('Synthetic stock only'),findsOneWidget);
    await tester.pumpWidget(const SizedBox());
  });
  testWidgets('cancelled native picker is visible and never redeems',(tester) async {
    final f=Fixture();await tester.pumpWidget(f.widget());await tester.pumpAndSettle();await tapOpen(tester);
    f.picker.complete(null);await tester.pump();await tester.pump(const Duration(milliseconds:400));
    expect(find.textContaining('selection cancelled'),findsWidgets);expect(f.calls,isEmpty);
    expect(find.text('Open pairing file'),findsOneWidget);
    await tester.pumpWidget(const SizedBox());
  });
  testWidgets('explicit confirmation cancellation does not redeem or save',(tester) async {
    final f=Fixture();await tester.pumpWidget(f.widget());await tester.pumpAndSettle();await tapOpen(tester);
    f.picker.complete(invite);await tester.pump();await tester.pump(const Duration(milliseconds:400));
    expect(find.text('Pair with Windows?'),findsOneWidget);await tester.tap(find.text('Cancel'));await tester.pumpAndSettle();
    expect(find.textContaining('Pairing cancelled'),findsWidgets);expect(f.calls,isEmpty);
    await tester.pumpWidget(const SizedBox());
  });
  testWidgets('malformed file produces a visible error without redeeming',(tester) async {
    final f=Fixture();await tester.pumpWidget(f.widget());await tester.pumpAndSettle();await tapOpen(tester);
    f.picker.complete('{invalid');await tester.pump();await tester.pump(const Duration(milliseconds:400));
    expect(find.textContaining('Invalid pairing file'),findsWidgets);expect(f.calls,isEmpty);
    await tester.pumpWidget(const SizedBox());
  });
  testWidgets('lost/recreated picker request cannot redeem an old result',(tester) async {
    final old=Fixture();await tester.pumpWidget(old.widget(key:const ValueKey('old')));await tester.pumpAndSettle();await tapOpen(tester);
    final current=Fixture();await tester.pumpWidget(current.widget(key:const ValueKey('new')));await tester.pumpAndSettle();
    old.picker.complete(invite);await tester.pump();await tester.pump(const Duration(milliseconds:400));
    expect(find.text('Pair with Windows?'),findsNothing);expect(old.calls,isEmpty);expect(current.calls,isEmpty);
    await tapOpen(tester);current.picker.completeError(PlatformException(code:'interrupted'));await tester.pump();await tester.pump(const Duration(milliseconds:400));
    expect(find.textContaining('Pairing file or trusted storage unavailable'),findsWidgets);expect(current.calls,isEmpty);
    await tester.pumpWidget(const SizedBox());
  });
  testWidgets('OS-restored new Activity result waits for new explicit consent then redeems once',(tester) async {
    final f = Fixture()..recoveryEnabled = true..recovered = {'status':'ok','raw':invite};
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
    await tester.pumpWidget(f.widget());await tester.pump();
    expect(f.calls,isEmpty);expect(find.text('Pair with Windows?'),findsNothing);
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
    await tester.pump();await tester.pump(const Duration(milliseconds:400));
    expect(find.text('Pair with Windows?'),findsOneWidget);expect(f.calls,isEmpty);
    await tester.tap(find.text('Pair phone'));await tester.pumpAndSettle();
    expect(f.calls,['redeem','save','load','GET /snapshot']);
    expect(f.saved!.containsKey('invitation'),isFalse);expect(f.redeemedUrl,'https://192.168.137.1:18767');
    expect(find.text('Synthetic stock only'),findsOneWidget);
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);await tester.pump();
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);await tester.pumpAndSettle();
    expect(f.calls.where((x)=>x=='redeem').length,1);
    expect(find.text('Pair with Windows?'),findsNothing);
    await tester.pumpWidget(const SizedBox());
  });
  testWidgets('startup mailbox already populated before Flutter channel ready still requires confirmation',(tester) async {
    final f=Fixture()..recoveryEnabled=true..recovered={'status':'ok','raw':invite};
    await tester.pumpWidget(f.widget());await tester.pump();await tester.pump(const Duration(milliseconds:400));
    expect(find.text('Pair with Windows?'),findsOneWidget);expect(f.calls,isEmpty);
    await tester.tap(find.text('Cancel'));await tester.pumpAndSettle();
    expect(f.calls,isEmpty);expect(f.recovered,isNull);
    await tester.pumpWidget(const SizedBox());
  });
  testWidgets('recreated missing URI exposes retry and never redeems',(tester) async {
    final f=Fixture()..recoveryEnabled=true..recovered={'status':'missing'};
    await tester.pumpWidget(f.widget());await tester.pump();await tester.pump(const Duration(milliseconds:400));
    expect(find.textContaining('No readable pairing document'),findsWidgets);
    expect(f.calls,isEmpty);expect(find.text('Pair with Windows?'),findsNothing);
    await tester.pumpWidget(const SizedBox());
  });
  testWidgets('recreated cancelled result is not mistaken for valid invite',(tester) async {
    final f=Fixture()..recoveryEnabled=true..recovered={'status':'cancelled'};
    await tester.pumpWidget(f.widget());await tester.pump();await tester.pump(const Duration(milliseconds:400));
    expect(find.textContaining('selection cancelled'),findsWidgets);expect(f.calls,isEmpty);
    await tester.pumpWidget(const SizedBox());
  });
  testWidgets('recreated process lacking delivered result shows retry',(tester) async {
    final f=Fixture()..recoveryEnabled=true..recovered={'status':'interrupted'};
    await tester.pumpWidget(f.widget());await tester.pump();await tester.pump(const Duration(milliseconds:400));
    expect(find.textContaining('selection was interrupted'),findsWidgets);expect(f.calls,isEmpty);
    await tester.pumpWidget(const SizedBox());
  });

}
