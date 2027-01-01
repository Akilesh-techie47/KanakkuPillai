import 'dart:async';
import 'dart:math';

import 'package:material_ui/material_ui.dart';

import 'kp_locale.dart';

import 'shop_api.dart' as shop;
import 'dialog_route.dart';
import 'purchase_page.dart';
import 'sale_ui.dart';
import 'valuation_page.dart';
import 'backup_card.dart';
import 'receipt_share.dart';
import 'session_reconcile.dart';
import 'workspace_navigation.dart';

void main() => runApp(KanakkuPillaiMobile(api: NativeShopApi()));

typedef NativeShopApi = shop.NativeShopApi;
typedef DataRow = shop.Row;

class KanakkuPillaiMobile extends StatefulWidget {
  const KanakkuPillaiMobile({
    super.key,
    required this.api,
    this.languagePreference = const KpNativeLanguagePreference(),
  });
  final KpLanguagePreference languagePreference;
  final shop.ShopApi api;
  @override
  State<KanakkuPillaiMobile> createState() => _KanakkuPillaiMobileState();
}

class _KanakkuPillaiMobileState extends State<KanakkuPillaiMobile>
    with WidgetsBindingObserver {
  DataRow? session;
  String? error;
  bool busy = true;
  int theme = 0;
  int _generation = 0;
  String _uiLocale = 'en';
  int _localeGeneration = 0;
  Future<void> _localeWrite = Future<void>.value();
  final _messages = GlobalKey<ScaffoldMessengerState>();
  final _navigator = GlobalKey<NavigatorState>();
  bool _privacyCovered = false;
  bool _foreground = true;
  int _authViewEpoch = 0;
  Timer? _expiry;

  void _scheduleExpiry(DataRow? data) {
    _expiry?.cancel();
    _expiry = null;
    final raw = data?['sessionRemainingMs'];
    if (!_foreground || raw is! int || raw <= 0) return;
    // Native monotonic clock is authoritative; this timer only hides/rechecks the UI.
    _expiry = Timer(Duration(milliseconds: raw), () {
      if (mounted && _foreground) unawaited(_foregroundCheck());
    });
  }

  void _cover() {
    if (!mounted) return;
    _expiry?.cancel();
    _expiry = null;
    ++_generation;
    FocusManager.instance.primaryFocus?.unfocus();
    setState(() {
      _privacyCovered = true;
      // A partially typed credential is never kept across a privacy boundary.
      if (session?['role'] == null) ++_authViewEpoch;
    });
  }

  Future<void> _foregroundCheck() async {
    if (!mounted || !_foreground) return;
    _cover();
    // Cancel private modal routes before uncovering the new verified state.
    _navigator.currentState?.popUntil((route) => route.isFirst);
    final generation = ++_generation;
    try {
      final next = shop.row(await widget.api.call('state'));
      if (!mounted || !_foreground || generation != _generation) return;
      setState(() {
        session = next;
        busy = false;
        error = null;
        _privacyCovered = false;
      });
      _scheduleExpiry(next);
    } catch (e) {
      if (!mounted || !_foreground || generation != _generation) return;
      setState(() {
        session = null;
        busy = false;
        error = shop.messageFor(e);
        _privacyCovered = false;
      });
    }
  }

  void _nativeLocked() {
    if (!mounted) return;
    _cover();
    if (_foreground) unawaited(_foregroundCheck());
  }

  Future<void> _restoreLanguage() async {
    final revision = _localeGeneration;
    final code = await widget.languagePreference.load();
    if (mounted && revision == _localeGeneration) {
      setState(() => _uiLocale = kpLocaleOrEnglish(code));
    }
  }

  void _chooseLanguage(String code) {
    if (!kpLocaleSelectable(code)) return;
    final revision = ++_localeGeneration;
    setState(() => _uiLocale = code);
    _localeWrite = _localeWrite.then((_) async {
      try {
        await widget.languagePreference.save(code);
      } catch (_) {
        if (mounted && revision == _localeGeneration) {
          _messages.currentState?.showSnackBar(
            const SnackBar(
              content: Text(
                'Language set for this session; could not save it.',
              ),
            ),
          );
        }
      }
    });
  }

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    final api = widget.api;
    if (api is NativeShopApi) api.setPrivacyListener(_nativeLocked);
    unawaited(_restoreLanguage());
    unawaited(refresh());
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    _expiry?.cancel();
    final api = widget.api;
    if (api is NativeShopApi) api.setPrivacyListener(null);
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    _foreground = state == AppLifecycleState.resumed;
    if (_foreground) {
      unawaited(_foregroundCheck());
    } else {
      // The workspace is covered, not authenticated or disposed by a routine task switch.
      _cover();
    }
  }

  Future<void> refresh() async {
    if (!mounted || !_foreground) return;
    _expiry?.cancel();
    final generation = ++_generation;
    if (mounted)
      setState(() {
        busy = true;
        session = null;
        error = null;
      });
    try {
      final next = shop.row(await widget.api.call('state'));
      if (mounted && _foreground && generation == _generation) {
        setState(() => session = next);
        _scheduleExpiry(next);
      }
    } catch (e) {
      if (mounted && generation == _generation)
        setState(() => error = shop.messageFor(e));
    } finally {
      if (mounted && _foreground && generation == _generation) {
        setState(() {busy = false; _privacyCovered = false;});
      }
    }
  }

  Future<void> reconcilePrivateWorkflowSession() async {
    if (!mounted || !_foreground || _privacyCovered) return;
    final generation = ++_generation;
    try {
      final next = shop.row(await widget.api.call('state'));
      if (!mounted || generation != _generation) return;
      // Preserve the current workspace if the native action was denied before logout.
      if (!busy && error == null &&
          session?['username'] == next['username'] &&
          session?['role'] == next['role'] &&
          session?['shop'] == next['shop'] &&
          session?['configured'] == next['configured'] &&
          session?['locked'] == next['locked']) {
        _scheduleExpiry(next);
        return;
      }
      update(next);
    } catch (e) {
      if (mounted && generation == _generation) {
        setState(() {
          session = null;
          busy = false;
          error = shop.messageFor(e);
        });
      }
    }
  }
  void update(DataRow data) {
    if (!mounted || !_foreground || _privacyCovered) return;
    ++_generation;
    setState(() {
      session = data;
      busy = false;
      error = null;
    });
    _scheduleExpiry(data);
  }

  ThemeData themeData() {
    final dark = theme == 1 || theme == 2;
    final seed = switch (theme) {
      1 => const Color(0xffba8d66),
      2 => const Color(0xffa2c3b5),
      _ => const Color(0xff692840),
    };
    final color = ColorScheme.fromSeed(
      seedColor: seed,
      brightness: dark ? Brightness.dark : Brightness.light,
    );
    return ThemeData(
      useMaterial3: true,
      colorScheme: color,
      scaffoldBackgroundColor: switch (theme) {
        1 => const Color(0xff211c18),
        2 => const Color(0xff212725),
        _ => const Color(0xfffdf5e6),
      },
      inputDecorationTheme: const InputDecorationTheme(
        border: OutlineInputBorder(),
        filled: true,
      ),
    );
  }

  @override
  Widget build(BuildContext context) => MaterialApp(
    title: 'KanakkuPillai Mobile',
    debugShowCheckedModeBanner: false,
    theme: themeData(),
    scaffoldMessengerKey: _messages,
    navigatorKey: _navigator,
    // Only app-owned labels are localized in this preview; framework strings remain English.
    builder: (context, child) => SessionReconcileScope(
      reconcile: reconcilePrivateWorkflowSession,
      child: KpLocaleScope(
      code: _uiLocale,
      onChanged: _chooseLanguage,
      child: Directionality(
        textDirection: kpRightToLeft(_uiLocale)
            ? TextDirection.rtl
            : TextDirection.ltr,
        child: Stack(
          fit: StackFit.expand,
          children: [
            Offstage(
              offstage: _privacyCovered,
              child: ExcludeSemantics(
                excluding: _privacyCovered,
                child: child ?? const SizedBox.shrink(),
              ),
            ),
            if (_privacyCovered)
              const Material(
                child: Center(child: Text('KanakkuPillai Mobile • Securing workspace')),
              ),
          ],
        ),
      ),
    ),
    ),
    home: busy
        ? const Scaffold(body: Center(child: CircularProgressIndicator()))
        : error != null
        ? Scaffold(
            body: Center(
              child: Column(
                mainAxisSize: MainAxisSize.min,
                children: [
                  Text(error!),
                  FilledButton(
                    onPressed: refresh,
                    child: Text(kpRender(_uiLocale, 'retry')),
                  ),
                ],
              ),
            ),
          )
        : session?['locked'] == true
        ? SessionLockScreen(
            key: ValueKey('lock-$_authViewEpoch'),
            api: widget.api,
            onSession: update,
            onSignOut: () async {await widget.api.call('logout'); await refresh();},
          )
        : session?['role'] == null
        ? AuthScreen(
            key: ValueKey('auth-$_authViewEpoch'),
            api: widget.api,
            configured: session?['configured'] == true,
            onSession: update,
          )
        : Workspace(
            key: ValueKey('${session!['username']}:${session!['role']}'),
            api: widget.api,
            session: session!,
            onLogout: () async {
              await widget.api.call('logout');
              await refresh();
            },
            theme: theme,
            onTheme: (value) => setState(() => theme = value),
          ),
  );
}

