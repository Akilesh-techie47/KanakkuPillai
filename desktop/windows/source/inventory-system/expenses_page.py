"""
expenses_page.py  —  Yuva Inventory System v3.1
Phase 9 – Expense Tracking
Add/delete expenses with category breakdown.
"""

import customtkinter as ctk
from tkinter import ttk, messagebox
import database as db
from constants import EXPENSE_CATEGORIES
from validators import validate_expense
from helpers import status_msg, rupee


class ExpensesPage(ctk.CTkFrame):
    def __init__(self, parent):
        super().__init__(parent, fg_color="transparent")
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)
        self._build_header()
        self._build_body()
        self.load_expenses()

    def _build_header(self):
        hdr = ctk.CTkFrame(self, fg_color="transparent")
        hdr.grid(row=0, column=0, sticky="ew", padx=20, pady=(16, 0))
        ctk.CTkLabel(hdr, text="💸  Expense Tracker",
                     font=ctk.CTkFont(size=22, weight="bold")).pack(side="left")
        right = ctk.CTkFrame(hdr, fg_color="transparent")
        right.pack(side="right")
        self.search_var = ctk.StringVar()
        self.search_var.trace_add("write", lambda *_: self.load_expenses())
        ctk.CTkEntry(right, textvariable=self.search_var, width=200, height=32,
                     placeholder_text="🔍 Search…", corner_radius=8).pack(side="left", padx=(0,8))
        self.cat_filter = ctk.StringVar(value="All")
        ctk.CTkOptionMenu(right, values=["All"] + EXPENSE_CATEGORIES,
                          variable=self.cat_filter, width=150, height=32,
                          command=lambda _: self.load_expenses()).pack(side="left")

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

        cols = ("ID", "Category", "Description", "Amount ₹", "Date", "Remarks")
        self.tree = ttk.Treeview(tbl, columns=cols, show="headings", height=18)
        widths    = [40, 110, 220, 90, 130, 150]
        for col, w in zip(cols, widths):
            self.tree.heading(col, text=col)
            self.tree.column(col, width=w,
                             anchor="w" if col in ("Description","Remarks") else "center")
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

        ctk.CTkLabel(form, text="➕  Add Expense",
                     font=ctk.CTkFont(size=14, weight="bold")).grid(
            row=0, column=0, padx=12, pady=(10, 4), sticky="w")

        ctk.CTkLabel(form, text="Category", font=ctk.CTkFont(size=11)).grid(
            row=1, column=0, padx=12, pady=(4, 1), sticky="w")
        self.f_cat = ctk.CTkOptionMenu(form, values=EXPENSE_CATEGORIES,
                                       height=32, corner_radius=8)
        self.f_cat.grid(row=2, column=0, padx=12, pady=(0, 6), sticky="ew")

        ctk.CTkLabel(form, text="Description *", font=ctk.CTkFont(size=11)).grid(
            row=3, column=0, padx=12, pady=(4, 1), sticky="w")
        self.f_desc = ctk.CTkEntry(form, height=32, corner_radius=8,
                                   placeholder_text="e.g. Monthly shop rent")
        self.f_desc.grid(row=4, column=0, padx=12, pady=(0, 6), sticky="ew")

        ctk.CTkLabel(form, text="Amount ₹ *", font=ctk.CTkFont(size=11)).grid(
            row=5, column=0, padx=12, pady=(4, 1), sticky="w")
        self.f_amount = ctk.CTkEntry(form, height=32, corner_radius=8,
                                     placeholder_text="0.00")
        self.f_amount.grid(row=6, column=0, padx=12, pady=(0, 6), sticky="ew")

        ctk.CTkLabel(form, text="Remarks", font=ctk.CTkFont(size=11)).grid(
            row=7, column=0, padx=12, pady=(4, 1), sticky="w")
        self.f_remarks = ctk.CTkEntry(form, height=32, corner_radius=8)
        self.f_remarks.grid(row=8, column=0, padx=12, pady=(0, 6), sticky="ew")

        btn_row = ctk.CTkFrame(form, fg_color="transparent")
        btn_row.grid(row=9, column=0, padx=12, pady=(0, 10), sticky="w")
        ctk.CTkButton(btn_row, text="➕ Add Expense", height=34, width=140,
                      fg_color="#27ae60", hover_color="#219a52",
                      command=self._add).pack(side="left", padx=(0, 6))
        ctk.CTkButton(btn_row, text="🗑 Delete Selected", height=34, width=145,
                      fg_color="#c0392b", hover_color="#a93226",
                      command=self._delete).pack(side="left")

        self.status_lbl = ctk.CTkLabel(form, text="", font=ctk.CTkFont(size=11))
        self.status_lbl.grid(row=10, column=0, padx=12, pady=(0, 8))

        # Summary by category
        ctk.CTkLabel(right, text="📊  By Category",
                     font=ctk.CTkFont(size=13, weight="bold")).grid(
            row=1, column=0, sticky="w", padx=12, pady=(8, 2))

        cat_frame = ctk.CTkFrame(right)
        cat_frame.grid(row=2, column=0, sticky="nsew", padx=8, pady=(0, 8))
        cat_frame.grid_columnconfigure(0, weight=1)
        cat_frame.grid_rowconfigure(0, weight=1)
        right.grid_rowconfigure(2, weight=1)

        cat_cols = ("Category", "Count", "Total ₹")
        self.cat_tree = ttk.Treeview(cat_frame, columns=cat_cols, show="headings", height=10)
        for col, w in zip(cat_cols, [150, 60, 100]):
            self.cat_tree.heading(col, text=col)
            self.cat_tree.column(col, width=w,
                                 anchor="w" if col == "Category" else "center")
        vsb3 = ttk.Scrollbar(cat_frame, orient="vertical", command=self.cat_tree.yview)
        self.cat_tree.configure(yscrollcommand=vsb3.set)
        self.cat_tree.grid(row=0, column=0, sticky="nsew")
        vsb3.grid(row=0, column=1, sticky="ns")

    # ── DATA ──────────────────────────────────────────────────────────────
    def load_expenses(self, *_):
        for r in self.tree.get_children():
            self.tree.delete(r)
        rows = db.get_all_expenses(
            search=self.search_var.get().strip(),
            category=self.cat_filter.get())
        for i, e in enumerate(rows):
            tag = "odd" if i % 2 else ""
            self.tree.insert("", "end", iid=str(e["id"]),
                values=(e["id"], e["category"], e["description"],
                        rupee(e["amount"]),
                        e.get("date","")[:16],
                        e.get("remarks","")),
                tags=(tag,))
        self._load_cat_summary()

    def _load_cat_summary(self):
        for r in self.cat_tree.get_children():
            self.cat_tree.delete(r)
        for cat, count, total in db.get_expense_by_category():
            self.cat_tree.insert("", "end", values=(cat, count, rupee(total)))

    # ── CRUD ──────────────────────────────────────────────────────────────
    def _add(self):
        cat    = self.f_cat.get()
        desc   = self.f_desc.get().strip()
        amount = self.f_amount.get().strip()
        remarks = self.f_remarks.get().strip()
        ok, err = validate_expense(desc, amount)
        if not ok:
            return self._msg(f"⚠️ {err}", "orange")
        db.add_expense(cat, desc, float(amount), remarks)
        self.f_desc.delete(0, "end")
        self.f_amount.delete(0, "end")
        self.f_remarks.delete(0, "end")
        self.load_expenses()
        self._msg("✅ Expense added.", "green")

    def _delete(self):
        sel = self.tree.selection()
        if not sel:
            return self._msg("⚠️ Select an expense to delete.", "orange")
        if messagebox.askyesno("Confirm", "Delete this expense?"):
            db.delete_expense(int(sel[0]))
            self.load_expenses()
            self._msg("🗑️ Deleted.", "red")

    def _msg(self, text, color="white"):
        status_msg(self.status_lbl, text, color)
