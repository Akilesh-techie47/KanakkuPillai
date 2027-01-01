"""
dashboard_home.py — Yuva Inventory System v3.5
Modern Fluent 2 / Material 3 3-tier POS shell with SALES / PURCHASE / ACCOUNTS.
Preserves all functional callbacks, role-based access control, and module contracts.
"""

import importlib
import logging
import tkinter as tk
import customtkinter as ctk
from tkinter import messagebox
import database as db
import settings_manager as cfg
from constants import APP_NAME, ACCESS_CONTROL
from i18n import t
from theme import (
    BORDER_WIDTH,
    CORNER_RADIUS,
    CORNER_RADIUS_LG,
    SPACING,
    font,
    get_colors,
    WoodGrainCanvas,
    is_carved_preset,
    is_chalkboard_preset,
)
from ui.ui_kit import KpiCard, StatusBadge

PAGE_REGISTRY = {
    "stock_workspace": ("ui.stock_manager_page", "StockManagerPage"),
    "billing":          ("ui.billing_page",          "BillingPage"),
    "bills_history":    ("ui.bills_history_page",    "BillsHistoryPage"),
    "inventory":        ("ui.inventory_page",        "InventoryPage"),
    "tempered_glass":   ("ui.tempered_glass_page",   "TemperedGlassPage"),
    "services":         ("ui.services_page",         "ServicesPage"),
    "purchase":         ("ui.purchase_page",         "PurchasePage"),
    "purchase_history": ("ui.purchase_history_page", "PurchaseHistoryPage"),
    "customers":        ("ui.customers_page",        "CustomersPage"),
    "suppliers":        ("ui.suppliers_page",        "SuppliersPage"),
    "expenses":         ("ui.expenses_page",         "ExpensesPage"),
    "recharge":         ("ui.recharge_page",         "RechargePage"),
    "damage":           ("ui.damage_page",           "DamagePage"),
    "reports":          ("ui.reports_page",          "ReportsPage"),
    "settings":         ("ui.settings_page",         "SettingsPage"),
    "xerox":            ("ui.xerox_page",            "XeroxPage"),
    "stock_adjust":     ("ui.stock_adjust_page",     "StockAdjustPage"),
}

REFRESH_HOOKS = {
    # BillsHistoryPage loads its rows during construction.
    "billing":          lambda p: p._load_products_list(),
    # InventoryTab loads its rows in __init__. Repeating all three queries and
    # Treeview inserts here blocks navigation on larger shops.
    "tempered_glass":   lambda p: p.load_glass(),
    "services":         lambda p: p.load_services(),
    "purchase":         lambda p: p._load_products(),
    # PurchaseHistoryPage loads its rows during construction.
    "customers":        lambda p: p.load_customers(),
    "suppliers":        lambda p: p.load_suppliers(),
    "expenses":         lambda p: p.load_expenses(),
    "recharge":         lambda p: p.load_recharge(),
    "damage":           lambda p: p.load_damage(),
    "reports":          lambda p: p.refresh(),
    "stock_adjust":     lambda p: p._refresh_all(),
}


def _load_page_class(key):
    mod_name, cls_name = PAGE_REGISTRY[key]
    try:
        mod = importlib.import_module(mod_name)
        return getattr(mod, cls_name)
    except Exception as e:
        logging.error(f"Failed to load page '{key}': {e}")
        return None