/// Reauthenticate the one existing native account; no saved password, no fake PIN.
class SessionLockScreen extends StatefulWidget {
  const SessionLockScreen({super.key, required this.api, required this.onSession, required this.onSignOut});
  final shop.ShopApi api;
  final ValueChanged<DataRow> onSession;
  final Future<void> Function() onSignOut;
  @override
  State<SessionLockScreen> createState() => _SessionLockScreenState();
}

class _SessionLockScreenState extends State<SessionLockScreen> {
  final password = TextEditingController();
  bool busy = false;
  String? error;
  @override
  void dispose() {password.dispose(); super.dispose();}
  Future<void> unlock() async {
    if (busy) return;
    setState(() {busy = true; error = null;});
    try {
      final result = await widget.api.call('unlock', {'password': password.text});
      if (mounted) widget.onSession(shop.row(result));
    } catch (e) {
      if (mounted) setState(() => error = shop.messageFor(e));
    } finally {
      if (mounted) {password.clear(); setState(() => busy = false);}
    }
  }
  Future<void> signOut() async {
    if (busy) return;
    password.clear();
    setState(() {busy = true; error = null;});
    try {await widget.onSignOut();}
    catch (e) {if (mounted) setState(() => error = shop.messageFor(e));}
    finally {if (mounted) setState(() => busy = false);}
  }
  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('KanakkuPillai Mobile'), actions: const [KpLanguageMenu()]),
    body: SafeArea(child: Center(child: ConstrainedBox(
      constraints: const BoxConstraints(maxWidth: 480),
      child: ListView(shrinkWrap: true, padding: const EdgeInsets.all(24), children: [
        Icon(Icons.lock_outline, size: 64, color: Theme.of(context).colorScheme.primary),
        const SizedBox(height: 16),
        Text('Workspace locked', style: Theme.of(context).textTheme.headlineMedium, textAlign: TextAlign.center),
        const Text('Unlock with your current account password. Your session ends 12 hours after signing in.', textAlign: TextAlign.center),
        const SizedBox(height: 24),
        TextField(key: const ValueKey('session-unlock-password'), controller: password, obscureText: true,
          enableSuggestions: false, autocorrect: false, onSubmitted: (_) => unlock(),
          decoration: const InputDecoration(labelText: 'Current password')),
        if (error != null) ...[const SizedBox(height: 8), ErrorText(error!)],
        const SizedBox(height: 16),
        FilledButton(onPressed: busy ? null : unlock, child: Text(kpLabel(context, busy ? 'Please wait…' : 'Unlock'))),
        TextButton(onPressed: busy ? null : signOut, child: Text(kpLabel(context, 'Sign out'))),
      ]),
    ))),
  );
}

class AuthScreen extends StatefulWidget {
  const AuthScreen({
    super.key,
    required this.api,
    required this.configured,
    required this.onSession,
  });
  final shop.ShopApi api;
  final bool configured;
  final ValueChanged<DataRow> onSession;
  @override
  State<AuthScreen> createState() => _AuthScreenState();
}

class _AuthScreenState extends State<AuthScreen> {
  final shopName = TextEditingController();
  final username = TextEditingController();
  final password = TextEditingController();
  final confirm = TextEditingController();
  bool busy = false;
  String? error;
  @override
  void dispose() {
    for (final controller in [shopName, username, password, confirm]) {
      controller.dispose();
    }
    super.dispose();
  }

