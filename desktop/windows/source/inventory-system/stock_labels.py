"""Code 128 shelf and product labels, A4 sheets or single thermal labels."""
from datetime import datetime
from pathlib import Path
from reportlab.pdfgen.canvas import Canvas
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.graphics.barcode.code128 import Code128
import database as db


def assign(pid):
    c=db.get_connection()
    try:
        c.execute("BEGIN IMMEDIATE")
        p=c.execute("SELECT product_code FROM products WHERE id=?",(pid,)).fetchone()
        if not p:
            raise ValueError("Select an existing product.")
        code=db._normalize_identifier(p[0]) or f"YB{pid:08d}"
        try:
            db._assert_unique_identifier(c, code, exclude_product_id=pid,
                                         label="Product code")
        except ValueError:
            c.rollback()
            raise ValueError(
                "Duplicate code. Set a unique product code in Inventory.") from None
        if p[0] != code:
            c.execute("UPDATE products SET product_code=?, updated_at=? WHERE id=?",
                      (code,db._now(),pid))
        c.commit()
        return code
    finally:
        c.close()


def labels(products, copies, directory, thermal=False):
    if not products or not 1<=copies<=500 or len(products)*copies>5000:
        raise ValueError("Select products and enter 1–500 copies, up to 5,000 labels.")
    w,h=65*mm,35*mm
    entries=[]
    for p in products:
        code=p["product_code"] or ""
        if not code or not code.isascii() or not code.isprintable():
            raise ValueError("Assign a printable ASCII product code first.")
        bar=Code128(code,barWidth=.25*mm,barHeight=13*mm,quiet=True,lquiet=3*mm,rquiet=3*mm)
        if bar.width>w-4*mm:
            raise ValueError(f"Code too wide for 65 mm label: {code}")
        entries.append((p,bar))
    path=Path(directory)/f"Labels_{datetime.now():%Y%m%d_%H%M%S_%f}.pdf"
    pdf=Canvas(str(path),pagesize=(w,h) if thermal else A4)
    count=0
    for product,bar in entries:
        for _ in range(copies):
            i=count%(1 if thermal else 24)
            if count and not i:
                pdf.showPage()
            x=0 if thermal else (A4[0]-3*w)/2+(i%3)*w
            y=0 if thermal else (A4[1]-8*h)/2+(7-i//3)*h
            pdf.setFont("Helvetica-Bold",9)
            name=product["name"]
            while pdf.stringWidth(name,"Helvetica-Bold",9)>w-6*mm:
                name=name[:-1]
            pdf.drawCentredString(x+w/2,y+30*mm,name)
            bar.drawOn(pdf,x+(w-bar.width)/2,y+14*mm)
            pdf.setFont("Helvetica",9)
            pdf.drawCentredString(x+w/2,y+9*mm,product["product_code"])
            pdf.setFont("Helvetica-Bold",11)
            pdf.drawCentredString(x+w/2,y+3*mm,f"Rs. {product['selling_price']:,.2f}")
            count+=1
    pdf.save()
    return path
