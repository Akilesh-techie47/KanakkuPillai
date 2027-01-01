package com.kanakkupillai.mobile;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.text.Normalizer;
import java.text.SimpleDateFormat;
import java.util.*;

/** Customer-facing allowlisted original-sale text. No arbitrary strings, rows or private fields. */
final class ReceiptShareText {
    static final int MAX_BYTES=65536;
    private ReceiptShareText(){}
    private static Rules.Invalid invalid(){return Rules.bad("Receipt sharing is unavailable for this receipt.");}
    private static long number(Map<?,?> r,String field,long min,long max){
        Object v=r.get(field);
        if(!(v instanceof Integer||v instanceof Long))throw invalid();
        long n=((Number)v).longValue();if(n<min||n>max)throw invalid();return n;
    }
    private static long add(long a,long b){if(a<0||b<0||a>Rules.MAX_TOTAL-b)throw invalid();return a+b;}
    static String money(long paise){
        if(paise<0||paise>Rules.MAX_TOTAL)throw invalid();
        return "INR "+(paise/100)+"."+((paise%100)<10?"0":"")+(paise%100);
    }
    static String safeName(Object raw){
        if(!(raw instanceof String)||((String)raw).length()>100)throw invalid();
        String normalized=Normalizer.normalize((String)raw,Normalizer.Form.NFC);
        StringBuilder b=new StringBuilder();
        for(int i=0;i<normalized.length();){
            int code=normalized.codePointAt(i);i+=Character.charCount(code);
            int t=Character.getType(code);
            if(t==Character.SURROGATE)throw invalid();
            if(t==Character.CONTROL||t==Character.LINE_SEPARATOR||t==Character.PARAGRAPH_SEPARATOR||
                (t==Character.FORMAT&&code!=0x200c&&code!=0x200d)||code=='|'||code=='"'||code=='\\'){
                b.append(' ');
            }else b.appendCodePoint(code);
        }
        String result=b.toString().trim();if(result.isEmpty())throw invalid();
        // Isolate user-provided RTL text inside an explicit item marker.
        return "\u2068"+result+"\u2069";
    }
    static String render(Map<?,?> r){
        if(!"CASH_TAX_ONLY_UNVALUED".equals(r.get("accounting_status"))||!"CASH".equals(r.get("payment_mode")))
            throw invalid();
        long id=number(r,"id",1,Long.MAX_VALUE),created=number(r,"created",1,4102444800000L);
        Object raw=r.get("items");
        if(!(raw instanceof List))throw invalid();
        List<?> items=(List<?>)raw;if(items.isEmpty()||items.size()>100)throw invalid();
        SimpleDateFormat utc=new SimpleDateFormat("yyyy-MM-dd HH:mm:ss 'UTC'",Locale.ROOT);
        utc.setTimeZone(TimeZone.getTimeZone("UTC"));
        StringBuilder b=new StringBuilder("KanakkuPillai Mobile | Original sale receipt\n");
        b.append("Receipt #").append(id).append("\nRecorded: ").append(utc.format(new Date(created))).append("\n\n");
        long gross=0,discount=0,taxable=0,tax=0,total=0;
        for(Object item:items){
            if(!(item instanceof Map))throw invalid();
            Map<?,?> x=(Map<?,?>)item;
            long qty=number(x,"qty",1,Rules.MAX_STOCK),unit=number(x,"unit_paise",0,Rules.MAX_PRICE);
            long g=number(x,"gross_paise",0,Rules.MAX_TOTAL),d=number(x,"discount_paise",0,g),
                base=number(x,"taxable_paise",0,Rules.MAX_TOTAL),t=number(x,"tax_paise",0,Rules.MAX_TOTAL),
                lineTotal=number(x,"total_paise",0,Rules.MAX_TOTAL);
            String mode=x.get("tax_mode") instanceof String?(String)x.get("tax_mode"):"";
            if(qty*unit!=g||add(base,t)!=lineTotal||
                !Arrays.asList("NONE","INCLUSIVE","EXCLUSIVE").contains(mode)||
                ("NONE".equals(mode)&&t!=0)||(("EXCLUSIVE".equals(mode)?base:lineTotal)!=g-d))throw invalid();
            gross=add(gross,g);discount=add(discount,d);taxable=add(taxable,base);tax=add(tax,t);total=add(total,lineTotal);
            b.append("Item: ").append(safeName(x.get("name"))).append("\n  Qty: ").append(qty)
                .append(" | Unit price: ").append(money(unit)).append(" | Gross: ").append(money(g))
                .append("\n  Discount: ").append(money(d)).append(" | Taxable: ").append(money(base))
                .append(" | Aggregate tax: ").append(money(t)).append(" | Line total: ").append(money(lineTotal)).append("\n");
        }
        if(gross!=number(r,"gross_paise",1,Rules.MAX_TOTAL)||discount!=number(r,"discount_paise",0,gross)||
            taxable!=number(r,"taxable_paise",0,Rules.MAX_TOTAL)||tax!=number(r,"tax_paise",0,Rules.MAX_TOTAL)||
            total!=number(r,"total_paise",1,Rules.MAX_TOTAL)||add(taxable,tax)!=total)throw invalid();
        b.append("\nOriginal total before discount: ").append(money(gross))
            .append("\nDiscount: ").append(money(discount)).append("\nTaxable amount: ").append(money(taxable))
            .append("\nAggregate tax: ").append(money(tax)).append("\nOriginal cash total: ").append(money(total))
            .append("\n\nSample receipt, not a GST tax invoice. Original sale only: later returns or refunds are not included. Not proof of current balance.\n");
        String text=b.toString();
        if(text.getBytes(StandardCharsets.UTF_8).length>MAX_BYTES)throw invalid();
        return text;
    }
    static byte[] digest(String text){
        try{return MessageDigest.getInstance("SHA-256").digest(text.getBytes(StandardCharsets.UTF_8));}
        catch(java.security.NoSuchAlgorithmException e){throw new IllegalStateException("Receipt verification unavailable.");}
    }
}
