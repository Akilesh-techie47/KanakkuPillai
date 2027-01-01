import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

// Set only after the publisher has approved and hosted the policy.
const configuredPrivacyUrl = String.fromEnvironment('PRIVACY_POLICY_URL');

Uri? validPrivacyUrl(String value) {
  final uri = Uri.tryParse(value.trim());
  if (uri == null || uri.scheme != 'https' || uri.host.isEmpty ||
      uri.userInfo.isNotEmpty || uri.hasFragment) {
    return null;
  }
  return uri;
}

Future<void> showPrivacyNotice(BuildContext context, {
  String policyUrl = configuredPrivacyUrl,
  Future<void> Function(String)? openUrl,
}) async {
  final url = validPrivacyUrl(policyUrl);
  await showDialog<void>(
    context: context,
    builder: (dialog) => AlertDialog(
      title: const Text('Privacy information'),
      content: SingleChildScrollView(
        child: Text(
          'KanakkuPillai Assistant connects to the shop configured by your operator. '
          'Sign-in and pairing send authentication information to that shop. '
          'Authorized views and connected billing can exchange business and customer information.\n\n'
          'The app stores a paired shop profile, pending terminal requests and appearance preferences '
          'in app storage. You can choose files to import or export and choose where to share a receipt.\n\n'
          'Contact your shop operator for access, device revocation, retention and deletion requests. '
          '${url == null ? "The full privacy policy is not available yet. Use this app only for approved testing." : "Open our full privacy policy for details."}',
        ),
      ),
      actions: [
        if (url != null)
          TextButton(
            onPressed: () async {
              try {
                if (openUrl != null) {
                  await openUrl(url.toString());
                } else {
                  await const MethodChannel('kanakkupillai/privacy')
                      .invokeMethod<void>('open', url.toString());
                }
              } catch (_) {
                if (dialog.mounted) {
                  ScaffoldMessenger.of(dialog).showSnackBar(
                    const SnackBar(content: Text('Could not open the privacy policy.')),
                  );
                }
              }
            },
            child: const Text('Open privacy policy'),
          ),
        TextButton(onPressed: () => Navigator.pop(dialog), child: const Text('Close')),
      ],
    ),
  );
}
