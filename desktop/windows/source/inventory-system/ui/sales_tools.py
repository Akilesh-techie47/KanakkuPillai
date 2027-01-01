"""Sales workspace windows owned by the authenticated desktop session."""
from datetime import date
from collections import defaultdict
import os
import sys
from constants import APP_NAME, CANDIDATE_DATA_DIR
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from uuid import uuid4

import database as db
import sales_orders as orders
import tax_report


def launch(parent, tool):
    root = parent.winfo_toplevel()
    from authorization import live
    user = live(getattr(root, "_current_user", None)) or {}
    if user.get("role") not in (("admin","user") if tool=="network" else ("admin",)):
        raise PermissionError("Access denied")
    window = tk.Toplevel(root)
    window.transient(root)
    window.geometry("1050x660")
    window.minsize(810,540)
    window.grab_set()
    try:
        if tool in ("purchase","tax","transfer","labels"):
            from ui.operations_page import Operations
            return Operations(window,user["username"],tool)
        if tool == "network":
            from network_checkout import NetworkCheckout
            path = Path(os.environ.get("LOCALAPPDATA",Path.home()))/(CANDIDATE_DATA_DIR if getattr(sys, "frozen", False) else "YuvaOwner")/"Checkout"/"pending.json"
            return NetworkCheckout(window,path)
        return Workspace(window,tool,user["username"])
    except Exception:
        window.destroy()
        raise


