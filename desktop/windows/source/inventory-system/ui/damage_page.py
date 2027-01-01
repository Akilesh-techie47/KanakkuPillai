"""
damage_page.py  —  Yuva Inventory System v3.1
Phase 11 – Damage & Returns
Record damaged/returned items, auto-deduct from stock.
"""

import customtkinter as ctk
from tkinter import ttk, messagebox
import database as db
from validators import safe_float, safe_int
from helpers import status_msg, rupee, require_admin, session_user


DAMAGE_TYPES = ["Damage", "Return", "Expired", "Lost", "Other"]


class DamagePage(ctk.CTkFrame):
    def __init__(self, parent):
        super().__init__(parent, fg_color="transparent")
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)
        self._build_header()
        self._build_body()
        self.load_damage()

    def _build_header(self):
        hdr = ctk.CTkFrame(self, fg_color="transparent")
        hdr.grid(row=0, column=0, sticky="ew", padx=20, pady=(16, 0))
        ctk.CTkLabel(hdr, text="⚠️  Damage & Returns",
                     font=ctk.CTkFont(size=22, weight="bold")).pack(side="left")
        right = ctk.CTkFrame(hdr, fg_color="transparent")
        right.pack(side="right")
        self.search_var = ctk.StringVar()
        self.search_var.trace_add("write", lambda *_: self.load_damage())
        ctk.CTkEntry(right, textvariable=self.search_var, width=200, height=32,
                     placeholder_text="🔍 Search product…",
                     corner_radius=8).pack(side="left")

    def _build_body(self):
        body = ctk.CTkFrame(self, fg_color="transparent")
        body.grid(row=1, column=0, sticky="nsew", padx=20, pady=10)
        body.grid_columnconfigure(0, weight=3)
        body.grid_columnconfigure(1, weight=2)
        body.grid_rowconfigure(0, weight=1)
        self._build_list(body)
        self._build_form(body)

    def _build_list(self, parent):
        left = ctk.CTkFrame(parent)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        left.grid_columnconfigure(0, weight=1)
        left.grid_rowconfigure(0, weight=1)

        tbl = ctk.CTkFrame(left)
        tbl.grid(row=0, column=0, sticky="nsew", padx=8, pady=8)
        tbl.grid_columnconfigure(0, weight=1)
        tbl.grid_rowconfigure(0, weight=1)

        cols = ("ID", "Product", "Qty", "Type", "Reason", "Loss ₹", "Date")
        self.tree = ttk.Treeview(tbl, columns=cols, show="headings", height=20)
        widths    = [40, 200, 50, 80, 200, 90, 130]
        for col, w in zip(cols, widths):
            self.tree.heading(col, text=col)
            self.tree.column(col, width=w,
                             anchor="w" if col in ("Product","Reason") else "center")
        self.tree.tag_configure("odd",  background="#f5f7fa")
        self.tree.tag_configure("loss", foreground="#e74c3c")

        vsb = ttk.Scrollbar(tbl, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")

    def _build_form(self, parent):
        right = ctk.CTkFrame(parent)
        right.grid(row=0, column=1, sticky="nsew", padx=(6, 0))
        right.grid_columnconfigure(0, weight=1)

        # Product search
        ctk.CTkLabel(right, text="🔍  Find Product",
                     font=ctk.CTkFont(size=14, weight="bold")).grid(
            row=0, column=0, sticky="w", padx=12, pady=(10, 4))

        prod_search = ctk.CTkFrame(right, fg_color="transparent")
        prod_search.grid(row=1, column=0, sticky="ew", padx=8, pady=(0, 4))
        prod_search.grid_columnconfigure(0, weight=1)
        self.prod_search_var = ctk.StringVar()
        self.prod_search_var.trace_add("write", lambda *_: self._filter_products())
        ctk.CTkEntry(prod_search, textvariable=self.prod_search_var,
                     height=30, corner_radius=8,
                     placeholder_text="Search product…").grid(
            row=0, column=0, sticky="ew")

        prod_frame = ctk.CTkFrame(right)
        prod_frame.grid(row=2, column=0, sticky="nsew", padx=8, pady=(0, 6))
        prod_frame.grid_columnconfigure(0, weight=1)
        prod_frame.grid_rowconfigure(0, weight=1)
        right.grid_rowconfigure(2, weight=1)

        self.prod_tree = ttk.Treeview(prod_frame, columns=("ID","Name","Stock"),
                                      show="headings", height=8)
        for col, w in zip(("ID","Name","Stock"), [40,180,60]):
            self.prod_tree.heading(col, text=col)
            self.prod_tree.column(col, width=w,
                                  anchor="w" if col == "Name" else "center")
        vsb2 = ttk.Scrollbar(prod_frame, orient="vertical", command=self.prod_tree.yview)
        self.prod_tree.configure(yscrollcommand=vsb2.set)
        self.prod_tree.grid(row=0, column=0, sticky="nsew")
        vsb2.grid(row=0, column=1, sticky="ns")
        self.prod_tree.bind("<<TreeviewSelect>>", self._fill_product)
        self._all_products = []
        self._refresh_prod_list()

        # Add form
        form = ctk.CTkFrame(right, corner_radius=10)
        form.grid(row=3, column=0, sticky="ew", padx=8, pady=(0, 8))
        form.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(form, text="📝  Record Entry",
                     font=ctk.CTkFont(size=13, weight="bold")).grid(
            row=0, column=0, padx=12, pady=(8, 4), sticky="w")

        ctk.CTkLabel(form, text="Product Name", font=ctk.CTkFont(size=11)).grid(
            row=1, column=0, padx=12, pady=(4,1), sticky="w")
        self.f_product = ctk.CTkEntry(form, height=32, corner_radius=8,
                                      placeholder_text="Auto-filled from selection")
        self.f_product.grid(row=2, column=0, padx=12, pady=(0,6), sticky="ew")

        sub = ctk.CTkFrame(form, fg_color="transparent")
        sub.grid(row=3, column=0, padx=12, pady=(0,6), sticky="ew")
        sub.grid_columnconfigure((0,1,2), weight=1)

        def small_lbl_e(label, col, placeholder=""):
            ctk.CTkLabel(sub, text=label, font=ctk.CTkFont(size=11)).grid(
                row=0, column=col, padx=(0,4), sticky="w")
            e = ctk.CTkEntry(sub, height=30, corner_radius=8,
                             placeholder_text=placeholder)
            e.grid(row=1, column=col, padx=(0,4), sticky="ew")
            return e

        self.f_qty  = small_lbl_e("Qty", 0, "1")
        self.f_loss = small_lbl_e("Loss ₹", 1, "0.00")

        ctk.CTkLabel(sub, text="Type", font=ctk.CTkFont(size=11)).grid(
            row=0, column=2, padx=(0,4), sticky="w")
        self.f_type = ctk.CTkOptionMenu(sub, values=DAMAGE_TYPES,
                                        height=30, corner_radius=8)
        self.f_type.grid(row=1, column=2, padx=(0,4), sticky="ew")

        ctk.CTkLabel(form, text="Reason", font=ctk.CTkFont(size=11)).grid(
            row=4, column=0, padx=12, pady=(4,1), sticky="w")
        self.f_reason = ctk.CTkEntry(form, height=32, corner_radius=8,
                                     placeholder_text="Describe the reason…")
        self.f_reason.grid(row=5, column=0, padx=12, pady=(0,6), sticky="ew")

        btn_row = ctk.CTkFrame(form, fg_color="transparent")
        btn_row.grid(row=6, column=0, padx=12, pady=(0,10), sticky="w")
        ctk.CTkButton(btn_row, text="📝 Record", height=34, width=110,
                      fg_color="#c0392b", hover_color="#a93226",
                      command=self._add).pack(side="left", padx=(0,6))
        ctk.CTkButton(btn_row, text="🗑 Delete", height=34, width=100,
                      fg_color="#7f8c8d", hover_color="#6c7a7d",
                      command=self._delete).pack(side="left")

        self.status_lbl = ctk.CTkLabel(form, text="", font=ctk.CTkFont(size=11))
        self.status_lbl.grid(row=7, column=0, padx=12, pady=(0,8))

        # Summary
        summ = ctk.CTkFrame(right, corner_radius=10, border_width=1, border_color="gray40")
        summ.grid(row=4, column=0, sticky="ew", padx=8, pady=(0,8))
        summ.grid_columnconfigure(1, weight=1)

        def sl(label, r, color="white"):
            ctk.CTkLabel(summ, text=label, font=ctk.CTkFont(size=11),
                         text_color="gray").grid(row=r, column=0, sticky="w", padx=12, pady=3)
            lbl = ctk.CTkLabel(summ, text="—",
                               font=ctk.CTkFont(size=13, weight="bold"), text_color=color)
            lbl.grid(row=r, column=1, sticky="e", padx=12, pady=3)
            return lbl

        self.lbl_count = sl("Total Records:", 0, "#f39c12")
        self.lbl_loss  = sl("Total Loss:",    1, "#e74c3c")

    # ── DATA ──────────────────────────────────────────────────────────────
    def load_damage(self, *_):
        for r in self.tree.get_children():
            self.tree.delete(r)
        rows = db.get_all_damage(search=self.search_var.get().strip())
        for i, r in enumerate(rows):
            loss = r.get("loss_amount", 0)
            tag  = "loss" if loss > 0 else ("odd" if i % 2 else "")
            self.tree.insert("", "end", iid=str(r["id"]),
                values=(r["id"], r["product_name"], r["quantity"],
                        r.get("dtype", r.get("type","Damage")),
                        r.get("reason",""),
                        rupee(loss), r.get("date","")[:16]),
                tags=(tag,))
        s = db.get_damage_summary()
        self.lbl_count.configure(text=str(s.get("total",0)))
        self.lbl_loss.configure(text=rupee(s.get("total_loss",0)))

    def _refresh_prod_list(self, search=""):
        for r in self.prod_tree.get_children():
            self.prod_tree.delete(r)
        self._all_products = db.get_all_products(search=search)
        for p in self._all_products:
            self.prod_tree.insert("", "end", iid=str(p["id"]),
                values=(p["id"], p["name"], p["quantity"]))

    def _filter_products(self):
        self._refresh_prod_list(search=self.prod_search_var.get().strip())

    def _fill_product(self, e=None):
        sel = self.prod_tree.selection()
        if not sel:
            return
        v = self.prod_tree.item(sel[0], "values")
        self.f_product.delete(0, "end")
        self.f_product.insert(0, v[1])

    # ── CRUD ──────────────────────────────────────────────────────────────
    def _add(self):
        if not require_admin(self, "record damage", notify=False):
            return self._msg("⛔ ADMIN only.", "orange")
        product_name = self.f_product.get().strip()
        qty          = safe_int(self.f_qty.get(), 1)
        loss         = safe_float(self.f_loss.get(), 0.0)
        dtype        = self.f_type.get()
        reason       = self.f_reason.get().strip()

        if not product_name:
            return self._msg("⚠️ Product name required.", "orange")
        if qty <= 0:
            return self._msg("⚠️ Qty must be > 0.", "orange")

        prod = db.get_product_by_name(product_name)
        pid  = prod["id"] if prod else 0
        if pid and prod["quantity"] < qty:
            return self._msg(f"⚠️ Only {prod['quantity']} in stock.", "red")

        op_user = (session_user(self) or {}).get("username", "")
        db.add_damage(pid, product_name, qty, reason, loss, dtype,
                      created_by=op_user)
        for e in (self.f_product, self.f_qty, self.f_loss, self.f_reason):
            e.delete(0, "end")
        self.load_damage()
        self._refresh_prod_list()
        self._msg("✅ Recorded.", "green")

    def _delete(self):
        if not require_admin(self, "delete damage records", notify=False):
            return self._msg("⛔ ADMIN only.", "orange")
        sel = self.tree.selection()
        if not sel:
            return self._msg("⚠️ Select a record to delete.", "orange")
        if messagebox.askyesno("Confirm", "Delete this damage record?"):
            db.delete_damage(int(sel[0]))
            self.load_damage()
            self._msg("🗑️ Deleted.", "red")

    def _msg(self, text, color="white"):
        status_msg(self.status_lbl, text, color)
