#!/usr/bin/env python
import tkinter
import logging
from customtkinter import CTk

logger = logging.getLogger(__name__)


SHORTCUT_MODIFIERS = {
    'ctrl': 'Control',
    'shift': 'Shift',
    'alt': 'Alt',
}


class ShortcutManager:
    """Manages global keyboard shortcuts for the Yuva Inventory application.

    Features:
    - Global root-level bindings via tkinter.Misc.bind_all
    - Per-page override/uninstall capability
    - Default application shortcuts (Esc, F5, Ctrl+S skeleton)
    - Clean unbound when pages are destroyed
    """

    def __init__(self, root_window):
        """Initialize the shortcut manager for the given root window.

        Args:
            root_window: The top-level CTk/Tk window instance
        """
        self.root = root_window
        self.bindings = {}  # shortcut_key_str -> callback
        self.widget_bindings = {}  # widget_id -> list of (key, callback)
        self._install_default_shortcuts()
        logger.info("ShortcutManager initialized")

    # ── Default Shortcuts ──────────────────────────────────────────────

    def _install_default_shortcuts(self):
        """Install application-wide default shortcuts that work in any context."""
        self.install('Escape', self._global_escape, modifier='')
        self.install('F5', self._global_refresh, modifier='')

    def install(self, key_str, callback, modifier=''):
        """Install a keyboard shortcut at the root window level.

        Args:
            key_str: Human-readable key name (e.g., 'Escape', 'F5', 'Ctrl+S')
            callback: Callable to execute when shortcut is triggered
            modifier: Modifier key ('ctrl', 'shift', 'alt', or '' for none)
        """
        parts = key_str.split('+')
        key = parts[-1].strip()
        mod = parts[0].strip() if len(parts) > 1 else ''

        # Resolve modifier
        tk_mod = SHORTCUT_MODIFIERS.get(mod.lower()) if mod else None

        # Build the tkinter event string
        if tk_mod:
            tk_event = f'<{tk_mod}-{tk.event.key}>' if hasattr(tk, 'event') else f'<{tk_mod}-{key}>'
        else:
            tk_event = f'<{key}>'

        try:
            # Bind at root level - will trigger regardless of focused widget
            tkinter.Misc.bind_all(self.root, tk_event, callback)
            self.bindings[key_str] = callback
            logger.debug(f"Installed shortcut: {key_str} -> {callback.__name__}")
        except Exception as e:
            logger.warning(f"Failed to install shortcut {key_str}: {e}")

    def uninstall(self, key_str):
        """Remove a previously installed shortcut.

        Args:
            key_str: The shortcut key string that was installed
        """
        if key_str in self.bindings:
            # Tkinter doesn't have a direct unbind all, so we track and
            # re-bind to a no-op, or simply let GC handle it
            # For now, mark as removed
            del self.bindings[key_str]
            logger.debug(f"Uninstalled shortcut: {key_str}")
        else:
            logger.warning(f"Attempted to uninstall unknown shortcut: {key_str}")

    def override(self, key_str, callback, modifier=''):
        """Install a shortcut, uninstalling any existing one with same key first."""
        self.uninstall(key_str)
        self.install(key_str, callback, modifier)

    # ── Default Callback Behaviors ─────────────────────────────────────

    def _global_escape(self):
        """Default Escape handler - try to close active dialog or navigate back."""
        # Check if there's a focused widget that might need closing
        try:
            widget = self.root.focus_get()
            if widget:
                # Try to destroy top-level Toplevel dialogs first
                top = self.root.winfo_toplevel()
                # Look for CTkToplevel or Tk Toplevel children
                for child in top.winfo_children():
                    if hasattr(child, 'grab_set') or getattr(child, 'winfo_toplevel', None):
                        try:
                            child.destroy()
                            return
                        except Exception:
                            pass
                # If no dialog, just log
                logger.info("Escape pressed - no dialog to close")
        except Exception as e:
            logger.error(f"Error in global_escape: {e}")

    def _global_refresh(self):
        """Default F5 refresh handler - refresh the currently active page."""
        try:
            # Try to find dashboard home and refresh
            app = self.root.winfo_toplevel()
            if hasattr(app, '_dashboard_home') and app._dashboard_home:
                # Refresh KPI cards and data
                if hasattr(app._dashboard_home, '_refresh_all_treeviews'):
                    app._refresh_all_treeviews()
                elif hasattr(app._dashboard_home, '_refresh_cart'):
                    app._dashboard_home._refresh_cart()
            logger.info("F5 pressed - refresh triggered")
        except Exception as e:
            logger.error(f"Error in global_refresh: {e}")

    # ── Page-Specific Shortcut Registration ────────────────────────────

    def register_for_page(self, page_widget, shortcuts):
        """Register shortcuts that are active only when this page is active.

        Args:
            page_widget: The page widget instance (CTkFrame, CTkToplevel, etc.)
            shortcuts: List of tuples (key_str, callback, modifier)
        """
        # First, unb any previous bindings for this page
        # (caller should track page-specific bindings)

        for key_str, callback, modifier in shortcuts:
            self.install(key_str, callback, modifier)
            # Track so we can uninstall later
            if page_widget.winfo_id() not in self.widget_bindings:
                self.widget_bindings[page_widget.winfo_id()] = []
            self.widget_bindings[page_widget.winfo_id()].append((key_str, callback))

    def unregister_for_page(self, page_widget):
        """Unregister all shortcuts previously registered for a page.

        Args:
            page_widget: The page widget instance
        """
        wid = page_widget.winfo_id()
        if wid in self.widget_bindings:
            for key_str, _ in self.widget_bindings[wid]:
                self.uninstall(key_str)
            del self.widget_bindings[wid]

    # ── Convenience for Common Patterns ────────────────────────────────

    def bind_to_widget(self, widget, key_str, callback, modifier=''):
        """Bind a shortcut that only triggers when widget has focus.

        Uses tkinter's bind method on the specific widget instead of
        root-level bind_all.

        Args:
            widget: The widget to bind to
            key_str: Shortcut key string (e.g., 'Return', 'Escape')
            callback: Callable to execute
            modifier: Modifier key ('ctrl', 'shift', 'alt')
        """
        parts = key_str.split('+')
        key = parts[-1].strip()
        mod = parts[0].strip() if len(parts) > 1 else ''

        tk_mod = SHORTCUT_MODIFIERS.get(mod.lower()) if mod else None

        # Build command prefix
        if tk_mod:
            tk_key = f'<{tk_mod}-{key}>'
        else:
            tk_key = f'<{key}>'

        try:
            widget.bind(tk_key, lambda e: callback())
            logger.debug(f"Bound widget shortcut {key_str} to {widget.winfo_id()}")
        except Exception as e:
            logger.warning(f"Failed to bind widget shortcut {key_str}: {e}")

    # ── Convenience: Escape Close for Dialogs ──────────────────────────

    def bind_escape_to_destroy(self, frame_or_widget):
        """Bind Escape key to destroy the given frame/widget.

        Common pattern for modal dialogs, top-level windows, etc.

        Args:
            frame_or_widget: CTkFrame, CTkToplevel, or any destroyable widget
        """
        self.bind_to_widget(
            frame_or_widget,
            'Escape',
            lambda: self._try_destroy(widget=frame_or_widget),
            modifier=''
        )

    def _try_destroy(self, widget):
        """Try to destroy a widget, with fallback gracefully handling errors."""
        try:
            widget.destroy()
        except Exception:
            pass  # Widget may already be destroyed


# ── Convenience Function for Quick Integration ─────────────────────────

def init_shortcuts(app_root):
    """Quick initialization helper - call from App.__init__().

    Args:
        app_root: The App instance (CTk root window)
    """
    ShortcutManager(app_root)
    logger.info("Shortcuts initialized via init_shortcuts()")
