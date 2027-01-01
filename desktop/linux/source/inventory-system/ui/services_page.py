"""
services_page.py  —  Yuva Inventory System v3.1
Phase 6 – Mobile Repair Services
Track repairs: status, amount, advance, remarks.
"""

import customtkinter as ctk
from tkinter import ttk, messagebox
import database as db
from constants import SERVICE_STATUSES
from validators import validate_service, safe_float
from helpers import status_msg, rupee, require_admin, session_user


class ServicesPage(ctk.CTkFrame):
    def __init__(self, parent):
        super().__init__(parent, fg_color="transparent")
        self.selected_id = None
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)
        self._build_header()
        self._build_body()
        self.load_services()

    # ── HEADER ────────────────────────────────────────────────────────────
    def _build_header(self):
        hdr = ctk.CTkFrame(self, fg_color="transparent")
        hdr.grid(row=0, column=0, sticky="ew", padx=20, pady=(16, 0))
        ctk.CTkLabel(hdr, text="🔧  Service Management",
                     font=ctk.CTkFont(size=22, weight="bold")).pack(side="left")

        right = ctk.CTkFrame(hdr, fg_color="transparent")
        right.pack(side="right")

        self.search_var = ctk.StringVar()
        self.search_var.trace_add("write", lambda *_: self.load_services())
        ctk.CTkEntry(right, textvariable=self.search_var, width=200, height=32,
                     placeholder_text="🔍 Search customer / device…",
                     corner_radius=8).pack(side="left", padx=(0, 8))

        self.status_filter = ctk.StringVar(value="All")
        ctk.CTkOptionMenu(right, values=["All"] + SERVICE_STATUSES,
                          variable=self.status_filter, width=130, height=32,
                          command=lambda _: self.load_services()).pack(side="left")

    # ── BODY ──────────────────────────────────────────────────────────────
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
        tbl.grid(row=0, column=0, sticky="nsew", padx=8, pady=(8, 4))
        tbl.grid_columnconfigure(0, weight=1)
        tbl.grid_rowconfigure(0, weight=1)

        cols = ("ID", "Customer", "Phone", "Device", "Issue", "Status", "Amount ₹", "Balance ₹", "Date")
        self.tree = ttk.Treeview(tbl, columns=cols, show="headings", height=16)
        widths    = [40, 140, 100, 120, 160, 90, 90, 90, 130]
        for col, w in zip(cols, widths):
            self.tree.heading(col, text=col)
            self.tree.column(col, width=w,
                             anchor="w" if col in ("Customer","Device","Issue") else "center")

        self.tree.tag_configure("pending",     foreground="#e67e22")
        self.tree.tag_configure("in_progress", foreground="#3498db")
        self.tree.tag_configure("completed",   foreground="#27ae60")
        self.tree.tag_configure("odd",         background="#f5f7fa")

        vsb = ttk.Scrollbar(tbl, orient="vertical", command=self.tree.yview)
        hsb = ttk.Scrollbar(tbl, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        hsb.grid(row=1, column=0, sticky="ew")
        self.tree.bind("<<TreeviewSelect>>", self._on_select)

        # Summary strip
        summ = ctk.CTkFrame(left, corner_radius=8)
        summ.grid(row=1, column=0, sticky="ew", padx=8, pady=(4, 8))
        summ.grid_columnconfigure((0, 1, 2, 3), weight=1)

        self.lbl_total    = self._summ_card(summ, "Total",       "—", "#9b59b6", 0)
        self.lbl_pending  = self._summ_card(summ, "Pending",     "—", "#e67e22", 1)
        self.lbl_progress = self._summ_card(summ, "In Progress", "—", "#3498db", 2)
        self.lbl_done     = self._summ_card(summ, "Completed",   "—", "#27ae60", 3)

    def _summ_card(self, parent, label, value, color, col):
        f = ctk.CTkFrame(parent, fg_color="transparent")
        f.grid(row=0, column=col, padx=6, pady=6, sticky="ew")
        ctk.CTkLabel(f, text=label, font=ctk.CTkFont(size=10),
                     text_color="gray").pack()
        lbl = ctk.CTkLabel(f, text=value,
                           font=ctk.CTkFont(size=18, weight="bold"),
                           text_color=color)
        lbl.pack()
        return lbl

    def _build_form(self, parent):
        right = ctk.CTkFrame(parent)
        right.grid(row=0, column=1, sticky="nsew", padx=(6, 0))
        right.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(right, text="📝  Add / Edit Service",
                     font=ctk.CTkFont(size=14, weight="bold")).grid(
            row=0, column=0, sticky="w", padx=12, pady=(10, 6))

        form = ctk.CTkFrame(right, fg_color="transparent")
        form.grid(row=1, column=0, sticky="ew", padx=8)
        form.grid_columnconfigure(0, weight=1)

        def lbl_e(label, r, placeholder=""):
            ctk.CTkLabel(form, text=label, font=ctk.CTkFont(size=11)).grid(
                row=r, column=0, sticky="w", padx=4, pady=(6, 1))
            e = ctk.CTkEntry(form, height=32, corner_radius=8,
                             placeholder_text=placeholder)
            e.grid(row=r+1, column=0, sticky="ew", padx=4, pady=(0, 2))
            return e

        self.f_customer = lbl_e("Customer Name *",     0, "e.g. Ravi Kumar")
        self.f_phone    = lbl_e("Phone Number",        2, "e.g. 9876543210")
        self.f_device   = lbl_e("Device",              4, "e.g. Samsung A52")
        self.f_issue    = lbl_e("Issue / Work Done",   6, "e.g. Screen replacement")

        ctk.CTkLabel(form, text="Status", font=ctk.CTkFont(size=11)).grid(
            row=8, column=0, sticky="w", padx=4, pady=(6, 1))
        self.f_status = ctk.CTkOptionMenu(form, values=SERVICE_STATUSES, height=32)
        self.f_status.grid(row=9, column=0, sticky="ew", padx=4, pady=(0, 2))

        two = ctk.CTkFrame(form, fg_color="transparent")
        two.grid(row=10, column=0, sticky="ew", padx=4, pady=(6, 2))
        two.grid_columnconfigure((0, 1), weight=1)

        ctk.CTkLabel(two, text="Amount ₹", font=ctk.CTkFont(size=11)).grid(
            row=0, column=0, sticky="w", padx=(0, 6))
        ctk.CTkLabel(two, text="Advance ₹", font=ctk.CTkFont(size=11)).grid(
            row=0, column=1, sticky="w")
        self.f_amount  = ctk.CTkEntry(two, height=32, corner_radius=8, placeholder_text="0")
        self.f_amount.grid(row=1, column=0, sticky="ew", padx=(0, 6))
        self.f_advance = ctk.CTkEntry(two, height=32, corner_radius=8, placeholder_text="0")
        self.f_advance.grid(row=1, column=1, sticky="ew")

        self.f_remarks = lbl_e("Remarks", 11)

        three = ctk.CTkFrame(form, fg_color="transparent")
        three.grid(row=12, column=0, sticky="ew", padx=4, pady=(6, 2))
        three.grid_columnconfigure((0, 1), weight=1)

        ctk.CTkLabel(three, text="Estimate ₹", font=ctk.CTkFont(size=11)).grid(
            row=0, column=0, sticky="w", padx=(0, 6))
        ctk.CTkLabel(three, text="Labour ₹", font=ctk.CTkFont(size=11)).grid(
            row=0, column=1, sticky="w")
        self.f_estimate = ctk.CTkEntry(three, height=32, corner_radius=8,
                                       placeholder_text="0")
        self.f_estimate.grid(row=1, column=0, sticky="ew", padx=(0, 6))
        self.f_labour = ctk.CTkEntry(three, height=32, corner_radius=8,
                                     placeholder_text="0")
        self.f_labour.grid(row=1, column=1, sticky="ew")

        four = ctk.CTkFrame(form, fg_color="transparent")
        four.grid(row=13, column=0, sticky="ew", padx=4, pady=(6, 2))
        four.grid_columnconfigure((0, 1), weight=1)

        ctk.CTkLabel(four, text="Paid ₹", font=ctk.CTkFont(size=11)).grid(
            row=0, column=0, sticky="w", padx=(0, 6))
        ctk.CTkLabel(four, text="Technician", font=ctk.CTkFont(size=11)).grid(
            row=0, column=1, sticky="w")
        self.f_paid = ctk.CTkEntry(four, height=32, corner_radius=8,
                                   placeholder_text="0")
        self.f_paid.grid(row=1, column=0, sticky="ew", padx=(0, 6))
        self.f_tech = ctk.CTkEntry(four, height=32, corner_radius=8,
                                   placeholder_text="optional")
        self.f_tech.grid(row=1, column=1, sticky="ew")

        five = ctk.CTkFrame(form, fg_color="transparent")
        five.grid(row=14, column=0, sticky="ew", padx=4, pady=(6, 2))
        five.grid_columnconfigure((0, 1), weight=1)

        ctk.CTkLabel(five, text="Promised Date", font=ctk.CTkFont(size=11)).grid(
            row=0, column=0, sticky="w", padx=(0, 6))
        ctk.CTkLabel(five, text="Pay Mode", font=ctk.CTkFont(size=11)).grid(
            row=0, column=1, sticky="w")
        self.f_promised = ctk.CTkEntry(five, height=32, corner_radius=8,
                                       placeholder_text="YYYY-MM-DD")
        self.f_promised.grid(row=1, column=0, sticky="ew", padx=(0, 6))
        self.f_paymode = ctk.CTkOptionMenu(five, values=["", "Cash", "UPI",
                                                         "Bank", "Card"],
                                           height=32)
        self.f_paymode.grid(row=1, column=1, sticky="ew")
        self.f_paymode.set("")

        self.job_lbl = ctk.CTkLabel(form, text="", font=ctk.CTkFont(
            size=11, weight="bold"), text_color="gray")
        self.job_lbl.grid(row=15, column=0, sticky="w", padx=12, pady=(4, 0))

        btn_row = ctk.CTkFrame(form, fg_color="transparent")
        btn_row.grid(row=16, column=0, pady=(8, 4), sticky="w")

        for text, color, hover, cmd in [
            ("➕ Add",    "#27ae60", "#219a52", self._add),
            ("✏️ Update", "#2980b9", "#2471a3", self._update),
            ("🗑️ Delete", "#c0392b", "#a93226", self._delete),
            ("🧹 Clear",  "#7f8c8d", "#6c7a7d", self._clear),
        ]:
            ctk.CTkButton(btn_row, text=text, width=82, height=32,
                          fg_color=color, hover_color=hover,
                          command=cmd).pack(side="left", padx=2)
        ctk.CTkButton(btn_row, text="🧾 Invoice", width=82, height=32,
                      fg_color="#8e44ad", hover_color="#7d3c98",
                      command=self._invoice).pack(side="left", padx=2)

        self.status_lbl = ctk.CTkLabel(right, text="", font=ctk.CTkFont(size=11))
        self.status_lbl.grid(row=2, column=0, pady=4)

        # Parts used on the selected job
        parts_box = ctk.CTkFrame(right, corner_radius=10)
        parts_box.grid(row=3, column=0, sticky="nsew", padx=0, pady=(0, 8))
        parts_box.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(parts_box, text="🔩  Parts Used",
                     font=ctk.CTkFont(size=13, weight="bold")).grid(
            row=0, column=0, sticky="w", padx=12, pady=(8, 2))
        prow = ctk.CTkFrame(parts_box, fg_color="transparent")
        prow.grid(row=1, column=0, sticky="ew", padx=8, pady=2)
        self.part_id_entry = ctk.CTkEntry(prow, width=70, height=30,
                                          corner_radius=8,
                                          placeholder_text="Prod ID")
        self.part_id_entry.pack(side="left", padx=(0, 4))
        self.part_qty_entry = ctk.CTkEntry(prow, width=60, height=30,
                                           corner_radius=8,
                                           placeholder_text="Qty")
        self.part_qty_entry.pack(side="left", padx=(0, 4))
        ctk.CTkButton(prow, text="➕", width=44, height=30,
                      fg_color="#27ae60", hover_color="#219a52",
                      command=self._add_part).pack(side="left", padx=2)
        ctk.CTkButton(prow, text="🗑️", width=44, height=30,
                      fg_color="#c0392b", hover_color="#a93226",
                      command=self._remove_part).pack(side="left", padx=2)
        self.parts_tree = ttk.Treeview(parts_box, columns=("Part", "Qty", "Rate ₹"),
                                       show="headings", height=4)
        for col, w in zip(("Part", "Qty", "Rate ₹"), [150, 45, 80]):
            self.parts_tree.heading(col, text=col)
            self.parts_tree.column(col, width=w,
                                   anchor="w" if col == "Part" else "center")
        self.parts_tree.grid(row=2, column=0, sticky="ew", padx=8, pady=(0, 8))
        self.parts_lbl = ctk.CTkLabel(parts_box, text="",
                                       font=ctk.CTkFont(size=11),
                                       text_color="gray")
        self.parts_lbl.grid(row=3, column=0, sticky="w", padx=12, pady=(0, 8))

    # ── DATA ──────────────────────────────────────────────────────────────
    def load_services(self, *_):
        for r in self.tree.get_children():
            self.tree.delete(r)
        rows = db.get_all_services(
            search=self.search_var.get().strip(),
            status=self.status_filter.get())
        for i, s in enumerate(rows):
            st  = s.get("status", "Pending")
            tag = {"Pending": "pending", "In Progress": "in_progress",
                   "Completed": "completed"}.get(st, "odd" if i % 2 else "")
            bal = max(0.0, float(s.get("amount", 0) or 0)
                      - float(s.get("advance", 0) or 0)
                      - float(s.get("paid_amount", 0) or 0))
            self.tree.insert("", "end", iid=str(s["id"]),
                values=(s["id"], s["customer_name"],
                        s.get("mobile_number",""),
                        s.get("device_name",""),
                        s.get("issue","")[:40],
                        st,
                        rupee(s["amount"]),
                        rupee(bal),
                        s.get("date","")[:16]),
                tags=(tag,))
        # Update summary
        summ = db.get_service_summary()
        self.lbl_total.configure(   text=str(summ.get("total",0)))
        self.lbl_pending.configure( text=str(summ.get("pending",0)))
        self.lbl_progress.configure(text=str(summ.get("in_progress",0)))
        self.lbl_done.configure(    text=str(summ.get("completed",0)))

    def _on_select(self, e=None):
        sel = self.tree.selection()
        if not sel:
            return
        self.selected_id = int(sel[0])
        v = self.tree.item(sel[0], "values")
        self._clear(keep_id=True)
        self.f_customer.insert(0, v[1])
        self.f_phone.insert(0, v[2])
        self.f_device.insert(0, v[3])
        self.f_issue.insert(0, v[4])
        self.f_status.set(v[5])
        amt = v[6].replace("₹","").replace(",","")
        self.f_amount.insert(0, amt)
        # Restore the remaining stored fields from the database (the tree
        # intentionally shows only a subset of columns).
        row = db.get_service_by_id(self.selected_id) or {}
        self.f_advance.insert(0, str(row.get("advance", 0) or 0))
        self.f_remarks.insert(0, row.get("remarks", "") or "")
        self.f_estimate.insert(0, str(row.get("estimate_amount", 0) or 0))
        self.f_labour.insert(0, str(row.get("labour_charge", 0) or 0))
        self.f_paid.insert(0, str(row.get("paid_amount", 0) or 0))
        self.f_tech.insert(0, row.get("technician", "") or "")
        self.f_promised.insert(0, row.get("promised_date", "") or "")
        self.f_paymode.set(row.get("payment_mode", "") or "")
        bal = max(0.0, float(row.get("amount", 0) or 0)
                  - float(row.get("advance", 0) or 0)
                  - float(row.get("paid_amount", 0) or 0))
        self.job_lbl.configure(
            text=f"{row.get('job_no', '') or ''}  •  Balance due: ₹{bal:,.2f}")
        self._load_parts()

    # ── CRUD ──────────────────────────────────────────────────────────────
    def _get_form(self):
        return (self.f_customer.get().strip(),
                self.f_phone.get().strip(),
                self.f_device.get().strip(),
                self.f_issue.get().strip(),
                self.f_status.get(),
                safe_float(self.f_amount.get(), 0.0),
                safe_float(self.f_advance.get(), 0.0),
                self.f_remarks.get().strip(),
                safe_float(self.f_estimate.get(), 0.0),
                safe_float(self.f_labour.get(), 0.0),
                self.f_tech.get().strip(),
                self.f_promised.get().strip(),
                self.f_paymode.get(),
                safe_float(self.f_paid.get(), 0.0))

    def _add(self):
        if not require_admin(self, "add services", notify=False):
            return self._msg("⛔ ADMIN only.", "orange")
        v = self._get_form()
        ok, err = validate_service(v[0], v[5])
        if not ok:
            return self._msg(f"⚠️ {err}", "orange")
        op_user = (session_user(self) or {}).get("username", "")
        db.add_service(*v[:8], estimate_amount=v[8], labour_charge=v[9],
                       technician=v[10], promised_date=v[11],
                       payment_mode=v[12], paid_amount=v[13],
                       created_by=op_user)
        self.load_services()
        self._clear()
        self._msg("✅ Service added.", "green")

    def _update(self):
        if not require_admin(self, "update services", notify=False):
            return self._msg("⛔ ADMIN only.", "orange")
        if not self.selected_id:
            return self._msg("⚠️ Select a service first.", "orange")
        v = self._get_form()
        ok, err = validate_service(v[0], v[5])
        if not ok:
            return self._msg(f"⚠️ {err}", "orange")
        op_user = (session_user(self) or {}).get("username", "")
        db.update_service(self.selected_id, *v[:8], estimate_amount=v[8],
                          labour_charge=v[9], technician=v[10],
                          promised_date=v[11], payment_mode=v[12],
                          paid_amount=v[13], created_by=op_user)
        self.load_services()
        self._clear()
        self._msg("✅ Updated.", "green")

    def _delete(self):
        if not require_admin(self, "delete services", notify=False):
            return self._msg("⛔ ADMIN only.", "orange")
        if not self.selected_id:
            return self._msg("⚠️ Select a service first.", "orange")
        if messagebox.askyesno("Confirm Delete", "Delete this service record?"):
            op_user = (session_user(self) or {}).get("username", "")
            db.delete_service(self.selected_id, created_by=op_user)
            self.selected_id = None
            self.load_services()
            self._clear()
            self._msg("🗑️ Deleted.", "red")

    def _clear(self, keep_id=False):
        if not keep_id:
            self.selected_id = None
        for e in (self.f_customer, self.f_phone, self.f_device,
                  self.f_issue, self.f_amount, self.f_advance, self.f_remarks,
                  self.f_estimate, self.f_labour, self.f_paid, self.f_tech,
                  self.f_promised):
            e.delete(0, "end")
        self.f_status.set(SERVICE_STATUSES[0])
        self.f_paymode.set("")
        self.job_lbl.configure(text="")
        for r in self.parts_tree.get_children():
            self.parts_tree.delete(r)
        self.parts_lbl.configure(text="")

    # ── PARTS ─────────────────────────────────────────────────────────────
    def _load_parts(self):
        for r in self.parts_tree.get_children():
            self.parts_tree.delete(r)
        if not self.selected_id:
            self.parts_lbl.configure(text="")
            return
        parts = db.get_service_parts(self.selected_id)
        total = 0.0
        for p in parts:
            qty = int(p.get("quantity", 0) or 0)
            rate = float(p.get("unit_price", 0) or 0)
            total += qty * rate
            self.parts_tree.insert("", "end", iid=str(p["id"]), values=(
                (p.get("product_name", "") or "")[:24], qty, f"₹{rate:.2f}"))
        self.parts_lbl.configure(text=f"{len(parts)} part(s)  •  Parts total: ₹{total:,.2f}")

    def _add_part(self):
        if not require_admin(self, "add service parts", notify=False):
            return self._msg("⛔ ADMIN only.", "orange")
        if not self.selected_id:
            return self._msg("⚠️ Select a service first.", "orange")
        try:
            pid = int((self.part_id_entry.get() or "").strip())
            qty = int((self.part_qty_entry.get() or "").strip())
        except ValueError:
            return self._msg("⚠️ Enter numeric product ID and qty.", "orange")
        from helpers import session_user
        user = session_user(self) or {}
        partid, err = db.add_service_part(
            self.selected_id, pid, qty, created_by=user.get("username", ""))
        if err:
            return self._msg(f"❌ {err}", "red")
        self.part_id_entry.delete(0, "end")
        self.part_qty_entry.delete(0, "end")
        self._load_parts()
        self._msg("✅ Part added; stock deducted.", "green")

    def _remove_part(self):
        if not require_admin(self, "remove service parts", notify=False):
            return self._msg("⛔ ADMIN only.", "orange")
        sel = self.parts_tree.selection()
        if not sel:
            return self._msg("⚠️ Select a part to remove.", "orange")
        ok, err = db.remove_service_part(int(sel[0]))
        if not ok:
            return self._msg(f"❌ {err}", "red")
        self._load_parts()
        self._msg("🗑️ Part removed; stock restored.", "red")

    # ── INVOICE ───────────────────────────────────────────────────────────
    def _invoice(self):
        if not self.selected_id:
            return self._msg("⚠️ Select a service first.", "orange")
        job = db.get_service_by_id(self.selected_id)
        if not job:
            return self._msg("⚠️ Service not found.", "orange")
        try:
            from invoice_generator import generate_service_invoice
            from helpers import open_file
            path = generate_service_invoice(job, db.get_service_parts(self.selected_id))
            open_file(path)
            self._msg("🧾 Invoice generated.", "green")
        except Exception as e:
            self._msg(f"❌ Invoice failed: {e}", "red")

    def _msg(self, text, color="white"):
        status_msg(self.status_lbl, text, color)