  Future<void> submit() async {
    if (busy) return;
    if (!widget.configured && password.text != confirm.text) {
      setState(() => error = 'Passwords do not match.');
      return;
    }
    setState(() {
      busy = true;
      error = null;
    });
    try {
      final result = shop.row(
        await widget.api.call(widget.configured ? 'login' : 'setup', {
          'username': username.text,
          'password': password.text,
          if (!widget.configured) 'shop': shopName.text,
        }),
      );
      password.clear();
      confirm.clear();
      if (mounted) widget.onSession(result);
    } catch (e) {
      if (mounted) setState(() => error = shop.messageFor(e));
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> restoreEmptyInstallation() async {
    if (busy || widget.configured || !allowNewShopRestore) return;
    password.clear();
    confirm.clear();
    setState(() {busy = true; error = null;});
    bool launched = false;
    try {
      await widget.api.call('backupRestoreNew');
      launched = true;
    } catch (_) {
      if (mounted) setState(() => error = 'Restore screen could not be opened. Return to setup and retry.');
    } finally {
      if (mounted) {
        setState(() => busy = false);
        if (launched) {
          try {
            final result = shop.row(await widget.api.call('state'));
            if (mounted) widget.onSession(result);
          } catch (_) {
            // The native private Activity may own foreground; root checks on resume.
          }
        }
      }
    }
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(
      title: const Text('KanakkuPillai Mobile'),
      actions: const [KpLanguageMenu()],
    ),
    body: SafeArea(
      child: Center(
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 480),
          child: ListView(
            shrinkWrap: true,
            padding: const EdgeInsets.all(24),
            children: [
              Icon(
                Icons.storefront_outlined,
                size: 72,
                color: Theme.of(context).colorScheme.primary,
              ),
              const SizedBox(height: 16),
              Text(
                kpLabel(
                  context,
                  widget.configured ? 'Welcome back' : 'Set up your local shop',
                ),
                style: Theme.of(context).textTheme.headlineMedium,
                textAlign: TextAlign.center,
              ),
              const SizedBox(height: 8),
              const Text(
                'Offline-first. Independent of the desktop and Assistant.',
                textAlign: TextAlign.center,
              ),
              const SizedBox(height: 24),
              if (!widget.configured) ...[
                TextField(
                  key: const Key('shop'),
                  controller: shopName,
                  textInputAction: TextInputAction.next,
                  decoration: InputDecoration(
                    labelText: kpLabel(context, 'Shop name'),
                  ),
                ),
                const SizedBox(height: 12),
              ],
              TextField(
                key: const Key('username'),
                controller: username,
                textInputAction: TextInputAction.next,
                autocorrect: false,
                decoration: InputDecoration(
                  labelText: kpLabel(context, 'Username'),
                ),
              ),
              const SizedBox(height: 12),
              TextField(
                key: const Key('password'),
                controller: password,
                obscureText: true,
                enableSuggestions: false,
                autocorrect: false,
                decoration: InputDecoration(
                  labelText: kpLabel(context, 'Password (12+ characters)'),
                ),
              ),
              if (!widget.configured) ...[
                const SizedBox(height: 12),
                TextField(
                  controller: confirm,
                  obscureText: true,
                  enableSuggestions: false,
                  autocorrect: false,
                  decoration: InputDecoration(
                    labelText: kpLabel(context, 'Confirm password'),
                  ),
                ),
              ],
              if (error != null) ...[
                const SizedBox(height: 12),
                ErrorText(error!),
              ],
              const SizedBox(height: 18),
              FilledButton(
                onPressed: busy ? null : submit,
                child: Text(
                  kpLabel(
                    context,
                    busy
                        ? 'Please wait…'
                        : widget.configured
                        ? 'Sign in'
                        : 'Create admin',
                  ),
                ),
              ),
              const SizedBox(height: 16),
              if (widget.configured)
                TextButton(
                  onPressed: busy ? null : () async {
                    password.clear();
                    final changed = await accountDialog(context, widget.api, recover: true);
                    if (changed && mounted) {
                      setState(() => error = null);
                      ScaffoldMessenger.of(context).showSnackBar(
                        const SnackBar(content: Text('Password changed. Sign in and save a new code.')),
                      );
                    }
                  },
                  child: const Text('Forgot password?'),
                )
              else ...[
                if (allowNewShopRestore) OutlinedButton(
                  key: const ValueKey('restore-new-shop'),
                  onPressed: busy ? null : restoreEmptyInstallation,
                  child: const Text('Restore encrypted backup to empty installation'),
                ),
                const Text('Backup restore is not available in this early-access version.'),
                const Text('After signing in, open Employees and save an offline recovery code.'),
              ],
              const Text(
                'Early access • use sample data only; not for live billing or GST invoices.',
                textAlign: TextAlign.center,
                style: TextStyle(fontSize: 12),
              ),
            ],
          ),
        ),
      ),
    ),
  );
}

const bool allowNewShopRestore = false;

class ErrorText extends StatelessWidget {
  const ErrorText(this.text, {super.key});
  final String text;
  @override
  Widget build(BuildContext context) => Text(
    kpLabel(context, text),
    style: TextStyle(
      color: Theme.of(context).colorScheme.error,
      fontWeight: FontWeight.w600,
    ),
  );
}

class Workspace extends StatefulWidget {
  const Workspace({
    super.key,
    required this.api,
    required this.session,
    required this.onLogout,
    required this.theme,
    required this.onTheme,
  });
  final shop.ShopApi api;
  final DataRow session;
  final Future<void> Function() onLogout;
  final int theme;
  final ValueChanged<int> onTheme;
  @override
  State<Workspace> createState() => _WorkspaceState();
}

