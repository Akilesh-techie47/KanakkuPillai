"""
billing_page.py - Yuva Inventory System v3.3
Unified Billing Terminal: Full-screen look, keyboard navigation, customer info, 
discount entry, split Cash/UPI payments, bill number display, and sequence reset.
"""

import os
import subprocess
import sys
import logging
import customtkinter as ctk
from tkinter import ttk, messagebox
from datetime import datetime

import database as db
import settings_manager as cfg
from helpers import require_admin, session_user, is_session_admin
from invoice_generator import generate_cash_bill


class BillingPage(ctk.CTkFrame):
    def __init__(self, parent):
        super().__init__(parent, fg_color="transparent")
        self.cart = []
        self._show_purchase = (is_session_admin(self) and
                               bool(cfg.get("show_purchase_price", False)))
        self._selected_glass = None
        self.editing_bill_id = None  # Track if we are editing an existing bill
        
        self.grid_columnconfigure(0, weight=3, minsize=550)
        self.grid_columnconfigure(1, weight=2, minsize=400)
        self.grid_rowconfigure(0, weight=1)

        # Keyboard state machine tracking
        # States: "search", "product_list", "quantity", "payment_mode", 
        #         "amount_given", "cash_split", "upi_split", "discount", "end_bill"
        self.nav_state = "search"

        self._build_left()
        self._build_right()
        
        self._load_products_list()
        self._load_xerox_rate_card()
        
        # Initial stats
        self._update_bill_number_display()
        
        # Bind keyboard shortcuts at frame level using tkinter.Misc.bind_all to bypass CustomTkinter restriction
        import tkinter
        self._keyboard_seqs = ("<KeyPress-Up>", "<KeyPress-Down>", "<KeyPress-Left>",
                               "<KeyPress-Right>", "<KeyPress-Return>", "<KeyPress-Escape>")
        tkinter.Misc.bind_all(self, "<KeyPress-Up>", self._on_arrow_key)
        tkinter.Misc.bind_all(self, "<KeyPress-Down>", self._on_arrow_key)
        tkinter.Misc.bind_all(self, "<KeyPress-Left>", self._on_horizontal_arrow)
        tkinter.Misc.bind_all(self, "<KeyPress-Right>", self._on_horizontal_arrow)
        tkinter.Misc.bind_all(self, "<KeyPress-Return>", self._on_enter_key)
        tkinter.Misc.bind_all(self, "<KeyPress-Escape>", self._on_esc_key)
        self.bind("<Destroy>", self._unbind_keyboard_shortcuts)

        # Set initial focus
        
        # --- Shortcut initialization for Billing Page ---
        from shortcuts import ShortcutManager
        self.billing_shortcuts = ShortcutManager(self)
        # Escape closes the billing terminal
        self.billing_shortcuts.install('Escape', self._close_terminal, modifier='')
        # F5 refreshes the product list
        self.billing_shortcuts.install('F5', self._load_products_list, modifier='')
        # End shortcut initialization ---
        self.after(300, lambda: self._focus_state("search"))
    
    def _unbind_keyboard_shortcuts(self, _event=None):
        """Remove app-wide key bindings when this page is destroyed."""
        try:
            import tkinter
            for seq in self._keyboard_seqs:
                tkinter.Misc.unbind_all(self, seq)
        except Exception:
            pass

    # ── LEFT PANEL (60%) ──────────────────────────────────────────────────
    def _build_left(self):
        left = ctk.CTkFrame(self)
        left.grid(row=0, column=0, sticky="nsew", padx=(20, 6), pady=20)
        left.grid_columnconfigure(0, weight=1)
        left.grid_rowconfigure(2, weight=1)

        # Header Row
        header = ctk.CTkFrame(left, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", padx=14, pady=(12, 4))
        
        self.lbl_title_billing = ctk.CTkLabel(header, text="Sales Terminal", 
                                             font=ctk.CTkFont(size=20, weight="bold"))
        self.lbl_title_billing.pack(side="left")
        
        # Display Bill No
        self.lbl_bill_no = ctk.CTkLabel(header, text="Bill No: Loading...", 
                                        font=ctk.CTkFont(size=14, weight="bold"), 
                                        text_color="#3498db")
        self.lbl_bill_no.pack(side="left", padx=20)

        # Reset Counter Button
        btn_reset = ctk.CTkButton(header, text="Reset Counter", width=110, height=28,
                                  fg_color="#e67e22", hover_color="#d35400",
                                  font=ctk.CTkFont(size=11),
                                  command=self._open_reset_counter_dialog)
        btn_reset.pack(side="left", padx=5)

        # Close/Dashboard Button
        btn_close = ctk.CTkButton(header, text="Close Terminal", width=110, height=28,
                                  fg_color="#c0392b", hover_color="#a93226",
                                  font=ctk.CTkFont(size=11),
                                  command=self._close_terminal)
        btn_close.pack(side="right")

        # Tabs View
        self.tabs = ctk.CTkTabview(left, corner_radius=8)
        self.tabs.grid(row=2, column=0, sticky="nsew", padx=14, pady=(4, 10))
        for name in ("Products", "Xerox/Print", "Recharge", "Service"):
            self.tabs.add(name)
            
        self._build_products_tab(self.tabs.tab("Products"))
        self._build_xerox_tab(self.tabs.tab("Xerox/Print"))
        self._build_recharge_tab(self.tabs.tab("Recharge"))
        self._build_service_tab(self.tabs.tab("Service"))

    # ── PRODUCTS TAB ──────────────────────────────────────────────────────
    def _build_products_tab(self, parent):
        parent.grid_columnconfigure(0, weight=1)
        parent.grid_rowconfigure(2, weight=1)

        # Row 0: ID Search (Primary)
        id_row = ctk.CTkFrame(parent, fg_color="transparent")
        id_row.grid(row=0, column=0, sticky="ew", padx=8, pady=(8, 2))
        id_row.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(id_row, text="🔢 ID:",
                     font=ctk.CTkFont(size=13, weight="bold")).grid(row=0, column=0, padx=(0, 6))
        self.search_id_var = ctk.StringVar()
        self.search_id_var.trace_add("write", lambda *_: self._load_products_list())
        self.search_id_entry = ctk.CTkEntry(id_row, textvariable=self.search_id_var, height=34,
                                            placeholder_text="Search by Product ID (primary)...",
                                            font=ctk.CTkFont(size=13))
        self.search_id_entry.grid(row=0, column=1, sticky="ew", padx=(0, 8))

        # Row 1: Name/Code Search (Secondary) + Category
        search = ctk.CTkFrame(parent, fg_color="transparent")
        search.grid(row=1, column=0, sticky="ew", padx=8, pady=(2, 4))
        search.grid_columnconfigure(1, weight=1)
        search.grid_columnconfigure(3, weight=1)
        
        ctk.CTkLabel(search, text="🔍 Name:").grid(row=0, column=0, padx=(0, 4))
        self.search_name = ctk.StringVar()
        self.search_name.trace_add("write", lambda *_: self._load_products_list())
        
        self.search_entry = ctk.CTkEntry(search, textvariable=self.search_name, height=32,
                                         placeholder_text="Search by name or code (secondary)...")
        self.search_entry.grid(row=0, column=1, sticky="ew", padx=(0, 8))
        
        ctk.CTkLabel(search, text="Category:").grid(row=0, column=2, padx=(0, 4))
        self.product_category = ctk.StringVar(value="All")
        ctk.CTkOptionMenu(search, values=["All"] + db.get_categories(),
                          variable=self.product_category,
                          command=lambda _: self._load_products_list()).grid(row=0, column=3, sticky="ew")

        # Products Tree
        frame = ctk.CTkFrame(parent)
        frame.grid(row=2, column=0, sticky="nsew", padx=8, pady=4)
        frame.grid_columnconfigure(0, weight=1)
        frame.grid_rowconfigure(0, weight=1)
        
        cols = ("ID", "Name", "Category", "Stock", "Sell")
        self.prod_tree = ttk.Treeview(frame, columns=cols, show="headings", height=14)
        for col, w in zip(cols, [58, 230, 130, 65, 80]):
            self.prod_tree.heading(col, text=col)
            self.prod_tree.column(col, width=w, anchor="w" if col == "Name" else "center")
            
        vsb = ttk.Scrollbar(frame, orient="vertical", command=self.prod_tree.yview)
        self.prod_tree.configure(yscrollcommand=vsb.set)
        self.prod_tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        self.prod_tree.bind("<Double-1>", lambda _e: self._add_product_to_cart())

        # Qty Input
        add = ctk.CTkFrame(parent, fg_color="transparent")
        add.grid(row=3, column=0, sticky="ew", padx=8, pady=(4, 8))
        ctk.CTkLabel(add, text="Qty:").pack(side="left")
        
        self.qty_entry = ctk.CTkEntry(add, width=70, height=32)
        self.qty_entry.insert(0, "1")
        self.qty_entry.pack(side="left", padx=(4, 8))
        
        self.btn_add_cart = ctk.CTkButton(add, text="+ Add to Bill (Enter)", width=160, height=32,
                                          fg_color="#27ae60", hover_color="#219a52",
                                          command=self._add_product_to_cart)
        self.btn_add_cart.pack(side="left")
        
        ctk.CTkLabel(add, text="Use arrow keys & Enter to confirm", font=ctk.CTkFont(size=10), text_color="gray").pack(side="left", padx=8)

    # ── XEROX TAB ─────────────────────────────────────────────────────────
    def _build_xerox_tab(self, parent):
        parent.grid_columnconfigure(0, weight=1)
        parent.grid_rowconfigure(3, weight=1)
        
        form = ctk.CTkFrame(parent, corner_radius=10, border_width=1, border_color="gray40")
        form.grid(row=0, column=0, sticky="ew", padx=12, pady=(12, 6))
        form.grid_columnconfigure(1, weight=1)

        self.xerox_service_var = ctk.StringVar()
        ctk.CTkLabel(form, text="Work Type:").grid(row=0, column=0, sticky="w", padx=10, pady=8)
        self.xerox_menu = ctk.CTkOptionMenu(form, values=["Loading..."], variable=self.xerox_service_var)
        self.xerox_menu.grid(row=0, column=1, sticky="ew", padx=8, pady=8)
        
        self.xerox_qty = self._labeled_entry(form, "Qty:", 1, "1")
        self.xerox_amount = self._labeled_entry(form, "Rate/Amount:", 2, "")
        self.xerox_desc = self._labeled_entry(form, "Description:", 3, "")
        
        self.btn_xerox_add = ctk.CTkButton(form, text="+ Add Xerox/Print to Bill", height=34,
                                           fg_color="#2980b9", hover_color="#2471a3",
                                           command=self._add_xerox_to_cart)
        self.btn_xerox_add.grid(row=4, column=0, columnspan=2, sticky="ew", padx=10, pady=(2, 10))

        # Rate Card
        ctk.CTkLabel(parent, text="Rate Card", font=ctk.CTkFont(size=12, weight="bold")).grid(
            row=1, column=0, sticky="w", padx=12, pady=(8, 2))
        frame = ctk.CTkFrame(parent)
        frame.grid(row=3, column=0, sticky="nsew", padx=12, pady=(0, 10))
        frame.grid_columnconfigure(0, weight=1)
        frame.grid_rowconfigure(0, weight=1)
        
        cols = ("Service", "Type", "Rate", "Unit")
        self.xerox_tree = ttk.Treeview(frame, columns=cols, show="headings", height=7)
        for col, w in zip(cols, [220, 90, 80, 100]):
            self.xerox_tree.heading(col, text=col)
            self.xerox_tree.column(col, width=w, anchor="w" if col == "Service" else "center")
        self.xerox_tree.grid(row=0, column=0, sticky="nsew")
        self.xerox_tree.bind("<Double-1>", lambda _e: self._pick_xerox_rate())

    # ── RECHARGE TAB ──────────────────────────────────────────────────────
    def _build_recharge_tab(self, parent):
        parent.grid_columnconfigure(0, weight=1)
        
        form = ctk.CTkFrame(parent, corner_radius=10, border_width=1, border_color="gray40")
        form.grid(row=0, column=0, sticky="ew", padx=12, pady=14)
        form.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(form, text="Provider:").grid(row=0, column=0, sticky="w", padx=10, pady=8)
        self.recharge_provider = ctk.StringVar(value="Jio")
        ctk.CTkOptionMenu(form, values=["Jio", "Airtel", "Vi", "BSNL", "DTH", "Other"], variable=self.recharge_provider).grid(
            row=0, column=1, sticky="ew", padx=8, pady=8)
            
        self.recharge_mobile = self._labeled_entry(form, "Mobile No.:", 1, "")
        self.recharge_amount = self._labeled_entry(form, "Amount:", 2, "")
        self.recharge_commission = self._labeled_entry(form, "Commission:", 3, "0")
        
        self.btn_recharge_add = ctk.CTkButton(form, text="+ Add Recharge to Bill", height=34,
                                             fg_color="#8e44ad", hover_color="#7d3c98",
                                             command=self._add_recharge_to_cart)
        self.btn_recharge_add.grid(row=4, column=0, columnspan=2, sticky="ew", padx=10, pady=(2, 10))

    # ── SERVICE TAB ───────────────────────────────────────────────────────
    def _build_service_tab(self, parent):
        parent.grid_columnconfigure(0, weight=1)
        parent.grid_rowconfigure(1, weight=1)

        form = ctk.CTkFrame(parent, corner_radius=10, border_width=1, border_color="gray40")
        form.grid(row=0, column=0, sticky="ew", padx=12, pady=(10, 6))
        form.grid_columnconfigure(1, weight=1)
        
        self.service_device = self._labeled_entry(form, "Device Name:", 0, "")
        self.service_issue = self._labeled_entry(form, "Issue / Work:", 1, "")
        self.service_amount = self._labeled_entry(form, "Amount:", 2, "")
        self.service_qty = self._labeled_entry(form, "Qty:", 3, "1")

        quick = ctk.CTkFrame(form, fg_color="transparent")
        quick.grid(row=4, column=0, columnspan=2, sticky="ew", padx=10, pady=(0, 6))
        for name in ("Display", "Battery", "Software", "Charging Port",
                     "Cleaning", "Speaker", "Mic", "Camera", "Unlock"):
            ctk.CTkButton(quick, text=name, width=86, height=26,
                          fg_color="#566573", hover_color="#495863",
                          command=lambda n=name: self._quick_service(n)).pack(side="left", padx=2, pady=2)

        self.btn_service_add = ctk.CTkButton(form, text="+ Add Service to Bill", height=34,
                                             fg_color="#16a085", hover_color="#138d75",
                                             command=self._add_service_to_cart)
        self.btn_service_add.grid(row=5, column=0, columnspan=2, sticky="ew", padx=10, pady=(0, 10))

        # Tempered Glass Section (under service)
        glass = ctk.CTkFrame(parent, corner_radius=10, border_width=1, border_color="gray40")
        glass.grid(row=1, column=0, sticky="nsew", padx=12, pady=(4, 10))
        glass.grid_columnconfigure(0, weight=1)
        glass.grid_rowconfigure(2, weight=1)

        ctk.CTkLabel(glass, text="🔲 Tempered Glass — Search Mobile Model", font=ctk.CTkFont(size=13, weight="bold")).grid(
            row=0, column=0, sticky="w", padx=10, pady=(8, 2))

        top = ctk.CTkFrame(glass, fg_color="transparent")
        top.grid(row=1, column=0, sticky="ew", padx=10, pady=4)
        top.grid_columnconfigure(0, weight=1)
        self.glass_model = ctk.StringVar()
        self.glass_model.trace_add("write", lambda *_: self._search_glass())
        
        ctk.CTkEntry(top, textvariable=self.glass_model, height=30,
                     placeholder_text="e.g. Samsung A15, Redmi Note 10").grid(row=0, column=0, sticky="ew", padx=(0, 8))
        ctk.CTkButton(top, text="Search", width=80, command=self._search_glass).grid(row=0, column=1)

        frame = ctk.CTkFrame(glass)
        frame.grid(row=2, column=0, sticky="nsew", padx=10, pady=4)
        frame.grid_columnconfigure(0, weight=1)
        frame.grid_rowconfigure(0, weight=1)
        
        cols = ("Glass", "Number", "Stock", "Price", "Supplier")
        self.glass_tree = ttk.Treeview(frame, columns=cols, show="headings", height=5)
        for col, w in zip(cols, [190, 80, 55, 75, 100]):
            self.glass_tree.heading(col, text=col)
            self.glass_tree.column(col, width=w, anchor="w" if col in ("Glass", "Supplier") else "center")
            
        self.glass_tree.tag_configure("out", foreground="#c0392b")
        self.glass_tree.grid(row=0, column=0, sticky="nsew")
        self.glass_tree.bind("<<TreeviewSelect>>", self._on_glass_select)
        self.glass_tree.bind("<Double-1>", lambda _e: self._add_glass_to_cart())

        add_g = ctk.CTkFrame(glass, fg_color="transparent")
        add_g.grid(row=3, column=0, sticky="ew", padx=10, pady=(2, 8))
        ctk.CTkLabel(add_g, text="Qty:").pack(side="left")
        
        self.glass_qty = ctk.CTkEntry(add_g, width=60, height=30)
        self.glass_qty.insert(0, "1")
        self.glass_qty.pack(side="left", padx=(4, 8))
        
        self.glass_add_btn = ctk.CTkButton(add_g, text="+ Add Tempered Glass", width=170, height=30,
                                           fg_color="#d35400", hover_color="#ba4a00",
                                           command=self._add_glass_to_cart, state="disabled")
        self.glass_add_btn.pack(side="left")
        
        self.glass_status = ctk.CTkLabel(add_g, text="", font=ctk.CTkFont(size=11))
        self.glass_status.pack(side="left", padx=8)

    # ── RIGHT PANEL (40%) ─────────────────────────────────────────────────
    def _build_right(self):
        right = ctk.CTkFrame(self)
        right.grid(row=0, column=1, sticky="nsew", padx=(6, 20), pady=20)
        right.grid_columnconfigure(0, weight=1)
        right.grid_rowconfigure(2, weight=1)

        # ── 1. Customer Info ──
        cust_frame = ctk.CTkFrame(right, corner_radius=10, border_width=1, border_color="gray40")
        cust_frame.grid(row=0, column=0, sticky="ew", padx=10, pady=(10, 4))
        cust_frame.grid_columnconfigure((1, 3), weight=1)
        
        ctk.CTkLabel(cust_frame, text="Customer:", font=ctk.CTkFont(weight="bold")).grid(row=0, column=0, padx=8, pady=6, sticky="w")
        self.customer_entry = ctk.CTkEntry(cust_frame, height=28, placeholder_text="Walk-in Customer")
        self.customer_entry.grid(row=0, column=1, columnspan=3, padx=8, pady=6, sticky="ew")

        ctk.CTkLabel(cust_frame, text="Phone:").grid(row=1, column=0, padx=8, pady=6, sticky="w")
        self.customer_phone_entry = ctk.CTkEntry(cust_frame, height=28, placeholder_text="Phone number")
        self.customer_phone_entry.grid(row=1, column=1, padx=8, pady=6, sticky="ew")

        ctk.CTkLabel(cust_frame, text="Address:").grid(row=1, column=2, padx=8, pady=6, sticky="w")
        self.customer_address_entry = ctk.CTkEntry(cust_frame, height=28, placeholder_text="Customer Address")
        self.customer_address_entry.grid(row=1, column=3, padx=8, pady=6, sticky="ew")

        # ── 2. Cart Table Header ──
        hdr = ctk.CTkFrame(right, fg_color="transparent")
        hdr.grid(row=1, column=0, sticky="ew", padx=10, pady=(4, 2))
        ctk.CTkLabel(hdr, text="Cart Items", font=ctk.CTkFont(size=14, weight="bold")).pack(side="left")
        
        self._eye_btn = ctk.CTkButton(hdr, text="🙈 Buy Price Hidden", width=140, height=26,
                                      font=ctk.CTkFont(size=11),
                                      fg_color="#7f8c8d", hover_color="#6c7a7d",
                                      command=self._toggle_purchase_visibility)
        self._eye_btn.pack(side="right")

        # Cart Table
        cart_frame = ctk.CTkFrame(right)
        cart_frame.grid(row=2, column=0, sticky="nsew", padx=10, pady=4)
        cart_frame.grid_columnconfigure(0, weight=1)
        cart_frame.grid_rowconfigure(0, weight=1)
        
        self._all_cols = ("Type", "Item", "Qty", "Buy", "Price", "Subtotal", "Profit")
        self.cart_tree = ttk.Treeview(cart_frame, columns=self._all_cols, show="headings", height=12)
        self._apply_cart_columns()
        
        vsb = ttk.Scrollbar(cart_frame, orient="vertical", command=self.cart_tree.yview)
        self.cart_tree.configure(yscrollcommand=vsb.set)
        self.cart_tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        
        self.cart_tree.tag_configure("profit_row", foreground="#27ae60")
        self.cart_tree.tag_configure("loss_row", foreground="#e74c3c")

        # ── 3. Manual Cart / Item Discount & Remove ──
        item_actions = ctk.CTkFrame(right, fg_color="transparent")
        item_actions.grid(row=3, column=0, sticky="ew", padx=10, pady=4)
        
        ctk.CTkLabel(item_actions, text="Item Discount:").pack(side="left", padx=(0, 4))
        self.item_discount_val = ctk.CTkEntry(item_actions, width=60, height=28, placeholder_text="0")
        self.item_discount_val.pack(side="left", padx=2)
        
        self.item_discount_type = ctk.CTkOptionMenu(item_actions, values=["₹", "%"], width=50, height=28)
        self.item_discount_type.pack(side="left", padx=2)
        
        btn_apply_disc = ctk.CTkButton(item_actions, text="Apply", width=60, height=28,
                                       fg_color="#3498db", hover_color="#2980b9",
                                       command=self._apply_item_discount)
        btn_apply_disc.pack(side="left", padx=4)
        
        btn_remove = ctk.CTkButton(item_actions, text="🗑️ Remove", width=80, height=28,
                                   fg_color="#c0392b", hover_color="#a93226",
                                   command=self._remove_item)
        btn_remove.pack(side="right", padx=2)

        # ── 4. Totals & Payment ──
        totals = ctk.CTkFrame(right, corner_radius=10, border_width=1, border_color="gray40")
        totals.grid(row=4, column=0, sticky="ew", padx=10, pady=4)
        totals.grid_columnconfigure(1, weight=1)

        # Grand Total Visual Accent (Large bold font, high-contrast)
        ctk.CTkLabel(totals, text="GRAND TOTAL", font=ctk.CTkFont(size=14, weight="bold"), text_color="gray").grid(
            row=0, column=0, sticky="w", padx=14, pady=(10, 2))
            
        self.lbl_grand_total = ctk.CTkLabel(totals, text="0.00", 
                                            font=ctk.CTkFont(size=30, weight="bold"), 
                                            text_color="#2ecc71")
        self.lbl_grand_total.grid(row=0, column=1, sticky="e", padx=14, pady=(10, 2))

        # Basic Stats labels
        self.lbl_items_count = self._add_total_row(totals, "Total Items:", 1)
        self.lbl_profit_est = self._add_total_row(totals, "Estimated Profit:", 2, "#2ecc71")

        # Bill Discount
        ctk.CTkLabel(totals, text="Bill Discount:").grid(row=3, column=0, sticky="w", padx=14, pady=4)
        disc_frame = ctk.CTkFrame(totals, fg_color="transparent")
        disc_frame.grid(row=3, column=1, sticky="e", padx=14, pady=4)
        
        self.bill_discount_entry = ctk.CTkEntry(disc_frame, width=70, height=26, placeholder_text="0")
        self.bill_discount_entry.pack(side="left", padx=2)
        self.bill_discount_entry.bind("<KeyRelease>", lambda e: self._refresh_cart())
        
        self.bill_discount_type_var = ctk.StringVar(value="Fixed")
        self.bill_discount_type = ctk.CTkOptionMenu(disc_frame, values=["Fixed", "Percentage"], 
                                                     variable=self.bill_discount_type_var,
                                                     width=100, height=26,
                                                     command=lambda _: self._refresh_cart())
        self.bill_discount_type.pack(side="left", padx=2)

        # Payment Split Panel
        pay_frame = ctk.CTkFrame(totals, fg_color="transparent")
        pay_frame.grid(row=4, column=0, columnspan=2, sticky="ew", padx=10, pady=6)
        
        ctk.CTkLabel(pay_frame, text="Payment Mode:", font=ctk.CTkFont(weight="bold")).pack(side="left", padx=(4, 10))
        self.payment_var = ctk.StringVar(value="Cash")
        
        self.pay_cash_rb = ctk.CTkRadioButton(pay_frame, text="Cash", variable=self.payment_var, value="Cash", command=self._on_payment_mode_change)
        self.pay_cash_rb.pack(side="left", padx=5)
        
        self.pay_upi_rb = ctk.CTkRadioButton(pay_frame, text="📲 UPI", variable=self.payment_var, value="UPI", command=self._on_payment_mode_change)
        self.pay_upi_rb.pack(side="left", padx=5)
        
        self.pay_both_rb = ctk.CTkRadioButton(pay_frame, text="💵+📲 Both", variable=self.payment_var, value="Cash+UPI", command=self._on_payment_mode_change)
        self.pay_both_rb.pack(side="left", padx=5)

        # Split Input Frame
        self.split_frame = ctk.CTkFrame(totals, fg_color="transparent")
        self.split_frame.grid(row=5, column=0, columnspan=2, sticky="ew", padx=14, pady=4)
        self.split_frame.grid_columnconfigure((1, 3), weight=1)
        
        self.lbl_cash_split = ctk.CTkLabel(self.split_frame, text="Cash:")
        self.lbl_cash_split.grid(row=0, column=0, padx=2)
        self.cash_split_entry = ctk.CTkEntry(self.split_frame, height=26)
        self.cash_split_entry.grid(row=0, column=1, padx=4, sticky="ew")
        self.cash_split_entry.bind("<KeyRelease>", lambda e: self._update_change_calculation())
        
        self.lbl_upi_split = ctk.CTkLabel(self.split_frame, text="UPI:")
        self.lbl_upi_split.grid(row=0, column=2, padx=2)
        self.upi_split_entry = ctk.CTkEntry(self.split_frame, height=26)
        self.upi_split_entry.grid(row=0, column=3, padx=4, sticky="ew")
        self.upi_split_entry.bind("<KeyRelease>", lambda e: self._update_change_calculation())

        # Cash Given & Change
        self.cash_given_frame = ctk.CTkFrame(totals, fg_color="transparent")
        self.cash_given_frame.grid(row=6, column=0, columnspan=2, sticky="ew", padx=14, pady=4)
        self.cash_given_frame.grid_columnconfigure(1, weight=1)
        
        self.lbl_cash_given = ctk.CTkLabel(self.cash_given_frame, text="Amount Given:")
        self.lbl_cash_given.grid(row=0, column=0, padx=2, sticky="w")
        self.amount_given_entry = ctk.CTkEntry(self.cash_given_frame, height=26)
        self.amount_given_entry.grid(row=0, column=1, padx=4, sticky="ew")
        self.amount_given_entry.bind("<KeyRelease>", lambda e: self._update_change_calculation())

        # Change Display Row
        self.change_row = ctk.CTkFrame(totals, fg_color="transparent")
        self.change_row.grid(row=7, column=0, columnspan=2, sticky="ew", padx=14, pady=4)
        self.lbl_change_due = ctk.CTkLabel(self.change_row, text="Change Due: 0.00", 
                                           font=ctk.CTkFont(size=14, weight="bold"), text_color="#f1c40f")
        self.lbl_change_due.pack(side="left")

        # Hide initially, only show depending on payment mode selection
        self.split_frame.grid_remove()
        self.cash_given_frame.grid_show = lambda: self.cash_given_frame.grid(row=6, column=0, columnspan=2, sticky="ew", padx=14, pady=4)

        # ── 5. Actions Panel ──
        act_panel = ctk.CTkFrame(right, fg_color="transparent")
        act_panel.grid(row=5, column=0, sticky="ew", padx=10, pady=(6, 2))
        act_panel.grid_columnconfigure((0, 1), weight=1)
        
        ctk.CTkButton(act_panel, text="🧹 Clear All", height=32,
                      fg_color="#7f8c8d", hover_color="#6c7a7d",
                      command=self._clear_cart).grid(row=0, column=0, padx=3, sticky="ew")
                      
        self.end_bill_btn = ctk.CTkButton(act_panel, text="SAVE & PRINT (Enter)", height=44,
                                          font=ctk.CTkFont(size=14, weight="bold"),
                                          fg_color="#1a5276", hover_color="#154360",
                                          command=self._end_bill)
        self.end_bill_btn.grid(row=1, column=0, columnspan=2, padx=3, pady=(6, 0), sticky="ew")

        # Status Line
        self.status_lbl = ctk.CTkLabel(right, text="", font=ctk.CTkFont(size=11))
        self.status_lbl.grid(row=6, column=0, pady=(2, 2))
        
        # Helper to toggle inputs based on default "Cash" payment mode
        self._on_payment_mode_change()

    def _add_total_row(self, parent, label, r, color="white"):
        ctk.CTkLabel(parent, text=label, font=ctk.CTkFont(size=11), text_color="gray").grid(row=r, column=0, sticky="w", padx=14, pady=2)
        lbl = ctk.CTkLabel(parent, text="0", font=ctk.CTkFont(size=13, weight="bold"), text_color=color)
        lbl.grid(row=r, column=1, sticky="e", padx=14, pady=2)
        return lbl

    # ── CUSTOM DIALOG FOR RESETTING COUNTER ──────────────────────────────
    def _open_reset_counter_dialog(self):
        if not require_admin(self, "reset bill counters"):
            return
        d = ctk.CTkToplevel(self)
        d.title("Reset Bill Counter")
        d.geometry("340x220")
        d.resizable(False, False)
        d.grab_set()  # Focus locks on this window
        d.focus()

        ctk.CTkLabel(d, text="Reset Yearly Bill Counter", font=ctk.CTkFont(size=15, weight="bold")).pack(pady=10)
        
        form = ctk.CTkFrame(d, fg_color="transparent")
        form.pack(pady=5, padx=20, fill="x")
        form.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(form, text="Year (YYYY):").grid(row=0, column=0, padx=10, pady=8, sticky="w")
        year_ent = ctk.CTkEntry(form)
        year_ent.grid(row=0, column=1, padx=10, pady=8, sticky="ew")
        year_ent.insert(0, datetime.now().strftime("%Y"))

        ctk.CTkLabel(form, text="Start Counter At:").grid(row=1, column=0, padx=10, pady=8, sticky="w")
        start_ent = ctk.CTkEntry(form)
        start_ent.grid(row=1, column=1, padx=10, pady=8, sticky="ew")
        start_ent.insert(0, "0")  # Resets to 0, so the next bill will be 1

        def confirm_reset():
            yr = year_ent.get().strip()
            st = start_ent.get().strip()
            if not yr.isdigit() or len(yr) != 4:
                return messagebox.showerror("Error", "Please enter a valid 4-digit year.", parent=d)
            if not st.isdigit():
                return messagebox.showerror("Error", "Start counter must be an integer.", parent=d)
            
            confirm = messagebox.askyesno("Confirm Reset", 
                                          f"Are you sure you want to reset the bill sequence for {yr} to {st}?",
                                          parent=d)
            if confirm:
                if db.reset_bill_counter(yr, int(st)):
                    messagebox.showinfo("Success", f"Sequence for year {yr} reset to {st}.", parent=d)
                    self._update_bill_number_display()
                    d.destroy()
                else:
                    messagebox.showerror("Error", "Failed to reset sequence in database.", parent=d)

        btn_row = ctk.CTkFrame(d, fg_color="transparent")
        btn_row.pack(pady=15)
        ctk.CTkButton(btn_row, text="Confirm Reset", fg_color="#e67e22", hover_color="#d35400", command=confirm_reset).pack(side="left", padx=5)
        ctk.CTkButton(btn_row, text="Cancel", fg_color="#7f8c8d", hover_color="#6c7a7d", command=d.destroy).pack(side="left", padx=5)

    def _close_terminal(self):
        # Redirect to Dashboard Home
        app = self.winfo_toplevel()
        if hasattr(app, "_navigate"):
            app._navigate("dashboard")

    # ── VALUES & LOGIC ───────────────────────────────────────────────────
    def _labeled_entry(self, parent, label, row, default=""):
        ctk.CTkLabel(parent, text=label).grid(row=row, column=0, sticky="w", padx=10, pady=6)
        ent = ctk.CTkEntry(parent, height=30)
        ent.grid(row=row, column=1, sticky="ew", padx=8, pady=6)
        if default:
            ent.insert(0, default)
        return ent

    def _apply_cart_columns(self):
        # Settings are a preference, never permission. Re-check live role.
        admin = is_session_admin(self)
        if not admin:
            self._show_purchase = False
        self._eye_btn.configure(state="normal" if admin else "disabled",
                                text="Buy Price Visible" if self._show_purchase else "Buy Price Hidden",
                                fg_color="#c0392b" if self._show_purchase else "#7f8c8d")
        visible = self._all_cols if self._show_purchase else ("Type", "Item", "Qty", "Price", "Subtotal")
        self.cart_tree["displaycolumns"] = visible
        widths = {"Type": 80, "Item": 160, "Qty": 40, "Buy": 70, "Price": 70, "Subtotal": 80, "Profit": 70}
        for col in self._all_cols:
            self.cart_tree.heading(col, text=col)
            self.cart_tree.column(col, width=widths.get(col, 70), minwidth=35,
                                  anchor="w" if col == "Item" else "center", stretch=True)

    def _toggle_purchase_visibility(self):
        # S12 fix: only admins may reveal buy price / profit columns.
        if not require_admin(self, "toggle buy-price visibility"):
            return
        self._show_purchase = not self._show_purchase
        if self._show_purchase:
            self._eye_btn.configure(text="👁 Buy Price Visible", fg_color="#c0392b")
        else:
            self._eye_btn.configure(text="🙈 Buy Price Hidden", fg_color="#7f8c8d")
        self._apply_cart_columns()
        self._refresh_cart()

    def _update_bill_number_display(self):
        # Fetch mock next bill number for current year
        yr = datetime.now().strftime("%Y")
        conn = db.get_connection()
        row = db._one(conn, "SELECT last_number FROM bill_counters WHERE year=?", (yr,))
        conn.close()
        last_num = row["last_number"] if row else 0
        self.lbl_bill_no.configure(text=f"Next Bill No: {yr}-{last_num + 1}")

    def _load_products_list(self, *_):
        if not hasattr(self, "prod_tree"):
            return
        self.prod_tree.delete(*self.prod_tree.get_children())
        search_txt = self.search_name.get().strip()
        search_id = self.search_id_var.get().strip() if hasattr(self, "search_id_var") else ""
        
        # Requirement: The products should NOT be shown by default when both searches are empty!
        if not search_txt and not search_id:
            return

        products = db.get_all_products(search=search_txt, category=self.product_category.get(),
                                       search_id=search_id)
        for p in products:
            display_id = p.get("display_id") or p.get("id")
            self.prod_tree.insert("", "end", iid=str(p["id"]),
                                  values=(display_id, p["name"], p.get("category", ""), 
                                          p.get("quantity", 0), f"₹{p.get('selling_price', 0):.2f}"))

    def _load_xerox_rate_card(self):
        if not hasattr(self, "xerox_tree"):
            return
        self.xerox_tree.delete(*self.xerox_tree.get_children())
        services = db.get_all_xerox_services()
        labels = []
        self._xerox_rates = {}
        for svc in services:
            label = f"{svc['service_name']} (₹{svc['rate']:.2f}/{svc.get('unit','unit')})"
            labels.append(label)
            self._xerox_rates[label] = svc
            self.xerox_tree.insert("", "end", iid=str(svc["id"]),
                                   values=(svc["service_name"], svc.get("service_type", ""),
                                           f"₹{svc['rate']:.2f}", svc.get("unit", "")))
        if labels:
            self.xerox_menu.configure(values=labels)
            self.xerox_service_var.set(labels[0])
            self.xerox_amount.delete(0, "end")
            self.xerox_amount.insert(0, str(services[0]["rate"]))

    def _pick_xerox_rate(self):
        sel = self.xerox_tree.selection()
        if not sel:
            return
        svc = next((s for s in db.get_all_xerox_services() if str(s["id"]) == sel[0]), None)
        if not svc:
            return
        label = f"{svc['service_name']} (₹{svc['rate']:.2f}/{svc.get('unit','unit')})"
        self.xerox_service_var.set(label)
        self.xerox_amount.delete(0, "end")
        self.xerox_amount.insert(0, str(svc["rate"]))

    def _search_glass(self, *_):
        self.glass_tree.delete(*self.glass_tree.get_children())
        self._selected_glass = None
        if hasattr(self, "glass_add_btn"):
            self.glass_add_btn.configure(state="disabled")
        model = self.glass_model.get().strip()
        results = db.find_glass_by_model(model) if model else []
        for g in results:
            tag = "out" if g.get("quantity", 0) <= 0 else ""
            self.glass_tree.insert("", "end", iid=str(g["id"]),
                                   values=(g["glass_name"], g.get("glass_number", ""), g.get("quantity", 0),
                                           f"₹{g.get('selling_price', 0):.2f}", g.get("supplier", "")),
                                   tags=(tag,))
        self.glass_status.configure(
            text=(f"{len(results)} compatible glass found" if results else "Search mobile model to find compatible glass"),
            text_color="gray")

    def _on_glass_select(self, _event=None):
        sel = self.glass_tree.selection()
        self._selected_glass = db.get_glass_by_id(int(sel[0])) if sel else None
        if self._selected_glass and self._selected_glass.get("quantity", 0) <= 0:
            self.glass_status.configure(text="Out of Stock", text_color="red")
            self.glass_add_btn.configure(state="disabled")
        elif self._selected_glass:
            self.glass_qty.delete(0, "end")
            self.glass_qty.insert(0, "1")
            self.glass_status.configure(
                text=f"{self._selected_glass['glass_name']} | Stock {self._selected_glass.get('quantity', 0)} | ₹{self._selected_glass.get('selling_price', 0):.2f}",
                text_color="green")
            self.glass_add_btn.configure(state="normal")
        else:
            self.glass_status.configure(text="", text_color="white")
            self.glass_add_btn.configure(state="disabled")

    def _as_int(self, entry, default=1):
        try:
            return max(1, int(float(entry.get())))
        except:
            return default

    def _as_float(self, entry, default=0.0):
        try:
            return max(0.0, float(entry.get()))
        except:
            return default

    def _on_payment_mode_change(self):
        mode = self.payment_var.get()
        if mode == "Cash+UPI":
            # Show split entry fields
            self.split_frame.grid()
            self.cash_given_frame.grid_remove()
            
            # Autocopy total to split cash to assist user
            total_val = self._calculate_current_cart_total()
            self.cash_split_entry.delete(0, "end")
            self.cash_split_entry.insert(0, f"{total_val:.2f}")
            self.upi_split_entry.delete(0, "end")
            self.upi_split_entry.insert(0, "0.00")
        elif mode == "Cash":
            self.split_frame.grid_remove()
            self.cash_given_frame.grid_show()
        else:  # UPI is exact
            self.split_frame.grid_remove()
            self.cash_given_frame.grid_remove()
            self.amount_given_entry.delete(0, "end")
            
        self._update_change_calculation()

    def _calculate_current_cart_total(self):
        total = 0.0
        for item in self.cart:
            total += item["selling_price"] * item["quantity"]
        
        # Apply discount
        disc_val = self._as_float(self.bill_discount_entry, 0.0)
        disc_type = self.bill_discount_type_var.get()
        if disc_type == "Percentage":
            total -= total * (disc_val / 100.0)
        else:
            total -= disc_val
            
        return max(0.0, total)

    def _update_change_calculation(self):
        total = self._calculate_current_cart_total()
        mode = self.payment_var.get()
        
        change = 0.0
        if mode == "Cash":
            given = self._as_float(self.amount_given_entry, 0.0)
            change = max(0.0, given - total)
        elif mode == "Cash+UPI":
            given_cash = self._as_float(self.cash_split_entry, 0.0)
            given_upi = self._as_float(self.upi_split_entry, 0.0)
            change = max(0.0, (given_cash + given_upi) - total)
            
        self.lbl_change_due.configure(text=f"Change Due: ₹{change:,.2f}")

    # ── CART MANAGEMENT ───────────────────────────────────────────────────
    def _append_cart(self, item, merge_stock_items=True):
        key = (item.get("item_type"), item.get("product_id"), item.get("product_name"), item.get("selling_price"), item.get("lot_id"))
        if merge_stock_items:
            for existing in self.cart:
                ekey = (existing.get("item_type"), existing.get("product_id"), existing.get("product_name"), existing.get("selling_price"), existing.get("lot_id"))
                if ekey == key:
                    existing["quantity"] += item["quantity"]
                    self._refresh_cart()
                    return
        self.cart.append(item)
        self._refresh_cart()

    def _add_product_to_cart(self):
        sel = self.prod_tree.selection()
        if not sel:
            return self._msg("Select a product first.", "orange")
        qty = self._as_int(self.qty_entry)
        prod = db.get_product_by_id(int(sel[0]))
        if not prod:
            return self._msg("Product not found.", "orange")
            
        already = sum(i["quantity"] for i in self.cart if i.get("item_type") == "product" and i.get("product_id") == prod["id"])
        
        # If we are editing, we fetch original qty from the database and add it back for validation check
        orig_qty = 0
        if self.editing_bill_id:
            old_item = next((item for item in db.get_bill_items(self.editing_bill_id) 
                             if item.get("item_type") == "product" and item.get("product_id") == prod["id"]), None)
            if old_item:
                orig_qty = old_item["quantity"]

        if prod.get("quantity", 0) + orig_qty < already + qty:
            return self._msg(f"Only {prod.get('quantity', 0) + orig_qty} in stock.", "red")

        import inventory_tracking as tracking
        from contextlib import closing
        from tkinter import simpledialog
        lot_id = None
        with closing(db.get_connection()) as conn:
            tracked = tracking.mode(conn, prod["id"])
            lots = tracking.available(conn, prod["id"]) if tracked else []
        if tracked:
            if self.editing_bill_id:
                return self._msg("Cancel and reissue tracked bills.", "orange")
            choices = "\n".join(f"{lot['label']} ({lot['quantity']})" for lot in lots)
            label = simpledialog.askstring("Select stock lot", "Enter the exact label:\n" + choices, parent=self)
            if label is None:
                return
            lot = next((lot for lot in lots if lot["label"].casefold() == label.strip().casefold()), None)
            used = sum(i["quantity"] for i in self.cart if i.get("lot_id") == (lot or {}).get("id"))
            if not lot or used + qty > lot["quantity"]:
                return self._msg("Selected lot has insufficient stock.", "red")
            lot_id = lot["id"]
            
        self._append_cart({
            "item_type": "product",
            "source_table": "products",
            "product_id": prod["id"],
            "product_code": prod.get("product_code", ""),
            "product_name": prod["name"],
            "category": prod.get("category", ""),
            "quantity": qty,
            "lot_id": lot_id,
            "purchase_price": float(prod.get("purchase_price", 0)),
            "selling_price": float(prod.get("selling_price", 0)),
            "mrp": float(prod.get("mrp", 0) or prod.get("selling_price", 0)),
        })
        self._msg("✅ Added to cart.", "green")
        # Return focus to search for rapid entry
        self.search_entry.delete(0, "end")
        self._focus_state("search")

    def _add_xerox_to_cart(self):
        label = self.xerox_service_var.get()
        svc = self._xerox_rates.get(label, {})
        qty = self._as_int(self.xerox_qty)
        rate = self._as_float(self.xerox_amount, float(svc.get("rate", 0)))
        name = self.xerox_desc.get().strip() or svc.get("service_name") or "Xerox/Print"
        self._append_cart({
            "item_type": "xerox",
            "source_table": "xerox_services",
            "product_id": int(svc.get("id", 0) or 0),
            "product_name": name,
            "category": svc.get("service_type", "Xerox/Print"),
            "quantity": qty,
            "purchase_price": 0.0,
            "selling_price": rate,
        }, merge_stock_items=False)
        self._focus_state("search")

    def _add_recharge_to_cart(self):
        amount = self._as_float(self.recharge_amount)
        if amount <= 0:
            return self._msg("Enter recharge amount.", "orange")
        commission = self._as_float(self.recharge_commission, 0.0)
        mobile = self.recharge_mobile.get().strip()
        provider = self.recharge_provider.get()
        self._append_cart({
            "item_type": "recharge",
            "source_table": "recharge_records",
            "product_id": 0,
            "product_name": f"{provider} Recharge" + (f" - {mobile}" if mobile else ""),
            "category": "Recharge",
            "quantity": 1,
            "purchase_price": max(0.0, amount - commission),
            "selling_price": amount,
            "provider": provider,
            "mobile": mobile,
            "commission": commission,
        }, merge_stock_items=False)
        self._focus_state("search")

    def _quick_service(self, name):
        self.service_issue.delete(0, "end")
        self.service_issue.insert(0, name)

    def _add_service_to_cart(self):
        issue = self.service_issue.get().strip()
        device = self.service_device.get().strip()
        amount = self._as_float(self.service_amount)
        qty = self._as_int(self.service_qty)
        if not issue:
            return self._msg("Enter service work.", "orange")
        if amount <= 0:
            return self._msg("Enter service amount.", "orange")
        name = issue if not device else f"{device} - {issue}"
        self._append_cart({
            "item_type": "service",
            "source_table": "services",
            "product_id": 0,
            "product_name": name,
            "category": "Service",
            "quantity": qty,
            "purchase_price": 0.0,  # Default
            "selling_price": amount,
        }, merge_stock_items=False)
        self._focus_state("search")

    def _add_glass_to_cart(self):
        if not self._selected_glass:
            sel = self.glass_tree.selection()
            if sel:
                self._selected_glass = db.get_glass_by_id(int(sel[0]))
        glass = self._selected_glass
        if not glass:
            return self._msg("Select compatible tempered glass.", "orange")
        qty = self._as_int(self.glass_qty)
        
        already = sum(i["quantity"] for i in self.cart if i.get("item_type") == "tempered_glass" and i.get("product_id") == glass["id"])
        
        orig_qty = 0
        if self.editing_bill_id:
            old_item = next((item for item in db.get_bill_items(self.editing_bill_id) 
                             if item.get("item_type") == "tempered_glass" and item.get("product_id") == glass["id"]), None)
            if old_item:
                orig_qty = old_item["quantity"]

        if glass.get("quantity", 0) + orig_qty < already + qty:
            self.glass_status.configure(text=f"⚠️ Only {glass.get('quantity', 0) + orig_qty} in stock", text_color="red")
            return
            
        self._append_cart({
            "item_type": "tempered_glass",
            "source_table": "tempered_glass",
            "product_id": glass["id"],
            "product_code": glass.get("product_code", ""),
            "product_name": glass["glass_name"],
            "glass_number": glass.get("glass_number", ""),
            "category": "Tempered Glass",
            "quantity": qty,
            "purchase_price": float(glass.get("purchase_price", 0)),
            "selling_price": float(glass.get("selling_price", 0)),
        })
        self.glass_status.configure(text="Added to cart", text_color="green")
        self._focus_state("search")

    def _apply_item_discount(self):
        sel = self.cart_tree.selection()
        if not sel:
            return self._msg("Select a cart item first.", "orange")
        idx = self.cart_tree.index(sel[0])
        if not (0 <= idx < len(self.cart)):
            return
            
        val = self._as_float(self.item_discount_val, 0.0)
        dtype = self.item_discount_type.get()
        item = self.cart[idx]
        
        # Apply discount to selling price
        orig_selling = item.get("original_selling_price", item["selling_price"])
        item["original_selling_price"] = orig_selling  # Cache original
        
        if dtype == "%":
            discounted = orig_selling - (orig_selling * (val / 100.0))
        else:
            discounted = orig_selling - val
            
        item["selling_price"] = max(0.0, discounted)
        self._refresh_cart()
        self._msg("Item discount applied.", "green")

    def _refresh_cart(self):
        self._apply_cart_columns()
        show_profit = self._show_purchase and is_session_admin(self)
        self.cart_tree.delete(*self.cart_tree.get_children())
        total = profit_total = 0.0
        
        for item in self.cart:
            subtotal = item["selling_price"] * item["quantity"]
            profit = (item["selling_price"] - item.get("purchase_price", 0)) * item["quantity"]
            
            total += subtotal
            profit_total += profit
            
            tag = ("profit_row" if profit >= 0 else "loss_row") if show_profit else ""
            # Display glass number in item name for tempered glass
            glass_number = item.get("glass_number", "")
            item_name = item["product_name"]
            if item.get("item_type") == "tempered_glass" and glass_number:
                item_name = f"{item_name} ({glass_number})"
            vals = (item.get("item_type", "product").upper(),
                    item_name,
                    item["quantity"],
                    f"₹{item.get('purchase_price', 0):.2f}" if show_profit else "",
                    f"₹{item['selling_price']:.2f}",
                    f"₹{subtotal:.2f}",
                    f"₹{profit:.2f}" if show_profit else "")
            self.cart_tree.insert("", "end", values=vals, tags=(tag,))

        # Apply Bill Discount
        disc_val = self._as_float(self.bill_discount_entry, 0.0)
        disc_type = self.bill_discount_type_var.get()
        discount_absolute = 0.0
        if disc_type == "Percentage":
            discount_absolute = total * (disc_val / 100.0)
        else:
            discount_absolute = disc_val
            
        total_after_discount = max(0.0, total - discount_absolute)
        profit_total = max(0.0, profit_total - discount_absolute)

        # Update labels
        self.lbl_items_count.configure(text=str(len(self.cart)))
        
        # Highlight color for profit / loss
        color_theme = "#2ecc71" if profit_total >= 0 else "#e74c3c"
        self.lbl_grand_total.configure(text=f"₹{total_after_discount:,.2f}", text_color=color_theme)
        
        if show_profit:
            self.lbl_profit_est.configure(text=f"₹{profit_total:,.2f}", text_color=color_theme)
        else:
            self.lbl_profit_est.configure(text="(hidden)", text_color="gray")
            
        self._update_change_calculation()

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
        self.editing_bill_id = None
        self.lbl_title_billing.configure(text="Sales Terminal")
        self.customer_entry.delete(0, "end")
        self.customer_phone_entry.delete(0, "end")
        self.customer_address_entry.delete(0, "end")
        self.bill_discount_entry.delete(0, "end")
        self._refresh_cart()

    # ── KEYBOARD STATE FOCUS HELPER ──────────────────────────────────────
    def _focus_state(self, state):
        self.nav_state = state
        
        # Clear previous active visual signals (reset borders)
        self.search_entry.configure(border_color=["#979da2", "#565b5e"])
        self.qty_entry.configure(border_color=["#979da2", "#565b5e"])
        self.amount_given_entry.configure(border_color=["#979da2", "#565b5e"])
        self.cash_split_entry.configure(border_color=["#979da2", "#565b5e"])
        self.upi_split_entry.configure(border_color=["#979da2", "#565b5e"])
        self.bill_discount_entry.configure(border_color=["#979da2", "#565b5e"])
        self.end_bill_btn.configure(border_width=0)

        # Highlight current state
        if state == "search":
            self.search_entry.focus()
            self.search_entry.configure(border_color="#3498db")
            self.status_lbl.configure(text="Keyboard Navigation: PRODUCT SEARCH | Type to search. Press Down arrow.", text_color="#3498db")
        elif state == "product_list":
            self.prod_tree.focus_set()
            if self.prod_tree.get_children():
                # select first item if nothing selected
                if not self.prod_tree.selection():
                    first = self.prod_tree.get_children()[0]
                    self.prod_tree.selection_set(first)
            self.status_lbl.configure(text="Keyboard Navigation: PRODUCT LIST | Up/Down to select. Enter to confirm.", text_color="#16a085")
        elif state == "quantity":
            self.qty_entry.focus()
            self.qty_entry.select_range(0, "end")
            self.qty_entry.configure(border_color="#3498db")
            self.status_lbl.configure(text="Keyboard Navigation: QUANTITY | Enter quantity. Enter to add.", text_color="#27ae60")
        elif state == "payment_mode":
            # set focus to payment modes radio buttons
            self.pay_cash_rb.focus()
            self.status_lbl.configure(text="Keyboard Navigation: PAYMENT MODE | Up/Down to choose. Enter to select.", text_color="#f1c40f")
        elif state == "amount_given":
            self.amount_given_entry.focus()
            self.amount_given_entry.select_range(0, "end")
            self.amount_given_entry.configure(border_color="#3498db")
            self.status_lbl.configure(text="Keyboard Navigation: CASH GIVEN | Type cash customer paid. Enter to continue.", text_color="#2ecc71")
        elif state == "cash_split":
            self.cash_split_entry.focus()
            self.cash_split_entry.select_range(0, "end")
            self.cash_split_entry.configure(border_color="#3498db")
            self.status_lbl.configure(text="Keyboard Navigation: SPLIT CASH AMOUNT | Type cash split portion. Enter.", text_color="#2ecc71")
        elif state == "upi_split":
            self.upi_split_entry.focus()
            self.upi_split_entry.select_range(0, "end")
            self.upi_split_entry.configure(border_color="#3498db")
            self.status_lbl.configure(text="Keyboard Navigation: SPLIT UPI AMOUNT | Type UPI split portion. Enter.", text_color="#2ecc71")
        elif state == "discount":
            self.bill_discount_entry.focus()
            self.bill_discount_entry.select_range(0, "end")
            self.bill_discount_entry.configure(border_color="#3498db")
            self.status_lbl.configure(text="Keyboard Navigation: DISCOUNT | Enter bill discount. Enter.", text_color="#e67e22")
        elif state == "end_bill":
            self.end_bill_btn.focus()
            self.end_bill_btn.configure(border_width=2, border_color="#3498db")
            self.status_lbl.configure(text="Keyboard Navigation: END BILL | Press Enter to Save and Print.", text_color="#e74c3c")

    # ── KEYBOARD INTERACTION HANDLERS ────────────────────────────────────
    def _on_arrow_key(self, event):
        # Only handle keyboard events if this is the active page
        app = self.winfo_toplevel()
        if hasattr(app, "_current") and app._current != "billing":
            return
        # Ignore Up/Down arrows if focus is in a text input (except for search entry navigating down)
        widget = self.focus_get()
        is_entry = isinstance(widget, (ctk.CTkEntry, ttk.Entry))
        
        if event.keysym == "Down":
            if self.nav_state == "search":
                # Go down to product list
                if self.prod_tree.get_children():
                    self._focus_state("product_list")
                return "break"
            elif self.nav_state == "payment_mode":
                # Cycle options Cash -> UPI -> Cash+UPI
                cur = self.payment_var.get()
                if cur == "Cash":
                    self.payment_var.set("UPI")
                elif cur == "UPI":
                    self.payment_var.set("Cash+UPI")
                else:
                    self.payment_var.set("Cash")
                self._on_payment_mode_change()
                return "break"
                
        elif event.keysym == "Up":
            if self.nav_state == "product_list":
                # If at top of list, go back to search
                cur_sel = self.prod_tree.selection()
                if cur_sel and cur_sel[0] == self.prod_tree.get_children()[0]:
                    self._focus_state("search")
                return "break"
            elif self.nav_state == "payment_mode":
                cur = self.payment_var.get()
                if cur == "Cash":
                    self.payment_var.set("Cash+UPI")
                elif cur == "UPI":
                    self.payment_var.set("Cash")
                else:
                    self.payment_var.set("UPI")
                self._on_payment_mode_change()
                return "break"

    def _on_horizontal_arrow(self, event):
        # Only handle keyboard events if this is the active page
        app = self.winfo_toplevel()
        if hasattr(app, "_current") and app._current != "billing":
            return
        # Left/Right switches tabs if not editing entry text
        widget = self.focus_get()
        if isinstance(widget, (ctk.CTkEntry, ttk.Entry)):
            # If search entry is empty, allow tab switching
            if widget == self.search_entry and not self.search_name.get():
                pass
            else:
                return  # Let normal cursor movement happen
                
        # Tab cycling via Left / Right arrow keys
        tab_names = ["Products", "Xerox/Print", "Recharge", "Service"]
        cur_tab = self.tabs.get()
        try:
            idx = tab_names.index(cur_tab)
        except ValueError:
            return

        if event.keysym == "Right":
            next_idx = (idx + 1) % len(tab_names)
            self.tabs.set(tab_names[next_idx])
            # Reset state for sub tab
            self._focus_state("search")
        elif event.keysym == "Left":
            next_idx = (idx - 1) % len(tab_names)
            self.tabs.set(tab_names[next_idx])
            self._focus_state("search")

    def _on_enter_key(self, event):
        # Only handle keyboard events if this is the active page
        app = self.winfo_toplevel()
        if hasattr(app, "_current") and app._current != "billing":
            return
        if self.nav_state == "search":
            if self.prod_tree.get_children():
                self._focus_state("product_list")
            return "break"
            
        elif self.nav_state == "product_list":
            sel = self.prod_tree.selection()
            if sel:
                self._focus_state("quantity")
            return "break"
            
        elif self.nav_state == "quantity":
            # Add to cart
            self._add_product_to_cart()
            # Move state to payment mode selection
            self._focus_state("payment_mode")
            return "break"
            
        elif self.nav_state == "payment_mode":
            mode = self.payment_var.get()
            if mode == "Cash":
                self._focus_state("amount_given")
            elif mode == "Cash+UPI":
                self._focus_state("cash_split")
            else:  # UPI is exact
                self._focus_state("end_bill")
            return "break"
            
        elif self.nav_state == "amount_given":
            self._update_change_calculation()
            self._focus_state("end_bill")
            return "break"
            
        elif self.nav_state == "cash_split":
            # calculate remaining balance automatically for UPI split
            total_after_discount = self._calculate_current_cart_total()
            cash_split = self._as_float(self.cash_split_entry, 0.0)
            upi_auto = max(0.0, total_after_discount - cash_split)
            
            self.upi_split_entry.delete(0, "end")
            self.upi_split_entry.insert(0, f"{upi_auto:.2f}")
            self._focus_state("upi_split")
            return "break"
            
        elif self.nav_state == "upi_split":
            self._update_change_calculation()
            self._focus_state("end_bill")
            return "break"
            
        elif self.nav_state == "end_bill":
            self._end_bill()
            return "break"

    def _on_esc_key(self, event):
        # Only handle keyboard events if this is the active page
        app = self.winfo_toplevel()
        if hasattr(app, "_current") and app._current != "billing":
            return
        # Escape cancels current workflow and resets focus to search
        self.search_entry.delete(0, "end")
        self._focus_state("search")
        return "break"

    # ── EDIT BILL INTEGRATION ──
    def load_bill_for_editing(self, bill_id):
        self.editing_bill_id = bill_id
        
        # Load bill details
        conn = db.get_connection()
        bill = db._one(conn, "SELECT * FROM bills WHERE bill_id=?", (bill_id,))
        items = db._rows(conn, "SELECT * FROM bill_items WHERE bill_id=?", (bill_id,))
        conn.close()
        
        if not bill:
            return messagebox.showerror("Error", f"Bill #{bill_id} not found.")

        # Update UI Title
        self.lbl_title_billing.configure(text=f"✍️ Editing Bill #{bill_id}")
        
        # Populate Customer Info
        self.customer_entry.delete(0, "end")
        self.customer_entry.insert(0, bill.get("customer_name") or "Walk-in Customer")
        
        self.customer_phone_entry.delete(0, "end")
        self.customer_phone_entry.insert(0, bill.get("customer_phone") or "")
        
        self.customer_address_entry.delete(0, "end")
        self.customer_address_entry.insert(0, bill.get("customer_address") or "")

        # Populate Discount
        self.bill_discount_entry.delete(0, "end")
        self.bill_discount_entry.insert(0, str(bill.get("discount_amount") or 0.0))
        self.bill_discount_type_var.set(bill.get("discount_type") or "Fixed")

        # Populate Payment Mode
        self.payment_var.set(bill.get("payment_mode") or "Cash")
        self._on_payment_mode_change()
        
        self.cash_split_entry.delete(0, "end")
        self.cash_split_entry.insert(0, str(bill.get("cash_amount") or 0.0))
        
        self.upi_split_entry.delete(0, "end")
        self.upi_split_entry.insert(0, str(bill.get("upi_amount") or 0.0))
        
        self.amount_given_entry.delete(0, "end")
        if bill.get("payment_mode") == "Cash":
            given = float(bill.get("total_amount", 0)) + float(bill.get("change_given", 0))
            self.amount_given_entry.insert(0, str(given))

        # Clear and load cart items
        self.cart.clear()
        for it in items:
            self.cart.append({
                "item_type": it.get("item_type") or "product",
                "source_table": it.get("source_table") or "products",
                "product_id": it.get("product_id") or it.get("source_id") or 0,
                "product_code": it.get("product_code") or "",
                "product_name": it.get("product_name"),
                "category": it.get("category") or "",
                "quantity": it.get("quantity"),
                "purchase_price": float(it.get("purchase_price") or 0),
                "selling_price": float(it.get("selling_price") or 0),
                "mrp": float(it.get("mrp") or it.get("selling_price")),
            })

        self._refresh_cart()
        self._focus_state("search")
        self._msg(f"Loaded Bill #{bill_id} for editing.", "green")

    # ── END BILL (SAVE / PRINT) ──────────────────────────────────────────
    def _end_bill(self):
        if not self.cart:
            return self._msg("Cart is empty.", "orange")

        # Double-submit protection
        if getattr(self, "_saving_bill", False):
            return
        self._saving_bill = True
        self.end_bill_btn.configure(state="disabled", text="⏳ Saving...")

        try:
            customer = self.customer_entry.get().strip() or "Walk-in Customer"
            phone = self.customer_phone_entry.get().strip()
            address = self.customer_address_entry.get().strip()
            payment_mode = self.payment_var.get()
            
            discount_val = self._as_float(self.bill_discount_entry, 0.0)
            discount_type = self.bill_discount_type_var.get()
            
            cash_amount = 0.0
            upi_amount = 0.0
            change_given = 0.0
            total_after_discount = self._calculate_current_cart_total()

            # Split amount calculations
            if payment_mode == "Cash":
                cash_amount = total_after_discount
                given = self._as_float(self.amount_given_entry, 0.0)
                change_given = max(0.0, given - total_after_discount)
            elif payment_mode == "UPI":
                upi_amount = total_after_discount
            elif payment_mode == "Cash+UPI":
                cash_amount = self._as_float(self.cash_split_entry, 0.0)
                upi_amount = self._as_float(self.upi_split_entry, 0.0)
                
                # Validation
                if abs((cash_amount + upi_amount) - total_after_discount) > 0.02:
                    # Calculate change if cash given is more
                    if cash_amount + upi_amount < total_after_discount:
                        messagebox.showerror("Billing Error", f"Split amount Cash + UPI (₹{cash_amount+upi_amount:.2f}) must equal or exceed total (₹{total_after_discount:.2f})")
                        return
                    else:
                        change_given = (cash_amount + upi_amount) - total_after_discount

            try:
                op_user = (session_user(self) or {}).get("username", "")
                if self.editing_bill_id:
                    # Save edits
                    success, error = db.update_bill(self.editing_bill_id, customer, phone, address, self.cart,
                                                    payment_mode, cash_amount, upi_amount, change_given,
                                                    discount_val, discount_type, "Admin",
                                                    created_by=op_user)
                    bill_id = self.editing_bill_id
                else:
                    # Create bill
                    bill_id, error = db.create_bill(customer, self.cart, payment_mode, phone, address,
                                                    cash_amount, upi_amount, change_given, discount_val, discount_type,
                                                    created_by=op_user)
            except Exception as e:
                error = str(e)
                
            if error:
                messagebox.showerror("Billing Error", f"Failed to save bill:\n{error}")
                self._load_products_list()
                self._search_glass()
                return

            # Mirror POS xerox/recharge lines into their history tables so
            # xerox history and recharge totals are complete regardless of
            # path. Idempotent per bill (safe on edit re-saves). Must never
            # break billing itself.
            try:
                db.sync_pos_service_lines(bill_id, self.cart, customer,
                                          payment_mode)
            except Exception as e:
                logging.error(f"POS service sync: {e}")

            # Fetch saved bill row for PDF generation
            conn = db.get_connection()
            bill_row = db._one(conn, "SELECT * FROM bills WHERE bill_id=?", (bill_id,))
            items = db._rows(conn, "SELECT * FROM bill_items WHERE bill_id=?", (bill_id,))
            conn.close()

            bill_path = None
            if bill_row:
                try:
                    bill_path = generate_cash_bill(bill_row, items, customer)
                except Exception as ex:
                    logging.error(f"Generate PDF error: {ex}", exc_info=True)

            self._clear_cart()
            self._load_products_list()
            self._search_glass()
            self._update_bill_number_display()

            total_str = f"₹{bill_row.get('total_amount', 0):,.2f}"
            if bill_path:
                if messagebox.askyesno(
                    "Bill Saved ✅",
                    f"Bill #{bill_row.get('bill_no', bill_id)} saved!\n"
                    f"Total   : {total_str}\n"
                    f"Payment : {payment_mode}\n\n"
                    f"Open / Print PDF now?"):
                    _open_file(bill_path)
            else:
                messagebox.showinfo(
                    "Bill Saved ✅",
                    f"Bill #{bill_id} saved!\n"
                    f"Total   : {total_str}\n"
                    f"Payment : {payment_mode}")

            # If we were editing, redirect back to Bills History
            if self.editing_bill_id:
                self.editing_bill_id = None
                app = self.winfo_toplevel()
                if hasattr(app, "_navigate"):
                    app._navigate("bills_history")
        finally:
            # Re-enable button
            self._saving_bill = False
            self.end_bill_btn.configure(state="normal", text="SAVE & PRINT (Enter)")

    def _msg(self, text, color="white"):
        self.status_lbl.configure(text=text, text_color=color)
        self.after(3000, lambda: self.status_lbl.configure(text=""))


def _open_file(path):
    try:
        if sys.platform == "win32":
            os.startfile(path)
        elif sys.platform == "darwin":
            subprocess.Popen(["open", path])
        else:
            subprocess.Popen(["xdg-open", path])
    except Exception as exc:
        logging.error(f"Open file error: {exc}")

