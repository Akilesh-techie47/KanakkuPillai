"""
reports_page.py  —  Yuva Inventory System v3.1
Tabs: Sales | Profit | Inventory | Purchases | Expenses | Services | Balance
Balance tab: opening balance widget + stock value + category sales + payment mode.
"""

import customtkinter as ctk
from tkinter import ttk, messagebox
from datetime import datetime
import database as db
from constants import APP_NAME
from helpers import session_user, require_admin
from opening_balance_widget import OpeningBalanceWidget
from balance_sheet_export import export_monthly_balance_sheet
def _rs(v):
    try:
        return f"₹{float(v):,.2f}"
    except Exception:
        return "₹0.00"


def _rs_side(v):
    """Rupee amount with its debit/credit side (positive = Dr, negative = Cr)."""
    try:
        amount = float(v or 0)
    except Exception:
        amount = 0.0
    if amount > 0:
        return f"{_rs(amount)} Dr"
    if amount < 0:
        return f"{_rs(-amount)} Cr"
    return _rs(0)


class ReportsPage(ctk.CTkFrame):
    def __init__(self, parent):
        super().__init__(parent, fg_color="transparent")
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)
        self._build_header()
        self._build_body()
        self.refresh()

    # ── HEADER ────────────────────────────────────────────────────────────
    def _build_header(self):
        hdr = ctk.CTkFrame(self, fg_color="transparent")
        hdr.grid(row=0, column=0, sticky="ew", padx=20, pady=(16, 0))
        ctk.CTkLabel(hdr, text="📋  Reports",
                     font=ctk.CTkFont(size=22, weight="bold")).pack(side="left")
        right = ctk.CTkFrame(hdr, fg_color="transparent")
        right.pack(side="right")
        ctk.CTkButton(right, text="⟳ Refresh", width=90, height=32,
                      command=self.refresh).pack(side="left", padx=(0, 6))
        ctk.CTkButton(right, text="📤 Export Excel", width=120, height=32,
                      fg_color="#27ae60", hover_color="#219a52",
                      command=self._export_all).pack(side="left")
        ctk.CTkButton(right, text="Tax ledger", width=100, height=32,
                      command=self._open_tax_export).pack(side="left", padx=6)

    def _open_tax_export(self):
        if not require_admin(self, "Export tax ledger"):
            return
        dialog = ctk.CTkToplevel(self)
        dialog.title("Recorded tax ledger")
        dialog.geometry("560x330")
        dialog.transient(self.winfo_toplevel())
        ctk.CTkLabel(dialog, text="Export recorded invoice tax",
                     font=ctk.CTkFont(size=18, weight="bold")).pack(pady=16)
        ctk.CTkLabel(
            dialog, text="Includes signed returns. Invoice discounts are not allocated.\n"
                         "For reconciliation and accountant review."
        ).pack(pady=4)
        start = ctk.CTkEntry(dialog, width=220, placeholder_text="Start YYYY-MM-DD")
        start.pack(pady=6)
        start.insert(0, datetime.now().strftime("%Y-%m-01"))
        end = ctk.CTkEntry(dialog, width=220, placeholder_text="End YYYY-MM-DD")
        end.pack(pady=6)
        end.insert(0, datetime.now().strftime("%Y-%m-%d"))

        def export():
            try:
                from tax_report import export_recorded_tax
                path = export_recorded_tax(start.get().strip(), end.get().strip())
                messagebox.showinfo("Exported", f"Tax ledger saved to:\n{path}", parent=dialog)
            except Exception as error:
                messagebox.showerror("Tax export", str(error), parent=dialog)

        ctk.CTkButton(dialog, text="Export Excel", command=export).pack(pady=18)
        

    # ── BODY ──────────────────────────────────────────────────────────────
    def _build_body(self):
        self.tabs = ctk.CTkTabview(self, corner_radius=10)
        self.tabs.grid(row=1, column=0, sticky="nsew", padx=20, pady=10)
        for tab in ("📊 Sales", "💰 Profit", "📦 Inventory",
                    "🛒 Purchases", "💸 Expenses", "📱 Services",
                    "🏦 Balance", "💵 Day Book", "🌙 Daily Closing",
                    "Journal"):
            self.tabs.add(tab)
        for extra in ("Trial Balance", "General Ledger",
                      "Profit & Loss", "Balance Sheet",
                      "Customer Outstanding", "Supplier Outstanding"):
            self.tabs.add(extra)

        self._build_sales_tab(self.tabs.tab("📊 Sales"))
        self._build_profit_tab(self.tabs.tab("💰 Profit"))
        self._build_inventory_tab(self.tabs.tab("📦 Inventory"))
        self._build_purchases_tab(self.tabs.tab("🛒 Purchases"))
        self._build_expenses_tab(self.tabs.tab("💸 Expenses"))
        self._build_services_tab(self.tabs.tab("📱 Services"))
        balance_container=ctk.CTkScrollableFrame(
            self.tabs.tab("🏦 Balance"),
            fg_color="transparent"
        )

        balance_container.pack(
            fill="both",
            expand=True,
            padx=5,
            pady=5
        )

        self._build_balance_tab(balance_container)
        self._build_daybook_tab(self.tabs.tab("💵 Day Book"))
        self._build_closing_tab(self.tabs.tab("🌙 Daily Closing"))
        self._build_journal_tab(self.tabs.tab("Journal"))
        self._build_trial_balance_tab(self.tabs.tab("Trial Balance"))
        self._build_general_ledger_tab(self.tabs.tab("General Ledger"))
        self._build_profit_loss_tab(self.tabs.tab("Profit & Loss"))
        self._build_balance_sheet_tab(self.tabs.tab("Balance Sheet"))
        self._build_outstanding_tab(self.tabs.tab("Customer Outstanding"),
                                    "customer")
        self._build_outstanding_tab(self.tabs.tab("Supplier Outstanding"),
                                    "supplier")

    # ── SALES ─────────────────────────────────────────────────────────────
    def _build_sales_tab(self, tab):
        tab.grid_columnconfigure(0, weight=1)
        tab.grid_rowconfigure(1, weight=1)

        kpi = ctk.CTkFrame(tab, fg_color="transparent")
        kpi.grid(row=0, column=0, sticky="ew", pady=(8, 4))
        kpi.grid_columnconfigure((0, 1, 2, 3), weight=1)
        self._sales_kpi = {}
        for i, (key, label, color) in enumerate([
            ("bills",   "Total Bills",   "#3498db"),
            ("revenue", "Total Revenue", "#2ecc71"),
            ("profit",  "Total Profit",  "#1abc9c"),
            ("loss",    "Total Loss",    "#e74c3c"),
        ]):
            f = self._kpi_card(kpi, label, color)
            f.grid(row=0, column=i, padx=6, pady=4, sticky="ew")
            self._sales_kpi[key] = f._val

        frame = ctk.CTkFrame(tab)
        frame.grid(row=1, column=0, sticky="nsew", pady=4)
        frame.grid_columnconfigure(0, weight=1)
        frame.grid_rowconfigure(0, weight=1)
        cols = ("Month", "Revenue ₹", "Profit ₹")
        self.sales_tree = self._make_tree(frame, cols, [180, 150, 150])

    # ── PROFIT ────────────────────────────────────────────────────────────
    def _build_profit_tab(self, tab):
        tab.grid_columnconfigure(0, weight=1)
        tab.grid_rowconfigure(0, weight=1)
        frame = ctk.CTkFrame(tab)
        frame.grid(row=0, column=0, sticky="nsew", pady=4)
        frame.grid_columnconfigure(0, weight=1)
        frame.grid_rowconfigure(0, weight=1)
        cols = ("Day", "Bills", "Revenue ₹", "Profit ₹")
        self.profit_tree = self._make_tree(frame, cols, [130, 70, 150, 150])

    # ── INVENTORY ─────────────────────────────────────────────────────────
    def _build_inventory_tab(self, tab):
        tab.grid_columnconfigure(0, weight=1)
        tab.grid_rowconfigure(1, weight=1)

        kpi2 = ctk.CTkFrame(tab, fg_color="transparent")
        kpi2.grid(row=0, column=0, sticky="ew", pady=(8, 4))
        kpi2.grid_columnconfigure((0, 1, 2, 3), weight=1)
        self._inv_kpi = {}
        for i, (key, label, color) in enumerate([
            ("total",     "Total Products", "#3498db"),
            ("low",       "Low Stock",      "#e74c3c"),
            ("total_qty", "Total Units",    "#2ecc71"),
            ("stock_val", "Stock Value ₹",  "#f39c12"),
        ]):
            f = self._kpi_card(kpi2, label, color)
            f.grid(row=0, column=i, padx=6, pady=4, sticky="ew")
            self._inv_kpi[key] = f._val

        frame = ctk.CTkFrame(tab)
        frame.grid(row=1, column=0, sticky="nsew", pady=4)
        frame.grid_columnconfigure(0, weight=1)
        frame.grid_rowconfigure(0, weight=1)
        cols = ("Product", "Category", "Stock", "Buy ₹", "Sell ₹",
                "Stock Value ₹", "Status")
        self.inv_tree = self._make_tree(
            frame, cols, [180, 110, 60, 75, 75, 110, 70],
            anchor_cols={"Product"})
        self.inv_tree.tag_configure("low", foreground="#e74c3c")

    # ── PURCHASES ─────────────────────────────────────────────────────────
    def _build_purchases_tab(self, tab):
        tab.grid_columnconfigure(0, weight=1)
        tab.grid_rowconfigure(1, weight=1)

        kpi3 = ctk.CTkFrame(tab, fg_color="transparent")
        kpi3.grid(row=0, column=0, sticky="ew", pady=(8, 4))
        kpi3.grid_columnconfigure((0, 1, 2), weight=1)
        self._purch_kpi = {}
        for i, (key, label, color) in enumerate([
            ("total",  "Total Orders",  "#3498db"),
            ("spent",  "Total Spent ₹", "#e74c3c"),
            ("qty",    "Total Units",   "#2ecc71"),
        ]):
            f = self._kpi_card(kpi3, label, color)
            f.grid(row=0, column=i, padx=6, pady=4, sticky="ew")
            self._purch_kpi[key] = f._val

        frame = ctk.CTkFrame(tab)
        frame.grid(row=1, column=0, sticky="nsew", pady=4)
        frame.grid_columnconfigure(0, weight=1)
        frame.grid_rowconfigure(0, weight=1)
        cols = ("Product", "Supplier", "Qty", "Price ₹", "Total ₹", "Date")
        self.purch_tree = self._make_tree(
            frame, cols, [180, 140, 60, 85, 90, 130],
            anchor_cols={"Product", "Supplier"})

    # ── EXPENSES ──────────────────────────────────────────────────────────
    def _build_expenses_tab(self, tab):
        tab.grid_columnconfigure(0, weight=1)
        tab.grid_rowconfigure(1, weight=1)

        kpi4 = ctk.CTkFrame(tab, fg_color="transparent")
        kpi4.grid(row=0, column=0, sticky="ew", pady=(8, 4))
        kpi4.grid_columnconfigure((0, 1), weight=1)
        self._exp_kpi = {}
        for i, (key, label, color) in enumerate([
            ("total",  "Total Expenses",  "#e74c3c"),
            ("count",  "No. of Records",  "#7f8c8d"),
        ]):
            f = self._kpi_card(kpi4, label, color)
            f.grid(row=0, column=i, padx=6, pady=4, sticky="ew")
            self._exp_kpi[key] = f._val

        frame = ctk.CTkFrame(tab)
        frame.grid(row=1, column=0, sticky="nsew", pady=4)
        frame.grid_columnconfigure(0, weight=1)
        frame.grid_rowconfigure(0, weight=1)
        cols = ("Category", "Count", "Total ₹")
        self.exp_tree = self._make_tree(frame, cols, [200, 80, 150],
                                        anchor_cols={"Category"})

    # ── SERVICES ──────────────────────────────────────────────────────────
    def _build_services_tab(self, tab):
        tab.grid_columnconfigure(0, weight=1)
        tab.grid_rowconfigure(0, weight=1)
        frame = ctk.CTkFrame(tab)
        frame.grid(row=0, column=0, sticky="nsew", pady=4)
        frame.grid_columnconfigure(0, weight=1)
        frame.grid_rowconfigure(0, weight=1)
        cols = ("Customer", "Device", "Issue", "Status", "Amount ₹", "Date")
        self.svc_tree = self._make_tree(
            frame, cols, [150, 130, 180, 90, 90, 130],
            anchor_cols={"Customer", "Device", "Issue"})

    # ── BALANCE TAB ───────────────────────────────────────────────────────
    def _build_balance_tab(self, tab):
        tab.grid_columnconfigure(0, weight=1)
        tab.grid_rowconfigure(4, weight=1)
        ctk.CTkButton(tab, text="📥 Export Balance Sheet", height=32,
              fg_color="#27ae60", hover_color="#219a52",
              command=lambda: self._export_balance_sheet()).grid(row=0, column=0, sticky="w", padx=14, pady=(8, 4))
        # ── Opening balance widget (handles opening, cash, UPI, expenses, current)
        self._balance_widget = OpeningBalanceWidget(tab)
        self._balance_widget.grid(row=1, column=0, sticky="ew",
                                  padx=4, pady=(8, 4))

        # ── Stock value KPI ───────────────────────────────────────────────
        sv_frame = ctk.CTkFrame(tab, corner_radius=10,
                                border_width=2, border_color="#f39c12")
        sv_frame.grid(row=2, column=0, sticky="ew", padx=10, pady=(0, 8))
        sv_frame.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(sv_frame, text="📦  Real-time Stock Value:",
                     font=ctk.CTkFont(size=12),
                     text_color="gray").grid(
            row=0, column=0, padx=14, pady=10, sticky="w")
        self.lbl_stock_val = ctk.CTkLabel(
            sv_frame, text="₹0.00",
            font=ctk.CTkFont(size=20, weight="bold"),
            text_color="#f39c12")
        self.lbl_stock_val.grid(row=0, column=1, padx=14, pady=10, sticky="e")

        # ── Xerox revenue KPI (all paths: dedicated page + POS terminal) ───
        xr_frame = ctk.CTkFrame(tab, corner_radius=10,
                                border_width=2, border_color="#8e44ad")
        xr_frame.grid(row=3, column=0, sticky="ew", padx=10, pady=(0, 8))
        xr_frame.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(xr_frame, text="🖨️  Xerox Revenue (all paths):",
                     font=ctk.CTkFont(size=12),
                     text_color="gray").grid(
            row=0, column=0, padx=14, pady=10, sticky="w")
        self.lbl_xerox_rev = ctk.CTkLabel(
            xr_frame, text="₹0.00",
            font=ctk.CTkFont(size=20, weight="bold"),
            text_color="#8e44ad")
        self.lbl_xerox_rev.grid(row=0, column=1, padx=14, pady=10, sticky="e")

        # ── Payment mode breakdown ────────────────────────────────────────
        ctk.CTkLabel(tab, text="💳  Revenue by Payment Mode",
                     font=ctk.CTkFont(size=13, weight="bold")).grid(
            row=4, column=0, sticky="w", padx=14, pady=(4, 2))

        # Two panels side by side
        bottom = ctk.CTkFrame(tab, fg_color="transparent")
        bottom.grid(row=5, column=0, sticky="nsew", padx=4, pady=(0, 8))
        bottom.grid_columnconfigure(0, weight=1)
        bottom.grid_columnconfigure(1, weight=2)
        bottom.grid_rowconfigure(0, weight=1)

        # Payment mode table
        pay_frame = ctk.CTkFrame(bottom)
        pay_frame.grid(row=0, column=0, sticky="nsew", padx=(6, 4))
        pay_frame.grid_columnconfigure(0, weight=1)
        pay_frame.grid_rowconfigure(0, weight=1)
        ctk.CTkLabel(pay_frame, text="Payment Breakdown",
                     font=ctk.CTkFont(size=11, weight="bold")).grid(
            row=0, column=0, sticky="w", padx=8, pady=(6, 2))
        cols = ("Payment Mode", "Bills", "Total ₹")
        self.pay_tree = self._make_tree(pay_frame, cols, [130, 70, 120])
        self.pay_tree.master.grid(row=1, column=0, sticky="nsew",
                                  padx=4, pady=(0, 6))

        # Sales by category table
        cat_frame = ctk.CTkFrame(bottom)
        cat_frame.grid(row=0, column=1, sticky="nsew", padx=(4, 6))
        cat_frame.grid_columnconfigure(0, weight=1)
        cat_frame.grid_rowconfigure(1, weight=1)
        ctk.CTkLabel(cat_frame, text="Sales by Category (This Month)",
                     font=ctk.CTkFont(size=11, weight="bold")).grid(
            row=0, column=0, sticky="w", padx=8, pady=(6, 2))
        cols2 = ("Category", "Qty Sold", "Revenue ₹", "Stock Value ₹")
        self.cat_tree = self._make_tree(
            cat_frame, cols2, [160, 80, 120, 120],
            anchor_cols={"Category"})
        self.cat_tree.master.grid(row=1, column=0, sticky="nsew",
                                  padx=4, pady=(0, 6))

    # ── KPI CARD HELPER ───────────────────────────────────────────────────
    def _kpi_card(self, parent, label, color):
        f = ctk.CTkFrame(parent, corner_radius=10,
                         border_width=2, border_color=color)
        ctk.CTkLabel(f, text=label, font=ctk.CTkFont(size=11),
                     text_color="gray").pack(padx=10, pady=(6, 1))
        lbl = ctk.CTkLabel(f, text="—",
                           font=ctk.CTkFont(size=20, weight="bold"),
                           text_color=color)
        lbl.pack(padx=10, pady=(0, 6))
        f._val = lbl
        return f

    # ── TREE HELPER ───────────────────────────────────────────────────────
    def _make_tree(self, parent, cols, widths, anchor_cols=None):
        anchor_cols = anchor_cols or set()
        frame = ctk.CTkFrame(parent)
        frame.grid_columnconfigure(0, weight=1)
        frame.grid_rowconfigure(0, weight=1)
        tree = ttk.Treeview(frame, columns=cols, show="headings")
        for col, w in zip(cols, widths):
            tree.heading(col, text=col)
            tree.column(col, width=w,
                        anchor="w" if col in anchor_cols else "center")
        tree.tag_configure("odd", background="#f5f7fa")
        vsb = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=vsb.set)
        tree.grid(row=0, column=0, sticky="nsew", padx=(8, 0), pady=8)
        vsb.grid(row=0, column=1, sticky="ns", pady=8)
        frame.grid(row=0, column=0, sticky="nsew", padx=4, pady=4)
        return tree

    def _clear_tree(self, tree):
        for r in tree.get_children():
            tree.delete(r)

    # ── REFRESH ALL ───────────────────────────────────────────────────────
    def refresh(self):
        self._load_sales()
        self._load_profit()
        self._load_inventory()
        self._load_purchases()
        self._load_expenses()
        self._load_services()
        self._load_balance()
        self._load_daybook()
        self._load_closing()
        self._load_journal()
        self._load_trial_balance()
        self._load_general_ledger()
        self._load_profit_loss()
        self._load_balance_sheet()
        self._load_customer_outstanding()
        self._load_supplier_outstanding()

    def _load_sales(self):
        s = db.get_bill_summary()
        self._sales_kpi["bills"].configure(
            text=str(s.get("total_bills", 0)))
        self._sales_kpi["revenue"].configure(
            text=_rs(s.get("total_sales", 0)))
        self._sales_kpi["profit"].configure(
            text=_rs(s.get("total_profit", 0)))
        self._sales_kpi["loss"].configure(
            text=_rs(abs(s.get("total_loss", 0))))
        self._clear_tree(self.sales_tree)
        for month, revenue, profit in db.get_monthly_sales():
            self.sales_tree.insert("", "end",
                values=(month, _rs(revenue), _rs(profit)))

    def _load_profit(self):
        self._clear_tree(self.profit_tree)
        for i, row in enumerate(db.get_profit_report()):
            tag = "odd" if i % 2 else ""
            self.profit_tree.insert("", "end",
                values=(row["day"], row["bills"],
                        _rs(row["revenue"]), _rs(row["profit"])),
                tags=(tag,))

    def _load_inventory(self):
        ps  = db.get_product_summary()
        low = db.get_low_stock_products()
        sv  = db.get_stock_value()
        self._inv_kpi["total"].configure(
            text=str(ps.get("total", 0)))
        self._inv_kpi["low"].configure(
            text=str(len(low)))
        self._inv_kpi["total_qty"].configure(
            text=str(ps.get("total_qty", 0)))
        self._inv_kpi["stock_val"].configure(
            text=_rs(sv))
        self._clear_tree(self.inv_tree)
        for i, p in enumerate(db.get_all_products()):
            is_low   = p["quantity"] <= p["low_stock_threshold"]
            sv_prod  = p["quantity"] * p["purchase_price"]
            status   = "⚠️ LOW" if is_low else "✅ OK"
            tag      = "low" if is_low else ("odd" if i % 2 else "")
            self.inv_tree.insert("", "end",
                values=(p["name"], p["category"], p["quantity"],
                        _rs(p["purchase_price"]),
                        _rs(p["selling_price"]),
                        _rs(sv_prod), status),
                tags=(tag,))

    def _load_purchases(self):
        s = db.get_purchase_summary()

        self._purch_kpi["total"].configure(
            text=str(s.get("total", 0)))
        self._purch_kpi["spent"].configure(
            text=_rs(s.get("total_spent", 0)))
        self._purch_kpi["qty"].configure(
            text=str(s.get("total_qty", 0)))

        self._clear_tree(self.purch_tree)

        for i, p in enumerate(db.get_all_purchases()):
            tag = "odd" if i % 2 else ""

            price = float(p.get("purchase_price", 0))
            qty = float(p.get("quantity", 0))
            total = float(p.get("total_amount", price * qty))

            self.purch_tree.insert(
                "",
                "end",
                values=(
                    p.get("product_name", ""),
                    p.get("supplier_name", ""),
                    qty,
                    _rs(price),
                    _rs(total),
                    p.get("purchase_date", "")[:10]
                ),
                tags=(tag,)
            )

    def _load_expenses(self):
        s = db.get_expense_summary()
        self._exp_kpi["total"].configure(
            text=_rs(s.get("total_amount", 0)))
        self._exp_kpi["count"].configure(
            text=str(s.get("total", 0)))
        self._clear_tree(self.exp_tree)
        for cat, count, total in db.get_expense_by_category():
            self.exp_tree.insert("", "end",
                values=(cat, count, _rs(total)))

    def _load_services(self):
        self._clear_tree(self.svc_tree)
        for i, s in enumerate(db.get_all_services()):
            tag = "odd" if i % 2 else ""
            self.svc_tree.insert("", "end",
                values=(s["customer_name"],
                        s.get("device_name", ""),
                        s.get("issue", "")[:40],
                        s.get("status", ""),
                        _rs(s["amount"]),
                        s.get("date", "")[:10]),
                tags=(tag,))

    def _load_balance(self):
        now = datetime.now()
        m   = now.strftime("%m")
        y   = now.strftime("%Y")

        # Refresh the opening balance widget (handles all its cards)
        if hasattr(self, "_balance_widget"):
            try:
                self._balance_widget.refresh()
                m = self._balance_widget.month_var.get()
                y = self._balance_widget.year_var.get()
            except Exception:
                pass

        # Stock value (real-time)
        sv = db.get_stock_value()
        if hasattr(self, "lbl_stock_val"):
            self.lbl_stock_val.configure(text=_rs(sv))

        # Xerox revenue across both recording paths
        if hasattr(self, "lbl_xerox_rev"):
            try:
                xrev = sum(rev for _, rev, _ in db.get_xerox_revenue())
            except Exception:
                xrev = 0.0
            self.lbl_xerox_rev.configure(text=_rs(xrev))

        # Payment mode breakdown
        if hasattr(self, "pay_tree"):
            self._clear_tree(self.pay_tree)
            for mode, cnt, total in db.get_bills_by_payment_mode(m, y):
                self.pay_tree.insert("", "end",
                    values=(mode, cnt, _rs(total)))

        # Sales by category this month
        if hasattr(self, "cat_tree"):
            self._clear_tree(self.cat_tree)
            stock_by_cat = {
                c: v for c, v, _ in db.get_stock_value_by_category()}
            for cat, revenue, qty in db.get_monthly_sales_by_category(m, y):
                sval = stock_by_cat.get(cat, 0.0)
                self.cat_tree.insert("", "end",
                    values=(cat, qty, _rs(revenue), _rs(sval)))

    # ── DAY BOOK ────────────────────────────────────────────────────────
    def _build_daybook_tab(self, tab):
        tab.grid_columnconfigure(0, weight=1)
        tab.grid_rowconfigure(2, weight=1)

        filt = ctk.CTkFrame(tab, fg_color="transparent")
        filt.grid(row=0, column=0, sticky="ew", pady=(8, 4))
        for c in range(6):
            filt.grid_columnconfigure(c, weight=0)
        filt.grid_columnconfigure(5, weight=1)

        ctk.CTkLabel(filt, text="Account:").grid(
            row=0, column=0, padx=(4, 2))
        self.book_account = ctk.StringVar(value="cash")
        ctk.CTkOptionMenu(filt, values=["cash", "bank"],
                          variable=self.book_account, width=110,
                          command=lambda _: self._load_daybook()).grid(
            row=0, column=1, padx=2)

        today = datetime.now().strftime("%Y-%m-%d")
        ctk.CTkLabel(filt, text="From:").grid(row=0, column=2, padx=(10, 2))
        self.book_from = ctk.CTkEntry(filt, width=110, height=30)
        self.book_from.grid(row=0, column=3, padx=2)
        self.book_from.insert(0, today)
        ctk.CTkLabel(filt, text="To:").grid(row=0, column=4, padx=(10, 2))
        self.book_to = ctk.CTkEntry(filt, width=110, height=30)
        self.book_to.grid(row=0, column=5, padx=2, sticky="w")
        self.book_to.insert(0, today)
        ctk.CTkButton(filt, text="Load", width=80, height=30,
                      command=self._load_daybook).grid(
            row=0, column=6, padx=(10, 0))

        self.book_totals = ctk.CTkLabel(
            tab, text="", font=ctk.CTkFont(size=13, weight="bold"))
        self.book_totals.grid(row=1, column=0, sticky="w", padx=8, pady=(0, 4))

        cols = ("Time", "Details", "Party", "Mode", "In ₹", "Out ₹", "By")
        widths = [130, 220, 140, 70, 110, 110, 100]
        frame = ctk.CTkFrame(tab)
        frame.grid(row=2, column=0, sticky="nsew", padx=4, pady=4)
        frame.grid_columnconfigure(0, weight=1)
        frame.grid_rowconfigure(0, weight=1)
        self.book_tree = ttk.Treeview(frame, columns=cols, show="headings")
        for col, w in zip(cols, widths):
            self.book_tree.heading(col, text=col)
            self.book_tree.column(
                col, width=w,
                anchor="w" if col in ("Details", "Party") else "center")
        self.book_tree.tag_configure("odd", background="#f5f7fa")
        vsb = ttk.Scrollbar(frame, orient="vertical",
                            command=self.book_tree.yview)
        self.book_tree.configure(yscrollcommand=vsb.set)
        self.book_tree.grid(row=0, column=0, sticky="nsew", padx=(8, 0), pady=8)
        vsb.grid(row=0, column=1, sticky="ns", pady=8)

    def _load_daybook(self):
        account = self.book_account.get()
        date_from = (self.book_from.get() or "").strip() or \
            datetime.now().strftime("%Y-%m-%d")
        date_to = (self.book_to.get() or "").strip() or date_from
        rows, totals = db.get_account_book(account, date_from, date_to)
        self._clear_tree(self.book_tree)
        for r in rows:
            self.book_tree.insert("", "end", values=(
                r["txn_date"], r["description"][:32], r["party"][:18],
                r["mode"],
                _rs(r["inflow"]) if r["inflow"] else "—",
                _rs(r["outflow"]) if r["outflow"] else "—",
                r["by"][:12]))
        self.book_totals.configure(
            text=f"{account.title()}  {date_from} → {date_to}   |   "
                 f"In: {_rs(totals['inflow'])}   Out: {_rs(totals['outflow'])}"
                 f"   Net: {_rs(totals['net'])}")

    # ── DAILY CLOSING ───────────────────────────────────────────────────
    def _build_closing_tab(self, tab):
        tab.grid_columnconfigure(0, weight=1)

        top = ctk.CTkFrame(tab, fg_color="transparent")
        top.grid(row=0, column=0, sticky="ew", pady=(8, 4))
        ctk.CTkLabel(top, text="Date (YYYY-MM-DD):").pack(
            side="left", padx=(4, 6))
        self.close_date = ctk.CTkEntry(top, width=120, height=32)
        self.close_date.pack(side="left")
        self.close_date.insert(0, datetime.now().strftime("%Y-%m-%d"))
        ctk.CTkButton(top, text="Load Day", width=90, height=32,
                      command=self._load_closing).pack(side="left", padx=8)
        self.close_lock_badge = ctk.CTkLabel(
            top, text="", font=ctk.CTkFont(size=12, weight="bold"),
            text_color="#e74c3c")
        self.close_lock_badge.pack(side="left", padx=8)

        cards = ctk.CTkFrame(tab, fg_color="transparent")
        cards.grid(row=1, column=0, sticky="ew", pady=4)
        cards.grid_columnconfigure((0, 1, 2, 3), weight=1)
        self._close_kpi = {}
        for i, (key, label, color) in enumerate([
            ("opening",  "Opening Cash", "#3498db"),
            ("cash_in",  "Cash In",      "#2ecc71"),
            ("cash_out", "Cash Out",     "#e74c3c"),
            ("expected", "Expected",     "#9b59b6"),
        ]):
            f = self._kpi_card(cards, label, color)
            f.grid(row=0, column=i, padx=6, pady=4, sticky="ew")
            self._close_kpi[key] = f._val
        for i, (key, label, color) in enumerate([
            ("bank_closing", "Bank Closing",  "#16a085"),
            ("difference",   "Difference",    "#e67e22"),
            ("status",       "Status",        "#34495e"),
            ("txns",         "Journal Txns",  "#8e44ad"),
        ]):
            f = self._kpi_card(cards, label, color)
            f.grid(row=1, column=i, padx=6, pady=4, sticky="ew")
            self._close_kpi[key] = f._val

        form = ctk.CTkFrame(tab)
        form.grid(row=2, column=0, sticky="ew", padx=4, pady=4)
        form.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(form, text="Counted Cash ₹ *").grid(
            row=0, column=0, sticky="w", padx=12, pady=8)
        self.close_counted = ctk.CTkEntry(form, width=160, height=34)
        self.close_counted.grid(row=0, column=1, sticky="w",
                                padx=(0, 12), pady=8)
        ctk.CTkLabel(form, text="Notes").grid(
            row=1, column=0, sticky="w", padx=12, pady=8)
        self.close_notes = ctk.CTkEntry(form, height=34,
                                        placeholder_text="optional")
        self.close_notes.grid(row=1, column=1, sticky="ew",
                              padx=(0, 12), pady=8)
        ctk.CTkLabel(form, text="Bank Closing (optional)").grid(
            row=2, column=0, sticky="w", padx=12, pady=8)
        self.close_bank = ctk.CTkEntry(form, width=160, height=34,
                                       placeholder_text="auto from journals")
        self.close_bank.grid(row=2, column=1, sticky="w",
                             padx=(0, 12), pady=8)
        ctk.CTkLabel(form, text="Reopen Reason").grid(
            row=3, column=0, sticky="w", padx=12, pady=8)
        self.close_reason = ctk.CTkEntry(form, height=34,
                                         placeholder_text="required to reopen")
        self.close_reason.grid(row=3, column=1, sticky="ew",
                               padx=(0, 12), pady=8)

        btns = ctk.CTkFrame(tab, fg_color="transparent")
        btns.grid(row=3, column=0, sticky="w", padx=4, pady=4)
        ctk.CTkButton(btns, text="💾 Save Closing", height=34,
                      fg_color="#27ae60", hover_color="#219a52",
                      command=self._save_closing).pack(
            side="left", padx=(0, 8))
        ctk.CTkButton(btns, text="🔒 Lock Day", height=34,
                      fg_color="#7f8c8d", hover_color="#6c7a7d",
                      command=self._lock_closing).pack(side="left", padx=(0, 8))
        ctk.CTkButton(btns, text="Close Day (Journal)", height=34,
                      fg_color="#2980b9", hover_color="#2471a3",
                      command=self._close_day_journal).pack(side="left", padx=(0, 8))
        ctk.CTkButton(btns, text="Reopen Day (ADMIN)", height=34,
                      fg_color="#c0392b", hover_color="#a93226",
                      command=self._reopen_day_journal).pack(side="left", padx=(0, 8))
        ctk.CTkButton(btns, text="History", height=34,
                      fg_color="#8e44ad", hover_color="#7d3c98",
                      command=self._load_closing_history).pack(side="left")
        self.close_status = ctk.CTkLabel(
            tab, text="", font=ctk.CTkFont(size=12))
        self.close_status.grid(row=4, column=0, sticky="w", padx=8, pady=4)

        hist_frame = ctk.CTkFrame(tab)
        hist_frame.grid(row=5, column=0, sticky="nsew", padx=4, pady=4)
        tab.grid_rowconfigure(5, weight=1)
        hist_frame.grid_columnconfigure(0, weight=1)
        hist_frame.grid_rowconfigure(0, weight=1)
        hcols = ("Day", "Status", "Opening", "Cash In", "Cash Out",
                 "Expected", "Counted", "Diff", "Bank", "Closed By")
        hwidths = [95, 70, 95, 95, 95, 95, 95, 80, 95, 100]
        self.close_history = ttk.Treeview(hist_frame, columns=hcols,
                                          show="headings", height=6)
        for c, w in zip(hcols, hwidths):
            self.close_history.heading(c, text=c)
            self.close_history.column(c, width=w, anchor="center")
        hvsb = ttk.Scrollbar(hist_frame, orient="vertical",
                             command=self.close_history.yview)
        self.close_history.configure(yscrollcommand=hvsb.set)
        self.close_history.grid(row=0, column=0, sticky="nsew", padx=(8, 0), pady=8)
        hvsb.grid(row=0, column=1, sticky="ns", pady=8)

        ctk.CTkLabel(
            tab,
            text="Closing figures are journal-backed. Legacy cash books remain"
                 " available on the Day Book tab for pre-journal history.",
            font=ctk.CTkFont(size=10), text_color="gray",
            wraplength=900, justify="left").grid(
            row=6, column=0, sticky="w", padx=8, pady=(0, 8))

    def _closing_day(self):
        return (self.close_date.get() or "").strip() or \
            datetime.now().strftime("%Y-%m-%d")

    def _load_closing(self):
        day = self._closing_day()
        data = db.get_daily_closing_data(day)
        self._close_kpi["opening"].configure(text=_rs(data.get("opening_cash", 0)))
        self._close_kpi["cash_in"].configure(text=_rs(data.get("cash_in", 0)))
        self._close_kpi["cash_out"].configure(text=_rs(data.get("cash_out", 0)))
        self._close_kpi["expected"].configure(text=_rs(data.get("expected_cash", 0)))
        self._close_kpi["bank_closing"].configure(text=_rs(data.get("bank_closing", 0)))
        diff = data.get("difference")
        self._close_kpi["difference"].configure(
            text=_rs(diff) if diff is not None else "—")
        self._close_kpi["status"].configure(text=str(data.get("status", "Open")))
        self._close_kpi["txns"].configure(text=str(data.get("txn_count", 0)))
        saved = db.get_daily_closing(day)
        if saved and saved.get("counted_cash") is not None:
            self.close_counted.delete(0, "end")
            self.close_counted.insert(0, str(saved["counted_cash"]))
            self.close_notes.delete(0, "end")
            self.close_notes.insert(0, saved.get("notes", "") or "")
            try:
                self.close_bank.delete(0, "end")
                if saved.get("bank_closing") is not None:
                    self.close_bank.insert(0, str(saved["bank_closing"]))
            except Exception:
                pass
        locked = db.is_day_closed(day) or db.is_day_locked(day)
        self.close_lock_badge.configure(
            text="LOCKED / CLOSED" if locked else "")
        self.close_status.configure(
            text=f"Source: {data.get('opening_src', 'monthly opening')} "
                 f"({data.get('source', 'journal')})." if not locked else
                 "This day is closed. Backdated vouchers into it are refused.")

    def _closing_user(self):
        user = session_user(self) or {}
        return user.get("username", "")

    def _save_closing(self):
        if not require_admin(self, "save daily closings"):
            return
        day = self._closing_day()
        ok, err = db.save_daily_closing(
            day, (self.close_counted.get() or "").strip(),
            notes=(self.close_notes.get() or "").strip(),
            user=self._closing_user())
        if not ok:
            self.close_status.configure(text=f"❌ {err}", text_color="red")
            return
        self._load_closing()
        self.close_status.configure(
            text=f"✅ Closing saved for {day}.", text_color="green")

    def _lock_closing(self):
        if not require_admin(self, "lock daily closings"):
            return
        day = self._closing_day()
        ok, err = db.lock_daily_closing(day, user=self._closing_user())
        if not ok:
            self.close_status.configure(text=f"❌ {err}", text_color="red")
            return
        self._load_closing()
        self.close_status.configure(
            text=f"🔒 {day} locked.", text_color="green")

    def _close_day_journal(self):
        if not require_admin(self, "close business days"):
            return
        day = self._closing_day()
        counted = (self.close_counted.get() or "").strip()
        bank = (self.close_bank.get() or "").strip() or None
        ok, err = db.close_day(
            day, counted, bank_closing=bank,
            notes=(self.close_notes.get() or "").strip(),
            user=self._closing_user())
        if not ok:
            self.close_status.configure(text=f"❌ {err}", text_color="red")
            return
        self._load_closing()
        self._load_closing_history()
        self.close_status.configure(
            text=f"✅ Closing saved for {day} and day closed.",
            text_color="green")

    def _reopen_day_journal(self):
        if not require_admin(self, "reopen closed days"):
            return
        day = self._closing_day()
        reason = (self.close_reason.get() or "").strip()
        ok, err = db.reopen_day(day, reason, user=self._closing_user(),
                                is_admin=True)
        if not ok:
            self.close_status.configure(text=f"❌ {err}", text_color="red")
            return
        self._load_closing()
        self._load_closing_history()
        self.close_status.configure(
            text=f"✅ {day} reopened. Reason recorded in the audit log.",
            text_color="green")

    def _load_closing_history(self):
        if not hasattr(self, "close_history"):
            return
        self._clear_tree(self.close_history)
        for r in db.get_closing_history(60):
            self.close_history.insert("", "end", values=(
                (r.get("day") or "")[:10],
                r.get("closing_status") or ("Closed" if r.get("locked") else "Open"),
                _rs(r.get("opening_cash", 0)),
                _rs(r.get("cash_in", 0)),
                _rs(r.get("cash_out", 0)),
                _rs(r.get("expected_cash", 0)),
                _rs(r.get("counted_cash") or 0),
                _rs(r.get("difference") or 0),
                _rs(r.get("bank_closing") or 0),
                (r.get("closed_by") or r.get("created_by") or "")[:14]))

    # ── JOURNAL DAY BOOK ────────────────────────────────────────────────
    def _build_journal_tab(self, tab):
        tab.grid_columnconfigure(0, weight=1)
        tab.grid_rowconfigure(3, weight=1)

        filt = ctk.CTkFrame(tab, fg_color="transparent")
        filt.grid(row=0, column=0, sticky="ew", pady=(8, 4))
        today = datetime.now().strftime("%Y-%m-%d")

        ctk.CTkLabel(filt, text="From:").grid(row=0, column=0, padx=(4, 2))
        self.j_from = ctk.CTkEntry(filt, width=105, height=30)
        self.j_from.grid(row=0, column=1, padx=2)
        self.j_from.insert(0, today)
        ctk.CTkLabel(filt, text="To:").grid(row=0, column=2, padx=(8, 2))
        self.j_to = ctk.CTkEntry(filt, width=105, height=30)
        self.j_to.grid(row=0, column=3, padx=2)
        self.j_to.insert(0, today)

        ctk.CTkLabel(filt, text="Type:").grid(row=0, column=4, padx=(8, 2))
        self.j_type = ctk.StringVar(value="All")
        ctk.CTkOptionMenu(filt, values=["All"] + db.get_day_book_types(),
                          variable=self.j_type, width=140,
                          command=lambda _: self._load_journal()).grid(
            row=0, column=5, padx=2)

        ctk.CTkLabel(filt, text="Account:").grid(row=0, column=6, padx=(8, 2))
        self.j_account = ctk.StringVar(value="All")
        accounts = ["All"] + [a["account_code"] for a in db.get_accounts()]
        ctk.CTkOptionMenu(filt, values=accounts, variable=self.j_account,
                          width=210,
                          command=lambda _: self._load_journal()).grid(
            row=0, column=7, padx=2)

        ctk.CTkLabel(filt, text="Party:").grid(row=0, column=8, padx=(8, 2))
        self.j_party = ctk.StringVar(value="All")
        ctk.CTkOptionMenu(filt, values=["All", "customer", "supplier"],
                          variable=self.j_party, width=100,
                          command=lambda _: self._load_journal()).grid(
            row=0, column=9, padx=2)

        ctk.CTkLabel(filt, text="Search:").grid(row=1, column=0, padx=(4, 2),
                                                pady=(4, 0))
        self.j_search = ctk.CTkEntry(filt, width=260, height=30,
                                     placeholder_text="reference / narration / party")
        self.j_search.grid(row=1, column=1, columnspan=3, sticky="w",
                           padx=2, pady=(4, 0))
        ctk.CTkButton(filt, text="Load", width=80, height=30,
                      command=self._load_journal).grid(
            row=1, column=4, padx=(8, 0), pady=(4, 0))
        ctk.CTkLabel(
            filt,
            text="Every posted journal line exactly once. Reversals are shown"
                 " as their own type and net to zero.",
            font=ctk.CTkFont(size=10), text_color="gray").grid(
            row=1, column=5, columnspan=5, sticky="w", padx=(8, 0), pady=(4, 0))

        self.j_totals = ctk.CTkLabel(
            tab, text="", font=ctk.CTkFont(size=13, weight="bold"))
        self.j_totals.grid(row=1, column=0, sticky="w", padx=8, pady=(0, 4))

        transfer = ctk.CTkFrame(tab)
        transfer.grid(row=2, column=0, sticky="ew", padx=4, pady=4)
        ctk.CTkLabel(transfer, text="Cash / Bank Transfer:").pack(
            side="left", padx=(10, 6))
        self.trf_from = ctk.StringVar(value="cash")
        ctk.CTkOptionMenu(transfer, values=["cash", "bank"],
                          variable=self.trf_from, width=90).pack(
            side="left", padx=4)
        ctk.CTkLabel(transfer, text="to").pack(side="left", padx=2)
        self.trf_to = ctk.StringVar(value="bank")
        ctk.CTkOptionMenu(transfer, values=["bank", "cash"],
                          variable=self.trf_to, width=90).pack(
            side="left", padx=4)
        ctk.CTkLabel(transfer, text="Amount").pack(side="left", padx=(10, 2))
        self.trf_amount = ctk.CTkEntry(transfer, width=110, height=30)
        self.trf_amount.pack(side="left", padx=4)
        ctk.CTkLabel(transfer, text="Remarks").pack(side="left", padx=(8, 2))
        self.trf_notes = ctk.CTkEntry(transfer, width=200, height=30)
        self.trf_notes.pack(side="left", padx=4)
        ctk.CTkButton(transfer, text="Post Transfer", width=110, height=30,
                      fg_color="#2980b9", hover_color="#2471a3",
                      command=self._post_transfer).pack(side="left", padx=8)
        self.trf_status = ctk.CTkLabel(transfer, text="",
                                       font=ctk.CTkFont(size=11))
        self.trf_status.pack(side="left", padx=6)

        cols = ("Journal No", "Date / Time", "Type", "Reference", "Narration",
                "Account", "Debit", "Credit", "Party", "Source Ref", "Status")
        widths = [120, 130, 110, 130, 200, 200, 95, 95, 130, 110, 75]
        frame = ctk.CTkFrame(tab)
        frame.grid(row=3, column=0, sticky="nsew", padx=4, pady=4)
        frame.grid_columnconfigure(0, weight=1)
        frame.grid_rowconfigure(0, weight=1)
        self.j_tree = ttk.Treeview(frame, columns=cols, show="headings")
        for c, w in zip(cols, widths):
            self.j_tree.heading(c, text=c)
            self.j_tree.column(
                c, width=w,
                anchor="w" if c in ("Narration", "Account", "Party") else "center")
        self.j_tree.tag_configure("odd", background="#f5f7fa")
        vsb = ttk.Scrollbar(frame, orient="vertical",
                            command=self.j_tree.yview)
        self.j_tree.configure(yscrollcommand=vsb.set)
        self.j_tree.grid(row=0, column=0, sticky="nsew", padx=(8, 0), pady=8)
        vsb.grid(row=0, column=1, sticky="ns", pady=8)

    def _load_journal(self):
        date_from = (self.j_from.get() or "").strip() or \
            datetime.now().strftime("%Y-%m-%d")
        date_to = (self.j_to.get() or "").strip() or date_from
        types = [] if self.j_type.get() == "All" else [self.j_type.get()]
        account = None if self.j_account.get() == "All" else self.j_account.get()
        party = None if self.j_party.get() == "All" else self.j_party.get()
        search = (self.j_search.get() or "").strip()
        rows, totals = db.get_day_book(
            date_from, date_to, transaction_types=types,
            account_code=account, party_type=party, search=search)
        self._clear_tree(self.j_tree)
        if totals.get("error"):
            self.j_totals.configure(text=totals["error"], text_color="#e74c3c")
            return
        for i, r in enumerate(rows):
            self.j_tree.insert("", "end", tags=("odd",) if i % 2 else (),
                values=(
                    r["journal_number"],
                    str(r["transaction_date"])[:16],
                    r["transaction_type"],
                    str(r["reference"])[:24],
                    str(r["narration"])[:44],
                    f"{r['account_code']} - {r['account_name']}"[:40],
                    _rs(r["debit"]) if r["debit"] else "—",
                    _rs(r["credit"]) if r["credit"] else "—",
                    str(r["party"])[:20],
                    str(r["source_ref"])[:20],
                    r["status"]))
        balanced = round(totals["debit"] - totals["credit"], 2) == 0
        self.j_totals.configure(
            text=f"{date_from} → {date_to}   |   Debit: {_rs(totals['debit'])}"
                 f"   Credit: {_rs(totals['credit'])}"
                 f"   Lines: {totals['lines']}   Journals: {totals['entries']}"
                 f"   {'BALANCED' if balanced else 'OUT OF BALANCE'}",
            text_color="#27ae60" if balanced else "#e74c3c")

    def _post_transfer(self):
        if not require_admin(self, "post cash/bank transfers"):
            return
        amount = (self.trf_amount.get() or "").strip()
        ok_id, err = db.create_transfer(
            self.trf_from.get(), self.trf_to.get(), amount,
            remarks=(self.trf_notes.get() or "").strip(),
            created_by=self._closing_user())
        if not ok_id:
            self.trf_status.configure(text=f"❌ {err}", text_color="red")
            return
        self.trf_status.configure(text=f"✅ Transfer posted (journal #{ok_id}).",
                                  text_color="green")
        self._load_journal()

    # ── TRIAL BALANCE ───────────────────────────────────────────────────
    def _build_trial_balance_tab(self, tab):
        tab.grid_columnconfigure(0, weight=1)
        tab.grid_rowconfigure(2, weight=1)
        today = datetime.now().strftime("%Y-%m-%d")

        filt = ctk.CTkFrame(tab, fg_color="transparent")
        filt.grid(row=0, column=0, sticky="ew", pady=(8, 4))
        ctk.CTkLabel(filt, text="From:").grid(row=0, column=0, padx=(4, 2))
        self.tb_from = ctk.CTkEntry(filt, width=105, height=30)
        self.tb_from.grid(row=0, column=1, padx=2)
        self.tb_from.insert(0, today)
        ctk.CTkLabel(filt, text="To:").grid(row=0, column=2, padx=(8, 2))
        self.tb_to = ctk.CTkEntry(filt, width=105, height=30)
        self.tb_to.grid(row=0, column=3, padx=2)
        self.tb_to.insert(0, today)
        ctk.CTkLabel(filt, text="As of (optional):").grid(
            row=0, column=4, padx=(8, 2))
        self.tb_as_of = ctk.CTkEntry(filt, width=105, height=30,
                                     placeholder_text="YYYY-MM-DD")
        self.tb_as_of.grid(row=0, column=5, padx=2)
        ctk.CTkButton(filt, text="Load", width=80, height=30,
                      command=self._load_trial_balance).grid(
            row=0, column=6, padx=(10, 0))
        ctk.CTkLabel(filt, text="Journal-backed. Posted entries only;"
                                " reversals net to zero.",
                     font=ctk.CTkFont(size=10), text_color="gray").grid(
            row=0, column=7, padx=(12, 0))

        kpi = ctk.CTkFrame(tab, fg_color="transparent")
        kpi.grid(row=1, column=0, sticky="ew", pady=(0, 4))
        kpi.grid_columnconfigure((0, 1, 2, 3), weight=1)
        self._tb_kpi = {}
        for i, (key, label, color) in enumerate([
            ("debit", "Total Debit", "#2ecc71"),
            ("credit", "Total Credit", "#e74c3c"),
            ("difference", "Difference", "#e67e22"),
            ("status", "Status", "#34495e"),
        ]):
            f = self._kpi_card(kpi, label, color)
            f.grid(row=0, column=i, padx=6, pady=4, sticky="ew")
            self._tb_kpi[key] = f._val

        container = ctk.CTkFrame(tab)
        container.grid(row=2, column=0, sticky="nsew", pady=4)
        container.grid_columnconfigure(0, weight=1)
        container.grid_rowconfigure(0, weight=1)
        cols = ("Code", "Account", "Type", "Opening Dr", "Opening Cr",
                "Period Dr", "Period Cr", "Closing Dr", "Closing Cr")
        widths = [170, 220, 90, 105, 105, 105, 105, 105, 105]
        self.tb_tree = self._make_tree(container, cols, widths,
                                       anchor_cols={"Account"})
        self.tb_status = ctk.CTkLabel(tab, text="",
                                      font=ctk.CTkFont(size=11))
        self.tb_status.grid(row=3, column=0, sticky="w", padx=8, pady=(0, 6))

    def _load_trial_balance(self):
        if not hasattr(self, "tb_tree"):
            return
        d_from = (self.tb_from.get() or "").strip() or None
        d_to = (self.tb_to.get() or "").strip() or None
        as_of = (self.tb_as_of.get() or "").strip() or None
        res = db.get_trial_balance(d_from, d_to, as_of=as_of)
        self._clear_tree(self.tb_tree)
        totals = res.get("totals") or {}
        if res.get("error"):
            self.tb_status.configure(text=f"Error: {res['error']}",
                                     text_color="#e74c3c")
            for key in ("debit", "credit", "difference"):
                self._tb_kpi[key].configure(text=_rs(0))
            self._tb_kpi["status"].configure(text="—", text_color="#34495e")
            return
        for i, r in enumerate(res.get("rows") or []):
            self.tb_tree.insert(
                "", "end", tags=("odd",) if i % 2 else (),
                values=(r["account_code"], r["account_name"], r["account_type"],
                        _rs(r["opening_debit"]), _rs(r["opening_credit"]),
                        _rs(r["period_debit"]), _rs(r["period_credit"]),
                        _rs(r["closing_debit"]), _rs(r["closing_credit"])))
        balanced = bool(totals.get("balanced"))
        self._tb_kpi["debit"].configure(
            text=_rs(totals.get("closing_debit", 0)))
        self._tb_kpi["credit"].configure(
            text=_rs(totals.get("closing_credit", 0)))
        self._tb_kpi["difference"].configure(
            text=_rs(totals.get("difference", 0)))
        self._tb_kpi["status"].configure(
            text="BALANCED" if balanced else "UNBALANCED",
            text_color="#27ae60" if balanced else "#e74c3c")
        self.tb_status.configure(
            text=(f"{totals.get('accounts', 0)} account(s) | "
                  f"Period Dr {_rs(totals.get('period_debit', 0))} / "
                  f"Cr {_rs(totals.get('period_credit', 0))} | "
                  f"Journal Dr {_rs(totals.get('journal_debit', 0))} / "
                  f"Cr {_rs(totals.get('journal_credit', 0))}"),
            text_color="#27ae60" if balanced else "#e74c3c")

    # ── GENERAL LEDGER ──────────────────────────────────────────────────
    def _build_general_ledger_tab(self, tab):
        tab.grid_columnconfigure(0, weight=1)
        tab.grid_rowconfigure(3, weight=1)
        today = datetime.now().strftime("%Y-%m-%d")

        accounts = db.get_accounts()
        self._gl_account_map = {}
        for a in accounts:
            label = f"{a['account_code']} - {a['account_name']}"
            self._gl_account_map[label] = a["account_code"]
        values = list(self._gl_account_map) or ["(no accounts)"]
        default = values[0]
        for label in values:
            if label.startswith("ASSETS:Cash"):
                default = label
                break

        filt = ctk.CTkFrame(tab, fg_color="transparent")
        filt.grid(row=0, column=0, sticky="ew", pady=(8, 4))
        ctk.CTkLabel(filt, text="Account:").grid(row=0, column=0, padx=(4, 2))
        self.gl_account = ctk.StringVar(value=default)
        ctk.CTkOptionMenu(
            filt, values=values, variable=self.gl_account, width=270,
            command=lambda _: self._load_general_ledger()).grid(
            row=0, column=1, padx=2)
        ctk.CTkLabel(filt, text="From:").grid(row=0, column=2, padx=(8, 2))
        self.gl_from = ctk.CTkEntry(filt, width=105, height=30)
        self.gl_from.grid(row=0, column=3, padx=2)
        self.gl_from.insert(0, today)
        ctk.CTkLabel(filt, text="To:").grid(row=0, column=4, padx=(8, 2))
        self.gl_to = ctk.CTkEntry(filt, width=105, height=30)
        self.gl_to.grid(row=0, column=5, padx=2)
        self.gl_to.insert(0, today)
        ctk.CTkLabel(filt, text="Type:").grid(row=0, column=6, padx=(8, 2))
        self.gl_type = ctk.StringVar(value="All")
        ctk.CTkOptionMenu(
            filt, values=["All"] + db.get_day_book_types(),
            variable=self.gl_type, width=140,
            command=lambda _: self._load_general_ledger()).grid(
            row=0, column=7, padx=2)
        ctk.CTkLabel(filt, text="Search:").grid(
            row=1, column=0, padx=(4, 2), pady=(4, 0))
        self.gl_search = ctk.CTkEntry(
            filt, width=260, height=30,
            placeholder_text="journal / reference / narration")
        self.gl_search.grid(row=1, column=1, columnspan=3, sticky="w",
                            padx=2, pady=(4, 0))
        ctk.CTkButton(filt, text="Load", width=80, height=30,
                      command=self._load_general_ledger).grid(
            row=1, column=4, padx=(8, 0), pady=(4, 0))
        ctk.CTkButton(filt, text="Inspect Entry", width=110, height=30,
                      fg_color="#8e44ad", hover_color="#7d3c98",
                      command=self._inspect_selected_ledger_entry).grid(
            row=1, column=5, padx=(8, 0), pady=(4, 0))
        ctk.CTkLabel(filt, text="Double-click a line to inspect its journal.",
                     font=ctk.CTkFont(size=10), text_color="gray").grid(
            row=1, column=6, columnspan=2, padx=(12, 0), pady=(4, 0))

        summary = ctk.CTkFrame(tab, fg_color="transparent")
        summary.grid(row=1, column=0, sticky="ew", pady=(2, 2))
        self.gl_opening = ctk.CTkLabel(
            summary, text="Opening: —", font=ctk.CTkFont(size=12, weight="bold"))
        self.gl_opening.pack(side="left", padx=(8, 18))
        self.gl_debit = ctk.CTkLabel(
            summary, text="Debit: —", font=ctk.CTkFont(size=12, weight="bold"))
        self.gl_debit.pack(side="left", padx=(0, 18))
        self.gl_credit = ctk.CTkLabel(
            summary, text="Credit: —", font=ctk.CTkFont(size=12, weight="bold"))
        self.gl_credit.pack(side="left", padx=(0, 18))
        self.gl_closing = ctk.CTkLabel(
            summary, text="Closing: —", font=ctk.CTkFont(size=12, weight="bold"))
        self.gl_closing.pack(side="left")

        self.gl_status = ctk.CTkLabel(tab, text="",
                                      font=ctk.CTkFont(size=11))
        self.gl_status.grid(row=2, column=0, sticky="w", padx=8, pady=(0, 2))

        container = ctk.CTkFrame(tab)
        container.grid(row=3, column=0, sticky="nsew", pady=4)
        container.grid_columnconfigure(0, weight=1)
        container.grid_rowconfigure(0, weight=1)
        cols = ("Date / Time", "Journal No", "Reference", "Narration",
                "Debit", "Credit", "Balance")
        widths = [135, 130, 145, 250, 105, 105, 130]
        self.gl_tree = self._make_tree(container, cols, widths,
                                       anchor_cols={"Narration"})
        self._ledger_entry_map = {}
        self.gl_tree.bind("<Double-1>", self._on_ledger_double_click)

    def _load_general_ledger(self):
        if not hasattr(self, "gl_tree"):
            return
        label = self.gl_account.get()
        code = self._gl_account_map.get(label, label)
        d_from = (self.gl_from.get() or "").strip() or None
        d_to = (self.gl_to.get() or "").strip() or None
        types = [] if self.gl_type.get() == "All" else [self.gl_type.get()]
        search = (self.gl_search.get() or "").strip()
        res = db.get_general_ledger(code, d_from, d_to, search=search,
                                    transaction_types=types)
        self._clear_tree(self.gl_tree)
        self._ledger_entry_map = {}
        if res.get("error"):
            self.gl_status.configure(text=f"Error: {res['error']}",
                                     text_color="#e74c3c")
            self.gl_opening.configure(text="Opening: —")
            self.gl_debit.configure(text="Debit: —")
            self.gl_credit.configure(text="Credit: —")
            self.gl_closing.configure(text="Closing: —")
            return
        for i, r in enumerate(res.get("rows") or []):
            iid = str(r.get("line_id"))
            self.gl_tree.insert(
                "", "end", iid=iid, tags=("odd",) if i % 2 else (),
                values=(str(r["transaction_date"])[:16], r["journal_number"],
                        str(r["reference"])[:26], str(r["narration"])[:52],
                        _rs(r["debit"]) if r["debit"] else "—",
                        _rs(r["credit"]) if r["credit"] else "—",
                        _rs_side(r["balance"])))
            self._ledger_entry_map[iid] = r.get("entry_id")
        totals = res.get("totals") or {}
        self.gl_opening.configure(
            text=f"Opening: {_rs_side(res.get('opening_balance', 0))}")
        self.gl_debit.configure(text=f"Debit: {_rs(totals.get('debit', 0))}")
        self.gl_credit.configure(text=f"Credit: {_rs(totals.get('credit', 0))}")
        self.gl_closing.configure(
            text=f"Closing: {_rs_side(res.get('closing_balance', 0))}")
        acc = res.get("account") or {}
        if not (res.get("rows") or []):
            self.gl_status.configure(
                text=(f"No journal lines for {acc.get('account_code', '')} "
                      "in the selected range/filters."),
                text_color="#e67e22")
        else:
            self.gl_status.configure(
                text=(f"{acc.get('account_code', '')} - "
                      f"{acc.get('account_name', '')} | "
                      f"{totals.get('lines', 0)} line(s). Running balance is "
                      "the true balance for the date range."),
                text_color="gray")

    def _on_ledger_double_click(self, _event=None):
        sel = self.gl_tree.selection()
        if not sel:
            return
        self._inspect_ledger_entry(self._ledger_entry_map.get(sel[0]))

    def _inspect_selected_ledger_entry(self):
        sel = self.gl_tree.selection()
        if not sel:
            self.gl_status.configure(text="Select a ledger line to inspect.",
                                     text_color="#e67e22")
            return
        self._inspect_ledger_entry(self._ledger_entry_map.get(sel[0]))

    def _inspect_ledger_entry(self, entry_id):
        if not entry_id:
            return
        entry = db.get_journal_entry(entry_id)
        if not entry:
            messagebox.showinfo("Journal Entry", "Journal entry not found.")
            return
        lines = []
        for l in entry.get("lines", []):
            lines.append(
                f"{l['account_code']}  Dr {_rs(l['debit'])}  "
                f"Cr {_rs(l['credit'])}  {l.get('description', '')}")
        body = (f"{entry.get('journal_number', '')}\n"
                f"Date: {entry.get('transaction_date', '')}\n"
                f"Status: {entry.get('status', '')}\n"
                f"Reference: {entry.get('reference_type', '')}"
                f"#{entry.get('reference_id', 0)}\n\n"
                + "\n".join(lines) +
                f"\n\nDebit total: {_rs(entry.get('debit_total', 0))}"
                f"   Credit total: {_rs(entry.get('credit_total', 0))}")
        messagebox.showinfo("Journal Entry", body)

    # ── PROFIT & LOSS ───────────────────────────────────────────────────
    def _build_profit_loss_tab(self, tab):
        tab.grid_columnconfigure(0, weight=1)
        tab.grid_rowconfigure(3, weight=1)
        today = datetime.now().strftime("%Y-%m-%d")

        filt = ctk.CTkFrame(tab, fg_color="transparent")
        filt.grid(row=0, column=0, sticky="ew", pady=(8, 4))
        ctk.CTkLabel(filt, text="From:").grid(row=0, column=0, padx=(4, 2))
        self.pl_from = ctk.CTkEntry(filt, width=105, height=30)
        self.pl_from.grid(row=0, column=1, padx=2)
        self.pl_from.insert(0, db.get_financial_year_start(today))
        ctk.CTkLabel(filt, text="To:").grid(row=0, column=2, padx=(8, 2))
        self.pl_to = ctk.CTkEntry(filt, width=105, height=30)
        self.pl_to.grid(row=0, column=3, padx=2)
        self.pl_to.insert(0, today)
        ctk.CTkButton(filt, text="Load", width=80, height=30,
                      command=self._load_profit_loss).grid(
            row=0, column=4, padx=(10, 0))
        ctk.CTkLabel(filt, text="Journal-backed. Posted entries only; "
                                "capital and loans are not income.",
                     font=ctk.CTkFont(size=10), text_color="gray").grid(
            row=0, column=5, padx=(12, 0))

        kpi = ctk.CTkFrame(tab, fg_color="transparent")
        kpi.grid(row=1, column=0, sticky="ew", pady=(0, 4))
        kpi.grid_columnconfigure((0, 1, 2, 3), weight=1)
        self._pl_kpi = {}
        for i, (key, label, color) in enumerate([
            ("income", "Total Income", "#2ecc71"),
            ("expenses", "Total Expenses", "#e74c3c"),
            ("net", "Net Profit / (Loss)", "#2980b9"),
            ("gross", "Gross Profit", "#8e44ad"),
        ]):
            f = self._kpi_card(kpi, label, color)
            f.grid(row=0, column=i, padx=6, pady=4, sticky="ew")
            self._pl_kpi[key] = f._val

        self.pl_status = ctk.CTkLabel(tab, text="", font=ctk.CTkFont(size=11))
        self.pl_status.grid(row=2, column=0, sticky="w", padx=8, pady=(0, 2))

        container = ctk.CTkFrame(tab)
        container.grid(row=3, column=0, sticky="nsew", pady=4)
        container.grid_columnconfigure(0, weight=1)
        container.grid_rowconfigure(0, weight=1)
        cols = ("Section", "Code", "Account", "Amount")
        widths = [210, 230, 260, 140]
        self.pl_tree = self._make_tree(container, cols, widths,
                                       anchor_cols={"Account"})

        self.pl_notes = ctk.CTkLabel(tab, text="", font=ctk.CTkFont(size=10),
                                     text_color="gray", justify="left",
                                     wraplength=980)
        self.pl_notes.grid(row=4, column=0, sticky="w", padx=8, pady=(0, 6))

    def _load_profit_loss(self):
        if not hasattr(self, "pl_tree"):
            return
        d_from = (self.pl_from.get() or "").strip() or None
        d_to = (self.pl_to.get() or "").strip() or None
        res = db.get_profit_loss(d_from, d_to)
        self._clear_tree(self.pl_tree)
        if res.get("error"):
            self.pl_status.configure(text=f"Error: {res['error']}",
                                     text_color="#e74c3c")
            for key in ("income", "expenses", "net", "gross"):
                self._pl_kpi[key].configure(text=_rs(0))
            self.pl_notes.configure(text="")
            return

        inc = res.get("income") or {}
        exp = res.get("expenses") or {}
        for r in inc.get("accounts") or []:
            self.pl_tree.insert("", "end", values=(
                r["group"], r["account_code"], r["account_name"],
                _rs(r["amount"])))
        for r in exp.get("accounts") or []:
            self.pl_tree.insert("", "end", tags=("odd",), values=(
                r["group"], r["account_code"], r["account_name"],
                _rs(r["amount"])))

        net = float(res.get("net_profit") or 0)
        self._pl_kpi["income"].configure(text=_rs(inc.get("total", 0)))
        self._pl_kpi["expenses"].configure(text=_rs(exp.get("total", 0)))
        self._pl_kpi["net"].configure(
            text=_rs(net),
            text_color="#27ae60" if net >= 0 else "#e74c3c")
        gross = res.get("gross_profit")
        self._pl_kpi["gross"].configure(
            text=_rs(gross) if gross is not None else "N/A")

        if not (inc.get("accounts") or exp.get("accounts")):
            self.pl_status.configure(
                text="No posted income or expense activity in this period.",
                text_color="#e67e22")
        else:
            self.pl_status.configure(
                text=(f"{res['date_from']} to {res['date_to']} | "
                      f"Income {_rs(inc.get('total', 0))} | "
                      f"Expenses {_rs(exp.get('total', 0))} | "
                      f"{res.get('net_profit_label', 'Profit')} {_rs(abs(net))}"
                      + ("" if gross is not None
                         else " | Gross profit unavailable (no COGS posted)")),
                text_color="#27ae60" if net >= 0 else "#e74c3c")
        self.pl_notes.configure(text=" ".join(res.get("notes") or []))

    # ── BALANCE SHEET ───────────────────────────────────────────────────
    def _build_balance_sheet_tab(self, tab):
        tab.grid_columnconfigure(0, weight=1)
        tab.grid_rowconfigure(3, weight=1)
        today = datetime.now().strftime("%Y-%m-%d")

        filt = ctk.CTkFrame(tab, fg_color="transparent")
        filt.grid(row=0, column=0, sticky="ew", pady=(8, 4))
        ctk.CTkLabel(filt, text="As of:").grid(row=0, column=0, padx=(4, 2))
        self.bs_asof = ctk.CTkEntry(filt, width=105, height=30)
        self.bs_asof.grid(row=0, column=1, padx=2)
        self.bs_asof.insert(0, today)
        ctk.CTkLabel(filt, text="FY start:").grid(row=0, column=2, padx=(8, 2))
        self.bs_fy_start = ctk.CTkEntry(filt, width=105, height=30)
        self.bs_fy_start.grid(row=0, column=3, padx=2)
        self.bs_fy_start.insert(0, db.get_financial_year_start(today))
        ctk.CTkButton(filt, text="Load", width=80, height=30,
                      command=self._load_balance_sheet).grid(
            row=0, column=4, padx=(10, 0))
        ctk.CTkLabel(filt, text="Journal-backed. Never forced to balance.",
                     font=ctk.CTkFont(size=10), text_color="gray").grid(
            row=0, column=5, padx=(12, 0))

        kpi = ctk.CTkFrame(tab, fg_color="transparent")
        kpi.grid(row=1, column=0, sticky="ew", pady=(0, 4))
        kpi.grid_columnconfigure((0, 1, 2, 3), weight=1)
        self._bs_kpi = {}
        for i, (key, label, color) in enumerate([
            ("assets", "Total Assets", "#2ecc71"),
            ("liabilities", "Total Liabilities", "#e74c3c"),
            ("equity", "Total Equity", "#2980b9"),
            ("status", "Status", "#34495e"),
        ]):
            f = self._kpi_card(kpi, label, color)
            f.grid(row=0, column=i, padx=6, pady=4, sticky="ew")
            self._bs_kpi[key] = f._val

        self.bs_status = ctk.CTkLabel(tab, text="", font=ctk.CTkFont(size=11))
        self.bs_status.grid(row=2, column=0, sticky="w", padx=8, pady=(0, 2))

        container = ctk.CTkFrame(tab)
        container.grid(row=3, column=0, sticky="nsew", pady=4)
        container.grid_columnconfigure(0, weight=1)
        container.grid_rowconfigure(0, weight=1)
        cols = ("Section", "Code", "Account", "Amount")
        widths = [170, 230, 300, 140]
        self.bs_tree = self._make_tree(container, cols, widths,
                                       anchor_cols={"Account"})

        self.bs_notes = ctk.CTkLabel(tab, text="", font=ctk.CTkFont(size=10),
                                     text_color="gray", justify="left",
                                     wraplength=980)
        self.bs_notes.grid(row=4, column=0, sticky="w", padx=8, pady=(0, 6))

    def _load_balance_sheet(self):
        if not hasattr(self, "bs_tree"):
            return
        as_of = (self.bs_asof.get() or "").strip() or None
        fy_start = (self.bs_fy_start.get() or "").strip() or None
        res = db.get_balance_sheet(as_of, period_start=fy_start)
        self._clear_tree(self.bs_tree)
        if res.get("error"):
            self.bs_status.configure(text=f"Error: {res['error']}",
                                     text_color="#e74c3c")
            for key in ("assets", "liabilities", "equity"):
                self._bs_kpi[key].configure(text=_rs(0))
            self._bs_kpi["status"].configure(text="—", text_color="#34495e")
            self.bs_notes.configure(text="")
            return

        for r in (res.get("assets") or {}).get("accounts") or []:
            self.bs_tree.insert("", "end", values=(
                "Assets", r["account_code"], r["account_name"],
                _rs(r["amount"])))
        for r in (res.get("liabilities") or {}).get("accounts") or []:
            self.bs_tree.insert("", "end", tags=("odd",), values=(
                "Liabilities", r["account_code"], r["account_name"],
                _rs(r["amount"])))
        for r in (res.get("equity") or {}).get("accounts") or []:
            self.bs_tree.insert("", "end", values=(
                "Equity account", r["account_code"], r["account_name"],
                _rs(r["amount"])))
        equity = res.get("equity") or {}
        for label, value in (
            ("Retained earnings b/f (prior-period profit)",
             res.get("prior_period_profit", 0)),
            ("Current-period profit / (loss)",
             res.get("current_period_profit", 0)),
        ):
            self.bs_tree.insert("", "end", tags=("odd",), values=(
                "Equity", "", label, _rs(value)))

        balanced = bool(res.get("balanced"))
        self._bs_kpi["assets"].configure(text=_rs(res.get("total_assets", 0)))
        self._bs_kpi["liabilities"].configure(
            text=_rs(res.get("total_liabilities", 0)))
        self._bs_kpi["equity"].configure(text=_rs(res.get("total_equity", 0)))
        self._bs_kpi["status"].configure(
            text="BALANCED" if balanced else "UNBALANCED",
            text_color="#27ae60" if balanced else "#e74c3c")

        has_rows = bool(
            (res.get("assets") or {}).get("accounts") or
            (res.get("liabilities") or {}).get("accounts") or
            (res.get("equity") or {}).get("accounts") or
            abs(float(res.get("total_assets") or 0)) > 0 or
            abs(float(res.get("total_liabilities") or 0)) > 0 or
            abs(float(res.get("total_equity") or 0)) > 0)
        if not has_rows:
            self.bs_status.configure(
                text=f"No posted balance-sheet activity as of {res['as_of']}.",
                text_color="#e67e22")
        else:
            self.bs_status.configure(
                text=(f"As of {res['as_of']} | Period {res['period_start']} "
                      f"to {res['as_of']} | Assets {_rs(res.get('total_assets', 0))} | "
                      f"Liabilities {_rs(res.get('total_liabilities', 0))} | "
                      f"Equity {_rs(res.get('total_equity', 0))} | "
                      f"L+E {_rs(res.get('total_liabilities_equity', 0))} | "
                      f"Difference {_rs(res.get('difference', 0))}"),
                text_color="#27ae60" if balanced else "#e74c3c")
        parts = list(res.get("inconsistencies") or []) + \
            list(res.get("notes") or [])
        self.bs_notes.configure(text=" ".join(parts))

    # ── CUSTOMER / SUPPLIER OUTSTANDING (P2 Task 11) ────────────────────
    def _build_outstanding_tab(self, tab, kind):
        """Shared builder for the two receivables/payables report tabs."""
        is_customer = kind == "customer"
        prefix = "co" if is_customer else "sp"
        title = "Customer" if is_customer else "Supplier"
        party_word = "customer" if is_customer else "supplier"
        tab.grid_columnconfigure(0, weight=1)
        tab.grid_rowconfigure(3, weight=1)

        filt = ctk.CTkFrame(tab, fg_color="transparent")
        filt.grid(row=0, column=0, sticky="ew", pady=(8, 4))
        ctk.CTkLabel(filt, text=f"{title}:").grid(row=0, column=0, padx=(4, 2))
        parties = (db.get_all_customers() if is_customer
                   else db.get_all_suppliers())
        party_map = {"All": None}
        labels = ["All"]
        for p in parties:
            label = f"{p.get('name', '')} (#{p.get('id')})"
            labels.append(label)
            party_map[label] = int(p.get("id") or 0)
        setattr(self, f"{prefix}_party_map", party_map)
        var = ctk.StringVar(value="All")
        setattr(self, f"{prefix}_party", var)
        ctk.CTkOptionMenu(filt, values=labels, variable=var, width=200,
                          command=lambda _: self._load_outstanding(kind)).grid(
            row=0, column=1, padx=2)

        ctk.CTkLabel(filt, text="From:").grid(row=0, column=2, padx=(8, 2))
        frm = ctk.CTkEntry(filt, width=105, height=30,
                           placeholder_text="YYYY-MM-DD")
        frm.grid(row=0, column=3, padx=2)
        setattr(self, f"{prefix}_from", frm)
        ctk.CTkLabel(filt, text="To:").grid(row=0, column=4, padx=(8, 2))
        to = ctk.CTkEntry(filt, width=105, height=30,
                          placeholder_text="YYYY-MM-DD")
        to.grid(row=0, column=5, padx=2)
        setattr(self, f"{prefix}_to", to)

        ctk.CTkLabel(filt, text="View:").grid(row=0, column=6, padx=(8, 2))
        view = ctk.StringVar(value="Bill-wise" if is_customer
                             else "Purchase-wise")
        setattr(self, f"{prefix}_view", view)
        ctk.CTkOptionMenu(
            filt, values=(["Bill-wise", "Customer-wise"] if is_customer
                          else ["Purchase-wise", "Supplier-wise"]),
            variable=view, width=135,
            command=lambda _: self._load_outstanding(kind)).grid(
            row=0, column=7, padx=2)

        ctk.CTkLabel(filt, text="Search:").grid(row=1, column=0, padx=(4, 2),
                                                pady=(4, 0))
        search = ctk.CTkEntry(
            filt, width=260, height=30,
            placeholder_text=f"{party_word} / bill / reference")
        search.grid(row=1, column=1, columnspan=3, sticky="w", padx=2,
                    pady=(4, 0))
        setattr(self, f"{prefix}_search", search)
        ctk.CTkButton(filt, text="Load", width=80, height=30,
                      command=lambda: self._load_outstanding(kind)).grid(
            row=1, column=4, padx=(8, 0), pady=(4, 0))
        ctk.CTkLabel(filt, text="Operational documents vs posted AR/AP "
                                "journal. Discrepancies are shown, never forced.",
                     font=ctk.CTkFont(size=10), text_color="gray").grid(
            row=1, column=5, columnspan=3, padx=(12, 0), pady=(4, 0))

        kpi = ctk.CTkFrame(tab, fg_color="transparent")
        kpi.grid(row=1, column=0, sticky="ew", pady=(0, 4))
        kpi.grid_columnconfigure((0, 1, 2, 3), weight=1)
        cards = {}
        for i, (key, label, color) in enumerate([
            ("bill", "Bill Outstanding", "#e67e22"),
            ("advance", "Unallocated Advances", "#8e44ad"),
            ("net", "Net Receivable" if is_customer else "Net Payable",
             "#2ecc71"),
            ("recon", "Reconciliation", "#34495e"),
        ]):
            card = self._kpi_card(kpi, label, color)
            card.grid(row=0, column=i, padx=6, pady=4, sticky="ew")
            cards[key] = card._val
        setattr(self, f"{prefix}_kpi", cards)

        status = ctk.CTkLabel(tab, text="", font=ctk.CTkFont(size=11))
        status.grid(row=2, column=0, sticky="w", padx=8, pady=(0, 2))
        setattr(self, f"{prefix}_status", status)

        container = ctk.CTkFrame(tab)
        container.grid(row=3, column=0, sticky="nsew", pady=4)
        container.grid_columnconfigure(0, weight=1)
        container.grid_rowconfigure(0, weight=1)
        cols = ("Party", "Contact", "Bill / Ref", "Date", "Due",
                "Original", "Paid", "Returned", "Allocated", "Outstanding",
                "Advance", "Journal", "Difference", "Recon")
        widths = [160, 95, 125, 92, 80, 92, 88, 88, 92, 96, 88, 92, 92, 92]
        tree = self._make_tree(container, cols, widths,
                               anchor_cols={"Party", "Bill / Ref"})
        setattr(self, f"{prefix}_tree", tree)

    def _load_customer_outstanding(self):
        self._load_outstanding("customer")

    def _load_supplier_outstanding(self):
        self._load_outstanding("supplier")

    def _load_outstanding(self, kind):
        is_customer = kind == "customer"
        prefix = "co" if is_customer else "sp"
        tree = getattr(self, f"{prefix}_tree", None)
        if tree is None:
            return
        d_from = (getattr(self, f"{prefix}_from").get() or "").strip() or None
        d_to = (getattr(self, f"{prefix}_to").get() or "").strip() or None
        search = (getattr(self, f"{prefix}_search").get() or "").strip()
        label = getattr(self, f"{prefix}_party").get()
        party_id = getattr(self, f"{prefix}_party_map").get(label)
        view_label = getattr(self, f"{prefix}_view").get()
        party_view = view_label in ("Customer-wise", "Supplier-wise")
        if is_customer:
            res = db.get_customer_outstanding(
                customer_id=party_id, date_from=d_from, date_to=d_to,
                search=search, view="party" if party_view else "bill")
            docs = res.get("bills") or []
        else:
            res = db.get_supplier_outstanding(
                supplier_id=party_id, date_from=d_from, date_to=d_to,
                search=search, view="party" if party_view else "bill")
            docs = res.get("purchases") or []
        parties = res.get("parties") or []
        advances = res.get("advances") or []
        kpi = getattr(self, f"{prefix}_kpi")
        status = getattr(self, f"{prefix}_status")
        self._clear_tree(tree)

        if res.get("error"):
            status.configure(text=f"Error: {res['error']}", text_color="#e74c3c")
            for key in ("bill", "advance", "net", "recon"):
                kpi[key].configure(text="—")
            return

        totals = res.get("totals") or {}

        def amount(paise):
            return _rs((paise or 0) / 100.0)

        def recon_text(party):
            return party.get("reconciliation_status", "—")

        if party_view:
            for i, p in enumerate(parties):
                tree.insert(
                    "", "end", tags=("odd",) if i % 2 else (),
                    values=(p.get("party_name", ""), p.get("contact", ""),
                            f"{p.get('documents', 0)} doc(s)", "—", "—",
                            amount(p.get("original_paise")),
                            amount(p.get("paid_at_sale_paise")),
                            amount(p.get("returned_paise")),
                            amount(p.get("allocated_paise")),
                            amount(p.get("bill_outstanding_paise")),
                            amount(p.get("advance_paise")),
                            amount(p.get("journal_paise")),
                            amount(p.get("difference_paise")),
                            recon_text(p)))
        else:
            for i, b in enumerate(docs):
                tree.insert(
                    "", "end", tags=("odd",) if i % 2 else (),
                    values=(b.get("party_name", ""), b.get("phone", ""),
                            b.get("bill_no") or b.get("invoice_ref") or "",
                            str(b.get("bill_date") or
                                b.get("purchase_date") or "")[:10],
                            "—",
                            amount(b.get("original_paise")),
                            amount(b.get("paid_at_sale_paise")),
                            amount(b.get("returned_paise")),
                            amount(b.get("allocated_paise")),
                            amount(b.get("outstanding_paise")),
                            "—",
                            amount(b.get("journal_paise")),
                            amount(b.get("difference_paise")),
                            b.get("reconciliation_status", "—")))
            for p in parties:
                adv = int(p.get("advance_paise") or 0)
                if not adv:
                    continue
                tree.insert(
                    "", "end", tags=("advance",),
                    values=(p.get("party_name", ""), p.get("contact", ""),
                            "ADVANCE (unallocated)", "—", "—", "—", "—", "—",
                            "—", "—", amount(adv), amount(p.get("journal_paise")),
                            amount(p.get("difference_paise")),
                            recon_text(p)))

        kpi["bill"].configure(text=amount(totals.get("bill_outstanding_paise")))
        kpi["advance"].configure(text=amount(totals.get("advance_paise")))
        kpi["net"].configure(text=amount(totals.get("net_outstanding_paise")))
        reconciled = int(totals.get("reconciled_parties") or 0)
        discrepancies = int(totals.get("discrepancy_parties") or 0)
        kpi["recon"].configure(
            text=f"{reconciled} OK / {discrepancies} diff",
            text_color="#27ae60" if discrepancies == 0 else "#e74c3c")
        if not docs and not advances:
            status.configure(
                text=(f"No {kind} outstanding for the selected party, "
                      "date range and search."),
                text_color="#e67e22")
        else:
            issues = res.get("issues") or []
            status.configure(
                text=(f"{len(docs)} document(s) | "
                      f"{len(advances)} unallocated voucher(s) | "
                      f"Operational {amount(totals.get('net_outstanding_paise'))}"
                      f" vs Journal {amount(totals.get('journal_paise'))} | "
                      f"Difference {amount(totals.get('difference_paise'))} | "
                      f"{len(issues)} reconciliation note(s)"),
                text_color=("#27ae60" if discrepancies == 0 else "#e74c3c"))

    def _export_balance_sheet(self):
        from balance_sheet_export import export_monthly_balance_sheet
        m = self._balance_widget.month_var.get()
        y = self._balance_widget.year_var.get()
        path = export_monthly_balance_sheet(m, y)
        messagebox.showinfo("Exported", f"Saved to:\n{path}")


    def _export_all(self):
        try:
            import excel_handler as eh
            full_report_path = eh.export_full_report()
            from balance_sheet_export import export_monthly_balance_sheet
            m = self._balance_widget.month_var.get()
            y = self._balance_widget.year_var.get()
            import settings_manager as cfg
            shop_name = cfg.get("shop_name", APP_NAME)
            balance_path = export_monthly_balance_sheet(m, y, shop_name=shop_name)
            messagebox.showinfo(
                "Exported",
                f"Full report saved to:\n{full_report_path}\n\n"
                f"Monthly balance sheet saved to:\n{balance_path}")
        except Exception as e:
            messagebox.showerror("Export Error", str(e))