class _WorkspaceState extends State<Workspace> {
  int index = 0;
  final Set<int> visited = {0};
  @override
  Widget build(BuildContext context) {
    final role = widget.session['role'] as String;
    final isAdmin = role == 'ADMIN';
    final stock = role == 'STOCK_MANAGER';
    final tabs = <(String, IconData, Widget)>[
      (
        'Home',
        Icons.dashboard_outlined,
        HomePage(api: widget.api, role: role, active: index == 0),
      ),
      if (!stock)
        ('Billing', Icons.point_of_sale, BillingPage(api: widget.api)),
      (
        'Stock',
        Icons.inventory_2_outlined,
        StockPage(
          api: widget.api,
          role: role,
          active: index == (stock ? 1 : 2),
        ),
      ),
      if (!stock)
        (
          'Receipts',
          Icons.receipt_long_outlined,
          HistoryPage(api: widget.api, allowReturn: isAdmin),
        ),
      if (stock || isAdmin)
        ('Movements', Icons.history, MovementsPage(api: widget.api)),
      if (isAdmin)
        (
          'Purchases',
          Icons.shopping_cart_outlined,
          PurchasePage(api: widget.api),
        ),
      if (isAdmin) ('Users', Icons.people_outline, UsersPage(api: widget.api)),
    ];
    final billingTyping = tabs[index].$1 == 'Billing' && MediaQuery.viewInsetsOf(context).bottom > 0;
    return PopScope(
      canPop: false,
      onPopInvokedWithResult: (didPop, result) {
        if (!didPop && index != 0) setState(() => index = 0);
      },
      child: Scaffold(
      appBar: AppBar(
        title: Text(
          widget.session['shop'] as String? ?? 'KanakkuPillai Mobile',
        ),
        actions: [
          const KpLanguageMenu(),
          PopupMenuButton<int>(
            tooltip: kpLabel(context, 'Change theme'),
            initialValue: widget.theme,
            icon: const Icon(Icons.palette_outlined),
            onSelected: widget.onTheme,
            itemBuilder: (_) => [
              PopupMenuItem(value: 0, child: Text('Ledger paper')),
              PopupMenuItem(value: 1, child: Text('Dark wood')),
              PopupMenuItem(value: 2, child: Text('Slate board')),
            ],
          ),
          IconButton(
            tooltip: kpLabel(context, 'Sign out'),
            icon: const Icon(Icons.logout),
            onPressed: () async {
              try {
                await widget.onLogout();
              } catch (e) {
                if (context.mounted)
                  ScaffoldMessenger.of(
                    context,
                  ).showSnackBar(SnackBar(content: Text(kpLabel(context, shop.messageFor(e)))));
              }
            },
          ),
        ],
      ),
      body: LayoutBuilder(
        builder: (context, constraints) {
          final compactIdentity = constraints.maxWidth < 420 ||
              MediaQuery.textScalerOf(context).scale(14) >= 21;
          final roleLabel = kpLabel(context, shop.roleLabel(role));
          final localLabel = kpLabel(context, 'Local shop');
          final identity = Material(
            color: Theme.of(context).colorScheme.secondaryContainer,
            child: Padding(
              padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
              child: Row(
                crossAxisAlignment: compactIdentity
                    ? CrossAxisAlignment.start : CrossAxisAlignment.center,
                children: [
                  const Icon(Icons.verified_user_outlined, size: 17),
                  const SizedBox(width: 8),
                  if (compactIdentity)
                    // A fixed right-hand label at 2x text exhausted almost all
                    // width for the role and wrapped it into a huge vertical header.
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        mainAxisSize: MainAxisSize.min,
                        children: [
                          Text('$roleLabel • ${widget.session['username']}'),
                          Text(localLabel, style: const TextStyle(fontSize: 12)),
                        ],
                      ),
                    )
                  else ...[
                    Expanded(
                      child: Text('${widget.session['username']} • $roleLabel'),
                    ),
                    Text(localLabel, style: const TextStyle(fontSize: 12)),
                  ],
                ],
              ),
            ),
          );
          return Column(
            children: [
              billingTyping
                  ? const SizedBox.shrink()
                  : compactIdentity
                  ? ConstrainedBox(
                      // Preserve full scaled text and a scrollable identity
                      // instead of consuming the workspace with a fixed header.
                      constraints: BoxConstraints(maxHeight: constraints.maxHeight * 0.28),
                      child: SingleChildScrollView(
                        key: const ValueKey('workspace-identity-scroll'),
                        primary: false,
                        child: identity,
                      ),
                    )
                  : identity,
              Expanded(
                child: IndexedStack(
                  index: index,
                  children: [
                    for (var i = 0; i < tabs.length; i++)
                      KeyedSubtree(
                        key: ValueKey(tabs[i].$1),
                        child: visited.contains(i)
                            ? tabs[i].$3
                            : const SizedBox.shrink(),
                      ),
                  ],
                ),
              ),
            ],
          );
        },
      ),
      bottomNavigationBar: billingTyping
          ? null
          : WorkspaceNavigation(
              tabs: [
                for (final tab in tabs)
                  (id: tab.$1, label: kpLabel(context, tab.$1), icon: tab.$2),
              ],
              index: index,
              onSelected: (i) => setState(() {
                index = i;
                visited.add(i);
              }),
            ),
      ),
    );
  }
}
class Section extends StatelessWidget {
  const Section({
    super.key,
    required this.title,
    this.action,
    required this.child,
  });
  final String title;
  final Widget? action;
  final Widget child;
  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.all(12),
    child: LayoutBuilder(
      builder: (context, constraints) {
        final largeText = MediaQuery.textScalerOf(context).scale(14) >= 21;
        final boundedHeader = largeText || constraints.maxHeight < 180;
        final header = Row(
          children: [
            Expanded(
              child: Text(
                kpLabel(context, title),
                style: Theme.of(context).textTheme.titleLarge,
              ),
            ),
            if (action != null) action!,
          ],
        );
        return Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            if (boundedHeader)
              ConstrainedBox(
                // Never let a title/actions header consume the entire body;
                // full heading and controls remain scrollable at large text.
                constraints: BoxConstraints(maxHeight: min(150.0, constraints.maxHeight * 0.42)),
                child: SingleChildScrollView(
                  primary: false,
                  child: header,
                ),
              )
            else
              header,
            SizedBox(height: min(6.0, constraints.maxHeight * 0.06)),
            Expanded(child: child),
          ],
        );
      },
    ),
  );
}
class LoadRows extends StatelessWidget {
  const LoadRows({
    super.key,
    required this.future,
    required this.onRetry,
    required this.builder,
  });
  final Future<List<DataRow>> future;
  final VoidCallback onRetry;
  final Widget Function(List<DataRow>) builder;
  @override
  Widget build(BuildContext context) => FutureBuilder<List<DataRow>>(
    future: future,
    builder: (context, snapshot) {
      if (snapshot.connectionState != ConnectionState.done)
        return const Center(child: CircularProgressIndicator());
      if (snapshot.hasError)
        return Center(
          child: SingleChildScrollView(primary: false, child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              ErrorText(kpLabel(context, shop.messageFor(snapshot.error!))),
              TextButton(
                onPressed: onRetry,
                child: Text(kpLabel(context, 'Retry')),
              ),
            ],
          ),
          ),
        );
      return builder(snapshot.data ?? []);
    },
  );
}

class HomePage extends StatefulWidget {
  const HomePage({
    super.key,
    required this.api,
    required this.role,
    this.active = true,
  });
  final shop.ShopApi api;
  final String role;
  final bool active;
  @override
  State<HomePage> createState() => _HomePageState();
}

class _HomePageState extends State<HomePage> {
  late Future<List<DataRow>> load;
  @override
  void initState() {
    super.initState();
    reload();
  }

  @override
  void didUpdateWidget(covariant HomePage oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (!oldWidget.active && widget.active) reload();
  }

  void reload() {
    load = widget.api.call('products').then(shop.rows);
  }

  @override
  Widget build(BuildContext context) => Section(
    title: 'Workspace',
    action: IconButton(
      tooltip: kpLabel(context, 'Refresh'),
      onPressed: () => setState(reload),
      icon: const Icon(Icons.refresh),
    ),
    child: LoadRows(
      future: load,
      onRetry: () => setState(reload),
      builder: (items) {
        final low = items
            .where((x) => (x['quantity'] as int) <= (x['threshold'] as int))
            .length;
        final total = items.fold<int>(
          0,
          (sum, x) => sum + (x['quantity'] as int),
        );
        return ListView(
          children: [
            Card(
              child: Padding(
                padding: const EdgeInsets.all(18),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      'Standalone shop',
                      style: Theme.of(context).textTheme.headlineSmall,
                    ),
                    const Text(
                      'Your shop stays on this phone unless you explicitly export an encrypted backup. No pairing required.',
                    ),
                  ],
                ),
              ),
            ),
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: [
                _metric('Products', items.length, Icons.inventory_2_outlined),
                _metric('Units in stock', total, Icons.widgets_outlined),
                _metric('Low-stock items', low, Icons.warning_amber_outlined),
              ],
            ),
            const SizedBox(height: 16),
            BackupCard(api: widget.api, role: widget.role),
            const Card(
              child: ListTile(
                leading: Icon(Icons.info_outline),
                title: Text('What you can try'),
                subtitle: Text(
                  'Stock, cash sales, returns and encrypted backups. Encrypted backup verification and practice restoration do not restore your shop. Live restore, full accounting, printing and GST invoices are not available.',
                ),
              ),
            ),
          ],
        );
      },
    ),
  );
  Widget _metric(String title, int n, IconData icon) => SizedBox(
    width: 155,
    child: Card(
      child: Padding(
        padding: const EdgeInsets.all(14),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Icon(icon),
            const SizedBox(height: 6),
            Text('$n', style: Theme.of(context).textTheme.headlineMedium),
            Text(kpLabel(context, title)),
          ],
        ),
      ),
    ),
  );
}

