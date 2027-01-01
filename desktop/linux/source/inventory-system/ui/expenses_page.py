import customtkinter as ctk
from tkinter import ttk, messagebox
import database as db
from helpers import require_admin, session_user


EXPENSE_CATEGORIES = [
    "Rent",
    "Electricity",
    "Salary",
    "Internet",
    "Transport",
    "Maintenance",
    "Office Expense",
    "Miscellaneous"
]


class ExpensesPage(ctk.CTkFrame):

    def __init__(self, parent):

        super().__init__(parent, fg_color="transparent")

        self.selected_id = None

        self.grid_columnconfigure(0, weight=2)
        self.grid_columnconfigure(1, weight=1)

        self.grid_rowconfigure(1, weight=1)

        self._build_header()
        self._build_table()
        self._build_form()

        self.load_expenses()

    # ─────────────────────────────────────────────
    # HEADER
    # ─────────────────────────────────────────────

    def _build_header(self):

        hdr = ctk.CTkFrame(
            self,
            fg_color="transparent"
        )

        hdr.grid(
            row=0,
            column=0,
            columnspan=2,
            sticky="ew",
            padx=20,
            pady=(15, 0)
        )

        ctk.CTkLabel(
            hdr,
            text="💸 Expense Management",
            font=ctk.CTkFont(
                size=22,
                weight="bold"
            )
        ).pack(side="left")

    # ─────────────────────────────────────────────
    # TABLE
    # ─────────────────────────────────────────────

    def _build_table(self):

        left = ctk.CTkFrame(self)

        left.grid(
            row=1,
            column=0,
            sticky="nsew",
            padx=(20, 10),
            pady=15
        )

        left.grid_columnconfigure(0, weight=1)
        left.grid_rowconfigure(1, weight=1)

        # Search
        self.search_var = ctk.StringVar()

        self.search_var.trace_add(
            "write",
            lambda *_: self.load_expenses()
        )

        self.search_entry = ctk.CTkEntry(
            left,
            textvariable=self.search_var,
            placeholder_text="Search expenses...",
            height=35
        )

        self.search_entry.grid(
            row=0,
            column=0,
            sticky="ew",
            padx=10,
            pady=10
        )

        cols = (
            "ID",
            "Category",
            "Amount",
            "Remarks",
            "Date"
        )

        self.tree = ttk.Treeview(
            left,
            columns=cols,
            show="headings",
            height=18
        )

        widths = [60, 180, 120, 300, 180]

        for col, w in zip(cols, widths):

            self.tree.heading(col, text=col)

            self.tree.column(
                col,
                width=w,
                anchor="center"
            )

        self.tree.grid(
            row=1,
            column=0,
            sticky="nsew",
            padx=10,
            pady=(0, 10)
        )

        vsb = ttk.Scrollbar(
            left,
            orient="vertical",
            command=self.tree.yview
        )

        self.tree.configure(
            yscrollcommand=vsb.set
        )

        vsb.grid(
            row=1,
            column=1,
            sticky="ns",
            pady=(0, 10)
        )

        self.tree.bind(
            "<<TreeviewSelect>>",
            self._on_select
        )

    # ─────────────────────────────────────────────
    # FORM
    # ─────────────────────────────────────────────

    def _build_form(self):

        right = ctk.CTkFrame(self)

        right.grid(
            row=1,
            column=1,
            sticky="nsew",
            padx=(10, 20),
            pady=15
        )

        right.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            right,
            text="🧾 Expense Details",
            font=ctk.CTkFont(
                size=18,
                weight="bold"
            )
        ).grid(
            row=0,
            column=0,
            pady=(15, 20)
        )

        # Category
        ctk.CTkLabel(
            right,
            text="Category"
        ).grid(
            row=1,
            column=0,
            sticky="w",
            padx=20,
            pady=(10, 5)
        )

        self.category_var = ctk.StringVar(
            value=EXPENSE_CATEGORIES[0]
        )

        self.category_menu = ctk.CTkOptionMenu(
            right,
            values=EXPENSE_CATEGORIES,
            variable=self.category_var,
            height=35
        )

        self.category_menu.grid(
            row=2,
            column=0,
            sticky="ew",
            padx=20
        )

        # Amount
        ctk.CTkLabel(
            right,
            text="Amount"
        ).grid(
            row=3,
            column=0,
            sticky="w",
            padx=20,
            pady=(15, 5)
        )

        self.amount_entry = ctk.CTkEntry(
            right,
            placeholder_text="Enter amount",
            height=35
        )

        self.amount_entry.grid(
            row=4,
            column=0,
            sticky="ew",
            padx=20
        )

        # Remarks
        ctk.CTkLabel(
            right,
            text="Remarks"
        ).grid(
            row=5,
            column=0,
            sticky="w",
            padx=20,
            pady=(15, 5)
        )

        self.remarks_text = ctk.CTkTextbox(
            right,
            height=140
        )

        self.remarks_text.grid(
            row=6,
            column=0,
            sticky="ew",
            padx=20
        )

        # Payment mode (defaults Cash; drives cash/bank books)
        ctk.CTkLabel(
            right,
            text="Payment Mode"
        ).grid(
            row=7,
            column=0,
            sticky="w",
            padx=20,
            pady=(15, 5)
        )

        self.mode_var = ctk.StringVar(value="Cash")

        self.mode_menu = ctk.CTkOptionMenu(
            right,
            values=["Cash", "UPI", "Bank", "Card"],
            variable=self.mode_var,
            height=35
        )

        self.mode_menu.grid(
            row=8,
            column=0,
            sticky="ew",
            padx=20
        )

        # Total Expense Card
        from theme import theme
        self.total_lbl = ctk.CTkLabel(
            right,
            text="Total Expenses: ₹0",
            font=ctk.CTkFont(
                size=18,
                weight="bold"
            ),
            text_color=theme("#e74c3c", "#c0392b")
        )

        self.total_lbl.grid(
            row=9,
            column=0,
            pady=(20, 10)
        )

        # Buttons
        btn_frame = ctk.CTkFrame(
            right,
            fg_color="transparent"
        )

        btn_frame.grid(
            row=10,
            column=0,
            pady=10
        )

        buttons = [
            (
                "➕ Add",
                "#27ae60",
                "#219a52",
                self._add_expense
            ),
            (
                "✏️ Update",
                "#2980b9",
                "#2471a3",
                self._update_expense
            ),
            (
                "🗑 Delete",
                "#c0392b",
                "#a93226",
                self._delete_expense
            ),
            (
                "🧹 Clear",
                "#7f8c8d",
                "#6c7a7d",
                self._clear_form
            )
        ]

        for text, color, hover, cmd in buttons:

            ctk.CTkButton(
                btn_frame,
                text=text,
                fg_color=color,
                hover_color=hover,
                width=110,
                command=cmd
            ).pack(
                side="left",
                padx=5
            )

    # ─────────────────────────────────────────────
    # LOAD EXPENSES
    # ─────────────────────────────────────────────

    def load_expenses(self):

        for row in self.tree.get_children():
            self.tree.delete(row)

        search = self.search_var.get().strip()

        expenses = db.get_all_expenses(search)  # ← THIS LINE MUST BE HERE

        total = 0

        for e in expenses:
            try:
                amount = float(e["amount"] or 0)
            except (ValueError, TypeError):
                amount = 0.0   # skip bad data, treat as 0
            total += amount
            self.tree.insert(
                "",
                "end",
                iid=str(e["id"]),
                values=(
                    e["id"],
                    e["category"],
                    f"₹{amount:.2f}",
                    e["description"],
                    e["date"]
                )
            )

        self.total_lbl.configure(
            text=f"Total Expenses: ₹{total:,.2f}"
        )
    # ─────────────────────────────────────────────
    # SELECT
    # ─────────────────────────────────────────────

    def _on_select(self, event=None):

        sel = self.tree.selection()

        if not sel:
            return

        values = self.tree.item(
            sel[0],
            "values"
        )

        self.selected_id = int(values[0])
        self.category_var.set(values[1])
        amount = values[2].replace("₹", "")
        self.amount_entry.delete(0, "end")
        self.amount_entry.insert(0, amount)
        self.remarks_text.delete("1.0", "end")
        self.remarks_text.insert("1.0", values[3])  # values[3] is now description ✅
        row = db.get_expense_by_id(self.selected_id) or {}
        self.mode_var.set(row.get("payment_mode", "Cash") or "Cash")

    # ─────────────────────────────────────────────
    # ADD
    # ─────────────────────────────────────────────

    def _add_expense(self):

        if not require_admin(self, "add expenses"):
            return

        try:

            amount = float(
                self.amount_entry.get()
            )

        except:

            messagebox.showerror(
                "Error",
                "Invalid amount."
            )

            return

        try:
            db.add_expense(
                self.category_var.get(),
                self.remarks_text.get("1.0", "end").strip(),  # ✅ this is description
                amount,
                payment_mode=self.mode_var.get(),
                created_by=(session_user(self) or {}).get("username", "")
            )
        except db.LockedDayError as e:
            messagebox.showerror("Day Locked", str(e))
            return

        self.load_expenses()
        self._clear_form()

    # ─────────────────────────────────────────────
    # UPDATE
    # ─────────────────────────────────────────────

    def _update_expense(self):

        if not require_admin(self, "update expenses"):
            return

        if not self.selected_id:

            messagebox.showwarning(
                "Warning",
                "Select an expense."
            )

            return

        try:

            amount = float(
                self.amount_entry.get()
            )

        except:

            messagebox.showerror(
                "Error",
                "Invalid amount."
            )

            return

        try:
            db.update_expense(
                self.selected_id,
                self.category_var.get(),
                self.remarks_text.get("1.0", "end").strip(),
                amount,
                payment_mode=self.mode_var.get(),
                created_by=(session_user(self) or {}).get("username", "")
            )
        except db.LockedDayError as e:
            messagebox.showerror("Day Locked", str(e))
            return

        self.load_expenses()
        self._clear_form()

    # ─────────────────────────────────────────────
    # DELETE
    # ─────────────────────────────────────────────

    def _delete_expense(self):

        if not require_admin(self, "delete expenses"):
            return

        if not self.selected_id:

            messagebox.showwarning(
                "Warning",
                "Select an expense."
            )

            return

        confirm = messagebox.askyesno(
            "Confirm",
            "Delete expense?"
        )

        if not confirm:
            return

        try:
            db.delete_expense(self.selected_id,
                              created_by=(session_user(self) or {}).get("username", ""))
        except db.LockedDayError as e:
            messagebox.showerror("Day Locked", str(e))
            return

        self.load_expenses()
        self._clear_form()

    # ─────────────────────────────────────────────
    # CLEAR
    # ─────────────────────────────────────────────

    def _clear_form(self):

        self.selected_id = None

        self.amount_entry.delete(0, "end")

        self.remarks_text.delete(
            "1.0",
            "end"
        )

        self.mode_var.set("Cash")
