"""
tempered_glass_page.py  —  Yuva Inventory System v3.1
Full tempered-glass inventory with mobile-model compatibility mapping.
"""

import customtkinter as ctk
from tkinter import ttk, messagebox, filedialog
import database as db
import excel_handler as eh
from helpers import require_admin as _require_admin_helper, session_user


class TemperedGlassPage(ctk.CTkFrame):
    def __init__(self, parent):
        super().__init__(parent, fg_color="transparent")
        self.selected_glass_id = None
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)
        self._build_header()
        self._build_body()
        self.load_glass()

    # ── HEADER ────────────────────────────────────────────────────────────
    def _build_header(self):
        hdr = ctk.CTkFrame(self, fg_color="transparent")
        hdr.grid(row=0, column=0, sticky="ew", padx=20, pady=(16, 0))
        ctk.CTkLabel(hdr, text="🔲  Tempered Glass Inventory",
                     font=ctk.CTkFont(size=22, weight="bold")).pack(side="left")

        right = ctk.CTkFrame(hdr, fg_color="transparent")
        right.pack(side="right")

        self.search_var = ctk.StringVar()
        self.search_var.trace_add("write", lambda *_: self.load_glass())
        ctk.CTkEntry(right, textvariable=self.search_var, width=220, height=32,
                     placeholder_text="🔍 Search glass / number…",
                     corner_radius=8).pack(side="left", padx=(0, 8))

        ctk.CTkButton(right, text="🔍 Find by Model", width=140, height=32,
                      fg_color="#8e44ad", hover_color="#7d3c98",
                      command=self._find_by_model).pack(side="left")
        ctk.CTkButton(right, text="Import Excel", width=120, height=32,
                      fg_color="#27ae60", hover_color="#219a52",
                      command=self._import_glass_excel).pack(side="left", padx=(8, 0))

    # ── BODY ──────────────────────────────────────────────────────────────
    def _build_body(self):
        body = ctk.CTkFrame(self, fg_color="transparent")
        body.grid(row=1, column=0, sticky="nsew", padx=20, pady=10)
        body.grid_columnconfigure(0, weight=3)
        body.grid_columnconfigure(1, weight=2)
        body.grid_rowconfigure(0, weight=1)

        self._build_left(body)
        self._build_right(body)

    # ── LEFT: glass list + form ───────────────────────────────────────────
    def _build_left(self, parent):
        left = ctk.CTkFrame(parent)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        left.grid_columnconfigure(0, weight=1)
        left.grid_rowconfigure(0, weight=1)

        # Table
        tbl = ctk.CTkFrame(left)
        tbl.grid(row=0, column=0, sticky="nsew", padx=8, pady=(8, 4))
        tbl.grid_columnconfigure(0, weight=1)
        tbl.grid_rowconfigure(0, weight=1)

        cols = ("ID", "Glass Name", "Glass #", "Compatible Mod.", "Stock", "Buy ₹", "Sell ₹", "Supplier")
        self.glass_tree = ttk.Treeview(tbl, columns=cols, show="headings", height=12)
        widths = [40, 200, 90, 100, 55, 85, 85, 120]
        for col, w in zip(cols, widths):
            self.glass_tree.heading(col, text=col)
            self.glass_tree.column(col, width=w,
                                   anchor="w" if col in ("Glass Name", "Supplier") else "center")
        from theme import style_treeview
        style_treeview(self.glass_tree)   # theme-aware style + 'low'/'odd' tags

        vsb = ttk.Scrollbar(tbl, orient="vertical", command=self.glass_tree.yview)
        self.glass_tree.configure(yscrollcommand=vsb.set)
        self.glass_tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        self.glass_tree.bind("<<TreeviewSelect>>", self._on_glass_select)

        # Form
        form = ctk.CTkFrame(left, corner_radius=10)
        form.grid(row=1, column=0, sticky="ew", padx=8, pady=(4, 8))
        form.grid_columnconfigure((0, 1, 2, 3, 4, 5, 6, 7), weight=1)

        ctk.CTkLabel(form, text="Add / Edit Glass",
                     font=ctk.CTkFont(size=13, weight="bold")).grid(
            row=0, column=0, columnspan=8, padx=12, pady=(8, 0), sticky="w")

        def lbl_e(label, row, col, w=130):
            ctk.CTkLabel(form, text=label,
                         font=ctk.CTkFont(size=11)).grid(
                row=row, column=col, padx=(10, 3), pady=(6, 1), sticky="w")
            e = ctk.CTkEntry(form, width=w, height=32, corner_radius=8)
            e.grid(row=row + 1, column=col, padx=(10, 3), pady=(0, 6), sticky="ew")
            return e

        self.f_name     = lbl_e("Glass Name",   1, 0, 170)
        self.f_number   = lbl_e("Glass Number", 1, 1, 100)
        self.f_qty      = lbl_e("Stock",        1, 2, 70)
        self.f_buy      = lbl_e("Buy Price ₹",  1, 3, 90)
        self.f_sell     = lbl_e("Sell Price ₹", 1, 4, 90)
        self.f_supplier = lbl_e("Supplier",     1, 5, 120)
        self.f_tax      = lbl_e("Tax %",        1, 6, 60)
        self.f_hsn      = lbl_e("HSN",          1, 7, 90)

        btn_row = ctk.CTkFrame(form, fg_color="transparent")
        btn_row.grid(row=3, column=0, columnspan=8, padx=10, pady=(0, 8), sticky="w")

        for text, color, hover, cmd in [
            ("➕ Add",    "#27ae60", "#219a52", self._add_glass),
            ("✏️ Update", "#2980b9", "#2471a3", self._update_glass),
            ("🗑️ Delete", "#c0392b", "#a93226", self._delete_glass),
            ("🧹 Clear",  "#7f8c8d", "#6c7a7d", self._clear_form),
        ]:
            ctk.CTkButton(btn_row, text=text, width=100, height=32,
                          fg_color=color, hover_color=hover,
                          command=cmd).pack(side="left", padx=3)

        self.status_lbl = ctk.CTkLabel(btn_row, text="", font=ctk.CTkFont(size=11))
        self.status_lbl.pack(side="left", padx=8)

    # ── RIGHT: compatibility panel ────────────────────────────────────────
    def _build_right(self, parent):
        right = ctk.CTkFrame(parent)
        right.grid(row=0, column=1, sticky="nsew", padx=(6, 0))
        right.grid_columnconfigure(0, weight=1)
        right.grid_rowconfigure(1, weight=1)

        ctk.CTkLabel(right, text="📱  Compatible Models",
                     font=ctk.CTkFont(size=14, weight="bold")).grid(
            row=0, column=0, sticky="w", padx=12, pady=(10, 4))

        # Compatibility list
        compat_frame = ctk.CTkFrame(right)
        compat_frame.grid(row=1, column=0, sticky="nsew", padx=8, pady=(0, 4))
        compat_frame.grid_columnconfigure(0, weight=1)
        compat_frame.grid_rowconfigure(0, weight=1)

        self.compat_tree = ttk.Treeview(compat_frame,
                                        columns=("ID", "Model"),
                                        show="headings", height=14)
        self.compat_tree.heading("ID",    text="ID")
        self.compat_tree.heading("Model", text="Mobile Model")
        self.compat_tree.column("ID",    width=40, anchor="center")
        self.compat_tree.column("Model", width=200, anchor="w")
        vsb2 = ttk.Scrollbar(compat_frame, orient="vertical",
                              command=self.compat_tree.yview)
        self.compat_tree.configure(yscrollcommand=vsb2.set)
        self.compat_tree.grid(row=0, column=0, sticky="nsew")
        vsb2.grid(row=0, column=1, sticky="ns")

        # Add model row
        add_row = ctk.CTkFrame(right, fg_color="transparent")
        add_row.grid(row=2, column=0, sticky="ew", padx=8, pady=4)

        self.model_entry = ctk.CTkEntry(add_row, placeholder_text="e.g. Samsung A12",
                                        height=32, corner_radius=8)
        self.model_entry.pack(side="left", fill="x", expand=True, padx=(0, 6))
        self.model_entry.bind("<Return>", lambda e: self._add_compat())

        ctk.CTkButton(add_row, text="➕ Add Model", width=110, height=32,
                      fg_color="#27ae60", hover_color="#219a52",
                      command=self._add_compat).pack(side="left")

        ctk.CTkButton(right, text="🗑️ Remove Selected Model", height=32,
                      fg_color="#c0392b", hover_color="#a93226",
                      command=self._remove_compat).grid(
            row=3, column=0, sticky="ew", padx=8, pady=(0, 8))

        self.compat_hint = ctk.CTkLabel(right,
            text="← Select a glass to see its compatible models",
            font=ctk.CTkFont(size=10), text_color="gray")
        self.compat_hint.grid(row=4, column=0, padx=8, pady=(0, 6), sticky="w")

    # ── LOAD DATA ─────────────────────────────────────────────────────────
    def load_glass(self):
        for r in self.glass_tree.get_children():
            self.glass_tree.delete(r)
        search = self.search_var.get().strip()
        for i, g in enumerate(db.get_all_glass(search=search)):
            tag = "low" if g["quantity"] <= 3 else ("odd" if i % 2 else "")
            self.glass_tree.insert("", "end", iid=str(g["id"]),
                values=(g["id"], g["glass_name"], g["glass_number"],
                        g.get("matched_model", ""),
                        g["quantity"],
                        f"₹{g['purchase_price']:.2f}",
                        f"₹{g['selling_price']:.2f}",
                        g.get("supplier", "")),
                tags=(tag,))

    def _load_compat(self, glass_id: int):
        for r in self.compat_tree.get_children():
            self.compat_tree.delete(r)
        for row in db.get_glass_compatibility(glass_id):
            self.compat_tree.insert("", "end", iid=str(row["id"]),
                values=(row["id"], row["model_name"]))

    # ── SELECTION ─────────────────────────────────────────────────────────
    def _on_glass_select(self, e=None):
        sel = self.glass_tree.selection()
        if not sel:
            return
        self.selected_glass_id = int(sel[0])
        v = self.glass_tree.item(sel[0], "values")
        # Treeview values order (see _build_left cols + load_glass insert):
        # v[0]=ID, v[1]=Glass Name, v[2]=Glass #, v[3]=Compatible Mod.,
        # v[4]=Stock, v[5]=Buy, v[6]=Sell, v[7]=Supplier.
        self._clear_form(keep_id=True)
        self.f_name.insert(0, v[1])
        self.f_number.insert(0, v[2])
        self.f_qty.insert(0, v[4])
        self.f_buy.insert(0, v[5].replace("₹", ""))
        self.f_sell.insert(0, v[6].replace("₹", ""))
        self.f_supplier.insert(0, v[7])
        row = db.get_glass_by_id(self.selected_glass_id) or {}
        self.f_tax.insert(0, str(row.get("tax_rate", 0) or 0))
        self.f_hsn.insert(0, row.get("hsn", "") or "")
        self._load_compat(self.selected_glass_id)
        self.compat_hint.configure(text=f"Compatibility for: {v[1]}")

    # ── GLASS CRUD ────────────────────────────────────────────────────────
    def _require_admin(self):
        """Action-level authorization for mutating glass operations.

        Navigation-level checks can be bypassed by stale pages or internal
        callbacks, so every write path re-verifies the live session role.
        Returns True for ADMIN, otherwise shows a denial and returns False.
        """
        if _require_admin_helper(self, "modify glass inventory", notify=False):
            return True
        self._msg("⛔ ADMIN only. Your role cannot modify glass inventory.", "red")
        return False

    def _get_form(self):
        name = self.f_name.get().strip()
        num  = self.f_number.get().strip()
        try:   qty  = int(self.f_qty.get())
        except: qty = 0
        try:   buy  = float(self.f_buy.get())
        except: buy = 0.0
        try:   sell = float(self.f_sell.get())
        except: sell = 0.0
        sup  = self.f_supplier.get().strip()
        try:
            tax = min(100.0, max(0.0, float(self.f_tax.get() or 0)))
        except ValueError:
            tax = 0.0
        hsn = self.f_hsn.get().strip()
        return name, num, qty, buy, sell, sup, tax, hsn

    def _op_user(self):
        return (session_user(self) or {}).get("username", "")

    def _add_glass(self):
        if not self._require_admin():
            return
        v = self._get_form()
        if not v[0]:
            return self._msg("⚠️ Glass name is required.", "orange")
        try:
            db.add_glass(*v[:6], tax_rate=v[6], hsn=v[7],
                         created_by=self._op_user())
        except Exception as e:
            return self._msg(f"❌ {e}", "red")
        self.load_glass()
        self._clear_form()
        self._msg("✅ Glass added.", "green")

    def _update_glass(self):
        if not self._require_admin():
            return
        if not self.selected_glass_id:
            return self._msg("⚠️ Select a glass first.", "orange")
        v = self._get_form()
        if not v[0]:
            return self._msg("⚠️ Glass name is required.", "orange")
        try:
            db.update_glass(self.selected_glass_id, *v[:6], tax_rate=v[6],
                            hsn=v[7], created_by=self._op_user())
        except Exception as e:
            return self._msg(f"❌ {e}", "red")
        self.load_glass()
        self._clear_form()
        self._msg("✅ Updated.", "green")

    def _delete_glass(self):
        if not self._require_admin():
            return
        if not self.selected_glass_id:
            return self._msg("⚠️ Select a glass first.", "orange")
        if messagebox.askyesno("Confirm Delete",
                               "Delete this glass entry and all its compatible models?"):
            db.delete_glass(self.selected_glass_id,
                            created_by=self._op_user())
            self.selected_glass_id = None
            self.load_glass()
            self._clear_form()
            for r in self.compat_tree.get_children():
                self.compat_tree.delete(r)
            self._msg("🗑️ Deleted.", "red")

    def _clear_form(self, keep_id=False):
        if not keep_id:
            self.selected_glass_id = None
        for e in (self.f_name, self.f_number, self.f_qty,
                  self.f_buy, self.f_sell, self.f_supplier,
                  self.f_tax, self.f_hsn):
            e.delete(0, "end")

    # ── COMPATIBILITY ─────────────────────────────────────────────────────
    def _add_compat(self):
        if not self._require_admin():
            return
        if not self.selected_glass_id:
            return self._msg("⚠️ Select a glass first.", "orange")
        model = self.model_entry.get().strip()
        if not model:
            return self._msg("⚠️ Enter a model name.", "orange")
        db.add_glass_compatibility(self.selected_glass_id, model)
        self.model_entry.delete(0, "end")
        self._load_compat(self.selected_glass_id)
        self._msg(f"✅ '{model}' added.", "green")

    def _remove_compat(self):
        if not self._require_admin():
            return
        sel = self.compat_tree.selection()
        if not sel:
            return self._msg("⚠️ Select a model to remove.", "orange")
        cid = int(sel[0])
        db.remove_glass_compatibility(cid)
        self._load_compat(self.selected_glass_id)
        self._msg("🗑️ Model removed.", "red")

    # ── FIND BY MODEL ─────────────────────────────────────────────────────
    def _find_by_model(self):
        dlg = ctk.CTkInputDialog(text="Enter mobile model to search compatibility:",
                                  title="Find Glass by Model")
        model = dlg.get_input()
        if not model:
            return
        results = db.find_glass_by_model(model.strip())
        if not results:
            messagebox.showinfo("Not Found",
                                f"No tempered glass found compatible with:\n'{model}'")
            return
        lines = [f"Glass found for '{model}':\n"]
        for r in results:
            lines.append(f"  • {r['glass_name']}  |  "
                         f"#{r['glass_number']}  |  "
                         f"Stock: {r['quantity']}  |  "
                         f"₹{r['selling_price']:.2f}")
        messagebox.showinfo("Compatible Glass", "\n".join(lines))

    def _import_glass_excel(self):
        if not self._require_admin():
            return
        path = filedialog.askopenfilename(
            title="Import Tempered Glass Excel",
            filetypes=[("Excel", "*.xlsx *.xls"), ("All", "*.*")])
        if not path:
            return
        result = eh.import_tempered_glass_from_excel(path)
        msg = (f"Tempered Glass Import Complete\n\n"
               f"Added: {result['added']}\n"
               f"Updated: {result['updated']}\n"
               f"Compatibility Added: {result['compatibility_added']}\n"
               f"Duplicates: {result['duplicates']}\n"
               f"Rows: {result['total']}\n"
               f"Errors: {len(result['errors'])}")
        if result["errors"]:
            msg += "\n\nFirst errors:\n" + "\n".join(result["errors"][:5])
        messagebox.showinfo("Import Result", msg)
        self.load_glass()

    # ── STATUS ────────────────────────────────────────────────────────────
    def _msg(self, text, color="white"):
        self.status_lbl.configure(text=text, text_color=color)
        self.after(3500, lambda: self.status_lbl.configure(text=""))
