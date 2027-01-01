import 'package:material_ui/material_ui.dart';

typedef ReversalRequest = Future<Map> Function(String method, String path, [Map? body]);

class ReversalPreview extends StatefulWidget {
  const ReversalPreview({super.key, required this.request, required this.billId,
    required this.lines});
  final ReversalRequest request;
  final int billId;
  final List lines;

  @override
  State<ReversalPreview> createState() => _ReversalPreviewState();
}

class _ReversalPreviewState extends State<ReversalPreview> {
  final reason = TextEditingController();
  final password = TextEditingController();
  final quantities = <int, int>{};
  String kind = 'return';
  String message = '';
  Map? result;
  bool busy = false;

  @override
  void dispose() {
    reason.dispose();
    password.dispose();
    super.dispose();
  }

  void changed() {
    setState(() { result = null; message = ''; });
  }

  Future<void> preview() async {
    if (busy) return;
    if (reason.text.trim().isEmpty || password.text.isEmpty ||
        (kind == 'return' && quantities.isEmpty)) {
      setState(() => message = 'Enter a reason, password and any return quantities.');
      return;
    }
    setState(() { busy = true; result = null; message = ''; });
    final body = {
      'kind': kind, 'reason': reason.text.trim(), 'password': password.text,
      'lines': [
        if (kind == 'return')
          for (final entry in quantities.entries)
            {'line_id': entry.key, 'quantity': entry.value},
      ],
    };
    password.clear();
    try {
      final response = await widget.request('POST', '/reversals/${widget.billId}/preview', body);
      if (response['can_commit'] != false || response['amount_paise'] is! int) {
        throw const FormatException();
      }
      if (mounted) {
        setState(() => result = response);
      }
    } catch (_) {
      if (mounted) {
        setState(() => message = 'Preview refused or unavailable. Check authorization and invoice eligibility.');
      }
    } finally {
      if (mounted) {
        setState(() => busy = false);
      }
    }
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('Reversal preview')),
    body: ListView(padding: const EdgeInsets.all(16), children: [
      const Text('Read-only preview. Financial commits are disabled.'),
      Wrap(spacing: 8, children: [
        ChoiceChip(label: const Text('Return'), selected: kind == 'return',
          onSelected: busy ? null : (_) { kind = 'return'; changed(); }),
        ChoiceChip(label: const Text('Cancel invoice'), selected: kind == 'cancel',
          onSelected: busy ? null : (_) { kind = 'cancel'; changed(); }),
      ]),
      if (kind == 'return')
        for (final line in widget.lines)
          if (line['quantity'] is int && (line['quantity'] as int) > 0)
            Card(child: ListTile(
              title: Text('${line['product_name']}'),
              subtitle: Text('Sold ${line['quantity']} · Selected ${quantities[line['id']] ?? 0}'),
              trailing: Wrap(children: [
                IconButton(icon: const Icon(Icons.remove), onPressed: busy ? null : () {
                  final id = line['id'] as int;
                  final count = quantities[id] ?? 0;
                  if (count <= 1) { quantities.remove(id); } else { quantities[id] = count - 1; }
                  changed();
                }),
                IconButton(icon: const Icon(Icons.add), onPressed: busy ? null : () {
                  final id = line['id'] as int;
                  final count = quantities[id] ?? 0;
                  if (count < (line['quantity'] as int)) quantities[id] = count + 1;
                  changed();
                }),
              ]),
            )),
      TextField(controller: reason, enabled: !busy, maxLength: 500, onChanged: (_) => changed(),
          decoration: const InputDecoration(labelText: 'Reason')),
      TextField(controller: password, enabled: !busy, obscureText: true, autocorrect: false,
          enableSuggestions: false, decoration: const InputDecoration(labelText: 'Owner password')),
      FilledButton(onPressed: busy ? null : preview, child: const Text('Request preview')),
      if (busy) const LinearProgressIndicator(),
      if (message.isNotEmpty) Text(message),
      if (result != null) ...[
        Text('Server preview · ₹${((result!['amount_paise'] as int) / 100).toStringAsFixed(2)}',
            style: Theme.of(context).textTheme.titleLarge),
        Text('Reason · ${result!['reason']}'),
        for (final line in result!['lines'] as List)
          Text('${line['name']} · Qty ${line['quantity']}'),
        const Text('Preview expires after two minutes. Request a fresh preview if needed.'),
        const OutlinedButton(onPressed: null, child: Text('Commit unavailable')),
      ],
    ]),
  );
}
