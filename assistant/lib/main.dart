import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import 'dashboard_widgets.dart';
import 'command_center.dart';
import 'owner_api.dart';
import 'pairing.dart';
import 'privacy_notice.dart';
import 'report_guard.dart';
import 'sales_csv.dart';
import 'theme.dart';

void main() => runApp(const YuvaOwnerApp());

class YuvaOwnerApp extends StatefulWidget {
  const YuvaOwnerApp({super.key, this.loadPalette, this.savePalette});
  final Future<String?> Function()? loadPalette;
  final Future<void> Function(String)? savePalette;

  @override
  State<YuvaOwnerApp> createState() => _YuvaOwnerAppState();
}

class _YuvaOwnerAppState extends State<YuvaOwnerApp> {
  ThemeMode _themeMode = ThemeMode.system;
  AssistantPalette _palette = AssistantPalette.classic;
  bool _instantThemeChange = false;

  @override
  void initState() {
    super.initState();
    final load = widget.loadPalette ?? (Platform.isAndroid
        ? () => const MethodChannel('kanukku/preferences').invokeMethod<String>('getPalette')
        : null);
    if (load != null) {
      load().then((value) {
        if (!mounted) return;
        _updatePalette(AssistantPalette.values
            .where((p) => p.name == value).firstOrNull ?? AssistantPalette.classic);
      }).catchError((Object _) {});
    }
  }

  void _updatePalette(AssistantPalette palette) {
    final instant = isWoodPalette(_palette) || isWoodPalette(palette) ||
        isCatalogCounterpart(_palette) || isCatalogCounterpart(palette);
    setState(() {
      _instantThemeChange = instant;
      _palette = palette;
    });
    if (instant) {
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (mounted) setState(() => _instantThemeChange = false);
      });
    }
  }

  void _selectPalette(AssistantPalette palette) {
    _updatePalette(palette);
    if (widget.savePalette != null) {
      widget.savePalette!(palette.name).catchError((Object _) {});
    } else if (Platform.isAndroid) {
      const MethodChannel('kanukku/preferences')
          .invokeMethod<void>('setPalette', palette.name)
          .catchError((Object _) {});
    }
  }

  void _cycleTheme() {
    setState(() {
      _themeMode = switch (_themeMode) {
        ThemeMode.system => ThemeMode.light,
        ThemeMode.light => ThemeMode.dark,
        ThemeMode.dark => ThemeMode.system,
      };
    });
  }

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'KanakkuPillai Assistant',
      debugShowCheckedModeBanner: false,
      theme: buildYuvaTheme(Brightness.light, palette: _palette),
      darkTheme: buildYuvaTheme(Brightness.dark, palette: _palette),
      themeMode: _palette == AssistantPalette.classic ? _themeMode : ThemeMode.light,
      themeAnimationDuration: _instantThemeChange ? Duration.zero : kThemeAnimationDuration,
      builder: (context, child) => isBlackboardPalette(_palette)
          ? Stack(fit: StackFit.expand, children: [
              RepaintBoundary(child: Image.asset('assets/materials/chalkboard.png',
                fit: BoxFit.cover, excludeFromSemantics: true)),
              child ?? const SizedBox.shrink(),
            ])
          : isCarvedWoodPalette(_palette)
          ? Stack(fit: StackFit.expand, children: [
              RepaintBoundary(child: Image.asset(
                _palette == AssistantPalette.stonedWood
                    ? 'assets/materials/stoned.png'
                    : 'assets/materials/traditional.png',
                fit: BoxFit.cover, excludeFromSemantics: true,
              )),
              child ?? const SizedBox.shrink(),
            ])
          : isWoodPalette(_palette)
          ? CustomPaint(
              painter: WoodGrainPainter(_palette),
              child: SizedBox.expand(child: child),
            )
          : child ?? const SizedBox.shrink(),
      home: Owner(
        themeMode: _themeMode,
        onToggleTheme: _cycleTheme,
        palette: _palette,
        onSelectPalette: _selectPalette,
      ),
    );
  }
}

class Owner extends StatefulWidget {
  final Future<Map> Function(String, String, Map?)? transport;
  final Future<String?> Function()? choosePairing;
  final Future<Map?> Function()? recoverPairing;
  final Future<Map> Function(Map)? redeemPairing;
  final Future<void> Function(Map)? savePairing;
  final Future<String?> Function()? loadPairing;
  final ThemeMode? themeMode;
  final VoidCallback? onToggleTheme;
  final AssistantPalette palette;
  final ValueChanged<AssistantPalette>? onSelectPalette;

