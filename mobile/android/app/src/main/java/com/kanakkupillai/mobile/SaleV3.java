package com.kanakkupillai.mobile;

import android.database.sqlite.SQLiteDatabase;
import java.util.*;
import static com.kanakkupillai.mobile.ShopStore.*;

/** Cash-only sale snapshot, scoped cash/revenue/tax evidence, and single-line returns. 
 * Physical stock moves; inventory valuation and COGS intentionally not posted. */
final class SaleV3 {
    private static SaleMath.Quote plan(SQLiteDatabase d,SaleMath.Input in){
        List<SaleMath.Item> items=new ArrayList<>();
        for(Map.Entry<Long,Long> requested:in.cart.entrySet()){
            List<Map<String,Object>> found=rows(d,"SELECT id,sku,name,quantity,sell_paise,tax_mode,tax_rate_bp FROM products WHERE id=?",args(requested.getKey()));
            if(found.size()!=1)throw Rules.bad("Product not available.");
            Map<String,Object> p=found.get(0);
            if(num(p,"quantity")<requested.getValue())throw Rules.bad("Insufficient stock.");
            ValuationV4.checkPool(d,num(p,"id"),num(p,"quantity"));
            items.add(new SaleMath.Item(num(p,"id"),(String)p.get("sku"),(String)p.get("name"),requested.getValue(),
                num(p,"sell_paise"),num(p,"quantity"),(String)p.get("tax_mode"),num(p,"tax_rate_bp")));
        }
        return new SaleMath.Quote(in,items);
    }
    static Object quote(ShopStore store,SQLiteDatabase d,Map<?,?> a){
        SaleMath.Input input=new SaleMath.Input(a,false);
        d.beginTransaction();
        try{
            Rules.require(store.currentRole(d),"quoteSale");
            Map<String,Object> quote=plan(d,input).publicMap();
            d.setTransactionSuccessful();return quote;
        }finally{d.endTransaction();}
    }
    static Object setTax(ShopStore store,SQLiteDatabase d,Map<?,?> a,long actor){
        SaleMath.keys(a,"id","tax_mode","tax_rate_bp");
        long id=Rules.integer(a.get("id"),1,Long.MAX_VALUE,"Product");
        long rate=SaleMath.rate(a.get("tax_rate_bp"));String mode=SaleMath.mode(a.get("tax_mode"),rate);
        d.beginTransaction();
        try{
            Rules.require(store.currentRole(d),"setProductTax");
            if(d.update("products",values("tax_mode",mode,"tax_rate_bp",rate),"id=?",args(id))!=1)throw Rules.bad("Product not found.");
            audit(d,actor,"SET_PRODUCT_TAX",id);
            d.setTransactionSuccessful();return true;
        }finally{d.endTransaction();}
    }
    static Object sell(ShopStore store,SQLiteDatabase d,Map<?,?> a,long actor){
        SaleMath.Input input=new SaleMath.Input(a,true);
        String request=Rules.request(a.get("request")),quoteKey=SaleMath.quoteKey(a.get("quote_key")),payload=input.payload(quoteKey);
        d.beginTransaction();
        try{
            String role=store.currentRole(d);Rules.require(role,"sell");
            List<Map<String,Object>> prior=rows(d,"SELECT id,request_payload FROM sales WHERE actor=? AND request=?",args(actor,request));
            long id;
            if(!prior.isEmpty()){
                id=num(prior.get(0),"id");
                if(!payload.equals(prior.get(0).get("request_payload"))||count(d,"SELECT COUNT(*) FROM sale_financials WHERE sale_id=?",args(id))!=1)
                    throw Rules.bad("Request was used by a different or legacy sale. Review receipts.");
            }else{
                SaleMath.Quote quote=plan(d,input);
                if(!quote.key.equals(quoteKey))throw Rules.bad("Quote changed. Clear pending request and review current stock, price and tax.");
                long created=now();
                id=d.insertOrThrow("sales",null,values("actor",actor,"request",request,"request_payload",payload,"created",created,"total_paise",quote.total));
                d.insertOrThrow("sale_financials",null,values("sale_id",id,"version",3,"payment_mode","CASH","discount_type",input.kind,"discount_input",input.discount,
                    "gross_paise",quote.gross,"discount_paise",quote.discount,"net_price_paise",quote.net,"taxable_paise",quote.taxable,
                    "tax_paise",quote.tax,"total_paise",quote.total,"cost_status","UNVALUED","quote_key",quote.key));
                for(SaleMath.Line line:quote.lines){
                    SaleMath.Item p=line.item;SaleMath.Amounts m=line.amounts;
                    if(d.update("products",values("quantity",p.stock-p.qty),"id=? AND quantity=?",args(p.id,p.stock))!=1)
                        throw Rules.bad("Stock changed; review quote.");
                    d.insertOrThrow("sale_items",null,values("sale",id,"product",p.id,"sku",p.sku,"name",p.name,"qty",p.qty,"unit_paise",p.unit));
                    d.insertOrThrow("sale_line_financials",null,values("sale_id",id,"product_id",p.id,"qty",p.qty,"unit_paise",p.unit,
                        "tax_mode",p.mode,"tax_rate_bp",p.rate,"gross_paise",m.gross,"discount_paise",m.discount,"net_price_paise",m.net,
                        "taxable_paise",m.taxable,"tax_paise",m.tax,"total_paise",m.total,"before_qty",p.stock,"after_qty",p.stock-p.qty));
                    d.insertOrThrow("movements",null,values("actor",actor,"product",p.id,"delta",-p.qty,"before_qty",p.stock,"after_qty",p.stock-p.qty,
                        "reason","Sale","created",created,"sale_ref",id));
                    ValuationV4.sale(d,actor,id,p.id,p.stock,p.qty);
                }
                d.insertOrThrow("sale_cash_journal",null,values("sale_id",id,"cash_debit_paise",quote.total,"revenue_credit_paise",quote.taxable,"tax_credit_paise",quote.tax,"created",created));
                audit(d,actor,"CREATE_SALE_V3",id);
            }
            Map<String,Object> receipt=store.receipt(d,id,role);
            d.setTransactionSuccessful();return receipt;
        }finally{d.endTransaction();}
    }
    private static long num(Map<String,Object> row,String key){
        Object value=row.get(key);
        if(!(value instanceof Long||value instanceof Integer))throw Rules.bad("Stored transaction evidence unavailable.");
        return ((Number)value).longValue();
    }
    static Map<String,Object> extendReceipt(SQLiteDatabase d,Map<String,Object> r,long id){
        if(count(d,"SELECT COUNT(*) FROM sale_financials WHERE sale_id=?",args(id))==0){
            r.put("accounting_status","LEGACY_UNBACKFILLED");return r;
        }
        List<Map<String,Object>> found=rows(d,"SELECT f.version,f.payment_mode,f.discount_type,f.discount_input,f.gross_paise,f.discount_paise,f.net_price_paise,f.taxable_paise,f.tax_paise,f.total_paise,f.cost_status,j.cash_debit_paise,j.revenue_credit_paise,j.tax_credit_paise FROM sale_financials f JOIN sale_cash_journal j ON j.sale_id=f.sale_id WHERE f.sale_id=? AND j.cash_debit_paise=f.total_paise AND j.revenue_credit_paise=f.taxable_paise AND j.tax_credit_paise=f.tax_paise",args(id));
        if(found.size()!=1)throw Rules.bad("Sale journal evidence does not reconcile.");
        Map<String,Object> header=found.get(0);
        List<Map<String,Object>> lines=rows(d,"SELECT i.product,i.sku,i.name,i.qty,i.unit_paise,l.tax_mode,l.tax_rate_bp,l.gross_paise,l.discount_paise,l.net_price_paise,l.taxable_paise,l.tax_paise,l.total_paise,l.before_qty,l.after_qty FROM sale_items i JOIN sale_line_financials l ON l.sale_id=i.sale AND l.product_id=i.product WHERE i.sale=? AND i.qty=l.qty AND i.unit_paise=l.unit_paise AND EXISTS(SELECT 1 FROM movements m JOIN sales s ON s.id=m.sale_ref WHERE m.sale_ref=i.sale AND m.product=i.product AND m.actor=s.actor AND m.delta=-l.qty AND m.before_qty=l.before_qty AND m.after_qty=l.after_qty) ORDER BY i.product",args(id));
        if(lines.isEmpty()||lines.size()!=count(d,"SELECT COUNT(*) FROM sale_items WHERE sale=?",args(id))
            ||num(r,"total_paise")!=num(header,"total_paise")
            ||count(d,"SELECT COUNT(*) FROM audit a JOIN sales s ON s.id=a.object_id WHERE a.action='CREATE_SALE_V3' AND a.object_id=? AND a.actor=s.actor",args(id))!=1)
            throw Rules.bad("Sale line, stock or audit evidence does not reconcile.");
        for(String key:Arrays.asList("gross_paise","discount_paise","net_price_paise","taxable_paise","tax_paise","total_paise")){
            long total=0;for(Map<String,Object> row:lines)total=SaleMath.plus(total,num(row,key));
            if(total!=num(header,key))throw Rules.bad("Sale snapshot total does not reconcile.");
        }
        r.putAll(header);r.put("items",lines);r.put("accounting_status","CASH_TAX_ONLY_UNVALUED");return r;
    }
    static final class ReturnPlan {
        final long sale,product,qty,previous,before,after;
        final SaleMath.Amounts amounts;
        final String key,sku,name,mode;
        final long rate;
        ReturnPlan(long sale,long product,long qty,long previous,long before,String sku,String name,String mode,long rate,SaleMath.Amounts amounts){
            this.sale=sale;this.product=product;this.qty=qty;this.previous=previous;this.before=before;this.after=Rules.newStock(before,qty);
            this.sku=sku;this.name=name;this.mode=mode;this.rate=rate;this.amounts=amounts;
            key=SaleMath.digest(sale+":"+product+":"+qty+":"+previous+":"+before+":"+amounts.gross+":"+amounts.discount+":"+amounts.tax+":"+amounts.total);
        }
        Map<String,Object> publicMap(){
            Map<String,Object> r=amounts.publicMap();r.put("original_sale",sale);r.put("product_id",product);r.put("qty",qty);
            r.put("previous_qty",previous);r.put("before_qty",before);r.put("after_qty",after);r.put("sku",sku);r.put("name",name);
            r.put("tax_mode",mode);r.put("tax_rate_bp",rate);r.put("quote_key",key);return r;
        }
    }
    private static ReturnPlan returnPlan(ShopStore store,SQLiteDatabase d,long sale,long product,long qty){
        Map<String,Object> original=store.receipt(d,sale,Rules.ADMIN);
        if(!"CASH_TAX_ONLY_UNVALUED".equals(original.get("accounting_status")))throw Rules.bad("Legacy receipt returns require separate review.");
        List<Map<String,Object>> found=rows(d,"SELECT l.*,i.sku,i.name FROM sale_line_financials l JOIN sale_items i ON i.sale=l.sale_id AND i.product=l.product_id WHERE l.sale_id=? AND l.product_id=?",args(sale,product));
        if(found.size()!=1)throw Rules.bad("Original invoice product does not exist.");
        Map<String,Object> orig=found.get(0);
        long whole=num(orig,"qty"),gross=num(orig,"gross_paise"),discount=num(orig,"discount_paise"),tax=num(orig,"tax_paise");
        String mode=(String)orig.get("tax_mode");
        List<Map<String,Object>> history=rows(d,"SELECT r.id,r.previous_qty,r.qty,r.gross_paise,r.discount_paise,r.net_price_paise,r.taxable_paise,r.tax_paise,r.total_paise FROM sale_returns r WHERE r.original_sale=? AND r.product_id=? ORDER BY r.id LIMIT 1001",args(sale,product));
        if(history.size()>=1000)throw Rules.bad("Return history exceeds supported review limit.");
        long previous=0;
        for(Map<String,Object> old:history){
            if(num(old,"previous_qty")!=previous)throw Rules.bad("Prior return sequence does not reconcile.");
            SaleMath.Amounts expected=SaleMath.returnAmounts(whole,previous,num(old,"qty"),gross,discount,tax,mode);
            for (Map.Entry<String,Object> x:expected.publicMap().entrySet())if(!Objects.equals(old.get(x.getKey()),x.getValue()))
                throw Rules.bad("Prior return allocation does not reconcile.");
            rawReturnReceipt(store,d,num(old,"id"));
            previous+=num(old,"qty");
        }
        SaleMath.Amounts amounts=SaleMath.returnAmounts(whole,previous,qty,gross,discount,tax,mode);
        long before=count(d,"SELECT quantity FROM products WHERE id=?",args(product));
        ValuationV4.checkReturn(d,sale,product,previous,qty,before);
        return new ReturnPlan(sale,product,qty,previous,before,(String)orig.get("sku"),(String)orig.get("name"),mode,num(orig,"tax_rate_bp"),amounts);
    }
    static Object previewReturn(ShopStore store,SQLiteDatabase d,Map<?,?> a){
        SaleMath.keys(a,"sale_id","product_id","qty");
        long sale=Rules.integer(a.get("sale_id"),1,Long.MAX_VALUE,"Invoice"),
            product=Rules.integer(a.get("product_id"),1,Long.MAX_VALUE,"Product"),
            qty=Rules.integer(a.get("qty"),1,Rules.MAX_STOCK,"Return quantity");
        d.beginTransaction();
        try{
            Rules.require(store.currentRole(d),"previewReturn");
            Map<String,Object> result=returnPlan(store,d,sale,product,qty).publicMap();
            d.setTransactionSuccessful();return result;
        }finally{d.endTransaction();}
    }
    static Object returnSale(ShopStore store,SQLiteDatabase d,Map<?,?> a,long actor){
        SaleMath.keys(a,"sale_id","product_id","qty","reason","request","quote_key");
        long sale=Rules.integer(a.get("sale_id"),1,Long.MAX_VALUE,"Invoice"),
            product=Rules.integer(a.get("product_id"),1,Long.MAX_VALUE,"Product"),
            qty=Rules.integer(a.get("qty"),1,Rules.MAX_STOCK,"Return quantity");
        String reason=Rules.text(a.get("reason"),4,200,"Reason"),request=Rules.request(a.get("request")),quoteKey=SaleMath.quoteKey(a.get("quote_key"));
        String payload=sale+":"+product+":"+qty+":"+reason.length()+":"+reason+":"+quoteKey;
        d.beginTransaction();
        try{
            Rules.require(store.currentRole(d),"returnSale");
            List<Map<String,Object>> prior=rows(d,"SELECT id,request_payload FROM sale_returns WHERE actor=? AND request=?",args(actor,request));
            long id;
            if(!prior.isEmpty()){
                if(!payload.equals(prior.get(0).get("request_payload")))throw Rules.bad("Return request reused with changed details.");
                id=num(prior.get(0),"id");
            }else{
                ReturnPlan p=returnPlan(store,d,sale,product,qty);SaleMath.Amounts m=p.amounts;
                if(!p.key.equals(quoteKey))throw Rules.bad("Return quote changed; review again.");
                long created=now();
                id=d.insertOrThrow("sale_returns",null,values("actor",actor,"original_sale",sale,"product_id",product,"request",request,"request_payload",payload,"reason",reason,
                    "previous_qty",p.previous,"qty",qty,"before_qty",p.before,"after_qty",p.after,"gross_paise",m.gross,"discount_paise",m.discount,
                    "net_price_paise",m.net,"taxable_paise",m.taxable,"tax_paise",m.tax,"total_paise",m.total,"created",created));
                if(d.update("products",values("quantity",p.after),"id=? AND quantity=?",args(product,p.before))!=1)throw Rules.bad("Stock changed; review return.");
                d.insertOrThrow("return_cash_journal",null,values("return_id",id,"cash_credit_paise",m.total,"revenue_debit_paise",m.taxable,"tax_debit_paise",m.tax,"created",created));
                d.insertOrThrow("movements",null,values("actor",actor,"product",product,"delta",qty,"before_qty",p.before,"after_qty",p.after,
                    "reason","Sale return","created",created,"return_ref",id));
                audit(d,actor,"CREATE_RETURN_V3",id);
                ValuationV4.returned(d,actor,id,sale,product,p.previous,qty,p.before);
            }
            Map<String,Object> receipt=returnReceipt(store,d,id);d.setTransactionSuccessful();return receipt;
        }finally{d.endTransaction();}
    }
    static Map<String,Object> returnReceipt(ShopStore store,SQLiteDatabase d,long id){return ValuationV4.extendReturn(d,rawReturnReceipt(store,d,id),id);}
    private static Map<String,Object> rawReturnReceipt(ShopStore store,SQLiteDatabase d,long id){
        Rules.require(store.currentRole(d),"returnReceipt");
        List<Map<String,Object>> found=rows(d,"SELECT r.id,r.original_sale,r.product_id,r.qty,r.previous_qty,r.before_qty,r.after_qty,r.gross_paise,r.discount_paise,r.net_price_paise,r.taxable_paise,r.tax_paise,r.total_paise,r.reason,r.created,i.sku,i.name,l.tax_mode,l.tax_rate_bp,j.cash_credit_paise,j.revenue_debit_paise,j.tax_debit_paise FROM sale_returns r JOIN return_cash_journal j ON j.return_id=r.id JOIN sale_items i ON i.sale=r.original_sale AND i.product=r.product_id JOIN sale_line_financials l ON l.sale_id=r.original_sale AND l.product_id=r.product_id WHERE r.id=? AND j.cash_credit_paise=r.total_paise AND j.revenue_debit_paise=r.taxable_paise AND j.tax_debit_paise=r.tax_paise AND EXISTS(SELECT 1 FROM movements m WHERE m.return_ref=r.id AND m.product=r.product_id AND m.actor=r.actor AND m.delta=r.qty AND m.before_qty=r.before_qty AND m.after_qty=r.after_qty) AND EXISTS(SELECT 1 FROM audit a WHERE a.action='CREATE_RETURN_V3' AND a.actor=r.actor AND a.object_id=r.id)",args(id));
        if(found.size()!=1)throw Rules.bad("Return evidence does not reconcile.");
        return found.get(0);
    }
}
