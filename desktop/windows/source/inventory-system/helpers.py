"""
helpers.py — Yuva Inventory System v3.1
UI helper functions shared across all pages.
Theme-aware color helpers + Treeview styling added for Light/Dark compatibility.
"""
import customtkinter as ctk
from tkinter import ttk
import os, subprocess, sys


# ── Theme-aware color helpers ─────────────────────────────────────────────────

def is_dark_mode():
    """Return True if CustomTkinter is currently in Dark appearance mode."""
    try:
        return ctk.get_appearance_mode() == "Dark"
    except Exception:
        return True


def theme_color(light_value, dark_value):
    """Pick a value based on the current CustomTkinter appearance mode."""
    return dark_value if is_dark_mode() else light_value


def TC():
    """Return the current semantic theme color dict.

    Call fresh each time the value is used — appearance mode can change live.
    """
    dark = is_dark_mode()
    return {
        "text":            "#e4e4ef" if dark else "#1a1a2e",
        "text_secondary":  "#9a9ab0" if dark else "#5a5a6e",
        "text_muted":      "#6a6a80" if dark else "#8a8a9a",
        "bg":              "#2b2b3d" if dark else "#f0f2f5",
        "surface":         "#333347" if dark else "#ffffff",
        "input":           "#3d3d52" if dark else "#ffffff",
        "border":          "#4a4a60" if dark else "#d0d5dd",
        "border_subtle":   "#3a3a50" if dark else "#e5e7eb",
        "table_bg":        "#2e2e42" if dark else "#ffffff",
        "table_alt":       "#34344a" if dark else "#f5f7fa",
        "table_selected":  "#1f538d" if dark else "#bfdbfe",
        "table_text":      "#e4e4ef" if dark else "#1a1a2e",
        "table_head_bg":   "#45475a" if dark else "#e5e7eb",
        "table_head_text": "#ffffff" if dark else "#1f2937",
        "success":         "#22c55e" if dark else "#15803d",
        "danger":          "#ef4444" if dark else "#b91c1c",
        "warning":         "#f59e0b" if dark else "#b45309",
        "info":            "#3b82f6" if dark else "#1d4ed8",
        "pending":         "#fb923c" if dark else "#c2410c",
        "purple":          "#a855f7" if dark else "#7e22ce",
        "low_stock_fg":    "#fca5a5" if dark else "#991b1b",
        "low_stock_bg":    "#4a1d1d" if dark else "#fee2e2",
    }


_style_configured = False


def apply_ttk_theme():
    """Configure ttk.Style() so Treeviews match the current CTk appearance mode.

    Safe and cheap to call multiple times (re-applies on each theme switch).
    """
    global _style_configured
    c = TC()
    style = ttk.Style()
    try:
        style.theme_use("clam")
    except Exception:
        pass

    dark = is_dark_mode()
    style.configure(
        "Treeview",
        background=c["table_bg"],
        foreground=c["table_text"],
        fieldbackground=c["table_bg"],
        bordercolor=c["border"],
        borderwidth=0,
        rowheight=28,
        font=("Segoe UI", 10),
    )
    style.configure(
        "Treeview.Heading",
        background=c["table_head_bg"],
        foreground=c["table_head_text"],
        relief="flat",
        font=("Segoe UI", 10, "bold"),
        padding=6,
    )
    style.map(
        "Treeview.Heading",
        background=[("active", c["table_head_bg"])],
        foreground=[("active", c["table_head_text"])],
    )
    style.map(
        "Treeview",
        background=[("selected", c["table_selected"])],
        foreground=[("selected", "#ffffff" if dark else "#111827")],
    )
    _style_configured = True


def apply_tree_tags(tree, extra=None):
    """Apply standard theme-aware tag configs to any Treeview.

    Standard tags applied automatically: ``low``, ``odd``, ``even``.
    Pass ``extra={tag: {"background":..., "foreground":...}}`` to register
    page-specific semantic tags (``profit``, ``loss``, ``pending`` etc.).
    """
    c = TC()
    tree.tag_configure("low",  background=c["low_stock_bg"], foreground=c["low_stock_fg"])
    tree.tag_configure("odd",  background=c["table_alt"])
    tree.tag_configure("even", background=c["table_bg"])
    if extra:
        for tag, cfg in extra.items():
            merged = {}
            if "background" in cfg:
                merged["background"] = cfg["background"]
            if "foreground" in cfg:
                merged["foreground"] = cfg["foreground"]
            if merged:
                tree.tag_configure(tag, **merged)
    apply_ttk_theme()