Future<bool> accountDialog(BuildContext context, shop.ShopApi api,
    {bool recover = false, DataRow? employee}) {
  final rotate = !recover && employee == null;
  return recordDialog(
    context,
    recover ? 'Recover owner access' : rotate ? 'Offline recovery' : 'Reset password for ${employee!["username"]}',
    [
      if (recover) ...[('Username', ''), ('Recovery code', '')]
      else ('Admin password', ''),
      if (!rotate) ...[('New password', ''), ('Confirm password', '')],
    ],
    (fields) async {
      if (!rotate && fields['New password'] != fields['Confirm password']) {
        throw const FormatException('Passwords do not match.');
      }
      await api.call(recover ? 'recoverOwner' : rotate ? 'rotateOwnerCode' : 'resetEmployee', {
        'confirmed': true,
        if (recover) 'username': fields['Username'],
        if (recover) 'code': fields['Recovery code'],
        if (!recover) 'password': fields['Admin password'],
        if (!rotate) 'newPassword': fields['New password'],
        if (employee != null) 'id': employee['id'],
      });
    },
    hint: recover
        ? 'Use the code previously saved on this phone. Staff must ask the Admin. Email and SMS are unavailable. Use 12–128 characters.'
        : rotate ? 'This replaces any previous code. Write the new code down and store it safely.'
                 : 'Changing this employee password ends their session. Use 12–128 characters.',
    action: rotate ? 'Generate new code' : 'Change password',
  );
}

Future<bool> recordDialog(
  BuildContext context,
  String title,
  List<(String, String)> fields,
  Future<void> Function(Map<String, String>) submit, {
  String? hint, String action = 'Save',
}) async {
  bool privateField(String label) => label.toLowerCase().contains('password') || label == 'Recovery code';
  final controllers = {
    for (final field in fields) field.$1: TextEditingController(text: field.$2),
  };
  String? error;
  bool busy = false;
  try {
    return await showManagedDialog<bool>(
          context: context,
          barrierDismissible: false,
          builder: (dialogContext) => StatefulBuilder(
            builder: (dialogContext, update) => AlertDialog(
              title: Text(kpLabel(context, title)),
              content: SingleChildScrollView(
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    if (hint != null) Text(hint),
                    for (final field in fields)
                      Padding(
                        padding: const EdgeInsets.only(bottom: 10),
                        child: TextField(
                          controller: controllers[field.$1],
                          obscureText: privateField(field.$1),
                          autocorrect: !privateField(field.$1),
                          enableSuggestions: !privateField(field.$1),
                          decoration: InputDecoration(
                            labelText: kpLabel(context, field.$1),
                          ),
                        ),
                      ),
                    if (error != null) ErrorText(error!),
                  ],
                ),
              ),
              actions: [
                TextButton(
                  onPressed: busy
                      ? null
                      : () => Navigator.pop(dialogContext, false),
                  child: Text(kpLabel(context, 'Cancel')),
                ),
                FilledButton(
                  onPressed: busy
                      ? null
                      : () async {
                          update(() {
                            busy = true;
                            error = null;
                          });
                          try {
                            await submit({
                              for (final x in controllers.entries)
                                x.key: x.value.text,
                            });
                            if (dialogContext.mounted)
                              Navigator.pop(dialogContext, true);
                          } catch (e) {
                            if (dialogContext.mounted)
                              update(() {
                                busy = false;
                                error = shop.messageFor(e);
                              });
                          }
                        },
                  child: Text(kpLabel(context, busy ? 'Saving…' : action)),
                ),
              ],
            ),
          ),
        ) ??
        false;
  } finally {
    for (final controller in controllers.values) {
      controller.dispose();
    }
  }
}

class StockPage extends StatefulWidget {
  const StockPage({
    super.key,
    required this.api,
    required this.role,
    this.active = true,
  });
  final shop.ShopApi api;
  final String role;
  final bool active;
  @override
  State<StockPage> createState() => _StockPageState();
}

class _StockPageState extends State<StockPage> {
  late Future<List<DataRow>> load;
  String search = '';
  @override
  void initState() {
    super.initState();
    reload();
  }

  @override
  void didUpdateWidget(covariant StockPage oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (!oldWidget.active && widget.active) reload();
  }

  void reload() {
    load = widget.api.call('products').then(shop.rows);
  }

  Future<void> add() async {
    await recordDialog(
      context,
      'New product',
      [
        ('SKU', ''),
        ('Name', ''),
        ('Category', 'General'),
        ('Opening quantity', '0'),
        ('Low stock threshold', '5'),
        ('Selling price (₹)', '0.00'),
      ],
      (f) async {
        await widget.api.call('createProduct', {
          'sku': f['SKU'],
          'name': f['Name'],
          'category': f['Category'],
          'quantity': shop.whole(f['Opening quantity']!, label: 'Quantity'),
          'threshold': shop.whole(
            f['Low stock threshold']!,
            label: 'Threshold',
          ),
          'sell_paise': shop.paise(f['Selling price (₹)']!),
        });
        // The native mutation has committed. Refresh while the dialog is still mounted;
        // the read future owns any refresh error, not the completed mutation.
        if (mounted) setState(reload);
      },
    );
  }

  Future<void> adjust(DataRow p) async {
    final valued = widget.role == 'ADMIN' && p['valuation_enabled'] == 1;
    await recordDialog(
      context,
      'Adjust ${p['sku']}',
      [
        ('Signed quantity change', '0'),
        ('Reason', ''),
        if (valued) ('Incoming total value ₹ (positive qty only)', '0.00'),
      ],
      (f) async {
        final delta = shop.whole(
          f['Signed quantity change']!,
          label: 'Adjustment',
          min: -1000000,
        );
        await widget.api.call('adjustStock', {
          'id': p['id'],
          'delta': delta,
          'reason': f['Reason'],
          'expected_stock': p['quantity'],
          if (valued)
            'incoming_value_paise': shop.paise(
              f['Incoming total value ₹ (positive qty only)']!,
            ),
        });
        // The native mutation has committed. Refresh while the dialog is still mounted;
        // the read future owns any refresh error, not the completed mutation.
        if (mounted) setState(reload);
      },
    );
  }

  @override
  Widget build(BuildContext context) => Section(
    title: 'Inventory',
    action: Row(
      children: [
        IconButton(
          tooltip: kpLabel(context, 'Refresh'),
          onPressed: () => setState(reload),
          icon: const Icon(Icons.refresh),
        ),
        if (widget.role == 'ADMIN')
          IconButton(
            tooltip: kpLabel(context, 'Inventory valuation'),
            icon: const Icon(Icons.account_balance_outlined),
            onPressed: () async {
              await Navigator.of(context).push(
                MaterialPageRoute<void>(
                  builder: (_) => ValuationPage(api: widget.api),
                ),
              );
              if (mounted) setState(reload);
            },
          ),
        if (widget.role == 'ADMIN')
          IconButton(
            tooltip: kpLabel(context, 'Add product'),
            onPressed: add,
            icon: const Icon(Icons.add_circle_outline),
          ),
      ],
    ),
    child: Column(
      children: [
        TextField(
          onChanged: (v) => setState(() => search = v.toLowerCase()),
          decoration: InputDecoration(
            prefixIcon: const Icon(Icons.search),
            labelText: kpLabel(context, 'Search SKU or name'),
          ),
        ),
        const SizedBox(height: 8),
        Expanded(
          child: LoadRows(
            future: load,
            onRetry: () => setState(reload),
            builder: (items) {
              final found = items
                  .where(
                    (x) => '${x['sku']} ${x['name']} ${x['category']}'
                        .toLowerCase()
                        .contains(search),
                  )
                  .toList();
              if (found.isEmpty)
                return Center(
                  child: Text(kpLabel(context, 'No products found.')),
                );
              return ListView.builder(
                itemCount: found.length,
                itemBuilder: (c, i) {
                  final p = found[i];
                  final low = (p['quantity'] as int) <= (p['threshold'] as int);
                  return Card(
                    child: ListTile(
                      leading: Icon(
                        low ? Icons.warning_amber : Icons.inventory_2_outlined,
                      ),
                      title: Text(p['name'] as String),
                      subtitle: Text(
                        '${p['sku']} • ${p['category']}\nStock: ${p['quantity']}${p['sell_paise'] is int ? ' • ${shop.money(p['sell_paise'] as int)}' : ''}',
                      ),
                      isThreeLine: true,
                      trailing: widget.role == 'CASHIER'
                          ? null
                          : Row(
                              mainAxisSize: MainAxisSize.min,
                              children: [
                                IconButton(
                                  tooltip: kpLabel(context, 'Adjust stock'),
                                  onPressed: () => adjust(p),
                                  icon: const Icon(Icons.edit_note),
                                ),
                                if (widget.role == 'ADMIN')
                                  IconButton(
                                    tooltip: kpLabel(context, 'Tax policy'),
                                    icon: const Icon(Icons.percent),
                                    onPressed: () async {
                                      final saved = await setProductTaxDialog(
                                        context,
                                        widget.api,
                                        p,
                                      );
                                      if (saved && mounted) setState(reload);
                                    },
                                  ),
                              ],
                            ),
                    ),
                  );
                },
              );
            },
          ),
        ),
      ],
    ),
  );
}

