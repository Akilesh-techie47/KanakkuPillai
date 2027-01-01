"""
customers_page.py  —  Yuva Inventory System v3.1
Phase 7 – Customer Management
CRUD + bill history + due amount tracking.
"""

import customtkinter as ctk
from tkinter import ttk, messagebox
import database as db
from validators import safe_float
from helpers import status_msg, rupee, require_admin, payment_dialog, session_user


class CustomersPage(ctk.CTkFrame):
    def __init__(self, parent):
        super().__init__(parent, fg_color="transparent")
        self.selected_id = None
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)
        self._build_header()
        self._build_body()
        self.load_customers()

    def _build_header(self):
        hdr = ctk.CTkFrame(self, fg_color="transparent")
        hdr.grid(row=0, column=0, sticky="ew", padx=20, pady=(16, 0))
        ctk.CTkLabel(hdr, text="👤  Customer Management",
                     font=ctk.CTkFont(size=22, weight="bold")).pack(side="left")
        right = ctk.CTkFrame(hdr, fg_color="transparent")
        right.pack(side="right")
        self.search_var = ctk.StringVar()
        self.search_var.trace_add("write", lambda *_: self.load_customers())
        ctk.CTkEntry(right, textvariable=self.search_var, width=220, height=32,
                     placeholder_text="🔍 Search name / phone…",
                     corner_radius=8).pack(side="left")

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

        cols = ("ID", "Name", "Phone", "Email", "Address", "Due ₹", "Since")
        self.tree = ttk.Treeview(tbl, columns=cols, show="headings", height=14)
        widths    = [40, 160, 110, 150, 160, 90, 90]
        for col, w in zip(cols, widths):
            self.tree.heading(col, text=col)
            self.tree.column(col, width=w,
                             anchor="w" if col in ("Name","Email","Address") else "center")
        self.tree.tag_configure("odd",  background="#f5f7fa")
        self.tree.tag_configure("due",  foreground="#e74c3c")

        vsb = ttk.Scrollbar(tbl, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        self.tree.bind("<<TreeviewSelect>>", self._on_select)

        # Form
        form = ctk.CTkFrame(left, corner_radius=10)
        form.grid(row=1, column=0, sticky="ew", padx=8, pady=(4, 8))
        form.grid_columnconfigure((0, 1, 2), weight=1)

        ctk.CTkLabel(form, text="Add / Edit Customer",
                     font=ctk.CTkFont(size=13, weight="bold")).grid(
            row=0, column=0, columnspan=3, padx=12, pady=(8, 0), sticky="w")

        def lbl_e(label, row, col, w=150):
            ctk.CTkLabel(form, text=label, font=ctk.CTkFont(size=11)).grid(
                row=row, column=col, padx=(10,3), pady=(6,1), sticky="w")
            e = ctk.CTkEntry(form, width=w, height=32, corner_radius=8)
            e.grid(row=row+1, column=col, padx=(10,3), pady=(0,6), sticky="ew")
            return e

        self.f_name    = lbl_e("Customer Name *", 1, 0, 170)
        self.f_phone   = lbl_e("Phone",           1, 1, 130)
        self.f_email   = lbl_e("Email",           1, 2, 150)
        self.f_address = lbl_e("Address",         3, 0, 170)
        self.f_due     = lbl_e("Opening Due ₹", 3, 1, 120)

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
        ctk.CTkButton(btn_row, text="💰 Receive", width=105, height=32,
                      fg_color="#16a085", hover_color="#138d75",
                      command=self._receive_payment).pack(side="left", padx=3)

        self.status_lbl = ctk.CTkLabel(btn_row, text="", font=ctk.CTkFont(size=11))
        self.status_lbl.pack(side="left", padx=8)

    def _build_right(self, parent):
        right = ctk.CTkFrame(parent)
        right.grid(row=0, column=1, sticky="nsew", padx=(6, 0))
        right.grid_columnconfigure(0, weight=1)
        right.grid_rowconfigure(1, weight=1)

        ctk.CTkLabel(right, text="🧾  Customer History (360°)",
                     font=ctk.CTkFont(size=14, weight="bold")).grid(
            row=0, column=0, sticky="w", padx=12, pady=(10, 4))

        hist_frame = ctk.CTkFrame(right)
        hist_frame.grid(row=1, column=0, sticky="nsew", padx=8, pady=(0, 4))
        hist_frame.grid_columnconfigure(0, weight=1)
        hist_frame.grid_rowconfigure(0, weight=1)

        cols = ("Date", "Type", "Ref", "Amount ₹")
        self.bill_tree = ttk.Treeview(hist_frame, columns=cols, show="headings", height=16)
        for col, w in zip(cols, [110, 130, 90, 100]):
            self.bill_tree.heading(col, text=col)
            self.bill_tree.column(col, width=w,
                                  anchor="w" if col == "Type" else "center")
        vsb2 = ttk.Scrollbar(hist_frame, orient="vertical", command=self.bill_tree.yview)
        self.bill_tree.configure(yscrollcommand=vsb2.set)
        self.bill_tree.grid(row=0, column=0, sticky="nsew")
        vsb2.grid(row=0, column=1, sticky="ns")

        self.bill_lbl = ctk.CTkLabel(right,
            text="← Select a customer to see full history",
            font=ctk.CTkFont(size=10), text_color="gray")
        self.bill_lbl.grid(row=2, column=0, padx=8, pady=(0, 6), sticky="w")

    # ── DATA ──────────────────────────────────────────────────────────────
    def load_customers(self, *_):
        for r in self.tree.get_children():
            self.tree.delete(r)
        rows = db.get_all_customers(search=self.search_var.get().strip())
        for i, c in enumerate(rows):
            # Display COMPUTED dues (opening + ledger net), not the raw
            # manual field, so receipts are reflected immediately.
            due = db.get_customer_dues(c["id"])
            tag = "due" if due > 0 else ("odd" if i % 2 else "")
            self.tree.insert("", "end", iid=str(c["id"]),
                values=(c["id"], c["name"], c.get("phone",""),
                        c.get("email",""), c.get("address",""),
                        rupee(due), c.get("created_at","")[:10]),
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
        # Load the raw OPENING due (not the computed tree display) so that
        # saving the form never writes computed dues back as opening.
        row = db.get_customer_by_id(self.selected_id) or {}
        self.f_due.insert(0, str(row.get("due_amount", 0)))
        self._load_bills(v[1])

    def _load_bills(self, customer_name):
        for r in self.bill_tree.get_children():
            self.bill_tree.delete(r)
        if not self.selected_id:
            return
        hist = db.get_customer_history(self.selected_id)
        for r in hist["records"]:
            tag = "cancel" if r.get("cancelled") else ""
            amt = r["amount"]
            self.bill_tree.insert("", "end", values=(
                r["date"], r["kind"], r["ref"],
                f"₹{amt:,.2f}" if amt >= 0 else f"-₹{abs(amt):,.2f}"),
                tags=(tag,) if tag else ())
        self.bill_tree.tag_configure("cancel", foreground="gray")
        s = hist["summary"]
        self.bill_lbl.configure(
            text=f"{len(hist['records'])} records  |  Billed: {rupee(s['sales'])}"
                 f"  |  Services: {rupee(s['services'])}"
                 f"  |  Received: {rupee(s['received'])}"
                 f"  |  Due: {rupee(s['due'])}")

    def _receive_payment(self):
        if not require_admin(self, "record customer payments", notify=False):
            return self._msg("⛔ ADMIN only.", "orange")
        if not self.selected_id:
            return self._msg("⚠️ Select a customer first.", "orange")
        data = payment_dialog(self, title="Receive Payment",
                              action_label="Save Receipt")
        if not data:
            return
        user = session_user(self) or {}
        rid, err = db.record_customer_receipt(
            self.selected_id, data["amount"], data["mode"],
            ref=data["ref"], remarks=data["remarks"],
            created_by=user.get("username", ""))
        if err:
            return self._msg(f"❌ {err}", "red")
        self.load_customers()
        self.tree.selection_set(str(self.selected_id))
        self._on_select()
        self._msg(f"✅ Receipt #{rid} recorded. "
                  f"Due now {rupee(db.get_customer_dues(self.selected_id))}.",
                  "green")

    # ── CRUD ──────────────────────────────────────────────────────────────
    def _get_form(self):
        return (self.f_name.get().strip(), self.f_phone.get().strip(),
                self.f_email.get().strip(), self.f_address.get().strip(),
                safe_float(self.f_due.get(), 0.0))

    def _add(self):
        if not require_admin(self, "add customers", notify=False):
            return self._msg("⛔ ADMIN only.", "orange")
        v = self._get_form()
        if not v[0]:
            return self._msg("⚠️ Customer name is required.", "orange")
        op_user = (session_user(self) or {}).get("username", "")
        db.add_customer(*v, created_by=op_user)
        self.load_customers()
        self._clear()
        self._msg("✅ Customer added.", "green")

    def _update(self):
        if not require_admin(self, "update customers", notify=False):
            return self._msg("⛔ ADMIN only.", "orange")
        if not self.selected_id:
            return self._msg("⚠️ Select a customer first.", "orange")
        v = self._get_form()
        if not v[0]:
            return self._msg("⚠️ Customer name is required.", "orange")
        op_user = (session_user(self) or {}).get("username", "")
        db.update_customer(self.selected_id, *v, created_by=op_user)
        self.load_customers()
        self._clear()
        self._msg("✅ Updated.", "green")

    def _delete(self):
        if not require_admin(self, "delete customers", notify=False):
            return self._msg("⛔ ADMIN only.", "orange")
        if not self.selected_id:
            return self._msg("⚠️ Select a customer first.", "orange")
        if messagebox.askyesno("Confirm Delete", "Delete this customer?"):
            op_user = (session_user(self) or {}).get("username", "")
            db.delete_customer(self.selected_id, created_by=op_user)
            self.selected_id = None
            self.load_customers()
            self._clear()
            self._msg("🗑️ Deleted.", "red")

    def _clear(self, keep_id=False):
        if not keep_id:
            self.selected_id = None
        for e in (self.f_name, self.f_phone, self.f_email, self.f_address, self.f_due):
            e.delete(0, "end")

    def _msg(self, text, color="white"):
        status_msg(self.status_lbl, text, color)
