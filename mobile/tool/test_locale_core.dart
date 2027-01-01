import 'dart:convert';
import 'dart:io';
import '../lib/kp_locale_core.dart';
import '../lib/kp_locale_data.dart';

void main() {
  var checks=0;
  void check(bool okay, String detail) {
    if (!okay) throw StateError(detail);
    checks++;
  }
  final catalogue=jsonDecode(File('docs/locale_catalog.json').readAsStringSync())
      as Map<String,dynamic>;
  final locales=catalogue['locales'] as Map<String,dynamic>;
  check(locales.length==23 && kpLocaleMeta.length==23, 'locale count');
  check(kpEnglish.length==109,'key count');
  check(kpEnglish.keys.every((k)=>kpEnglishKeys[kpEnglish[k]]==k), 'stable keys');
  for (final entry in locales.entries) {
    final meta=entry.value as Map<String,dynamic>;
    final expected=Map<String,String>.from(meta['translations'] as Map);
    final actual=kpTranslations[entry.key]!;
    check(expected.length==actual.length,'generated size '+entry.key);
    check(expected.keys.every((k)=>expected[k]==actual[k]),'generated text '+entry.key);
    check(kpLocaleSelectable(entry.key)==(meta['preview_enabled']==true),'preview flag');
    check(kpRightToLeft(entry.key)==(meta['direction']=='rtl'),'direction metadata');
    for (final key in kpEnglish.keys) {
      final locale=kpLocaleOrEnglish(entry.key);
      final wanted=kpTranslations[locale]?[key]??kpEnglish[key];
      check(kpRender(entry.key,key)==wanted,'render fallback '+entry.key+':'+key);
    }
  }
  check(kpRender('unknown','cancel')=='Cancel','unknown locale fallback');
  check(kpRender('brx','save')=='Save','catalogue-only fallback');
  check(kpRender('as','receipt_id',{'id':7})=='Receipt #7','partial fallback');
  check(kpRender('ta','receipt_id',{'id':7})=='ரசீது #7','Tamil placeholder');
  check(kpRender('ur','receipt_id',{'id':7})=='Receipt #\u20687\u2069','RTL isolation');
  check(kpRender('ta','total_amount',{'amount':'₹123.40'})=='மொத்தம் ₹123.40','money unchanged');
  check(kpRender('ur','total_amount',{'amount':'₹123.40'})=='Total \u2068₹123.40\u2069','money isolated');
  check(kpRender('en','unknown_key')=='unknown_key','unknown key fallback');
  print(jsonEncode({'status':'passed','checks':checks,'scope':'pure Dart generated locale/presentation core; no Flutter UI/device'}));
}
