package com.kanakkupillai.mobile;

import android.content.ContentValues;
import android.content.Context;
import android.database.Cursor;
import android.database.sqlite.SQLiteDatabase;
import android.database.sqlite.SQLiteOpenHelper;
import android.database.sqlite.SQLiteConstraintException;
import java.util.*;

/** Private on-device database and service boundary; no arbitrary SQL channel. */
final class ShopStore extends SQLiteOpenHelper {
    private long session=0;
    private long sessionEpoch=0;
    private final SessionWindow workspaceWindow=new SessionWindow();
    private static long elapsed(){return android.os.SystemClock.elapsedRealtime();}
    private void clearSession(){session=0;sessionEpoch=0;sharePermit=null;workspaceWindow.clear();}
    private boolean validSession(){if(session<=0||!workspaceWindow.valid(elapsed())){clearSession();return false;}return true;}
    synchronized void suspendWorkspace(){sharePermit=null;}
    synchronized void lockWorkspace(){sharePermit=null;if(validSession())workspaceWindow.lock(elapsed());}
    long requireOwner(SQLiteDatabase d){
        if(!d.inTransaction()||!Rules.ADMIN.equals(currentRole(d)))throw Rules.denied();
        return session;
    }
    private ReceiptSharePermit sharePermit;
    private static final byte[] DUMMY_SALT=new byte[16];
    ShopStore(Context c){super(c.getApplicationContext(),"kanakkupillai_mobile_v1.db",null,5);setWriteAheadLoggingEnabled(true);}
    @Override public void onConfigure(SQLiteDatabase d){d.setForeignKeyConstraintsEnabled(true);}
    @Override public void onCreate(SQLiteDatabase d){
        createPortableSchema(d);
        AccountGuard.migrate(d);
    }
    static void createPortableSchema(SQLiteDatabase d){
        d.execSQL("CREATE TABLE shop(id INTEGER PRIMARY KEY CHECK(id=1), name TEXT NOT NULL)");
        d.execSQL("CREATE TABLE users(id INTEGER PRIMARY KEY, username TEXT NOT NULL UNIQUE, salt BLOB NOT NULL, hash BLOB NOT NULL, iterations INTEGER NOT NULL CHECK(iterations>=600000), role TEXT NOT NULL CHECK(role IN ('ADMIN','STOCK_MANAGER','CASHIER')))");
        d.execSQL("CREATE TABLE throttle(id INTEGER PRIMARY KEY CHECK(id=1), failures INTEGER NOT NULL DEFAULT 0, locked_until INTEGER NOT NULL DEFAULT 0)");
        d.execSQL("INSERT INTO throttle(id) VALUES(1)");
        d.execSQL("CREATE TABLE products(id INTEGER PRIMARY KEY, sku TEXT NOT NULL UNIQUE, name TEXT NOT NULL, category TEXT NOT NULL, quantity INTEGER NOT NULL CHECK(quantity BETWEEN 0 AND 1000000), threshold INTEGER NOT NULL CHECK(threshold BETWEEN 0 AND 1000000), sell_paise INTEGER NOT NULL CHECK(sell_paise BETWEEN 0 AND 1000000000))");
        d.execSQL("CREATE TABLE sales(id INTEGER PRIMARY KEY, actor INTEGER NOT NULL REFERENCES users(id), request TEXT NOT NULL, request_payload TEXT NOT NULL, created INTEGER NOT NULL, total_paise INTEGER NOT NULL CHECK(total_paise BETWEEN 0 AND 1000000000000), UNIQUE(actor,request))");
        d.execSQL("CREATE TABLE sale_items(sale INTEGER NOT NULL REFERENCES sales(id), product INTEGER NOT NULL REFERENCES products(id), sku TEXT NOT NULL, name TEXT NOT NULL, qty INTEGER NOT NULL CHECK(qty>0), unit_paise INTEGER NOT NULL CHECK(unit_paise>=0), PRIMARY KEY(sale,product))");
        d.execSQL("CREATE TABLE movements(id INTEGER PRIMARY KEY, actor INTEGER NOT NULL REFERENCES users(id), product INTEGER NOT NULL REFERENCES products(id), delta INTEGER NOT NULL CHECK(delta<>0), before_qty INTEGER NOT NULL, after_qty INTEGER NOT NULL, reason TEXT NOT NULL, created INTEGER NOT NULL)");
        d.execSQL("CREATE TABLE audit(id INTEGER PRIMARY KEY, actor INTEGER NOT NULL REFERENCES users(id), action TEXT NOT NULL, object_id INTEGER NOT NULL, created INTEGER NOT NULL)");
        createV2(d);
        createV3(d);
        createV4(d);
    }
    private static void createV2(SQLiteDatabase d){
        d.execSQL("ALTER TABLE users ADD COLUMN active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0,1))");
        d.execSQL("CREATE TABLE suppliers(id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE, name TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0,1)))");
        d.execSQL("CREATE TABLE purchases(id INTEGER PRIMARY KEY, actor INTEGER NOT NULL REFERENCES users(id), supplier_id INTEGER NOT NULL REFERENCES suppliers(id), product_id INTEGER NOT NULL REFERENCES products(id), supplier_code TEXT NOT NULL, supplier_name TEXT NOT NULL, sku TEXT NOT NULL, product_name TEXT NOT NULL, invoice_ref TEXT NOT NULL, request TEXT NOT NULL, request_payload TEXT NOT NULL, quantity INTEGER NOT NULL CHECK(quantity BETWEEN 1 AND 1000000), free_qty INTEGER NOT NULL CHECK(free_qty BETWEEN 0 AND 1000000), unit_paise INTEGER NOT NULL CHECK(unit_paise BETWEEN 1 AND 1000000000), before_qty INTEGER NOT NULL CHECK(before_qty BETWEEN 0 AND 1000000), after_qty INTEGER NOT NULL CHECK(after_qty BETWEEN 0 AND 1000000 AND after_qty=before_qty+quantity+free_qty), total_paise INTEGER NOT NULL CHECK(total_paise BETWEEN 1 AND 1000000000000 AND total_paise=quantity*unit_paise), payment_mode TEXT NOT NULL CHECK(payment_mode='CASH'), tax_paise INTEGER NOT NULL CHECK(tax_paise=0), discount_paise INTEGER NOT NULL CHECK(discount_paise=0), created INTEGER NOT NULL, UNIQUE(actor,request), UNIQUE(supplier_id,invoice_ref))");
        d.execSQL("CREATE TABLE purchase_cash_journal(purchase_id INTEGER PRIMARY KEY REFERENCES purchases(id), debit_inventory_paise INTEGER NOT NULL CHECK(debit_inventory_paise>0), credit_cash_paise INTEGER NOT NULL CHECK(credit_cash_paise=debit_inventory_paise), created INTEGER NOT NULL)");
        d.execSQL("ALTER TABLE movements ADD COLUMN purchase_id INTEGER REFERENCES purchases(id)");
        d.execSQL("CREATE UNIQUE INDEX purchase_movement_unique ON movements(purchase_id) WHERE purchase_id IS NOT NULL");
        d.execSQL("CREATE UNIQUE INDEX purchase_audit_unique ON audit(object_id) WHERE action='CREATE_PURCHASE'");
        d.execSQL("CREATE TRIGGER purchase_journal_match BEFORE INSERT ON purchase_cash_journal WHEN NOT EXISTS(SELECT 1 FROM purchases p WHERE p.id=NEW.purchase_id AND p.total_paise=NEW.debit_inventory_paise) BEGIN SELECT RAISE(ABORT,'Purchase journal mismatch'); END");
        d.execSQL("CREATE TRIGGER purchase_movement_match BEFORE INSERT ON movements WHEN NEW.purchase_id IS NOT NULL AND NOT EXISTS(SELECT 1 FROM purchases p WHERE p.id=NEW.purchase_id AND p.actor=NEW.actor AND p.product_id=NEW.product AND p.before_qty=NEW.before_qty AND p.after_qty=NEW.after_qty AND NEW.delta=p.quantity+p.free_qty) BEGIN SELECT RAISE(ABORT,'Purchase movement mismatch'); END");
        d.execSQL("CREATE TRIGGER purchases_no_update BEFORE UPDATE ON purchases BEGIN SELECT RAISE(ABORT,'Purchase snapshot immutable'); END");
        d.execSQL("CREATE TRIGGER purchases_no_delete BEFORE DELETE ON purchases BEGIN SELECT RAISE(ABORT,'Purchase snapshot immutable'); END");
        d.execSQL("CREATE TRIGGER purchase_cash_journal_no_update BEFORE UPDATE ON purchase_cash_journal BEGIN SELECT RAISE(ABORT,'Purchase journal immutable'); END");
        d.execSQL("CREATE TRIGGER purchase_cash_journal_no_delete BEFORE DELETE ON purchase_cash_journal BEGIN SELECT RAISE(ABORT,'Purchase journal immutable'); END");
        d.execSQL("CREATE TRIGGER purchase_movement_no_update BEFORE UPDATE ON movements WHEN OLD.purchase_id IS NOT NULL BEGIN SELECT RAISE(ABORT,'Purchase movement immutable'); END");
        d.execSQL("CREATE TRIGGER purchase_movement_no_delete BEFORE DELETE ON movements WHEN OLD.purchase_id IS NOT NULL BEGIN SELECT RAISE(ABORT,'Purchase movement immutable'); END");
    }
    private static void createV3(SQLiteDatabase d){
        d.execSQL("ALTER TABLE products ADD COLUMN tax_mode TEXT NOT NULL DEFAULT 'NONE' CHECK(tax_mode IN ('NONE','INCLUSIVE','EXCLUSIVE'))");
        d.execSQL("ALTER TABLE products ADD COLUMN tax_rate_bp INTEGER NOT NULL DEFAULT 0 CHECK(tax_rate_bp BETWEEN 0 AND 10000)");
        d.execSQL("CREATE TRIGGER product_tax_mode_update BEFORE UPDATE OF tax_mode,tax_rate_bp ON products WHEN NOT ((NEW.tax_mode='NONE' AND NEW.tax_rate_bp=0) OR (NEW.tax_mode IN ('INCLUSIVE','EXCLUSIVE') AND NEW.tax_rate_bp>0)) BEGIN SELECT RAISE(ABORT,'Invalid product tax policy'); END");
        d.execSQL("CREATE TRIGGER product_tax_mode_insert BEFORE INSERT ON products WHEN NOT ((NEW.tax_mode='NONE' AND NEW.tax_rate_bp=0) OR (NEW.tax_mode IN ('INCLUSIVE','EXCLUSIVE') AND NEW.tax_rate_bp>0)) BEGIN SELECT RAISE(ABORT,'Invalid product tax policy'); END");
        d.execSQL("CREATE TABLE sale_financials(sale_id INTEGER PRIMARY KEY REFERENCES sales(id), version INTEGER NOT NULL CHECK(version=3), payment_mode TEXT NOT NULL CHECK(payment_mode='CASH'), discount_type TEXT NOT NULL CHECK(discount_type IN ('FIXED','PERCENT')), discount_input INTEGER NOT NULL CHECK(discount_input>=0 AND discount_input<=1000000000000 AND (discount_type='FIXED' OR discount_input<=10000)), gross_paise INTEGER NOT NULL CHECK(gross_paise BETWEEN 1 AND 1000000000000), discount_paise INTEGER NOT NULL CHECK(discount_paise BETWEEN 0 AND gross_paise), net_price_paise INTEGER NOT NULL CHECK(net_price_paise=gross_paise-discount_paise), taxable_paise INTEGER NOT NULL CHECK(taxable_paise>=0), tax_paise INTEGER NOT NULL CHECK(tax_paise>=0), total_paise INTEGER NOT NULL CHECK(total_paise BETWEEN 1 AND 1000000000000 AND total_paise=taxable_paise+tax_paise), cost_status TEXT NOT NULL CHECK(cost_status='UNVALUED'), quote_key TEXT NOT NULL)");
        d.execSQL("CREATE TABLE sale_line_financials(sale_id INTEGER NOT NULL, product_id INTEGER NOT NULL, qty INTEGER NOT NULL CHECK(qty BETWEEN 1 AND 1000000), unit_paise INTEGER NOT NULL CHECK(unit_paise BETWEEN 0 AND 1000000000), tax_mode TEXT NOT NULL CHECK(tax_mode IN ('NONE','INCLUSIVE','EXCLUSIVE')), tax_rate_bp INTEGER NOT NULL CHECK(tax_rate_bp BETWEEN 0 AND 10000 AND ((tax_mode='NONE' AND tax_rate_bp=0) OR (tax_mode<>'NONE' AND tax_rate_bp>0))), gross_paise INTEGER NOT NULL CHECK(gross_paise=qty*unit_paise AND gross_paise BETWEEN 0 AND 1000000000000), discount_paise INTEGER NOT NULL CHECK(discount_paise BETWEEN 0 AND gross_paise), net_price_paise INTEGER NOT NULL CHECK(net_price_paise=gross_paise-discount_paise), taxable_paise INTEGER NOT NULL CHECK(taxable_paise>=0), tax_paise INTEGER NOT NULL CHECK(tax_paise>=0 AND (tax_mode<>'NONE' OR tax_paise=0)), total_paise INTEGER NOT NULL CHECK(total_paise BETWEEN 0 AND 1000000000000 AND total_paise=taxable_paise+tax_paise AND (CASE WHEN tax_mode='EXCLUSIVE' THEN taxable_paise ELSE total_paise END)=net_price_paise), before_qty INTEGER NOT NULL CHECK(before_qty BETWEEN qty AND 1000000), after_qty INTEGER NOT NULL CHECK(after_qty=before_qty-qty), PRIMARY KEY(sale_id,product_id), FOREIGN KEY(sale_id,product_id) REFERENCES sale_items(sale,product), FOREIGN KEY(sale_id) REFERENCES sale_financials(sale_id))");
        d.execSQL("CREATE TABLE sale_cash_journal(sale_id INTEGER PRIMARY KEY REFERENCES sale_financials(sale_id), cash_debit_paise INTEGER NOT NULL CHECK(cash_debit_paise>0), revenue_credit_paise INTEGER NOT NULL CHECK(revenue_credit_paise>=0), tax_credit_paise INTEGER NOT NULL CHECK(tax_credit_paise>=0 AND cash_debit_paise=revenue_credit_paise+tax_credit_paise), created INTEGER NOT NULL)");
        d.execSQL("CREATE TABLE sale_returns(id INTEGER PRIMARY KEY, actor INTEGER NOT NULL REFERENCES users(id), original_sale INTEGER NOT NULL, product_id INTEGER NOT NULL, request TEXT NOT NULL, request_payload TEXT NOT NULL, reason TEXT NOT NULL, previous_qty INTEGER NOT NULL CHECK(previous_qty>=0), qty INTEGER NOT NULL CHECK(qty BETWEEN 1 AND 1000000), before_qty INTEGER NOT NULL CHECK(before_qty BETWEEN 0 AND 1000000), after_qty INTEGER NOT NULL CHECK(after_qty=before_qty+qty AND after_qty<=1000000), gross_paise INTEGER NOT NULL CHECK(gross_paise>=0), discount_paise INTEGER NOT NULL CHECK(discount_paise BETWEEN 0 AND gross_paise), net_price_paise INTEGER NOT NULL CHECK(net_price_paise=gross_paise-discount_paise), taxable_paise INTEGER NOT NULL CHECK(taxable_paise>=0), tax_paise INTEGER NOT NULL CHECK(tax_paise>=0), total_paise INTEGER NOT NULL CHECK(total_paise>=0 AND total_paise=taxable_paise+tax_paise), created INTEGER NOT NULL, UNIQUE(actor,request), FOREIGN KEY(original_sale,product_id) REFERENCES sale_line_financials(sale_id,product_id))");
        d.execSQL("CREATE TABLE return_cash_journal(return_id INTEGER PRIMARY KEY REFERENCES sale_returns(id), cash_credit_paise INTEGER NOT NULL CHECK(cash_credit_paise>=0), revenue_debit_paise INTEGER NOT NULL CHECK(revenue_debit_paise>=0), tax_debit_paise INTEGER NOT NULL CHECK(tax_debit_paise>=0 AND cash_credit_paise=revenue_debit_paise+tax_debit_paise), created INTEGER NOT NULL)");
        d.execSQL("ALTER TABLE movements ADD COLUMN sale_ref INTEGER REFERENCES sale_financials(sale_id)");
        d.execSQL("ALTER TABLE movements ADD COLUMN return_ref INTEGER REFERENCES sale_returns(id)");
        d.execSQL("CREATE UNIQUE INDEX sale_movement_unique ON movements(sale_ref,product) WHERE sale_ref IS NOT NULL");
        d.execSQL("CREATE UNIQUE INDEX return_movement_unique ON movements(return_ref) WHERE return_ref IS NOT NULL");
        d.execSQL("CREATE UNIQUE INDEX sale_v3_audit_unique ON audit(object_id) WHERE action='CREATE_SALE_V3'");
        d.execSQL("CREATE UNIQUE INDEX return_v3_audit_unique ON audit(object_id) WHERE action='CREATE_RETURN_V3'");
        d.execSQL("CREATE TRIGGER sale_header_match BEFORE INSERT ON sale_financials WHEN NOT EXISTS(SELECT 1 FROM sales s WHERE s.id=NEW.sale_id AND s.total_paise=NEW.total_paise) BEGIN SELECT RAISE(ABORT,'Sale snapshot mismatch'); END");
        d.execSQL("CREATE TRIGGER sale_line_match BEFORE INSERT ON sale_line_financials WHEN NOT EXISTS(SELECT 1 FROM sale_items s WHERE s.sale=NEW.sale_id AND s.product=NEW.product_id AND s.qty=NEW.qty AND s.unit_paise=NEW.unit_paise) BEGIN SELECT RAISE(ABORT,'Sale line mismatch'); END");
        d.execSQL("CREATE TRIGGER sale_cash_match BEFORE INSERT ON sale_cash_journal WHEN NOT EXISTS(SELECT 1 FROM sale_financials p WHERE p.sale_id=NEW.sale_id AND p.total_paise=NEW.cash_debit_paise AND p.taxable_paise=NEW.revenue_credit_paise AND p.tax_paise=NEW.tax_credit_paise) BEGIN SELECT RAISE(ABORT,'Sale journal mismatch'); END");
        d.execSQL("CREATE TRIGGER return_line_check BEFORE INSERT ON sale_returns WHEN NOT EXISTS(SELECT 1 FROM sale_line_financials l WHERE l.sale_id=NEW.original_sale AND l.product_id=NEW.product_id AND NEW.previous_qty=COALESCE((SELECT SUM(r.qty) FROM sale_returns r WHERE r.original_sale=NEW.original_sale AND r.product_id=NEW.product_id),0) AND NEW.previous_qty+NEW.qty<=l.qty AND NEW.gross_paise+COALESCE((SELECT SUM(r.gross_paise) FROM sale_returns r WHERE r.original_sale=NEW.original_sale AND r.product_id=NEW.product_id),0)<=l.gross_paise AND NEW.discount_paise+COALESCE((SELECT SUM(r.discount_paise) FROM sale_returns r WHERE r.original_sale=NEW.original_sale AND r.product_id=NEW.product_id),0)<=l.discount_paise AND NEW.tax_paise+COALESCE((SELECT SUM(r.tax_paise) FROM sale_returns r WHERE r.original_sale=NEW.original_sale AND r.product_id=NEW.product_id),0)<=l.tax_paise AND (CASE WHEN l.tax_mode='EXCLUSIVE' THEN NEW.taxable_paise ELSE NEW.total_paise END)=NEW.net_price_paise) BEGIN SELECT RAISE(ABORT,'Return snapshot mismatch'); END");
        d.execSQL("CREATE TRIGGER return_cash_match BEFORE INSERT ON return_cash_journal WHEN NOT EXISTS(SELECT 1 FROM sale_returns r WHERE r.id=NEW.return_id AND r.total_paise=NEW.cash_credit_paise AND r.taxable_paise=NEW.revenue_debit_paise AND r.tax_paise=NEW.tax_debit_paise) BEGIN SELECT RAISE(ABORT,'Return journal mismatch'); END");
        d.execSQL("CREATE TRIGGER sale_move_match BEFORE INSERT ON movements WHEN NEW.sale_ref IS NOT NULL AND (NEW.purchase_id IS NOT NULL OR NEW.return_ref IS NOT NULL OR NOT EXISTS(SELECT 1 FROM sale_line_financials l JOIN sales s ON s.id=l.sale_id WHERE l.sale_id=NEW.sale_ref AND l.product_id=NEW.product AND s.actor=NEW.actor AND l.before_qty=NEW.before_qty AND l.after_qty=NEW.after_qty AND NEW.delta=-l.qty)) BEGIN SELECT RAISE(ABORT,'Sale movement mismatch'); END");
        d.execSQL("CREATE TRIGGER return_move_match BEFORE INSERT ON movements WHEN NEW.return_ref IS NOT NULL AND (NEW.purchase_id IS NOT NULL OR NEW.sale_ref IS NOT NULL OR NOT EXISTS(SELECT 1 FROM sale_returns r WHERE r.id=NEW.return_ref AND r.product_id=NEW.product AND r.actor=NEW.actor AND r.before_qty=NEW.before_qty AND r.after_qty=NEW.after_qty AND NEW.delta=r.qty)) BEGIN SELECT RAISE(ABORT,'Return movement mismatch'); END");
        d.execSQL("CREATE TRIGGER sale_header_immutable_u BEFORE UPDATE ON sale_financials BEGIN SELECT RAISE(ABORT,'Sale header immutable'); END");
        d.execSQL("CREATE TRIGGER sale_header_immutable_d BEFORE DELETE ON sale_financials BEGIN SELECT RAISE(ABORT,'Sale header immutable'); END");
        d.execSQL("CREATE TRIGGER sale_line_immutable_u BEFORE UPDATE ON sale_line_financials BEGIN SELECT RAISE(ABORT,'Sale line immutable'); END");
        d.execSQL("CREATE TRIGGER sale_line_immutable_d BEFORE DELETE ON sale_line_financials BEGIN SELECT RAISE(ABORT,'Sale line immutable'); END");
        d.execSQL("CREATE TRIGGER sale_journal_immutable_u BEFORE UPDATE ON sale_cash_journal BEGIN SELECT RAISE(ABORT,'Sale journal immutable'); END");
        d.execSQL("CREATE TRIGGER sale_journal_immutable_d BEFORE DELETE ON sale_cash_journal BEGIN SELECT RAISE(ABORT,'Sale journal immutable'); END");
        d.execSQL("CREATE TRIGGER return_snapshot_immutable_u BEFORE UPDATE ON sale_returns BEGIN SELECT RAISE(ABORT,'Return immutable'); END");
        d.execSQL("CREATE TRIGGER return_snapshot_immutable_d BEFORE DELETE ON sale_returns BEGIN SELECT RAISE(ABORT,'Return immutable'); END");
        d.execSQL("CREATE TRIGGER return_journal_immutable_u BEFORE UPDATE ON return_cash_journal BEGIN SELECT RAISE(ABORT,'Return journal immutable'); END");
        d.execSQL("CREATE TRIGGER return_journal_immutable_d BEFORE DELETE ON return_cash_journal BEGIN SELECT RAISE(ABORT,'Return journal immutable'); END");
        d.execSQL("CREATE TRIGGER v3_move_immutable_u BEFORE UPDATE ON movements WHEN OLD.sale_ref IS NOT NULL OR OLD.return_ref IS NOT NULL BEGIN SELECT RAISE(ABORT,'Sale/return movement immutable'); END");
        d.execSQL("CREATE TRIGGER v3_move_immutable_d BEFORE DELETE ON movements WHEN OLD.sale_ref IS NOT NULL OR OLD.return_ref IS NOT NULL BEGIN SELECT RAISE(ABORT,'Sale/return movement immutable'); END");
        d.execSQL("CREATE TRIGGER v3_sale_immutable_u BEFORE UPDATE ON sales WHEN EXISTS(SELECT 1 FROM sale_financials f WHERE f.sale_id=OLD.id) BEGIN SELECT RAISE(ABORT,'Sale immutable'); END");
        d.execSQL("CREATE TRIGGER v3_sale_items_immutable_u BEFORE UPDATE ON sale_items WHEN EXISTS(SELECT 1 FROM sale_financials f WHERE f.sale_id=OLD.sale) BEGIN SELECT RAISE(ABORT,'Sale item immutable'); END");
        d.execSQL("CREATE TRIGGER v3_sale_items_immutable_d BEFORE DELETE ON sale_items WHEN EXISTS(SELECT 1 FROM sale_financials f WHERE f.sale_id=OLD.sale) BEGIN SELECT RAISE(ABORT,'Sale item immutable'); END");
    }
    private static void createV4(SQLiteDatabase d){
        d.execSQL("CREATE TABLE valuation_pool(product_id INTEGER PRIMARY KEY REFERENCES products(id), quantity INTEGER NOT NULL CHECK(quantity BETWEEN 0 AND 1000000), value_paise INTEGER NOT NULL CHECK(value_paise BETWEEN 0 AND 1000000000000 AND (quantity<>0 OR value_paise=0)))");
        d.execSQL("CREATE TABLE valuation_events(id INTEGER PRIMARY KEY, product_id INTEGER NOT NULL REFERENCES products(id), actor INTEGER NOT NULL REFERENCES users(id), kind TEXT NOT NULL CHECK(kind IN ('OPENING','PURCHASE','SALE','RETURN','ADJUSTMENT')), source_id INTEGER NOT NULL CHECK(source_id>0), reason TEXT NOT NULL, before_qty INTEGER NOT NULL CHECK(before_qty BETWEEN 0 AND 1000000), after_qty INTEGER NOT NULL CHECK(after_qty BETWEEN 0 AND 1000000), before_value INTEGER NOT NULL CHECK(before_value BETWEEN 0 AND 1000000000000 AND (before_qty<>0 OR before_value=0)), after_value INTEGER NOT NULL CHECK(after_value BETWEEN 0 AND 1000000000000 AND (after_qty<>0 OR after_value=0)), qty_delta INTEGER NOT NULL CHECK(qty_delta=after_qty-before_qty), value_delta INTEGER NOT NULL CHECK(value_delta=after_value-before_value), posting_kind TEXT NOT NULL CHECK(posting_kind IN ('VALUATION_ENTRY','LINKED_PURCHASE')), debit_account TEXT NOT NULL, credit_account TEXT NOT NULL, amount_paise INTEGER NOT NULL CHECK(amount_paise>=0 AND amount_paise=abs(value_delta)), created INTEGER NOT NULL, UNIQUE(kind,source_id,product_id), CHECK((kind='OPENING' AND before_qty=0 AND before_value=0 AND value_delta>=0 AND posting_kind='VALUATION_ENTRY' AND debit_account='INVENTORY' AND credit_account='OPENING_CLEARING') OR (kind='PURCHASE' AND qty_delta>0 AND value_delta>0 AND posting_kind='LINKED_PURCHASE' AND debit_account='INVENTORY' AND credit_account='CASH') OR (kind='SALE' AND qty_delta<0 AND value_delta<=0 AND posting_kind='VALUATION_ENTRY' AND debit_account='COGS' AND credit_account='INVENTORY') OR (kind='RETURN' AND qty_delta>0 AND value_delta>=0 AND posting_kind='VALUATION_ENTRY' AND debit_account='INVENTORY' AND credit_account='COGS') OR (kind='ADJUSTMENT' AND posting_kind='VALUATION_ENTRY' AND ((qty_delta>0 AND value_delta>=0 AND debit_account='INVENTORY' AND credit_account='ADJUSTMENT_CLEARING') OR (qty_delta<0 AND value_delta<=0 AND debit_account='ADJUSTMENT_CLEARING' AND credit_account='INVENTORY')))))");
        d.execSQL("CREATE UNIQUE INDEX one_valuation_opening ON valuation_events(product_id) WHERE kind='OPENING'");
        d.execSQL("CREATE INDEX valuation_event_product ON valuation_events(product_id,id)");
        d.execSQL("CREATE TABLE flow_valuation(kind TEXT NOT NULL CHECK(kind IN ('PURCHASE','SALE','RETURN','ADJUSTMENT')), source_id INTEGER NOT NULL CHECK(source_id>0), product_id INTEGER NOT NULL REFERENCES products(id), status TEXT NOT NULL CHECK(status IN ('VALUED','UNVALUED')), event_id INTEGER UNIQUE REFERENCES valuation_events(id), PRIMARY KEY(kind,source_id,product_id), CHECK((status='VALUED' AND event_id IS NOT NULL) OR (status='UNVALUED' AND event_id IS NULL)))");
        d.execSQL("CREATE TRIGGER valued_flow_event_match BEFORE INSERT ON flow_valuation WHEN NEW.status='VALUED' AND NOT EXISTS(SELECT 1 FROM valuation_events e WHERE e.id=NEW.event_id AND e.kind=NEW.kind AND e.source_id=NEW.source_id AND e.product_id=NEW.product_id) BEGIN SELECT RAISE(ABORT,'Valuation source mismatch'); END");
        d.execSQL("CREATE TRIGGER valuation_event_immutable_u BEFORE UPDATE ON valuation_events BEGIN SELECT RAISE(ABORT,'Valuation evidence immutable'); END");
        d.execSQL("CREATE TRIGGER valuation_event_immutable_d BEFORE DELETE ON valuation_events BEGIN SELECT RAISE(ABORT,'Valuation evidence immutable'); END");
        d.execSQL("CREATE TRIGGER valuation_flow_immutable_u BEFORE UPDATE ON flow_valuation BEGIN SELECT RAISE(ABORT,'Valuation flow immutable'); END");
        d.execSQL("CREATE TRIGGER valuation_flow_immutable_d BEFORE DELETE ON flow_valuation BEGIN SELECT RAISE(ABORT,'Valuation flow immutable'); END");
        d.execSQL("CREATE TRIGGER valuation_pool_no_delete BEFORE DELETE ON valuation_pool BEGIN SELECT RAISE(ABORT,'Valuation pool cannot be removed'); END");
    }
    @Override public void onUpgrade(SQLiteDatabase db,int oldVersion,int newVersion){if(newVersion==5&&oldVersion>=1&&oldVersion<=4){if(oldVersion==1)createV2(db);if(oldVersion<=2)createV3(db);if(oldVersion<=3)createV4(db);AccountGuard.migrate(db);return;}throw new IllegalStateException("Unsupported database migration.");}
    @Override public void onDowngrade(SQLiteDatabase db,int oldVersion,int newVersion){throw new IllegalStateException("Database downgrade refused.");}
    static String[] args(Object... xs){return Arrays.stream(xs).map(String::valueOf).toArray(String[]::new);}
    static ContentValues values(Object... xs){
        ContentValues v=new ContentValues();
        for(int i=0;i<xs.length;i+=2){
            String k=(String)xs[i];Object x=xs[i+1];
            if(x instanceof String)v.put(k,(String)x);
            else if(x instanceof Integer)v.put(k,(Integer)x);
            else if(x instanceof Long)v.put(k,(Long)x);
            else if(x instanceof byte[])v.put(k,(byte[])x);
            else throw new IllegalArgumentException("Unsupported database value");
        }
        return v;
    }
    private static Map<String,Object> row(Cursor c){
        Map<String,Object> m=new LinkedHashMap<>();
        for(int i=0;i<c.getColumnCount();i++){
            String key=c.getColumnName(i);
            if(c.getType(i)==Cursor.FIELD_TYPE_INTEGER)m.put(key,c.getLong(i));
            else if(c.getType(i)==Cursor.FIELD_TYPE_STRING)m.put(key,c.getString(i));
            else if(c.isNull(i))m.put(key,null);
            else throw new IllegalStateException("Unexpected public row type");
        }
        return m;
    }
    static List<Map<String,Object>> rows(SQLiteDatabase d,String sql,String... bind){
        try(Cursor c=d.rawQuery(sql,bind)){List<Map<String,Object>> out=new ArrayList<>();while(c.moveToNext())out.add(row(c));return out;}
    }
    static long count(SQLiteDatabase d,String sql,String... bind){
        try(Cursor c=d.rawQuery(sql,bind)){if(!c.moveToFirst())throw new IllegalStateException("Missing result");return c.getLong(0);}
    }
    static long now(){return System.currentTimeMillis();}
    static void audit(SQLiteDatabase d,long actor,String action,long object){
        d.insertOrThrow("audit",null,values("actor",actor,"action",action,"object_id",object,"created",now()));
    }
    static long movement(SQLiteDatabase d,long actor,long product,long before,long after,String reason) {
        return d.insertOrThrow("movements",null,values("actor",actor,"product",product,"delta",after-before,"before_qty",before,"after_qty",after,"reason",reason,"created",now()));
    }
    private long insertUser(SQLiteDatabase d,String username,String password,String role) {
        byte[] salt=Rules.salt();
        return d.insertOrThrow("users",null,values("username",username,"role",role,"salt",salt,"hash",Rules.hash(password,salt,Rules.ITERATIONS),"iterations",Rules.ITERATIONS));
    }
    String currentRole(SQLiteDatabase d){
        if(!validSession()||!workspaceWindow.usable(elapsed()))throw Rules.denied();
        try(Cursor c=d.rawQuery("SELECT role FROM users JOIN account_guard ON actor=id WHERE id=? AND active=1 AND epoch=?",args(session,sessionEpoch))){
            if(!c.moveToFirst()){clearSession();throw Rules.denied();}
            return c.getString(0);
        }
    }
    private Map<String,Object> state(SQLiteDatabase d){
        Map<String,Object> m=new HashMap<>();
        m.put("configured",count(d,"SELECT COUNT(*) FROM users")>0);
        if(validSession()) {
            List<Map<String,Object>> u=rows(d,"SELECT username,role FROM users JOIN account_guard ON actor=id WHERE id=? AND active=1 AND epoch=?",args(session,sessionEpoch));
            if(u.isEmpty()){clearSession();return m;}
            long left=workspaceWindow.remaining(elapsed());
            if(left<=0){clearSession();return m;}
            m.put("sessionRemainingMs",left);
            if(workspaceWindow.isLocked(elapsed())){m.put("locked",true);return m;}
            if(!workspaceWindow.usable(elapsed())){clearSession();m.remove("sessionRemainingMs");return m;}
            m.putAll(u.get(0));
            List<Map<String,Object>> shops=rows(d,"SELECT name AS shop FROM shop WHERE id=1");
            if(!shops.isEmpty())m.putAll(shops.get(0));
        }
        return m;
    }
    private Object setup(SQLiteDatabase d,Map<?,?> a){
        clearSession();
        String shop=Rules.text(a.get("shop"),1,100,"Shop");
        String user=Rules.username(a.get("username")), pass=Rules.password(a.get("password"));
        d.beginTransaction();
        try{
            if(count(d,"SELECT COUNT(*) FROM users")!=0)throw Rules.denied();
            d.insertOrThrow("shop",null,values("id",1,"name",shop));
            long id=insertUser(d,user,pass,Rules.ADMIN);audit(d,id,"CREATE_ADMIN",id);
            d.setTransactionSuccessful();
        }finally{d.endTransaction();}
        return state(d);
    }
    private Object login(SQLiteDatabase d,Map<?,?> a){
        clearSession();
        String user=Rules.username(a.get("username"));
        Object raw=a.get("password");
        if(!(raw instanceof String)||((String)raw).length()>128)throw Rules.bad("Invalid credentials.");
        String pass=(String)raw;
        long candidate=0; boolean authenticated=false;
        d.beginTransaction();
        try{
            long locked=count(d,"SELECT locked_until FROM throttle WHERE id=1");
            if(locked>now())throw new Rules.Invalid("locked","Too many attempts. Wait 30 seconds.");
            int failures=(int)count(d,"SELECT failures FROM throttle WHERE id=1");
            if(locked>0)failures=0;
            try(Cursor c=d.rawQuery("SELECT id,salt,hash,iterations FROM users WHERE username=? AND active=1",args(user))){
                if(c.moveToFirst()){
                    candidate=c.getLong(0);
                    authenticated=Rules.verify(pass,c.getBlob(1),c.getBlob(2),c.getInt(3));
                }else Rules.hash(pass,DUMMY_SALT,Rules.ITERATIONS);
            }
            if(authenticated){
                d.update("throttle",values("failures",0,"locked_until",0L),"id=1",null);
                sessionEpoch=count(d,"SELECT epoch FROM account_guard WHERE actor=?",args(candidate));
                audit(d,candidate,"LOGIN",candidate);
            }else{
                failures++;
                d.update("throttle",values("failures",failures,"locked_until",failures>=5?now()+30000:0L),"id=1",null);
            }
            d.setTransactionSuccessful();
        }finally{d.endTransaction();}
        if(!authenticated)throw new Rules.Invalid("auth","Invalid credentials.");
        session=candidate;
        workspaceWindow.start(elapsed());
        return state(d);
    }
    /** Unlock only the same active account and original lease. Login throttle is shared. */
    private Object unlock(SQLiteDatabase d,Map<?,?> a){
        if(!validSession())return state(d);
        if(!workspaceWindow.isLocked(elapsed()))throw Rules.denied();
        if(!workspaceWindow.canAttemptUnlock(elapsed()))throw new Rules.Invalid("locked","Too many attempts. Wait 30 seconds.");
        if(a.size()!=1||!a.containsKey("password"))throw Rules.denied();
        Object raw=a.get("password");
        if(!(raw instanceof String)||((String)raw).length()>128)throw Rules.bad("Invalid credentials.");
        String pass=(String)raw;
        boolean authenticated=false,exists=false;
        d.beginTransaction();
        try{
            long locked=count(d,"SELECT locked_until FROM throttle WHERE id=1");
            if(locked>now())throw new Rules.Invalid("locked","Too many attempts. Wait 30 seconds.");
            int failures=(int)count(d,"SELECT failures FROM throttle WHERE id=1");
            if(locked>0)failures=0;
            try(Cursor c=d.rawQuery("SELECT salt,hash,iterations FROM users JOIN account_guard ON actor=id WHERE id=? AND active=1 AND epoch=?",args(session,sessionEpoch))){
                if(c.moveToFirst()){exists=true;authenticated=Rules.verify(pass,c.getBlob(0),c.getBlob(1),c.getInt(2));}
                else Rules.hash(pass,DUMMY_SALT,Rules.ITERATIONS);
            }
            if(authenticated){
                d.update("throttle",values("failures",0,"locked_until",0L),"id=1",null);
                if(workspaceWindow.isLocked(elapsed()))audit(d,session,"SESSION_UNLOCK",session);
            }else if(exists){
                failures++;
                d.update("throttle",values("failures",failures,"locked_until",failures>=5?now()+30000:0L),"id=1",null);
            }
            d.setTransactionSuccessful();
        }finally{d.endTransaction();}
        if(!exists||!validSession()){clearSession();return state(d);}
        if(!authenticated){workspaceWindow.failedUnlock(elapsed());throw new Rules.Invalid("auth","Invalid credentials.");}
        if(!workspaceWindow.unlock(elapsed()))clearSession();
        return state(d);
    }
    private Object products(SQLiteDatabase d,String role){
        String price=Rules.STOCK.equals(role)?"":",sell_paise,tax_mode,tax_rate_bp";
        if(Rules.ADMIN.equals(role))price+=",EXISTS(SELECT 1 FROM valuation_pool v WHERE v.product_id=products.id) AS valuation_enabled";
        return rows(d,"SELECT id,sku,name,category,quantity,threshold"+price+" FROM products ORDER BY name,id");
    }
    private Object createProduct(SQLiteDatabase d,Map<?,?> a){
        String sku=Rules.sku(a.get("sku")), name=Rules.text(a.get("name"),1,100,"Product name");
        String category=Rules.text(a.get("category"),1,60,"Category");
        long n=Rules.integer(a.get("quantity"),0,Rules.MAX_STOCK,"Quantity");
        long threshold=Rules.integer(a.get("threshold"),0,Rules.MAX_STOCK,"Threshold");
        long price=Rules.integer(a.get("sell_paise"),0,Rules.MAX_PRICE,"Price");
        d.beginTransaction();
        try{
            Rules.require(currentRole(d),"createProduct");
            long id=d.insertOrThrow("products",null,values("sku",sku,"name",name,"category",category,"quantity",n,"threshold",threshold,"sell_paise",price));
            if(n>0)movement(d,session,id,0,n,"Opening stock");
            audit(d,session,"CREATE_PRODUCT",id);
            d.setTransactionSuccessful();
            return id;
        }finally{d.endTransaction();}
    }
    synchronized Map<String,Object> previewReceiptShare(long id,long now){
        sharePermit=null;
        SQLiteDatabase d=getWritableDatabase();d.beginTransaction();
        try{
            String role=currentRole(d);Rules.require(role,"receipt");
            String text=ReceiptShareText.render(receipt(d,id,role));
            ReceiptSharePermit permit=new ReceiptSharePermit(id,session,role,text,now);
            sharePermit=permit;
            Map<String,Object> result=new HashMap<>();result.put("text",text);result.put("token",permit.token);
            return result;
        }finally{d.endTransaction();}
    }
    synchronized void discardReceiptShare(long id,String token){
        ReceiptSharePermit permit=sharePermit;
        // Exact receipt, actor and token only; silently ignore stale or cross-session callers.
        if(permit==null||permit.receipt!=id||permit.actor!=session||!permit.token.equals(token))return;
        SQLiteDatabase d=getWritableDatabase();d.beginTransaction();
        try{
            String role=currentRole(d);
            if(permit.discard(id,session,role,token))sharePermit=null;
        }finally{d.endTransaction();}
    }
    synchronized String consumeReceiptShare(long id,String token,long now){
        ReceiptSharePermit permit=sharePermit;sharePermit=null;
        if(permit==null)throw Rules.denied();
        SQLiteDatabase d=getWritableDatabase();d.beginTransaction();
        try{
            String role=currentRole(d);Rules.require(role,"receipt");
            String text=ReceiptShareText.render(receipt(d,id,role));
            permit.consume(id,session,role,token,now,text);
            return text;
        }finally{d.endTransaction();}
    }
    Map<String,Object> receipt(SQLiteDatabase d,long id,String role){
        String sql="SELECT id,created,total_paise FROM sales WHERE id=?";
        List<Map<String,Object>> result=Rules.ADMIN.equals(role)?rows(d,sql,args(id)):rows(d,sql+" AND actor=?",args(id,session));
        if(result.isEmpty())throw Rules.denied();
        Map<String,Object> r=result.get(0);
        r.put("items",rows(d,"SELECT product,sku,name,qty,unit_paise FROM sale_items WHERE sale=? ORDER BY product",args(id)));
        return ValuationV4.extendSale(d,SaleV3.extendReceipt(d,r,id),id,role);
    }
    private Object createSupplier(SQLiteDatabase d,Map<?,?> a){
        String code=Rules.text(a.get("code"),1,40,"Supplier code").toUpperCase(Locale.ROOT);
        String name=Rules.text(a.get("name"),1,100,"Supplier name");
        if(code.length()>40)throw Rules.bad("Supplier code is too long.");
        d.beginTransaction();
        try{
            Rules.require(currentRole(d),"createSupplier");
            long id=d.insertOrThrow("suppliers",null,values("code",code,"name",name));
            audit(d,session,"CREATE_SUPPLIER",id);
            d.setTransactionSuccessful();return id;
        }finally{d.endTransaction();}
    }
    private Map<String,Object> purchaseReceipt(SQLiteDatabase d,long id){
        Rules.require(currentRole(d),"purchaseReceipt");
        List<Map<String,Object>> result=rows(d,"SELECT p.id,p.supplier_id,p.product_id,p.supplier_code,p.supplier_name,p.sku,p.product_name,p.invoice_ref,p.quantity,p.free_qty,p.unit_paise,p.before_qty,p.after_qty,p.total_paise,p.payment_mode,p.tax_paise,p.discount_paise,p.created,j.debit_inventory_paise,j.credit_cash_paise FROM purchases p JOIN purchase_cash_journal j ON j.purchase_id=p.id WHERE p.id=? AND j.debit_inventory_paise=p.total_paise AND j.credit_cash_paise=p.total_paise AND EXISTS(SELECT 1 FROM movements m WHERE m.purchase_id=p.id AND m.actor=p.actor AND m.product=p.product_id AND m.before_qty=p.before_qty AND m.after_qty=p.after_qty AND m.delta=p.quantity+p.free_qty) AND EXISTS(SELECT 1 FROM audit a WHERE a.action='CREATE_PURCHASE' AND a.object_id=p.id AND a.actor=p.actor)",args(id));
        if(result.size()!=1)throw Rules.bad("Purchase receipt or evidence does not reconcile.");
        return ValuationV4.extendPurchase(d,result.get(0),id);
    }
    private Map<String,Object> purchase(SQLiteDatabase d,Map<?,?> a){
        Rules.PurchaseInput input=new Rules.PurchaseInput(a);
        d.beginTransaction();
        try{
            // Actor and both foreign-key endpoints checked at commit boundary.
            Rules.require(currentRole(d),"purchase");
            List<Map<String,Object>> prior=rows(d,"SELECT id,request_payload FROM purchases WHERE actor=? AND request=?",args(session,input.request));
            long id;
            if(!prior.isEmpty()){
                if(!input.payload.equals(prior.get(0).get("request_payload")))throw Rules.bad("Request reused with different purchase details.");
                id=(long)prior.get(0).get("id");
            }else{
                List<Map<String,Object>> suppliers=rows(d,"SELECT code,name FROM suppliers WHERE id=? AND active=1",args(input.supplier));
                if(suppliers.size()!=1)throw Rules.bad("Supplier is missing or inactive.");
                List<Map<String,Object>> products=rows(d,"SELECT sku,name,quantity FROM products WHERE id=?",args(input.product));
                if(products.size()!=1)throw Rules.bad("Product not found.");
                Map<String,Object> supplier=suppliers.get(0),product=products.get(0);
                long before=(long)product.get("quantity"),after=input.stockAfter(before),created=now();
                id=d.insertOrThrow("purchases",null,values("actor",session,"supplier_id",input.supplier,"product_id",input.product,"supplier_code",supplier.get("code"),"supplier_name",supplier.get("name"),"sku",product.get("sku"),"product_name",product.get("name"),"invoice_ref",input.invoice,"request",input.request,"request_payload",input.payload,"quantity",input.paid,"free_qty",input.free,"unit_paise",input.unit,"before_qty",before,"after_qty",after,"total_paise",input.amount,"payment_mode","CASH","tax_paise",0,"discount_paise",0,"created",created));
                if(d.update("products",values("quantity",after),"id=? AND quantity=?",args(input.product,before))!=1)
                    throw Rules.bad("Stock changed; refresh and review the purchase.");
                d.insertOrThrow("purchase_cash_journal",null,values("purchase_id",id,"debit_inventory_paise",input.amount,"credit_cash_paise",input.amount,"created",created));
                d.insertOrThrow("movements",null,values("actor",session,"product",input.product,"delta",input.received,"before_qty",before,"after_qty",after,"reason","Purchase","created",created,"purchase_id",id));
                audit(d,session,"CREATE_PURCHASE",id);
                ValuationV4.purchase(d,session,id,input.product,before,input.received,input.amount);
            }
            Map<String,Object> receipt=purchaseReceipt(d,id);
            d.setTransactionSuccessful();return receipt;
        }finally{d.endTransaction();}
    }
    private boolean setUserActive(SQLiteDatabase d,Map<?,?> a){
        long id=Rules.integer(a.get("id"),1,Long.MAX_VALUE,"Employee");
        long enabled=Rules.integer(a.get("active"),0,1,"Active");
        d.beginTransaction();
        try{
            Rules.require(currentRole(d),"setUserActive");
            List<Map<String,Object>> target=rows(d,"SELECT role,active FROM users WHERE id=?",args(id));
            if(target.size()!=1||id==session||Rules.ADMIN.equals(target.get(0).get("role")))throw Rules.denied();
            long current=(long)target.get(0).get("active");
            if(current!=enabled){
                if(d.update("users",values("active",enabled),"id=? AND active=? AND role<>'ADMIN'",args(id,current))!=1)
                    throw Rules.bad("Employee changed; refresh.");
                audit(d,session,enabled==1?"EMPLOYEE_ENABLE":"EMPLOYEE_DISABLE",id);
            }
            d.setTransactionSuccessful();return true;
        }finally{d.endTransaction();}
    }
    // Internal M6 foundation: not reachable through Flutter MethodChannel or file picker.
    private void requireBackupAdmin(SQLiteDatabase d){
        if(!Rules.ADMIN.equals(currentRole(d)))throw Rules.denied();
    }
    synchronized BackupTicket issueBackupTicket(BackupTicket.Registry registry,BackupTicket.Operation operation,long now){
        SQLiteDatabase d=getWritableDatabase();
        d.beginTransaction();
        try{
            if(operation==BackupTicket.Operation.RESTORE_NEW)throw Rules.denied();
            requireBackupAdmin(d);
            String name;
            try(Cursor c=d.rawQuery("SELECT username FROM users WHERE id=? AND role='ADMIN' AND active=1",args(session))){
                if(!c.moveToFirst())throw Rules.denied();name=c.getString(0);
            }
            return registry.issue(session,name,operation,now);
        }finally{d.endTransaction();}
    }
    /** Canonical empty v5 reference, never a live DB. */
    private SQLiteDatabase newCurrentSchemaReference(){
        SQLiteDatabase d=SQLiteDatabase.create(null);
        try{
            d.setForeignKeyConstraintsEnabled(true);
            d.beginTransaction();
            try{onCreate(d);d.setVersion(5);d.setTransactionSuccessful();}
            finally{d.endTransaction();}
            return d;
        }catch(RuntimeException e){d.close();throw e;}
    }
    private static final boolean ALLOW_NEW_SHOP_RESTORE = false;
    synchronized BackupTicket issueNewShopRestoreTicket(BackupTicket.Registry registry,long time)throws java.io.IOException{
        if(!ALLOW_NEW_SHOP_RESTORE||session!=0)throw Rules.denied();
        SQLiteDatabase live=getWritableDatabase();
        live.beginTransaction();
        try(SQLiteDatabase ref=newCurrentSchemaReference()){
            BackupRows.requireEmptyV5(live,ref);
            if(count(live,"SELECT locked_until FROM throttle WHERE id=1")>now())throw Rules.denied();
            return registry.issueNew(time);
        }finally{live.endTransaction();}
    }
    private void recordNewRestoreFailure(SQLiteDatabase live){
        live.beginTransaction();
        try(SQLiteDatabase ref=newCurrentSchemaReference()){
            BackupRows.requireEmptyV5(live,ref);
            long time=now(),locked=count(live,"SELECT locked_until FROM throttle WHERE id=1");
            if(locked>time)return;
            long failures=1+(locked>0?0:Math.min(4,count(live,"SELECT failures FROM throttle WHERE id=1")));
            if(live.update("throttle",values("failures",failures,"locked_until",failures>=5?time+30000L:0L),"id=1",null)!=1)
                throw Rules.denied();
            live.setTransactionSuccessful();
        }catch(java.io.IOException e){throw Rules.denied();}
        finally{live.endTransaction();}
    }
    /** Authenticate the backed-up active owner; don't import device-local recovery proofs.
     * Strictly accept credentials generated by this app's supported PBKDF2 policy. */
    private long verifyBackupOwner(SQLiteDatabase stage,char[] password){
        if(password==null||password.length<1||password.length>128)throw Rules.denied();
        try(Cursor c=stage.rawQuery("SELECT id,username,iterations FROM users",null)){
            while(c.moveToNext()){
                String name=c.getString(1);
                if(c.getLong(0)<=0||!Rules.username(name).equals(name)||c.getLong(2)!=Rules.ITERATIONS)throw Rules.denied();
            }
        }
        try(Cursor c=stage.rawQuery("SELECT id,salt,hash,iterations FROM users WHERE role='ADMIN' AND active=1",null)){
            if(!c.moveToFirst())throw Rules.denied();
            long id=c.getLong(0);byte[] salt=c.getBlob(1),hash=c.getBlob(2);
            try{if(!Rules.verify(new String(password),salt,hash,c.getInt(3))||c.moveToNext())throw Rules.denied();}
            finally{Arrays.fill(salt,(byte)0);Arrays.fill(hash,(byte)0);}
            return id;
        }
    }
    /** Commit authentic portable rows ONLY to a verified empty installation in one SQLite
     * transaction. Existing shop replacement is unsupported. No file swap or plaintext staging. */
    synchronized void restoreNewShop(BackupTicket ticket,char[] owner,char[] pass,byte[] encrypted,
            boolean confirmed,BackupTransfer.Guard guard)throws java.io.IOException,java.security.GeneralSecurityException{
        byte[] snapshot=null;
        boolean failedAuth=false;
        try{
            if(!ALLOW_NEW_SHOP_RESTORE||ticket==null||ticket.operation!=BackupTicket.Operation.RESTORE_NEW||!ticket.valid(elapsed())||
                session!=0||!confirmed||guard==null)throw Rules.denied();
            guard.check();
            SQLiteDatabase live=getWritableDatabase();
            live.beginTransaction();
            try{
                try(SQLiteDatabase reference=newCurrentSchemaReference()){
                BackupRows.requireEmptyV5(live,reference);
                if(count(live,"SELECT locked_until FROM throttle WHERE id=1")>now())throw Rules.denied();
                try{snapshot=BackupEnvelope.open(pass,encrypted);}
                catch(java.security.GeneralSecurityException e){failedAuth=true;throw e;}
                guard.check();
                try(RecoveryStage stage=RecoveryStage.create()){
                    SQLiteDatabase portable=stage.checkedDatabase();
                    portable.beginTransaction();
                    try{
                        BackupRows.restoreIsolated(stage,snapshot);
                        portable.setTransactionSuccessful();
                    }finally{portable.endTransaction();}
                    guard.check();
                    portable.beginTransaction();
                    try{
                        long actor;
                        try{actor=verifyBackupOwner(portable,owner);}
                        catch(Rules.Invalid e){failedAuth=true;throw e;}
                        guard.check();
                        BackupRows.restoreEmptyV5(live,reference,stage,snapshot);
                        // Only now replace the imported throttle with fresh local security state;
                        // all historical portable audit records were reconciled before this audit.
                        if(live.update("throttle",values("failures",0,"locked_until",0L),"id=1",null)!=1||
                           live.update("recovery_throttle",values("failures",0,"locked_until",0L),"id=1",null)!=1)
                            throw Rules.denied();
                        audit(live,actor,"RESTORE_NEW_SHOP",actor);
                        guard.check();
                        if(!ticket.valid(elapsed()))throw Rules.denied();
                    }finally{portable.endTransaction();}
                }
                }
                // All stage checks and both reference/stage close complete before the one live commit marker.
                guard.check();
                if(!ticket.valid(elapsed()))throw Rules.denied();
                live.setTransactionSuccessful();
            }finally{
                live.endTransaction();
                if(failedAuth)recordNewRestoreFailure(live);
            }
        }finally{
            clearSession();
            if(snapshot!=null)Arrays.fill(snapshot,(byte)0);
            if(owner!=null)Arrays.fill(owner,'\0');
            if(pass!=null)Arrays.fill(pass,'\0');
        }
    }
    // Separate store instance used only by private BackupActivity. Login uses the existing throttle;
    // original workspace session is never extended or restored.
    synchronized void reauthenticateBackup(BackupTicket ticket,char[] password){
        clearSession();
        try{
            Map<String,Object> values=new HashMap<>();values.put("username",ticket.username);
            values.put("password",new String(password));
            SQLiteDatabase d=getWritableDatabase();login(d,values);values.clear();
            d.beginTransaction();
            try{
                String name;
                try(Cursor c=d.rawQuery("SELECT username FROM users WHERE id=? AND active=1",args(session))){
                    if(!c.moveToFirst())throw Rules.denied();name=c.getString(0);
                }
                if(!ticket.sameActor(session,name,currentRole(d)))throw Rules.denied();
            }finally{d.endTransaction();}
        }catch(RuntimeException e){clearSession();throw e;}
        finally{if(password!=null)Arrays.fill(password,'\0');}
    }
    synchronized void assertBackupActor(BackupTicket ticket){
        SQLiteDatabase d=getWritableDatabase();
        d.beginTransaction();
        try{
            requireBackupAdmin(d);
            try(Cursor c=d.rawQuery("SELECT username FROM users WHERE id=? AND active=1",args(session))){
                if(!c.moveToFirst()||!ticket.sameActor(session,c.getString(0),currentRole(d)))throw Rules.denied();
            }
        }finally{d.endTransaction();}
    }
    synchronized void endBackupSession(){clearSession();}
    synchronized void endWorkspaceSession(){clearSession();}
    private SQLiteDatabase newBackupStage(){
        SQLiteDatabase stage=SQLiteDatabase.create(null);
        try{
            if(!":memory:".equals(stage.getPath()))throw new IllegalStateException("Disposable database required.");
            stage.setForeignKeyConstraintsEnabled(true);
            createPortableSchema(stage);
            stage.setVersion(BackupEnvelope.SCHEMA);
            return stage;
        }catch(RuntimeException e){stage.close();throw e;}
    }
    private Map<String,Long> verifySnapshot(byte[] snapshot)throws java.io.IOException{
        try(SQLiteDatabase stage=newBackupStage()){
            stage.beginTransaction();
            try{
                BackupRows.restoreFresh(stage,snapshot);
                Map<String,Long> counts=new LinkedHashMap<>();
                for(String table:Arrays.asList("products","sales","purchases","sale_returns"))counts.put(table,count(stage,"SELECT COUNT(*) FROM "+table));
                counts.put("units",count(stage,"SELECT COALESCE(SUM(quantity),0) FROM products"));
                counts.put("valued_paise",count(stage,"SELECT COALESCE(SUM(value_paise),0) FROM valuation_pool"));
                return counts;
                // Intentionally roll back / close the disposable database, never replace live data.
            }finally{stage.endTransaction();}
        }
    }
    synchronized byte[] createEncryptedBackup(char[] pass)throws java.io.IOException,java.security.GeneralSecurityException{
        byte[] snapshot=null;
        try{
            SQLiteDatabase d=getWritableDatabase();
            d.beginTransaction();
            try{
                requireBackupAdmin(d);
                try(SQLiteDatabase reference=SQLiteDatabase.create(null)){
                    reference.beginTransaction();
                    try{
                        onCreate(reference);
                        reference.setVersion(5);
                        BackupRows.verifySchema(d,reference);
                    }finally{reference.endTransaction();}
                }
                BackupRows.verify(d);
                // Snapshot generation, not proof of a persisted or exported file.
                audit(d,session,"BACKUP_GENERATED",0);
                try(SQLiteDatabase portable=newBackupStage()){
                    snapshot=BackupRows.capture(d,portable);
                }
                verifySnapshot(snapshot);
                byte[] encrypted=BackupEnvelope.seal(pass,snapshot);
                d.setTransactionSuccessful();
                return encrypted;
            }finally{d.endTransaction();}
        }finally{
            if(snapshot!=null)Arrays.fill(snapshot,(byte)0);
            if(pass!=null)Arrays.fill(pass,'\0');
        }
    }
    private void requireRehearsalActor(SQLiteDatabase live,BackupTicket ticket){
        if(ticket==null||ticket.operation!=BackupTicket.Operation.REHEARSE||!ticket.valid(elapsed()))
            throw Rules.denied();
        requireBackupAdmin(live);
        try(Cursor c=live.rawQuery("SELECT username FROM users WHERE id=? AND active=1",args(session))){
            if(!c.moveToFirst()||!ticket.sameActor(session,c.getString(0),currentRole(live)))throw Rules.denied();
        }
    }
    /** Explicit disposable rehearsal only. No live replacement, no plaintext database file. */
    synchronized Map<String,Long> recoverDisposableBackup(BackupTicket ticket,char[] pass,
            byte[] encrypted,boolean confirmed,BackupTransfer.Guard guard)
            throws java.io.IOException,java.security.GeneralSecurityException {
        byte[] snapshot=null;
        try {
            if(!confirmed||guard==null)throw Rules.denied();
            guard.check();
            SQLiteDatabase live=getWritableDatabase();
            live.beginTransaction();
            try {
                requireRehearsalActor(live,ticket);
                snapshot=BackupEnvelope.open(pass,encrypted);
                guard.check();
                try(RecoveryStage stage=RecoveryStage.create()){
                    SQLiteDatabase destination=stage.checkedDatabase();
                    destination.beginTransaction();
                    try {
                        BackupRows.restoreIsolated(stage,snapshot);
                        requireRehearsalActor(live,ticket);
                        guard.check();
                        destination.setTransactionSuccessful();
                    } finally {destination.endTransaction();}
                    // A separate transaction observes actually committed rows, not pre-commit data.
                    guard.check();
                    destination.beginTransaction();
                    try {
                        BackupRows.verifyCommitted(stage,snapshot);
                        Map<String,Long> counts=new LinkedHashMap<>();
                        for(String table:Arrays.asList("products","sales","purchases","sale_returns"))
                            counts.put(table,count(destination,"SELECT COUNT(*) FROM "+table));
                        counts.put("units",count(destination,"SELECT COALESCE(SUM(quantity),0) FROM products"));
                        counts.put("valued_paise",count(destination,"SELECT COALESCE(SUM(value_paise),0) FROM valuation_pool"));
                        requireRehearsalActor(live,ticket);
                        guard.check();
                        return counts;
                    } finally {destination.endTransaction();}
                }
            } finally {
                // Intentionally never mark the live transaction successful.
                live.endTransaction();
            }
        } finally {
            if(snapshot!=null)Arrays.fill(snapshot,(byte)0);
            if(pass!=null)Arrays.fill(pass,'\0');
        }
    }
    synchronized Map<String,Long> verifyEncryptedBackup(char[] pass,byte[] encrypted)throws java.io.IOException,java.security.GeneralSecurityException{
        byte[] snapshot=null;
        try{
            SQLiteDatabase d=getWritableDatabase();
            d.beginTransaction();
            try{
                requireBackupAdmin(d);
                snapshot=BackupEnvelope.open(pass,encrypted);
                return verifySnapshot(snapshot);
            }finally{d.endTransaction();}
        }finally{
            if(snapshot!=null)Arrays.fill(snapshot,(byte)0);
            if(pass!=null)Arrays.fill(pass,'\0');
        }
    }
    synchronized Object call(String method,Object argument){
        Map<?,?> a=argument instanceof Map?(Map<?,?>)argument:Collections.emptyMap();
        SQLiteDatabase d=getWritableDatabase();
        validSession(); // Expired in-memory identity can never block recovery or authorize data.
        switch(method){
            case "state":return state(d);
            case "setup":return setup(d,a);
            case "login":return login(d,a);
            case "unlock":return unlock(d,a);
            case "recoverOwner":
                if(session!=0)throw Rules.denied();
                sharePermit=null;
                AccountGuard.redeem(d,a);
                return true;
            case "logout":clearSession();return true;
        }
        String role=currentRole(d);Rules.require(role,method);
        try{
            switch(method){
                case "products":return products(d,role);
                case "rotateOwnerCode":return AccountGuard.manage(this,d,a,true);
                case "resetEmployee":
                    AccountGuard.manage(this,d,a,false);
                    return true;
                case "createProduct":return createProduct(d,a);
                case "adjustStock":return ValuationV4.adjust(this,d,a,session);
                case "openValuation":return ValuationV4.open(this,d,a,session);
                case "valuationReport":return ValuationV4.report(this,d);
                case "sell":return SaleV3.sell(this,d,a,session);
                case "quoteSale":return SaleV3.quote(this,d,a);
                case "setProductTax":return SaleV3.setTax(this,d,a,session);
                case "previewReturn":return SaleV3.previewReturn(this,d,a);
                case "returnSale":return SaleV3.returnSale(this,d,a,session);
                case "returnReceipt":return SaleV3.returnReceipt(this,d,Rules.integer(a.get("id"),1,Long.MAX_VALUE,"Return"));
                case "returns":return rows(d,"SELECT id,original_sale,product_id,qty,total_paise,created FROM sale_returns ORDER BY id DESC LIMIT 500");
                case "history":return Rules.ADMIN.equals(role)?rows(d,"SELECT s.id,s.created,s.total_paise,CASE WHEN f.sale_id IS NULL THEN 'LEGACY_UNBACKFILLED' ELSE 'CASH_TAX_ONLY_UNVALUED' END AS accounting_status FROM sales s LEFT JOIN sale_financials f ON s.id=f.sale_id ORDER BY s.id DESC LIMIT 500"):rows(d,"SELECT s.id,s.created,s.total_paise,CASE WHEN f.sale_id IS NULL THEN 'LEGACY_UNBACKFILLED' ELSE 'CASH_TAX_ONLY_UNVALUED' END AS accounting_status FROM sales s LEFT JOIN sale_financials f ON s.id=f.sale_id WHERE s.actor=? ORDER BY s.id DESC LIMIT 500",args(session));
                case "receipt":return receipt(d,Rules.integer(a.get("id"),1,Long.MAX_VALUE,"Receipt"),role);
                case "stockMovements":return rows(d,"SELECT m.id,p.sku,p.name,m.delta,m.before_qty,m.after_qty,m.reason,m.created,u.username FROM movements m JOIN products p ON p.id=m.product JOIN users u ON u.id=m.actor ORDER BY m.id DESC LIMIT 500");
                case "users":return rows(d,"SELECT id,username,role,active FROM users ORDER BY username");
                case "suppliers":return rows(d,"SELECT id,code,name,active FROM suppliers ORDER BY name,id");
                case "createSupplier":return createSupplier(d,a);
                case "purchase":return purchase(d,a);
                case "purchases":return rows(d,"SELECT id,supplier_name,product_name,invoice_ref,quantity,free_qty,total_paise,created FROM purchases ORDER BY id DESC LIMIT 500");
                case "purchaseReceipt":return purchaseReceipt(d,Rules.integer(a.get("id"),1,Long.MAX_VALUE,"Purchase"));
                case "setUserActive":return setUserActive(d,a);
                case "createUser":
                    String user=Rules.username(a.get("username")),pass=Rules.password(a.get("password")),newRole=Rules.role(a.get("role"));
                    d.beginTransaction();
                    try{Rules.require(currentRole(d),"createUser");long id=insertUser(d,user,pass,newRole);audit(d,session,"CREATE_USER",id);d.setTransactionSuccessful();return id;}
                    finally{d.endTransaction();}
                default:throw Rules.denied();
            }
        }catch(SQLiteConstraintException e){throw Rules.bad("Duplicate or invalid record.");}
    }
}