class BillingPage extends StatefulWidget {
  const BillingPage({super.key, required this.api});
  final shop.ShopApi api;
  @override
  State<BillingPage> createState() => _BillingPageState();
}

class _BillingPageState extends State<BillingPage> {
  late Future<List<DataRow>> load;
  final Map<int, int> cart = {};
  String search = '';
  String? pendingId, error;
  DataRow? pendingPayload;
  String discountType = 'FIXED';
  final discountController = TextEditingController();
  final searchController = TextEditingController();
  final searchFieldAnchor = GlobalKey();
  final discountFieldAnchor = GlobalKey();
  @override
  void dispose() {
    discountController.dispose();
    searchController.dispose();
    super.dispose();
  }

  bool busy = false;
  @override
  void initState() {
    super.initState();
    reload();
  }

  void reload() {
    load = widget.api.call('products').then(shop.rows);
  }

  String newId() {
    final random = Random.secure();
    return List.generate(
      16,
      (_) => random.nextInt(256).toRadixString(16).padLeft(2, '0'),
    ).join();
  }

  void change(int id, int delta, int available) {
    if (busy || pendingId != null) return;
    setState(() {
      final next = (cart[id] ?? 0) + delta;
      if (next <= 0)
        cart.remove(id);
      else if (next <= available)
        cart[id] = next;
    });
  }

