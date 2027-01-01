package com.kanakkupillai.mobile;
import java.util.*;
import java.math.BigInteger;

public final class SaleMathTest {
    static int checks=0;
    static void check(boolean yes,String label){if(!yes)throw new AssertionError(label);checks++;System.out.println("PASS "+label);}
    static boolean rejects(Runnable op){try{op.run();return false;}catch(Rules.Invalid e){return true;}}
    static Map<String,Object> input(String kind,long discount,long... pairs){
        List<Map<String,Object>> lines=new ArrayList<>();for(int i=0;i<pairs.length;i+=2)lines.add(Map.of("id",pairs[i],"qty",pairs[i+1]));
        Map<String,Object> r=new HashMap<>();r.put("items",lines);r.put("discount_type",kind);r.put("discount_input",discount);r.put("payment_mode","CASH");return r;
    }
    static SaleMath.Item item(long id,long qty,long price,long stock,String mode,long rate){return new SaleMath.Item(id,"P"+id,"Item "+id,qty,price,stock,mode,rate);}
    static SaleMath.Quote quote(Map<String,Object> in,SaleMath.Item... lines){return new SaleMath.Quote(new SaleMath.Input(in,false),Arrays.asList(lines));}
    public static void main(String[] args){
        check(Rules.allows(Rules.ADMIN,"quoteSale")&&Rules.allows(Rules.CASHIER,"quoteSale")&&!Rules.allows(Rules.STOCK,"quoteSale"),"quote scope");
        for(String action:Arrays.asList("setProductTax","previewReturn","returnSale","returnReceipt","returns"))
            check(Rules.allows(Rules.ADMIN,action)&&!Rules.allows(Rules.CASHIER,action)&&!Rules.allows(Rules.STOCK,action),"Admin only "+action);
        SaleMath.Quote incl=quote(input("FIXED",1770,1,1,2,1),item(1,1,11800,4,"INCLUSIVE",1800),item(2,1,5900,5,"INCLUSIVE",1800));
        check(incl.gross==17700&&incl.discount==1770&&incl.total==15930&&incl.taxable==13500&&incl.tax==2430,"desktop inclusive 118+59 discount17.70 golden");
        check(incl.lines.get(0).amounts.discount==1180&&incl.lines.get(1).amounts.discount==590&&incl.lines.get(0).amounts.tax==1620&&incl.lines.get(1).amounts.tax==810,"desktop line allocation/tax golden");
        SaleMath.Quote penny=quote(input("FIXED",1,1,1,2,1,3,1),item(1,1,100,1,"NONE",0),item(2,1,100,1,"NONE",0),item(3,1,100,1,"NONE",0));
        check(penny.lines.get(0).amounts.discount==0&&penny.lines.get(1).amounts.discount==1&&penny.lines.get(2).amounts.discount==0&&penny.total==299,"desktop cumulative half-up discount exact penny");
        SaleMath.Quote percent=quote(input("PERCENT",1250,1,1),item(1,1,101,1,"INCLUSIVE",1800));
        check(percent.discount==13&&percent.total==88&&percent.tax==13&&percent.taxable==75,"half-up percentage and inclusive tax");
        SaleMath.Quote excl=quote(input("FIXED",1000,1,1),item(1,1,10000,1,"EXCLUSIVE",1800));
        check(excl.taxable==9000&&excl.tax==1620&&excl.total==10620,"exclusive mathematical case (not desktop tax classification)");
        check(excl.total==excl.taxable+excl.tax,"cash/revenue/tax reconcile");
        check(rejects(()->quote(input("FIXED",0,1,1,2,1),item(1,1,100,1,"INCLUSIVE",500),item(2,1,100,1,"EXCLUSIVE",500))),"mixed inclusive/exclusive blocked");
        check(rejects(()->quote(input("FIXED",101,1,1),item(1,1,100,1,"NONE",0))),"overdiscount blocked");
        check(rejects(()->quote(input("FIXED",100,1,1),item(1,1,100,1,"NONE",0))),"zero total invoice blocked");
        check(rejects(()->item(1,2,100,1,"NONE",0)),"insufficient stock blocked");
        check(rejects(()->item(1,1,100,1,"NONE",1800))&&rejects(()->item(1,1,100,1,"EXCLUSIVE",0)),"unsupported tax policy blocked");
        Map<String,Object> credit=input("FIXED",0,1,1);credit.put("payment_mode","CREDIT");
        check(rejects(()->new SaleMath.Input(credit,false)),"unsupported non-cash blocked");
        Map<String,Object> injected=input("FIXED",0,1,1);injected.put("tax_paise",1);check(rejects(()->new SaleMath.Input(injected,false)),"caller tax override rejected");
        SaleMath.Quote changed=quote(input("FIXED",1770,1,1,2,1),item(1,1,11800,3,"INCLUSIVE",1800),item(2,1,5900,5,"INCLUSIVE",1800));
        check(!incl.key.equals(changed.key),"stock-stale quote fingerprint");
        SaleMath.Quote reordered=quote(input("FIXED",1770,2,1,1,1),item(2,1,5900,5,"INCLUSIVE",1800),item(1,1,11800,4,"INCLUSIVE",1800));
        check(incl.key.equals(reordered.key),"canonical line order quote");
        SaleMath.Amounts a=SaleMath.returnAmounts(3,0,1,300,1,46,"INCLUSIVE");
        SaleMath.Amounts b=SaleMath.returnAmounts(3,1,1,300,1,46,"INCLUSIVE");
        SaleMath.Amounts c=SaleMath.returnAmounts(3,2,1,300,1,46,"INCLUSIVE");
        check(a.total==100&&b.total==99&&c.total==100&&a.tax==15&&b.tax==16&&c.tax==15,"desktop cumulative partial-return golden");
        check(a.taxable+b.taxable+c.taxable==253&&a.discount+b.discount+c.discount==1,"all partial refunds close exact taxable/discount");
        check(SaleMath.returnAmounts(3,0,3,300,1,46,"INCLUSIVE").total==299,"full line includes exact original amount");
        check(rejects(()->SaleMath.returnAmounts(3,2,2,300,1,46,"INCLUSIVE")),"over-return blocked");
        check(rejects(()->SaleMath.returnAmounts(2,0,1,2,1,1,"INCLUSIVE")),"unsafe partial penny allocation denied");
        check(SaleMath.returnAmounts(2,0,2,2,1,1,"INCLUSIVE").total==1,"full return safe after partial denial");
        SaleMath.Amounts ea=SaleMath.returnAmounts(3,0,1,300,1,54,"EXCLUSIVE"),eb=SaleMath.returnAmounts(3,1,1,300,1,54,"EXCLUSIVE"),ec=SaleMath.returnAmounts(3,2,1,300,1,54,"EXCLUSIVE");
        check(ea.total+eb.total+ec.total==353&&ea.tax+eb.tax+ec.tax==54,"exclusive component refunds close");
        check(SaleMath.share(1000000000000L,999999999999L,1000000000000L)==999999999999L,"large cumulative allocation does not overflow");
        check(SaleMath.checkedLong(BigInteger.valueOf(Long.MIN_VALUE))==Long.MIN_VALUE &&
            SaleMath.checkedLong(BigInteger.valueOf(Long.MAX_VALUE))==Long.MAX_VALUE,"Android checked long boundary exact");
        check(rejects(()->SaleMath.checkedLong(BigInteger.valueOf(Long.MAX_VALUE).add(BigInteger.ONE))) &&
            rejects(()->SaleMath.checkedLong(BigInteger.valueOf(Long.MIN_VALUE).subtract(BigInteger.ONE))),"Android checked long overflow rejected both signs");
        check(SaleMath.share(Long.MAX_VALUE,Long.MAX_VALUE,Long.MAX_VALUE)==Long.MAX_VALUE,"maximum share no truncation");
        SaleMath.Quote phone=quote(input("FIXED",2360,1,2),item(1,2,11800,12,"INCLUSIVE",1800));
        check(phone.gross==23600&&phone.discount==2360&&phone.total==21240&&phone.taxable==18000&&phone.tax==3240,"API28 phone golden: 2x118 inclusive 18 percent and 23.60 discount");
        System.out.println("Sale math checks passed: "+checks);
    }
}