  const Owner({
    super.key,
    this.transport,
    this.choosePairing,
    this.recoverPairing,
    this.redeemPairing,
    this.savePairing,
    this.loadPairing,
    this.themeMode,
    this.onToggleTheme,
    this.palette = AssistantPalette.classic,
    this.onSelectPalette,
  });

  @override
  State<Owner> createState() => _OwnerState();
}

class _OwnerState extends State<Owner> with WidgetsBindingObserver {
  Timer? timer;
  bool active = true;
  Completer<void>? _pairingResume;
  bool _pairingNeedsReload = false;
  static const _pairChannel = MethodChannel('yuva/pair');
  Timer? _recoverRetry;
  bool get _supportsRecovery => widget.recoverPairing != null ||
      (Platform.isAndroid && widget.transport == null);

  void _requestRecovery() {
    if (!mounted || !active || !_supportsRecovery) return;
    _recoverRetry?.cancel();
    if (busy) {
      _recoverRetry = Timer(const Duration(milliseconds: 350), _requestRecovery);
      return;
    }
    unawaited(importShop(recovered: true));
  }

  Future<void> _startPairing() async {
    if (!mounted) return;
    if (active && await importShop(recovered: true)) return;
    if (mounted && !busy && widget.transport == null) await readPairing();
  }

  Future<bool> _awaitPairingForeground() async {
    if (!mounted) return false;
    if (!active) {
      final waiter = Completer<void>();
      _pairingResume = waiter;
      try {await waiter.future.timeout(const Duration(seconds: 8));}
      on TimeoutException {return false;}
      finally {if (identical(_pairingResume, waiter)) _pairingResume = null;}
    }
    return mounted && active;
  }

