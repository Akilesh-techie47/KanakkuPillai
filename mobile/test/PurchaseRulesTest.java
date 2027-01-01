package com.kanakkupillai.mobile;
import java.util.*;

public final class PurchaseRulesTest {
  static int passed=0;
  static void check(boolean yes,String label){if(!yes)throw new AssertionError(label);passed++;System.out.println("PASS "+label);}
  static boolean denied(Runnable action){try{action.run();return false;}catch(Rules.Invalid e){return true;}}
  static Map<String,Object> sample(){
    Map<String,Object> m=new HashMap<>();
    m.put("supplier_id",1);m.put("product_id",2);m.put("quantity",3);m.put("free_qty",1);
    m.put("unit_paise",109);m.put("expected_stock",4);m.put("invoice_ref"," ref-1 ");
    m.put("request","0123456789abcdef0123456789abcdef");m.put("payment_mode","CASH");
    m.put("tax_paise",0);m.put("discount_paise",0);return m;
  }
  static boolean reject(String key,Object value){Map<String,Object> m=sample();m.put(key,value);return denied(()->new Rules.PurchaseInput(m));}
  public static void main(String[] args){
    boolean admin=true,stock=false,cashier=false;
    for(String action:Arrays.asList("suppliers","createSupplier","purchase","purchases","purchaseReceipt","setUserActive")){
      admin&=Rules.allows(Rules.ADMIN,action);stock|=Rules.allows(Rules.STOCK,action);cashier|=Rules.allows(Rules.CASHIER,action);
    }
    check(admin&&!stock&&!cashier,"purchases, suppliers and employee activation Admin-only");
    Rules.PurchaseInput p=new Rules.PurchaseInput(sample());
    check(p.amount==327&&p.received==4&&p.stockAfter(4)==8,"integer paid cost and free stock received");
    check(p.invoice.equals("REF-1"),"normalized supplier invoice");
    check(denied(()->p.stockAfter(5)),"stale stock refused");
    check(reject("supplier_id",0)&&reject("product_id",-1),"validated supplier and product IDs");
    check(reject("quantity",0)&&reject("quantity",1.5)&&reject("free_qty",-1),"validate paid/free quantities");
    check(reject("unit_paise",0)&&reject("unit_paise",1.1),"strict positive integer unit price");
    check(reject("invoice_ref"," ")&&reject("invoice_ref","bad\nref"),"invalid invoice references refused");
    check(reject("request","invalid"),"idempotency request validated");
    check(reject("payment_mode","CREDIT")&&reject("payment_mode","UPI")&&reject("payment_mode",null),"non-cash cases fail closed");
    check(reject("tax_paise",1)&&reject("discount_paise",1),"tax and discount cases fail closed");
    check(reject("gst_percent",18)&&reject("amount_due",100),"unknown fields fail closed");
    check(reject("quantity",1000000),"paid plus free quantity bounded");
    Map<String,Object> excessive=sample();excessive.put("unit_paise",1000000000);excessive.put("quantity",10000);excessive.put("free_qty",0);
    check(denied(()->new Rules.PurchaseInput(excessive)),"total paise upper bound");
    Map<String,Object> reordered=new TreeMap<>(sample());reordered.put("invoice_ref","REF-1");
    check(new Rules.PurchaseInput(reordered).payload.equals(p.payload),"normalized same retry payload");
    reordered.put("unit_paise",110);
    check(!new Rules.PurchaseInput(reordered).payload.equals(p.payload),"changed amount makes distinct payload");
    System.out.println("Purchase rules checks passed: "+passed);
  }
}
