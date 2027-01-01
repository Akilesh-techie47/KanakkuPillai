"""
opening_balance_widget.py — Yuva Inventory System v3.3
Opening balance panel — Cash in Hand, Cash in Bank, Stock, Extra Income.
Live financial dashboard cards: Cash, Bank, Stock, Net Worth, Sales,
Purchases, Expenses, Profit.
"""
import customtkinter as ctk
from tkinter import messagebox
from datetime import datetime
import database as db


def _rs(v):
    try:
        return f"₹{float(v):,.2f}"
    except Exception:
        return "₹0.00"


class OpeningBalanceWidget(ctk.CTkFrame):
    def __init__(self, parent, **kwargs):
        super().__init__(parent, corner_radius=12, **kwargs)
        self.grid_columnconfigure(0, weight=1)
        self._build()
        self.refresh()

    def _build(self):
        now = datetime.now()
        self._month = str(now.month).zfill(2)
        self._year  = str(now.year)

        # ── Header ────────────────────────────────────────────────────────
        ctk.CTkLabel(self, text="🏦  Monthly Financial Overview",
                     font=ctk.CTkFont(size=14, weight="bold")).grid(
            row=0, column=0, sticky="w", padx=14, pady=(12, 6))

        # ── Month / Year selector ────────────────────────────────────────
        sel = ctk.CTkFrame(self, fg_color="transparent")
        sel.grid(row=1, column=0, sticky="ew", padx=14, pady=(0, 8))

        ctk.CTkLabel(sel, text="Month:", font=ctk.CTkFont(size=12)).pack(side="left")
        months = [str(m).zfill(2) for m in range(1, 13)]
        self.month_var = ctk.StringVar(value=self._month)
        ctk.CTkOptionMenu(sel, values=months, variable=self.month_var,
                          width=70, height=30,
                          command=lambda _: self.refresh()).pack(side="left", padx=(6, 12))

        ctk.CTkLabel(sel, text="Year:", font=ctk.CTkFont(size=12)).pack(side="left")
        years = [str(y) for y in range(2023, datetime.now().year + 2)]
        self.year_var = ctk.StringVar(value=self._year)
        ctk.CTkOptionMenu(sel, values=years, variable=self.year_var,
                          width=90, height=30,
                          command=lambda _: self.refresh()).pack(side="left", padx=(6, 16))

        ctk.CTkButton(sel, text="⏩ Carry Forward Last Month", width=200, height=30,
                      fg_color="#8e44ad", hover_color="#7d3c98",
                      command=self._carry_forward).pack(side="left")

        # ── Set opening balance (4 fields) ───────────────────────────────
        set_frame = ctk.CTkFrame(self, corner_radius=10, fg_color="transparent",
                                 border_width=1, border_color="gray40")
        set_frame.grid(row=2, column=0, sticky="ew", padx=14, pady=(0, 10))
        set_frame.grid_columnconfigure((0, 1, 2, 3), weight=1)

        ctk.CTkLabel(set_frame, text="Opening Balance Setup",
                     font=ctk.CTkFont(size=12, weight="bold")).grid(
            row=0, column=0, columnspan=4, sticky="w", padx=10, pady=(8, 4))

        def field(label, col):
            ctk.CTkLabel(set_frame, text=label,
                         font=ctk.CTkFont(size=11)).grid(
                row=1, column=col, padx=8, pady=(2, 0), sticky="w")
            e = ctk.CTkEntry(set_frame, width=130, height=32,
                             placeholder_text="0.00")
            e.grid(row=2, column=col, padx=8, pady=(0, 8), sticky="ew")
            return e

        self.e_cash  = field("Cash in Hand ₹",  0)
        self.e_bank  = field("Cash in Bank ₹",  1)
        self.e_stock = field("Stock in Hand ₹", 2)
        self.e_extra = field("Extra Income ₹",  3)

        btn_row = ctk.CTkFrame(set_frame, fg_color="transparent")
        btn_row.grid(row=3, column=0, columnspan=4, sticky="w", padx=8, pady=(0, 10))
        ctk.CTkButton(btn_row, text="💾 Save Opening Balance", width=180, height=32,
                      fg_color="#27ae60", hover_color="#219a52",
                      command=self._save_balance).pack(side="left")
        self.save_lbl = ctk.CTkLabel(btn_row, text="", font=ctk.CTkFont(size=11))
        self.save_lbl.pack(side="left", padx=10)

        self.lbl_opening_net = ctk.CTkLabel(
            set_frame, text="Opening Net Worth: ₹0.00",
            font=ctk.CTkFont(size=12, weight="bold"), text_color="#3498db")
        self.lbl_opening_net.grid(row=4, column=0, columnspan=4,
                                  sticky="w", padx=10, pady=(0, 8))

        # ── Live KPI cards (row 1) ────────────────────────────────────────
        cards1 = ctk.CTkFrame(self, fg_color="transparent")
        cards1.grid(row=3, column=0, sticky="ew", padx=10, pady=(0, 4))
        cards1.grid_columnconfigure((0, 1, 2, 3), weight=1)

        def card(parent, label, col, color):
            f = ctk.CTkFrame(parent, corner_radius=10,
                             border_width=2, border_color=color)
            f.grid(row=0, column=col, padx=4, pady=2, sticky="ew")
            ctk.CTkLabel(f, text=label, font=ctk.CTkFont(size=10),
                         text_color="gray").pack(padx=8, pady=(6, 1))
            lbl = ctk.CTkLabel(f, text="₹0.00",
                               font=ctk.CTkFont(size=15, weight="bold"),
                               text_color=color)
            lbl.pack(padx=8, pady=(0, 6))
            return lbl

        self.c_cash_sales = card(cards1, "Cash Sales",  0, "#2ecc71")
        self.c_upi_sales  = card(cards1, "UPI Sales",   1, "#9b59b6")
        self.c_extra      = card(cards1, "Extra Income",2, "#16a085")
        self.c_expenses   = card(cards1, "Expenses",    3, "#e74c3c")

        # ── Live KPI cards (row 2) ────────────────────────────────────────
        cards2 = ctk.CTkFrame(self, fg_color="transparent")
        cards2.grid(row=4, column=0, sticky="ew", padx=10, pady=(0, 4))
        cards2.grid_columnconfigure((0, 1, 2, 3), weight=1)

        self.c_purchases = card(cards2, "Purchases",       0, "#d35400")
        self.c_cash_now  = card(cards2, "Cash in Hand",    1, "#3498db")
        self.c_bank_now  = card(cards2, "Cash in Bank",    2, "#2980b9")
        self.c_stock     = card(cards2, "Stock Value",     3, "#f39c12")

        # ── Net worth + profit (big highlighted row) ──────────────────────
        cards3 = ctk.CTkFrame(self, fg_color="transparent")
        cards3.grid(row=5, column=0, sticky="ew", padx=10, pady=(0, 12))
        cards3.grid_columnconfigure((0, 1), weight=1)

        nw_frame = ctk.CTkFrame(cards3, corner_radius=12,
                                border_width=3, border_color="#e67e22")
        nw_frame.grid(row=0, column=0, padx=4, sticky="ew")
        ctk.CTkLabel(nw_frame, text="💎  NET WORTH",
                     font=ctk.CTkFont(size=12, weight="bold"),
                     text_color="gray").pack(padx=10, pady=(10, 2))
        self.c_net_worth = ctk.CTkLabel(
            nw_frame, text="₹0.00",
            font=ctk.CTkFont(size=24, weight="bold"), text_color="#e67e22")
        self.c_net_worth.pack(padx=10, pady=(0, 10))

        pf_frame = ctk.CTkFrame(cards3, corner_radius=12,
                                border_width=3, border_color="#1abc9c")
        pf_frame.grid(row=0, column=1, padx=4, sticky="ew")
        ctk.CTkLabel(pf_frame, text="📈  PROFIT (this month)",
                     font=ctk.CTkFont(size=12, weight="bold"),
                     text_color="gray").pack(padx=10, pady=(10, 2))
        self.c_profit = ctk.CTkLabel(
            pf_frame, text="₹0.00",
            font=ctk.CTkFont(size=24, weight="bold"), text_color="#1abc9c")
        self.c_profit.pack(padx=10, pady=(0, 10))

    # ── REFRESH ───────────────────────────────────────────────────────────
    def refresh(self):
        m = self.month_var.get()
        y = self.year_var.get()

        ob = db.get_opening_balance(m, y)
        self.e_cash.delete(0, "end")
        self.e_bank.delete(0, "end")
        self.e_stock.delete(0, "end")
        self.e_extra.delete(0, "end")
        if ob:
            self.e_cash.insert(0, f"{ob.get('cash_in_hand', 0):.2f}")
            self.e_bank.insert(0, f"{ob.get('bank_balance', 0):.2f}")
            self.e_stock.insert(0, f"{ob.get('stock_value', 0):.2f}")
            self.e_extra.insert(0, f"{ob.get('extra_income', 0):.2f}")
            opening_net = (ob.get('cash_in_hand', 0) + ob.get('bank_balance', 0)
                        + ob.get('stock_value', 0) + ob.get('extra_income', 0))
        else:
            opening_net = 0.0

        self.lbl_opening_net.configure(
            text=f"Opening Net Worth: {_rs(opening_net)}")

        bal = db.get_current_balance(m, y)

        self.c_cash_sales.configure(text=_rs(bal.get("cash_sales", 0)))
        self.c_upi_sales.configure(text=_rs(bal.get("upi_sales", 0)))
        self.c_extra.configure(text=_rs(bal.get("extra_income", 0)))
        self.c_expenses.configure(text=_rs(bal.get("expense_total", 0)))
        self.c_purchases.configure(text=_rs(bal.get("purchase_total", 0)))
        self.c_cash_now.configure(text=_rs(bal.get("cash_balance", 0)))
        self.c_bank_now.configure(text=_rs(bal.get("bank_balance", 0)))
        self.c_stock.configure(text=_rs(bal.get("stock_value", 0)))
        self.c_net_worth.configure(text=_rs(bal.get("net_worth", 0)))

        profit = bal.get("profit", 0)
        self.c_profit.configure(
            text=_rs(profit),
            text_color="#1abc9c" if profit >= 0 else "#e74c3c")

    def _save_balance(self):
        def _f(entry):
            try:
                return float(entry.get().strip() or 0)
            except ValueError:
                return None

        cash  = _f(self.e_cash)
        bank  = _f(self.e_bank)
        stock = _f(self.e_stock)
        extra = _f(self.e_extra)

        if None in (cash, bank, stock, extra):
            self.save_lbl.configure(text="⚠️ Enter valid numbers", text_color="orange")
            self.after(2500, lambda: self.save_lbl.configure(text=""))
            return

        m = self.month_var.get()
        y = self.year_var.get()
        ok = db.set_opening_balance(m, y, cash, bank, stock, extra)
        if ok:
            self.save_lbl.configure(text="✅ Saved", text_color="green")
            self.refresh()
        else:
            self.save_lbl.configure(text="❌ Failed", text_color="red")
        self.after(2500, lambda: self.save_lbl.configure(text=""))

    def _carry_forward(self):
        m = self.month_var.get()
        y = self.year_var.get()
        pm, py = db._prev_month_year(m, y)

        prev_closing = db.get_closing_balance(pm, py)
        msg = (f"Carry forward {pm}/{py} closing balances "
               f"into {m}/{y} opening balance?\n\n"
               f"Cash in Hand : {_rs(prev_closing['cash_balance'])}\n"
               f"Cash in Bank : {_rs(prev_closing['bank_balance'])}\n"
               f"Stock Value  : {_rs(prev_closing['stock_value'])}\n"
               f"Extra Income : ₹0.00 (resets)")
        if not messagebox.askyesno("Carry Forward Balance", msg):
            return

        ok = db.carry_forward_balance(pm, py, m, y)
        if ok:
            messagebox.showinfo("Done", "Opening balance carried forward.")
            self.refresh()
        else:
            messagebox.showerror("Error", "Could not carry forward balance.")
