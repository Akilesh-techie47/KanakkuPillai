"""
stock_adjust_page.py  —  Yuva Inventory System v3.3
Dedicated stock adjustment journal: every manual stock change captures
product, previous/new quantity, reason, operator, timestamp and reference.
Read-only history viewer included. ADMIN only ( Write paths re-verify role).
"""

import customtkinter as ctk
from tkinter import ttk, messagebox
import database as db
from helpers import require_admin, session_user
from theme import style_treeview


class StockAdjustPage(ctk.CTkFrame):
    def __init__(self, parent):
        super().__init__(parent, fg_color="transparent")
        self.selected = None  # (source_table, source_id)
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)
        self._build_header()
        self._build_body()
        self.load_items()
        self.load_history()

    # ── HEADER ────────────────────────────────────────────────────────────
    def _build_header(self):
        hdr = ctk.CTkFrame(self, fg_color="transparent")
        hdr.grid(row=0, column=0, sticky="ew", padx=20, pady=(16, 0))
        ctk.CTkLabel(hdr, text="⚖️  Stock Adjustment Journal",
                     font=ctk.CTkFont(size=22, weight="bold")).pack(side="left")

        right = ctk.CTkFrame(hdr, fg_color="transparent")
        right.pack(side="right")
        self.search_var = ctk.StringVar()
        self.search_var.trace_add("write", lambda *_: self.load_items())
        ctk.CTkEntry(right, textvariable=self.search_var, width=220, height=32,
                     placeholder_text="🔍 Search product / glass…",
                     corner_radius=8).pack(side="left", padx=(0, 8))
        ctk.CTkButton(right, text="⟳ Refresh", width=90, height=32,
                      command=self._refresh_all).pack(side="left")

    # ── BODY ──────────────────────────────────────────────────────────────
    def _build_body(self):
        body = ctk.CTkFrame(self, fg_color="transparent")
        body.grid(row=1, column=0, sticky="nsew", padx=20, pady=10)
        body.grid_columnconfigure(0, weight=3)
        body.grid_columnconfigure(1, weight=2)
        body.grid_rowconfigure(0, weight=1)
        self._build_left(body)
        self._build_right(body)

    def _build_left(self, parent):
        left = ctk.CTkFrame(parent)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        left.grid_columnconfigure(0, weight=1)
        left.grid_rowconfigure(1, weight=1)

        ctk.CTkLabel(left, text="📦  Items",
                     font=ctk.CTkFont(size=14, weight="bold")).grid(
            row=0, column=0, sticky="w", padx=12, pady=(10, 4))

        tbl = ctk.CTkFrame(left)
        tbl.grid(row=1, column=0, sticky="nsew", padx=8, pady=(0, 8))
        tbl.grid_columnconfigure(0, weight=1)
        tbl.grid_rowconfigure(0, weight=1)

        cols = ("Type", "Item", "Stock")
        self.item_tree = ttk.Treeview(tbl, columns=cols, show="headings",
                                      height=22)
        for col, w in zip(cols, [110, 260, 70]):
            self.item_tree.heading(col, text=col)
            self.item_tree.column(col, width=w,
                                  anchor="w" if col == "Item" else "center")
        style_treeview(self.item_tree)
        vsb = ttk.Scrollbar(tbl, orient="vertical",
                            command=self.item_tree.yview)
        self.item_tree.configure(yscrollcommand=vsb.set)
        self.item_tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        self.item_tree.bind("<<TreeviewSelect>>", self._on_item_select)

    def _build_right(self, parent):
        right = ctk.CTkFrame(parent)
        right.grid(row=0, column=1, sticky="nsew", padx=(6, 0))
        right.grid_columnconfigure(0, weight=1)
        right.grid_rowconfigure(2, weight=1)

        # Adjustment form
        ctk.CTkLabel(right, text="✏️  New Adjustment",
                     font=ctk.CTkFont(size=14, weight="bold")).grid(
            row=0, column=0, sticky="w", padx=12, pady=(10, 4))
        form = ctk.CTkFrame(right, corner_radius=10)
        form.grid(row=1, column=0, sticky="ew", padx=8, pady=(0, 8))
        form.grid_columnconfigure(1, weight=1)

        self.cur_lbl = ctk.CTkLabel(form, text="Select an item…",
                                    font=ctk.CTkFont(size=12))
        self.cur_lbl.grid(row=0, column=0, columnspan=2, sticky="w",
                          padx=12, pady=(8, 2))

        ctk.CTkLabel(form, text="Mode:").grid(
            row=1, column=0, sticky="w", padx=12, pady=4)
        self.mode_var = ctk.StringVar(value="Add")
        ctk.CTkOptionMenu(form, values=["Add", "Remove", "Set to"],
                          variable=self.mode_var, width=130,
                          command=lambda _: self._preview()).grid(
            row=1, column=1, sticky="w", padx=(0, 12), pady=4)

        ctk.CTkLabel(form, text="Qty:").grid(
            row=2, column=0, sticky="w", padx=12, pady=4)
        self.qty_entry = ctk.CTkEntry(form, width=130, height=32,
                                      corner_radius=8)
        self.qty_entry.grid(row=2, column=1, sticky="w",
                            padx=(0, 12), pady=4)
        self.qty_entry.bind("<KeyRelease>", lambda _: self._preview())

        ctk.CTkLabel(form, text="Reason:").grid(
            row=3, column=0, sticky="w", padx=12, pady=4)
        self.reason_var = ctk.StringVar(value="Correction")
        ctk.CTkOptionMenu(form, values=list(db.ADJUST_REASONS),
                          variable=self.reason_var, width=160).grid(
            row=3, column=1, sticky="w", padx=(0, 12), pady=4)

        ctk.CTkLabel(form, text="Ref:").grid(
            row=4, column=0, sticky="w", padx=12, pady=4)
        self.ref_entry = ctk.CTkEntry(form, width=160, height=32,
                                      corner_radius=8,
                                      placeholder_text="optional note")
        self.ref_entry.grid(row=4, column=1, sticky="w",
                            padx=(0, 12), pady=4)

        self.preview_lbl = ctk.CTkLabel(form, text="", font=ctk.CTkFont(
            size=12, weight="bold"))
        self.preview_lbl.grid(row=5, column=0, columnspan=2, sticky="w",
                              padx=12, pady=(2, 0))

        ctk.CTkButton(form, text="✅ Apply Adjustment", height=34,
                      fg_color="#27ae60", hover_color="#219a52",
                      command=self._apply).grid(
            row=6, column=0, columnspan=2, padx=12, pady=(6, 10), sticky="ew")
        self.status_lbl = ctk.CTkLabel(form, text="",
                                       font=ctk.CTkFont(size=11))
        self.status_lbl.grid(row=7, column=0, columnspan=2, sticky="w",
                             padx=12, pady=(0, 8))

        # History viewer
        ctk.CTkLabel(right, text="📜  Movement History",
                     font=ctk.CTkFont(size=14, weight="bold")).grid(
            row=2, column=0, sticky="w", padx=12, pady=(6, 4))
        hist = ctk.CTkFrame(right)
        hist.grid(row=3, column=0, sticky="nsew", padx=8, pady=(0, 8))
        hist.grid_columnconfigure(0, weight=1)
        hist.grid_rowconfigure(1, weight=1)

        top = ctk.CTkFrame(hist, fg_color="transparent")
        top.grid(row=0, column=0, sticky="ew", padx=4, pady=(4, 0))
        self.hsearch_var = ctk.StringVar()
        self.hsearch_var.trace_add("write", lambda *_: self.load_history())
        ctk.CTkEntry(top, textvariable=self.hsearch_var, height=30,
                     placeholder_text="Filter reason / item…",
                     corner_radius=8).pack(side="left", fill="x",
                                           expand=True, padx=(0, 6))

        hcols = ("Date", "Item", "Change", "Before", "Balance", "Reason",
                 "By", "Ref")
        self.hist_tree = ttk.Treeview(hist, columns=hcols, show="headings",
                                      height=12)
        for col, w in zip(hcols, [125, 160, 55, 55, 55, 160, 70, 120]):
            self.hist_tree.heading(col, text=col)
            self.hist_tree.column(
                col, width=w,
                anchor="w" if col in ("Item", "Reason", "Ref", "By")
                else "center")
        style_treeview(self.hist_tree)
        vsb2 = ttk.Scrollbar(hist, orient="vertical",
                             command=self.hist_tree.yview)
        hsb2 = ttk.Scrollbar(hist, orient="horizontal",
                             command=self.hist_tree.xview)
        self.hist_tree.configure(yscrollcommand=vsb2.set,
                                 xscrollcommand=hsb2.set)
        self.hist_tree.grid(row=1, column=0, sticky="nsew")
        vsb2.grid(row=1, column=1, sticky="ns")
        hsb2.grid(row=2, column=0, sticky="ew")

    # ── DATA ──────────────────────────────────────────────────────────────
    def load_items(self, *_):
        for r in self.item_tree.get_children():
            self.item_tree.delete(r)
        q = self.search_var.get().strip()
        try:
            products = db.get_all_products(search=q)
        except Exception:
            products = []
        try:
            glasses = db.get_all_glass(search=q)
        except Exception:
            glasses = []
        for p in products:
            self.item_tree.insert(
                "", "end", iid=f"products:{p['id']}",
                values=("Product", p["name"][:32],
                        p.get("quantity", 0)))
        for g in glasses:
            self.item_tree.insert(
                "", "end", iid=f"tempered_glass:{g['id']}",
                values=("Glass",
                        f"{g['glass_name'][:28]} ({g.get('glass_number','')})",
                        g.get("quantity", 0)))

    def _current_qty(self):
        if not self.selected:
            return None
        table, sid = self.selected
        if table == "products":
            row = db.get_product_by_id(sid)
            return int((row or {}).get("quantity", 0) or 0) if row else None
        row = db.get_glass_by_id(sid)
        return int((row or {}).get("quantity", 0) or 0) if row else None

    def _on_item_select(self, e=None):
        sel = self.item_tree.selection()
        if not sel:
            return
        table, sid = sel[0].split(":", 1)
        self.selected = (table, int(sid))
        qty = self._current_qty()
        vals = self.item_tree.item(sel[0], "values")
        self.cur_lbl.configure(
            text=f"{vals[1]}  •  current stock: {qty}")
        self._preview()
        self.load_history()

    def _preview(self):
        qty = self._current_qty()
        if qty is None:
            self.preview_lbl.configure(text="")
            return
        try:
            amount = int((self.qty_entry.get() or "0").strip())
        except ValueError:
            self.preview_lbl.configure(text="")
            return
        mode = self.mode_var.get()
        new = qty + amount if mode == "Add" else (
            qty - amount if mode == "Remove" else amount)
        color = "#e74c3c" if new < 0 else "#2ecc71"
        self.preview_lbl.configure(text=f"{qty}  →  {new}",
                                   text_color=color)

    def _refresh_all(self):
        self.load_items()
        self.load_history()

    def load_history(self, *_):
        for r in self.hist_tree.get_children():
            self.hist_tree.delete(r)
        if self.selected:
            table, sid = self.selected
            rows = db.get_stock_history(
                source_table=table, source_id=sid,
                search=self.hsearch_var.get().strip(), limit=100)
        else:
            rows = db.get_stock_history(
                search=self.hsearch_var.get().strip(), limit=100)
        for r in rows:
            chg = int(r.get("change_qty", 0) or 0)
            bal = int(r.get("balance_after", 0) or 0)
            before = r.get("balance_before")
            if before is None:
                before = bal - chg
            self.hist_tree.insert("", "end", values=(
                (r.get("created_at", "") or "")[:16],
                (r.get("product_name", "") or "")[:24],
                f"{chg:+d}",
                before,
                bal,
                (r.get("reason", "") or "")[:26],
                r.get("created_by", "") or "",
                (r.get("reference", "") or "")[:24]))

    def _apply(self):
        if not require_admin(self, "adjust stock", notify=False):
            return self._msg("⛔ ADMIN only.", "red")
        if not self.selected:
            return self._msg("⚠️ Select an item first.", "orange")
        table, sid = self.selected
        try:
            amount = int((self.qty_entry.get() or "").strip())
        except ValueError:
            return self._msg("⚠️ Enter a whole quantity.", "orange")
        if amount <= 0:
            return self._msg("⚠️ Quantity must be greater than zero.", "orange")
        mode = self.mode_var.get()
        if mode == "Set to":
            cur = self._current_qty()
            if cur is None:
                return self._msg("⚠️ Select an item first.", "orange")
            delta = amount - cur
        elif mode == "Remove":
            delta = -amount
        else:
            delta = amount
        user = session_user(self) or {}
        reference = self.ref_entry.get().strip()
        new_bal, err = db.adjust_stock(
            table, sid, delta, self.reason_var.get(),
            ref_type="adjustment", ref_id=0,
            created_by=user.get("username", ""),
            reference=reference)
        if err:
            return self._msg(f"❌ {err}", "red")
        self.qty_entry.delete(0, "end")
        self.ref_entry.delete(0, "end")
        self._refresh_all()
        self._on_item_select()
        self._msg(f"✅ Adjusted. New stock: {new_bal}.", "green")

    # ── STATUS ────────────────────────────────────────────────────────────
    def _msg(self, text, color="white"):
        self.status_lbl.configure(text=text, text_color=color)
        self.after(3500, lambda: self.status_lbl.configure(text=""))
