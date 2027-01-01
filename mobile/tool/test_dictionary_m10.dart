import 'dart:convert';
import 'dart:io';
import '../lib/kp_locale_core.dart';
import '../lib/kp_locale_data.dart';
void main() {
  var checks = 0;
  void check(bool ok, String detail) {
    if (!ok) throw StateError(detail);
    checks++;
  }
  final decisions=jsonDecode(File('docs/M10-dictionary-key-decisions.json').readAsStringSync()) as Map;
  final rows=decisions['rows'] as List;
  check(rows.length==50,'all reviewed keys');
  check(decisions['adopted']==2 && decisions['retained']==48,'scope');
  for(final raw in rows){
    final x=raw as Map;
    final adopted=x['status']=='adopted_as_uncertified_editorial_draft';
    final expected=adopted?x['proposed']:x['current'];
    final locale=x['locale'] as String,key=x['key'] as String;
    check(kpTranslations[locale]![key]==expected,'exact key decision $locale/$key');
    check(x['independent_review']=='pending','no false linguistic approval');
  }
  check(kpRender('ta','tax_policy')=='\u0bb5\u0bb0\u0bbf\u0b95\u0bcd \u0b95\u0bca\u0bb3\u0bcd\u0b95\u0bc8','Tamil tax policy compound');
  check(kpRender('ta','cashier')=='\u0b95\u0bbe\u0b9a\u0bbe\u0bb3\u0bb0\u0bcd','Tamil cashier role name');
  check(kpEnglish.length==109 && kpLocaleMeta.length==23,'unchanged count');
  print('Dictionary key integration checks passed: $checks; editorial drafts only.');
}
