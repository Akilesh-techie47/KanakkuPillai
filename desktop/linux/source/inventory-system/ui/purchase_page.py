"""
purchase_page.py  —  Yuva Inventory System v3.1
Phase 4 – Purchase Module
Features: supplier dropdown, product picker, free qty, discount,
          effective price calculation, cart, save purchase, auto-update stock.
"""

import customtkinter as ctk
from tkinter import ttk, messagebox
import database as db
from validators import validate_purchase, safe_float, safe_int
from helpers import status_msg, rupee, require_admin, session_user


class PurchasePage(ctk.CTkFrame):
    def __init__(self, parent):
        super().__init__(parent, fg_color="transparent")
        self.cart = []
        self.grid_columnconfigure(0, weight=3)
        self.grid_columnconfigure(1, weight=2)
        self.grid_rowconfigure(0, weight=1)
        self._build_left()
        self._build_right()
        self._load_products()
        self._load_suppliers()

    # ── LEFT: product picker + entry form ────────────────────────────────
    def _build_left(self):
        left = ctk.CTkFrame(self)
        left.grid(row=0, column=0, sticky="nsew", padx=(20, 8), pady=20)
        left.grid_columnconfigure(0, weight=1)
        left.grid_rowconfigure(3, weight=1)

        ctk.CTkLabel(left, text="📦  Purchase Entry",
                     font=ctk.CTkFont(size=20, weight="bold")).grid(
            row=0, column=0, sticky="w", padx=14, pady=(12, 6))

        # Supplier + Invoice row
        meta = ctk.CTkFrame(left, fg_color="transparent")
        meta.grid(row=1, column=0, sticky="ew", padx=14, pady=(0, 4))
        meta.grid_columnconfigure((1, 3), weight=1)

        ctk.CTkLabel(meta, text="Supplier:", font=ctk.CTkFont(size=12)).grid(
            row=0, column=0, padx=(0, 4))
        self.supplier_var = ctk.StringVar()
        self.supplier_menu = ctk.CTkOptionMenu(meta, variable=self.supplier_var,
                                               values=["Loading…"], width=180, height=32)
        self.supplier_menu.grid(row=0, column=1, padx=(0, 12), sticky="ew")

        ctk.CTkLabel(meta, text="Invoice #:", font=ctk.CTkFont(size=12)).grid(
            row=0, column=2, padx=(0, 4))
        self.invoice_entry = ctk.CTkEntry(meta, width=160, height=32)
        self.invoice_entry.grid(row=0, column=3, sticky="ew")

        # Search row
        search_row = ctk.CTkFrame(left, fg_color="transparent")
        search_row.grid(row=2, column=0, sticky="ew", padx=14, pady=(0, 4))
        search_row.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(search_row, text="🔍", font=ctk.CTkFont(size=14)).grid(row=0, column=0)
        self.search_var = ctk.StringVar()
        self.search_var.trace_add("write", lambda *_: self._load_products())
        ctk.CTkEntry(search_row, textvariable=self.search_var,
                     placeholder_text="Search product…",
                     height=30, corner_radius=8).grid(
            row=0, column=1, sticky="ew", padx=(4, 0))

        # Product table
        tbl = ctk.CTkFrame(left)
        tbl.grid(row=3, column=0, sticky="nsew", padx=14, pady=(2, 4))
        tbl.grid_columnconfigure(0, weight=1)
        tbl.grid_rowconfigure(0, weight=1)

        cols = ("ID", "Product", "Category", "Stock", "Buy ₹", "Sell ₹")
        self.prod_tree = ttk.Treeview(tbl, columns=cols, show="headings", height=11)
        for col, w in zip(cols, [45, 210, 120, 60, 80, 80]):
            self.prod_tree.heading(col, text=col)
            self.prod_tree.column(col, width=w,
                                  anchor="w" if col == "Product" else "center")
        vsb = ttk.Scrollbar(tbl, orient="vertical", command=self.prod_tree.yview)
        self.prod_tree.configure(yscrollcommand=vsb.set)
        self.prod_tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        self.prod_tree.bind("<Double-1>", lambda e: self._fill_from_selection())

        # Entry form
        form = ctk.CTkFrame(left, corner_radius=10)
        form.grid(row=4, column=0, sticky="ew", padx=14, pady=(4, 8))
        form.grid_columnconfigure(tuple(range(6)), weight=1)

        ctk.CTkLabel(form, text="Add to Purchase Cart",
                     font=ctk.CTkFont(size=12, weight="bold")).grid(
            row=0, column=0, columnspan=6, padx=12, pady=(8, 2), sticky="w")

        def lbl_e(label, col, w=110):
            ctk.CTkLabel(form, text=label, font=ctk.CTkFont(size=11)).grid(
                row=1, column=col, padx=(8, 2), pady=(4, 1), sticky="w")
            e = ctk.CTkEntry(form, width=w, height=32, corner_radius=8)
            e.grid(row=2, column=col, padx=(8, 2), pady=(0, 8), sticky="ew")
            return e

        self.e_product   = lbl_e("Product Name *", 0, 160)
        self.e_p_qty     = lbl_e("Purchase Qty",   1, 80)
        self.e_free_qty  = lbl_e("Free Qty",        2, 70)
        self.e_price     = lbl_e("Purchase Price ₹",3, 90)
        self.e_discount  = lbl_e("Disc %",          4, 65)

        ctk.CTkButton(form, text="➕ Add to Cart", height=32, width=110,
                      fg_color="#27ae60", hover_color="#219a52",
                      command=self._add_to_cart).grid(
            row=2, column=5, padx=8, pady=(0, 8), sticky="ew")

        # defaults
        self.e_p_qty.insert(0, "1")
        self.e_free_qty.insert(0, "0")
        self.e_discount.insert(0, "0")

    # ── RIGHT: cart + actions ─────────────────────────────────────────────
    def _build_right(self):
        right = ctk.CTkFrame(self)
        right.grid(row=0, column=1, sticky="nsew", padx=(8, 20), pady=20)
        right.grid_columnconfigure(0, weight=1)
        right.grid_rowconfigure(1, weight=1)

        ctk.CTkLabel(right, text="🛒  Purchase Cart",
                     font=ctk.CTkFont(size=16, weight="bold")).grid(
            row=0, column=0, pady=(10, 4))

        cart_frame = ctk.CTkFrame(right)
        cart_frame.grid(row=1, column=0, sticky="nsew", padx=10, pady=4)
        cart_frame.grid_columnconfigure(0, weight=1)
        cart_frame.grid_rowconfigure(0, weight=1)

        cols = ("Product", "Qty", "Free", "Total Qty", "Price ₹", "Eff. Price ₹", "Amount ₹")
        self.cart_tree = ttk.Treeview(cart_frame, columns=cols, show="headings", height=14)
        for col, w in zip(cols, [160, 45, 45, 70, 75, 80, 85]):
            self.cart_tree.heading(col, text=col)
            self.cart_tree.column(col, width=w,
                                  anchor="w" if col == "Product" else "center")
        vsb2 = ttk.Scrollbar(cart_frame, orient="vertical", command=self.cart_tree.yview)
        self.cart_tree.configure(yscrollcommand=vsb2.set)
        self.cart_tree.grid(row=0, column=0, sticky="nsew")
        vsb2.grid(row=0, column=1, sticky="ns")

        # Summary card
        summary = ctk.CTkFrame(right, corner_radius=10, border_width=1,
                               border_color="gray40")
        summary.grid(row=2, column=0, sticky="ew", padx=10, pady=4)
        summary.grid_columnconfigure(1, weight=1)

        def row_lbl(text, r, color="#aaaaaa"):
            ctk.CTkLabel(summary, text=text, font=ctk.CTkFont(size=11),
                         text_color="gray").grid(row=r, column=0, sticky="w", padx=14, pady=2)
            lbl = ctk.CTkLabel(summary, text="—",
                               font=ctk.CTkFont(size=13, weight="bold"),
                               text_color=color)
            lbl.grid(row=r, column=1, sticky="e", padx=14, pady=2)
            return lbl

        self.lbl_items  = row_lbl("Items in cart:", 0)
        self.lbl_total  = row_lbl("Grand Total:",   1, "#3498db")
        self.lbl_eff    = row_lbl("Avg Eff. Price:", 2, "#f39c12")

        # Buttons
        btns = ctk.CTkFrame(right, fg_color="transparent")
        btns.grid(row=3, column=0, padx=10, pady=(4, 10))

        ctk.CTkButton(btns, text="🗑 Remove Selected", width=150, height=34,
                      fg_color="#c0392b", hover_color="#a93226",
                      command=self._remove_item).pack(side="left", padx=4)
        ctk.CTkButton(btns, text="🧹 Clear All", width=110, height=34,
                      fg_color="#7f8c8d", hover_color="#6c7a7d",
                      command=self._clear_cart).pack(side="left", padx=4)

        ctk.CTkButton(right, text="💾  SAVE PURCHASE", height=44,
                      font=ctk.CTkFont(size=13, weight="bold"),
                      fg_color="#1a5276", hover_color="#154360",
                      command=self._save_purchase).grid(
            row=4, column=0, padx=10, pady=(0, 4), sticky="ew")

        self.status_lbl = ctk.CTkLabel(right, text="", font=ctk.CTkFont(size=11))
        self.status_lbl.grid(row=5, column=0, pady=(0, 6))

    # ── LOADERS ───────────────────────────────────────────────────────────
    def _load_products(self, *_):
        for r in self.prod_tree.get_children():
            self.prod_tree.delete(r)
        products = db.get_all_products(search=self.search_var.get().strip())
        for p in products:
            self.prod_tree.insert("", "end", iid=str(p["id"]),
                values=(p["id"], p["name"], p["category"],
                        p["quantity"],
                        rupee(p["purchase_price"]),
                        rupee(p["selling_price"])))

    def _load_suppliers(self):
        suppliers = db.get_all_suppliers()
        names = [s["name"] for s in suppliers] if suppliers else ["Default Supplier"]
        self.supplier_menu.configure(values=names)
        self.supplier_var.set(names[0])
        self._suppliers = {s["name"]: s["id"] for s in suppliers} if suppliers else {}

    def _fill_from_selection(self):
        """Double-click: fill product name from table into form."""
        sel = self.prod_tree.selection()
        if not sel:
            return
        vals = self.prod_tree.item(sel[0], "values")
        self.e_product.delete(0, "end")
        self.e_product.insert(0, vals[1])
        price = vals[4].replace("₹", "").replace(",", "")
        self.e_price.delete(0, "end")
        self.e_price.insert(0, price)

    # ── CART LOGIC ────────────────────────────────────────────────────────
    def _add_to_cart(self):
        product_name = self.e_product.get().strip()
        p_qty        = safe_int(self.e_p_qty.get(), 0)
        free_qty     = safe_int(self.e_free_qty.get(), 0)
        price        = safe_float(self.e_price.get(), 0.0)
        discount     = safe_float(self.e_discount.get(), 0.0)

        ok, err = validate_purchase(product_name, p_qty, price)
        if not ok:
            return self._msg(f"⚠️ {err}", "orange")

        total_qty   = p_qty + free_qty
        amount      = p_qty * price
        disc_amount = amount * (discount / 100)
        eff_price   = (amount - disc_amount) / total_qty if total_qty else 0

        # Find product_id if exists
        prod = db.get_product_by_name(product_name)
        pid  = prod["id"] if prod else 0
        cat  = prod["category"] if prod else "Other"
        tracking_labels = None
        if pid:
            import inventory_tracking as tracking
            from contextlib import closing
            from tkinter import simpledialog
            with closing(db.get_connection()) as conn:
                mode = tracking.mode(conn, pid)
            if mode:
                prompt = ("Enter one serial per unit, separated by commas." if mode == "serial"
                          else "Enter the batch label for this receipt.")
                label = simpledialog.askstring("Receive tracked stock", prompt, parent=self)
                if label is None:
                    return
                if mode == "serial":
                    labels = [part.strip() for part in label.split(",") if part.strip()]
                    if len(labels) != total_qty or len(set(x.casefold() for x in labels)) != total_qty:
                        return self._msg("Enter a unique serial for every unit.", "orange")
                    tracking_labels = [(part, 1) for part in labels]
                else:
                    tracking_labels = [(label.strip(), total_qty)]

        self.cart.append({
            "product_id":   pid,
            "product_name": product_name,
            "category":     cat,
            "quantity":     p_qty,
            "free_qty":     free_qty,
            "purchase_price": price,
            "discount":     discount,
            "effective_price": eff_price,
            "total_amount": amount - disc_amount,
            "tracking_labels": tracking_labels,
        })
        self._refresh_cart()
        self._clear_form()
        self._msg(f"✅ {product_name} added.", "green")

    def _refresh_cart(self):
        for r in self.cart_tree.get_children():
            self.cart_tree.delete(r)
        grand = 0.0
        for it in self.cart:
            tq = it["quantity"] + it["free_qty"]
            grand += it["total_amount"]
            self.cart_tree.insert("", "end", values=(
                it["product_name"],
                it["quantity"], it["free_qty"], tq,
                rupee(it["purchase_price"]),
                rupee(it["effective_price"]),
                rupee(it["total_amount"])))
        self.lbl_items.configure(text=str(len(self.cart)))
        self.lbl_total.configure(text=rupee(grand))
        if self.cart:
            avg = sum(i["effective_price"] for i in self.cart) / len(self.cart)
            self.lbl_eff.configure(text=rupee(avg))
        else:
            self.lbl_eff.configure(text="—")

    def _remove_item(self):
        sel = self.cart_tree.selection()
        if not sel:
            return
        idx = self.cart_tree.index(sel[0])
        if 0 <= idx < len(self.cart):
            self.cart.pop(idx)
            self._refresh_cart()

    def _clear_cart(self):
        self.cart.clear()
        self._refresh_cart()

    def _clear_form(self):
        self.e_product.delete(0, "end")
        self.e_p_qty.delete(0, "end");   self.e_p_qty.insert(0, "1")
        self.e_free_qty.delete(0, "end"); self.e_free_qty.insert(0, "0")
        self.e_price.delete(0, "end")
        self.e_discount.delete(0, "end"); self.e_discount.insert(0, "0")

    # ── SAVE ──────────────────────────────────────────────────────────────
    def _save_purchase(self):
        if not require_admin(self, "record purchases", notify=False):
            return self._msg("⛔ ADMIN only.", "orange")
        if not self.cart:
            return self._msg("⚠️ Cart is empty.", "orange")

        supplier_name = self.supplier_var.get()
        supplier_id   = self._suppliers.get(supplier_name, 0)
        invoice_ref   = self.invoice_entry.get().strip()

        errors = []
        op_user = (session_user(self) or {}).get("username", "")
        for item in self.cart:
            try:
                pid, err = db.add_purchase(
                    supplier_name  = supplier_name,
                    supplier_id    = supplier_id,
                    product_id     = item["product_id"],
                    product_name   = item["product_name"],
                    category       = item["category"],
                    quantity       = item["quantity"],
                    free_qty       = item["free_qty"],
                    purchase_price = item["purchase_price"],
                    discount       = item["discount"],
                    invoice_ref    = invoice_ref,
                    tracking_labels = item.get("tracking_labels"),
                    created_by     = op_user)
                if err:
                    errors.append(f"{item['product_name']}: {err}")
            except Exception as e:
                errors.append(f"{item['product_name']}: {e}")

        if errors:
            messagebox.showwarning("Partial Save",
                                   "Some items failed:\n" + "\n".join(errors[:5]))
        else:
            messagebox.showinfo("Success",
                f"✅ Purchase saved!\n"
                f"Supplier: {supplier_name}\n"
                f"Items: {len(self.cart)}\n"
                f"Invoice: {invoice_ref or '(none)'}")

        self._clear_cart()
        self._load_products()
        self.invoice_entry.delete(0, "end")

    def _msg(self, text, color="white"):
        status_msg(self.status_lbl, text, color)
