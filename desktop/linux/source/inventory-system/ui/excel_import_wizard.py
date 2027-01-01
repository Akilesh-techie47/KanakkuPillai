"""
Smart Excel Import Wizard — LEGACY (v3.3: superseded, kept for compatibility)
─────────────────────────
• Auto-detects all sheets in any Excel file
• Shows raw preview of every sheet
• Lets user map columns to known fields OR create new custom fields
• Remembers column mappings per sheet-name (saved to settings)
• Supports adding completely new product columns (persistent per product)
• Handles all 10 sheet types from Yuva Mobiles Excel format
• Per-row preview before committing

DEPRECATION NOTE: the commercial engine in excel_handler.py
(import_inventory_from_excel: atomic, validated, previewed) is the
authoritative import path and is what Inventory/Glass pages use. This
wizard is unreachable from navigation, kept only so existing flows and
tests keep working. Its stock writes go through update_stock_by_name(),
which now records stock_history, so both paths stay audited. Do NOT
extend this wizard — extend the commercial engine instead.
"""

import customtkinter as ctk
from tkinter import ttk, messagebox, filedialog
import pandas as pd
import json, os, logging

import database as db
import settings_manager as cfg

# ── Known field definitions ──────────────────────────────────────────────────
KNOWN_FIELDS = {
    "product_name":   {"label": "Product Name *",   "required": True},
    "category":       {"label": "Category",          "required": False},
    "quantity":       {"label": "Stock / Quantity",  "required": False},
    "purchase_price": {"label": "Purchase Rate",     "required": False},
    "selling_price":  {"label": "Selling Rate",      "required": False},
    "mrp":            {"label": "MRP",               "required": False},
    "supplier":       {"label": "Supplier",          "required": False},
    "low_stock_threshold": {"label": "Low Alert",   "required": False},
    "company_name":   {"label": "Brand / Company",   "required": False},
    "__skip__":       {"label": "── Skip Column ──", "required": False},
}

CATEGORY_OPTIONS = [
    "Mobile Spares", "Accessories", "Stationery", "Xerox/Print",
    "Remote", "Tempered Glass", "Chocolates", "Forms", "Other"
]

SHEET_CATEGORY_DEFAULTS = {
    "SPARES":       "Mobile Spares",
    "SPARE SALES":  "Mobile Spares",
    "TEMPER":       "Tempered Glass",
    "KEYPAD":       "Accessories",
    "POUCH":        "Accessories",
    "REMOTE":       "Remote",
    "STATIONARY":   "Stationery",
    "STATION":      "Stationery",
    "CHOCOL":       "Chocolates",
    "FORM":         "Forms",
}