  Future<void> checkout() async {
    if (busy || cart.isEmpty) return;
    setState(() {
      busy = true;
      error = null;
    });
    try {
      if (pendingPayload == null) {
        final discount = shop.paise(
          discountController.text.trim().isEmpty
              ? '0'
              : discountController.text,
        );
        final args = <String, Object?>{
          'items': [
            for (final x in cart.entries) {'id': x.key, 'qty': x.value},
          ],
          'discount_type': discountType,
          'discount_input': discount,
          'payment_mode': 'CASH',
        };
        final quote = shop.row(await widget.api.call('quoteSale', args));
        if (!mounted) return;
        final confirmed = await confirmSaleQuote(context, quote);
        if (!confirmed || !mounted) return;
        pendingId = newId();
        pendingPayload = {
          ...args,
          'request': pendingId,
          'quote_key': quote['quote_key'],
        };
      }
      final result = shop.row(await widget.api.call('sell', pendingPayload!));
      if (!mounted) return;
      setState(() {
        cart.clear();
        pendingId = null;
        pendingPayload = null;
        discountController.clear();
        reload();
      });
      await showReceipt(context, result, shareApi: widget.api);
    } catch (e) {
      if (mounted)
        setState(
          () => error = pendingPayload == null
              ? shop.messageFor(e)
              : '${shop.messageFor(e)} Check Receipts before retrying or clearing this cart.',
        );
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  @override
  Widget build(BuildContext context) => Section(
    title: 'New sale',
    action: IconButton(
      tooltip: kpLabel(context, 'Refresh'),
      onPressed: busy ? null : () => setState(reload),
      icon: const Icon(Icons.refresh),
    ),
    child: LoadRows(
      future: load,
      onRetry: () => setState(reload),
      builder: (items) {
        final byId = {for (final p in items) p['id'] as int: p};
        final total = cart.entries.fold<int>(
          0,
          (sum, x) =>
              sum + x.value * ((byId[x.key]?['sell_paise'] as int?) ?? 0),
        );
        final found = items
            .where(
              (p) => '${p['sku']} ${p['name']}'.toLowerCase().contains(search),
            )
            .toList();
        return LayoutBuilder(
          builder: (context, constraints) {
            final largeText = MediaQuery.textScalerOf(context).scale(14) >= 21;
            final stackFields = constraints.maxWidth < 420 || largeText;
            final compact = stackFields ||
                MediaQuery.viewInsetsOf(context).bottom > 0 ||
                constraints.maxHeight < ((pendingId != null || error != null) ? 400 : 300);
            final searchField = KeyedSubtree(
              key: searchFieldAnchor,
              child: TextField(
              key: const ValueKey('billing-search'),
              controller: searchController,
              onChanged: (v) => setState(() => search = v.toLowerCase()),
              decoration: InputDecoration(
                prefixIcon: const Icon(Icons.search),
                labelText: kpLabel(context, 'Find a product'),
              ),
              ),
            );

            Widget productCard(BuildContext c, int i) {
              final p = found[i], id = found[i]['id'] as int,
                  available = p['quantity'] as int;
              final qty = cart[id] ?? 0;
              final remove = IconButton(
                tooltip: 'Remove ${p['sku']}',
                onPressed: qty > 0 && !busy && pendingId == null
                    ? () => change(id, -1, available)
                    : null,
                icon: const Icon(Icons.remove_circle_outline),
              );
              final quantity = Text(
                '$qty',
                textAlign: TextAlign.center,
                style: const TextStyle(fontWeight: FontWeight.bold),
              );
              final add = IconButton(
                tooltip: 'Add ${p['sku']}',
                onPressed: qty < available && !busy && pendingId == null
                    ? () => change(id, 1, available)
                    : null,
                icon: const Icon(Icons.add_circle_outline),
              );
              final title = Text(p['name'] as String);
              final subtitle = Text(
                '${p['sku']} • Stock: $available • ${shop.money(p['sell_paise'] as int)}',
              );
              if (stackFields) {
                return Card(
                  child: Padding(
                    padding: const EdgeInsets.all(12),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: [
                        title,
                        subtitle,
                        Row(children: [remove, Expanded(child: quantity), add]),
                      ],
                    ),
                  ),
                );
              }
              return Card(
                child: ListTile(
                  title: title,
                  subtitle: subtitle,
                  trailing: Row(
                    mainAxisSize: MainAxisSize.min,
                    children: [remove, quantity, add],
                  ),
                ),
              );
            }

            final discountPicker = DropdownButton<String>(
              key: const ValueKey('bill-discount-type'),
              isExpanded: stackFields,
              value: discountType,
              items: const [
                DropdownMenuItem(value: 'FIXED', child: Text('Fixed ₹')),
                DropdownMenuItem(value: 'PERCENT', child: Text('Percent')),
              ],
              onChanged: busy || pendingId != null
                  ? null
                  : (v) {
                      if (v != null) setState(() => discountType = v);
                    },
            );
            final discountField = KeyedSubtree(
              key: discountFieldAnchor,
              child: TextField(
              key: const Key('bill-discount'),
              enabled: !busy && pendingId == null,
              controller: discountController,
              keyboardType: const TextInputType.numberWithOptions(decimal: true),
              decoration: InputDecoration(
                labelText: kpLabel(context, 'Discount (blank = 0)'),
              ),
              ),
            );
            final summary = Card(
              key: const ValueKey('billing-summary'),
              child: Padding(
                padding: const EdgeInsets.all(12),
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    Text(
                      '${cart.values.fold<int>(0, (a, b) => a + b)} units • ${shop.money(total)}',
                      key: const ValueKey('billing-total'),
                      style: Theme.of(context).textTheme.titleLarge,
                    ),
                    const Text('Quoted amount before discount/tax adjustment. Cash only.'),
                    if (stackFields)
                      Column(
                        crossAxisAlignment: CrossAxisAlignment.stretch,
                        children: [discountPicker, discountField],
                      )
                    else
                      Row(children: [discountPicker, Expanded(child: discountField)]),
                    const SizedBox(height: 8),
                    FilledButton(
                      key: const ValueKey('billing-review'),
                      onPressed: cart.isEmpty || busy ? null : checkout,
                      child: Text(kpLabel(
                        context,
                        busy
                            ? 'Saving.'
                            : pendingId == null
                            ? 'Review sale'
                            : 'Retry same request',
                      )),
                    ),
                    if (pendingId != null && !busy)
                      TextButton(
                        onPressed: () async {
                          final cancel = await showDialog<bool>(
                            context: context,
                            builder: (c) => AlertDialog(
                              title: Text(kpLabel(context, 'Clear pending cart?')),
                              content: const Text(
                                'Check Receipts first. If a sale already succeeded, clearing will not reverse it.',
                              ),
                              actions: [
                                TextButton(
                                  onPressed: () => Navigator.pop(c, false),
                                  child: Text(kpLabel(context, 'Keep')),
                                ),
                                TextButton(
                                  onPressed: () => Navigator.pop(c, true),
                                  child: Text(kpLabel(context, 'Clear cart')),
                                ),
                              ],
                            ),
                          );
                          if (cancel == true && mounted)
                            setState(() {
                              cart.clear();
                              pendingId = null;
                              pendingPayload = null;
                              error = null;
                              reload();
                            });
                        },
                        child: Text(kpLabel(context, 'Clear cart')),
                      ),
                  ],
                ),
              ),
            );

            if (compact) {
              // A single scrollable surface prevents the non-flex checkout card
              // consuming the entire constrained body. Summary/retry appears
              // before a potentially long virtualized list, not after it.
              return CustomScrollView(
                key: const ValueKey('billing-compact-scroll'),
                keyboardDismissBehavior: ScrollViewKeyboardDismissBehavior.onDrag,
                slivers: [
                  SliverToBoxAdapter(child: searchField),
                  const SliverToBoxAdapter(child: SizedBox(height: 8)),
                  if (error != null) SliverToBoxAdapter(child: ErrorText(error!)),
                  SliverToBoxAdapter(child: summary),
                  if (found.isEmpty)
                    SliverToBoxAdapter(
                      child: Padding(
                        padding: const EdgeInsets.all(16),
                        child: Center(child: Text(kpLabel(context, 'No products found.'))),
                      ),
                    )
                  else
                    SliverList(delegate: SliverChildBuilderDelegate(
                      productCard,
                      childCount: found.length,
                    )),
                ],
              );
            }
            return Column(
              children: [
                searchField,
                const SizedBox(height: 8),
                Expanded(
                  child: found.isEmpty
                      ? Center(child: Text(kpLabel(context, 'No products found.')))
                      : ListView.builder(itemCount: found.length, itemBuilder: productCard),
                ),
                if (error != null) ErrorText(error!),
                summary,
              ],
            );
          },
        );
      },
    ),
  );
}
Future<void> showReceipt(
  BuildContext context,
  DataRow r, {
  shop.ShopApi? returnApi,
  shop.ShopApi? shareApi,
}) async {
  final modern = r['accounting_status'] == 'CASH_TAX_ONLY_UNVALUED';
  final action = await showDialog<String>(
    context: context,
    builder: (c) => AlertDialog(
      title: Text(kpText(context, 'receipt_id', {'id': r['id']})),
      content: SingleChildScrollView(
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          mainAxisSize: MainAxisSize.min,
          children: [
            Text(
              DateTime.fromMillisecondsSinceEpoch(r['created'] as int)
                  .toLocal()
                  .toString(),
            ),
            const Divider(),
            for (final item in shop.rows(r['items']))
              Text(
                '${item['name']} × ${item['qty']} : ${shop.money((item['total_paise'] as int?) ?? ((item['unit_paise'] as int) * (item['qty'] as int)))}',
              ),
            const Divider(),
            if (modern) ...[
              amountSummary(c, r),
              const Text(
                'Scoped cash/revenue/tax snapshot; not a general ledger.',
              ),
              if (r['valuation_status'] != null)
                Text('Valuation: ${r['valuation_status']}'),
              if (r['known_cogs_paise'] is int)
                Text(
                  'Known reviewed COGS: ${shop.money(r['known_cogs_paise'] as int)}',
                ),
            ] else ...[
              Text(
                kpText(context, 'total_amount', {
                  'amount': shop.money(r['total_paise'] as int),
                }),
              ),
              const Text(
                'Legacy sale; accounting/tax snapshot not backfilled. Legacy return requires review.',
              ),
            ],
            const Text(
              'Sample receipt • not a GST tax invoice.',
            ),
          ],
        ),
      ),
      actions: [
        if (modern && shareApi != null)
          TextButton(
            key: const ValueKey('receipt-share-open'),
            onPressed: () => Navigator.pop(c, "share"),
            child: const Text('Share receipt copy'),
          ),
        if (modern && returnApi != null)
          TextButton(
            onPressed: () => Navigator.pop(c, "return"),
            child: Text(kpLabel(context, 'Return a line')),
          ),
        TextButton(
          onPressed: () => Navigator.pop(c, "done"),
          child: Text(kpLabel(context, 'Done')),
        ),
      ],
    ),
  );
  if (action == "return" && returnApi != null && context.mounted)
    await returnLineDialog(context, returnApi, r);
  if (action == "share" && shareApi != null && context.mounted)
    await showReceiptShare(context, shareApi, r['id'] as int);
}

class HistoryPage extends StatefulWidget {
  const HistoryPage({super.key, required this.api, this.allowReturn = false});
  final shop.ShopApi api;
  final bool allowReturn;
  @override
  State<HistoryPage> createState() => _HistoryPageState();
}

