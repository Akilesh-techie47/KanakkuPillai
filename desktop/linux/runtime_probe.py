"""Exercise staged RC16 source with a synthetic profile and no network."""
import io
import json
import os
from pathlib import Path
import sys

stage=Path(sys.argv[1]).resolve()
if not (stage/'.synthetic-rc16').is_file(): raise RuntimeError('Missing synthetic marker')
os.environ['APPDATA']=str(stage/'roaming'); os.environ['LOCALAPPDATA']=str(stage/'local')
os.environ['MPLCONFIGDIR']=str(stage/'matplotlib'); os.environ['HOME']=str(stage/'home')
os.environ['PYTHONNOUSERSITE']='1'
def guard(event,args):
    if event in ('socket.connect','socket.bind','subprocess.Popen','os.system','os.startfile'):
        raise RuntimeError('External operation blocked: '+event)
sys.addaudithook(guard)
sys.frozen=True; sys._MEIPASS=str(stage/'source')
sys.path.insert(0,str(stage/'source/inventory-system'))
import PIL
assert PIL.__version__=='13.0.0'
import constants, database as db, excel_handler as excel
assert constants.BUILD_ID=='3.3.0-rc18-linux-test'
base=stage/'roaming'/constants.CANDIDATE_DATA_DIR
assert Path(excel.EXPORT_DIR).resolve()==base/'exports'
db.initialize_database()
assert db.create_first_admin('synthetic_admin','Synthetic123!')
import authorization as auth, account_admin as accounts, stock_management as stock
admin=auth.issue(db.validate_user('synthetic_admin','Synthetic123!'))
accounts.create(admin,'synthetic_stock','Synthetic123!','stock_manager')
manager=auth.issue(db.validate_user('synthetic_stock','Synthetic123!'))
pid=db.add_product('Synthetic paper','Stationery',5,10,20,product_code='SYN16')
auth.bind_desktop(manager); stock.count(manager,'synthetic-count-16',pid,5,6,'Synthetic count')
try: db.create_bill('Synthetic',[])
except PermissionError: pass
else: raise AssertionError('Stock Manager billing was permitted')
auth.bind_desktop(admin)
# Test recovery last so the rest of the probe runs with the initial session.
import matplotlib.pyplot as plt
from ui.dashboard_page import _fig_to_ctk
fig,ax=plt.subplots(); ax.plot([1,2],[2,3]); image=_fig_to_ctk(fig,200,100)
assert image is not None
from PIL import Image,UnidentifiedImageError
try: Image.open(io.BytesIO(b'GIF89a'+b'\x00'*30),formats=('PNG',))
except UnidentifiedImageError: pass
else: raise AssertionError('Non-PNG accepted')
sample=stage/'synthetic.xlsx'
from openpyxl import Workbook,load_workbook
wb=Workbook(); ws=wb.active; ws.append(['Product Name','Quantity','Purchase Price','Selling Price'])
ws.append(['Synthetic paper',2,10,20]); wb.save(sample)
preview=excel.preview_import(str(sample)); assert preview is not None
out=excel.export_inventory_to_excel(); assert Path(out).resolve().is_relative_to(base/'exports')
check=load_workbook(out,read_only=True); assert check.sheetnames; check.close()
items=[{'item_type':'product','product_id':pid,'product_name':'Synthetic paper',
        'quantity':1,'selling_price':20,'purchase_price':10,'mrp':20}]
bill,error=db.create_bill('Synthetic customer',items,payment_mode='Cash',cash_amount=20,
                         created_by='synthetic_admin',request_id='synthetic-bill-16')
assert bill and not error and db.get_product_by_id(pid)['quantity']==5
import invoice_generator as inv
pdf=Path(inv.generate_cash_bill({'id':bill,'bill_no':'SYN16','total_amount':20,
    'payment_mode':'Cash','cash_amount':20},db.get_bill_items(bill),'Synthetic customer'))
assert pdf.resolve().is_relative_to(base) and pdf.read_bytes().startswith(b'%PDF')
backup=db.create_backup(str(base/'backups'),created_by='synthetic_admin')
assert backup and db.verify_backup_integrity(backup)[0]
auth.bind_desktop(None)
print(json.dumps({'status':'passed','checks':['Pillow 13 import','isolated export path','stock role denial',
    'chart PNG rendering','non-PNG rejected','Excel preview/export roundtrip','admin bill/stock',
    'PDF receipt','backup integrity'],'limits':'Source-only synthetic; no installed or physical UI.'}))

from account_recovery import enroll, redeem
code=enroll(admin,'Synthetic123!')
assert redeem('synthetic_admin',code,'SyntheticReset456!')
assert not auth.live(admin)
assert not redeem('synthetic_admin',code,'SyntheticReset789!')
assert db.validate_user('synthetic_admin','SyntheticReset456!')
print('Owner recovery, replay denial and session invalidation passed')