# ── Status label helper ───────────────────────────────────────────────────────

def status_msg(label: ctk.CTkLabel, text: str, color=None, ms: int = 3500):
    """Show a timed status message on a CTkLabel.

    If *color* is ``None`` (new default), uses the theme-aware default text
    color so text stays readable in both Light and Dark modes.
    """
    if color is None:
        color = TC()["text"]
    label.configure(text=text, text_color=color)
    label.after(ms, lambda: label.configure(text="") if label.winfo_exists() else None)


# ── Treeview helpers ──────────────────────────────────────────────────────────

def build_treeview(parent, columns: list, widths: list,
                   height: int = 14, stretch_col: int = 1):
    """Create a styled Treeview with scrollbar, return (tree, frame).

    Tree and tags are fully theme-aware via :func:`apply_tree_tags`.
    """
    frame = ctk.CTkFrame(parent)
    frame.grid_columnconfigure(0, weight=1)
    frame.grid_rowconfigure(0, weight=1)

    tree = ttk.Treeview(frame, columns=columns, show="headings", height=height)
    for col, w in zip(columns, widths):
        tree.heading(col, text=col)
        tree.column(col, width=w, anchor="center", stretch=(col == columns[stretch_col]))

    vsb = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
    tree.configure(yscrollcommand=vsb.set)
    tree.grid(row=0, column=0, sticky="nsew")
    vsb.grid(row=0, column=1, sticky="ns")

    apply_tree_tags(tree)
    return tree, frame


# ── Entry helpers ─────────────────────────────────────────────────────────────

def labeled_entry(parent, label: str, row: int, col: int,
                  width: int = 130, height: int = 32) -> ctk.CTkEntry:
    ctk.CTkLabel(parent, text=label, font=ctk.CTkFont(size=11)).grid(
        row=row, column=col, padx=(10, 3), pady=(6, 1), sticky="w")
    e = ctk.CTkEntry(parent, width=width, height=height, corner_radius=8)
    e.grid(row=row + 1, column=col, padx=(10, 3), pady=(0, 6), sticky="ew")
    return e


def clear_entries(*entries):
    for e in entries:
        e.delete(0, "end")


# ── Open file cross-platform ──────────────────────────────────────────────────

def open_file(path: str):
    try:
        if sys.platform == "win32":
            os.startfile(path)
        elif sys.platform == "darwin":
            subprocess.Popen(["open", path])
        else:
            subprocess.Popen(["xdg-open", path])
    except Exception as e:
        import logging
        logging.error(f"open_file: {e}")


# ── Confirm dialog ────────────────────────────────────────────────────────────

def confirm(title: str = "Confirm", message: str = "Are you sure?") -> bool:
    from tkinter import messagebox
    return messagebox.askyesno(title, message)


# ── Session authorization (single shared implementation) ────────────────────

def session_user(widget):
    """Return the live session user dict, or None.

    Reads ``App._current_user`` from the toplevel window — never from
    persisted settings — so a stale settings file cannot fake a session.
    """
    try:
        top = widget.winfo_toplevel()
        user = getattr(top, "_current_user", None)
        if isinstance(user, dict) and user.get("username"):
            return user
    except Exception:
        pass
    return None


def is_session_admin(widget):
    """Return True iff the live session user has the ADMIN role."""
    from authorization import live
    user = live(session_user(widget))
    return bool(user and user.get("role") == "admin")


def require_admin(widget, action="perform this action", notify=True):
    """Action-level ADMIN gate shared by all mutating page handlers.

    Returns True for ADMIN. For anyone else returns False — callers must
    abort the operation on False. With ``notify=True`` (default) an
    access-denied dialog is shown; pass ``notify=False`` when the caller
    shows its own inline status message instead. Unknown/expired sessions
    deny by default (fail closed).
    """
    if is_session_admin(widget):
        return True
    if notify:
        try:
            from tkinter import messagebox
            messagebox.showwarning(
                "Access Denied",
                f"ADMIN only: you do not have permission to {action}.")
        except Exception:
            pass
    return False


