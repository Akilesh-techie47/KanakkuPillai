package com.kanakkupillai.mobile;

import android.database.sqlite.SQLiteDatabase;
import java.util.*;
import static com.kanakkupillai.mobile.ShopStore.*;

/** Explicit opening valuation and moving-average cost evidence, separate from the general ledger. */
final class ValuationV4 {
    private static final int MAX_EVENTS=2000;
    private static long number(Map<String,Object> m,String key){
        Object x=m.get(key);if(!(x instanceof Long||x instanceof Integer))throw Rules.bad("Valuation evidence unavailable.");
        return ((Number)x).longValue();
    }
    private static Map<String,Object> one(SQLiteDatabase d,String sql,String... bindings){
        List<Map<String,Object>> result=rows(d,sql,bindings);
        if(result.size()!=1)throw Rules.bad("Valuation source evidence does not reconcile.");
        return result.get(0);
    }
    private static Map<String,Object> flow(SQLiteDatabase d,String kind,long source,long product){
        List<Map<String,Object>> found=rows(d,"SELECT f.status,f.event_id,e.amount_paise,e.value_delta,e.qty_delta,e.kind AS event_kind FROM flow_valuation f LEFT JOIN valuation_events e ON e.id=f.event_id WHERE f.kind=? AND f.source_id=? AND f.product_id=?",args(kind,source,product));
        if(found.isEmpty())return null;
        if(found.size()!=1)throw Rules.bad("Valuation source is ambiguous.");
        return found.get(0);
    }
    private static boolean valued(Map<String,Object> f){return f!=null&&"VALUED".equals(f.get("status"));}
    private static void same(boolean ok){if(!ok)throw Rules.bad("Valuation evidence does not reconcile.");}
    /** Validate the pool, sequential immutable flow, and each scoped posting/source. */
    static ValuationMath.Pool checkPool(SQLiteDatabase d,long product,long quantity){
        List<Map<String,Object>> pools=rows(d,"SELECT quantity,value_paise FROM valuation_pool WHERE product_id=?",args(product));
        if(pools.isEmpty()){
            same(count(d,"SELECT COUNT(*) FROM valuation_events WHERE product_id=?",args(product))==0);return null;
        }
        same(pools.size()==1);
        ValuationMath.Pool stored=new ValuationMath.Pool(number(pools.get(0),"quantity"),number(pools.get(0),"value_paise"));
        same(stored.qty==quantity);
        List<Map<String,Object>> events=rows(d,"SELECT * FROM valuation_events WHERE product_id=? ORDER BY id LIMIT "+(MAX_EVENTS+1),args(product));
        if(events.size()>MAX_EVENTS)throw Rules.bad("Valuation history requires bounded reconciliation review.");
        same(!events.isEmpty());
        ValuationMath.Pool last=new ValuationMath.Pool(0,0);
        for(int i=0;i<events.size();i++){
            Map<String,Object> row=events.get(i);String kind=(String)row.get("kind");
            same(number(row,"before_qty")==last.qty&&number(row,"before_value")==last.value&&("OPENING".equals(kind)==(i==0)));
            ValuationMath.Pool after=new ValuationMath.Pool(number(row,"after_qty"),number(row,"after_value"));
            long delta=after.qty-last.qty,valueDelta=after.value-last.value,source=number(row,"source_id"),amount=number(row,"amount_paise");
            same(delta==number(row,"qty_delta")&&valueDelta==number(row,"value_delta")&&Math.abs(valueDelta)==amount);
            if(i==0){
                same(source==product&&count(d,"SELECT COUNT(*) FROM audit WHERE action='OPEN_VALUATION' AND object_id=? AND actor=?",args(product,number(row,"actor")))==1);
            }else{
                Map<String,Object> ref=flow(d,kind,source,product);
                same(valued(ref)&&number(ref,"event_id")==number(row,"id")&&number(ref,"amount_paise")==amount);
                if("PURCHASE".equals(kind)){
                    Map<String,Object> p=one(d,"SELECT p.actor,p.product_id,p.before_qty,p.after_qty,p.total_paise FROM purchases p JOIN purchase_cash_journal j ON j.purchase_id=p.id WHERE p.id=? AND j.debit_inventory_paise=p.total_paise AND j.credit_cash_paise=p.total_paise",args(source));
                    same(number(p,"actor")==number(row,"actor")&&number(p,"product_id")==product&&number(p,"before_qty")==last.qty&&number(p,"after_qty")==after.qty&&number(p,"total_paise")==amount);
                    same(ValuationMath.receive(last,delta,amount).after.value==after.value);
                }else if("SALE".equals(kind)){
                    Map<String,Object> l=one(d,"SELECT s.actor,l.qty,l.before_qty,l.after_qty FROM sale_line_financials l JOIN sales s ON s.id=l.sale_id JOIN sale_cash_journal j ON j.sale_id=l.sale_id WHERE l.sale_id=? AND l.product_id=?",args(source,product));
                    same(number(l,"actor")==number(row,"actor")&&number(l,"before_qty")==last.qty&&number(l,"after_qty")==after.qty&&ValuationMath.issue(last,number(l,"qty")).amount==amount);
                }else if("RETURN".equals(kind)){
                    Map<String,Object> r=one(d,"SELECT r.actor,r.original_sale,r.product_id,r.qty,r.previous_qty,r.before_qty,r.after_qty,l.qty AS original_qty FROM sale_returns r JOIN return_cash_journal j ON j.return_id=r.id JOIN sale_line_financials l ON l.sale_id=r.original_sale AND l.product_id=r.product_id WHERE r.id=?",args(source));
                    Map<String,Object> sold=flow(d,"SALE",number(r,"original_sale"),product);
                    same(valued(sold)&&number(r,"actor")==number(row,"actor")&&number(r,"product_id")==product&&number(r,"before_qty")==last.qty&&number(r,"after_qty")==after.qty);
                    long expected=ValuationMath.restoredCost(number(sold,"amount_paise"),number(r,"original_qty"),number(r,"previous_qty"),number(r,"qty"));
                    same(expected==amount&&ValuationMath.receive(last,number(r,"qty"),expected).after.value==after.value);
                }else if("ADJUSTMENT".equals(kind)){
                    Map<String,Object> movement=one(d,"SELECT actor,product,before_qty,after_qty,delta FROM movements WHERE id=?",args(source));
                    same(number(movement,"actor")==number(row,"actor")&&number(movement,"product")==product&&number(movement,"before_qty")==last.qty&&number(movement,"after_qty")==after.qty&&number(movement,"delta")==delta);
                    same((delta<0?ValuationMath.issue(last,-delta):ValuationMath.receive(last,delta,amount)).after.value==after.value);
                }else throw Rules.bad("Unsupported valuation source.");
            }
            last=after;
        }
        same(last.qty==stored.qty&&last.value==stored.value);
        return stored;
    }
    private static long event(SQLiteDatabase d,long actor,long product,String kind,long source,String reason,ValuationMath.Pool before,ValuationMath.Pool after){
        long delta=after.value-before.value,amount=Math.abs(delta);
        String debit,credit,posting="VALUATION_ENTRY";
        switch(kind){
            case "OPENING":debit="INVENTORY";credit="OPENING_CLEARING";break;
            case "PURCHASE":debit="INVENTORY";credit="CASH";posting="LINKED_PURCHASE";break;
            case "SALE":debit="COGS";credit="INVENTORY";break;
            case "RETURN":debit="INVENTORY";credit="COGS";break;
            case "ADJUSTMENT":debit=after.qty>before.qty?"INVENTORY":"ADJUSTMENT_CLEARING";credit=after.qty>before.qty?"ADJUSTMENT_CLEARING":"INVENTORY";break;
            default:throw Rules.bad("Unsupported valuation event.");
        }
        return d.insertOrThrow("valuation_events",null,values("product_id",product,"actor",actor,"kind",kind,"source_id",source,"reason",reason,
            "before_qty",before.qty,"after_qty",after.qty,"before_value",before.value,"after_value",after.value,"qty_delta",after.qty-before.qty,"value_delta",delta,
            "posting_kind",posting,"debit_account",debit,"credit_account",credit,"amount_paise",amount,"created",now()));
    }
    private static void markUnvalued(SQLiteDatabase d,String kind,long source,long product){
        d.insertOrThrow("flow_valuation",null,values("kind",kind,"source_id",source,"product_id",product,"status","UNVALUED"));
    }
    private static void post(SQLiteDatabase d,long actor,long product,String kind,long source,String reason,ValuationMath.Change change) {
        if(count(d,"SELECT COUNT(*) FROM valuation_events WHERE product_id=?",args(product))>=MAX_EVENTS)
            throw Rules.bad("Valuation history requires review before more postings.");
        if(d.update("valuation_pool",values("quantity",change.after.qty,"value_paise",change.after.value),"product_id=? AND quantity=? AND value_paise=?",
                args(product,change.before.qty,change.before.value))!=1)throw Rules.bad("Valuation changed; review stock.");
        long eid=event(d,actor,product,kind,source,reason,change.before,change.after);
        d.insertOrThrow("flow_valuation",null,values("kind",kind,"source_id",source,"product_id",product,"status","VALUED","event_id",eid));
    }
    static Object open(ShopStore store,SQLiteDatabase d,Map<?,?> a,long actor){
        SaleMath.keys(a,"id","expected_stock","unit_cost_paise","reason");
        long product=Rules.integer(a.get("id"),1,Long.MAX_VALUE,"Product"),
            expected=Rules.integer(a.get("expected_stock"),0,Rules.MAX_STOCK,"Observed quantity"),
            unit=Rules.integer(a.get("unit_cost_paise"),0,Rules.MAX_PRICE,"Reviewed unit cost");
        String reason=Rules.text(a.get("reason"),8,250,"Opening valuation reason");
        d.beginTransaction();
        try{
            Rules.require(store.currentRole(d),"openValuation");
            long current=count(d,"SELECT quantity FROM products WHERE id=?",args(product));
            if(current!=expected)throw Rules.bad("Stock changed; review opening valuation again.");
            if(checkPool(d,product,current)!=null)throw Rules.bad("Product already has a valuation pool.");
            ValuationMath.Pool opened=ValuationMath.opening(current,unit);
            d.insertOrThrow("valuation_pool",null,values("product_id",product,"quantity",opened.qty,"value_paise",opened.value));
            event(d,actor,product,"OPENING",product,reason,new ValuationMath.Pool(0,0),opened);
            audit(d,actor,"OPEN_VALUATION",product);
            checkPool(d,product,current);d.setTransactionSuccessful();return opened.value;
        }finally{d.endTransaction();}
    }
    static Object adjust(ShopStore store,SQLiteDatabase d,Map<?,?> a,long actor){
        boolean incoming=a.containsKey("incoming_value_paise");
        if(incoming)SaleMath.keys(a,"id","delta","reason","expected_stock","incoming_value_paise");
        else SaleMath.keys(a,"id","delta","reason","expected_stock");
        long product=Rules.integer(a.get("id"),1,Long.MAX_VALUE,"Product"),
            expected=Rules.integer(a.get("expected_stock"),0,Rules.MAX_STOCK,"Expected stock"),
            delta=Rules.integer(a.get("delta"),-Rules.MAX_STOCK,Rules.MAX_STOCK,"Adjustment");
        String reason=Rules.text(a.get("reason"),4,200,"Reason");
        d.beginTransaction();
        try{
            String role=store.currentRole(d);Rules.require(role,"adjustStock");
            long before=count(d,"SELECT quantity FROM products WHERE id=?",args(product));
            if(before!=expected)throw Rules.bad("Stock changed; refresh and review.");
            long after=Rules.newStock(before,delta);ValuationMath.Pool pool=checkPool(d,product,before);
            ValuationMath.adjustmentPolicy(role,pool!=null);
            ValuationMath.Change change=null;
            if(pool==null){if(incoming)throw Rules.bad("Incoming value requires an explicitly opened inventory valuation.");}
            else{
                if(delta>0){
                    if(!incoming)throw Rules.bad("Reviewed incoming total cost is required for added valued stock.");
                    change=ValuationMath.receive(pool,delta,Rules.integer(a.get("incoming_value_paise"),0,Rules.MAX_TOTAL,"Incoming value"));
                }else{
                    if(incoming&&Rules.integer(a.get("incoming_value_paise"),0,Rules.MAX_TOTAL,"Incoming value")!=0)
                        throw Rules.bad("Removed stock uses its reviewed moving-average cost, not a manually entered value.");
                    change=ValuationMath.issue(pool,-delta);
                }
            }
            if(d.update("products",values("quantity",after),"id=? AND quantity=?",args(product,before))!=1)throw Rules.bad("Stock changed; refresh.");
            long movement=movement(d,actor,product,before,after,reason);audit(d,actor,"ADJUST_STOCK",product);
            if(change==null)markUnvalued(d,"ADJUSTMENT",movement,product);
            else{post(d,actor,product,"ADJUSTMENT",movement,reason,change);checkPool(d,product,after);}
            d.setTransactionSuccessful();return after;
        }finally{d.endTransaction();}
    }
    static void purchase(SQLiteDatabase d,long actor,long purchase,long product,long before,long received,long amount){
        ValuationMath.Pool pool=checkPool(d,product,before);
        if(pool==null)markUnvalued(d,"PURCHASE",purchase,product);
        else post(d,actor,product,"PURCHASE",purchase,"Paid/free stock receipt; linked purchase cash posting",ValuationMath.receive(pool,received,amount));
    }
    static void sale(SQLiteDatabase d,long actor,long sale,long product,long before,long qty){
        ValuationMath.Pool pool=checkPool(d,product,before);
        if(pool==null)markUnvalued(d,"SALE",sale,product);
        else post(d,actor,product,"SALE",sale,"Moving-average cost at sale",ValuationMath.issue(pool,qty));
    }
    /** Original cost is restored exactly; a legacy/unvalued return into newly valued inventory is refused. */
    private static ValuationMath.Change returnChange(SQLiteDatabase d,long sale,long product,long prior,long qty,long before){
        ValuationMath.Pool pool=checkPool(d,product,before);
        Map<String,Object> sold=flow(d,"SALE",sale,product);
        if(!ValuationMath.returnPolicy(valued(sold),pool!=null))return null;
        long original=count(d,"SELECT qty FROM sale_line_financials WHERE sale_id=? AND product_id=?",args(sale,product)),
            amount=number(sold,"amount_paise");
        List<Map<String,Object>> returns=rows(d,"SELECT id,qty,previous_qty FROM sale_returns WHERE original_sale=? AND product_id=? AND previous_qty<? ORDER BY id LIMIT 1001",args(sale,product,prior));
        long returned=0,restored=0;
        for(Map<String,Object> r:returns){
            same(number(r,"previous_qty")==returned);
            Map<String,Object> f=flow(d,"RETURN",number(r,"id"),product);
            same(valued(f));
            long q=number(r,"qty"),expected=ValuationMath.restoredCost(amount,original,returned,q);
            same(number(f,"amount_paise")==expected);
            returned+=q;restored+=expected;
        }
        same(returned==prior&&restored==SaleMath.share(amount,prior,original));
        return ValuationMath.receive(pool,qty,ValuationMath.restoredCost(amount,original,prior,qty));
    }
    static void checkReturn(SQLiteDatabase d,long sale,long product,long prior,long qty,long before){returnChange(d,sale,product,prior,qty,before);}
    static void returned(SQLiteDatabase d,long actor,long id,long sale,long product,long prior,long qty,long before){
        ValuationMath.Change change=returnChange(d,sale,product,prior,qty,before);
        if(change==null)markUnvalued(d,"RETURN",id,product);
        else post(d,actor,product,"RETURN",id,"Exact original sale cost restored",change);
    }
    private static Map<String,Object> verifiedFlow(SQLiteDatabase d,String kind,long source,long product){
        Map<String,Object> f=flow(d,kind,source,product);
        checkPool(d,product,count(d,"SELECT quantity FROM products WHERE id=?",args(product)));
        if(valued(f))same(kind.equals(f.get("event_kind"))&&number(f,"amount_paise")>=0);
        return f;
    }
    private static String status(Map<String,Object> f){return f==null?"LEGACY_UNVALUED":(String)f.get("status");}
    static Map<String,Object> extendPurchase(SQLiteDatabase d,Map<String,Object> r,long id){
        Map<String,Object> f=verifiedFlow(d,"PURCHASE",id,number(r,"product_id"));
        r.put("valuation_status",status(f));
        if(valued(f))r.put("valuation_added_paise",number(f,"amount_paise"));
        return r;
    }
    @SuppressWarnings("unchecked")
    static Map<String,Object> extendSale(SQLiteDatabase d,Map<String,Object> r,long id,String role){
        int valuedCount=0,legacyCount=0,lineCount=0;long known=0;
        for(Map<String,Object> line:(List<Map<String,Object>>)r.get("items")){
            lineCount++;
            Map<String,Object> f=verifiedFlow(d,"SALE",id,number(line,"product"));
            if(valued(f)){valuedCount++;known=SaleMath.plus(known,number(f,"amount_paise"));}
            if(f==null)legacyCount++;
            if(Rules.ADMIN.equals(role)){line.put("valuation_status",status(f));if(valued(f))line.put("cogs_paise",number(f,"amount_paise"));}
        }
        // Legacy M3 line records have no M4 flow; never infer their cost.
        if(Rules.ADMIN.equals(role)){
            r.put("valuation_status",legacyCount==lineCount?"LEGACY_UNVALUED":valuedCount==lineCount?"VALUED":valuedCount==0?"UNVALUED":"PARTIAL");
            if(valuedCount>0)r.put("known_cogs_paise",known);
        }
        return r;
    }
    static Map<String,Object> extendReturn(SQLiteDatabase d,Map<String,Object> r,long id){
        Map<String,Object> f=verifiedFlow(d,"RETURN",id,number(r,"product_id"));
        r.put("valuation_status",status(f));
        if(valued(f))r.put("cogs_reversed_paise",number(f,"amount_paise"));
        return r;
    }
    static Map<String,Object> report(ShopStore store,SQLiteDatabase d){
        d.beginTransaction();
        try{
            Rules.require(store.currentRole(d),"valuationReport");
            List<Map<String,Object>> products=rows(d,"SELECT id,sku,name,quantity FROM products ORDER BY name,id LIMIT 501");
            if(products.size()>500)throw Rules.bad("This bounded valuation report supports up to 500 products.");
            List<Map<String,Object>> lines=new ArrayList<>();
            long total=0,valuedQty=0,unvaluedQty=0,valuedCount=0,unvaluedCount=0;
            for(Map<String,Object> p:products){
                ValuationMath.Pool v=checkPool(d,number(p,"id"),number(p,"quantity"));
                p.put("valuation_status",v==null?"UNVALUED":"VALUED");
                if(v==null){unvaluedCount++;unvaluedQty+=number(p,"quantity");}
                else{valuedCount++;valuedQty+=v.qty;total=Math.addExact(total,v.value);p.put("value_paise",v.value);}
                lines.add(p);
            }
            long opening=count(d,"SELECT COALESCE(SUM(value_delta),0) FROM valuation_events WHERE kind='OPENING'"),
                purchases=count(d,"SELECT COALESCE(SUM(value_delta),0) FROM valuation_events WHERE kind='PURCHASE'"),
                cogs=-count(d,"SELECT COALESCE(SUM(value_delta),0) FROM valuation_events WHERE kind='SALE'"),
                returns=count(d,"SELECT COALESCE(SUM(value_delta),0) FROM valuation_events WHERE kind='RETURN'"),
                adjustments=count(d,"SELECT COALESCE(SUM(value_delta),0) FROM valuation_events WHERE kind='ADJUSTMENT'");
            same(Math.addExact(Math.addExact(Math.addExact(opening,purchases),adjustments),Math.subtractExact(returns,cogs))==total);
            Map<String,Object> r=new LinkedHashMap<>();
            r.put("items",lines);r.put("valued_products",valuedCount);r.put("unvalued_products",unvaluedCount);
            r.put("valued_units",valuedQty);r.put("unvalued_units",unvaluedQty);r.put("valued_inventory_paise",total);
            r.put("opening_value_paise",opening);r.put("linked_purchase_paise",purchases);r.put("known_cogs_paise",cogs);r.put("known_return_cost_paise",returns);
            r.put("known_net_cogs_paise",cogs-returns);r.put("valuation_adjustment_paise",adjustments);
            r.put("unvalued_sale_lines",count(d,"SELECT COUNT(*) FROM sale_items i LEFT JOIN flow_valuation f ON f.kind='SALE' AND f.source_id=i.sale AND f.product_id=i.product WHERE f.status IS NULL OR f.status='UNVALUED'"));
            r.put("unvalued_purchases",count(d,"SELECT COUNT(*) FROM purchases p LEFT JOIN flow_valuation f ON f.kind='PURCHASE' AND f.source_id=p.id AND f.product_id=p.product_id WHERE f.status IS NULL OR f.status='UNVALUED'"));
            d.setTransactionSuccessful();return r;
        }finally{d.endTransaction();}
    }
}
