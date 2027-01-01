"""Standalone network checkout pilot. Never opens the desktop database."""
from concurrent.futures import ThreadPoolExecutor
import os
import sys
from constants import APP_NAME, CANDIDATE_DATA_DIR
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import uuid

from shop_client import ShopClient, SaleRejected


class NetworkCheckout:
    def __init__(self, root, pending, factory=ShopClient):
        self.root = root
        self.path = pending
        self.factory = factory
        self.client = None
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.busy = False
        self.notice = tk.StringVar(root)
        self.server = tk.StringVar(root, "http://127.0.0.1:8765")
        self.user = tk.StringVar(root)
        self.password = tk.StringVar(root)
        self.certificate = tk.StringVar(root)
        self.search = tk.StringVar(root)
        self.buyer = tk.StringVar(root, "Walk-in")
        self.mode = tk.StringVar(root, "Cash")
        self.quantity = tk.StringVar(root, "1")
        self.total = tk.StringVar(root)
        self.cart = {}
        self.products = {}
        self.checkout_id = None
        root.title(APP_NAME+"  |  Network checkout pilot")
        root.geometry("980x640")
        root.minsize(800, 520)
        root.protocol("WM_DELETE_WINDOW", self.close)
        tk.Label(root, text=f"{APP_NAME}     /     NETWORK CHECKOUT     •     PILOT",
                 bg="#143347", fg="white", padx=20, pady=14, anchor="w",
                 font=("Segoe UI", 12, "bold")).pack(fill="x")
        self.body = ttk.Frame(root, padding=16)
        self.body.pack(fill="both", expand=True)
        tk.Label(root, textvariable=self.notice, anchor="w", bg="#def0ec", fg="#11463d",
                 font=("Segoe UI", 11), padx=16, pady=10, wraplength=760).pack(fill="x")
        self.login_screen()

    def clear(self):
        for child in self.body.winfo_children():
            child.destroy()

    def login_screen(self):
        self.clear()
        box = ttk.Frame(self.body)
        box.pack(expand=True)
        ttk.Label(box, text="Connect to your shop", font=("Segoe UI", 18, "bold")).pack(anchor="w")
        for label, var in (("Billing server", self.server), ("Username", self.user), ("Password", self.password)):
            ttk.Label(box, text=label).pack(anchor="w", pady=(12, 3))
            ttk.Entry(box, textvariable=var, show="*" if var is self.password else "", width=48).pack()
        ttk.Button(box, text="Choose shop certificate (optional)", command=self.choose_cert).pack(fill="x", pady=6)
        ttk.Label(box, textvariable=self.certificate, wraplength=340).pack()
        ttk.Button(box, text="Sign in", command=self.login).pack(fill="x", pady=16)
        self.notice.set("Use the billing service address. The owner reporting server cannot accept sales.")

    def choose_cert(self):
        if not self.busy:
            path = filedialog.askopenfilename(parent=self.root, title="Select trusted public shop certificate",
                                              filetypes=[("Public certificate", "*.pem *.crt")])
            self.certificate.set(path)

    def run(self, work, success, failed=None):
        if self.busy:
            return
        self.busy = True
        self.notice.set("Waiting for shop confirmation…")
        future = self.pool.submit(work)
        def check():
            if not future.done():
                self.root.after(60, check)
                return
            self.busy = False
            try:
                result = future.result()
            except Exception as exc:
                if failed:
                    failed(exc)
                else:
                    self.notice.set(str(exc) if isinstance(exc, ValueError)
                                    else "Connection failed. Check the server and credentials.")
                return
            success(result)
        self.root.after(60, check)

    def login(self):
        if self.busy:
            return
        url, user, pwd = self.server.get().strip(), self.user.get().strip(), self.password.get()
        certificate = self.certificate.get()
        self.password.set("")
        if not user or not pwd:
            self.notice.set("Enter your username and password.")
            return
        def connect():
            client = self.factory(url, self.path, **({"certificate": certificate} if certificate else {}))
            try:
                client.login(user, pwd)
                return client, client.pending(), client.last_receipt()
            except Exception:
                client.close()
                raise
        def ready(data):
            self.client, saved, last = data
            if saved:
                self.recovery("Interrupted checkout found.")
            else:
                self.catalog("Last confirmed bill #"+str(last["bill_id"]) if last else "Connected.")
        self.run(connect, ready)

    @staticmethod
    def item_key(product):
        kind = product.get("item_type", "product")
        return product["id"] if kind == "product" else f"{kind}:{product['id']}"

    def catalog(self, message):
        if self.busy:
            return
        def show(rows):
            self.clear()
            self.products = {self.item_key(p): p for p in rows}
            self._by_iid = {str(key): key for key in self.products}
            self.cart = {}
            self.checkout_id = str(uuid.uuid4())
            self.search.set("")
            self.buyer.set("Walk-in")
            self.mode.set("Cash")
            self.quantity.set("1")
            top = ttk.Frame(self.body)
            top.pack(fill="x", pady=(0, 12))
            ttk.Label(top, text="Find by name or code").pack(side="left")
            search = ttk.Entry(top, textvariable=self.search)
            search.pack(side="left", padx=8, expand=True, fill="x")
            search.bind("<KeyRelease>", lambda _: self.filter())
            search.bind("<Return>", lambda _: self.scan())
            search.focus_set()
            ttk.Button(top, text="Reload stock", command=self.reload).pack(side="left")
            ttk.Button(top, text="Sign out", command=self.logout).pack(side="left")
            left = ttk.Frame(self.body)
            left.pack(side="left", expand=True, fill="both", padx=(0, 12))
            right = ttk.Frame(self.body)
            right.pack(side="right", expand=True, fill="both")
            self.stock = self.table(left, ("Product", "Code", "Stock", "Price"))
            self.lines = self.table(right, ("Cart", "Qty", "Amount"))
            row = ttk.Frame(left)
            row.pack(fill="x", pady=10)
            ttk.Label(row, text="Qty").pack(side="left")
            ttk.Entry(row, textvariable=self.quantity, width=6).pack(side="left", padx=6)
            ttk.Button(row, text="Add to cart", command=self.add).pack(side="left")
            ttk.Button(right, text="Remove selected", command=self.remove).pack(anchor="e")
            ttk.Entry(right, textvariable=self.buyer).pack(fill="x", pady=6)
            ttk.Combobox(right, values=("Cash", "UPI"), state="readonly",
                         textvariable=self.mode).pack(fill="x")
            ttk.Label(right, textvariable=self.total, font=("Segoe UI", 16, "bold")).pack(pady=6)
            ttk.Button(right, text="Review payment", command=self.pay).pack(fill="x")
            self.filter()
            self.draw()
            self.notice.set(message)
        def failed(_):
            self.clear()
            self.notice.set(message+"  Catalog unavailable. Sign in again if your session expired.")
            ttk.Button(self.body, text="Retry stock", command=lambda: self.catalog(message)).pack()
            ttk.Button(self.body, text="Sign out", command=self.logout).pack()
        self.run(self.client.products, show, failed)

    @staticmethod
    def table(parent, columns):
        box = ttk.Frame(parent)
        box.pack(fill="both", expand=True)
        tree = ttk.Treeview(box, columns=columns, show="headings", selectmode="browse", height=8)
        for i, col in enumerate(columns):
            tree.heading(col, text=col)
            tree.column(col, width=150 if i == 0 else 74, minwidth=40)
        scroll = ttk.Scrollbar(box, command=tree.yview)
        tree.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        tree.pack(fill="both", expand=True)
        return tree

    def scan(self):
        if self.busy:
            return
        code=self.search.get().strip().casefold()
        matches=[key for key,p in self.products.items()
                 if code and (p.get("product_code") or "").casefold()==code]
        if len(matches)!=1:
            self.notice.set("No unique code found. Select the correct item manually.")
            return
        self.filter()
        self.stock.selection_set(str(matches[0]))
        self.quantity.set("1")
        self.add()
        self.search.set("")
        self.filter()

    def filter(self):
        self.stock.delete(*self.stock.get_children())
        term = self.search.get().strip().casefold()
        for key, p in self.products.items():
            code = p.get("product_code") or ""
            if term in (p["name"]+" "+code).casefold():
                self.stock.insert("", "end", iid=str(key), values=(
                    p["name"], code, p["quantity"], format(p["selling_price"], ".2f")))

    def reload(self):
        if self.busy or self.cart:
            self.notice.set("Finish or empty the cart before reloading stock.")
            return
        self.catalog("Stock updated.")

    def add(self):
        selection = self.stock.selection()
        if self.busy or not selection:
            return
        key = self._by_iid.get(selection[0])
        if key not in self.products:
            return
        try:
            qty = int(self.quantity.get())
        except ValueError:
            qty = 0
        if qty <= 0 or qty + self.cart.get(key, 0) > self.products[key]["quantity"]:
            self.notice.set("Enter a positive whole quantity within available stock.")
            return
        self.cart[key] = self.cart.get(key, 0) + qty
        self.draw()

    def remove(self):
        selection = self.lines.selection()
        if not self.busy and selection:
            key = self._by_iid.get(selection[0])
            if key in self.cart:
                self.cart.pop(key)
                self.draw()

    def draw(self):
        self.lines.delete(*self.lines.get_children())
        self.items = []
        amount = 0
        for key, qty in self.cart.items():
            p = self.products[key]
            price = round(p["selling_price"]*100)
            amount += price*qty
            self.items.append(dict(product_id=p["id"],
                                   item_type=p.get("item_type", "product"),
                                   quantity=qty, expected_paise=price))
            self.lines.insert("", "end", iid=str(key), values=(p["name"], qty, f"{price*qty/100:.2f}"))
        self.total.set(f"₹{amount/100:.2f}")

    def pay(self):
        if self.busy or not self.cart:
            return
        name, mode = self.buyer.get().strip() or "Walk-in", self.mode.get()
        if len(name) > 200:
            self.notice.set("Use at most 200 characters for the buyer.")
            return
        if not messagebox.askyesno("Confirm payment", f"{name} — {mode} {self.total.get()}\n"
                                   "Has payment already been received? This records a sale only.", parent=self.root):
            return
        items, key = list(self.items), self.checkout_id
        self.run(lambda: self.client.submit(name, items, mode, checkout_id=key),
                 self.confirmed, self.interrupted)

    def confirmed(self, receipt):
        self.cart.clear()
        self.catalog(f"Confirmed bill #{receipt}. Do not collect payment again.")

    def interrupted(self, exc):
        detail = str(exc) if isinstance(exc, SaleRejected) else "No verified receipt."
        if self.path.exists():
            self.recovery(detail)
        else:
            self.notice.set("Unable to save checkout. Verify the last bill before trying again.")

    def recovery(self, reason):
        self.clear()
        self.cart.clear()
        saved = self.client.pending()
        if not saved:
            self.catalog("Check recent bills before trying again.")
            return
        body = saved["body"]
        self.recovery_id = body["request_id"]
        ttk.Label(self.body, text="Resolve interrupted sale", font=("Segoe UI", 17, "bold")).pack(pady=14)
        ttk.Label(self.body, text=f"{body['customer_name']}  •  {body['payment_mode']}  •  "
                  f"{len(body['items'])} lines\nReference {body['request_id']}").pack()
        table = self.table(self.body, ("Item", "Quantity", "Unit price"))
        for item in body["items"]:
            price = item.get("expected_paise")
            kind = "Tempered glass" if item.get("item_type") == "tempered_glass" else "Product"
            table.insert("", "end", values=(f"{kind} #{item['product_id']}", item["quantity"],
                         "Unknown" if price is None else f"{price/100:.2f}"))
        row = ttk.Frame(self.body)
        row.pack(pady=12)
        ttk.Button(row, text="Retry original sale", command=self.retry).pack(side="left")
        ttk.Button(row, text="Find receipt or cancel unsent sale", command=self.settle).pack(side="left")
        ttk.Button(row, text="Sign out", command=self.logout).pack(side="left")
        self.notice.set(reason+" Do not charge the buyer again. Verify payment separately.")

    def retry(self):
        if not self.busy and messagebox.askyesno("Retry original sale",
                "This may post a sale if the original never arrived. Was payment received?", parent=self.root):
            self.run(lambda: self.client.retry_pending(self.recovery_id), self.confirmed, self.interrupted)

    def settle(self):
        if self.busy or not messagebox.askyesno("Resolve request",
                "Keep an existing bill or permanently cancel this unposted request? "
                "This does not refund any money.", parent=self.root):
            return
        def resolved(result):
            if result["status"] == "accepted":
                self.confirmed(result["bill_id"])
            else:
                self.catalog("Request "+result["status"]+". Reconcile any payment before starting over.")
        self.run(lambda: self.client.settle_pending(self.recovery_id), resolved, self.interrupted)

    def logout(self):
        if self.busy or (self.cart and not messagebox.askyesno("Sign out", "Discard unsubmitted cart?")):
            return
        client = self.client
        self.client = None
        self.cart.clear()
        self.pool.submit(client.close)
        self.login_screen()

    def close(self):
        if self.busy:
            self.notice.set("Waiting for the shop. Closing now would interrupt confirmation.")
            return
        if self.cart and not messagebox.askyesno("Exit", "Discard unsubmitted cart?"):
            return
        if self.client:
            self.pool.submit(self.client.close)
        self.pool.shutdown(wait=False)
        self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    NetworkCheckout(root, Path(os.environ.get("LOCALAPPDATA", Path.home())) /
                    (CANDIDATE_DATA_DIR if getattr(sys, "frozen", False) else "YuvaOwner") / "Checkout" / "pending.json")
    root.mainloop()
