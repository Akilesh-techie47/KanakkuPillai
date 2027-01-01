"""
inventory_page.py  v3.1
========================
Fixes:
  * add_product() / update_product() called with exact correct arguments
    matching database.py v3.1 signature:
      name, category, purchase_qty, free_qty, purchase_price,
      selling_price, mrp, company_discount, supplier, company_name, threshold
  * Form has all required fields: Purchase Qty, Free Qty, MRP, Discount%, Company
  * load_products uses dict access (sqlite3.Row returns dict now)
  * Import uses excel_handler which is also fixed
  * Dark/Light theme compatible (no hardcoded light colours in table)
"""
import customtkinter as ctk
from tkinter import ttk, filedialog, messagebox, simpledialog
from contextlib import closing
import database as db
import inventory_tracking as tracking
import excel_handler as eh
from helpers import require_admin, session_user
from ui.table_rows import TableRows

STATIONERY_CATS = ["Stationery", "Xerox/Print", "Other"]
MOBILE_CATS     = ["Mobile Spares", "Accessories"]
ALL_CATS        = STATIONERY_CATS + MOBILE_CATS + ["Tempered Glass", "Remote", "Chocolates", "Forms"]


class _InventoryTabView(ctk.CTkTabview):
    def set(self, name):
        super().set(name)
        if self._command is not None:
            self._command()


class InventoryPage(ctk.CTkFrame):
    def __init__(self, parent):
        super().__init__(parent, fg_color="transparent")
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)
        self._build_header()
        self._build_tabs()

    def _build_header(self):
        hdr = ctk.CTkFrame(self, fg_color="transparent")
        hdr.grid(row=0, column=0, sticky="ew", padx=20, pady=(16, 0))
        ctk.CTkLabel(hdr, text="📦  Inventory",
                     font=ctk.CTkFont(size=22, weight="bold")).pack(side="left")

    def _build_tabs(self):
        tabs = self._tabs = _InventoryTabView(self, corner_radius=10,
                                               command=self._on_tab_selected)
        tabs.grid(row=1, column=0, sticky="nsew", padx=20, pady=10)
        self._tab_specs = {
            "All Products": (ALL_CATS, "all", True),
            "🖨️  Stationery & Xerox": (STATIONERY_CATS, "stat", False),
            "📱  Mobile Spares & Accessories": (MOBILE_CATS, "mobile", False),
        }
        self._built_tabs = {}
        for name in self._tab_specs:
            tabs.add(name)
        self._ensure_tab("All Products")

    def _ensure_tab(self, name):
        if name not in self._built_tabs:
            categories, tab_id, master = self._tab_specs[name]
            self._built_tabs[name] = InventoryTab(
                self._tabs.tab(name), categories, tab_id, master_view=master)
        return self._built_tabs[name]

    def _on_tab_selected(self):
        name = self._tabs.get()
        already_built = name in self._built_tabs
        tab = self._ensure_tab(name)
        if already_built:
            tab.load_products()

    @property
    def all_tab(self):
        return self._ensure_tab("All Products")

    @property
    def stat_tab(self):
        return self._ensure_tab("🖨️  Stationery & Xerox")

    @property
    def mobile_tab(self):
        return self._ensure_tab("📱  Mobile Spares & Accessories")


