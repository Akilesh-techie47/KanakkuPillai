"""
bills_history_page.py  —  Yuva Inventory System v3.3
View all bills, expand line items, edit bills, process returns, and delete bills.
"""

import customtkinter as ctk
from tkinter import ttk, messagebox
import database as db
from helpers import rupee, open_file, require_admin, session_user, is_session_admin
from ui.table_rows import TableRows
import os
from datetime import datetime


class BillReturnDialog(ctk.CTkToplevel):
    def __init__(self, parent, bill_id, on_success_callback):
        super().__init__(parent)
        self.bill_id = bill_id
        self.on_success = on_success_callback
        self.title(f"Process Return - Bill #{bill_id}")
        self.geometry("500x550")
        self.resizable(False, False)
        self.grab_set()
        
        # Load bill items
        self.orig_items = db.get_bill_items(bill_id)
        
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)
        
        ctk.CTkLabel(self, text=f"↩️ Process Return for Bill #{bill_id}", 
                     font=ctk.CTkFont(size=16, weight="bold")).grid(row=0, column=0, pady=12)
                     
        # Items list
        items_frame = ctk.CTkScrollableFrame(self, height=220)
        items_frame.grid(row=1, column=0, sticky="nsew", padx=20, pady=5)
        items_frame.grid_columnconfigure(0, weight=2)
        items_frame.grid_columnconfigure((1, 2, 3), weight=1)
        
        # Headers
        ctk.CTkLabel(items_frame, text="Item Name", font=ctk.CTkFont(weight="bold")).grid(row=0, column=0, padx=5, pady=5, sticky="w")
        ctk.CTkLabel(items_frame, text="Price", font=ctk.CTkFont(weight="bold")).grid(row=0, column=1, padx=5, pady=5, sticky="e")
        ctk.CTkLabel(items_frame, text="Max", font=ctk.CTkFont(weight="bold")).grid(row=0, column=2, padx=5, pady=5)
        ctk.CTkLabel(items_frame, text="Return Qty", font=ctk.CTkFont(weight="bold")).grid(row=0, column=3, padx=5, pady=5)
        
        self.qty_entries = {}
        for idx, it in enumerate(self.orig_items):
            r = idx + 1
            # Product Name
            pname = it["product_name"]
            if len(pname) > 28:
                pname = pname[:26] + ".."
            ctk.CTkLabel(items_frame, text=pname).grid(row=r, column=0, padx=5, pady=5, sticky="w")
            
            # Price
            ctk.CTkLabel(items_frame, text=f"₹{it['selling_price']:.2f}").grid(row=r, column=1, padx=5, pady=5, sticky="e")
            
            # Max Qty
            ctk.CTkLabel(items_frame, text=str(it["quantity"])).grid(row=r, column=2, padx=5, pady=5)
            
            # Return Qty Entry
            ent = ctk.CTkEntry(items_frame, width=50, placeholder_text="0")
            ent.grid(row=r, column=3, padx=5, pady=5)
            ent.insert(0, "0")
            ent.bind("<KeyRelease>", lambda e: self.recalculate_refund())
            self.qty_entries[it["id"]] = (ent, it)
            
        # Reason & Refund Row
        details = ctk.CTkFrame(self, fg_color="transparent")
        details.grid(row=2, column=0, sticky="ew", padx=20, pady=10)
        details.grid_columnconfigure(1, weight=1)
        
        ctk.CTkLabel(details, text="Return Reason:").grid(row=0, column=0, padx=5, pady=6, sticky="w")
        self.reason_var = ctk.StringVar(value="Damage")
        self.reason_menu = ctk.CTkOptionMenu(details, values=["Damage", "Defect", "Change of Mind", "Other"], variable=self.reason_var)
        self.reason_menu.grid(row=0, column=1, padx=5, pady=6, sticky="ew")
        
        ctk.CTkLabel(details, text="Remarks:").grid(row=1, column=0, padx=5, pady=6, sticky="w")
        self.remarks_ent = ctk.CTkEntry(details, placeholder_text="e.g. Broken packaging")
        self.remarks_ent.grid(row=1, column=1, padx=5, pady=6, sticky="ew")
        
        self.lbl_refund = ctk.CTkLabel(details, text="Total Refund: ₹0.00", font=ctk.CTkFont(size=14, weight="bold"), text_color="#e74c3c")
        self.lbl_refund.grid(row=2, column=0, columnspan=2, padx=5, pady=10, sticky="w")
        
        # Action buttons
        btn_row = ctk.CTkFrame(self, fg_color="transparent")
        btn_row.grid(row=3, column=0, pady=15)
        
        ctk.CTkButton(btn_row, text="Confirm Return & Refund", fg_color="#e74c3c", hover_color="#c0392b", command=self.confirm_return).pack(side="left", padx=5)
        ctk.CTkButton(btn_row, text="Cancel", fg_color="#7f8c8d", hover_color="#6c7a7d", command=self.destroy).pack(side="left", padx=5)

    def recalculate_refund(self):
        items = []
        for ent, it in self.qty_entries.values():
            try:
                qty = int(ent.get().strip() or 0)
                qty = max(0, min(qty, it["quantity"]))
                if qty:
                    items.append(dict(it, quantity=qty))
            except:
                pass
        refund = 0.0
        if items:
            refund, error = db.add_bill_return(self.bill_id, items, "", 0, preview=True)
            if error:
                self.lbl_refund.configure(text="Refund quote unavailable")
                return
        self.lbl_refund.configure(text=f"Total Refund: ₹{refund:.2f}")

    def confirm_return(self):
        returned_items = []
        refund_amount = 0.0
        
        for ent, it in self.qty_entries.values():
            try:
                qty = int(ent.get().strip() or 0)
                if qty > 0:
                    qty = min(qty, it["quantity"])
                    ret_item = dict(it)
                    ret_item["quantity"] = qty
                    returned_items.append(ret_item)
            except:
                pass
                
        if not returned_items:
            return messagebox.showerror("Error", "Please select at least 1 item to return.", parent=self)

        refund_amount, error = db.add_bill_return(
            self.bill_id, returned_items, "", 0, preview=True)
        if error:
            return messagebox.showerror("Error", error, parent=self)
            
        reason_str = f"{self.reason_var.get()}: {self.remarks_ent.get().strip()}"
        
        confirm = messagebox.askyesno("Confirm Return", 
                                      f"Are you sure you want to return {len(returned_items)} items for a total refund of ₹{refund_amount:.2f}?", 
                                      parent=self)
        if confirm:
            op_user = (session_user(self) or {}).get("username", "")
            ret_bill_id, err = db.add_bill_return(self.bill_id, returned_items, reason_str, refund_amount,
                                                  created_by=op_user)
            if err:
                messagebox.showerror("Error", f"Failed to process return:\n{err}", parent=self)
            else:
                messagebox.showinfo("Success", f"Return processed successfully!\nReturn Bill #{ret_bill_id} created.", parent=self)
                self.on_success()
                self.destroy()