class DashboardHomePage(ctk.CTkFrame):
    def __init__(self, parent, navigate_callback=None):
        c = get_colors()
        super().__init__(parent, fg_color=c["bg"])
        self._navigate_callback = navigate_callback
        self._current_view = "home"
        self._current_module = None
        self._active_page_key = None
        self._module_pages = {}
        self._module_stack = {}
        self._sidebar_btns = {}
        self._sidebar_module = None

        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(0, weight=1)

        self._shell = ctk.CTkFrame(self, fg_color=c["bg"])
        self._shell.grid(row=0, column=0, sticky="nsew")
        self._shell.grid_rowconfigure(1, weight=1)
        self._shell.grid_columnconfigure(0, weight=1)

        self._build_top_bar()
        self._build_body_area()
        self._show_view("home")

    # ── TOP BAR ────────────────────────────────────────────────────────────

    def _build_top_bar(self):
        c = get_colors()
        self._top_bar = ctk.CTkFrame(
            self._shell,
            fg_color=c["surface"],
            border_width=0,
            corner_radius=0,
            height=52,
        )
        self._top_bar.grid(row=0, column=0, sticky="ew")
        self._top_bar.grid_columnconfigure(1, weight=1)
        self._top_bar.grid_propagate(False)

        self._back_btn = ctk.CTkButton(
            self._top_bar,
            text=f"← {t('app.back_home')}",
            width=152,
            height=32,
            corner_radius=CORNER_RADIUS,
            fg_color=c["surface_container"],
            hover_color=c["surface_container_high"],
            text_color=c["text"],
            border_width=BORDER_WIDTH,
            border_color=c["border"],
            font=font("caption"),
            command=self._go_home,
        )
        self._back_btn.grid(row=0, column=0, sticky="w", padx=(SPACING["lg"], SPACING["sm"]), pady=10)
        self._back_btn.grid_remove()

        self._module_title = ctk.CTkLabel(
            self._top_bar,
            text="",
            font=font("title"),
            text_color=c["text"],
            anchor="w",
        )
        self._module_title.grid(row=0, column=1, sticky="w", padx=SPACING["md"], pady=10)

        # Quick Checkout button (always accessible when user has billing access)
        self._quick_bill_btn = ctk.CTkButton(
            self._top_bar,
            text="⚡ Quick Bill",
            width=112,
            height=32,
            corner_radius=CORNER_RADIUS,
            fg_color=c["accent"],
            hover_color=c["accent_hover"],
            text_color=c["on_primary"],
            border_width=2 if is_carved_preset() else 0,
            border_color=c["border_strong"] if is_carved_preset() else c["accent"],
            font=font("body_bold"),
            command=lambda: self._navigate_page("billing"),
        )
        self._quick_bill_btn.grid(row=0, column=2, sticky="e", padx=(0, SPACING["sm"]), pady=10)
        if not self._can_open("billing"):
            self._quick_bill_btn.grid_remove()

        self._shop_lbl = ctk.CTkLabel(
            self._top_bar,
            text=cfg.get("shop_name", APP_NAME),
            font=font("body_bold"),
            text_color=c["secondary"],
            anchor="e",
        )
        self._shop_lbl.grid(row=0, column=3, sticky="e", padx=(0, SPACING["sm"]), pady=10)

        role = self._current_role().upper() or "GUEST"
        self._role_badge = StatusBadge(
            self._top_bar,
            text=role,
            kind="info" if role == "ADMIN" else "neutral",
        )
        self._role_badge.grid(row=0, column=4, sticky="e", padx=(0, SPACING["sm"]), pady=10)

        self._logout_btn = ctk.CTkButton(
            self._top_bar,
            text=t("app.logout"),
            width=92,
            height=32,
            corner_radius=CORNER_RADIUS,
            fg_color=c["error_bg"],
            hover_color=c["error"],
            text_color=c["error_fg"],
            border_width=BORDER_WIDTH,
            border_color=c["error"],
            font=font("caption"),
            command=self._do_logout,
        )
        self._logout_btn.grid(row=0, column=5, sticky="e", padx=(0, SPACING["lg"]), pady=10)

        # Subtle bottom divider under top bar
        self._top_divider = WoodGrainCanvas(self._shell, band=True)
        self._top_divider.grid(row=0, column=0, sticky="sew")

    def _do_logout(self):
        if not self._confirm_leave_billing():
            return
        top = self.winfo_toplevel()
        if hasattr(top, "_logout"):
            top._logout()

    def _build_body_area(self):
        c = get_colors()
        self._body = ctk.CTkFrame(self._shell, fg_color=c["bg"])
        self._body.grid(row=1, column=0, sticky="nsew")
        self._body.grid_rowconfigure(0, weight=1)
        self._body.grid_columnconfigure(1, weight=1)
        self._board_background = None
        self._sync_chalkboard_background()

        # Predictable left sidebar (shown inside modules, hidden on Home)
        self._sidebar = ctk.CTkFrame(
            self._body,
            width=204,
            fg_color=c["surface"],
            border_width=0,
            corner_radius=0,
        )
        self._sidebar.grid(row=0, column=0, sticky="nsw")
        self._sidebar.grid_propagate(False)
        self._sidebar.grid_columnconfigure(0, weight=1)
        self._sidebar.grid_rowconfigure(1, weight=1)
        self._sidebar.grid_remove()

        self._content = ctk.CTkFrame(self._body, fg_color="transparent")
        self._content.grid(row=0, column=1, sticky="nsew", padx=SPACING["md"], pady=SPACING["sm"])
        self._content.grid_columnconfigure(0, weight=1)
        self._content.grid_rowconfigure(0, weight=1)

    def _sync_chalkboard_background(self):
        if is_chalkboard_preset():
            if self._board_background is None:
                self._board_background = WoodGrainCanvas(self._body)
            self._board_background.refresh_theme()
            self._board_background.place(x=0, y=0, relwidth=1, relheight=1)
            # Keep the board above CTkFrame's own background canvas, and below
            # the sidebar when the theme is switched after shell construction.
            if hasattr(self, "_sidebar"):
                tk.Misc.lower(self._board_background, self._sidebar)
        elif self._board_background is not None:
            self._board_background.place_forget()

    def refresh_theme(self):
        """Re-apply theme colors to the shell and re-render current view."""
        self._sidebar_module = None
        c = get_colors()
        self.configure(fg_color=c["bg"])
        self._shell.configure(fg_color=c["bg"])
        self._body.configure(fg_color=c["bg"])
        self._sync_chalkboard_background()
        self._top_bar.configure(fg_color=c["surface"])
        self._top_divider.refresh_theme()
        self._sidebar.configure(fg_color=c["surface"])
        self._shop_lbl.configure(text_color=c["secondary"])
        self._back_btn.configure(
            fg_color=c["surface_container"],
            hover_color=c["surface_container_high"],
            text_color=c["text"],
            border_color=c["border"],
        )
        self._quick_bill_btn.configure(
            fg_color=c["accent"],
            hover_color=c["accent_hover"],
            text_color=c["on_primary"],
            border_width=2 if is_carved_preset() else 0,
            border_color=c["border_strong"] if is_carved_preset() else c["accent"],
        )
        self._logout_btn.configure(
            fg_color=c["error_bg"],
            hover_color=c["error"],
            text_color=c["error_fg"],
            border_color=c["error"],
        )
        self._module_title.configure(text_color=c["text"])
        role = self._current_role().upper() or "GUEST"
        self._role_badge.set_status(role, kind="info" if role == "ADMIN" else "neutral")
        if hasattr(self, "_sub_back_btn") and self._sub_back_btn is not None:
            try:
                if self._sub_back_btn.winfo_exists():
                    self._sub_back_btn.configure(
                        fg_color=c["surface_container"],
                        hover_color=c["surface_container_high"],
                        text_color=c["text"],
                        border_color=c["border"],
                    )
            except Exception:
                pass
        if self._current_view == "home":
            self._show_view("home")
        elif self._current_module and not self._active_page_key:
            self._show_view(self._current_module)
        elif self._current_module:
            self._build_module_sidebar(self._current_module)
            active_page = self._module_pages.get(self._active_page_key)
            if active_page is not None and hasattr(active_page, "refresh_theme"):
                try:
                    active_page.refresh_theme()
                except Exception:
                    pass

    # ── SIDEBAR ────────────────────────────────────────────────────────────

    def _module_nav_items(self, module_name: str):
        """Return [(label, action_fn, key_or_none)] for the predictable sidebar."""
        is_admin = self._current_role() == "admin"
        if module_name == "stock":
            return [("Stock workspace", lambda: self._open_module_page("stock_workspace", "Stock workspace"), "stock_workspace")]
        if module_name == "sales":
            items = [
                (t("tile.billing"), lambda: self._open_module_page("billing", "New Bill"), "billing"),
                (t("tile.bills_history"), lambda: self._open_module_page("bills_history", "Bills History"), "bills_history"),
            ]
            from ui.sales_tools import launch
            items.append(("Network Checkout", lambda: launch(self, "network"), None))
            if is_admin:
                items.extend([
                    ("Quotations & Orders", lambda: launch(self, "orders"), None),
                    ("GST Reports", lambda: launch(self, "gst"), None),
                    ("Billing Server", lambda: launch(self, "host"), None),
                ])
            return items

        if module_name == "purchase":
            items = [
                (t("tile.inventory"), lambda: self._open_module_page("inventory", "Inventory"), "inventory"),
                (t("tile.purchase_entry"), lambda: self._open_module_page("purchase", "Purchase Entry"), "purchase"),
                (t("tile.purchase_history"), lambda: self._open_module_page("purchase_history", "Purchase History"), "purchase_history"),
                (t("tile.tempered_glass"), lambda: self._open_module_page("tempered_glass", "Tempered Glass"), "tempered_glass"),
                (t("tile.suppliers"), lambda: self._open_module_page("suppliers", "Suppliers"), "suppliers"),
                (t("tile.services"), lambda: self._open_module_page("services", "Services"), "services"),
                (t("tile.stock_adjust"), lambda: self._open_module_page("stock_adjust", "Stock Adjustment"), "stock_adjust"),
            ]
            if is_admin:
                items.insert(1, ("Stock workspace", lambda: self._navigate_page("stock_workspace"), "stock_workspace"))
                from ui.sales_tools import launch
                items.extend([
                    ("Purchase Orders", lambda: launch(self, "purchase"), None),
                    ("Stock Transfers", lambda: launch(self, "transfer"), None),
                    ("Barcode Labels", lambda: launch(self, "labels"), None),
                    ("Purchase GST", lambda: launch(self, "tax"), None),
                ])
            return items

        if module_name == "accounts":
            return [
                (t("tile.customers"), lambda: self._open_module_page("customers", "Customers"), "customers"),
                (t("tile.suppliers"), lambda: self._open_module_page("suppliers", "Suppliers"), "suppliers"),
                (t("tile.expenses"), lambda: self._open_module_page("expenses", "Expenses"), "expenses"),
                (t("tile.damage"), lambda: self._open_module_page("damage", "Damage / Returns"), "damage"),
                (t("tile.reports"), lambda: self._open_module_page("reports", "Reports"), "reports"),
                (t("tile.settings"), lambda: self._open_module_page("settings", "Settings"), "settings"),
            ]
        return []

    def _build_module_sidebar(self, module_name: str):
        if self._sidebar_module == module_name:
            self._update_sidebar_selection()
            self._sidebar.grid()
            return
        self._sidebar_module = None
        c = get_colors()
        for w in list(self._sidebar.winfo_children()):
            try:
                w.destroy()
            except Exception:
                pass
        self._sidebar_btns = {}

        # Module header + Home link
        mod_hdr = ctk.CTkFrame(self._sidebar, fg_color="transparent")
        mod_hdr.grid(row=0, column=0, sticky="ew", padx=SPACING["sm"], pady=(SPACING["md"], SPACING["xs"]))
        mod_hdr.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            mod_hdr,
            text=t(f"nav.{module_name}_module"),
            font=font("micro"),
            text_color=c["muted"],
            anchor="w",
        ).grid(row=0, column=0, sticky="w", padx=SPACING["xs"])

        home_active = self._active_page_key is None
        self._sidebar_home = ctk.CTkButton(
            mod_hdr,
            text=f"⊞  {t('nav.home')}",
            height=34,
            anchor="w",
            corner_radius=CORNER_RADIUS,
            fg_color=c["primary_container"] if home_active else "transparent",
            hover_color=c["hover_surface"],
            text_color=c["on_primary_container"] if home_active else c["text"],
            font=font("nav") if home_active else font("body"),
            command=self._back_module_home,
        )
        self._sidebar_home.grid(row=1, column=0, sticky="ew", pady=(SPACING["xs"], 0))

        # Scrollable nav list
        nav_scroll = ctk.CTkScrollableFrame(self._sidebar, fg_color="transparent", corner_radius=0)
        nav_scroll.grid(row=1, column=0, sticky="nsew", padx=SPACING["xs"], pady=SPACING["xs"])
        nav_scroll.grid_columnconfigure(0, weight=1)

        for idx, (label, cmd, key) in enumerate(self._module_nav_items(module_name)):
            is_active = key is not None and key == self._active_page_key
            btn = ctk.CTkButton(
                nav_scroll,
                text=label,
                height=34,
                anchor="w",
                corner_radius=CORNER_RADIUS,
                fg_color=c["primary_container"] if is_active else "transparent",
                hover_color=c["hover_surface"],
                text_color=c["on_primary_container"] if is_active else c["text"],
                font=font("nav") if is_active else font("body"),
                command=cmd,
            )
            btn.grid(row=idx, column=0, sticky="ew", pady=2)
            if key:
                self._sidebar_btns[key] = btn

        # Right border divider
        ctk.CTkFrame(self._sidebar, width=1, fg_color=c["border"]).grid(
            row=0, column=1, rowspan=2, sticky="ns"
        )
        self._sidebar.grid()
        self._sidebar_module = module_name
        self._sidebar_selection = self._active_page_key

    def _update_sidebar_selection(self):
        previous = self._sidebar_selection
        if previous == self._active_page_key:
            return
        c = get_colors()
        home_active = self._active_page_key is None
        self._sidebar_home.configure(
            fg_color=c["primary_container"] if home_active else "transparent",
            text_color=c["on_primary_container"] if home_active else c["text"],
            font=font("nav") if home_active else font("body"),
            hover_color=c["hover_surface"],
        )
        for key in (previous, self._active_page_key):
            button = self._sidebar_btns.get(key)
            if button is None:
                continue
            active = key == self._active_page_key
            button.configure(
                fg_color=c["primary_container"] if active else "transparent",
                text_color=c["on_primary_container"] if active else c["text"],
                hover_color=c["hover_surface"],
                font=font("nav") if active else font("body"),
            )
        self._sidebar_selection = self._active_page_key

    # ── VIEW SWITCHING ────────────────────────────────────────────────────

    def _show_view(self, view_name, *, render_module_home=True):
        role = self._current_role()
        if ((role == "stock_manager" and view_name not in ("home", "stock"))
                or (view_name == "stock" and not self._can_open("stock_workspace"))
                or (not role and view_name != "home")):
            self._show_denied(view_name)
            return False
        if not self._confirm_leave_billing():
            return False
        c = get_colors()
        self._current_view = view_name
        self._active_page_key = None
        self._clear_content()

        if view_name == "home":
            self._current_module = None
            self._back_btn.grid_remove()
            self._sidebar.grid_remove()
            self._module_title.configure(text=cfg.get("shop_name", APP_NAME), text_color=c["text"])
            self._render_home()
        elif view_name == "stock":
            self._back_btn.grid()
            self._current_module = "stock"
            self._module_pages = {}
            self._module_stack = {"stock": ["home"]}
            self._module_title.configure(text="Stock management", text_color=c["accent_text"])
            self._build_module_sidebar("stock")
            if render_module_home:
                self._open_module_page("stock_workspace", "Stock workspace")
        elif view_name == "sales":
            self._back_btn.grid()
            self._current_module = "sales"
            self._module_pages = {}
            self._module_stack = {"sales": ["home"]}
            self._module_title.configure(text=t("nav.sales_module"), text_color=c["accent_text"])
            self._build_module_sidebar("sales")
            if render_module_home:
                self._render_sales_home()
        elif view_name == "purchase":
            self._back_btn.grid()
            self._current_module = "purchase"
            self._module_pages = {}
            self._module_stack = {"purchase": ["home"]}
            self._module_title.configure(text=t("nav.purchase_module"), text_color=c["success"])
            self._build_module_sidebar("purchase")
            if render_module_home:
                self._render_purchase_home()
        elif view_name == "accounts":
            self._back_btn.grid()
            self._current_module = "accounts"
            self._module_pages = {}
            self._module_stack = {"accounts": ["home"]}
            self._module_title.configure(text=t("nav.accounts_module"), text_color=c["accent_text"])
            self._build_module_sidebar("accounts")
            if render_module_home:
                self._render_accounts_home()

    def _clear_content(self):
        for w in list(self._content.winfo_children()):
            try:
                w.destroy()
            except Exception:
                pass
        self._module_pages = {}

    def _confirm_leave_billing(self):
        """Keep an uncommitted cart when navigation would destroy its page."""
        if self._active_page_key != "billing":
            return True
        billing = self._module_pages.get("billing")
        if billing is None:
            return True
        has_details = any(
            entry.get().strip() for entry in (
                getattr(billing, "customer_entry", None),
                getattr(billing, "customer_phone_entry", None),
                getattr(billing, "customer_address_entry", None),
                getattr(billing, "bill_discount_entry", None),
            ) if entry is not None
        )
        if not (getattr(billing, "cart", None) or has_details
                or getattr(billing, "editing_bill_id", None)):
            return True
        return messagebox.askyesno(
            "Unfinished bill", "Leave billing and discard this unfinished cart?",
            parent=self, default="no")

    def _go_home(self):
        self._show_view("home")

    # ── HOME VIEW (3 MODULE CARDS) ─────────────────────────────────────────

    def _render_home(self):
        c = get_colors()
        if self._current_role() == "stock_manager":
            frame = ctk.CTkFrame(self._content, fg_color=c["surface"])
            frame.grid(row=0, column=0, sticky="nsew", padx=24, pady=24)
            ctk.CTkLabel(frame, text="Stock Manager", font=font("hero")).pack(anchor="w", padx=24, pady=20)
            ctk.CTkButton(frame, text="Open stock workspace",
                          command=lambda: self._navigate_page("stock_workspace")).pack(anchor="w", padx=24, pady=12)
            return
        outer = ctk.CTkFrame(self._content, fg_color="transparent")
        outer.grid(row=0, column=0, sticky="nsew", padx=SPACING["md"], pady=SPACING["sm"])
        outer.grid_columnconfigure((0, 1, 2), weight=1)
        outer.grid_rowconfigure(1, weight=1)

        # Quick-action welcome strip
        hero = ctk.CTkFrame(
            outer,
            fg_color=c["surface"],
            border_width=BORDER_WIDTH,
            border_color=c["border"],
            corner_radius=CORNER_RADIUS_LG,
        )
        hero.grid(row=0, column=0, columnspan=3, sticky="ew", padx=SPACING["sm"], pady=(0, SPACING["md"]))
        hero.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            hero,
            text="Workspace Modules",
            font=font("heading"),
            text_color=c["text"],
            anchor="w",
        ).grid(row=0, column=0, sticky="w", padx=SPACING["lg"], pady=(SPACING["md"], 2))
        ctk.CTkLabel(
            hero,
            text="Select a module below or press Quick Bill to start checkout immediately.",
            font=font("body"),
            text_color=c["secondary"],
            anchor="w",
        ).grid(row=1, column=0, sticky="w", padx=SPACING["lg"], pady=(0, SPACING["md"]))

        ctk.CTkButton(
            hero,
            text="🧾  New Bill (POS)",
            height=38,
            width=170,
            corner_radius=CORNER_RADIUS,
            fg_color=c["accent"],
            hover_color=c["accent_hover"],
            text_color=c["on_primary"],
            font=font("subtitle"),
            command=lambda: self._navigate_page("billing"),
        ).grid(row=0, column=1, rowspan=2, padx=SPACING["lg"], pady=SPACING["md"], sticky="e")

        self._module_card(
            outer, "🧾", t("nav.sales"), t("card.sales.subtitle"),
            c["accent"], "sales", row=1, col=0
        )
        self._module_card(
            outer, "🛒", t("nav.purchase"), t("card.purchase.subtitle"),
            c["success"], "purchase", row=1, col=1
        )
        self._module_card(
            outer, "👥", t("nav.accounts"), t("card.accounts.subtitle"),
            c["info"], "accounts", row=1, col=2
        )

        if self._current_role() == "admin":
            import operations
            bar = ctk.CTkFrame(
                outer,
                corner_radius=CORNER_RADIUS_LG,
                fg_color=c["surface_container"],
                border_width=BORDER_WIDTH,
                border_color=c["border"],
            )
            bar.grid(row=2, column=0, columnspan=3, sticky="ew", padx=SPACING["sm"], pady=(SPACING["md"], 0))
            stats = operations.rows("""SELECT COUNT(DISTINCT po) orders,
                COALESCE(SUM(ordered-received),0) units FROM purchase_order_lines
                JOIN purchase_orders ON purchase_orders.id=po WHERE closed=0 AND ordered>received""")[0]
            text = f"Open purchase orders: {stats['orders']}   •   Units due: {stats['units']}"
            ctk.CTkLabel(
                bar,
                text=text,
                text_color=c["text"],
                font=font("body_bold"),
            ).pack(side="left", padx=SPACING["lg"], pady=SPACING["sm"])
            ctk.CTkButton(
                bar,
                text="License",
                width=96,
                height=30,
                corner_radius=CORNER_RADIUS,
                fg_color=c["surface"],
                hover_color=c["surface_container_high"],
                text_color=c["text"],
                border_width=BORDER_WIDTH,
                border_color=c["border"],
                font=font("caption"),
                command=lambda: self._open_license_manager(bar),
            ).pack(side="right", padx=SPACING["md"], pady=SPACING["sm"])

    def _open_license_manager(self, parent):
        """Keep optional license dependencies out of dashboard construction."""
        try:
            import entitlement
        except ImportError:
            logging.exception("License viewer dependency unavailable")
            from tkinter import messagebox
            messagebox.showerror(
                "License",
                "The license viewer is unavailable. Repair the application dependencies.",
                parent=parent,
            )
            return
        return entitlement.manager(parent)

    def _module_card(self, parent, icon, title, subtitle, color, key, row, col):
        c = get_colors()
        card = ctk.CTkFrame(
            parent,
            fg_color=c["surface"],
            corner_radius=CORNER_RADIUS_LG,
            border_width=BORDER_WIDTH,
            border_color=c["border"],
        )
        card.grid(row=row, column=col, padx=SPACING["sm"], pady=SPACING["xs"], sticky="nsew")
        card.grid_columnconfigure(0, weight=1)
        card.grid_rowconfigure(3, weight=1)

        ctk.CTkFrame(card, height=4, fg_color=color, corner_radius=2).grid(
            row=0, column=0, sticky="ew", padx=SPACING["lg"], pady=(SPACING["md"], 0)
        )
        ctk.CTkLabel(card, text=icon, font=ctk.CTkFont(size=48)).grid(
            row=1, column=0, pady=(SPACING["lg"], SPACING["xs"])
        )
        ctk.CTkLabel(
            card,
            text=title,
            font=font("display"),
            text_color=c["text"],
        ).grid(row=2, column=0, pady=(0, SPACING["xs"]))
        ctk.CTkLabel(
            card,
            text=subtitle,
            wraplength=280,
            font=font("body"),
            text_color=c["secondary"],
        ).grid(row=3, column=0, padx=SPACING["lg"], pady=(0, SPACING["md"]))

        ctk.CTkButton(
            card,
            text=t("card.open", title=title),
            height=40,
            corner_radius=CORNER_RADIUS,
            fg_color=color,
            hover_color=self._darken(color),
            text_color=c["on_primary"],
            font=font("subtitle"),
            command=lambda k=key: self._enter_module(k),
        ).grid(row=4, column=0, padx=SPACING["lg"], pady=(SPACING["xs"], SPACING["lg"]), sticky="ew")

    @staticmethod
    def _darken(hex_color):
        r = max(0, int(hex_color[1:3], 16) - 24)
        g = max(0, int(hex_color[3:5], 16) - 24)
        b = max(0, int(hex_color[5:7], 16) - 24)
        return f"#{r:02x}{g:02x}{b:02x}"

    def _enter_module(self, key):
        if not self._can_open(key):
            logging.warning(f"Denied module entry '{key}' for role '{self._current_role()}'")
            self._show_denied(key)
            return
        self._show_view(key)

    # ────────────────────────────────────────────────────────────────────────
    # SALES MODULE
    # ────────────────────────────────────────────────────────────────────────

    def _render_sales_home(self):
        c = get_colors()
        self._active_page_key = None
        self._build_module_sidebar("sales")
        self._module_title.configure(text=f"{t('nav.sales_module')} · {t('nav.home')}", text_color=c["text"])
        outer = ctk.CTkScrollableFrame(self._content, fg_color="transparent")
        outer.grid(row=0, column=0, sticky="nsew", padx=SPACING["xs"], pady=SPACING["xs"])
        outer.grid_columnconfigure(0, weight=1)

        wrap = ctk.CTkFrame(outer, fg_color="transparent")
        wrap.grid(row=0, column=0, sticky="ew")
        wrap.grid_columnconfigure((0, 1), weight=1)

        self._tile(wrap, "🧾", t("tile.billing"), t("tile.billing.desc"), c["accent"], 0, 0,
                   lambda: self._open_module_page("billing", "New Bill"))
        self._tile(wrap, "📑", t("tile.bills_history"), t("tile.bills_history.desc"), c["info"], 0, 1,
                   lambda: self._open_module_page("bills_history", "Bills History"))
        from ui.sales_tools import launch
        self._tile(wrap, "⇄", "Network checkout", "Shared stock · Cash and UPI",
                   c["success"], 1, 0, lambda: launch(self, "network"))
        if self._current_role() == "admin":
            self._tile(wrap, "▤", "Quotations & orders", "Confirm · Invoice · Delivery challan",
                       c["warning"], 1, 1, lambda: launch(self, "orders"))
            self._tile(wrap, "%", "GST reports", "Invoices · HSN · Monthly Excel export",
                       c["accent"], 2, 0, lambda: launch(self, "gst"))
            self._tile(wrap, "⇆", "Billing server", "Connect shop computers over HTTPS",
                       c["info"], 2, 1, lambda: launch(self, "host"))

    # ────────────────────────────────────────────────────────────────────────
    # PURCHASE MODULE
    # ────────────────────────────────────────────────────────────────────────

    def _render_purchase_home(self):
        c = get_colors()
        self._active_page_key = None
        self._build_module_sidebar("purchase")
        self._module_title.configure(text=f"{t('nav.purchase_module')} · {t('nav.home')}", text_color=c["text"])
        outer = ctk.CTkScrollableFrame(self._content, fg_color="transparent")
        outer.grid(row=0, column=0, sticky="nsew", padx=SPACING["xs"], pady=SPACING["xs"])
        outer.grid_columnconfigure(0, weight=1)

        wrap = ctk.CTkFrame(outer, fg_color="transparent")
        wrap.grid(row=0, column=0, sticky="ew")
        wrap.grid_columnconfigure((0, 1, 2), weight=1)

        tiles = [
            ("📦", t("tile.inventory"), t("tile.inventory.desc"), c["success"],
             lambda: self._open_module_page("inventory", "Inventory")),
            ("📥", t("tile.purchase_entry"), t("tile.purchase_entry.desc"), c["accent"],
             lambda: self._open_module_page("purchase", "Purchase Entry")),
            ("📜", t("tile.purchase_history"), t("tile.purchase_history.desc"), c["info"],
             lambda: self._open_module_page("purchase_history", "Purchase History")),
            ("🔲", t("tile.tempered_glass"), t("tile.tempered_glass.desc"), c["success"],
             lambda: self._open_module_page("tempered_glass", "Tempered Glass")),
            ("🏢", t("tile.suppliers"), t("tile.suppliers.desc"), c["warning"],
             lambda: self._open_module_page("suppliers", "Suppliers")),
            ("🔧", t("tile.services"), t("tile.services.desc"), c["info"],
             lambda: self._open_module_page("services", "Services")),
            ("⚖️", t("tile.stock_adjust"), t("tile.stock_adjust.desc"), c["secondary"],
             lambda: self._open_module_page("stock_adjust", "Stock Adjustment")),
        ]
        if self._current_role() == "admin":
            from ui.sales_tools import launch
            tiles[:0] = [
                ("▦", "Stock workspace", "Counts, lots, alerts and stock exports", c["success"], lambda: self._navigate_page("stock_workspace")),
                ("▤", "Purchase orders", "Partial receipts and outstanding quantities", c["accent"], lambda: launch(self, "purchase")),
                ("⇄", "Stock transfers", "Shop and storage locations", c["info"], lambda: launch(self, "transfer")),
                ("▥", "Barcode labels", "A4 sheets and thermal PDF", c["success"], lambda: launch(self, "labels")),
                ("%", "Purchase GST", "Record supplier tax and reconcile", c["warning"], lambda: launch(self, "tax")),
            ]
        for i, (icon, title, desc, color, cmd) in enumerate(tiles):
            r, c_col = divmod(i, 3)
            self._tile(wrap, icon, title, desc, color, r, c_col, cmd)

    # ────────────────────────────────────────────────────────────────────────
    # ACCOUNTS MODULE
    # ────────────────────────────────────────────────────────────────────────

    def _render_accounts_home(self):
        c = get_colors()
        self._active_page_key = None
        self._build_module_sidebar("accounts")
        self._module_title.configure(text=f"{t('nav.accounts_module')} · {t('nav.home')}", text_color=c["text"])

        outer = ctk.CTkScrollableFrame(self._content, fg_color="transparent")
        outer.grid(row=0, column=0, sticky="nsew", padx=SPACING["xs"], pady=SPACING["xs"])
        outer.grid_columnconfigure(0, weight=1)

        # ── DASHBOARD KPI ROW (integrated into Accounts) ─────────────────────
        try:
            import settings_manager as _cfg
            from datetime import datetime as _dt
            ps = db.get_product_summary()
            low = db.get_low_stock_products()
            ss = db.get_service_summary()
            bs = db.get_bill_summary()
            sv = db.get_stock_value()
            today = db.get_today_sales()
            _now = _dt.now()
            svc_mtd = db.get_service_total_for_month(
                _now.strftime("%m"), _now.strftime("%Y"))
            try:
                xrev = sum(rev for _, rev, _ in db.get_xerox_revenue())
            except Exception:
                xrev = 0.0

            enabled = set(_cfg.get("dashboard_widgets", []) or [])
            if not enabled:
                enabled = {"kpi_cards", "today_sales", "service_completed", "xerox_revenue"}
            base_on = ("kpi_cards" in enabled)
            base_keys = {"total_products", "low_stock", "pending_service",
                         "total_bills", "stock_value"}

            def _on(key):
                if key in base_keys:
                    return base_on or (key in enabled)
                return key in enabled

            all_kpis = [
                ("total_products",    t("kpi.total_products"),    str(ps.get("total", 0)), c["info"]),
                ("low_stock",         t("kpi.low_stock"),         str(len(low)),           c["error"]),
                ("pending_service",   t("kpi.pending_service"),   str(ss.get("pending", 0)), c["warning"]),
                ("total_bills",       t("kpi.total_bills"),       str(bs.get("total_bills", 0)), c["accent"]),
                ("stock_value",       t("kpi.stock_value"),       f"₹{sv:,.0f}",           c["warning"]),
                ("today_sales",       t("kpi.today_sales"),       f"₹{today.get('revenue', 0):,.0f}", c["success"]),
                ("service_completed", t("kpi.service_completed"), f"₹{svc_mtd:,.0f}",      c["success"]),
                ("xerox_revenue",     t("kpi.xerox_revenue"),     f"₹{xrev:,.0f}",         c["info"]),
            ]
            kpis = [(k, l, v, clr) for (k, l, v, clr) in all_kpis if _on(k)]

            kpi_frame = ctk.CTkFrame(outer, fg_color="transparent")
            kpi_frame.grid(row=0, column=0, sticky="ew", padx=SPACING["xs"], pady=(SPACING["xs"], SPACING["sm"]))
            kpi_frame.grid_columnconfigure((0, 1, 2, 3), weight=1)

            self._accounts_kpi_labels = {}
            for i, (key, label, value, color) in enumerate(kpis):
                r, col = divmod(i, 4)
                card = KpiCard(kpi_frame, label=label, value=value, accent_color=color)
                card.grid(row=r, column=col, padx=SPACING["xs"], pady=SPACING["xs"], sticky="ew")
                self._accounts_kpi_labels[key] = card._val
        except Exception as e:
            logging.error(f"Accounts dashboard KPIs: {e}")

        # ── ACCOUNTS TILES ───────────────────────────────────────────────────
        wrap = ctk.CTkFrame(outer, fg_color="transparent")
        wrap.grid(row=1, column=0, sticky="ew", padx=SPACING["xs"], pady=(SPACING["xs"], SPACING["md"]))
        wrap.grid_columnconfigure((0, 1, 2), weight=1)

        tiles = [
            ("👤", t("tile.customers"), t("tile.customers.desc"), c["accent"],
             lambda: self._open_module_page("customers", "Customers")),
            ("🏢", t("tile.suppliers"), t("tile.suppliers.desc"), c["info"],
             lambda: self._open_module_page("suppliers", "Suppliers")),
            ("💸", t("tile.expenses"), t("tile.expenses.desc"), c["error"],
             lambda: self._open_module_page("expenses", "Expenses")),
            ("⚠️", t("tile.damage"), t("tile.damage.desc"), c["warning"],
             lambda: self._open_module_page("damage", "Damage / Returns")),
            ("📋", t("tile.reports"), t("tile.reports.desc"), c["secondary"],
             lambda: self._open_module_page("reports", "Reports")),
            ("⚙️", t("tile.settings"), t("tile.settings.desc"), c["accent"],
             lambda: self._open_module_page("settings", "Settings")),
        ]
        for i, (icon, title, desc, color, cmd) in enumerate(tiles):
            r, col = divmod(i, 3)
            self._tile(wrap, icon, title, desc, color, r, col, cmd)

    # ── TILE WIDGET ────────────────────────────────────────────────────────

    def _tile(self, parent, icon, title, desc, color, row, col, cmd):
        c = get_colors()
        tile = ctk.CTkFrame(
            parent,
            fg_color=c["surface"],
            corner_radius=CORNER_RADIUS_LG,
            border_width=BORDER_WIDTH,
            border_color=c["border"],
        )
        tile.grid(row=row, column=col, padx=SPACING["sm"], pady=SPACING["sm"], sticky="ew")
        tile.grid_columnconfigure(0, weight=1)

        def _on_enter(_e):
            tile.configure(border_color=color, fg_color=c["hover_surface"])

        def _on_leave(_e):
            tile.configure(border_color=c["border"], fg_color=c["surface"])

        tile.bind("<Enter>", _on_enter)
        tile.bind("<Leave>", _on_leave)

        inner = ctk.CTkFrame(tile, fg_color="transparent")
        inner.grid(row=0, column=0, padx=SPACING["lg"], pady=(SPACING["md"], SPACING["sm"]), sticky="nsew")
        inner.grid_columnconfigure(1, weight=1)

        lbl_icon = ctk.CTkLabel(inner, text=icon, font=ctk.CTkFont(size=28))
        lbl_icon.grid(row=0, column=0, rowspan=2, padx=(0, SPACING["md"]), sticky="nw")
        lbl_title = ctk.CTkLabel(
            inner,
            text=title,
            font=font("subtitle"),
            text_color=c["text"],
            anchor="w",
        )
        lbl_title.grid(row=0, column=1, sticky="w")
        lbl_desc = ctk.CTkLabel(
            inner,
            text=desc,
            wraplength=220,
            justify="left",
            font=font("caption"),
            text_color=c["secondary"],
            anchor="w",
        )
        lbl_desc.grid(row=1, column=1, sticky="w", pady=(2, 0))

        btn_open = ctk.CTkButton(
            tile,
            text=t("tile.open"),
            height=32,
            corner_radius=CORNER_RADIUS,
            fg_color=c["surface_container"],
            hover_color=color,
            text_color=c["text"],
            border_width=BORDER_WIDTH,
            border_color=c["border"],
            font=font("caption"),
            command=cmd,
        )
        btn_open.grid(row=1, column=0, padx=SPACING["lg"], pady=(0, SPACING["md"]), sticky="ew")

        for w in (tile, inner, lbl_icon, lbl_title, lbl_desc):
            w.bind("<Button-1>", lambda _e: cmd(), add="+")

    # ── MODULE PAGE LOADING ────────────────────────────────────────────────

    def _current_role(self):
        try:
            top = self.winfo_toplevel()
            user = getattr(top, "_current_user", None)
            from authorization import live
            return (live(user) or {}).get("role", "") or ""
        except Exception:
            pass
        return ""

    def _can_open(self, page_key):
        return page_key in ACCESS_CONTROL.get(self._current_role(), set())

    def _show_denied(self, page_key):
        if not self._confirm_leave_billing():
            return
        c = get_colors()
        self._clear_content()
        deny = ctk.CTkFrame(
            self._content,
            fg_color=c["surface"],
            border_width=BORDER_WIDTH,
            border_color=c["border"],
            corner_radius=CORNER_RADIUS_LG,
        )
        deny.grid(row=0, column=0, sticky="nsew", padx=SPACING["xl"], pady=SPACING["xl"])
        deny.grid_rowconfigure(0, weight=1)
        deny.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(
            deny,
            text=f"⚠️  {t('access.denied', page=page_key)}\n{t('access.denied_body')}",
            font=font("subtitle"),
            text_color=c["error"],
            justify="center",
        ).grid(row=0, column=0, padx=SPACING["xl"], pady=SPACING["xl"])

    def _open_module_page(self, page_key, page_label):
        if not self._can_open(page_key):
            logging.warning(f"Denied '{page_key}' for role '{self._current_role()}'")
            self._show_denied(page_key)
            return

        if self._active_page_key == page_key and page_key in self._module_pages:
            return

        if not self._confirm_leave_billing():
            return

        c = get_colors()
        self._active_page_key = page_key
        if self._current_module:
            self._build_module_sidebar(self._current_module)

        module_label_key = f"nav.{self._current_module}_module"
        self._module_title.configure(
            text=f"{t(module_label_key)}  ·  {page_label}",
            text_color=c["text"],
        )

        self._clear_content()

        page_host = ctk.CTkFrame(self._content, fg_color="transparent")
        page_host.grid(row=0, column=0, sticky="nsew")
        page_host.grid_columnconfigure(0, weight=1)
        page_host.grid_rowconfigure(1, weight=1)

        sub_bar = ctk.CTkFrame(page_host, fg_color="transparent", height=36)
        sub_bar.grid(row=0, column=0, sticky="ew", padx=SPACING["xs"], pady=(0, SPACING["xs"]))
        sub_bar.grid_columnconfigure(0, weight=1)
        sub_bar.grid_propagate(False)

        back_txt = f"←  Back to {self._current_module.title()} Home"
        self._sub_back_btn = ctk.CTkButton(
            sub_bar,
            text=back_txt,
            width=200,
            height=30,
            corner_radius=CORNER_RADIUS,
            fg_color=c["surface_container"],
            hover_color=c["surface_container_high"],
            text_color=c["text"],
            border_width=BORDER_WIDTH,
            border_color=c["border"],
            font=font("caption"),
            command=self._back_module_home,
        )
        self._sub_back_btn.grid(row=0, column=0, sticky="w")

        page_content = ctk.CTkFrame(page_host, fg_color="transparent")
        page_content.grid(row=1, column=0, sticky="nsew")
        page_content.grid_columnconfigure(0, weight=1)
        page_content.grid_rowconfigure(0, weight=1)

        cls = _load_page_class(page_key)
        if cls is None:
            ctk.CTkLabel(
                page_content,
                text=f"⚠️  Page '{page_label}' failed to load. Check app.log.",
                text_color=c["error"],
                font=font("body"),
            ).grid(row=0, column=0)
            return

        try:
            page = cls(page_content)
            page.grid(row=0, column=0, sticky="nsew")
            self._module_pages[page_key] = page

            top = self.winfo_toplevel()
            if hasattr(top, "_current"):
                top._current = page_key

            hook = REFRESH_HOOKS.get(page_key)
            if hook:
                try:
                    hook(page)
                except Exception as e:
                    logging.error(f"Refresh hook ({page_key}): {e}")
        except Exception as e:
            logging.error(f"Page instantiation ({page_key}): {e}")
            import traceback
            traceback.print_exc()
            ctk.CTkLabel(
                page_content,
                text=f"⚠️  Error loading '{page_label}'.\n{str(e)}",
                text_color=c["error"],
                font=font("body"),
            ).grid(row=0, column=0)

    def _back_module_home(self):
        if not self._confirm_leave_billing():
            return
        self._clear_content()
        if self._current_module == "stock":
            self._show_view("home")
        elif self._current_module == "sales":
            self._render_sales_home()
        elif self._current_module == "purchase":
            self._render_purchase_home()
        elif self._current_module == "accounts":
            self._render_accounts_home()

    # ── LEGACY NAVIGATE COMPAT ─────────────────────────────────────────────

    def _navigate_page(self, key):
        if key in ("sales", "purchase", "accounts"):
            self._show_view(key)
            return
        if key in PAGE_REGISTRY:
            if not self._can_open(key):
                logging.warning(f"Denied '{key}' for role '{self._current_role()}'")
                self._show_denied(key)
                return
            module_of = {
                "stock_workspace": "stock",
                "billing": "sales", "bills_history": "sales",
                "recharge": "sales", "xerox": "sales",
                "inventory": "purchase", "tempered_glass": "purchase",
                "services": "purchase", "purchase": "purchase",
                "stock_adjust": "purchase",
                "purchase_history": "purchase", "suppliers": "purchase",
                "customers": "accounts", "expenses": "accounts",
                "damage": "accounts", "reports": "accounts",
                "settings": "accounts",
            }
            module = module_of.get(key)
            if module:
                # Direct navigation need not construct a module home full of
                # tiles only to destroy it immediately when opening the page.
                if self._current_module != module and self._show_view(
                        module, render_module_home=False) is False:
                    return
                label = key.replace("_", " ").title()
                self._open_module_page(key, label)

    def navigate_in_module(self, page_key, page_label=None):
        if page_label is None:
            page_label = page_key.replace("_", " ").title()
        if not self._can_open(page_key):
            logging.warning(f"Denied '{page_key}' for role '{self._current_role()}'")
            self._show_denied(page_key)
            return
        self._open_module_page(page_key, page_label)

    def back_in_module(self):
        self._back_module_home()

    def to_dashboard_home(self):
        self._go_home()


if __name__ == "__main__":
    app = ctk.CTk()
    app.geometry("1320x740")
    dhp = DashboardHomePage(app)
    dhp.pack(fill="both", expand=True)
    app.mainloop()
