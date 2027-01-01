# Preview template. Copy into the approved isolated stage's packaging directory.
from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files

stage = Path(SPECPATH).parent
src = stage / 'source' / 'inventory-system'
shared = stage / 'source' / 'yuva_owner' / 'assets'
modules = '''main constants database settings_manager theme privacy_notice helpers validators
i18n excel_handler invoice_generator balance_sheet_export opening_balance_widget windowed_streams
inventory_tracking authorization account_admin account_recovery recovery_ui stock_management operations sales_orders tax_report stock_labels entitlement network_checkout
shop_client shop_api shop_host terminal_service device_registry device_management owner_business
owner_command owner_invoices owner_reversal_preview reversal_evidence expenses_page shortcuts'''.split()
ui_modules = ['ui.billing_page', 'ui.bills_history_page', 'ui.customers_page', 'ui.damage_page', 'ui.dashboard_home', 'ui.dashboard_page', 'ui.excel_import_wizard', 'ui.expenses_page', 'ui.first_run_setup', 'ui.inventory_page', 'ui.login_page', 'ui.operations_page', 'ui.purchase_history_page', 'ui.purchase_page', 'ui.recharge_page', 'ui.reports_page', 'ui.sales_tools', 'ui.services_page', 'ui.settings_page', 'ui.stock_adjust_page', 'ui.stock_manager_page', 'ui.suppliers_page', 'ui.table_rows', 'ui.tempered_glass_page', 'ui.ui_kit', 'ui.xerox_page']
data = [(str(src / 'assets' / 'logo.ico'), 'assets')]
data += [(str(shared / 'materials' / n), 'yuva_owner/assets/materials')
         for n in ('traditional.png', 'stoned.png', 'chalkboard.png')]
data += [(str(shared / 'fonts' / 'kanakku_chalk.ttf'), 'yuva_owner/assets/fonts')]
data += collect_data_files('customtkinter')
a = Analysis([str(src / 'main.py')], pathex=[str(src)], binaries=[], datas=data,
             runtime_hooks=[str(stage / 'packaging' / 'runtime_xdg.py')],
             hiddenimports=modules + ui_modules, excludes=['chardet', 'reset_local_admin'], noarchive=False)
# Omit development headers, test fixtures and debug/data files.
_omit = {'.h', '.hpp', '.pxd', '.pyx', '.cc', '.cpp', '.c', '.pyi', '.pdb', '.map',
         '.log', '.db', '.sqlite', '.sqlite3', '.key', '.pfx', '.p12', '.jks'}
def runtime_data(entry):
    name = entry[0].replace('\\', '/').lower()
    parts = name.split('/')
    return not (set(parts) & {'tests', 'test', 'testing'} or Path(name).suffix in _omit
                or parts[-1] in {'.env', 'key.properties', 'settings.json'})
a.datas = [entry for entry in a.datas if runtime_data(entry)]
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name='KanakkuPillai',
          debug=False, strip=False, upx=False, console=False)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name='KanakkuPillai')
