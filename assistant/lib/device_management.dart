import 'package:material_ui/material_ui.dart';

typedef ManagementRequest = Future<Map> Function(String method, String path, [Map? body]);

class DeviceManagement extends StatefulWidget {
  const DeviceManagement({super.key, required this.request});
  final ManagementRequest request;
  @override
  State<DeviceManagement> createState() => _DeviceManagementState();
}

class _DeviceManagementState extends State<DeviceManagement> {
  Map? data;
  String message = '';
  bool busy = false;

  @override
  void initState() {
    super.initState();
    load();
  }

  Future<void> load() async {
    if (mounted) setState(() { busy = true; message = ''; });
    try {
      final result = await widget.request('GET', '/management');
      if (mounted) setState(() => data = result);
    } catch (_) {
      if (mounted) setState(() { data = null; message = 'Management unavailable. Sign in again if needed.'; });
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> change(String action, [Map? device]) async {
    String initial(String key) {
      if (key == 'target') return device?['id'] as String? ?? '';
      if (key == 'username') return device?['username'] as String? ?? '';
      return key == 'limit' ? '0' : '';
    }
    final controllers = {
      for (final key in ['target', 'username', 'label', 'section', 'limit', 'password'])
        key: TextEditingController(text: initial(key)),
    };
    String kind = 'terminal';
    final counters = data?['counters'] as List? ?? const [];
    final previousCounter = device?['counter_id'] as String?;
    String? counter = counters.any((c) => c['id'] == previousCounter && c['active'] == 1)
        ? previousCounter : null;
    Map? body;
    try {
      final route = DialogRoute<Map>(context: context, builder: (dialog) => StatefulBuilder(
        builder: (context, update) => AlertDialog(
          title: Text(switch (action) {
            'create_counter' => 'Register counter',
            'enroll' => 'Enroll device',
            'assign' => 'Assign terminal',
            'revoke_counter' => 'Revoke counter',
            _ => 'Revoke device',
          }),
          content: SingleChildScrollView(child: Column(mainAxisSize: MainAxisSize.min, children: [
            if (device == null)
              TextField(controller: controllers['target'], decoration: const InputDecoration(labelText: 'Unique ID')),
            if (action == 'create_counter') ...[
              TextField(controller: controllers['label'], decoration: const InputDecoration(labelText: 'Counter name')),
              TextField(controller: controllers['section'], decoration: const InputDecoration(labelText: 'Section')),
              TextField(controller: controllers['limit'], keyboardType: TextInputType.number,
                  decoration: const InputDecoration(labelText: 'Maximum discount %')),
            ],
            if (action == 'enroll')
              DropdownButton<String>(value: kind, items: const [
                DropdownMenuItem(value: 'terminal', child: Text('Terminal')),
                DropdownMenuItem(value: 'owner', child: Text('Owner device')),
              ], onChanged: (value) => update(() { kind = value!; counter = null; })),
            if (action == 'enroll' || action == 'assign')
              TextField(controller: controllers['username'], decoration: const InputDecoration(labelText: 'Assigned username')),
            if ((action == 'enroll' && kind == 'terminal') || action == 'assign')
              DropdownButton<String>(value: counter, hint: const Text('Select counter'),
                items: [for (final c in counters)
                  if (c['active'] == 1)
                  DropdownMenuItem(value: c['id'] as String, child: Text('${c['label']} · ${c['section']}'))],
                onChanged: (value) => update(() => counter = value)),
            if (action == 'revoke') const Text('This device will lose access on its next request.'),
            if (action == 'revoke_counter')
              const Text('Assigned terminals will lose access. Reassign them to an active counter to restore access.'),
            TextField(controller: controllers['password'], obscureText: true, autocorrect: false,
                decoration: const InputDecoration(labelText: 'Confirm owner password')),
          ])),
          actions: [
            TextButton(onPressed: () => Navigator.pop(dialog), child: const Text('Cancel')),
            FilledButton(onPressed: () {
              final limit = double.tryParse(controllers['limit']!.text);
              if (controllers['password']!.text.isEmpty ||
                  controllers['target']!.text.trim().isEmpty ||
                  (action == 'create_counter' && limit == null) ||
                  ((action == 'assign' || (action == 'enroll' && kind == 'terminal')) && counter == null)) {
                return;
              }
              Navigator.pop(dialog, {
                'action': action, 'target': controllers['target']!.text.trim(),
                'password': controllers['password']!.text,
                if (device != null) 'expected_version': device['version'],
                if (action == 'create_counter') ...{
                  'label': controllers['label']!.text.trim(),
                  'section': controllers['section']!.text.trim(), 'discount_limit': limit,
                },
                if (action == 'enroll') 'kind': kind,
                if (action == 'enroll' || action == 'assign') ...{
                  'username': controllers['username']!.text.trim(),
                  if (counter != null && (action == 'assign' || kind == 'terminal')) 'counter_id': counter,
                },
              });
            }, child: const Text('Confirm change')),
          ],
        ),
      ));
      body = await Navigator.of(context, rootNavigator: true).push(route);
      await route.completed;
    } finally {
      for (final c in controllers.values) { c.dispose(); }
    }
    if (body == null || !mounted) return;
    setState(() { busy = true; message = ''; });
    try {
      final result = await widget.request('POST', '/management/change', body);
      if (!mounted) return;
      setState(() => busy = false);
      if (result['device_token'] is String) {
        await showDialog<void>(context: context, barrierDismissible: false,
          builder: (dialog) => AlertDialog(
            title: const Text('Device token · shown once'),
            content: SingleChildScrollView(child: Column(mainAxisSize: MainAxisSize.min, children: [
              const Text('Transfer securely to the authorized device. If lost, revoke and enroll again.'),
              SelectableText(result['device_token'] as String),
            ])),
            actions: [TextButton(onPressed: () => Navigator.pop(dialog), child: const Text('Done'))],
          ));
      }
      await load();
    } catch (_) {
      if (mounted) setState(() => message = 'Change not confirmed. Refresh and check the audit before retrying.');
    } finally {
      body.clear();
      if (mounted) setState(() => busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final devices = data?['devices'] as List? ?? const [];
    final counters = data?['counters'] as List? ?? const [];
    final audit = data?['audit'] as List? ?? const [];
    return Scaffold(
      appBar: AppBar(title: const Text('Device management'), actions: [
        IconButton(onPressed: busy ? null : load, icon: const Icon(Icons.refresh), tooltip: 'Refresh'),
      ]),
      body: ListView(padding: const EdgeInsets.all(16), children: [
        const Text('Changes require owner password confirmation.'),
        if (message.isNotEmpty) Text(message),
        if (busy) const LinearProgressIndicator(),
        if (data != null) ...[
          const Text('Early access: view and revoke access only.'),
          Text('Counters', style: Theme.of(context).textTheme.titleLarge),
          for (final c in counters) ListTile(title: Text('${c['label']}'),
            subtitle: Text('${c['section']} · ${c['id']}${c['active'] == 1 ? '' : ' · Revoked'}'),
            trailing: c['active'] != 1 ? null : IconButton(
              tooltip: 'Revoke counter', icon: const Icon(Icons.block),
              onPressed: busy ? null : () => change('revoke_counter', c))),
          Text('Devices', style: Theme.of(context).textTheme.titleLarge),
          for (final d in devices)
            Card(child: ListTile(title: Text('${d['id']} · ${d['kind']}'),
              subtitle: Text('${d['username']} · ${d['active'] == 1 ? 'Active' : 'Revoked'}'),
              trailing: d['active'] != 1 ? null : PopupMenuButton<String>(
                onSelected: (action) => change(action, d),
                itemBuilder: (_) => [
                  const PopupMenuItem(value: 'revoke', child: Text('Revoke')),
                ],
              ))),
          Text('Recent audit', style: Theme.of(context).textTheme.titleLarge),
          for (final a in audit)
            ListTile(title: Text('${a['action']} · ${a['target']}'),
              subtitle: Text('${a['actor']} · ${a['result']} · ${a['at']}')),
        ],
      ]),
    );
  }
}
