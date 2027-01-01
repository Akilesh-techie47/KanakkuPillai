"""
suppliers_page.py  —  Yuva Inventory System v3.1
Phase 8 – Supplier Management
CRUD + purchase history per supplier.
"""

import customtkinter as ctk
from tkinter import ttk, messagebox
import database as db
from validators import safe_float
from helpers import status_msg, rupee, require_admin, payment_dialog, session_user


class SuppliersPage(ctk.CTkFrame):
    def __init__(self, parent):
        super().__init__(parent, fg_color="transparent")
        self.selected_id = None
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)
        self._build_header()
        self._build_body()
        self.load_suppliers()

    # ── HEADER ────────────────────────────────────────────────────────────
    def _build_header(self):
        hdr = ctk.CTkFrame(self, fg_color="transparent")
        hdr.grid(row=0, column=0, sticky="ew", padx=20, pady=(16, 0))
        ctk.CTkLabel(hdr, text="🏢  Supplier Management",
                     font=ctk.CTkFont(size=22, weight="bold")).pack(side="left")
        right = ctk.CTkFrame(hdr, fg_color="transparent")
        right.pack(side="right")
        self.search_var = ctk.StringVar()
        self.search_var.trace_add("write", lambda *_: self.load_suppliers())
        ctk.CTkEntry(right, textvariable=self.search_var, width=220, height=32,
                     placeholder_text="🔍 Search name / phone…",
                     corner_radius=8).pack(side="left")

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
        left.grid_rowconfigure(0, weight=1)

        tbl = ctk.CTkFrame(left)
        tbl.grid(row=0, column=0, sticky="nsew", padx=8, pady=(8, 4))
        tbl.grid_columnconfigure(0, weight=1)
        tbl.grid_rowconfigure(0, weight=1)

        cols = ("ID", "Name", "Phone", "Email", "Address", "GST", "Outstanding ₹", "Since")
        self.tree = ttk.Treeview(tbl, columns=cols, show="headings", height=14)
        widths    = [40, 160, 110, 140, 160, 100, 110, 90]
        for col, w in zip(cols, widths):
            self.tree.heading(col, text=col)
            self.tree.column(col, width=w,
                             anchor="w" if col in ("Name","Email","Address") else "center")
        self.tree.tag_configure("odd", background="#f5f7fa")

        vsb = ttk.Scrollbar(tbl, orient="vertical", command=self.tree.yview)
        hsb = ttk.Scrollbar(tbl, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        hsb.grid(row=1, column=0, sticky="ew")
        self.tree.bind("<<TreeviewSelect>>", self._on_select)

        # Form
        form = ctk.CTkFrame(left, corner_radius=10)
        form.grid(row=1, column=0, sticky="ew", padx=8, pady=(4, 8))
        form.grid_columnconfigure(tuple(range(3)), weight=1)

        ctk.CTkLabel(form, text="Add / Edit Supplier",
                     font=ctk.CTkFont(size=13, weight="bold")).grid(
            row=0, column=0, columnspan=3, padx=12, pady=(8, 0), sticky="w")

        def lbl_e(label, row, col, w=150):
            ctk.CTkLabel(form, text=label, font=ctk.CTkFont(size=11)).grid(
                row=row, column=col, padx=(10, 3), pady=(6, 1), sticky="w")
            e = ctk.CTkEntry(form, width=w, height=32, corner_radius=8)
            e.grid(row=row+1, column=col, padx=(10, 3), pady=(0, 6), sticky="ew")
            return e

        self.f_name    = lbl_e("Supplier Name *", 1, 0, 170)
        self.f_phone   = lbl_e("Phone",           1, 1, 130)
        self.f_email   = lbl_e("Email",           1, 2, 150)
        self.f_address = lbl_e("Address",         3, 0, 170)
        self.f_gst     = lbl_e("GST Number",      3, 1, 130)
        self.f_outst   = lbl_e("Opening Payable ₹", 3, 2, 110)

        btn_row = ctk.CTkFrame(form, fg_color="transparent")
        btn_row.grid(row=5, column=0, columnspan=3, padx=10, pady=(0, 8), sticky="w")

        for text, color, hover, cmd in [
            ("➕ Add",    "#27ae60", "#219a52", self._add),
            ("✏️ Update", "#2980b9", "#2471a3", self._update),
            ("🗑️ Delete", "#c0392b", "#a93226", self._delete),
            ("🧹 Clear",  "#7f8c8d", "#6c7a7d", self._clear),
        ]:
            ctk.CTkButton(btn_row, text=text, width=105, height=32,
                          fg_color=color, hover_color=hover,
                          command=cmd).pack(side="left", padx=3)
        ctk.CTkButton(btn_row, text="💸 Pay", width=105, height=32,
                      fg_color="#16a085", hover_color="#138d75",
                      command=self._pay_supplier).pack(side="left", padx=3)

        self.status_lbl = ctk.CTkLabel(btn_row, text="", font=ctk.CTkFont(size=11))
        self.status_lbl.pack(side="left", padx=8)

    def _build_right(self, parent):
        right = ctk.CTkFrame(parent)
        right.grid(row=0, column=1, sticky="nsew", padx=(6, 0))
        right.grid_columnconfigure(0, weight=1)
        right.grid_rowconfigure(1, weight=1)

        ctk.CTkLabel(right, text="📦  Purchase History",
                     font=ctk.CTkFont(size=14, weight="bold")).grid(
            row=0, column=0, sticky="w", padx=12, pady=(10, 4))

        hist_frame = ctk.CTkFrame(right)
        hist_frame.grid(row=1, column=0, sticky="nsew", padx=8, pady=(0, 4))
        hist_frame.grid_columnconfigure(0, weight=1)
        hist_frame.grid_rowconfigure(0, weight=1)

        cols = ("Product", "Qty", "Price ₹", "Amount ₹", "Date")
        self.hist_tree = ttk.Treeview(hist_frame, columns=cols, show="headings", height=16)
        for col, w in zip(cols, [160, 50, 80, 90, 120]):
            self.hist_tree.heading(col, text=col)
            self.hist_tree.column(col, width=w,
                                  anchor="w" if col == "Product" else "center")
        vsb2 = ttk.Scrollbar(hist_frame, orient="vertical", command=self.hist_tree.yview)
        self.hist_tree.configure(yscrollcommand=vsb2.set)
        self.hist_tree.grid(row=0, column=0, sticky="nsew")
        vsb2.grid(row=0, column=1, sticky="ns")

        self.hist_lbl = ctk.CTkLabel(right,
            text="← Select a supplier to see purchase history",
            font=ctk.CTkFont(size=10), text_color="gray")
        self.hist_lbl.grid(row=2, column=0, padx=8, pady=(0, 6), sticky="w")

    # ── DATA ──────────────────────────────────────────────────────────────
    def load_suppliers(self, *_):
        for r in self.tree.get_children():
            self.tree.delete(r)
        rows = db.get_all_suppliers(search=self.search_var.get().strip())
        for i, s in enumerate(rows):
            # Display COMPUTED payable (opening + ledger net).
            payable = db.get_supplier_dues(s["id"])
            tag = "odd" if i % 2 else ""
            self.tree.insert("", "end", iid=str(s["id"]),
                values=(s["id"], s["name"], s.get("phone",""),
                        s.get("email",""), s.get("address",""),
                        s.get("gst_number",""),
                        rupee(payable),
                        s.get("created_at","")[:10]),
                tags=(tag,))

    def _on_select(self, e=None):
        sel = self.tree.selection()
        if not sel:
            return
        self.selected_id = int(sel[0])
        v = self.tree.item(sel[0], "values")
        self._clear(keep_id=True)
        self.f_name.insert(0, v[1])
        self.f_phone.insert(0, v[2])
        self.f_email.insert(0, v[3])
        self.f_address.insert(0, v[4])
        self.f_gst.insert(0, v[5])
        # Load the raw OPENING payable (not the computed tree display).
        row = db.get_supplier_by_id(self.selected_id) or {}
        self.f_outst.insert(0, str(row.get("outstanding", 0)))
        self._load_history(v[1])

    def _load_history(self, supplier_name):
        for r in self.hist_tree.get_children():
            self.hist_tree.delete(r)
        purchases = db.get_all_purchases(search=supplier_name)
        purchases = [p for p in purchases
                     if p.get("supplier_name","").lower() == supplier_name.lower()]
        total = 0.0
        for p in purchases:
            self.hist_tree.insert("", "end", values=(
                p["product_name"], p["quantity"],
                rupee(p["purchase_price"]),
                rupee(p["total_amount"]),
                p.get("purchase_date","")[:10]))
            total += p["total_amount"]
        dues_line = ""
        if self.selected_id:
            opening = (db.get_supplier_by_id(self.selected_id) or {}).get("outstanding", 0) or 0
            current = db.get_supplier_dues(self.selected_id)
            dues_line = (f"  |  Opening: {rupee(opening)}"
                         f"  |  Current Payable: {rupee(current)}")
        self.hist_lbl.configure(
            text=f"{len(purchases)} purchases  |  Total: {rupee(total)}{dues_line}")

    def _pay_supplier(self):
        if not require_admin(self, "record supplier payments", notify=False):
            return self._msg("⛔ ADMIN only.", "orange")
        if not self.selected_id:
            return self._msg("⚠️ Select a supplier first.", "orange")
        data = payment_dialog(self, title="Pay Supplier",
                              action_label="Save Payment")
        if not data:
            return
        user = session_user(self) or {}
        pid, err = db.record_supplier_payment(
            self.selected_id, data["amount"], data["mode"],
            ref=data["ref"], remarks=data["remarks"],
            created_by=user.get("username", ""))
        if err:
            return self._msg(f"❌ {err}", "red")
        self.load_suppliers()
        self.tree.selection_set(str(self.selected_id))
        self._on_select()
        self._msg(f"✅ Payment #{pid} recorded. "
                  f"Payable now {rupee(db.get_supplier_dues(self.selected_id))}.",
                  "green")

    # ── CRUD ──────────────────────────────────────────────────────────────
    def _get_form(self):
        return (self.f_name.get().strip(), self.f_phone.get().strip(),
                self.f_email.get().strip(), self.f_address.get().strip(),
                self.f_gst.get().strip(),
                safe_float(self.f_outst.get(), 0.0))

    def _add(self):
        if not require_admin(self, "add suppliers", notify=False):
            return self._msg("⛔ ADMIN only.", "orange")
        v = self._get_form()
        if not v[0]:
            return self._msg("⚠️ Supplier name is required.", "orange")
        op_user = (session_user(self) or {}).get("username", "")
        db.add_supplier(*v, created_by=op_user)
        self.load_suppliers()
        self._clear()
        self._msg("✅ Supplier added.", "green")

    def _update(self):
        if not require_admin(self, "update suppliers", notify=False):
            return self._msg("⛔ ADMIN only.", "orange")
        if not self.selected_id:
            return self._msg("⚠️ Select a supplier first.", "orange")
        v = self._get_form()
        if not v[0]:
            return self._msg("⚠️ Supplier name is required.", "orange")
        op_user = (session_user(self) or {}).get("username", "")
        db.update_supplier(self.selected_id, *v, created_by=op_user)
        self.load_suppliers()
        self._clear()
        self._msg("✅ Updated.", "green")

    def _delete(self):
        if not require_admin(self, "delete suppliers", notify=False):
            return self._msg("⛔ ADMIN only.", "orange")
        if not self.selected_id:
            return self._msg("⚠️ Select a supplier first.", "orange")
        if messagebox.askyesno("Confirm Delete", "Delete this supplier?"):
            op_user = (session_user(self) or {}).get("username", "")
            db.delete_supplier(self.selected_id, created_by=op_user)
            self.selected_id = None
            self.load_suppliers()
            self._clear()
            self._msg("🗑️ Deleted.", "red")

    def _clear(self, keep_id=False):
        if not keep_id:
            self.selected_id = None
        for e in (self.f_name, self.f_phone, self.f_email,
                  self.f_address, self.f_gst, self.f_outst):
            e.delete(0, "end")

    def _msg(self, text, color="white"):
        status_msg(self.status_lbl, text, color)
