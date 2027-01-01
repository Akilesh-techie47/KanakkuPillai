"""
main.py  —  Yuva Inventory System v3.3
Entry point. Modular navigation. Dashboard integrated into Accounts.
Role-based access: ADMIN full, USER billing-only.
"""

import sys, os, logging, traceback
import importlib
from tkinter import messagebox

from constants import APP_NAME, CANDIDATE_DATA_DIR

# ── PATHS ─────────────────────────────────────────────────────────────────────
BASE_DIR    = os.path.dirname(os.path.abspath(__file__))
APPDATA_DIR = os.path.join(
    os.environ.get("APPDATA", os.path.expanduser("~")), CANDIDATE_DATA_DIR)
os.makedirs(APPDATA_DIR, exist_ok=True)

for sub in ["exports", "invoices", "reports", "backups"]:
    os.makedirs(os.path.join(APPDATA_DIR, sub), exist_ok=True)

LOG_FILE = os.path.join(APPDATA_DIR, "app.log")
logging.basicConfig(
    filename=LOG_FILE, level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s")

sys.path.insert(0, BASE_DIR)

# ── CORE IMPORTS ──────────────────────────────────────────────────────────────
import database as db
import settings_manager as cfg
from constants import APP_VERSION, ACCESS_CONTROL
from theme import (
    THEME_PRESETS,
    apply_app_theme,
    font as theme_font,
    get_colors,
    normalize_preset,
    set_active_preset,
)


def check_required_dependencies(import_module=importlib.import_module):
    """Report runtime dependency problems without bypassing feature checks."""
    issues = []
    for name in ("customtkinter", "bcrypt", "cryptography.hazmat.primitives.asymmetric.ed25519"):
        try:
            module = import_module(name)
            if name.startswith("cryptography."):
                import cryptography
                if cryptography.__version__ != "50.0.2":
                    issues.append("cryptography version differs from pinned 50.0.2")
        except (ImportError, OSError) as exc:
            issues.append(f"{name} unavailable ({type(exc).__name__})")
    return issues


for dependency_issue in check_required_dependencies():
    logging.warning("Dependency preflight: %s", dependency_issue)

import customtkinter as ctk
from ui.login_page import LoginPage
from ui.first_run_setup import FirstRunSetupPage


def _resolve_startup_preset() -> str:
    try:
        s = cfg.get_all() or {}
    except Exception:
        s = {}
    return normalize_preset(s.get("theme_preset"), s.get("theme", "Light"))


_STARTUP_PRESET = _resolve_startup_preset()
set_active_preset(_STARTUP_PRESET)
ctk.set_appearance_mode(THEME_PRESETS[_STARTUP_PRESET]["appearance_mode"])
ctk.set_default_color_theme(THEME_PRESETS[_STARTUP_PRESET]["ctk_theme"])

# ── ROLE-BASED ACCESS ─────────────────────────────────────────────────────────
# Single source of truth lives in constants.ACCESS_CONTROL.
# ADMIN: all modules. USER: billing-only.


# ── MAIN APP ──────────────────────────────────────────────────────────────────

class App(ctk.CTk):
    _billing_host = None

    def report_callback_exception(self, exc_type, exc_value, exc_traceback):
        # pythonw has no console; retain Tk callback failures in the app log.
        logging.error("Unhandled Tk callback", exc_info=(exc_type, exc_value, exc_traceback))

    def __init__(self, *, presence_observer=None):
        super().__init__()
        self._presence_observer = presence_observer
        self._presence_timer = None
        # ttk.Style must attach to this window, otherwise Tk creates an extra root.
        try:
            preset = _resolve_startup_preset()
            apply_app_theme(preset=preset, scaling=1.0)
        except Exception:
            logging.exception("Unable to apply the startup theme")
        db.initialize_database()

        self.configure(fg_color=get_colors()["bg"])
        shop = cfg.get("shop_name", APP_NAME)
        self.title(f"{APP_NAME} | {shop}  —  Inventory · Billing · Service  v{APP_VERSION}")
        self.geometry("1320x740")
        self.minsize(1024, 640)
        self.protocol("WM_DELETE_WINDOW", self._safe_exit)

        self._pages      = {}   # key -> page widget
        self._current    = None
        self._nav_btns   = {}
        self._sidebar_title_lbl = None
        self._current_user = None  # dict with 'username', 'role', etc.
        self._session_check_timer = None

        # Initialize shortcut manager for global keyboard shortcuts
        from shortcuts import ShortcutManager, init_shortcuts
        self.shortcut_mgr = ShortcutManager(self)
        init_shortcuts(self)

        # Check if this is first run (no admin users)
        if db.is_first_run():
            self._show_first_run_setup()
        else:
            self._show_login()

    # ── FIRST RUN SETUP ─────────────────────────────────────────────────────
    def _show_first_run_setup(self):
        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(0, weight=1)
        self._first_run_frame = FirstRunSetupPage(self, on_complete=self._on_first_run_complete)
        self._first_run_frame.grid(row=0, column=0, sticky="nsew")

    def _on_first_run_complete(self):
        self._first_run_frame.destroy()
        self._show_login()

    # ── LOGIN ─────────────────────────────────────────────────────────────
    def _show_login(self):
        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(0, weight=1)
        self._login_frame = LoginPage(self, on_login_success=self._on_login)
        self._login_frame.grid(row=0, column=0, sticky="nsew")

    def _on_login(self, user):
        """Authenticate user and enter the app.
        
        user: dict from db.validate_user() with keys: id, username, password_hash, role, created_at
        """
        self._current_user = user
        from authorization import bind_desktop
        bind_desktop(user)
        self._session_check_timer = self.after(5000, self._check_current_session)
        if self._presence_observer:
            try:
                if self._presence_observer.start(user):
                    self._presence_timer = self.after(30000, self._presence_tick)
            except Exception:
                logging.warning("Desktop presence unavailable")
        self._login_frame.destroy()
        self._show_dashboard_home()

    def _presence_tick(self):
        self._presence_timer = None
        if not self._presence_observer or not self._current_user:
            return
        try:
            if not self._presence_observer.heartbeat():
                return
        except Exception:
            logging.warning("Desktop presence heartbeat unavailable")
        self._presence_timer = self.after(30000, self._presence_tick)

    def _check_current_session(self):
        self._session_check_timer = None
        if not self._current_user:
            return
        from authorization import live
        if not live(self._current_user):
            self._logout()
            return
        self._session_check_timer = self.after(5000, self._check_current_session)

    def _stop_session_check(self):
        if self._session_check_timer:
            self.after_cancel(self._session_check_timer)
            self._session_check_timer = None

    def _stop_presence(self):
        timer = self.__dict__.get("_presence_timer")
        observer = self.__dict__.get("_presence_observer")
        if timer:
            self.after_cancel(timer)
            self._presence_timer = None
        if observer:
            try:
                observer.stop()
            except Exception:
                logging.warning("Desktop presence close unavailable")

    # ── DASHBOARD HOME (3-CARD LANDING — Accounts now includes dashboard KPIs) ─────
    def _show_dashboard_home(self):
        """Show the 3-card landing page. Accounts module now includes dashboard KPIs."""
        # Clean up any previous main shell
        for w in list(self.winfo_children()):
            try:
                w.destroy()
            except Exception:
                pass
        self._pages   = {}
        self._current = None
        self._nav_btns = {}
        self._sidebar_title_lbl = None

        # Full-screen single-column layout
        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(0, weight=1)

        from ui.dashboard_home import DashboardHomePage
        self._dashboard_home = DashboardHomePage(
            self, navigate_callback=self._module_navigate)
        self._dashboard_home.grid(row=0, column=0, sticky="nsew")

    # ── ROLE-BASED ACCESS HELPER ────────────────────────────────────────────
    def _has_role(self, role_key):
        """Return True if the current user has the specified role."""
        if self._current_user is None:
            return False
        # S11 fix: fail closed — never default a missing role to admin.
        from authorization import live
        user_role = (live(self._current_user) or {}).get("role", "") or ""
        return user_role == role_key

    def _can_access(self, key):
        """Return True if the current user can navigate to the given page key."""
        if self._current_user is None:
            return False
        from authorization import live
        user_role = (live(self._current_user) or {}).get("role", "") or ""
        allowed = ACCESS_CONTROL.get(user_role, set())
        return key in allowed

    # ── MODULE NAVIGATION ───────────────────────────────────────────────────
    def _module_navigate(self, key):
        """Delegate to DashboardHomePage — never build legacy global sidebar.
        
        Honours role-based access: if the user doesn't have access, show an error.
        """
        if not self._can_access(key):
            # Show error inline rather than crashing
            self._show_error_page(key)
            return
        if hasattr(self, "_dashboard_home") and self._dashboard_home is not None:
            self._dashboard_home._navigate_page(key)

    def _enter_app(self, key):
        """LEGACY — redirect to module-aware navigation, no global sidebar."""
        self._module_navigate(key)

    # ── PAGE LOOKUP HELPER (for pages that need sibling instances) ────────
    def get_page(self, key):
        """Return a page widget previously loaded by the module shell.

        Pages call this via:
            app = self.winfo_toplevel()
            billing_page = app.get_page("billing")
            if billing_page: billing_page.load_bill_for_editing(bill_id)
        """
        if hasattr(self, "_dashboard_home") and self._dashboard_home is not None:
            return self._dashboard_home._module_pages.get(key)
        # Legacy fallback — should never be reached in normal flow
        return self._pages.get(key)

    # ── SHOW ERROR PAGE ────────────────────────────────────────────────────
    def _show_error_page(self, key):
        """Show an inline access-denied card instead of crashing the app.

        Works in modular mode (no legacy self._content frame): renders the
        denial inside the DashboardHomePage content area when available,
        otherwise falls back to a modal warning.
        """
        msg = (f"Access denied for '{key}'.\n"
               "You don't have permission to view this page.")
        try:
            home = getattr(self, "_dashboard_home", None)
            content = getattr(home, "_content", None) if home is not None else None
            if content is not None:
                for w in list(content.winfo_children()):
                    try:
                        w.destroy()
                    except Exception:
                        pass
                c = get_colors()
                err_frame = ctk.CTkFrame(
                    content,
                    fg_color=c["surface"],
                    border_width=1,
                    border_color=c["border"],
                    corner_radius=12,
                )
                err_frame.grid(row=0, column=0, sticky="nsew", padx=24, pady=24)
                err_frame.grid_rowconfigure(0, weight=1)
                err_frame.grid_columnconfigure(0, weight=1)
                ctk.CTkLabel(
                    err_frame,
                    text=f"⚠️  {msg}",
                    font=theme_font("subtitle"),
                    text_color=c["error"],
                    justify="center",
                ).grid(row=0, column=0, padx=24, pady=24)
                self._pages[key] = err_frame
                err_frame.tkraise()
                return
        except Exception:
            pass
        try:
            messagebox.showwarning("Access Denied", msg)
        except Exception:
            pass

    # ── THEME ─────────────────────────────────────────────────────────────
    def apply_theme_preset(self, preset_key: str):
        """Apply a named theme preset and refresh shell + Treeview styles."""
        resolved = apply_app_theme(preset=preset_key, scaling=1.0)
        c = get_colors(resolved)
        cfg.set("theme_preset", resolved)
        cfg.set("theme", THEME_PRESETS[resolved]["appearance_mode"])
        try:
            self.configure(fg_color=c["bg"])
        except Exception:
            pass
        self._refresh_all_treeviews()
        if hasattr(self, "_dashboard_home") and self._dashboard_home is not None:
            try:
                if hasattr(self._dashboard_home, "refresh_theme"):
                    self._dashboard_home.refresh_theme()
            except Exception:
                pass
        return resolved

    def _toggle_theme(self):
        current = ctk.get_appearance_mode()
        new = "Light" if current == "Dark" else "Dark"
        self.apply_theme_preset("light" if new == "Light" else "dark")

    def _refresh_all_treeviews(self):
        """Refresh ttk theme and all Treeview widgets after theme change."""
        try:
            from theme import apply_tree_style
            apply_tree_style()
        except Exception:
            pass
        # Refresh Treeviews in all loaded pages
        for page in self._pages.values():
            try:
                self._refresh_treeviews_in_widget(page)
            except Exception:
                pass
        # Also check dashboard_home pages
        if hasattr(self, "_dashboard_home") and self._dashboard_home:
            for page in self._dashboard_home._module_pages.values():
                try:
                    self._refresh_treeviews_in_widget(page)
                except Exception:
                    pass

    def _refresh_treeviews_in_widget(self, widget):
        """Recursively find and refresh all Treeview widgets."""
        import tkinter.ttk as ttk
        if isinstance(widget, ttk.Treeview):
            try:
                from theme import style_treeview
                style_treeview(widget)
            except Exception:
                pass
        for child in widget.winfo_children():
            self._refresh_treeviews_in_widget(child)

    # ── LOGOUT ────────────────────────────────────────────────────────────
    def _logout(self):
        self._stop_session_check()
        self._stop_presence()
        billing_host = self.__dict__.get("_billing_host")
        if billing_host:
            billing_host.stop()
        if self._current_user:
            try:
                db.log_activity(self._current_user.get("username", ""),
                                "logout", "", 0, "")
            except Exception:
                pass
        for p in list(self._pages.values()):
            try:
                p.destroy()
            except Exception:
                pass
        for w in list(self.winfo_children()):
            try:
                w.destroy()
            except Exception:
                pass
        self._pages   = {}
        self._current = None
        self._nav_btns = {}
        self._sidebar_title_lbl = None
        from authorization import bind_desktop, end
        end(self._current_user)
        self._current_user = None
        bind_desktop(None)
        self._show_login()

    # ── EXIT ──────────────────────────────────────────────────────────────
    def _safe_exit(self):
        self._stop_session_check()
        self._stop_presence()
        if getattr(self, "_billing_host", None):
            self._billing_host.stop()
        try:
            # Honor the Settings backup preferences (location + on/off +
            # interval). Interval 0 (or missing dir) means back up every exit.
            if cfg.get("auto_backup", True) and (self._current_user or {}).get("role") != "stock_manager":
                loc = (cfg.get("backup_location", "") or "").strip()
                try:
                    interval = int(cfg.get("backup_interval_days", 1) or 1)
                except (TypeError, ValueError):
                    interval = 1
                user = (self._current_user or {}).get("username", "") \
                    if hasattr(self, "_current_user") else ""
                if db.backup_due(loc or None, interval):
                    db.create_backup(loc or None, created_by=user)
        except Exception as e:
            logging.error(f"Exit backup failed: {e}")
        self.destroy()


# ── ENTRY POINT ───────────────────────────────────────────────────────────────

if __name__ == "__main__":
    try:
        app = App()
        app.mainloop()
    except Exception as e:
        logging.critical(f"App crash: {e}\n{traceback.format_exc()}")
        try:
            messagebox.showerror("Fatal Error",
                                 f"Application crashed:\n{e}\n\nSee app.log for details.")
        except Exception:
            pass
        raise
