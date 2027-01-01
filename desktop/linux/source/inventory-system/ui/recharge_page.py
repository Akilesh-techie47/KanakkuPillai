"""
recharge_page.py  —  Yuva Inventory System v3.1
Phase 10 – Mobile Recharge
Record recharges by provider + commission tracking.
"""

import customtkinter as ctk
from tkinter import ttk, messagebox
import database as db
from constants import RECHARGE_PROVIDERS
from validators import validate_recharge, safe_float
from helpers import status_msg, rupee, session_user


class RechargePage(ctk.CTkFrame):
    def __init__(self, parent):
        super().__init__(parent, fg_color="transparent")
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)
        self._build_header()
        self._build_body()
        self.load_recharge()

    def _build_header(self):
        hdr = ctk.CTkFrame(self, fg_color="transparent")
        hdr.grid(row=0, column=0, sticky="ew", padx=20, pady=(16, 0))
        ctk.CTkLabel(hdr, text="📱  Recharge Records",
                     font=ctk.CTkFont(size=22, weight="bold")).pack(side="left")
        right = ctk.CTkFrame(hdr, fg_color="transparent")
        right.pack(side="right")
        self.search_var = ctk.StringVar()
        self.search_var.trace_add("write", lambda *_: self.load_recharge())
        ctk.CTkEntry(right, textvariable=self.search_var, width=200, height=32,
                     placeholder_text="🔍 Search…", corner_radius=8).pack(side="left", padx=(0,8))
        self.prov_filter = ctk.StringVar(value="All")
        ctk.CTkOptionMenu(right, values=["All"] + RECHARGE_PROVIDERS,
                          variable=self.prov_filter, width=130, height=32,
                          command=lambda _: self.load_recharge()).pack(side="left")

    def _build_body(self):
        body = ctk.CTkFrame(self, fg_color="transparent")
        body.grid(row=1, column=0, sticky="nsew", padx=20, pady=10)
        body.grid_columnconfigure(0, weight=3)
        body.grid_columnconfigure(1, weight=2)
        body.grid_rowconfigure(0, weight=1)
        self._build_list(body)
        self._build_form_and_summary(body)

    def _build_list(self, parent):
        left = ctk.CTkFrame(parent)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        left.grid_columnconfigure(0, weight=1)
        left.grid_rowconfigure(0, weight=1)

        tbl = ctk.CTkFrame(left)
        tbl.grid(row=0, column=0, sticky="nsew", padx=8, pady=8)
        tbl.grid_columnconfigure(0, weight=1)
        tbl.grid_rowconfigure(0, weight=1)

        cols = ("ID", "Customer", "Phone", "Provider", "Amount ₹", "Commission ₹", "Date", "Remarks")
        self.tree = ttk.Treeview(tbl, columns=cols, show="headings", height=18)
        widths    = [40, 130, 110, 90, 90, 100, 130, 130]
        for col, w in zip(cols, widths):
            self.tree.heading(col, text=col)
            self.tree.column(col, width=w,
                             anchor="w" if col in ("Customer","Remarks") else "center")
        self.tree.tag_configure("odd", background="#f5f7fa")

        vsb = ttk.Scrollbar(tbl, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")

    def _build_form_and_summary(self, parent):
        right = ctk.CTkFrame(parent)
        right.grid(row=0, column=1, sticky="nsew", padx=(6, 0))
        right.grid_columnconfigure(0, weight=1)

        # Add form
        form = ctk.CTkFrame(right, corner_radius=10)
        form.grid(row=0, column=0, sticky="ew", padx=8, pady=(8, 6))
        form.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(form, text="➕  Add Recharge",
                     font=ctk.CTkFont(size=14, weight="bold")).grid(
            row=0, column=0, padx=12, pady=(10, 4), sticky="w")

        def lbl_e(label, r, placeholder=""):
            ctk.CTkLabel(form, text=label, font=ctk.CTkFont(size=11)).grid(
                row=r, column=0, padx=12, pady=(4, 1), sticky="w")
            e = ctk.CTkEntry(form, height=32, corner_radius=8,
                             placeholder_text=placeholder)
            e.grid(row=r+1, column=0, padx=12, pady=(0, 6), sticky="ew")
            return e

        ctk.CTkLabel(form, text="Provider", font=ctk.CTkFont(size=11)).grid(
            row=1, column=0, padx=12, pady=(4, 1), sticky="w")
        self.f_provider = ctk.CTkOptionMenu(form, values=RECHARGE_PROVIDERS,
                                            height=32, corner_radius=8)
        self.f_provider.grid(row=2, column=0, padx=12, pady=(0, 6), sticky="ew")

        self.f_customer   = lbl_e("Customer Name", 3, "e.g. John")
        self.f_phone      = lbl_e("Phone Number *", 5, "e.g. 9876543210")
        self.f_amount     = lbl_e("Amount ₹ *",    7, "0.00")
        self.f_commission = lbl_e("Commission ₹",  9, "0.00")
        self.f_remarks    = lbl_e("Remarks",       11, "")

        ctk.CTkLabel(form, text="Payment Mode", font=ctk.CTkFont(size=11)).grid(
            row=13, column=0, padx=12, pady=(4, 1), sticky="w")
        self.f_mode = ctk.CTkOptionMenu(form, values=["Cash", "UPI", "Bank", "Card"],
                                        height=32, corner_radius=8)
        self.f_mode.grid(row=14, column=0, padx=12, pady=(0, 6), sticky="ew")
        self.f_mode.set("Cash")

        btn_row = ctk.CTkFrame(form, fg_color="transparent")
        btn_row.grid(row=15, column=0, padx=12, pady=(0, 10), sticky="w")
        ctk.CTkButton(btn_row, text="➕ Add Record", height=34, width=135,
                      fg_color="#27ae60", hover_color="#219a52",
                      command=self._add).pack(side="left", padx=(0, 6))
        ctk.CTkButton(btn_row, text="🗑 Delete", height=34, width=100,
                      fg_color="#c0392b", hover_color="#a93226",
                      command=self._delete).pack(side="left")

        self.status_lbl = ctk.CTkLabel(form, text="", font=ctk.CTkFont(size=11))
        self.status_lbl.grid(row=16, column=0, padx=12, pady=(0, 8))

        # Summary
        summ = ctk.CTkFrame(right, corner_radius=10, border_width=1, border_color="gray40")
        summ.grid(row=1, column=0, sticky="ew", padx=8, pady=(0, 8))
        summ.grid_columnconfigure(1, weight=1)

        def sl(label, r, color="white"):
            ctk.CTkLabel(summ, text=label, font=ctk.CTkFont(size=11),
                         text_color="gray").grid(row=r, column=0, sticky="w", padx=12, pady=3)
            lbl = ctk.CTkLabel(summ, text="—",
                               font=ctk.CTkFont(size=13, weight="bold"), text_color=color)
            lbl.grid(row=r, column=1, sticky="e", padx=12, pady=3)
            return lbl

        self.lbl_count      = sl("Total Records:",    0, "#3498db")
        self.lbl_amount     = sl("Total Recharged:",  1, "#e74c3c")
        self.lbl_commission = sl("Total Commission:", 2, "#2ecc71")

    # ── DATA ──────────────────────────────────────────────────────────────
    def load_recharge(self, *_):
        for r in self.tree.get_children():
            self.tree.delete(r)
        rows = db.get_all_recharge(
            search=self.search_var.get().strip(),
            provider=self.prov_filter.get())
        for i, r in enumerate(rows):
            tag = "odd" if i % 2 else ""
            self.tree.insert("", "end", iid=str(r["id"]),
                values=(r["id"], r.get("customer",""),
                        r.get("phone",""), r.get("provider",""),
                        rupee(r["amount"]), rupee(r.get("commission",0)),
                        r.get("date","")[:16], r.get("remarks","")),
                tags=(tag,))
        s = db.get_recharge_summary()
        self.lbl_count.configure(text=str(s.get("total",0)))
        self.lbl_amount.configure(text=rupee(s.get("total_amount",0)))
        self.lbl_commission.configure(text=rupee(s.get("total_commission",0)))

    # ── CRUD ──────────────────────────────────────────────────────────────
    def _add(self):
        customer   = self.f_customer.get().strip()
        phone      = self.f_phone.get().strip()
        provider   = self.f_provider.get()
        amount     = self.f_amount.get().strip()
        commission = self.f_commission.get().strip()
        remarks    = self.f_remarks.get().strip()

        ok, err = validate_recharge(phone, amount)
        if not ok:
            return self._msg(f"⚠️ {err}", "orange")

        db.add_recharge(customer, phone, provider, float(amount),
                        safe_float(commission, 0.0), remarks,
                        payment_mode=self.f_mode.get(),
                        created_by=(session_user(self) or {}).get("username", ""))
        for e in (self.f_customer, self.f_phone, self.f_amount,
                  self.f_commission, self.f_remarks):
            e.delete(0, "end")
        self.f_mode.set("Cash")
        self.load_recharge()
        self._msg("✅ Recharge recorded.", "green")

    def _delete(self):
        sel = self.tree.selection()
        if not sel:
            return self._msg("⚠️ Select a record to delete.", "orange")
        if messagebox.askyesno("Confirm", "Delete this recharge record?"):
            db.delete_recharge(int(sel[0]))
            self.load_recharge()
            self._msg("🗑️ Deleted.", "red")

    def _msg(self, text, color="white"):
        status_msg(self.status_lbl, text, color)
