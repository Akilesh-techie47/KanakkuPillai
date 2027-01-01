package com.kanakkupillai.mobile;

import java.math.BigInteger;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.*;

/** M3 exact arithmetic, not a statutory tax classification or a general ledger. */
final class SaleMath {
    static final String NONE="NONE", INCLUSIVE="INCLUSIVE", EXCLUSIVE="EXCLUSIVE";
    static final String FIXED="FIXED", PERCENT="PERCENT";
    static final long BP=10000;
    static long share(long total,long part,long whole){
        if(total<0||part<0||whole<=0||part>whole)throw Rules.bad("Invalid allocation.");
        return checkedLong(BigInteger.valueOf(total).multiply(BigInteger.valueOf(part))
            .add(BigInteger.valueOf(whole/2)).divide(BigInteger.valueOf(whole)));
    }
    /** Android API 26+ compatible exact conversion: BigInteger.longValueExact is API 31. */
    static long checkedLong(BigInteger value){
        if(value.compareTo(BigInteger.valueOf(Long.MIN_VALUE))<0 ||
            value.compareTo(BigInteger.valueOf(Long.MAX_VALUE))>0)
            throw Rules.bad("Allocation exceeds supported range.");
        return value.longValue();
    }
    static long rate(Object raw){return Rules.integer(raw,0,BP,"GST rate basis points");}
    static String mode(Object mode,long rate){
        if(rate==0&&NONE.equals(mode))return NONE;
        if(rate>0&&(INCLUSIVE.equals(mode)||EXCLUSIVE.equals(mode)))return (String)mode;
        throw Rules.bad("Use NONE for zero tax, or an explicit inclusive/exclusive mode for a positive rate.");
    }
    static long plus(long a,long b){
        if(a<0||b<0||a>Rules.MAX_TOTAL||b>Rules.MAX_TOTAL-a)
            throw Rules.bad("Invoice exceeds supported total.");
        return a+b;
    }
    static String digest(String value) {
        try {
            byte[] hash=MessageDigest.getInstance("SHA-256").digest(value.getBytes(StandardCharsets.UTF_8));
            StringBuilder result=new StringBuilder();
            for(byte b:hash){int n=b&255;result.append("0123456789abcdef".charAt(n>>4)).append("0123456789abcdef".charAt(n&15));}
            return result.toString();
        }catch(Exception e){throw new IllegalStateException("Quote calculation unavailable.");}
    }
    static String quoteKey(Object value){
        String key=Rules.text(value,64,64,"Quote fingerprint");
        if(!key.matches("[0-9a-f]{64}"))throw Rules.bad("Invalid quote. Review again.");
        return key;
    }
    static void keys(Map<?,?> a,String... allowed){
        if(!new HashSet<>(Arrays.asList(allowed)).equals(a.keySet()))throw Rules.bad("Unsupported or missing transaction fields.");
    }
    static final class Input {
        final Map<Long,Long> cart;
        final String kind;
        final long discount;
        Input(Map<?,?> a,boolean commit){
            if(commit)keys(a,"items","discount_type","discount_input","payment_mode","request","quote_key");
            else keys(a,"items","discount_type","discount_input","payment_mode");
            if(!"CASH".equals(a.get("payment_mode")))throw Rules.bad("Only cash sale records are supported.");
            Object items=a.get("items");
            cart=Rules.cart(items);
            for(Object x:(List<?>)items)keys((Map<?,?>)x,"id","qty");
            Object type=a.get("discount_type");
            if(!FIXED.equals(type)&&!PERCENT.equals(type))throw Rules.bad("Unsupported discount type.");
            kind=(String)type;
            discount=Rules.integer(a.get("discount_input"),0,PERCENT.equals(kind)?BP:Rules.MAX_TOTAL,"Discount");
        }
        long discountFor(long gross){
            long amount=PERCENT.equals(kind)?share(gross,discount,BP):discount;
            if(amount>gross)throw Rules.bad("Discount exceeds quoted sale amount.");
            return amount;
        }
        String payload(String quote){return Rules.cartKey(cart)+kind+":"+discount+":CASH:"+quote;}
    }
    static final class Item {
        final long id,qty,unit,stock,rate,gross;
        final String sku,name,mode;
        Item(long id,String sku,String name,long qty,long unit,long stock,String mode,long rate){
            if(id<=0||qty<1||qty>Rules.MAX_STOCK||unit<0||unit>Rules.MAX_PRICE
                ||stock<qty||stock>Rules.MAX_STOCK||rate<0||rate>BP)throw Rules.bad("Invalid product quantity, price, tax or stock.");
            this.id=id;this.sku=sku;this.name=name;this.qty=qty;this.unit=unit;this.stock=stock;this.mode=mode(mode,rate);this.rate=rate;
            this.gross=Rules.total(0,unit,qty);
        }
    }
    static final class Amounts {
        final long gross,discount,net,taxable,tax,total;
        Amounts(long gross,long discount,String mode,long tax){
            if(gross<0||discount<0||discount>gross||tax<0)throw Rules.bad("Invalid amount snapshot.");
            this.gross=gross;this.discount=discount;this.net=gross-discount;this.tax=tax;
            if(INCLUSIVE.equals(mode)){if(tax>net)throw Rules.bad("This partial tax allocation cannot be reconciled; review full line return.");this.taxable=net-tax;this.total=net;}
            else if(EXCLUSIVE.equals(mode)){this.taxable=net;this.total=plus(net,tax);}
            else if(NONE.equals(mode)&&tax==0){this.taxable=net;this.total=net;}
            else throw Rules.bad("Unsupported tax snapshot.");
        }
        Map<String,Object> publicMap(){
            Map<String,Object> m=new LinkedHashMap<>();m.put("gross_paise",gross);m.put("discount_paise",discount);m.put("net_price_paise",net);
            m.put("taxable_paise",taxable);m.put("tax_paise",tax);m.put("total_paise",total);return m;
        }
    }
    static final class Line {
        final Item item;final Amounts amounts;
        Line(Item item,long discount){
            this.item=item;
            long net=item.gross-discount;
            long tax=item.rate==0?0:share(net,item.rate,INCLUSIVE.equals(item.mode)?BP+item.rate:BP);
            this.amounts=new Amounts(item.gross,discount,item.mode,tax);
        }
        Map<String,Object> publicMap(){
            Map<String,Object> m=amounts.publicMap();
            m.put("product",item.id);m.put("sku",item.sku);m.put("name",item.name);m.put("qty",item.qty);
            m.put("unit_paise",item.unit);m.put("tax_mode",item.mode);m.put("tax_rate_bp",item.rate);
            m.put("before_qty",item.stock);m.put("after_qty",item.stock-item.qty);return m;
        }
    }
    static final class Quote {
        final List<Line> lines;final long gross,discount,net,taxable,tax,total;
        final String key;
        Quote(Input in,List<Item> input){
            input=new ArrayList<>(input);input.sort(Comparator.comparingLong(x->x.id));
            if(input.isEmpty()||input.size()!=in.cart.size())throw Rules.bad("Cart products unavailable.");
            long g=0;String taxMode=NONE;Set<Long> seen=new HashSet<>();
            for(Item i:input){
                if(!seen.add(i.id)||!Objects.equals(in.cart.get(i.id),i.qty))throw Rules.bad("Cart mismatch.");
                g=plus(g,i.gross);
                if(!NONE.equals(i.mode)){
                    if(!NONE.equals(taxMode)&&!taxMode.equals(i.mode))throw Rules.bad("Mixed inclusive and exclusive taxable prices are not supported.");
                    taxMode=i.mode;
                }
            }
            if(g==0)throw Rules.bad("Zero-price invoices are not supported.");
            gross=g;discount=in.discountFor(g);
            long cumulative=0,previous=0,n=0,b=0,t=0,h=0;
            lines=new ArrayList<>();
            StringBuilder evidence=new StringBuilder(in.kind+":"+in.discount+":CASH:");
            for(Item i:input){
                cumulative+=i.gross;long target=share(discount,cumulative,gross);
                Line line=new Line(i,target-previous);previous=target;lines.add(line);
                Amounts a=line.amounts;
                n=plus(n,a.net);b=plus(b,a.taxable);t=plus(t,a.tax);h=plus(h,a.total);
                evidence.append(i.id).append(':').append(i.qty).append(':').append(i.unit).append(':').append(i.stock).append(':')
                    .append(i.mode).append(':').append(i.rate).append(':').append(i.sku.length()).append(':').append(i.sku)
                    .append(':').append(i.name.length()).append(':').append(i.name).append(':').append(a.discount)
                    .append(':').append(a.tax).append(';');
            }
            if(h<=0||gross-discount!=n||b+t!=h)throw Rules.bad("Zero value or unreconciled invoices are not supported.");
            net=n;taxable=b;tax=t;total=h;key=digest(evidence.toString());
        }
        Map<String,Object> publicMap(){
            Map<String,Object> m=new LinkedHashMap<>();
            m.put("gross_paise",gross);m.put("discount_paise",discount);m.put("net_price_paise",net);
            m.put("taxable_paise",taxable);m.put("tax_paise",tax);m.put("total_paise",total);m.put("quote_key",key);
            List<Map<String,Object>> items=new ArrayList<>();for(Line line:lines)items.add(line.publicMap());m.put("items",items);return m;
        }
    }
    static Amounts returnAmounts(long whole,long previous,long quantity,long gross,long discount,long tax,String mode){
        if(whole<1||previous<0||quantity<1||previous>whole||quantity>whole-previous)
            throw Rules.bad("Return exceeds original remaining quantity.");
        Amounts original=new Amounts(gross,discount,mode,tax);
        if(original.total>Rules.MAX_TOTAL)throw Rules.bad("Invalid original invoice.");
        long next=previous+quantity;
        return new Amounts(
            share(gross,next,whole)-share(gross,previous,whole),
            share(discount,next,whole)-share(discount,previous,whole),
            mode,share(tax,next,whole)-share(tax,previous,whole));
    }
}
