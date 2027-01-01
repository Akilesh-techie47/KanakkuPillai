"""
purchase_history_page.py  —  Yuva Inventory System v3.1
Phase 4 – Purchase History
Shows all purchase records with detail panel.
"""

import customtkinter as ctk
from tkinter import ttk, messagebox
import database as db
from helpers import rupee, require_admin, session_user
from ui.table_rows import TableRows


class PurchaseHistoryPage(ctk.CTkFrame):
    def __init__(self, parent):
        super().__init__(parent, fg_color="transparent")
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)
        self._build_header()
        self._build_body()
        self._rows = TableRows(self, self.tree)
        self.load_purchases()

    # ── HEADER ────────────────────────────────────────────────────────────
    def _build_header(self):
        hdr = ctk.CTkFrame(self, fg_color="transparent")
        hdr.grid(row=0, column=0, sticky="ew", padx=20, pady=(16, 0))
        ctk.CTkLabel(hdr, text="📜  Purchase History",
                     font=ctk.CTkFont(size=22, weight="bold")).pack(side="left")

        right = ctk.CTkFrame(hdr, fg_color="transparent")
        right.pack(side="right")

        self.search_var = ctk.StringVar()
        self.search_var.trace_add("write", lambda *_: self.load_purchases())
        ctk.CTkEntry(right, textvariable=self.search_var, width=240, height=32,
                     placeholder_text="🔍 Search product / supplier / invoice…",
                     corner_radius=8).pack(side="left", padx=(0, 8))

        ctk.CTkButton(right, text="⟳ Refresh", width=90, height=32,
                      command=self.load_purchases).pack(side="left")
        ctk.CTkButton(right, text="↩ Return", width=90, height=32,
                      fg_color="#e67e22", hover_color="#d35400",
                      command=self._return_purchase).pack(side="left", padx=(8, 0))

    # ── BODY ──────────────────────────────────────────────────────────────
    def _build_body(self):
        body = ctk.CTkFrame(self, fg_color="transparent")
        body.grid(row=1, column=0, sticky="nsew", padx=20, pady=10)
        body.grid_columnconfigure(0, weight=3)
        body.grid_columnconfigure(1, weight=2)
        body.grid_rowconfigure(0, weight=1)

        self._build_list(body)
        self._build_detail(body)

    def _build_list(self, parent):
        left = ctk.CTkFrame(parent)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        left.grid_columnconfigure(0, weight=1)
        left.grid_rowconfigure(0, weight=1)

        tbl = ctk.CTkFrame(left)
        tbl.grid(row=0, column=0, sticky="nsew", padx=8, pady=8)
        tbl.grid_columnconfigure(0, weight=1)
        tbl.grid_rowconfigure(0, weight=1)

        cols = ("ID", "Product", "Supplier", "Qty", "Free", "Price ₹",
                "Amount ₹", "Invoice", "Date")
        self.tree = ttk.Treeview(tbl, columns=cols, show="headings", height=20)
        widths    = [45, 180, 130, 50, 45, 80, 90, 100, 140]
        for col, w in zip(cols, widths):
            self.tree.heading(col, text=col,
                              command=lambda c=col: self._sort(c))
            self.tree.column(col, width=w,
                             anchor="w" if col in ("Product","Supplier","Invoice") else "center")
        self.tree.tag_configure("odd", background="#f5f7fa")

        vsb = ttk.Scrollbar(tbl, orient="vertical", command=self.tree.yview)
        hsb = ttk.Scrollbar(tbl, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        hsb.grid(row=1, column=0, sticky="ew")
        self.tree.bind("<<TreeviewSelect>>", self._on_select)

    def _build_detail(self, parent):
        right = ctk.CTkFrame(parent)
        right.grid(row=0, column=1, sticky="nsew", padx=(6, 0))
        right.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(right, text="📋  Purchase Detail",
                     font=ctk.CTkFont(size=14, weight="bold")).grid(
            row=0, column=0, sticky="w", padx=12, pady=(10, 4))

        self.detail_box = ctk.CTkTextbox(right, font=ctk.CTkFont(size=12, family="Courier"),
                                         state="disabled", corner_radius=8)
        self.detail_box.grid(row=1, column=0, sticky="nsew", padx=8, pady=(0, 8))
        right.grid_rowconfigure(1, weight=1)

        # Summary card
        summ = ctk.CTkFrame(right, corner_radius=10, border_width=1,
                            border_color="gray40")
        summ.grid(row=2, column=0, sticky="ew", padx=8, pady=(0, 8))
        summ.grid_columnconfigure(1, weight=1)

        def sl(label, r, color="white"):
            ctk.CTkLabel(summ, text=label, font=ctk.CTkFont(size=11),
                         text_color="gray").grid(row=r, column=0, sticky="w", padx=12, pady=3)
            lbl = ctk.CTkLabel(summ, text="—",
                               font=ctk.CTkFont(size=13, weight="bold"), text_color=color)
            lbl.grid(row=r, column=1, sticky="e", padx=12, pady=3)
            return lbl

        self.lbl_total_purchases = sl("Total Purchases:", 0, "#3498db")
        self.lbl_total_spent     = sl("Total Spent:",     1, "#e74c3c")
        self.lbl_total_qty       = sl("Total Items:",     2, "#2ecc71")

    # ── DATA ──────────────────────────────────────────────────────────────
    def load_purchases(self, *_):
        search = self.search_var.get().strip()
        try:
            rows = db.get_all_purchases(search=search, strict=True)
            s = db.get_purchase_summary(strict=True)
        except Exception:
            self._rows.fail()
            for label in (self.lbl_total_purchases, self.lbl_total_spent, self.lbl_total_qty):
                label.configure(text="Unavailable")
            return
        self.detail_box.configure(state="normal")
        self.detail_box.delete("1.0", "end")
        self.detail_box.configure(state="disabled")

        def insert(i, r):
            tag = "odd" if i % 2 else ""
            self.tree.insert("", "end", iid=str(r["id"]),
                values=(r["id"],
                        r["product_name"],
                        r.get("supplier_name", ""),
                        r["quantity"],
                        r.get("free_qty", 0),
                        rupee(r["purchase_price"]),
                        rupee(r["total_amount"]),
                        r.get("invoice_ref", ""),
                        r.get("purchase_date", "")[:16]),
                tags=(tag,))

        # Update summary
        self.lbl_total_purchases.configure(text=str(s.get("total", 0)))
        self.lbl_total_spent.configure(text=rupee(s.get("total_spent", 0)))
        self.lbl_total_qty.configure(text=str(s.get("total_qty", 0)))
        self._rows.start(rows, insert, search)

    def _on_select(self, e=None):
        if not self._rows.ready:
            return
        sel = self.tree.selection()
        if not sel:
            return
        vals = self.tree.item(sel[0], "values")
        self.detail_box.configure(state="normal")
        self.detail_box.delete("1.0", "end")
        lines = [
            f"Purchase ID   : {vals[0]}",
            f"Product       : {vals[1]}",
            f"Supplier      : {vals[2]}",
            f"",
            f"Qty Purchased : {vals[3]}",
            f"Free Qty      : {vals[4]}",
            f"Total Qty     : {int(vals[3]) + int(vals[4])}",
            f"",
            f"Purchase Price: {vals[5]}",
            f"Total Amount  : {vals[6]}",
            f"",
            f"Invoice #     : {vals[7] or '—'}",
            f"Date          : {vals[8]}",
        ]
        self.detail_box.insert("1.0", "\n".join(lines))
        self.detail_box.configure(state="disabled")

    def _sort(self, col):
        if not self._rows.ready:
            return
        data = [(self.tree.set(k, col), k) for k in self.tree.get_children("")]
        try:
            data.sort(key=lambda t: float(t[0].replace("₹","").replace(",","")),
                      reverse=True)
        except ValueError:
            data.sort(key=lambda t: t[0])
        for i, (_, k) in enumerate(data):
            self.tree.move(k, "", i)

    def _return_purchase(self):
        if not self._rows.ready:
            return
        if not require_admin(self, "return purchases"):
            return
        sel = self.tree.selection()
        if not sel:
            messagebox.showwarning("Warning", "Select a purchase to return.")
            return
        purchase_id = int(sel[0])
        remaining = db.get_purchase_returned(purchase_id)
        vals = self.tree.item(sel[0], "values")
        try:
            bought = int(float(str(vals[3]).replace(",", "")))
        except (ValueError, IndexError):
            bought = 0
        left = bought - remaining
        if left <= 0:
            messagebox.showwarning("Warning", "Nothing left to return on this purchase.")
            return
        dlg = ctk.CTkInputDialog(
            text=f"Return qty (max {left}):",
            title="Purchase Return")
        qty_input = dlg.get_input()
        if qty_input is None:
            return
        qty_raw = qty_input.strip()
        try:
            qty = int(qty_raw)
        except ValueError:
            messagebox.showerror("Error", "Enter a valid whole quantity.")
            return
        if not 1 <= qty <= left:
            messagebox.showerror("Error", f"Enter a quantity from 1 to {left}.")
            return
        dlg2 = ctk.CTkInputDialog(
            text="Return reason (optional):",
            title="Purchase Return")
        reason_input = dlg2.get_input()
        if reason_input is None:
            return
        reason = reason_input.strip()
        from contextlib import closing
        from tkinter import simpledialog
        import inventory_tracking as tracking
        with closing(db.get_connection()) as conn:
            lots = tracking.purchase_lots(conn, purchase_id)
        lot_id = None
        if lots:
            choices = "\n".join(f"{lot['label']} ({lot['quantity']})" for lot in lots)
            label = simpledialog.askstring("Purchase return", "Enter the lot label:\n" + choices, parent=self)
            if label is None:
                return
            lot = next((lot for lot in lots if lot["label"].casefold() == label.strip().casefold()), None)
            if not lot or qty > lot["quantity"]:
                return messagebox.showerror("Purchase return", "Select a lot with sufficient stock.", parent=self)
            lot_id = lot["id"]
        err = self._execute_purchase_return(purchase_id, qty, reason, lot_id)
        if err:
            messagebox.showerror("Error", f"Failed to record return:\n{err}")
        else:
            messagebox.showinfo("Returned",
                                f"Purchase #{purchase_id} return recorded.")
            self.load_purchases()

    def _execute_purchase_return(self, purchase_id, qty, reason="", lot_id=None):
        """Return without dialogs (testable core). Returns err or None."""
        user = session_user(self) or {}
        _, err = db.add_purchase_return(
            purchase_id, qty, reason,
            created_by=user.get("username", ""), lot_id=lot_id)
        return err
