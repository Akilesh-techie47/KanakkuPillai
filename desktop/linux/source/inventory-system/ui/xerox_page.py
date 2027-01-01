import customtkinter as ctk
from tkinter import ttk, messagebox, simpledialog
import database as db
from helpers import session_user
from invoice_generator import generate_xerox_bill
import os, sys, subprocess

class XeroxPage(ctk.CTkFrame):
    def __init__(self, parent):
        super().__init__(parent, fg_color="transparent")
        self.cart = []
        self.grid_columnconfigure(0, weight=3)
        self.grid_columnconfigure(1, weight=2)
        self.grid_rowconfigure(0, weight=1)
        self._build_left()
        self._build_right()
        self._load_services()

    def _build_left(self):
        left = ctk.CTkFrame(self)
        left.grid(row=0, column=0, sticky="nsew", padx=(20,6), pady=20)
        left.grid_columnconfigure(0, weight=1)
        left.grid_rowconfigure(2, weight=1)

        # Title
        hdr = ctk.CTkFrame(left, fg_color="transparent")
        hdr.grid(row=0, column=0, sticky="ew", padx=14, pady=(12,4))
        ctk.CTkLabel(hdr, text="🖨️  Xerox & Printing",
                     font=ctk.CTkFont(size=20, weight="bold")).pack(side="left")
        ctk.CTkButton(hdr, text="⚙️ Manage Rates", width=130, height=30,
                      fg_color="#7f8c8d", hover_color="#6c7a7d",
                      command=self._manage_rates).pack(side="right")
        ctk.CTkButton(hdr, text="📜 History", width=100, height=30,
                      fg_color="#7f8c8d", hover_color="#6c7a7d",
                      command=self._show_history).pack(side="right", padx=(0, 6))

        # Filter by type
        filter_row = ctk.CTkFrame(left, fg_color="transparent")
        filter_row.grid(row=1, column=0, sticky="ew", padx=14, pady=(0,4))
        ctk.CTkLabel(filter_row, text="Filter:", font=ctk.CTkFont(size=12)).pack(side="left")
        self.type_filter = ctk.StringVar(value="All")
        for t in ("All","Xerox","Print","Typing","Lam","Binding"):
            ctk.CTkRadioButton(filter_row, text=t, variable=self.type_filter,
                               value=t, command=self._load_services,
                               font=ctk.CTkFont(size=11)).pack(side="left", padx=6)

        # Services table
        svc_frame = ctk.CTkFrame(left)
        svc_frame.grid(row=2, column=0, sticky="nsew", padx=14, pady=(0,4))
        svc_frame.grid_columnconfigure(0, weight=1); svc_frame.grid_rowconfigure(0, weight=1)

        cols = ("ID","Service","Type","Rate","Unit")
        self.svc_tree = ttk.Treeview(svc_frame, columns=cols, show="headings", height=14)
        for col, w in zip(cols, [40,180,70,70,80]):
            self.svc_tree.heading(col, text=col)
            self.svc_tree.column(col, width=w, anchor="w" if col=="Service" else "center")
        vsb = ttk.Scrollbar(svc_frame, orient="vertical", command=self.svc_tree.yview)
        self.svc_tree.configure(yscrollcommand=vsb.set)
        self.svc_tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        self.svc_tree.bind("<Double-1>", lambda e: self._add_to_cart())

        # Qty row
        qty_row = ctk.CTkFrame(left, fg_color="transparent")
        qty_row.grid(row=3, column=0, sticky="ew", padx=14, pady=6)
        ctk.CTkLabel(qty_row, text="Pages / Qty:", font=ctk.CTkFont(size=12)).pack(side="left")
        self.qty_var = ctk.CTkEntry(qty_row, width=80, height=30, font=ctk.CTkFont(size=12))
        self.qty_var.pack(side="left", padx=(4,8))
        ctk.CTkButton(qty_row, text="➕ Add to Bill", width=140, height=32,
                      fg_color="#27ae60", hover_color="#219a52",
                      command=self._add_to_cart).pack(side="left")
        ctk.CTkLabel(qty_row, text="(or double-click)", font=ctk.CTkFont(size=10),
                     text_color="gray").pack(side="left", padx=8)

    def _build_right(self):
        right = ctk.CTkFrame(self)
        right.grid(row=0, column=1, sticky="nsew", padx=(6,20), pady=20)
        right.grid_columnconfigure(0, weight=1); right.grid_rowconfigure(1, weight=1)

        ctk.CTkLabel(right, text="🧾  Print Cart",
                     font=ctk.CTkFont(size=16, weight="bold")).grid(
            row=0, column=0, sticky="w", padx=14, pady=(12,4))

        cart_frame = ctk.CTkFrame(right)
        cart_frame.grid(row=1, column=0, sticky="nsew", padx=10, pady=4)
        cart_frame.grid_columnconfigure(0, weight=1); cart_frame.grid_rowconfigure(0, weight=1)

        ccols = ("Service","Qty","Rate","Subtotal")
        self.cart_tree = ttk.Treeview(cart_frame, columns=ccols, show="headings", height=12)
        for col, w in zip(ccols, [200,60,80,90]):
            self.cart_tree.heading(col, text=col)
            self.cart_tree.column(col, width=w, anchor="w" if col=="Service" else "center")
        vsb2 = ttk.Scrollbar(cart_frame, orient="vertical", command=self.cart_tree.yview)
        self.cart_tree.configure(yscrollcommand=vsb2.set)
        self.cart_tree.grid(row=0, column=0, sticky="nsew")
        vsb2.grid(row=0, column=1, sticky="ns")

        # Customer + payment mode (stored on every xerox bill row)
        meta = ctk.CTkFrame(right, fg_color="transparent")
        meta.grid(row=2, column=0, sticky="ew", padx=10, pady=(0, 2))
        meta.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(meta, text="Customer:", font=ctk.CTkFont(size=11)).grid(
            row=0, column=0, sticky="w", padx=(4, 6))
        self.customer_entry = ctk.CTkEntry(meta, height=30, corner_radius=8,
                                           placeholder_text="Walk-in")
        self.customer_entry.grid(row=0, column=1, sticky="ew", padx=(0, 6))
        ctk.CTkLabel(meta, text="Mode:", font=ctk.CTkFont(size=11)).grid(
            row=0, column=2, sticky="w", padx=(0, 4))
        self.mode_var = ctk.StringVar(value="Cash")
        ctk.CTkOptionMenu(meta, values=["Cash", "UPI", "Bank", "Card"],
                          variable=self.mode_var, width=100, height=30).grid(
            row=0, column=3, sticky="w")

        # Total
        tot_frame = ctk.CTkFrame(right, corner_radius=10, border_width=1, border_color="gray40")
        tot_frame.grid(row=3, column=0, sticky="ew", padx=10, pady=6)
        tot_frame.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(tot_frame, text="Total:", font=ctk.CTkFont(size=12),
                     text_color="gray").grid(row=0, column=0, sticky="w", padx=14, pady=6)
        self.lbl_total = ctk.CTkLabel(tot_frame, text="₹0.00",
                                      font=ctk.CTkFont(size=18, weight="bold"), text_color="#3498db")
        self.lbl_total.grid(row=0, column=1, sticky="e", padx=14, pady=6)

        # Buttons
        btn = ctk.CTkFrame(right, fg_color="transparent")
        btn.grid(row=4, column=0, sticky="ew", padx=10, pady=(4,12))
        btn.grid_columnconfigure((0,1), weight=1)
        ctk.CTkButton(btn, text="🗑️ Remove", height=34, fg_color="#c0392b", hover_color="#a93226",
                      command=self._remove_item).grid(row=0, column=0, padx=3, sticky="ew")
        ctk.CTkButton(btn, text="🧹 Clear", height=34, fg_color="#7f8c8d", hover_color="#6c7a7d",
                      command=self._clear_cart).grid(row=0, column=1, padx=3, sticky="ew")
        ctk.CTkButton(btn, text="🧹 Clear", height=34, fg_color="#7f8c8d", hover_color="#6c7a7d",
                      command=self._clear_cart).grid(row=0, column=1, padx=3, sticky="ew")
        ctk.CTkButton(btn, text="✅  GENERATE BILL & PRINT", height=44,
                      font=ctk.CTkFont(size=13, weight="bold"),
                      fg_color="#1a5276", hover_color="#154360",
                      command=self._end_bill).grid(row=1, column=0, columnspan=2,
                                                    padx=3, pady=(6,0), sticky="ew")
        self.status_lbl = ctk.CTkLabel(right, text="", font=ctk.CTkFont(size=11))
        self.status_lbl.grid(row=5, column=0, pady=(0,4))

    def _load_services(self, *_):
        for r in self.svc_tree.get_children(): self.svc_tree.delete(r)
        ft = self.type_filter.get() if hasattr(self,"type_filter") else "All"
        for s in db.get_all_xerox_services(service_type=ft if ft!="All" else ""):
            self.svc_tree.insert("","end", iid=str(s["id"]),
                values=(s["id"], s["service_name"], s["service_type"],
                        f"₹{s['rate']:.2f}", s["unit"]))

    def _add_to_cart(self):
        sel = self.svc_tree.selection()
        if not sel: return self._msg("⚠️ Select a service first.", "orange")
        sid = int(sel[0])
        try: qty = int(self.qty_var.get())
        except: return self._msg("⚠️ Invalid quantity.", "orange")
        if qty <= 0: return self._msg("⚠️ Qty must be > 0.", "orange")

        v = self.svc_tree.item(sel[0], "values")
        sname = v[1]; rate = float(v[3].replace("₹",""))

        for item in self.cart:
            if item["service_name"] == sname:
                item["quantity"] += qty; self._refresh_cart(); return

        self.cart.append({"service_name":sname, "service_type":v[2],
                          "quantity":qty, "rate":rate})
        self._refresh_cart(); self._msg(f"✅ {sname} added.", "green")

    def _refresh_cart(self):
        for r in self.cart_tree.get_children(): self.cart_tree.delete(r)
        total = 0.0
        for item in self.cart:
            sub = item["quantity"] * item["rate"]; total += sub
            self.cart_tree.insert("","end",
                values=(item["service_name"], item["quantity"],
                        f"₹{item['rate']:.2f}", f"₹{sub:.2f}"))
        self.lbl_total.configure(text=f"₹{total:.2f}")

    def _remove_item(self):
        sel = self.cart_tree.selection()
        if not sel: return
        idx = self.cart_tree.index(sel[0]); self.cart.pop(idx); self._refresh_cart()

    def _clear_cart(self):
        self.cart.clear(); self._refresh_cart()

    def _end_bill(self):
        if not self.cart: return self._msg("⚠️ Cart is empty.", "orange")
        customer = (self.customer_entry.get().strip()
                    if hasattr(self, "customer_entry") else "")
        mode = self.mode_var.get() if hasattr(self, "mode_var") else "Cash"
        op_user = (session_user(self) or {}).get("username", "")
        ok, total = db.create_xerox_bill(self.cart, customer, mode,
                                         created_by=op_user)
        if not ok: return self._msg("❌ Failed to save bill.", "red")
        path = generate_xerox_bill(self.cart, total, customer)
        self._clear_cart()
        if hasattr(self, "customer_entry"):
            self.customer_entry.delete(0, "end")
        ans = messagebox.askyesno("Bill Saved ✅",
            f"Xerox bill saved!\nTotal: ₹{total:.2f}\n\nOpen / Print bill?")
        if ans: _open_file(path)

    def _show_history(self):
        win = ctk.CTkToplevel(self)
        win.title("Xerox Bill History")
        win.geometry("720x480")
        win.grid_columnconfigure(0, weight=1)
        win.grid_rowconfigure(1, weight=1)

        top = ctk.CTkFrame(win, fg_color="transparent")
        top.grid(row=0, column=0, sticky="ew", padx=14, pady=(12, 4))
        ctk.CTkLabel(top, text="🔍", font=ctk.CTkFont(size=14)).pack(side="left")
        search_var = ctk.StringVar()
        search_box = ctk.CTkEntry(top, textvariable=search_var, width=260,
                                  height=32, corner_radius=8,
                                  placeholder_text="Search service / customer…")
        search_box.pack(side="left", padx=(4, 8))
        total_lbl = ctk.CTkLabel(top, text="", font=ctk.CTkFont(
            size=12, weight="bold"), text_color="#3498db")
        total_lbl.pack(side="left")

        frame = ctk.CTkFrame(win)
        frame.grid(row=1, column=0, sticky="nsew", padx=14, pady=(0, 14))
        frame.grid_columnconfigure(0, weight=1)
        frame.grid_rowconfigure(0, weight=1)
        cols = ("Date", "Service", "Customer", "Qty", "Subtotal ₹", "Mode")
        tree = ttk.Treeview(frame, columns=cols, show="headings", height=18)
        for col, w in zip(cols, [130, 200, 130, 50, 90, 70]):
            tree.heading(col, text=col)
            tree.column(col, width=w,
                        anchor="w" if col in ("Service", "Customer") else "center")
        vsb = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=vsb.set)
        tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")

        def reload(*_):
            for r in tree.get_children():
                tree.delete(r)
            rows = db.get_all_xerox_bills(search=search_var.get().strip())
            total = 0.0
            for r in rows:
                total += float(r.get("subtotal", 0) or 0)
                tree.insert("", "end", values=(
                    (r.get("bill_date", "") or "")[:16],
                    r.get("service_name", ""),
                    r.get("customer", "") or "—",
                    r.get("quantity", 0),
                    f"₹{float(r.get('subtotal', 0) or 0):.2f}",
                    r.get("payment_mode", "Cash") or "Cash"))
            total_lbl.configure(
                text=f"{len(rows)} bills  •  Revenue: ₹{total:,.2f}")

        search_var.trace_add("write", lambda *_: reload())
        reload()

    def _manage_rates(self):
        win = ctk.CTkToplevel(self)
        win.title("Manage Xerox Rates"); win.geometry("600x450"); win.grab_set()
        win.grid_columnconfigure(0, weight=1); win.grid_rowconfigure(1, weight=1)

        ctk.CTkLabel(win, text="Xerox Rate Card",
                     font=ctk.CTkFont(size=16, weight="bold")).grid(
            row=0, column=0, sticky="w", padx=16, pady=(14,4))

        frame = ctk.CTkFrame(win)
        frame.grid(row=1, column=0, sticky="nsew", padx=14, pady=4)
        frame.grid_columnconfigure(0, weight=1); frame.grid_rowconfigure(0, weight=1)

        cols = ("ID","Service","Type","Rate (₹)","Unit")
        tree = ttk.Treeview(frame, columns=cols, show="headings", height=14)
        for col, w in zip(cols, [40,250,80,90,90]):
            tree.heading(col, text=col)
            tree.column(col, width=w, anchor="w" if col=="Service" else "center")
        vsb = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=vsb.set)
        tree.grid(row=0, column=0, sticky="nsew"); vsb.grid(row=0, column=1, sticky="ns")

        def reload():
            for r in tree.get_children(): tree.delete(r)
            for s in db.get_all_xerox_services():
                tree.insert("","end", iid=str(s["id"]),
                    values=(s["id"],s["service_name"],s["service_type"],
                            f"₹{s['rate']:.2f}",s["unit"]))

        def edit_rate():
            sel = tree.selection()
            if not sel: return
            sid = int(sel[0])
            current = tree.item(sel[0],"values")[3].replace("₹","")
            new_rate = simpledialog.askfloat("Edit Rate","Enter new rate (₹):",
                                             initialvalue=float(current), parent=win)
            if new_rate is not None:
                db.update_xerox_rate(sid, new_rate); reload()

        btn_row = ctk.CTkFrame(win, fg_color="transparent")
        btn_row.grid(row=2, column=0, padx=14, pady=8, sticky="w")
        ctk.CTkButton(btn_row, text="✏️ Edit Rate", width=110, height=34,
                      fg_color="#2980b9", hover_color="#2471a3",
                      command=edit_rate).pack(side="left", padx=4)
        ctk.CTkButton(btn_row, text="🔄 Refresh", width=100, height=34,
                      command=reload).pack(side="left", padx=4)
        reload()

    def _msg(self, text, color="white"):
        self.status_lbl.configure(text=text, text_color=color)
        self.after(3000, lambda: self.status_lbl.configure(text=""))


def _open_file(path):
    try:
        if sys.platform=="win32": os.startfile(path)
        elif sys.platform=="darwin": subprocess.Popen(["open",path])
        else: subprocess.Popen(["xdg-open",path])
    except Exception as e:
        import logging; logging.error(f"Open file: {e}")