class Workspace:
    def __init__(self, window, tool, user):
        self.window, self.user = window,user
        self.title = {"gst":"GST reconciliation","host":"Billing server","orders":"Quotations & sales orders"}[tool]
        window.title(APP_NAME+"  |  "+self.title)
        tk.Label(window,text=self.title,bg="#15364a",fg="white",font=("Segoe UI",17,"bold"),
                 anchor="w",padx=20,pady=14).pack(fill="x")
        self.area=ttk.Frame(window,padding=16)
        self.area.pack(fill="both",expand=True)
        self.status=tk.StringVar(window)
        tk.Label(window,textvariable=self.status,anchor="w",padx=16,pady=12,
                 bg="#dff2ed",fg="#13493d",wraplength=780).pack(fill="x")
        if tool=="host":
            self.host()
        elif tool=="gst":
            self.gst()
        else:
            self.register()

    def action(self,callback):
        try:
            return callback()
        except Exception as exc:
            messagebox.showerror(self.title,str(exc),parent=self.window)

    def button(self,box,label,fn):
        ttk.Button(box,text=label,command=lambda:self.action(fn)).pack(side="left",padx=3)

    def bar(self):
        frame=ttk.Frame(self.area)
        frame.pack(fill="x",pady=5)
        return frame

    @staticmethod
    def field(box,label,value="",width=16):
        ttk.Label(box,text=label).pack(side="left",padx=4)
        ent=ttk.Entry(box,width=width)
        ent.insert(0,value)
        ent.pack(side="left",padx=4)
        return ent

    @staticmethod
    def table(box,cols):
        frame=ttk.Frame(box)
        frame.pack(fill="both",expand=True,pady=6)
        tree=ttk.Treeview(frame,columns=cols,show="headings",height=6,selectmode="browse")
        for col in cols:
            tree.heading(col,text=col)
            tree.column(col,width=105,minwidth=50)
        scroll=ttk.Scrollbar(frame,command=tree.yview)
        tree.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right",fill="y")
        tree.pack(fill="both",expand=True)
        return tree

    def clear(self):
        for child in self.area.winfo_children():
            child.destroy()
        self.status.set("")

    def host(self):
        from shop_host import BillingHost, local_addresses
        root=self.window.master
        if not getattr(root,"_billing_host",None):
            root._billing_host=BillingHost()
        service=root._billing_host
        ttk.Label(self.area,text="Shared checkout on this computer",font=("Segoe UI",15,"bold")).pack(anchor="w")
        ttk.Label(self.area,wraplength=720,text="Keep the administrator signed in. Other tills can post real sales to this shop with their own login. Use 127.0.0.1 for this PC only. Choose a private address only on your trusted shop network.").pack(anchor="w",pady=12)
        row=self.bar()
        address=ttk.Combobox(row,values=local_addresses(),state="readonly")
        address.current(0)
        address.pack(side="left")
        url=self.field(self.bar(),"Checkout address","",46)
        def update():
            url.config(state="normal")
            url.delete(0,"end")
            url.insert(0,service.url if service.running else "")
            url.config(state="readonly")
            self.status.set("Running until logout or manual stop" if service.running else "Stopped")
        def start():
            if messagebox.askyesno("Enable billing",f"Allow authenticated sales on {address.get()}:8765?",parent=self.window):
                service.start(db,address.get(),Path(db.DB_PATH).parent/"billing-certs")
                update()
        def stop():
            service.stop()
            update()
        def export():
            if not service.running:
                raise ValueError("Start the billing server first.")
            folder=filedialog.askdirectory(parent=self.window)
            if folder:
                target=Path(folder)/(APP_NAME+"Billing-"+service.public.name)
                if target.exists() and target.read_bytes()!=service.public.read_bytes():
                    raise ValueError("Different certificate already present. Choose another folder.")
                target.write_bytes(service.public.read_bytes())
                self.status.set("Public certificate saved to "+str(target))
        self.button(row,"Start server",start)
        self.button(row,"Stop server",stop)
        self.button(row,"Save public certificate",export)
        ttk.Label(self.area,wraplength=710,text="On each till open Network checkout, enter this HTTPS address, select the exported public certificate and sign in. Never transfer the private key. Stop billing before restoring backups.").pack(anchor="w",pady=14)
        update()

    def gst(self):
        today=date.today()
        top=self.bar()
        self.start=self.field(top,"From",today.replace(day=1).isoformat())
        self.end=self.field(top,"To",today.isoformat())
        self.button(top,"Run report",self.load_tax)
        self.button(top,"Export Excel",self.export_tax)
        ttk.Label(self.area,text="Use YYYY-MM-DD. Recorded GST includes signed returns. Check discounts before filing.").pack(anchor="w")
        self.summary=self.table(self.area,("GST rate","Line gross","Recorded GST","Gross less GST"))
        self.detail=self.table(self.area,("Invoice","Date","Customer","Item","HSN","Qty","Gross","GST"))
        self.load_tax()

    def load_tax(self):
        self.summary.delete(*self.summary.get_children())
        self.detail.delete(*self.detail.get_children())
        self.status.set("")
        rows=tax_report.recorded_tax_lines(self.start.get(),self.end.get())
        totals=defaultdict(lambda:[0,0])
        for r in rows:
            pair=totals[float(r["tax_rate"] or 0)]
            pair[0]+=db._paise(r["subtotal"])
            pair[1]+=db._paise(r["gst_amount"])
            self.detail.insert("","end",values=(r["bill_no"],r["bill_date"][:10],r["customer_name"],
                r["product_name"],r["hsn"] or "Missing",r["quantity"],r["subtotal"],r["gst_amount"]))
        for rate,(gross,tax) in sorted(totals.items()):
            self.summary.insert("","end",values=(f"{rate:g}%",f"{gross/100:,.2f}",f"{tax/100:,.2f}",f"{(gross-tax)/100:,.2f}"))
        count=len({r["bill_id"] for r in rows})
        self.status.set(f"{count} documents    •    GST ₹{sum(x[1] for x in totals.values())/100:,.2f}    •    "
                        f"{sum(not r['hsn'] for r in rows)} lines without recorded HSN")

    def export_tax(self):
        self.load_tax()
        folder=filedialog.askdirectory(parent=self.window)
        if folder:
            self.status.set("Saved "+tax_report.export_recorded_tax(self.start.get(),self.end.get(),folder))

    def register(self):
        self.clear()
        top=self.bar()
        self.find=self.field(top,"Customer, phone or number","",24)
        self.find.bind("<KeyRelease>",lambda _:self.filter())
        self.stage=ttk.Combobox(top,values=("All","Quotation","Confirmed","Invoiced","Partial","Dispatched","Cancelled","Voided"),state="readonly",width=13)
        self.stage.current(0)
        self.stage.pack(side="left",padx=6)
        self.stage.bind("<<ComboboxSelected>>",lambda _:self.filter())
        self.button(top,"Refresh",self.refresh)
        self.button(top,"New quotation",self.editor)
        self.grid=self.table(self.area,("Number","Customer","Phone","Due","Status","Amount","Invoice"))
        self.grid.bind("<<TreeviewSelect>>",lambda _:self.preview())
        self.items=self.table(self.area,("Item","Code","HSN","Qty","Price","Total"))
        controls=self.bar()
        for label,fn in (("Edit",lambda:self.editor(self.selected())),("Confirm",lambda:self.transition("Confirmed")),
                         ("Invoice",self.convert),("Dispatch",lambda:self.transition("Dispatched")),
                         ("Partial dispatch",self.partial_dispatch),
                         ("Export document",self.export),("Cancel",lambda:self.transition("Cancelled"))):
            self.button(controls,label,fn)
        self.mode=ttk.Combobox(controls,values=("Cash","UPI"),width=7,state="readonly")
        self.mode.current(0)
        self.mode.pack(side="left",padx=5)
        self.refresh()

    def refresh(self):
        self.docs={d["id"]:d for d in orders.documents()}
        self.filter()

    def filter(self):
        self.grid.delete(*self.grid.get_children())
        self.items.delete(*self.items.get_children())
        term=self.find.get().lower().strip()
        for n,d in self.docs.items():
            number=f"SO-{n:06d}"
            if self.stage.get() not in ("All",d["stage"]):
                continue
            if term not in (number+" "+d["customer"]+" "+d["phone"]).lower():
                continue
            status=f"Partial {d['dispatched_units']}/{d['ordered_units']}" if d["stage"]=="Partial" else d["stage"]
            self.grid.insert("","end",iid=str(n),values=(number,d["customer"],d["phone"],d["due"],
                             status,f"₹{orders.total(d['lines'])/100:,.2f}",d["bill_no"] or ""))
        self.status.set(f"{len(self.grid.get_children())} documents. Stock and ledger post only at invoice. "
                        "Partial dispatch tracks delivered units and backorders.")

    def selected(self):
        if not self.grid.selection():
            raise ValueError("Select a document first.")
        return self.docs[int(self.grid.selection()[0])]

    def preview(self):
        if not self.grid.selection():
            return
        d=self.selected()
        self.items.delete(*self.items.get_children())
        for line in d["lines"]:
            self.items.insert("","end",values=(line["product_name"],line["product_code"],line["hsn"],
                line["quantity"],line["expected_paise"]/100,orders.total([line])/100))
        progress=""
        if d["stage"] in ("Invoiced","Partial","Dispatched"):
            progress=f"    •    Dispatched {d['dispatched_units']}/{d['ordered_units']}"
        self.status.set("Created by "+d["operator"]+"    •    "+d["updated"]+"    "+d["note"]+progress)

    def transition(self,target):
        d=self.selected()
        if messagebox.askyesno("Update document",f"Set SO-{d['id']:06d} to {target}?",parent=self.window):
            orders.advance(d,target,self.user)
            self.refresh()

    def convert(self):
        d=self.selected()
        if d["stage"]!="Confirmed":
            raise ValueError("Select a confirmed sales order.")
        prompt=f"{d['customer']}  •  ₹{orders.total(d['lines'])/100:,.2f} by {self.mode.get()}\nPayment received? This creates the bill and deducts stock."
        if messagebox.askyesno("Create invoice",prompt,parent=self.window):
            bill=orders.invoice(d,self.mode.get(),self.user)
            self.refresh()
            self.status.set(f"Bill ID {bill} created. Open Bills History to print the invoice.")

    def partial_dispatch(self):
        d=self.selected()
        if d["stage"] not in ("Invoiced","Partial") or d["remaining_units"]<=0:
            raise ValueError("Select an invoiced order with quantities left to dispatch.")
        self.clear()
        ttk.Label(self.area,text=f"Partial dispatch  SO-{d['id']:06d}  /  {d['customer']}",
                  font=("Segoe UI",15,"bold")).pack(anchor="w",pady=6)
        top=self.bar()
        note=self.field(top,"Dispatch note","",36)
        request_key=uuid4().hex
        grid=self.table(self.area,("Item","Ordered","Dispatched","Remaining","Dispatch now"))
        row=self.bar()
        qty=self.field(row,"Dispatch qty","1",6)
        planned={}
        line_map={int(line["product_id"]):line for line in d["lines"]}
        def draw():
            grid.delete(*grid.get_children())
            for pid,line in line_map.items():
                grid.insert("","end",iid=str(pid),values=(line["product_name"],line["quantity"],
                    line["dispatched"],line["remaining"],planned.get(pid,0)))
            left=int(d["remaining_units"])-sum(planned.values())
            self.status.set(f"Planned {sum(planned.values())} unit(s); {left} unit(s) stay on backorder. "
                            "Stock and ledger were already posted at invoice.")
        def selected_pid():
            if not grid.selection():
                raise ValueError("Select an order line first.")
            return int(grid.selection()[0])
        def update():
            pid=selected_pid()
            try:
                number=int(qty.get())
            except (TypeError,ValueError):
                raise ValueError("Enter a whole dispatch quantity.")
            line=line_map[pid]
            if not 0<=number<=int(line["remaining"]):
                raise ValueError(f"Enter between 0 and {line['remaining']} for this line.")
            if number:
                planned[pid]=number
            else:
                planned.pop(pid,None)
            draw()
        def fill():
            planned.clear()
            planned.update({pid:int(line["remaining"]) for pid,line in line_map.items()
                            if int(line["remaining"])>0})
            draw()
        def post():
            if not planned:
                raise ValueError("Set at least one dispatch quantity.")
            total_planned=sum(planned.values())
            if messagebox.askyesno("Post dispatch",
                    f"Dispatch {total_planned} unit(s) from SO-{d['id']:06d}?",parent=self.window):
                result=orders.dispatch(d,planned,self.user,note.get(),request_id=request_key)
                self.register()
                if self.grid.exists(str(d["id"])):
                    self.grid.selection_set(str(d["id"]))
                self.status.set(f"SO-{d['id']:06d}: dispatched {total_planned} unit(s); "
                                f"{result['remaining_units']} unit(s) remaining.")
        self.button(row,"Set line quantity",update)
        self.button(row,"Fill all remaining",fill)
        bottom=self.bar()
        self.button(bottom,"Post dispatch",post)
        self.button(bottom,"Back",self.register)
        draw()

    def export(self):
        d=self.selected()
        folder=filedialog.askdirectory(parent=self.window)
        if folder:
            fresh=next(row for row in orders.documents() if row["id"]==d["id"])
            if fresh["revision"]!=d["revision"]:
                raise ValueError("Document changed. Refresh before exporting.")
            self.status.set("Saved "+str(orders.export(fresh,folder)))

    def editor(self,existing=None):
        if existing and existing["stage"]!="Quotation":
            raise ValueError("Only quotations can be edited.")
        data=existing or {}
        self.clear()
        first=self.bar()
        customer=self.field(first,"Customer",data.get("customer",""),24)
        phone=self.field(first,"Phone",data.get("phone",""))
        due=self.field(first,"Due YYYY-MM-DD",data.get("due",""),13)
        note=self.field(self.bar(),"Notes",data.get("note",""),70)
        catalog={p["id"]:p for p in db.get_all_products()}
        qty={line["product_id"]:line["quantity"] for line in data.get("lines",[])}
        top=self.bar()
        search=self.field(top,"Search product","",30)
        units=self.field(top,"Quantity","1",6)
        stock=self.table(self.area,("Name","Code","Available","Price"))
        basket=self.table(self.area,("Item","Quantity","Unit price","Amount"))
        def lookup(*_):
            stock.delete(*stock.get_children())
            for pid,p in catalog.items():
                if search.get().lower() in (p["name"]+" "+(p["product_code"] or "")).lower():
                    stock.insert("","end",iid=str(pid),values=(p["name"],p["product_code"] or "",p["quantity"],p["selling_price"]))
        def draw():
            basket.delete(*basket.get_children())
            amount=0
            for pid,num in qty.items():
                p=catalog.get(pid,{})
                price=db._paise(p.get("selling_price",0))
                amount+=price*num
                basket.insert("","end",iid=str(pid),values=(p.get("name","Unavailable"),num,price/100,price*num/100))
            self.status.set(f"Current catalog prices    •    ₹{amount/100:,.2f}    •    No stock reserved")
        def add():
            if not stock.selection() or not units.get().isdigit() or int(units.get())<1:
                raise ValueError("Select a product and enter a positive quantity.")
            pid=int(stock.selection()[0])
            qty[pid]=qty.get(pid,0)+int(units.get())
            draw()
        def remove():
            if basket.selection():
                qty.pop(int(basket.selection()[0]))
                draw()
        def save():
            number=orders.save(customer.get(),phone.get(),due.get(),qty,self.user,note.get(),existing)
            self.register()
            self.grid.selection_set(str(number))
        search.bind("<KeyRelease>",lookup)
        self.button(top,"Add",add)
        bottom=self.bar()
        self.button(bottom,"Remove line",remove)
        self.button(bottom,"Save quotation",save)
        self.button(bottom,"Back",self.register)
        lookup()
        draw()
