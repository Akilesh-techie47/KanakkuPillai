"""Purchasing, receiving and physical stock controls."""
from datetime import date
from tkinter import ttk, filedialog, messagebox
from uuid import uuid4
import database as db
import operations as ops
import stock_labels
from constants import APP_NAME
from ui.sales_tools import Workspace


class Operations(Workspace):
    def __init__(self, window, user, tool):
        import tkinter as tk
        self.window,self.user=window,user
        self.title="Purchasing & stock"
        window.title(APP_NAME+"  |  "+self.title)
        window.geometry("1090x680")
        window.minsize(870,560)
        window.configure(bg="#f1f5f9")
        header=tk.Frame(window,bg="#122b40")
        header.pack(fill="x")
        tk.Label(header,text=f"{APP_NAME}   /   OPERATIONS",fg="white",bg="#122b40",
                 font=("Segoe UI",13,"bold"),padx=16,pady=16).pack(side="left")
        self.area=ttk.Frame(window,padding=16)
        self.area.pack(expand=True,fill="both")
        self.status=tk.StringVar(window)
        tk.Label(window,textvariable=self.status,bg="#daf1e9",fg="#154839",anchor="w",
                 font=("Segoe UI",10),padx=16,pady=10,wraplength=830).pack(fill="x")
        routes={"purchase":("Orders",self.register),"tax":("Purchase GST",self.taxes),
                "transfer":("Stock transfers",self.transfer),"labels":("Barcode labels",self.labels)}
        for label,fn in routes.values():
            self.button(header,label,fn)
        routes[tool][1]()

    def heading(self,text):
        self.clear()
        ttk.Label(self.area,text=text,font=("Segoe UI",16,"bold")).pack(anchor="w",pady=6)

    def pick(self,tree):
        if not tree.selection():
            raise ValueError("Select a row first.")
        return int(tree.selection()[0])

    def catalog(self):
        self.products={p["id"]:p for p in db.get_all_products()}
        search=self.field(self.bar(),"Find by name or code","",38)
        tree=self.table(self.area,("Product","Code","Shop qty","Cost","Price"))
        def filter_rows(*_):
            tree.delete(*tree.get_children())
            for pid,p in self.products.items():
                if search.get().strip().lower() in (p["name"]+" "+(p["product_code"] or "")).lower():
                    tree.insert("","end",iid=str(pid),values=(p["name"],p["product_code"] or "",p["quantity"],p["purchase_price"],p["selling_price"]))
        search.bind("<KeyRelease>",filter_rows)
        filter_rows()
        return tree

    def register(self):
        self.heading("Purchase orders")
        bar=self.bar()
        self.button(bar,"New order",self.new_order)
        self.button(bar,"Receive delivery",lambda:self.receive(selected()))
        self.button(bar,"Export PO",lambda:self.export_po(selected()))
        self.button(bar,"Close undelivered balance",lambda:close(selected()))
        state=ttk.Combobox(bar,state="readonly",values=["Outstanding","All","Completed"],width=16)
        state.current(0)
        state.pack(side="left",padx=10)
        grid=self.table(self.area,("PO","Supplier","Due","Item","Ordered","Received","Open","Open INR","Status"))
        def selected():
            return int(grid.item(str(self.pick(grid)),"values")[0])
        def close(number):
            if messagebox.askyesno("Close balance",f"Close every pending line of PO {number}? Received stock stays unchanged.",parent=self.window):
                ops.close_order(number,self.user)
                load()
        def load(*_):
            grid.delete(*grid.get_children())
            count=set()
            amount=overdue=0
            for i,r in enumerate(ops.outstanding(),1):
                remaining=r["remaining"] if r["status"] in ("Open","Partial") else 0
                if remaining:
                    count.add(r["id"])
                    amount+=remaining*r["cost"]
                    if r["due"] and r["due"]<date.today().isoformat():
                        overdue+=1
                if state.current()==0 and not remaining or state.current()==2 and remaining:
                    continue
                grid.insert("","end",iid=str(i),values=(r["id"],r["vendor"],r["due"],r["name"],r["ordered"],
                    r["received"],remaining,f"{remaining*r['cost']/100:,.2f}",r["status"]))
            self.status.set(f"{len(count)} outstanding orders    •    ₹{amount/100:,.2f} remaining    •    {overdue} overdue lines")
        state.bind("<<ComboboxSelected>>",load)
        load()

    def export_po(self,number):
        from openpyxl import Workbook
        from datetime import datetime
        from pathlib import Path
        folder=filedialog.askdirectory(parent=self.window)
        if not folder:
            return
        lines=[r for r in ops.outstanding() if r["id"]==number]
        book=Workbook()
        sheet=book.active
        sheet.title="Purchase order"
        sheet.append(["Purchase order",number,lines[0]["vendor"],lines[0]["due"]])
        sheet.append(["Note",lines[0]["note"]])
        sheet.append(["Product","Ordered","Received","Unit cost","Order value","Status"])
        for r in lines:
            sheet.append([r["name"],r["ordered"],r["received"],r["cost"]/100,r["cost"]*r["ordered"]/100,r["status"]])
        sheet.append(["Total INR",None,None,None,sum(r["cost"]*r["ordered"] for r in lines)/100])
        for row in sheet:
            for cell in row:
                if isinstance(cell.value,str):
                    cell.data_type="s"
        for col in "ABCDEF":
            sheet.column_dimensions[col].width=25
        path=Path(folder)/f"PO_{number}_{datetime.now():%Y%m%d%H%M%S%f}.xlsx"
        book.save(path)
        self.status.set("Saved "+str(path))

    def new_order(self):
        self.heading("New purchase order")
        suppliers=db.get_all_suppliers()
        bar=self.bar()
        combo=ttk.Combobox(bar,values=[f"{p['name']} (#{p['id']})" for p in suppliers],width=30,state="readonly")
        combo.pack(side="left")
        if suppliers:
            combo.current(0)
        due=self.field(bar,"Due YYYY-MM-DD","",12)
        note=self.field(bar,"Note","",28)
        stock=self.catalog()
        row=self.bar()
        quantity=self.field(row,"Order qty","1",8)
        cost=self.field(row,"Unit cost incl. tax","",12)
        basket=self.table(self.area,("Item","Qty","Unit cost","Total INR"))
        lines={}
        def fill(*_):
            if stock.selection():
                cost.delete(0,"end")
                cost.insert(0,self.products[self.pick(stock)]["purchase_price"])
        def draw():
            basket.delete(*basket.get_children())
            value=0
            for pid,(qty,price) in lines.items():
                basket.insert("","end",iid=str(pid),values=(self.products[pid]["name"],qty,price,qty*ops.amount(price)/100))
                value+=qty*ops.amount(price)
            self.status.set(f"Order value ₹{value/100:,.2f}. Saving does not change stock.")
        def add():
            qty=int(quantity.get())
            ops.positive(qty)
            ops.amount(cost.get())
            lines[self.pick(stock)]=(qty,cost.get())
            draw()
        def remove():
            lines.pop(self.pick(basket))
            draw()
        def save():
            if combo.current()<0:
                raise ValueError("Add a supplier under Purchase → Suppliers first.")
            po=ops.create_order(suppliers[combo.current()]["id"],due.get(),lines,self.user,note.get())
            self.register()
            self.status.set(f"PO {po} saved.")
        stock.bind("<<TreeviewSelect>>",fill)
        self.button(row,"Add / update",add)
        self.button(row,"Remove",remove)
        self.button(row,"Save order",save)
        if not suppliers:
            self.status.set("Create a supplier in the Purchase module first.")

    def receive(self,number):
        lines={r["product"]:r for r in ops.outstanding() if r["id"]==number and r["status"] in ("Open","Partial")}
        if not lines:
            raise ValueError("No remaining quantities.")
        self.heading(f"Receive PO {number}  /  "+next(iter(lines.values()))["vendor"])
        bar=self.bar()
        ref=self.field(bar,"Supplier invoice","",24)
        mode=ttk.Combobox(bar,values=["Cash","UPI"],state="readonly",width=9)
        mode.current(0)
        mode.pack(side="left")
        grid=self.table(self.area,("Item","Remaining","Unit cost","Receive now","Amount"))
        delivery={}
        bottom=self.bar()
        qty=self.field(bottom,"Delivered units","1",8)
        request_key=uuid4().hex
        def draw():
            grid.delete(*grid.get_children())
            for pid,r in lines.items():
                grid.insert("","end",iid=str(pid),values=(r["name"],r["remaining"],r["cost"]/100,
                            delivery.get(pid,0),delivery.get(pid,0)*r["cost"]/100))
            self.status.set(f"Receipt ₹{sum(lines[k]['cost']*v for k,v in delivery.items())/100:,.2f} • Include all lines from this invoice before posting.")
        def update():
            pid=self.pick(grid)
            q=int(qty.get())
            if not 0<=q<=lines[pid]["remaining"]:
                raise ValueError("Quantity exceeds remaining balance.")
            if q:
                delivery[pid]=q
            else:
                delivery.pop(pid,None)
            draw()
        def all_lines():
            delivery.update({pid:r["remaining"] for pid,r in lines.items()})
            draw()
        def post():
            if not delivery or not ref.get().strip():
                raise ValueError("Enter invoice reference and received quantities.")
            if messagebox.askyesno("Post paid receipt",f"Add {sum(delivery.values())} units and record payment by {mode.get()}?",parent=self.window):
                ids=ops.receive(number,delivery,ref.get(),mode.get(),self.user,request_id=request_key)
                self.register()
                self.status.set(f"Received {len(ids)} lines. Enter the supplier tax amounts under Purchase GST.")
        self.button(bottom,"Set quantity",update)
        self.button(bottom,"Receive all remaining",all_lines)
        self.button(bottom,"Post receipt",post)
        draw()
        ttk.Label(self.area,text="Already posted against this purchase order",font=("Segoe UI",10,"bold")).pack(anchor="w",pady=(6,0))
        history=self.table(self.area,("Posted","Invoice","Product","Qty","Amount INR","Mode","Operator"))
        for entry in ops.receipts(number):
            history.insert("","end",values=(entry["purchase_date"][:10],entry["invoice_ref"],entry["product_name"],
                entry["quantity"],f"{entry['total_amount']:,.2f}",entry["payment_mode"],entry["operator"] or ""))

    def transfer(self):
        self.heading("Transfer stock")
        stock=self.catalog()
        bar=self.bar()
        source=self.field(bar,"From","SHOP")
        destination=self.field(bar,"To","STORE")
        qty=self.field(bar,"Qty","1",6)
        balances=self.table(self.area,("Product","Location","Units"))
        for r in ops.rows("SELECT p.name,b.location,b.units FROM warehouse_balances b JOIN products p ON p.id=b.product ORDER BY p.name"):
            balances.insert("","end",values=tuple(r.values()))
        history=self.table(self.area,("Date","Product","From","To","Units","Operator"))
        for r in ops.rows("SELECT created,name,source,destination,units,operator FROM warehouse_moves ORDER BY id DESC LIMIT 100"):
            history.insert("","end",values=tuple(r.values()))
        def move():
            pid=self.pick(stock)
            if messagebox.askyesno("Confirm transfer",f"{self.products[pid]['name']} × {qty.get()} from {source.get()} to {destination.get()}?",parent=self.window):
                ops.transfer(pid,source.get(),destination.get(),int(qty.get()),self.user)
                self.transfer()
        self.button(bar,"Move stock",move)
        self.status.set("Only SHOP stock can be sold. Enter another location name to store stock separately.")

    def labels(self):
        self.heading("Code 128 barcode labels")
        tree=self.catalog()
        tree.config(selectmode="extended")
        bar=self.bar()
        copies=self.field(bar,"Copies per product","1",7)
        paper=ttk.Combobox(bar,values=["A4 · 24 labels","Thermal · 65 × 35 mm"],state="readonly",width=23)
        paper.current(0)
        paper.pack(side="left")
        def assign():
            pid=self.pick(tree)
            code=stock_labels.assign(pid)
            self.labels()
            self.status.set("Product code: "+code)
        def generate():
            if not tree.selection():
                raise ValueError("Select one or more products.")
            folder=filedialog.askdirectory(parent=self.window)
            if folder:
                path=stock_labels.labels([self.products[int(pid)] for pid in tree.selection()],int(copies.get()),folder,paper.current()==1)
                self.status.set("Saved "+str(path))
        self.button(bar,"Assign missing code",assign)
        self.button(bar,"Create PDF",generate)
        self.status.set("Select products with Ctrl or Shift. Print at actual size and test your scanner before printing a batch.")

    def taxes(self):
        self.heading("Purchase GST reconciliation")
        bar=self.bar()
        today=date.today()
        start=self.field(bar,"From",today.replace(day=1).isoformat())
        end=self.field(bar,"To",today.isoformat())
        grid=self.table(self.area,("Date","Supplier","Invoice","Product","Gross","CGST","SGST","IGST","Review"))
        bottom=self.bar()
        fields=[self.field(bottom,key,"0",10) for key in ("CGST","SGST","IGST")]
        def load():
            grid.delete(*grid.get_children())
            values=ops.inward(start.get(),end.get())
            for r in values:
                is_return=(bool(r.get("return_of")) or (r.get("quantity") or 0)<0
                           or (r.get("total_amount") or 0)<0)
                sign=-1 if is_return else 1
                taxes=[sign*r[k]/100 if r[k] is not None else "" for k in ("central","state","integrated")]
                status=ops.tax_status(r)
                issues=[x for x in ops.tax_review_reasons(r) if x!=status]
                review_text=" | ".join([status]+issues)
                grid.insert("","end",iid=str(r["id"]),values=(r["purchase_date"][:10],r["supplier_name"],r["invoice_ref"],
                    r["product_name"],r["total_amount"],*taxes,review_text))
            summary=ops.summarize_inward(values)
            self.status.set(f"{summary['flagged']} review flag(s) • {summary['pending']} line(s) without tax • "
                f"{summary['derived']} return line(s) with derived tax • {summary['awaiting']} return line(s) awaiting original tax. "
                "Return tax is derived from the original purchase and subtracted on export.")
        def fill(*_):
            if grid.selection():
                for field,value in zip(fields,grid.item(grid.selection()[0],"values")[5:8]):
                    field.delete(0,"end")
                    field.insert(0,value or "0")
        def save():
            selected=ops.rows("SELECT p.quantity,p.total_amount,pr.purchase_id AS return_of "
                "FROM purchases p LEFT JOIN purchase_returns pr ON pr.return_purchase_id=p.id "
                "WHERE p.id=?",(self.pick(grid),))
            if selected and (selected[0]["return_of"] or (selected[0]["quantity"] or 0)<0):
                raise ValueError("Return tax is derived from the original purchase. Select the original purchase to change its tax.")
            ops.record_tax(self.pick(grid),*[f.get() for f in fields],self.user)
            load()
        def export():
            import tax_report
            folder=filedialog.askdirectory(parent=self.window)
            if folder:
                self.status.set("Saved "+tax_report.export_recorded_tax(start.get(),end.get(),folder))
        grid.bind("<<TreeviewSelect>>",fill)
        self.button(bar,"Refresh",load)
        self.button(bar,"Export GST workbook",export)
        self.button(bottom,"Save line tax",save)
        load()