class BillsHistoryPage(ctk.CTkFrame):
    def __init__(self, parent):
        super().__init__(parent, fg_color="transparent")
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)
        self._build_header()
        self._build_body()
        self._rows = TableRows(self, self.tree)
        self.load_bills()

    def _build_header(self):
        hdr = ctk.CTkFrame(self, fg_color="transparent")
        hdr.grid(row=0, column=0, sticky="ew", padx=20, pady=(16, 0))
        ctk.CTkLabel(hdr, text="📑  Bills History",
                     font=ctk.CTkFont(size=22, weight="bold")).pack(side="left")
        right = ctk.CTkFrame(hdr, fg_color="transparent")
        right.pack(side="right")
        self.search_var = ctk.StringVar()
        self.search_var.trace_add("write", lambda *_: self.load_bills())
        ctk.CTkEntry(right, textvariable=self.search_var, width=220, height=32,
                     placeholder_text="🔍 Search customer…",
                     corner_radius=8).pack(side="left", padx=(0, 8))
        ctk.CTkButton(right, text="⟳ Refresh", width=90, height=32,
                      command=self.load_bills).pack(side="left")
        self.show_cancelled_var = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(right, text="Show cancelled",
                        variable=self.show_cancelled_var,
                        font=ctk.CTkFont(size=11),
                        command=self.load_bills).pack(side="left", padx=(8, 0))

    def _build_body(self):
        body = ctk.CTkFrame(self, fg_color="transparent")
        body.grid(row=1, column=0, sticky="nsew", padx=20, pady=10)
        body.grid_columnconfigure(0, weight=3)
        body.grid_columnconfigure(1, weight=2)
        body.grid_rowconfigure(0, weight=1)
        self._build_bill_list(body)
        self._build_item_detail(body)

    def _build_bill_list(self, parent):
        left = ctk.CTkFrame(parent)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        left.grid_columnconfigure(0, weight=1)
        left.grid_rowconfigure(0, weight=1)

        tbl = ctk.CTkFrame(left)
        tbl.grid(row=0, column=0, sticky="nsew", padx=8, pady=(8, 4))
        tbl.grid_columnconfigure(0, weight=1)
        tbl.grid_rowconfigure(0, weight=1)

        cols = ("Bill #", "Customer", "Total ₹", "Profit ₹", "Discount ₹", "Date")
        self.tree = ttk.Treeview(tbl, columns=cols, show="headings", height=18)
        widths    = [65, 200, 100, 100, 90, 155]
        for col, w in zip(cols, widths):
            self.tree.heading(col, text=col,
                              command=lambda c=col: self._sort(c))
            self.tree.column(col, width=w,
                             anchor="w" if col == "Customer" else "center")
        self.tree.tag_configure("profit", foreground="#27ae60")
        self.tree.tag_configure("loss",   foreground="#e74c3c")
        self.tree.tag_configure("odd",    background="#f5f7fa")

        vsb = ttk.Scrollbar(tbl, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        self.tree.bind("<<TreeviewSelect>>", self._on_select)

        # Action buttons
        btn_row = ctk.CTkFrame(left, fg_color="transparent")
        btn_row.grid(row=1, column=0, padx=8, pady=(4, 8), sticky="w")
        
        ctk.CTkButton(btn_row, text="✍️ Edit Bill", height=34, width=90,
                      fg_color="#1f538d", hover_color="#1a4473",
                      command=self._edit_bill).pack(side="left", padx=(0, 6))
                      
        ctk.CTkButton(btn_row, text="↩️ Return Bill", height=34, width=90,
                      fg_color="#e67e22", hover_color="#d35400",
                      command=self._return_bill).pack(side="left", padx=(0, 6))
                      
        ctk.CTkButton(btn_row, text="🚫 Cancel",
                      height=34, fg_color="#c0392b", hover_color="#a93226",
                      command=self._cancel_bill).pack(side="left", padx=(0, 6))
                      
        ctk.CTkButton(btn_row, text="🖨️ Reprint", height=34, width=100,
                      fg_color="#7f8c8d", hover_color="#6c7a7d",
                      command=self._reprint).pack(side="left")

    def _build_item_detail(self, parent):
        right = ctk.CTkFrame(parent)
        right.grid(row=0, column=1, sticky="nsew", padx=(6, 0))
        right.grid_columnconfigure(0, weight=1)
        right.grid_rowconfigure(1, weight=1)

        ctk.CTkLabel(right, text="📦  Bill Items",
                     font=ctk.CTkFont(size=14, weight="bold")).grid(
            row=0, column=0, sticky="w", padx=12, pady=(10, 4))

        item_frame = ctk.CTkFrame(right)
        item_frame.grid(row=1, column=0, sticky="nsew", padx=8, pady=(0, 4))
        item_frame.grid_columnconfigure(0, weight=1)
        item_frame.grid_rowconfigure(0, weight=1)

        cols = ("Type", "Product", "Qty", "Sell ₹", "Subtotal ₹", "Profit ₹")
        self.item_tree = ttk.Treeview(item_frame, columns=cols, show="headings", height=14)
        for col, w in zip(cols, [90, 170, 45, 80, 90, 80]):
            self.item_tree.heading(col, text=col)
            self.item_tree.column(col, width=w,
                                  anchor="w" if col == "Product" else "center")
        vsb2 = ttk.Scrollbar(item_frame, orient="vertical", command=self.item_tree.yview)
        self.item_tree.configure(yscrollcommand=vsb2.set)
        self.item_tree.grid(row=0, column=0, sticky="nsew")
        vsb2.grid(row=0, column=1, sticky="ns")

        # Bill summary card
        summ = ctk.CTkFrame(right, corner_radius=10, border_width=1, border_color="gray40")
        summ.grid(row=2, column=0, sticky="ew", padx=8, pady=(4, 8))
        summ.grid_columnconfigure(1, weight=1)

        def sl(label, r, color="white"):
            ctk.CTkLabel(summ, text=label, font=ctk.CTkFont(size=11),
                         text_color="gray").grid(row=r, column=0, sticky="w", padx=12, pady=2)
            lbl = ctk.CTkLabel(summ, text="—",
                               font=ctk.CTkFont(size=13, weight="bold"), text_color=color)
            lbl.grid(row=r, column=1, sticky="e", padx=12, pady=2)
            return lbl

        self.lbl_total_bills  = sl("Total Bills:",   0, "#3498db")
        self.lbl_total_sales  = sl("Total Sales:",   1, "#2ecc71")
        self.lbl_total_profit = sl("Total Profit:",  2, "#1abc9c")

    # ── DATA ──────────────────────────────────────────────────────────────
    def _sync_profit_visibility(self):
        show_profit = is_session_admin(self)
        for tree in (self.tree, self.item_tree):
            tree["displaycolumns"] = tuple(col for col in tree["columns"]
                                          if show_profit or not col.startswith("Profit"))
        return show_profit

    def load_bills(self, *_):
        show_profit = self._sync_profit_visibility()
        # Clear stale selected-item details before rebuilding for the live role.
        children = self.item_tree.get_children()
        if children:
            self.item_tree.delete(*children)
        search = self.search_var.get().strip().lower()
        show_cancelled = self.show_cancelled_var.get() if hasattr(self, "show_cancelled_var") else False
        try:
            bills = db.get_all_bills(include_deleted=show_cancelled, strict=True)
            s = db.get_bill_summary(strict=True)
        except Exception:
            self._rows.fail()
            for label in (self.lbl_total_bills, self.lbl_total_sales, self.lbl_total_profit):
                label.configure(text="Unavailable")
            return
        if search:
            bills = [b for b in bills
                     if search in b.get("customer_name","").lower()]
        def insert(i, b):
            profit = b.get("total_profit", 0)
            tag    = ("profit" if profit > 0 else "loss") if show_profit and profit != 0 \
                     else ("odd" if i % 2 else "")

            cust_name = b.get("customer_name", "Walk-in")
            status = b.get("bill_status", "Normal")
            if status == "Return":
                cust_name += " [RETURN]"
            elif status == "Cancelled":
                cust_name += " [CANCELLED]"
            elif b.get("is_edited") or status == "Edited":
                cust_name += " [EDITED]"

            self.tree.insert("", "end", iid=str(b["bill_id"]),
                values=(b["bill_id"],
                        cust_name,
                        rupee(b["total_amount"]),
                        rupee(profit) if show_profit else "",
                        rupee(b.get("discount_amount") or b.get("discount", 0)),
                        b.get("bill_date","")[:16]),
                tags=(tag,))

        self.lbl_total_bills.configure(text=str(s.get("total_bills",0)))
        self.lbl_total_sales.configure(text=rupee(s.get("total_sales",0)))
        self.lbl_total_profit.configure(text=rupee(s.get("total_profit",0)) if show_profit else "(hidden)")

        def same_visibility():
            if is_session_admin(self) == show_profit:
                return True
            self._sync_profit_visibility()
            self.lbl_total_profit.configure(text="(hidden)")
            return False

        self._rows.start(bills, insert, (search, show_cancelled, show_profit), valid=same_visibility)

    def _on_select(self, e=None):
        if not self._rows.ready:
            return
        show_profit = self._sync_profit_visibility()
        sel = self.tree.selection()
        for r in self.item_tree.get_children():
            self.item_tree.delete(r)
        if not sel:
            return
        bill_id = int(sel[0])
        items = db.get_bill_items(bill_id)
        for it in items:
            raw_type = str(it.get("item_type", "product")).replace("_", " ").strip().title()
            self.item_tree.insert("", "end", values=(
                raw_type,
                it["product_name"], it["quantity"],
                rupee(it["selling_price"]),
                rupee(it["subtotal"]),
                rupee(it.get("profit", 0)) if show_profit else ""))

    def _edit_bill(self):
        if not self._rows.ready:
            return
        if not require_admin(self, "edit bills"):
            return
        sel = self.tree.selection()
        if not sel:
            messagebox.showwarning("Warning", "Select a bill to edit.")
            return
        bill_id = int(sel[0])
        app = self.winfo_toplevel()
        if hasattr(app, "_navigate"):
            app._navigate("billing")
            billing_page = app.get_page("billing") if hasattr(app, "get_page") else None
            if billing_page is None and hasattr(app, "_pages"):
                billing_page = app._pages.get("billing")
            if billing_page:
                billing_page.load_bill_for_editing(bill_id)

    def _return_bill(self):
        if not self._rows.ready:
            return
        sel = self.tree.selection()
        if not sel:
            messagebox.showwarning("Warning", "Select a bill to process return.")
            return
        bill_id = int(sel[0])
        
        # Check if already a Return bill (we don't return a return bill!)
        conn = db.get_connection()
        bill = db._one(conn, "SELECT bill_status FROM bills WHERE bill_id=?", (bill_id,))
        conn.close()
        if bill and bill.get("bill_status") == "Return":
            messagebox.showerror("Error", "Cannot return items from a Return bill.")
            return

        # Open Custom Dialog
        BillReturnDialog(self, bill_id, on_success_callback=self.load_bills)

    def _cancel_bill(self):
        if not self._rows.ready:
            return
        if not require_admin(self, "cancel bills"):
            return
        sel = self.tree.selection()
        if not sel:
            messagebox.showwarning("Warning", "Select a bill to cancel.")
            return
        bill_id = int(sel[0])
        vals = self.tree.item(sel[0], "values")
        if messagebox.askyesno("Confirm Cancel",
                               f"Cancel Bill #{bill_id}?\n"
                               f"Customer: {vals[1]}\n"
                               f"Total: {vals[2]}\n\n"
                               "Stock will be RESTORED.\n"
                               "The bill stays in history as CANCELLED."):
            dlg = ctk.CTkInputDialog(
                text="Cancellation reason (optional):",
                title="Cancel Bill")
            reason = (dlg.get_input() or "").strip()
            err = self._execute_cancel(bill_id, reason)
            if err:
                messagebox.showerror("Error", f"Failed to cancel bill:\n{err}")
            else:
                messagebox.showinfo("Cancelled",
                                    f"Bill #{bill_id} cancelled. Stock restored.")
                self.load_bills()
                for r in self.item_tree.get_children():
                    self.item_tree.delete(r)

    def _execute_cancel(self, bill_id, reason=""):
        """Cancel without dialogs (testable core). Returns err or None."""
        from helpers import session_user
        user = session_user(self) or {}
        ok, err = db.cancel_bill(bill_id, reason,
                                 created_by=user.get("username", ""))
        return err if not ok else None

    def _delete_bill(self):
        """Legacy hard-delete entry point — now routes through cancel so
        bill history is never silently destroyed."""
        return self._cancel_bill()

    def _reprint(self):
        if not self._rows.ready:
            return
        sel = self.tree.selection()
        if not sel:
            messagebox.showwarning("Warning", "Select a bill to reprint.")
            return
        bill_id = int(sel[0])
        bills   = db.get_all_bills()
        bill    = next((b for b in bills if b["bill_id"] == bill_id), None)
        items   = db.get_bill_items(bill_id)
        if not bill:
            messagebox.showerror("Error", "Bill not found.")
            return
        try:
            from invoice_generator import generate_cash_bill
            path = generate_cash_bill(bill, items, bill.get("customer_name","Walk-in"))
            open_file(path)
        except Exception as ex:
            messagebox.showerror("Error", f"Could not generate bill:\n{ex}")

    def _sort(self, col):
        if not self._rows.ready:
            return
        data = [(self.tree.set(k, col), k) for k in self.tree.get_children("")]
        try:
            data.sort(key=lambda t: float(t[0].replace("₹","").replace(",","")),
                      reverse=True)
        except ValueError:
            data.sort(key=lambda t: t[0], reverse=True)
        for i, (_, k) in enumerate(data):
            self.tree.move(k, "", i)

