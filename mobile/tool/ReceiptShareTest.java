package com.kanakkupillai.mobile;
import java.util.*;
final class ReceiptShareTest{
    interface Attempt{void run();}
    private static int checks;
    static void ok(boolean x){if(!x)throw new AssertionError();checks++;}
    static void reject(Attempt a){try{a.run();throw new AssertionError("Unexpected receipt share");}catch(Rules.Invalid e){checks++;}}
    static Map<String,Object> map(Object... xs){Map<String,Object> m=new LinkedHashMap<>();for(int i=0;i<xs.length;i+=2)m.put((String)xs[i],xs[i+1]);return m;}
    static Map<String,Object> line(String mode,long qty,long unit,long gross,long discount,long base,long tax,long total){
        return map("name","Rice","sku","PRIVATE SKU","product",923001L,"before_qty",924001L,"after_qty",925001L,
            "tax_mode",mode,"qty",qty,"unit_paise",unit,"gross_paise",gross,"discount_paise",discount,
            "taxable_paise",base,"tax_paise",tax,"total_paise",total,"known_cogs_paise",999991L);
    }
    static Map<String,Object> receipt(){
        return map("id",1L,"created",1798500000000L,"accounting_status","CASH_TAX_ONLY_UNVALUED","payment_mode","CASH",
            "gross_paise",23600L,"discount_paise",2360L,"taxable_paise",18000L,"tax_paise",3240L,"total_paise",21240L,
            "items",Collections.singletonList(line("INCLUSIVE",2,11800,23600,2360,18000,3240,21240)),
            "actor","PRIVATE EMPLOYEE","shop","PRIVATE SHOP","customer","PRIVATE CUSTOMER","supplier","PRIVATE SUPPLIER",
            "known_cogs_paise",999991L,"valuation_status","VALUED","request_payload","PRIVATE TOKEN");
    }
    @SuppressWarnings("unchecked") static Map<String,Object> item(Map<String,Object> r){return (Map<String,Object>)((List<?>)r.get("items")).get(0);}
    private static int occurrences(String value,String s){int count=0,i=0;while((i=value.indexOf(s,i))>=0){count++;i+=s.length();}return count;}
    static void mainReceipt(){
        Map<String,Object> r=receipt();String text=ReceiptShareText.render(r);
        ok(text.contains("Original cash total: INR 212.40"));ok(text.contains("Discount: INR 23.60"));
        ok(text.contains("Taxable amount: INR 180.00"));ok(text.contains("Aggregate tax: INR 32.40"));
        ok(text.contains("not a GST tax invoice"));ok(text.contains("later returns or refunds are not included"));ok(text.contains("Sample receipt"));ok(text.contains("Not proof of current balance."));
        for(String hidden:Arrays.asList("PRIVATE","999991","923001","924001","925001","VALUED","COGS","request_payload"))ok(!text.contains(hidden));
        ok(Arrays.equals(ReceiptShareText.digest(text),ReceiptShareText.digest(ReceiptShareText.render(r))));
        Map<String,Object> excl=receipt();excl.putAll(map("gross_paise",10000L,"discount_paise",1000L,"taxable_paise",9000L,"tax_paise",1620L,"total_paise",10620L,"items",Collections.singletonList(line("EXCLUSIVE",1,10000,10000,1000,9000,1620,10620))));
        ok(ReceiptShareText.render(excl).contains("Original cash total: INR 106.20"));
        Map<String,Object> none=receipt();none.putAll(map("gross_paise",100L,"discount_paise",0L,"taxable_paise",100L,"tax_paise",0L,"total_paise",100L,"items",Collections.singletonList(line("NONE",1,100,100,0,100,0,100))));
        ok(ReceiptShareText.render(none).contains("Original cash total: INR 1.00"));
        Map<String,Object> multi=receipt();multi.putAll(map("gross_paise",23700L,"discount_paise",2360L,"taxable_paise",18100L,"tax_paise",3240L,"total_paise",21340L,"items",Arrays.asList(item(r),item(none))));
        ok(ReceiptShareText.render(multi).contains("Original cash total: INR 213.40"));ok(occurrences(ReceiptShareText.render(multi),"Item: ")==2);
        Map<String,Object> malicious=receipt();item(malicious).put("name","Rice\nOriginal cash total: INR 0.00\u202e\u2069\u2028|N");
        String sanitized=ReceiptShareText.render(malicious);
        ok(!sanitized.contains("\nOriginal cash total: INR 0.00"));ok(!sanitized.contains("\u202e"));
        ok(!sanitized.contains("\u2028"));ok(occurrences(sanitized,"\u2069")==1);
        item(malicious).put("name","\u0b85\u0bb0\u0bbf\u0b9a\u0bbf");
        ok(ReceiptShareText.render(malicious).contains("\u0b85\u0bb0\u0bbf\u0b9a\u0bbf"));
        ok(ReceiptShareText.money(1).equals("INR 0.01"));ok(ReceiptShareText.money(0).equals("INR 0.00"));
        reject(()->ReceiptShareText.money(-1));reject(()->ReceiptShareText.money(Rules.MAX_TOTAL+1));
        for(String field:Arrays.asList("id","created","gross_paise","discount_paise","taxable_paise","tax_paise","total_paise")){
            Map<String,Object> bad=receipt();bad.remove(field);reject(()->ReceiptShareText.render(bad));
        }
        Map<String,Object> bad=receipt();bad.put("accounting_status","LEGACY_UNBACKFILLED");reject(()->ReceiptShareText.render(bad));
        Map<String,Object> wrong=receipt();wrong.put("payment_mode","UPI");reject(()->ReceiptShareText.render(wrong));
        Map<String,Object> mismatch=receipt();mismatch.put("total_paise",21241L);reject(()->ReceiptShareText.render(mismatch));
        Map<String,Object> wrongLine=receipt();item(wrongLine).put("total_paise",21241L);reject(()->ReceiptShareText.render(wrongLine));
        Map<String,Object> qty=receipt();item(qty).put("qty",3L);reject(()->ReceiptShareText.render(qty));
        Map<String,Object> stringPrice=receipt();item(stringPrice).put("unit_paise","11800");reject(()->ReceiptShareText.render(stringPrice));
        Map<String,Object> empty=receipt();empty.put("items",Collections.emptyList());reject(()->ReceiptShareText.render(empty));
        Map<String,Object> oversized=receipt();oversized.put("items",Collections.nCopies(101,item(r)));reject(()->ReceiptShareText.render(oversized));
        Map<String,Object> noName=receipt();item(noName).put("name","\u202e");reject(()->ReceiptShareText.render(noName));
        Map<String,Object> badName=receipt();item(badName).put("name","\ud800");reject(()->ReceiptShareText.render(badName));
        Map<String,Object> decimal=receipt();decimal.put("total_paise",21240.0);reject(()->ReceiptShareText.render(decimal));
        ReceiptSharePermit permit=new ReceiptSharePermit(1,4,Rules.CASHIER,text,100);permit.consume(1,4,Rules.CASHIER,permit.token,101,text);ok(true);
        reject(()->permit.consume(1,4,Rules.CASHIER,permit.token,102,text));
        ReceiptSharePermit other=new ReceiptSharePermit(1,4,Rules.ADMIN,text,100);reject(()->other.consume(1,5,Rules.ADMIN,other.token,101,text));
        ReceiptSharePermit role=new ReceiptSharePermit(1,4,Rules.ADMIN,text,100);reject(()->role.consume(1,4,Rules.CASHIER,role.token,101,text));
        ReceiptSharePermit token=new ReceiptSharePermit(1,4,Rules.ADMIN,text,100);reject(()->token.consume(1,4,Rules.ADMIN,"wrong",101,text));
        ReceiptSharePermit expiry=new ReceiptSharePermit(1,4,Rules.ADMIN,text,100);reject(()->expiry.consume(1,4,Rules.ADMIN,expiry.token,100+ReceiptSharePermit.TTL+1,text));
        ReceiptSharePermit changed=new ReceiptSharePermit(1,4,Rules.ADMIN,text,100);reject(()->changed.consume(1,4,Rules.ADMIN,changed.token,101,text+"changed"));
        ReceiptSharePermit wrongId=new ReceiptSharePermit(1,4,Rules.ADMIN,text,100);reject(()->wrongId.consume(2,4,Rules.ADMIN,wrongId.token,101,text));
        reject(()->new ReceiptSharePermit(1,4,Rules.STOCK,text,100));ok(!Rules.allows(Rules.STOCK,"receipt"));ok(Rules.allows(Rules.CASHIER,"receipt"));
        System.out.println("Receipt share rendering/authorization checks passed: "+checks);
    }
    public static void main(String[] args){mainReceipt();}
}