  void _pairingNotice(String message) {
    if (!mounted) return;
    setState(() => error = message);
    ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(message)));
  }

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    if (_supportsRecovery) {
      active = WidgetsBinding.instance.lifecycleState == null ||
          WidgetsBinding.instance.lifecycleState == AppLifecycleState.resumed;
      if (widget.recoverPairing == null) {
        _pairChannel.setMethodCallHandler((call) async {
          if (call.method == 'recovered') _requestRecovery();
        });
      }
      WidgetsBinding.instance.addPostFrameCallback((_) => unawaited(_startPairing()));
    }
  }

  Map? pairing;
  HttpClient? shopClient;
  Future<void> readPairing() async {
    try {
      final data = await (widget.loadPairing?.call() ?? const MethodChannel('yuva/pair')
          .invokeMethod<String>('profile'));
      if (!mounted || data == null) return;
      final profile = jsonDecode(data) as Map;
      shopClient?.close(force: true);
      shopClient = widget.transport == null ? pairedClient(profile) : null;
      setState(() => pairing = profile);
      // Reuse the enrolled device credential. The server still validates it
      // on every request. A network failure must not discard enrollment.
      if (!manualLogin && token.isEmpty && !busy) await load(local: true);
    } catch (_) {
      if (mounted) {
        setState(() => error = 'Pair this phone again from Windows.');
      }
    }
  }

  Future<bool> importShop({bool recovered = false}) async {
    if (busy || (recovered && !active)) return false;
    const channel = MethodChannel('yuva/pair');

    bool saved = false;
    bool handled = !recovered;
    setState(() {busy = true; if (!recovered) error = '';});
    try {
      String? raw;
      if (recovered) {
        final envelope = await (widget.recoverPairing?.call() ??
            channel.invokeMapMethod<String, String>('recover'));
        if (envelope == null) return false;
        handled = true;
        if (!mounted) return true;
        switch (envelope['status']) {
          case 'ok':
            raw = envelope['raw'] as String?;
            if (raw == null) {
              _pairingNotice('No readable pairing document was returned. Open the file again.');
              return true;
            }
          case 'cancelled':
            _pairingNotice('Pairing file selection cancelled. No invitation was used.');
            return true;
          case 'missing':
            _pairingNotice('No readable pairing document was returned. Open the file again.');
            return true;
          case 'interrupted':
            _pairingNotice('Pairing file selection was interrupted. Open a fresh file again.');
            return true;
          default:
            _pairingNotice('Invalid pairing file. Choose a fresh file generated by your Windows shop.');
            return true;
        }
      } else {
        raw = await (widget.choosePairing?.call() ?? channel.invokeMethod<String>('choose'));
      }
      if (!mounted) return handled;
      if (raw == null) {
        _pairingNotice('Pairing file selection cancelled. No invitation was used.');
        return handled;
      }
      _obscurePassword = true;
      fields[3].clear();
      final invitation = parseInvitation(raw);
      if (!await _awaitPairingForeground()) {
        _pairingNotice('Pairing was interrupted. Open the file again.');
        return handled;
      }
      if (!mounted) return handled;
      final confirmed = await showDialog<bool>(
        context: context,
        barrierDismissible: false,
        builder: (dialog) => AlertDialog(
          title: const Text('Pair with Windows?'),
          content: Text(
            'Only continue with a file from your own Windows computer. '
            'Pairing with ${invitation["url"]} replaces the previous phone for this shop.',
          ),
          actions: [
            TextButton(onPressed: () => Navigator.pop(dialog, false), child: const Text('Cancel')),
            FilledButton(onPressed: () => Navigator.pop(dialog, true), child: const Text('Pair phone')),
          ],
        ),
      );
      if (!mounted) return handled;
      if (confirmed != true || !active) {
        _pairingNotice('Pairing cancelled. No invitation was used.');
        return handled;
      }
      final profile = await (widget.redeemPairing?.call(invitation) ?? redeemInvitation(invitation));
      // The one-time authorization was explicitly confirmed. Save only the returned grant,
      // never the invitation, with the existing encrypted Android Keystore vault.
      await (widget.savePairing?.call(profile) ?? channel.invokeMethod<void>('save', jsonEncode(profile)));
      saved = true;
      _pairingNeedsReload = true;
      if (!mounted) return handled;
      manualLogin = false;
    } on SessionRejected {
      _pairingNotice('Invitation expired or already used. Create a new file on Windows.');
    } on FormatException {
      _pairingNotice('Invalid pairing file. Choose a fresh file generated by your Windows shop.');
    } on PlatformException {
      _pairingNotice('Pairing file or trusted storage unavailable. Open a fresh file again.');
    } catch (_) {
      _pairingNotice('Could not pair. Check the file, hotspot and Windows server.');
    } finally {
      if (mounted) setState(() => busy = false);
    }
    // readPairing deliberately refuses to auto-load while busy. Run only after clear.
    if (saved && mounted && active) {
      _pairingNeedsReload = false;
      await readPairing();
    }
    return handled;
  }

  void scheduleRefresh() {
    timer?.cancel();
    if (mounted && active && token.isNotEmpty) {
      timer = Timer(const Duration(seconds: 15), () => load(automatic: true));
    }
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    final resumed = state == AppLifecycleState.resumed;
    if (active == resumed) return;
    active = resumed;
    if (resumed && _pairingResume != null && !_pairingResume!.isCompleted) {
      _pairingResume!.complete();
    }
    timer?.cancel();
    if (active && !busy && _pairingNeedsReload) {
      _pairingNeedsReload = false;
      unawaited(readPairing());
    } else if (active && token.isNotEmpty && !busy) {
      load(automatic: true);
    }
    if (active) _requestRecovery();
  }

  final fields = List.generate(4, (_) => TextEditingController());
  final _searchController = TextEditingController();
  final client = HttpClient()..connectionTimeout = const Duration(seconds: 10);
  String token = '', error = '';
  String query = '';
  bool busy = false;
  bool _obscurePassword = true;
  Map? report;

  Future<Map> request(String method, String path, [Map? data]) async {
    if (widget.transport != null) return widget.transport!(method, path, data);
    return await requestOwner(
      paired ? shopClient! : client,
      paired ? pairing!['url'] : fields.first.text,
      token,
      method,
      path,
      data,
    );
  }

  bool paired = false;
  bool manualLogin = false;
  int daysShown = 3;
  String availability = 'All';
  List<Map<String, Object>> importedSales = [];

  void openCommandCenter() {
    Navigator.of(context).push(MaterialPageRoute<void>(
      builder: (_) => const CommandCenter(),
    ));
  }

  Future<void> salesFileAction(String action, List sales) async {
    const channel = MethodChannel('kanukku/sales-files');
    try {
      if (action == 'export') {
        final saved = await channel.invokeMethod<bool>('export', exportSalesCsv(sales));
        if (saved == true && mounted) {
          ScaffoldMessenger.of(context).showSnackBar(
            const SnackBar(content: Text('Sales CSV saved.')),
          );
        }
      } else {
        if (action == 'import') {
          final csv = await channel.invokeMethod<String>('import');
          if (csv == null || !mounted) return;
          final rows = importSalesCsv(csv);
          setState(() => importedSales = rows);
        }
        if (!mounted) return;
        final rows = importedSales;
        await showDialog<void>(
          context: context,
          builder: (dialog) => AlertDialog(
            title: const Text('Imported sales preview'),
            content: SizedBox(
              width: 420,
              child: SingleChildScrollView(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    const Text('Local preview only. Shop sales are unchanged.'),
                    const SizedBox(height: 12),
                    for (final row in rows)
                      Text('${row["day"]}  ·  Sales ${row["revenue"]}  ·  Profit ${row["profit"]}'),
                  ],
                ),
              ),
            ),
            actions: [
              TextButton(onPressed: () => Navigator.pop(dialog), child: const Text('Close')),
              TextButton(
                onPressed: () {
                  Navigator.pop(dialog);
                  setState(() => importedSales = []);
                },
                child: const Text('Discard'),
              ),
            ],
          ),
        );
      }
    } catch (_) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(content: Text('Could not read or save the sales CSV. Check the file format.')),
        );
      }
    }
  }

  String captureLabel(Object? raw) {
    final stamp = DateTime.tryParse('$raw')?.toLocal();
    if (stamp == null) return 'Capture time unavailable';
    String two(int n) => n.toString().padLeft(2, '0');
    return 'Captured ${two(stamp.day)}/${two(stamp.month)}/${stamp.year} '
        '${two(stamp.hour)}:${two(stamp.minute)}:${two(stamp.second)} local time';
  }

  Future<bool> forgetReadOnlyPairing() async {
    pairing = null;
    shopClient?.close(force: true);
    shopClient = null;
    if (!Platform.isAndroid) return true;
    if (!mounted) return false;
    if (widget.transport != null) return true;
    try {
      await const MethodChannel('yuva/pair').invokeMethod<void>('clear');
      return true;
    } catch (_) {
      return false;
    }
  }

  Future<void> load({
    bool logout = false,
    bool automatic = false,
    bool local = false,
  }) async {
    if (busy) return;
    var forgotten = true;
    var logoutConfirmed = false;
    timer?.cancel();
    setState(() {
      busy = true;
      if (!automatic) error = '';
      // Local privacy takes effect synchronously, before any remote logout.
      // Keep the token only until the DELETE request has used it.
      if (logout) {
        report = null;
        importedSales = [];
      }
    });
    try {
      if (logout) {
        if (paired) {
          forgotten = await forgetReadOnlyPairing();
        } else {
          await request('DELETE', '/session');
        }
        logoutConfirmed = true;
        return;
      }
      if (local) {
        paired = true;
        token = pairing!['token'];
      }
      if (token.isEmpty) {
        final result = await request('POST', '/session', {
          'shop_id': fields[1].text.trim(),
          'username': fields[2].text.trim(),
          'password': fields[3].text,
        });
        token = result['access_token'] as String;
        if (mounted) fields[3].clear();
      }
      final snapshot = await request('GET', '/snapshot');
      report = paired
          ? checkedPairedReport(snapshot, report,
              DateTime.now().millisecondsSinceEpoch ~/ 1000)
          : checkedReport(snapshot, report);
      error = '';
    } on SessionRejected {
      token = '';
      report = null;
      if (mounted) fields[3].clear();
      if (paired) forgotten = await forgetReadOnlyPairing();
      error = paired
          ? 'Pairing rejected. Pair this phone again from Windows.'
          : 'Sign in again to view your reports.';
    } on HandshakeException {
      token = '';
      report = null;
      if (paired) forgotten = await forgetReadOnlyPairing();
      error = 'Server trust could not be verified. Check Windows and pair again if its certificate changed.';
    } catch (e) {
      // A disconnected report-only device cannot verify its grant. Do not
      // display the last snapshot after an unsuccessful refresh. Keep the
      // pairing so a legitimate reconnect can be checked by the authority.
      if (paired) {
        report = null;
        importedSales = [];
      }
      error = report == null
          ? paired
              ? 'Report hidden until Windows verifies your access. Check the connection or pair again.'
                : 'Check the HTTPS server, connection and account details.'
          : 'Refresh failed. Showing the last synced report.';
    } finally {
      if (logout || token.isEmpty) {
        importedSales = [];
        _obscurePassword = true;
        availability = 'All';
        daysShown = 3;
        query = '';
        if (mounted) _searchController.clear();
        manualLogin = false;
        paired = false;
      }
      if (logout) {
        error = logoutConfirmed
            ? ''
            : 'Signed out on this phone. Server sign-out not confirmed.';
        token = '';
        report = null;
      }
      if (!forgotten) {
        error = 'Could not remove the pairing from this phone. Revoke it on Windows before reopening.';
      }
      scheduleRefresh();
      if (mounted) {
        setState(() {
          busy = false;
        });
      }
    }
  }

  @override
  void dispose() {
    timer?.cancel();
    if (_pairingResume != null && !_pairingResume!.isCompleted) _pairingResume!.complete();
    _recoverRetry?.cancel();
    if (_supportsRecovery && widget.recoverPairing == null) {
      _pairChannel.setMethodCallHandler(null);
    }
    WidgetsBinding.instance.removeObserver(this);
    client.close(force: true);
    shopClient?.close(force: true);
    _searchController.dispose();
    for (final f in fields) {
      f.dispose();
    }
    super.dispose();
  }

  IconData _themeIcon(ThemeMode mode) => switch (mode) {
        ThemeMode.light => Icons.light_mode_rounded,
        ThemeMode.dark => Icons.dark_mode_rounded,
        ThemeMode.system => Icons.brightness_auto_rounded,
      };

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final yuva = yuvaColorsOf(context);
    final payload = report?['payload'];
    final products = (payload?['products'] as List?) ?? const [];
    final sales = (payload?['sales'] as List?) ?? const [];
    final showLogin = token.isEmpty && (pairing == null || manualLogin);
    num units(dynamic p) => num.tryParse('${p["quantity"]}') ?? 0;
    final visible = sales.reversed.take(daysShown).toList();
    String total(String field) => visible
        .fold<num>(0, (sum, s) => sum + (num.tryParse('${s[field]}') ?? 0))
        .toStringAsFixed(2);
    final searched = query.isEmpty
        ? products
        : products
              .where(
                (p) => ['name', 'product_code'].any(
                  (key) =>
                      (p[key] ?? '').toString().toLowerCase().contains(query),
                ),
              )
              .toList();
    final matches = availability == 'All'
        ? searched
        : searched
              .where(
                (p) =>
                    availability == 'Sold out' ? units(p) <= 0
                        : availability == 'Low (1–5)' ? units(p) > 0 && units(p) <= 5
                        : units(p) > 0,
              )
              .toList();

    return Scaffold(
      appBar: AppBar(
        titleSpacing: 12,
        title: Text(
          MediaQuery.sizeOf(context).width < 420
              ? 'Assistant' : 'KanakkuPillai Assistant',
          overflow: TextOverflow.ellipsis,
        ),
        actions: [
          IconButton(
            tooltip: 'Privacy information',
            onPressed: () => showPrivacyNotice(context),
            icon: const Icon(Icons.privacy_tip_outlined),
          ),
          if (widget.onSelectPalette != null)
            PopupMenuButton<AssistantPalette>(
              tooltip: 'Appearance',
              icon: const Icon(Icons.palette_outlined),
              initialValue: widget.palette,
              onSelected: widget.onSelectPalette,
              itemBuilder: (_) => const [
                PopupMenuItem(value: AssistantPalette.classic, child: Text('Classic')),
                PopupMenuItem(value: AssistantPalette.paper, child: Text('Pencil / Paper')),
                PopupMenuItem(value: AssistantPalette.ink, child: Text('Ink / High contrast')),
                  PopupMenuItem(value: AssistantPalette.ezhuththaani, child: Text('Ezhuththaani / Palm')),
                  PopupMenuItem(value: AssistantPalette.chalkwood, child: Text('Chalkwood / Walnut')),
                  PopupMenuItem(value: AssistantPalette.traditionalWood, child: Text('Traditional Wood')),
                  PopupMenuItem(value: AssistantPalette.stonedWood, child: Text('Stoned Wood')),
                PopupMenuItem(value: AssistantPalette.blackboardChalk, child: Text('Blackboard / Chalk')),
                PopupMenuItem(value: AssistantPalette.desktopLight, child: Text('Light (Default)')),
                PopupMenuItem(value: AssistantPalette.desktopDark, child: Text('Dark (Default)')),
                PopupMenuItem(value: AssistantPalette.burgundy, child: Text('Burgundy / Wine')),
                PopupMenuItem(value: AssistantPalette.midnight, child: Text('Midnight / Graphite')),
                PopupMenuItem(value: AssistantPalette.slateIndigo, child: Text('Slate / Indigo')),
                PopupMenuItem(value: AssistantPalette.forestTeal, child: Text('Forest / Teal')),
                PopupMenuItem(value: AssistantPalette.assistantClassicDark, child: Text('Assistant Classic Dark')),
              ],
            ),
          if (widget.onToggleTheme != null && widget.palette == AssistantPalette.classic)
            IconButton(
              tooltip: 'Switch theme',
              onPressed: widget.onToggleTheme,
              icon: Icon(_themeIcon(widget.themeMode ?? ThemeMode.system)),
            ),
          if (token.isNotEmpty) ...[
            IconButton(
              tooltip: 'Owner Command Center',
              onPressed: openCommandCenter,
              icon: const Icon(Icons.dashboard_customize_outlined),
            ),
            TextButton(
              style: TextButton.styleFrom(
                padding: const EdgeInsets.symmetric(horizontal: 10),
                minimumSize: const Size(48, 48),
              ),
              onPressed: busy ? null : () => load(),
              child: const Text('Refresh'),
            ),
            Padding(
              padding: const EdgeInsets.only(right: 4),
              child: TextButton(
                style: TextButton.styleFrom(
                  padding: const EdgeInsets.symmetric(horizontal: 10),
                  minimumSize: const Size(48, 48),
                ),
                onPressed: busy ? null : () => load(logout: true),
                child: Text(paired ? 'Forget shop' : 'Sign out'),
              ),
            ),
          ],
        ],
      ),
      body: SafeArea(
        child: LayoutBuilder(
          builder: (context, constraints) {
            final width = constraints.maxWidth;
            final maxContentWidth = width >= 840 ? 820.0 : 560.0;
            final horizontalInset = width > maxContentWidth
                ? (width - maxContentWidth) / 2
                : 16.0;

            return CustomScrollView(
              slivers: [
                if (busy)
                  const SliverToBoxAdapter(
                    child: LinearProgressIndicator(minHeight: 3),
                  ),
                SliverPadding(
                  padding: EdgeInsets.fromLTRB(
                    horizontalInset,
                    10,
                    horizontalInset,
                    0,
                  ),
                  sliver: SliverList.list(
                    children: [
                      if (error.isNotEmpty) ...[
                        StatusBanner(
                          message: error,
                          isCachedFallback: report != null,
                        ),
                        const SizedBox(height: 10),
                      ],
                      if (token.isEmpty) ...[
                        if (!showLogin) ...[
                          const OwnerWelcomeCard(),
                          const SizedBox(height: 14),
                        ],
                        _buildSignInSection(context, yuva, showLogin),
                      ] else ...[
                        if (report != null && payload == null)
                          const EmptyStateCard(
                            icon: Icons.hourglass_empty_rounded,
                            message: 'No reports synced yet.',
                          ),
                        if (payload != null) ...[
                          FreshnessBar(
                            captureText: captureLabel(payload['captured_at']),
                            isPaired: paired,
                            isStale: error.isNotEmpty,
                          ),
                          const SizedBox(height: 8),
                          Wrap(
                            spacing: 8,
                            children: [
                              OutlinedButton.icon(
                                onPressed: sales.isEmpty ? null : () => salesFileAction('export', sales),
                                icon: const Icon(Icons.download_outlined),
                                label: const Text('Export sales'),
                              ),
                              OutlinedButton.icon(
                                onPressed: () => salesFileAction('import', sales),
                                icon: const Icon(Icons.upload_file_outlined),
                                label: const Text('Import preview'),
                              ),
                              if (importedSales.isNotEmpty)
                                TextButton(
                                  onPressed: () => salesFileAction('preview', importedSales),
                                  child: const Text('View imported preview'),
                                ),
                            ],
                          ),
                          if (sales.isNotEmpty) ...[
                            SalesSummaryCard(
                              revenueTotal: total('revenue'),
                              profitTotal: total('profit'),
                              shownDays: visible.length,
                              totalDays: sales.length,
                            ),
                            const SizedBox(height: 8),
                          ] else ...[
                            Text(
                              'Daily sales',
                              style: theme.textTheme.titleSmall?.copyWith(
                                fontWeight: FontWeight.w700,
                              ),
                            ),
                            const SizedBox(height: 6),
                            const EmptyStateCard(
                              icon: Icons.receipt_long_outlined,
                              message: 'No sales recorded.',
                            ),
                          ],
                          for (final s in visible)
                            SaleRowCard(
                              day: '${s["day"]}',
                              profit: s['profit'],
                              revenue: s['revenue'],
                            ),
                          if (sales.length > daysShown || daysShown > 3)
                            Wrap(
                              spacing: 8,
                              runSpacing: 4,
                              children: [
                                if (sales.length > daysShown)
                                  TextButton(
                                    onPressed: () =>
                                        setState(() => daysShown += 30),
                                    child: const Text('Show older sales'),
                                  ),
                                if (daysShown > 3)
                                  TextButton(
                                    onPressed: () =>
                                        setState(() => daysShown = 3),
                                    child: const Text('Show recent sales'),
                                  ),
                              ],
                            ),
                          const SizedBox(height: 6),
                          Row(
                            children: [
                              Text(
                                'Stock',
                                style: theme.textTheme.titleSmall?.copyWith(
                                  fontWeight: FontWeight.w700,
                                ),
                              ),
                              const SizedBox(width: 8),
                              Container(
                                padding: const EdgeInsets.symmetric(
                                  horizontal: 8,
                                  vertical: 2,
                                ),
                                decoration: BoxDecoration(
                                  color: theme.colorScheme.surfaceContainerHigh,
                                  borderRadius: BorderRadius.circular(999),
                                ),
                                child: Text(
                                  '${matches.length} items',
                                  style: theme.textTheme.labelSmall?.copyWith(
                                    fontWeight: FontWeight.w600,
                                  ),
                                ),
                              ),
                            ],
                          ),
                          const SizedBox(height: 6),
                          Wrap(
                            spacing: 6,
                            runSpacing: 6,
                            children: [
                              for (final label in [
                                'All',
                                'In stock',
                                'Low (1–5)',
                                'Sold out',
                              ])
                                ChoiceChip(
                                  label: Text(label),
                                  selected: availability == label,
                                  selectedColor:
                                      theme.colorScheme.primaryContainer,
                                  onSelected: (_) =>
                                      setState(() => availability = label),
                                ),
                            ],
                          ),
                          const SizedBox(height: 8),
                          TextField(
                            key: const ValueKey('stock-search'),
                            controller: _searchController,
                            onChanged: (value) => setState(
                              () => query = value.trim().toLowerCase(),
                            ),
                            decoration: InputDecoration(
                              isDense: true,
                              prefixIcon: const Icon(Icons.search_rounded),
                              labelText: 'Search by name or product code',
                              suffixIcon: query.isNotEmpty
                                  ? IconButton(
                                      tooltip: 'Clear search',
                                      onPressed: () {
                                        _searchController.clear();
                                        setState(() => query = '');
                                      },
                                      icon: const Icon(Icons.close_rounded),
                                    )
                                  : null,
                            ),
                          ),
                          const SizedBox(height: 8),
                          if (matches.isEmpty)
                            EmptyStateCard(
                              icon: Icons.inventory_2_outlined,
                              message: products.isEmpty
                                  ? 'No stock items.'
                                  : 'No matching products.',
                              actionLabel:
                                  (query.isNotEmpty || availability != 'All')
                                      ? 'Reset filters'
                                      : null,
                              onAction: () {
                                _searchController.clear();
                                setState(() {
                                  query = '';
                                  availability = 'All';
                                });
                              },
                            ),
                        ],
                      ],
                    ],
                  ),
                ),
                if (token.isNotEmpty && payload != null)
                  SliverPadding(
                    padding: EdgeInsets.fromLTRB(
                      horizontalInset,
                      0,
                      horizontalInset,
                      24,
                    ),
                    sliver: SliverList.builder(
                      itemCount: matches.length,
                      itemBuilder: (_, index) {
                        final p = matches[index];
                        return StockProductRow(
                          name: '${p["name"]}',
                          code: '${p["product_code"] ?? ""}',
                          quantityLabel: '${p["quantity"]}',
                          units: units(p),
                        );
                      },
                    ),
                  ),
              ],
            );
          },
        ),
      ),
    );
  }

  Widget _buildSignInSection(
    BuildContext context,
    YuvaColors yuva,
    bool showLogin,
  ) {
    final theme = Theme.of(context);
    const fieldLabels = ['HTTPS server', 'Shop ID', 'Username', 'Password'];

    return Center(
      child: ConstrainedBox(
        constraints: const BoxConstraints(maxWidth: 460),
        child: Card(
          child: Padding(
            padding: const EdgeInsets.all(20),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Row(
                  children: [
                    Container(
                      width: 44,
                      height: 44,
                      decoration: BoxDecoration(
                        gradient: LinearGradient(
                          colors: [yuva.heroStart, yuva.heroEnd],
                        ),
                        borderRadius: BorderRadius.circular(12),
                      ),
                      child: Icon(
                        Icons.storefront_rounded,
                        color: yuva.onHero,
                      ),
                    ),
                    const SizedBox(width: 12),
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            'Owner Sign In',
                            style: theme.textTheme.titleMedium?.copyWith(
                              fontWeight: FontWeight.w700,
                            ),
                          ),
                          Text(
                            'Early access · sample sales and stock only. No billing or GST invoices.',
                            style: theme.textTheme.bodySmall?.copyWith(
                              color: theme.colorScheme.onSurfaceVariant,
                            ),
                          ),
                        ],
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: 16),
                if ((Platform.isAndroid || widget.choosePairing != null) && (pairing == null || manualLogin)) ...[
                  OutlinedButton.icon(
                    onPressed: busy ? null : () => importShop(),
                    icon: const Icon(Icons.folder_open_rounded),
                    label: const Text('Open pairing file'),
                  ),
                  const SizedBox(height: 10),
                ],
                if (pairing != null) ...[
                  FilledButton.icon(
                    onPressed: busy ? null : () => load(local: true),
                    icon: const Icon(Icons.wifi_rounded),
                    label: const Text('Open paired shop'),
                  ),
                  const SizedBox(height: 6),
                  TextButton(
                    onPressed: busy
                        ? null
                        : () => setState(() {
                              manualLogin = !manualLogin;
                              _obscurePassword = true;
                              fields[3].clear();
                            }),
                    child: Text(
                      manualLogin
                          ? 'Hide sign-in form'
                          : 'Use another server',
                    ),
                  ),
                ],
                if (showLogin) ...[
                  for (int i = 0; i < 4; i++) ...[
                    TextField(
                      controller: fields[i],
                      onChanged: i < 3
                          ? (_) => setState(() {
                              fields[3].clear();
                              _obscurePassword = true;
                            })
                          : null,
                      enabled: !busy,
                      obscureText: i == 3 && _obscurePassword,
                      autocorrect: false,
                      keyboardType:
                          i == 0 ? TextInputType.url : TextInputType.text,
                      textInputAction: i == 3
                          ? TextInputAction.done
                          : TextInputAction.next,
                      decoration: InputDecoration(
                        labelText: fieldLabels[i],
                        suffixIcon: i == 3
                            ? IconButton(
                                tooltip: _obscurePassword
                                    ? 'Show password'
                                    : 'Hide password',
                                onPressed: () => setState(
                                  () => _obscurePassword = !_obscurePassword,
                                ),
                                icon: Icon(
                                  _obscurePassword
                                      ? Icons.visibility_outlined
                                      : Icons.visibility_off_outlined,
                                ),
                              )
                            : null,
                      ),
                    ),
                    const SizedBox(height: 12),
                  ],
                  FilledButton(
                    onPressed: busy ? null : () => load(),
                    child: const Text('Sign in'),
                  ),
                  const SizedBox(height: 8),
                  const Text('For a forgotten password, contact the shop administrator. '
                      'A read-only pairing file cannot change your password.'),
                ],
                TextButton.icon(
                  onPressed: busy ? null : openCommandCenter,
                  icon: const Icon(Icons.dashboard_customize_outlined),
                  label: const Text('Owner Command Center'),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