# ── Payment receipt dialog (shared by customers/suppliers pages) ─────────────

def payment_dialog(parent, title="Record Payment", action_label="Save Payment"):
    """Modal dialog collecting amount/mode/ref/remarks for a receipt or payout.

    Returns ``{"amount": float|None, "mode": str, "ref": str,
    "remarks": str}`` on save, or None when cancelled. Amount is validated
    > 0 before the dialog closes.
    """
    result = {}

    dlg = ctk.CTkToplevel(parent)
    dlg.title(title)
    dlg.geometry("360x380")
    dlg.resizable(False, False)
    dlg.grab_set()
    dlg.focus()

    ctk.CTkLabel(dlg, text=title,
                 font=ctk.CTkFont(size=15, weight="bold")).pack(pady=(14, 6))

    body = ctk.CTkFrame(dlg, fg_color="transparent")
    body.pack(padx=20, fill="x")
    body.grid_columnconfigure(1, weight=1)

    ctk.CTkLabel(body, text="Amount ₹ *").grid(
        row=0, column=0, sticky="w", pady=6)
    amount_entry = ctk.CTkEntry(body, height=34, corner_radius=8)
    amount_entry.grid(row=0, column=1, sticky="ew", pady=6, padx=(8, 0))

    ctk.CTkLabel(body, text="Mode").grid(row=1, column=0, sticky="w", pady=6)
    mode_var = ctk.StringVar(value="Cash")
    ctk.CTkOptionMenu(body, values=["Cash", "UPI", "Bank", "Card"],
                      variable=mode_var, width=140).grid(
        row=1, column=1, sticky="w", pady=6, padx=(8, 0))

    ctk.CTkLabel(body, text="Ref / Bill No.").grid(
        row=2, column=0, sticky="w", pady=6)
    ref_entry = ctk.CTkEntry(body, height=34, corner_radius=8,
                             placeholder_text="optional")
    ref_entry.grid(row=2, column=1, sticky="ew", pady=6, padx=(8, 0))

    ctk.CTkLabel(body, text="Remarks").grid(row=3, column=0, sticky="w", pady=6)
    remarks_entry = ctk.CTkEntry(body, height=34, corner_radius=8,
                                 placeholder_text="optional")
    remarks_entry.grid(row=3, column=1, sticky="ew", pady=6, padx=(8, 0))

    err_lbl = ctk.CTkLabel(dlg, text="", text_color="#e74c3c",
                           font=ctk.CTkFont(size=11))
    err_lbl.pack(pady=(4, 0))

    def on_save():
        try:
            amount = float(amount_entry.get().strip() or 0)
        except ValueError:
            amount = 0.0
        if amount <= 0:
            err_lbl.configure(text="Enter an amount greater than zero.")
            return
        result.update(amount=amount, mode=mode_var.get(),
                      ref=ref_entry.get().strip(),
                      remarks=remarks_entry.get().strip())
        dlg.destroy()

    btns = ctk.CTkFrame(dlg, fg_color="transparent")
    btns.pack(pady=14)
    ctk.CTkButton(btns, text=action_label, width=140, height=34,
                  fg_color="#27ae60", hover_color="#219a52",
                  command=on_save).pack(side="left", padx=5)
    ctk.CTkButton(btns, text="Cancel", width=100, height=34,
                  fg_color="#7f8c8d", hover_color="#6c7a7d",
                  command=dlg.destroy).pack(side="left", padx=5)

    amount_entry.focus()
    dlg.wait_window()
    return result or None


# ── Format helpers ────────────────────────────────────────────────────────────

def rupee(amount) -> str:
    try:
        return f"₹{float(amount):,.2f}"
    except Exception:
        return "₹0.00"


def percent(val) -> str:
    try:
        return f"{float(val):.1f}%"
    except Exception:
        return "0.0%"
