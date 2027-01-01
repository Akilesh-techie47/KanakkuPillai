import 'package:flutter_test/flutter_test.dart';
import 'package:yuva_owner/owner_api.dart';
void main() {
 test('only view, session, pairing and password-confirmed revocation allowed', () {
   expect(earlyAccessRequestAllowed('GET','/snapshot',null),isTrue);
   expect(earlyAccessRequestAllowed('POST','/pair',null),isTrue);
   expect(earlyAccessRequestAllowed('POST','/session',{'username':'sample'}),isTrue);
   expect(earlyAccessRequestAllowed('DELETE','/session',null),isTrue);
   expect(earlyAccessRequestAllowed('GET','/owner-command/v1/invoices/1/receipt',null),isTrue);
   expect(earlyAccessRequestAllowed('GET','/owner-command/v1/business/customers/1/entries?limit=25',null),isTrue);
   expect(earlyAccessRequestAllowed('GET','/owner-command/v1/business/new-domain',null),isFalse);
   expect(earlyAccessRequestAllowed('POST','/owner-command/v1/management/change',{'action':'revoke','target':'test','password':'sample','expected_version':1}),isTrue);
   for(final path in ['/terminal/v1/commit','/terminal/v1/settle','/owner-command/v1/reversals/1/preview','/owner-command/v1/management/change','https://other.invalid/session','//other.invalid/session','/owner-command/v1/%73ession']) {
      expect(earlyAccessRequestAllowed('POST',path,{'action':'enroll'}),isFalse,reason:path);
   }
 });
}