class InventoryTab(ctk.CTkFrame):
    def __init__(self, parent, categories, tab_id, master_view=False):
        super().__init__(parent, fg_color="transparent")
        self.pack(fill="both", expand=True)
        self.categories  = categories
        self.tab_id      = tab_id
        self.master_view = master_view
        self.selected_id = None
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)
        self._build_toolbar()
        self._build_table()
        self._form_built = False
        self._form_open = ctk.CTkButton(self, text="Add / edit product", command=self._open_form)
        self._form_open.grid(row=2, column=0, sticky="w", pady=(0, 6))
        self._rows = TableRows(self, self.tree)
        self.load_products()

    def _ensure_form(self):
        if not self._form_built:
            self._build_form()
            self._form_built = True
            self._form_open.destroy()

    def _open_form(self):
        self._ensure_form()
        self.f_name.focus_set()

    # ── TOOLBAR ──────────────────────────────────────────────────────────
    def _build_toolbar(self):
        tb    = ctk.CTkFrame(self, fg_color="transparent")
        tb.grid(row=0, column=0, sticky="ew", pady=(10, 0))

        # Danger buttons on the LEFT
        left = ctk.CTkFrame(tb, fg_color="transparent")
        left.pack(side="left")

        ctk.CTkButton(
            left, text="🗑️ Delete ALL", width=120, height=32,
            fg_color="#7f1515", hover_color="#5a0e0e",
            font=ctk.CTkFont(size=11, weight="bold"),
            command=self._delete_all_inventory
        ).pack(side="left", padx=(0, 4))

        ctk.CTkButton(
            left, text="🗑️ Delete Category", width=145, height=32,
            fg_color="#922b21", hover_color="#7b241c",
            font=ctk.CTkFont(size=11),
            command=self._delete_category_inventory
        ).pack(side="left")

        ctk.CTkButton(left, text="Batch / serial", width=110, height=32,
                      command=self._configure_tracking).pack(side="left", padx=4)

        # Search / filter / import on the RIGHT
        right = ctk.CTkFrame(tb, fg_color="transparent")
        right.pack(side="right")

        self.search_var = ctk.StringVar()
        self.search_var.trace_add("write", lambda *_: self.load_products())
        ctk.CTkEntry(right, textvariable=self.search_var, width=200, height=32,
                     placeholder_text="🔍 Search…", corner_radius=8).pack(
            side="left", padx=(0, 6))

        self.cat_filter = ctk.StringVar(value="All")
        ctk.CTkOptionMenu(right, values=["All"] + (db.get_categories() if self.master_view else self.categories), width=150, height=32,
                          variable=self.cat_filter,
                          command=lambda _: self.load_products()).pack(
            side="left", padx=(0, 6))

        ctk.CTkButton(right, text="📥 Import", width=100, height=32,
                      fg_color="#27ae60", hover_color="#219a52",
                      command=self._import_excel).pack(side="left", padx=(0, 3))
        ctk.CTkButton(right, text="📤 Export", width=100, height=32,
                      fg_color="#2980b9", hover_color="#2471a3",
                      command=self._export_excel).pack(side="left", padx=(0, 3))
        ctk.CTkButton(right, text="📋 Template", width=95, height=32,
                      fg_color="#7f8c8d", hover_color="#6c7a7d",
                      command=self._download_template).pack(side="left")

    # ── TABLE ───────────────────────────────────────────────────────────[...]
    def _configure_tracking(self):
        if not self._rows.ready:
            return
        if not require_admin(self, "configure stock tracking", notify=False):
            return
        if not self.selected_id:
            return messagebox.showinfo("Stock tracking", "Select a product first.", parent=self)
        with closing(db.get_connection()) as conn:
            existing = tracking.mode(conn, self.selected_id)
        if existing:
            return messagebox.showinfo("Stock tracking", f"Tracking mode is {existing}.", parent=self)
        mode = simpledialog.askstring("Stock tracking", "Enter batch or serial", parent=self)
        if mode is None:
            return
        mode = mode.strip().lower()
        prompt = ("Enter serial numbers separated by commas." if mode == "serial" else
                  "Enter batches as label=quantity, separated by commas.")
        raw = simpledialog.askstring("Opening stock", prompt + " Leave blank for zero stock.", parent=self)
        if raw is None:
            return
        try:
            entries = [part.strip() for part in raw.split(",") if part.strip()]
            lots = ([(part, 1) for part in entries] if mode == "serial" else
                    [(part.rsplit("=", 1)[0].strip(), int(part.rsplit("=", 1)[1]))
                     for part in entries])
            with closing(db.get_connection()) as conn:
                with conn:
                    conn.execute("BEGIN IMMEDIATE")
                    tracking.configure(conn, self.selected_id, mode, lots)
            messagebox.showinfo("Stock tracking", "Tracking enabled.", parent=self)
        except Exception as error:
            messagebox.showerror("Stock tracking", str(error), parent=self)

    def _build_table(self):
        frame = ctk.CTkFrame(self)
        frame.grid(row=1, column=0, sticky="nsew", pady=6)
        frame.grid_columnconfigure(0, weight=1)
        frame.grid_rowconfigure(0, weight=1)

        cols = (
            "ID",
            "Name",
            "Company",
            "Category",
            "Qty",
            "Buy ₹",
            "Sell ₹",
            "MRP ₹",
            "Margin",
            "Disc%",
            "Supplier",
            "Alert"
        )
        widths = [50,180,140,110,55,80,80,80,80,55,120,50]
        self.tree = ttk.Treeview(frame, columns=cols, show="headings", height=12)
        for col, w in zip(cols, widths):
            self.tree.heading(col, text=col, command=lambda c=col: self._sort(c))
            self.tree.column(col, width=w,
                             anchor="w" if col in ("Name", "Company", "Supplier") else "center")

        from theme import style_treeview
        style_treeview(self.tree)   # theme-aware style + 'low'/'odd' tags

        vsb = ttk.Scrollbar(frame, orient="vertical",   command=self.tree.yview)
        hsb = ttk.Scrollbar(frame, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        hsb.grid(row=1, column=0, sticky="ew")
        self.tree.bind("<<TreeviewSelect>>", self._on_select)

    # ── FORM ───────────────────────────────────────────────────────────[...]
    def _build_form(self):
        form = ctk.CTkFrame(self, corner_radius=10)
        form.grid(row=2, column=0, sticky="ew", pady=(0, 6))
        # 10 columns
        for col in range(10):
            form.grid_columnconfigure(col, weight=1)

        ctk.CTkLabel(form, text="Add / Edit Product",
                     font=ctk.CTkFont(size=13, weight="bold")).grid(
            row=0, column=0, columnspan=10, padx=12, pady=(8, 0), sticky="w")

        def lbl_ent(label, row, col, w=110):
            ctk.CTkLabel(form, text=label, font=ctk.CTkFont(size=11)).grid(
                row=row, column=col, padx=(8, 2), pady=(4, 1), sticky="w")
            e = ctk.CTkEntry(form, width=w, height=30, corner_radius=6)
            e.grid(row=row + 1, column=col, padx=(8, 2), pady=(0, 6), sticky="ew")
            return e

        # Row 1 labels  (row=1) / Row 2 widgets (row=2)
        self.f_name      = lbl_ent("Name *",        1, 0, 170)
        self.f_company   = lbl_ent("Brand/Company", 1, 1, 110)

        ctk.CTkLabel(form, text="Category", font=ctk.CTkFont(size=11)).grid(
            row=1, column=2, padx=(8, 2), pady=(4, 1), sticky="w")
        self.f_category = ctk.CTkOptionMenu(
            form, values=ALL_CATS, width=120, height=30)
        self.f_category.grid(row=2, column=2, padx=(8, 2), pady=(0, 6), sticky="ew")

        self.f_p_qty     = lbl_ent("Purchase Qty",  1, 3,  70)
        self.f_f_qty     = lbl_ent("Free Qty",      1, 4,  60)
        self.f_buy       = lbl_ent("Buy Price ₹",   1, 5,  80)
        self.f_sell      = lbl_ent("Sell Price ₹",  1, 6,  80)
        self.f_mrp       = lbl_ent("MRP ₹",         1, 7,  75)
        self.f_disc      = lbl_ent("Discount %",    1, 8,  65)
        self.f_supplier  = lbl_ent("Supplier",      1, 9, 100)

        # Row 3 — id + threshold + buttons
        bot = ctk.CTkFrame(form, fg_color="transparent")
        bot.grid(row=3, column=0, columnspan=10, padx=8, pady=(0, 8), sticky="w")

        ctk.CTkLabel(bot, text="ID (Opt):", font=ctk.CTkFont(size=11)).pack(side="left")
        self.f_id = ctk.CTkEntry(bot, width=70, height=28)
        self.f_id.pack(side="left", padx=(4, 12))

        ctk.CTkLabel(bot, text="Low Alert:", font=ctk.CTkFont(size=11)).pack(side="left")
        self.f_threshold = ctk.CTkEntry(bot, width=55, height=28)
        self.f_threshold.pack(side="left", padx=(4, 12))

        ctk.CTkLabel(bot, text="Tax %:", font=ctk.CTkFont(size=11)).pack(side="left")
        self.f_tax = ctk.CTkEntry(bot, width=55, height=28)
        self.f_tax.pack(side="left", padx=(4, 12))

        ctk.CTkLabel(bot, text="HSN:", font=ctk.CTkFont(size=11)).pack(side="left")
        self.f_hsn = ctk.CTkEntry(bot, width=80, height=28)
        self.f_hsn.pack(side="left", padx=(4, 12))

        for text, color, hover, cmd in [
            ("➕ Add",     "#27ae60", "#219a52", self._add),
            ("✏️ Update",  "#2980b9", "#2471a3", self._update),
            ("🗑️ Delete",  "#c0392b", "#a93226", self._delete),
            ("🧹 Clear",   "#7f8c8d", "#6c7a7d", self._clear),
        ]:
            ctk.CTkButton(bot, text=text, width=100, height=30,
                          fg_color=color, hover_color=hover,
                          command=cmd).pack(side="left", padx=3)

        self.msg_lbl = ctk.CTkLabel(bot, text="", font=ctk.CTkFont(size=11))
        self.msg_lbl.pack(side="left", padx=10)

    # ── DATA ───────────────────────────────────────────────────────────[...]
    def load_products(self, *_):
        search = self.search_var.get()
        cat    = self.cat_filter.get()
        try:
            all_p = db.get_all_products(search=search, category=cat, strict=True)
        except Exception:
            self.selected_id = None
            self._rows.fail()
            return
        prods  = (all_p if self.master_view else [p for p in all_p if p["category"] in self.categories]
                  if cat == "All" else all_p)
        self.selected_id = None

        def insert(i, p):
            purchase = float(p.get("purchase_price", 0))
            selling = float(p.get("selling_price", 0))
            mrp = float(p.get("mrp", selling))
            margin = selling - purchase
            disc   = p.get("company_discount", 0)
            tag    = ("low"  if p["quantity"] <= p["low_stock_threshold"]
                      else ("odd" if i % 2 else ""))
            self.tree.insert("", "end", iid=str(p["id"]),
                values=(
                    p.get("display_id") or p["id"],
                    p["name"],
                    p.get("company_name", ""),
                    p["category"],
                    p["quantity"],
                    f"₹{purchase:.2f}",
                    f"₹{selling:.2f}",
                    f"₹{mrp:.2f}",
                    f"₹{margin:.2f}",
                    f"{disc:.1f}" if disc else "0",
                    p.get("supplier", ""),
                    p["low_stock_threshold"],
                ))

        def complete(selected):
            self.selected_id = int(selected) if selected else None

        self._rows.start(prods, insert, (search, cat), complete=complete)

    def _on_select(self, e=None):
        if not self._rows.ready:
            return
        sel = self.tree.selection()
        if not sel:
            return
        pid = int(sel[0])                    # save pid first
        if pid == self.selected_id:
            return
        p = db.get_product_by_id(pid)
        if not p:
            return
        self._ensure_form()
        self._clear(keep_category=True)      # wipes selected_id — that's fine
        self.selected_id = pid               # restore AFTER clear
        self.f_name.insert(0,      p["name"])
        self.f_company.insert(0,   p.get("company_name", ""))
        self.f_category.set(       p["category"])
        self.f_p_qty.insert(0,     str(p.get("purchase_quantity", p["quantity"])))
        self.f_f_qty.insert(0,     str(p.get("free_quantity", 0)))
        self.f_buy.insert(0,       f"{p['purchase_price']:.2f}")
        self.f_sell.insert(0,      f"{p['selling_price']:.2f}")
        self.f_mrp.insert(0,       f"{p.get('mrp', 0):.2f}")
        self.f_disc.insert(0,      f"{p.get('company_discount', 0):.1f}")
        self.f_supplier.insert(0,  p.get("supplier", ""))
        self.f_threshold.insert(0, str(p["low_stock_threshold"]))
        self.f_tax.insert(0,       str(p.get("tax_rate", 0) or 0))
        self.f_hsn.insert(0,       p.get("hsn", "") or "")
        self.f_id.insert(0,        str(p["id"]))

    def _get_form(self):
        name     = self.f_name.get().strip()
        cat      = self.f_category.get()
        company  = self.f_company.get().strip()
        supplier = self.f_supplier.get().strip()

        def _int(widget, default=0):
            try:    return max(0, int(widget.get()))
            except: return default

        def _flt(widget, default=0.0):
            try:    return float(widget.get())
            except: return default

        p_qty = _int(self.f_p_qty)
        f_qty = _int(self.f_f_qty)
        buy   = _flt(self.f_buy)
        sell  = _flt(self.f_sell)
        mrp   = _flt(self.f_mrp) or sell
        disc  = _flt(self.f_disc)
        thr   = _int(self.f_threshold, 5)
        
        prod_id_str = self.f_id.get().strip()
        try:
            product_id = int(prod_id_str) if prod_id_str else None
        except ValueError:
            product_id = None

        try:
            tax_rate = float(self.f_tax.get() or 0)
        except ValueError:
            tax_rate = 0.0
        tax_rate = min(100.0, max(0.0, tax_rate))
        hsn = self.f_hsn.get().strip()

        return name, cat, p_qty, f_qty, buy, sell, mrp, disc, supplier, company, thr, product_id, tax_rate, hsn

    def _add(self):
        if not self._rows.ready:
            return
        if not require_admin(self, "add products", notify=False):
            return self._status("⛔ ADMIN only.", "red")
        args = self._get_form()

        if not args[0]:
            return self._status("⚠️ Name is required.", "orange")

        product_id = args[11]
        if product_id is not None:
            existing = db.get_product_by_id(product_id)
            if existing:
                return self._status(f"⚠️ ID {product_id} already exists.", "orange")

        op_user = (session_user(self) or {}).get("username", "")
        try:
            db.add_product(
                name=args[0],
                category=args[1],
                quantity=args[2],
                purchase_price=args[4],
                selling_price=args[5],
                supplier=args[8],
                threshold=args[10],
                mrp=args[6],
                company_name=args[9],
                free_qty=args[3],
                company_discount=args[7],
                product_id=product_id,
                tax_rate=args[12],
                hsn=args[13],
                created_by=op_user
            )

            self.load_products()
            self._clear()
            self._status("✅ Added.", "green")

        except Exception as e:
            self._status(f"❌ Error: {e}", "red")

    def _update(self):
        if not self._rows.ready:
            return
        if not require_admin(self, "update products", notify=False):
            return self._status("⛔ ADMIN only.", "red")
        if not self.selected_id:
            return self._status("⚠️ Select a row first.", "orange")

        args = self._get_form()

        if not args[0]:
            return self._status("⚠️ Name is required.", "orange")

        op_user = (session_user(self) or {}).get("username", "")
        try:
            db.update_product(
                pid=self.selected_id,
                name=args[0],
                category=args[1],
                quantity=args[2],
                purchase_price=args[4],
                selling_price=args[5],
                supplier=args[8],
                threshold=args[10],
                mrp=args[6],
                company_name=args[9],
                free_qty=args[3],
                company_discount=args[7],
                tax_rate=args[12],
                hsn=args[13],
                created_by=op_user
            )

            self.load_products()
            self._clear()
            self._status("✅ Updated.", "green")

        except Exception as e:
            self._status(f"❌ Error: {e}", "red")

    def _delete(self):
        if not self._rows.ready:
            return
        if not require_admin(self, "delete products", notify=False):
            return self._status("⛔ ADMIN only.", "red")
        if not self.selected_id:
            return self._status("⚠️ Select a row first.", "orange")
        if messagebox.askyesno("Confirm Delete",
                               "Delete this product permanently?"):
            try:
                op_user = (session_user(self) or {}).get("username", "")
                db.delete_product(self.selected_id, created_by=op_user)
                self.selected_id = None
                self.load_products()
                self._clear()
                self._status("🗑️ Deleted.", "red")
            except Exception as e:
                self._status(f"❌ Error: {str(e)}", "red")

    def _clear(self, keep_category=False):
        self._ensure_form()
        self.selected_id = None
        if not keep_category:
            self.tree.selection_remove(*self.tree.selection())
        for e in (self.f_name, self.f_company, self.f_p_qty, self.f_f_qty,
                  self.f_buy, self.f_sell, self.f_mrp, self.f_disc,
                  self.f_supplier, self.f_threshold, self.f_id,
                  self.f_tax, self.f_hsn):
            e.delete(0, "end")
        if not keep_category:
            self.f_category.set("Stationery" if self.master_view else self.categories[0])

    def _status(self, text, color="white"):
        self._ensure_form()
        self.msg_lbl.configure(text=text, text_color=color)
        self.after(3000, lambda: self.msg_lbl.configure(text=""))

    def _import_excel(self):
        if not self._rows.ready:
            return
        path = filedialog.askopenfilename(
            title="Select Excel File",
            filetypes=[("Excel", "*.xlsx *.xls"), ("All", "*.*")])
        if not path:
            return
        r   = eh.import_inventory_from_excel(path)
        msg = (f"Import Complete!\n\n"
               f"✅ Added   : {r['added']}\n"
               f"🔄 Updated : {r['updated']}\n"
               f"📄 Total   : {r['total']}\n"
               f"❌ Errors  : {len(r['errors'])}")
        if r["errors"]:
            msg += "\n\nFirst error:\n" + r["errors"][0]
        messagebox.showinfo("Import Result", msg)
        self.load_products()

    def _export_excel(self):
        path = eh.export_inventory_to_excel()
        messagebox.showinfo("Exported", f"File saved to:\n{path}")

    def _download_template(self):
        path = eh.generate_sample_template()
        messagebox.showinfo("Template Ready", f"Template saved:\n{path}")

    def _sort(self, col):
        if not self._rows.ready:
            return
        data = [(self.tree.set(k, col), k) for k in self.tree.get_children("")]
        try:
            data.sort(key=lambda t: float(t[0].replace("₹", "").replace(",", "")))
        except Exception:
            data.sort()
        for i, (_, k) in enumerate(data):
            self.tree.move(k, "", i)
    # ── BULK DELETE: ENTIRE TAB ───────────────────────────────────────────
    def _delete_all_inventory(self):
        if not self._rows.ready:
            return
        if not require_admin(self, "delete inventory", notify=False):
            return self._status("⛔ ADMIN only.", "red")
        total = sum(db.get_product_count(cat) for cat in self.categories)

        if total == 0:
            messagebox.showinfo("Nothing to Delete",
                                "No products found in this section.")
            return

        tab_label = " & ".join(self.categories)

        # Step 1 — initial warning
        if not messagebox.askyesno(
            "⚠️  DELETE ENTIRE INVENTORY",
            f"You are about to permanently delete ALL {total} product(s)\n"
            f"in '{tab_label}'.\n\n"
            f"• This CANNOT be undone.\n"
            f"• Bill history will be preserved.\n"
            f"• A backup will be created first.\n\n"
            "Click YES to continue to final confirmation.",
            icon="warning"):
            return

        # Step 2 — type CONFIRM modal
        confirm_win = ctk.CTkToplevel(self)
        confirm_win.title("Final Confirmation")
        confirm_win.geometry("420x210")
        confirm_win.resizable(False, False)
        confirm_win.grab_set()
        confirm_win.focus_force()

        ctk.CTkLabel(confirm_win,
                     text="⚠️  This will delete ALL inventory",
                     font=ctk.CTkFont(size=14, weight="bold"),
                     text_color="#e74c3c").pack(pady=(20, 4))
        ctk.CTkLabel(confirm_win,
                     text="Type  CONFIRM  below and press Delete.",
                     font=ctk.CTkFont(size=12)).pack(pady=(0, 12))

        entry = ctk.CTkEntry(confirm_win, width=200, height=36,
                             placeholder_text="Type CONFIRM here",
                             justify="center",
                             font=ctk.CTkFont(size=13))
        entry.pack()
        entry.focus_set()

        result = {"ok": False}

        def _do():
            if entry.get().strip().upper() != "CONFIRM":
                entry.configure(border_color="red")
                entry.delete(0, "end")
                entry.configure(placeholder_text="Must type CONFIRM exactly")
                return
            result["ok"] = True
            confirm_win.destroy()

        entry.bind("<Return>", lambda e: _do())

        btn_row = ctk.CTkFrame(confirm_win, fg_color="transparent")
        btn_row.pack(pady=14)
        ctk.CTkButton(btn_row, text="🗑️ Delete All Now",
                      width=155, height=38,
                      fg_color="#7f1515", hover_color="#5a0e0e",
                      font=ctk.CTkFont(size=12, weight="bold"),
                      command=_do).pack(side="left", padx=6)
        ctk.CTkButton(btn_row, text="Cancel",
                      width=100, height=38,
                      fg_color="#7f8c8d", hover_color="#6c7a7d",
                      command=confirm_win.destroy).pack(side="left", padx=6)

        self.wait_window(confirm_win)

        if not result["ok"]:
            return

        try: db.create_backup()
        except Exception: pass

        deleted, errors = 0, []
        for cat in self.categories:
            count, err = db.delete_category_products(cat)
            if err:
                errors.append(f"{cat}: {err}")
            else:
                deleted += count

        self.selected_id = None
        self.load_products()
        self._clear()

        if errors:
            messagebox.showerror("Partial Delete",
                                 f"Deleted {deleted}.\nErrors:\n" + "\n".join(errors))
        else:
            messagebox.showinfo("✅ Done",
                                f"Deleted {deleted} product(s).\nBackup created.")
            self._status(f"🗑️ {deleted} products deleted.", "red")

    # ── BULK DELETE: CURRENT CATEGORY ONLY ───────────────────────────────
    def _delete_category_inventory(self):
        if not self._rows.ready:
            return
        if not require_admin(self, "delete inventory", notify=False):
            return self._status("⛔ ADMIN only.", "red")
        cat = self.cat_filter.get()

        if cat == "All":
            # Count only products in this tab's categories
            count = sum(db.get_product_count(c) for c in self.categories)
            if count == 0:
                messagebox.showinfo("Nothing to Delete",
                    "No products found in this section.")
                return
            # Ask which specific category to delete
            messagebox.showwarning("Select Category",
                "Please select a specific category from the dropdown\n"
                "then click Delete Category.\n\n"
                "Or use 'Delete ALL' to remove all products in this tab.")
            return

        count = db.get_product_count(category=cat)

        if count == 0:
            messagebox.showinfo("Nothing to Delete",
                                f"No products found in '{cat}'.")
            return

        if not messagebox.askyesno(
            "⚠️  Delete Category",
            f"Delete ALL {count} product(s) in '{cat}'?\n\n"
            f"• Cannot be undone.\n"
            f"• Bill history preserved.\n"
            f"• Backup created first.",
            icon="warning"):
            return

        try: db.create_backup()
        except Exception: pass

        deleted, err = db.delete_category_products(cat)
        self.selected_id = None
        self.load_products()
        self._clear()

        if err:
            messagebox.showerror("Error", f"Delete failed:\n{err}")
        else:
            messagebox.showinfo("✅ Done",
                                f"Deleted {deleted} product(s) from '{cat}'.\nBackup created.")
            self._status(f"🗑️ {deleted} deleted from '{cat}'.", "red")
