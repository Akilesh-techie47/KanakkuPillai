package com.kanakkupillai.mobile;

import java.security.MessageDigest;
import java.security.SecureRandom;
import java.util.*;
import javax.crypto.SecretKeyFactory;
import javax.crypto.spec.PBEKeySpec;

/** Local application policy and integer-paise sale rules. No I/O or credentials. */
final class Rules {
    static final String ADMIN="ADMIN", STOCK="STOCK_MANAGER", CASHIER="CASHIER";
    static final long MAX_PRICE=1000000000L, MAX_STOCK=1000000L, MAX_TOTAL=1000000000000L;
    static final int ITERATIONS=600000;
    static final class Invalid extends RuntimeException {
        final String code;
        Invalid(String code, String msg) {super(msg);this.code=code;}
    }
    static Invalid bad(String msg){return new Invalid("invalid",msg);}
    static Invalid denied(){return new Invalid("denied","You do not have access to this operation.");}
    static boolean allows(String role, String action) {
        if (ADMIN.equals(role)) return Arrays.asList("products","createProduct","adjustStock","sell","history","receipt","users","createUser","rotateOwnerCode","resetEmployee","stockMovements","suppliers","createSupplier","purchase","purchases","purchaseReceipt","setUserActive","quoteSale","setProductTax","previewReturn","returnSale","returnReceipt","returns","openValuation","valuationReport").contains(action);
        if (STOCK.equals(role)) return Arrays.asList("products","adjustStock","stockMovements").contains(action);
        if (CASHIER.equals(role)) return Arrays.asList("products","sell","history","receipt","quoteSale").contains(action);
        return false;
    }
    static void require(String role,String action){if(!allows(role,action))throw denied();}
    static String text(Object v,int lo,int hi,String label) {
        if(!(v instanceof String))throw bad(label+" is required.");
        String s=((String)v).trim();
        if(s.length()<lo || s.length()>hi || s.chars().anyMatch(Character::isISOControl))
            throw bad(label+" is invalid.");
        return s;
    }
    static String username(Object v) {
        String s=text(v,3,40,"Username").toLowerCase(Locale.ROOT);
        if(!s.matches("[a-z0-9][a-z0-9_.-]{2,39}"))throw bad("Use 3-40 letters, digits, dots, underscores or hyphens.");
        return s;
    }
    static String password(Object v) {
        if(!(v instanceof String)||((String)v).length()<12||((String)v).length()>128)
            throw bad("Password must have 12-128 characters.");
        return (String)v;
    }
    static long integer(Object x,long low,long high,String label) {
        if(!(x instanceof Integer || x instanceof Long))throw bad(label+" must be a whole number.");
        long n=((Number)x).longValue();
        if(n<low||n>high)throw bad(label+" is out of range.");
        return n;
    }
    static String role(Object v) {
        if(STOCK.equals(v)||CASHIER.equals(v))return (String)v;
        throw bad("Only Stock Manager or Cashier accounts can be added.");
    }
    static String request(Object v) {
        String s=text(v,32,32,"Request ID");
        if(!s.matches("[0-9a-f]{32}"))throw bad("Invalid request ID.");
        return s;
    }
    static String sku(Object v){
        return text(v,1,64,"SKU").toUpperCase(Locale.ROOT);
    }
    static Map<Long,Long> cart(Object raw) {
        if(!(raw instanceof List))throw bad("Cart is required.");
        List<?> rows=(List<?>)raw;
        if(rows.isEmpty()||rows.size()>100)throw bad("Cart must include 1-100 products.");
        Map<Long,Long> result=new TreeMap<>();
        for(Object x:rows){
            if(!(x instanceof Map))throw bad("Invalid cart line.");
            Map<?,?> m=(Map<?,?>)x;
            long id=integer(m.get("id"),1,Long.MAX_VALUE,"Product");
            long qty=integer(m.get("qty"),1,MAX_STOCK,"Quantity");
            if(result.put(id,qty)!=null)throw bad("Duplicate product in cart.");
        }
        return result;
    }
    static String cartKey(Map<Long,Long> lines) {
        StringBuilder b=new StringBuilder();
        for(Map.Entry<Long,Long> line:new TreeMap<>(lines).entrySet())
            b.append(line.getKey()).append(':').append(line.getValue()).append(';');
        return b.toString();
    }
    static long total(long current,long price,long qty) {
        if(price<0||price>MAX_PRICE||qty<1||qty>MAX_STOCK||current<0||current>MAX_TOTAL)
            throw bad("Invalid sale amount.");
        long amount=Math.multiplyExact(price,qty);
        if(amount>MAX_TOTAL-current)throw bad("Receipt amount exceeds supported limit.");
        return current+amount;
    }
    static long newStock(long current,long delta) {
        if(current<0||current>MAX_STOCK||delta<-MAX_STOCK||delta>MAX_STOCK||delta==0)
            throw bad("Invalid stock adjustment.");
        long result=current+delta;
        if(result<0||result>MAX_STOCK)throw bad("Stock must remain within supported limits.");
        return result;
    }
    /** M2 cash-paid, untaxed and undiscounted purchase request; unsupported business cases fail closed. */
    static final class PurchaseInput {
        final long supplier,product,paid,free,unit,expected,received,amount;
        final String invoice,request,payload;
        PurchaseInput(Map<?,?> a){
            Set<String> allowed=new HashSet<>(Arrays.asList("supplier_id","product_id","quantity","free_qty","unit_paise","expected_stock","invoice_ref","request","payment_mode","tax_paise","discount_paise"));
            if(!allowed.containsAll(a.keySet()))throw bad("Unsupported purchase fields.");
            supplier=integer(a.get("supplier_id"),1,Long.MAX_VALUE,"Supplier");
            product=integer(a.get("product_id"),1,Long.MAX_VALUE,"Product");
            paid=integer(a.get("quantity"),1,MAX_STOCK,"Paid quantity");
            free=integer(a.get("free_qty"),0,MAX_STOCK,"Free quantity");
            unit=integer(a.get("unit_paise"),1,MAX_PRICE,"Unit cost");
            expected=integer(a.get("expected_stock"),0,MAX_STOCK,"Expected stock");
            invoice=text(a.get("invoice_ref"),1,80,"Invoice reference").toUpperCase(Locale.ROOT);
            if(invoice.length()>80)throw bad("Invoice reference is too long.");
            request=request(a.get("request"));
            if(!"CASH".equals(a.get("payment_mode")))throw bad("Only cash-paid purchases are supported.");
            if(integer(a.get("tax_paise"),0,MAX_TOTAL,"Tax")!=0
                ||integer(a.get("discount_paise"),0,MAX_TOTAL,"Discount")!=0)
                throw bad("Taxed or discounted purchases are not supported in this milestone.");
            received=paid+free;
            if(received>MAX_STOCK)throw bad("Received quantity exceeds stock limit.");
            amount=Math.multiplyExact(paid,unit);
            if(amount>MAX_TOTAL)throw bad("Purchase amount exceeds supported limit.");
            payload=supplier+":"+product+":"+paid+":"+free+":"+unit+":"+expected+":"+invoice.length()+":"+invoice;
        }
        long stockAfter(long actual){
            if(actual!=expected)throw bad("Stock changed; refresh and review the purchase.");
            return newStock(actual,received);
        }
    }
    static byte[] salt(){byte[] s=new byte[16];new SecureRandom().nextBytes(s);return s;}
    static byte[] hash(String pass,byte[] salt,int iterations) {
        PBEKeySpec spec=new PBEKeySpec(pass.toCharArray(),salt,iterations,256);
        try {return SecretKeyFactory.getInstance("PBKDF2WithHmacSHA256").generateSecret(spec).getEncoded();}
        catch (Exception e) {throw new IllegalStateException("Password hashing unavailable.");}
        finally {spec.clearPassword();}
    }
    static boolean verify(String pass,byte[] salt,byte[] expected,int iterations){
        return MessageDigest.isEqual(hash(pass,salt,iterations),expected);
    }
}