class ExcelImportWizard(ctk.CTkToplevel):
    def __init__(self, parent, on_done=None):
        super().__init__(parent)
        self.title("📥 Excel Import Wizard")
        self.geometry("1200x800")
        self.minsize(1000, 680)
        self.on_done = on_done

        self._filepath = None
        self._all_sheets = {}        # sheet_name → raw DataFrame
        self._sheet_names = []
        self._current_sheet = None
        self._mappings = {}          # sheet_name → {col_idx: field_key}
        self._custom_fields = {}     # field_key → label  (user-added)
        self._skip_sheets = set()
        self._mapping_vars = {}      # col_idx → StringVar
        self._header_row = {}        # sheet_name → int
        self._category_override = {} # sheet_name → str

        self._load_saved_mappings()
        self._build_ui()

    # ── Persistence ──────────────────────────────────────────────────────────
    def _load_saved_mappings(self):
        raw = cfg.get("excel_import_mappings", {})
        self._saved_mappings = raw if isinstance(raw, dict) else {}
        cf = cfg.get("excel_custom_fields", {})
        self._custom_fields = cf if isinstance(cf, dict) else {}

    def _save_mappings(self):
        cfg.set("excel_import_mappings", self._saved_mappings)
        cfg.set("excel_custom_fields", self._custom_fields)

    # ── UI Build ─────────────────────────────────────────────────────────────
    def _build_ui(self):
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        # Top toolbar
        top = ctk.CTkFrame(self, fg_color="transparent")
        top.grid(row=0, column=0, sticky="ew", padx=16, pady=(12, 0))

        ctk.CTkLabel(top, text="📥  Excel Import Wizard",
                     font=ctk.CTkFont(size=20, weight="bold")).pack(side="left")
        ctk.CTkButton(top, text="📂 Open Excel File", width=160, height=34,
                      fg_color="#27ae60", hover_color="#219a52",
                      command=self._open_file).pack(side="left", padx=12)
        self.lbl_file = ctk.CTkLabel(top, text="No file selected",
                                     font=ctk.CTkFont(size=11), text_color="gray")
        self.lbl_file.pack(side="left")

        # Main area: left = sheet list, right = column mapper + preview
        main = ctk.CTkFrame(self, fg_color="transparent")
        main.grid(row=1, column=0, sticky="nsew", padx=16, pady=8)
        main.grid_columnconfigure(1, weight=1)
        main.grid_rowconfigure(0, weight=1)

        # Sheet list panel
        left = ctk.CTkFrame(main, width=200)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        left.grid_propagate(False)
        left.grid_rowconfigure(1, weight=1)
        left.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(left, text="Sheets", font=ctk.CTkFont(size=13, weight="bold")).grid(
            row=0, column=0, padx=8, pady=(8, 4), sticky="w")

        self.sheet_listbox = ctk.CTkScrollableFrame(left, fg_color="transparent")
        self.sheet_listbox.grid(row=1, column=0, sticky="nsew", padx=4, pady=4)
        self._sheet_btn_frames = {}

        # Right panel: tabs
        right = ctk.CTkFrame(main)
        right.grid(row=0, column=1, sticky="nsew")
        right.grid_columnconfigure(0, weight=1)
        right.grid_rowconfigure(1, weight=1)

        # Sheet header info
        self.sheet_hdr = ctk.CTkFrame(right, fg_color="transparent")
        self.sheet_hdr.grid(row=0, column=0, sticky="ew", padx=8, pady=(8, 0))
        self.lbl_sheet = ctk.CTkLabel(self.sheet_hdr, text="Select a sheet from the left",
                                      font=ctk.CTkFont(size=14, weight="bold"))
        self.lbl_sheet.pack(side="left")
        self.lbl_rows = ctk.CTkLabel(self.sheet_hdr, text="",
                                     font=ctk.CTkFont(size=11), text_color="gray")
        self.lbl_rows.pack(side="left", padx=12)

        # Tab view for Mapping / Preview
        self.tab = ctk.CTkTabview(right)
        self.tab.grid(row=1, column=0, sticky="nsew", padx=4, pady=4)
        self.tab.add("⚙️ Column Mapping")
        self.tab.add("👁 Data Preview")
        self.tab.add("➕ Custom Fields")

        self._build_mapping_tab(self.tab.tab("⚙️ Column Mapping"))
        self._build_preview_tab(self.tab.tab("👁 Data Preview"))
        self._build_custom_fields_tab(self.tab.tab("➕ Custom Fields"))

        # Bottom buttons
        bot = ctk.CTkFrame(self, fg_color="transparent")
        bot.grid(row=2, column=0, sticky="ew", padx=16, pady=(0, 12))

        ctk.CTkLabel(bot, text="Default Category for this sheet:",
                     font=ctk.CTkFont(size=11)).pack(side="left")
        self.cat_var = ctk.StringVar(value="Mobile Spares")
        self.cat_menu = ctk.CTkOptionMenu(bot, values=CATEGORY_OPTIONS,
                                          variable=self.cat_var, width=160, height=30)
        self.cat_menu.pack(side="left", padx=6)

        ctk.CTkLabel(bot, text="Header at row:",
                     font=ctk.CTkFont(size=11)).pack(side="left", padx=(16, 4))
        self.hdr_row_var = ctk.StringVar(value="auto")
        ctk.CTkEntry(bot, textvariable=self.hdr_row_var, width=60, height=30,
                     placeholder_text="auto").pack(side="left")

        ctk.CTkButton(bot, text="💾 Save Mapping", width=130, height=34,
                      fg_color="#2980b9", hover_color="#2471a3",
                      command=self._save_current_mapping).pack(side="left", padx=8)

        ctk.CTkButton(bot, text="✅ Import This Sheet", width=150, height=34,
                      fg_color="#27ae60", hover_color="#219a52",
                      command=lambda: self._import_sheet(self._current_sheet)).pack(side="left", padx=4)

        ctk.CTkButton(bot, text="📦 Import ALL Sheets", width=160, height=38,
                      font=ctk.CTkFont(size=12, weight="bold"),
                      fg_color="#1a5276", hover_color="#154360",
                      command=self._import_all).pack(side="right", padx=4)

        self.status_lbl = ctk.CTkLabel(self, text="",
                                        font=ctk.CTkFont(size=11))
        self.status_lbl.grid(row=3, column=0, pady=(0, 4))

    def _build_mapping_tab(self, parent):
        parent.grid_columnconfigure(0, weight=1)
        parent.grid_rowconfigure(0, weight=1)
        self.mapping_scroll = ctk.CTkScrollableFrame(parent, fg_color="transparent")
        self.mapping_scroll.grid(row=0, column=0, sticky="nsew")
        self.mapping_scroll.grid_columnconfigure((0, 1, 2, 3), weight=1)

    def _build_preview_tab(self, parent):
        parent.grid_columnconfigure(0, weight=1)
        parent.grid_rowconfigure(0, weight=1)
        frame = ctk.CTkFrame(parent)
        frame.grid(row=0, column=0, sticky="nsew")
        frame.grid_columnconfigure(0, weight=1)
        frame.grid_rowconfigure(0, weight=1)
        self.preview_tree = ttk.Treeview(frame, show="headings", height=20)
        vsb = ttk.Scrollbar(frame, orient="vertical",   command=self.preview_tree.yview)
        hsb = ttk.Scrollbar(frame, orient="horizontal", command=self.preview_tree.xview)
        self.preview_tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)
        self.preview_tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        hsb.grid(row=1, column=0, sticky="ew")

    def _build_custom_fields_tab(self, parent):
        parent.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(parent,
                     text="Add custom columns that don't exist in the standard product schema.\n"
                          "These will be stored and shown in the inventory table permanently.",
                     font=ctk.CTkFont(size=11), text_color="gray",
                     justify="left").grid(row=0, column=0, sticky="w", padx=8, pady=(6, 4))

        add_row = ctk.CTkFrame(parent, fg_color="transparent")
        add_row.grid(row=1, column=0, sticky="ew", padx=8, pady=4)
        ctk.CTkLabel(add_row, text="Field Key (no spaces):",
                     font=ctk.CTkFont(size=12)).pack(side="left")
        self.new_field_key = ctk.CTkEntry(add_row, width=150, height=30,
                                          placeholder_text="e.g. warranty")
        self.new_field_key.pack(side="left", padx=6)
        ctk.CTkLabel(add_row, text="Display Label:",
                     font=ctk.CTkFont(size=12)).pack(side="left")
        self.new_field_label = ctk.CTkEntry(add_row, width=160, height=30,
                                             placeholder_text="e.g. Warranty Period")
        self.new_field_label.pack(side="left", padx=6)
        ctk.CTkButton(add_row, text="➕ Add Custom Field", height=30,
                      fg_color="#8e44ad", hover_color="#7d3c98",
                      command=self._add_custom_field).pack(side="left", padx=8)

        # Custom fields list
        self.cf_frame = ctk.CTkScrollableFrame(parent, height=200, fg_color="transparent")
        self.cf_frame.grid(row=2, column=0, sticky="ew", padx=8, pady=4)
        self.cf_frame.grid_columnconfigure(0, weight=1)
        self._refresh_custom_fields_list()

    def _add_custom_field(self):
        key   = self.new_field_key.get().strip().replace(" ", "_").lower()
        label = self.new_field_label.get().strip()
        if not key or not label:
            messagebox.showwarning("Input Required", "Enter both key and label.")
            return
        if key in KNOWN_FIELDS:
            messagebox.showwarning("Conflict", f"'{key}' is a built-in field name.")
            return
        self._custom_fields[key] = label
        self._save_mappings()
        self.new_field_key.delete(0, "end")
        self.new_field_label.delete(0, "end")
        self._refresh_custom_fields_list()
        if self._current_sheet:
            self._show_sheet(self._current_sheet)  # rebuild mapping tab
        self._msg(f"✅ Custom field '{label}' added.", "green")

    def _refresh_custom_fields_list(self):
        for w in self.cf_frame.winfo_children():
            w.destroy()
        if not self._custom_fields:
            ctk.CTkLabel(self.cf_frame, text="No custom fields yet.",
                         text_color="gray", font=ctk.CTkFont(size=11)).pack(anchor="w", padx=8)
            return
        for i, (key, label) in enumerate(self._custom_fields.items()):
            row = ctk.CTkFrame(self.cf_frame, fg_color="transparent")
            row.pack(fill="x", pady=1)
            ctk.CTkLabel(row, text=f"  {label}", font=ctk.CTkFont(size=12),
                         width=200, anchor="w").pack(side="left")
            ctk.CTkLabel(row, text=f"[{key}]", font=ctk.CTkFont(size=10),
                         text_color="gray").pack(side="left", padx=8)
            ctk.CTkButton(row, text="🗑", width=30, height=24,
                          fg_color="#c0392b", hover_color="#a93226",
                          command=lambda k=key: self._delete_custom_field(k)).pack(side="right", padx=4)

    def _delete_custom_field(self, key):
        if messagebox.askyesno("Delete", f"Remove custom field '{key}'?"):
            self._custom_fields.pop(key, None)
            self._save_mappings()
            self._refresh_custom_fields_list()
            if self._current_sheet:
                self._show_sheet(self._current_sheet)

    # ── File Opening ─────────────────────────────────────────────────────────
    def _open_file(self):
        path = filedialog.askopenfilename(
            title="Select Excel File",
            filetypes=[("Excel files", "*.xlsx *.xls"), ("All files", "*.*")])
        if not path:
            return
        self._filepath = path
        self.lbl_file.configure(text=os.path.basename(path), text_color="white")
        self._msg("Reading file…", "gray")
        self.update()
        try:
            self._all_sheets = pd.read_excel(path, sheet_name=None, header=None)
            self._sheet_names = list(self._all_sheets.keys())
        except Exception as e:
            messagebox.showerror("Error", f"Cannot read file:\n{e}")
            return
        self._build_sheet_list()
        if self._sheet_names:
            self._show_sheet(self._sheet_names[0])
        self._msg(f"Loaded {len(self._sheet_names)} sheets.", "green")

    def _build_sheet_list(self):
        for w in self.sheet_listbox.winfo_children():
            w.destroy()
        self._sheet_btn_frames.clear()

        for name in self._sheet_names:
            skip = name in self._skip_sheets
            f = ctk.CTkFrame(self.sheet_listbox, fg_color="transparent")
            f.pack(fill="x", pady=1)
            f.grid_columnconfigure(0, weight=1)

            btn_color = "#7f8c8d" if skip else "#1F538D"
            btn = ctk.CTkButton(f, text=name[:22], height=28,
                                 fg_color=btn_color,
                                 command=lambda n=name: self._show_sheet(n))
            btn.grid(row=0, column=0, sticky="ew", padx=(0, 2))

            skip_var = ctk.BooleanVar(value=skip)
            chk = ctk.CTkCheckBox(f, text="", variable=skip_var, width=24,
                                   command=lambda n=name, v=skip_var: self._toggle_skip(n, v))
            chk.grid(row=0, column=1)
            ctk.CTkLabel(f, text="skip", font=ctk.CTkFont(size=9),
                         text_color="gray").grid(row=0, column=2)

            self._sheet_btn_frames[name] = btn

    def _toggle_skip(self, sheet_name, var):
        if var.get():
            self._skip_sheets.add(sheet_name)
        else:
            self._skip_sheets.discard(sheet_name)
        self._sheet_btn_frames[sheet_name].configure(
            fg_color="#7f8c8d" if var.get() else "#1F538D")

    # ── Sheet Display ─────────────────────────────────────────────────────────
    def _show_sheet(self, sheet_name):
        self._current_sheet = sheet_name
        self.lbl_sheet.configure(text=f"Sheet: {sheet_name}")
        df_raw = self._all_sheets[sheet_name]
        self.lbl_rows.configure(text=f"({df_raw.shape[0]} rows × {df_raw.shape[1]} cols)")

        # Highlight active sheet
        for n, btn in self._sheet_btn_frames.items():
            if n not in self._skip_sheets:
                btn.configure(fg_color="#1a5276" if n == sheet_name else "#1F538D")

        # Auto-detect header row
        hrow = self._detect_header_row(df_raw, sheet_name)
        self._header_row[sheet_name] = hrow

        # Update header row entry
        self.hdr_row_var.set(str(hrow) if hrow is not None else "auto")

        # Set default category
        cat = self._guess_category(sheet_name)
        self._category_override[sheet_name] = cat
        self.cat_var.set(cat)

        # Build mapping
        self._build_mapping_panel(df_raw, sheet_name, hrow)

        # Build preview
        self._build_preview(df_raw, hrow)

    def _detect_header_row(self, df, sheet_name):
        """Detect which row contains column headers."""
        # Check saved
        saved = self._saved_mappings.get(sheet_name, {})
        if "__header_row__" in saved:
            return saved["__header_row__"]

        keywords = ["NAME", "DESCRIPTION", "PRODUCT", "MODEL", "QTY",
                    "PURCHASE", "SALE", "RATE", "STOCK", "S.NO", "SL.NO"]
        best_row, best_score = None, 0
        for i in range(min(15, len(df))):
            row_vals = [str(v).upper().strip() for v in df.iloc[i] if str(v) not in ("NAN", "NAT", "")]
            score = sum(1 for k in keywords if any(k in rv for rv in row_vals))
            if score > best_score:
                best_score = score
                best_row = i
        return best_row if best_score >= 2 else None

    def _guess_category(self, sheet_name):
        su = sheet_name.upper()
        for key, cat in SHEET_CATEGORY_DEFAULTS.items():
            if key in su:
                return cat
        return "Mobile Spares"

    def _build_mapping_panel(self, df_raw, sheet_name, hrow):
        """Build the column → field mapping UI."""
        for w in self.mapping_scroll.winfo_children():
            w.destroy()
        self._mapping_vars.clear()

        if hrow is None:
            ctk.CTkLabel(self.mapping_scroll,
                         text="⚠️ Could not auto-detect header row.\n"
                              "Set the row number manually below and re-open this sheet.",
                         font=ctk.CTkFont(size=12), text_color="orange",
                         justify="left").grid(row=0, column=0, columnspan=4, padx=12, pady=20)
            return

        header_row  = df_raw.iloc[hrow]
        sample_rows = df_raw.iloc[hrow + 1: hrow + 4]

        saved_mapping = self._saved_mappings.get(sheet_name, {})

        # Build all possible field options
        all_fields = {**KNOWN_FIELDS, **{k: {"label": v} for k, v in self._custom_fields.items()}}
        field_labels = {k: v["label"] for k, v in all_fields.items()}
        dropdown_values = ["── Skip Column ──"] + [v for k, v in field_labels.items() if k != "__skip__"]

        # Column headers
        ctk.CTkLabel(self.mapping_scroll, text="Excel Column",
                     font=ctk.CTkFont(size=11, weight="bold"), text_color="gray").grid(
            row=0, column=0, padx=8, pady=4, sticky="w")
        ctk.CTkLabel(self.mapping_scroll, text="Sample Values",
                     font=ctk.CTkFont(size=11, weight="bold"), text_color="gray").grid(
            row=0, column=1, padx=8, pady=4, sticky="w")
        ctk.CTkLabel(self.mapping_scroll, text="Map to Field →",
                     font=ctk.CTkFont(size=11, weight="bold"), text_color="gray").grid(
            row=0, column=2, padx=8, pady=4, sticky="w")

        for col_idx in range(len(header_row)):
            col_header = str(header_row.iloc[col_idx])
            if col_header in ("nan", "NaT", ""):
                col_header = f"Col {col_idx}"

            # Sample values from data rows
            samples = []
            for _, row in sample_rows.iterrows():
                v = str(row.iloc[col_idx]) if col_idx < len(row) else ""
                if v not in ("nan", "NaT", ""):
                    samples.append(v[:20])
            sample_text = " | ".join(samples[:3]) or "(empty)"

            # Determine saved or auto-guessed mapping
            saved_key = str(saved_mapping.get(str(col_idx), "__skip__"))
            if saved_key not in all_fields:
                saved_key = self._auto_guess_field(col_header, col_idx)
            saved_label = field_labels.get(saved_key, "── Skip Column ──")

            row_num = col_idx + 1
            ctk.CTkLabel(self.mapping_scroll,
                         text=f"[{col_idx}] {col_header[:28]}",
                         font=ctk.CTkFont(size=11),
                         anchor="w").grid(row=row_num, column=0, padx=8, pady=2, sticky="w")

            ctk.CTkLabel(self.mapping_scroll,
                         text=sample_text[:35],
                         font=ctk.CTkFont(size=10),
                         text_color="gray", anchor="w").grid(
                row=row_num, column=1, padx=8, pady=2, sticky="w")

            var = ctk.StringVar(value=saved_label)
            self._mapping_vars[col_idx] = var

            menu = ctk.CTkOptionMenu(self.mapping_scroll,
                                      values=dropdown_values,
                                      variable=var,
                                      width=200, height=28,
                                      font=ctk.CTkFont(size=11))
            menu.grid(row=row_num, column=2, padx=8, pady=2, sticky="w")

        # Add new custom field quick-button
        ctk.CTkButton(self.mapping_scroll,
                      text="➕ Add a new custom field",
                      height=28, fg_color="#8e44ad",
                      command=lambda: self.tab.set("➕ Custom Fields")).grid(
            row=len(header_row) + 2, column=0, columnspan=3,
            padx=8, pady=12, sticky="w")

    def _auto_guess_field(self, col_header, col_idx):
        """Auto-guess which field a column maps to."""
        h = col_header.upper().strip()
        guesses = [
            (["PRODUCT TYPE", "PRODUCT NAME", "DESCRIPTION", "MODEL NO", "MODEL", "FORM NAME", "PRODUCTS"], "product_name"),
            (["PRODUCT CODE", "BRAND", "COMPANY", "MAKE"], "company_name"),
            (["STOCK", "QTY", "QUANTITY", "P. QTY", "P.QTY"], "quantity"),
            (["PURCHASE RATE", "PURCHACE RATE", "PURCHSE", "PURCHASE", "BUY RATE", "1NO PURCHASE"], "purchase_price"),
            (["SALE RATE", "SALES RATE", "SELLING", "SELL RATE", "SALE PRICE"], "selling_price"),
            (["MRP"], "mrp"),
            (["SUPPLIER", "VENDOR"], "supplier"),
            (["LOW ALERT", "THRESHOLD", "MINIMUM"], "low_stock_threshold"),
        ]
        for keywords, field in guesses:
            if any(k in h for k in keywords):
                return field
        return "__skip__"

    def _build_preview(self, df_raw, hrow):
        """Show data preview in the Preview tab."""
        self.preview_tree.delete(*self.preview_tree.get_children())
        if hrow is None:
            return

        # Show raw rows starting from header
        display_df = df_raw.iloc[hrow:hrow + 51].fillna("")
        cols = [str(v) if str(v) not in ("nan", "NaT") else f"Col{i}"
                for i, v in enumerate(display_df.iloc[0])]
        self.preview_tree["columns"] = [str(i) for i in range(len(cols))]
        for i, c in enumerate(cols):
            self.preview_tree.heading(str(i), text=f"[{i}] {c[:18]}")
            self.preview_tree.column(str(i), width=110, anchor="w")

        for _, row in display_df.iloc[1:].iterrows():
            vals = [str(v)[:30] if str(v) not in ("nan", "NaT") else "" for v in row]
            self.preview_tree.insert("", "end", values=vals)

    # ── Mapping save/read ─────────────────────────────────────────────────────
    def _save_current_mapping(self):
        if not self._current_sheet:
            return
        mapping = {"__header_row__": self._header_row.get(self._current_sheet)}

        all_fields = {**KNOWN_FIELDS, **{k: {"label": v} for k, v in self._custom_fields.items()}}
        label_to_key = {v["label"]: k for k, v in all_fields.items()}
        label_to_key["── Skip Column ──"] = "__skip__"

        for col_idx, var in self._mapping_vars.items():
            chosen_label = var.get()
            field_key = label_to_key.get(chosen_label, "__skip__")
            mapping[str(col_idx)] = field_key

        self._saved_mappings[self._current_sheet] = mapping
        self._save_mappings()
        self._msg(f"✅ Mapping saved for '{self._current_sheet}'", "green")

    def _get_mapping_for_sheet(self, sheet_name):
        """Returns {col_idx_int: field_key}."""
        saved = self._saved_mappings.get(sheet_name, {})
        result = {}
        for k, v in saved.items():
            if k == "__header_row__":
                continue
            try:
                result[int(k)] = v
            except:
                pass
        return result

    # ── Import ────────────────────────────────────────────────────────────────
    def _import_sheet(self, sheet_name):
        if not sheet_name or sheet_name not in self._all_sheets:
            self._msg("⚠️ No sheet selected.", "orange")
            return

        # Auto-save current mapping first
        self._save_current_mapping()

        df_raw = self._all_sheets[sheet_name]
        hrow   = self._header_row.get(sheet_name)
        if hrow is None:
            try:
                hrow = int(self.hdr_row_var.get())
            except:
                messagebox.showwarning("Header Row", "Could not determine header row. Set it manually.")
                return

        mapping = self._get_mapping_for_sheet(sheet_name)
        default_cat = self.cat_var.get() or self._guess_category(sheet_name)

        result = self._do_import(df_raw, hrow, mapping, default_cat, sheet_name)

        msg = (f"Import: '{sheet_name}'\n\n"
               f"✅ Added  : {result['added']}\n"
               f"🔄 Updated: {result['updated']}\n"
               f"📄 Rows   : {result['total']}\n"
               f"❌ Errors : {len(result['errors'])}")
        if result["errors"]:
            msg += f"\n\nErrors (first 5):\n" + "\n".join(result["errors"][:5])
        messagebox.showinfo("Import Result", msg)

        if self.on_done:
            self.on_done()

    def _import_all(self):
        if not self._all_sheets:
            self._msg("⚠️ Open an Excel file first.", "orange")
            return

        # Save current mapping
        self._save_current_mapping()

        totals = {"added": 0, "updated": 0, "total": 0, "errors": []}
        for sheet_name in self._sheet_names:
            if sheet_name in self._skip_sheets:
                continue
            df_raw = self._all_sheets[sheet_name]
            hrow   = self._header_row.get(sheet_name, self._detect_header_row(df_raw, sheet_name))
            if hrow is None:
                totals["errors"].append(f"'{sheet_name}': No header row detected")
                continue
            mapping    = self._get_mapping_for_sheet(sheet_name)
            default_cat = self._guess_category(sheet_name)
            r = self._do_import(df_raw, hrow, mapping, default_cat, sheet_name)
            totals["added"]   += r["added"]
            totals["updated"] += r["updated"]
            totals["total"]   += r["total"]
            totals["errors"]  += r["errors"]

        msg = (f"Import ALL Complete!\n\n"
               f"✅ Added  : {totals['added']}\n"
               f"🔄 Updated: {totals['updated']}\n"
               f"📄 Rows   : {totals['total']}\n"
               f"❌ Errors : {len(totals['errors'])}")
        if totals["errors"]:
            msg += "\n\nFirst errors:\n" + "\n".join(totals["errors"][:8])
        messagebox.showinfo("All Sheets Imported", msg)
        if self.on_done:
            self.on_done()

    def _do_import(self, df_raw, hrow, mapping, default_cat, sheet_name):
        """Core import logic using the column mapping."""
        result = {"added": 0, "updated": 0, "total": 0, "errors": []}

        # Build reverse map: field_key → col_idx
        field_to_col = {}
        for col_idx, field_key in mapping.items():
            if field_key != "__skip__" and field_key:
                field_to_col[field_key] = col_idx

        data_rows = df_raw.iloc[hrow + 1:]

        for row_num, (_, row) in enumerate(data_rows.iterrows()):
            try:
                def get_val(field, default=""):
                    col = field_to_col.get(field)
                    if col is None or col >= len(row):
                        return default
                    v = row.iloc[col]
                    return "" if str(v) in ("nan", "NaT", "None") else v

                name = str(get_val("product_name", "")).strip()
                if not name or name.upper() in ("NAN", "NAT", "PRODUCT TYPE", "MODEL",
                                                 "DESCRIPTION", "PRODUCTS", "FORM NAME", ""):
                    continue

                # Append company name if present
                company = str(get_val("company_name", "")).strip()
                if company and company.upper() not in ("NAN", ""):
                    # Use company as prefix only if it adds info
                    if company.upper() not in name.upper():
                        name = f"{company} {name}".strip()

                category = str(get_val("category", default_cat)).strip()
                if not category or category.upper() in ("NAN", ""):
                    category = default_cat

                try:    qty = int(float(get_val("quantity", 0)))
                except: qty = 0

                try:    buy = float(get_val("purchase_price", 0))
                except: buy = 0.0

                try:    sell = float(get_val("selling_price", 0))
                except: sell = 0.0

                try:    mrp = float(get_val("mrp", sell or buy))
                except: mrp = sell or buy

                supplier  = str(get_val("supplier", "")).strip()
                try:    thr = int(float(get_val("low_stock_threshold", 3)))
                except: thr = 3

                # Collect custom field values
                custom_data = {}
                for field_key in self._custom_fields:
                    val = get_val(field_key, "")
                    if val != "":
                        custom_data[field_key] = str(val)

                result["total"] += 1

                existing = db.get_product_by_name(name)
                if existing:
                    db.update_stock_by_name(name, qty)
                    result["updated"] += 1
                else:
                    db.add_product(name, category, qty, buy, sell,
                                   supplier, thr, mrp, company)
                    result["added"] += 1

                # Store custom fields if any
                if custom_data:
                    self._save_custom_data(name, custom_data)

            except Exception as e:
                result["errors"].append(f"Row {row_num}: {str(e)[:60]}")

        return result

    def _save_custom_data(self, product_name, custom_data):
        """Persist custom field values in settings (keyed by product name)."""
        existing = cfg.get("product_custom_data", {})
        if not isinstance(existing, dict):
            existing = {}
        existing[product_name] = {**existing.get(product_name, {}), **custom_data}
        cfg.set("product_custom_data", existing)

    def _msg(self, text, color="white"):
        self.status_lbl.configure(text=text, text_color=color)
        self.after(4000, lambda: self.status_lbl.configure(text=""))