class _HistoryPageState extends State<HistoryPage> {
  late Future<List<DataRow>> load;
  @override
  void initState() {
    super.initState();
    reload();
  }

  void reload() {
    load = widget.api.call('history').then(shop.rows);
  }

  @override
  Widget build(BuildContext context) => Section(
    title: 'Receipts',
    action: Row(
      children: [
        if (widget.allowReturn)
          IconButton(
            tooltip: kpLabel(context, 'Return history'),
            icon: const Icon(Icons.reply_all),
            onPressed: () async {
              try {
                await returnHistoryDialog(context, widget.api);
              } catch (e) {
                if (context.mounted)
                  ScaffoldMessenger.of(
                    context,
                  ).showSnackBar(SnackBar(content: Text(kpLabel(context, shop.messageFor(e)))));
              }
            },
          ),
        IconButton(
          tooltip: kpLabel(context, 'Refresh'),
          onPressed: () => setState(reload),
          icon: const Icon(Icons.refresh),
        ),
      ],
    ),
    child: LoadRows(
      future: load,
      onRetry: () => setState(reload),
      builder: (items) => items.isEmpty
          ? Center(child: Text(kpLabel(context, 'No receipts yet.')))
          : ListView(
              children: items
                  .map(
                    (r) => Card(
                      child: ListTile(
                        leading: const Icon(Icons.receipt_long),
                        title: Text(
                          kpText(context, 'receipt_id', {'id': r['id']}),
                        ),
                        subtitle: Text(shop.money(r['total_paise'] as int)),
                        onTap: () async {
                          try {
                            final detail = shop.row(
                              await widget.api.call('receipt', {'id': r['id']}),
                            );
                            if (context.mounted)
                              await showReceipt(
                                context,
                                detail,
                                shareApi: widget.api,
                                returnApi: widget.allowReturn
                                    ? widget.api
                                    : null,
                              );
                          } catch (e) {
                            if (context.mounted)
                              ScaffoldMessenger.of(context).showSnackBar(
                                SnackBar(content: Text(kpLabel(context, shop.messageFor(e)))),
                              );
                          }
                        },
                      ),
                    ),
                  )
                  .toList(),
            ),
    ),
  );
}

class MovementsPage extends StatefulWidget {
  const MovementsPage({super.key, required this.api});
  final shop.ShopApi api;
  @override
  State<MovementsPage> createState() => _MovementsPageState();
}

class _MovementsPageState extends State<MovementsPage> {
  late Future<List<DataRow>> load;
  @override
  void initState() {
    super.initState();
    reload();
  }

  void reload() {
    load = widget.api.call('stockMovements').then(shop.rows);
  }

  @override
  Widget build(BuildContext context) => Section(
    title: 'Stock movements',
    action: IconButton(
      tooltip: kpLabel(context, 'Refresh'),
      onPressed: () => setState(reload),
      icon: const Icon(Icons.refresh),
    ),
    child: LoadRows(
      future: load,
      onRetry: () => setState(reload),
      builder: (items) => items.isEmpty
          ? Center(child: Text(kpLabel(context, 'No movements yet.')))
          : ListView(
              children: items
                  .map(
                    (r) => Card(
                      child: ListTile(
                        leading: Icon(
                          (r['delta'] as int) > 0
                              ? Icons.arrow_upward
                              : Icons.arrow_downward,
                        ),
                        title: Text('${r['sku']} • ${r['delta']} units'),
                        subtitle: Text(
                          '${r['before_qty']} → ${r['after_qty']} • ${r['reason']}\n${r['username']}',
                        ),
                      ),
                    ),
                  )
                  .toList(),
            ),
    ),
  );
}

class UsersPage extends StatefulWidget {
  const UsersPage({super.key, required this.api});
  final shop.ShopApi api;
  @override
  State<UsersPage> createState() => _UsersPageState();
}

class _UsersPageState extends State<UsersPage> {
  late Future<List<DataRow>> load;
  @override
  void initState() {
    super.initState();
    reload();
  }

  void reload() {
    load = widget.api.call('users').then(shop.rows);
  }

  Future<void> setActive(DataRow employee) async {
    final active = employee['active'] == 1;
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (c) => AlertDialog(
        title: Text(kpLabel(context, active ? 'Disable employee?' : 'Enable employee?')),
        content: Text(
          '${employee['username']} ${active ? 'will not be able to sign in or continue using a live session.' : 'will be able to sign in.'}',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(c, false),
            child: Text(kpLabel(context, 'Cancel')),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(c, true),
            child: Text(kpLabel(context, active ? 'Disable' : 'Enable')),
          ),
        ],
      ),
    );
    if (confirmed != true || !mounted) return;
    try {
      await widget.api.call('setUserActive', {
        'id': employee['id'],
        'active': active ? 0 : 1,
      });
      if (mounted) setState(reload);
    } catch (e) {
      if (mounted)
        ScaffoldMessenger.of(context)
            .showSnackBar(SnackBar(content: Text(kpLabel(context, shop.messageFor(e)))));
    }
  }

  Future<void> add(String role) async {
    final ok = await recordDialog(
      context,
      'Create ${kpLabel(context, shop.roleLabel(role))}',
      [('Username', ''), ('Password', ''), ('Confirm password', '')],
      (f) async {
        if (f['Password'] != f['Confirm password'])
          throw const FormatException('Passwords do not match.');
        await widget.api.call('createUser', {
          'username': f['Username'],
          'password': f['Password'],
          'role': role,
        });
      },
    );
    if (ok && mounted) setState(reload);
  }

  @override
  Widget build(BuildContext context) => Section(
    title: 'Employees',
    action: PopupMenuButton<String>(
      tooltip: kpLabel(context, 'Create employee'),
      onSelected: add,
      itemBuilder: (_) => [
        PopupMenuItem(
          value: 'STOCK_MANAGER',
          child: Text(kpLabel(context, 'Stock Manager')),
        ),
        PopupMenuItem(
          value: 'CASHIER',
          child: Text(kpLabel(context, 'Cashier')),
        ),
      ],
      icon: const Icon(Icons.person_add_alt_1),
    ),
    child: LoadRows(
      future: load,
      onRetry: () => setState(reload),
      builder: (items) => ListView(
        children: items
            .map(
              (r) => Card(
                child: ListTile(
                  leading: const Icon(Icons.person_outline),
                  title: Text(r['username'] as String),
                  subtitle: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      Text('${shop.roleLabel(r["role"] as String)}${r["active"] == 0 ? " • Disabled" : ""}'),
                      if (r['role'] != 'ADMIN' && r['active'] == 1)
                        TextButton(
                          onPressed: () => accountDialog(context, widget.api, employee: r),
                          child: const Text('Reset password'),
                        ),
                    ],
                  ),
                  trailing: r['role'] == 'ADMIN'
                      ? IconButton(
                          tooltip: 'Offline recovery code',
                          onPressed: () => accountDialog(context, widget.api),
                          icon: const Icon(Icons.key),
                        )
                      : TextButton(
                          onPressed: () => setActive(r),
                          child: Text(
                            kpLabel(
                              context,
                              r['active'] == 1 ? 'Disable' : 'Enable',
                            ),
                          ),
                        ),
                ),
              ),
            )
            .toList(),
      ),
    ),
  );
}
