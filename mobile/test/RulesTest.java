package com.kanakkupillai.mobile;
import java.util.*;

public final class RulesTest {
    private static int count=0;
    private static void check(boolean ok,String name){
        if(!ok)throw new AssertionError(name);
        count++;System.out.println("PASS "+name);
    }
    private static boolean rejects(Runnable f){
        try{f.run();return false;}catch(Rules.Invalid e){return true;}
    }
    public static void main(String[] args){
        check(Rules.allows(Rules.ADMIN,"createProduct") && Rules.allows(Rules.ADMIN,"createUser")
            && Rules.allows(Rules.ADMIN,"sell"),"admin master of implemented actions");
        check(Rules.allows(Rules.STOCK,"products")&&Rules.allows(Rules.STOCK,"adjustStock")
            && Rules.allows(Rules.STOCK,"stockMovements"),"stock manager allowed inventory");
        check(!Rules.allows(Rules.STOCK,"createUser")&&!Rules.allows(Rules.STOCK,"sell")
            &&!Rules.allows(Rules.STOCK,"receipt")&&!Rules.allows(Rules.STOCK,"history")
            &&!Rules.allows(Rules.STOCK,"createProduct"),"stock manager denied financial and user/price writes");
        check(Rules.allows(Rules.CASHIER,"sell")&&!Rules.allows(Rules.CASHIER,"adjustStock")
            &&!Rules.allows(Rules.CASHIER,"stockMovements"),"cashier cannot adjust stock");
        check(!Rules.allows("unknown","products")&&!Rules.allows(Rules.ADMIN,"arbitrarySql"),"deny unknown roles/actions");
        check(rejects(()->Rules.role("ADMIN")),"no secondary admin creation");
        check(Rules.username(" SalEs_1 ").equals("sales_1"),"canonical username");
        check(rejects(()->Rules.username("x OR 1=1"))&&rejects(()->Rules.username("a")),"username rejects malicious/short input");
        check(rejects(()->Rules.password("secret"))&&Rules.password("long synthetic password").length()>12,"password floor");
        byte[] salt=Rules.salt(), salt2=Rules.salt();
        check(!Arrays.equals(salt,salt2),"unique random salts");
        byte[] hash=Rules.hash("synthetic sample password",salt,Rules.ITERATIONS);
        check(Rules.verify("synthetic sample password",salt,hash,Rules.ITERATIONS),"password verification");
        check(!Rules.verify("incorrect password",salt,hash,Rules.ITERATIONS),"incorrect password rejected");
        check(Rules.newStock(4,-2)==2&&Rules.newStock(2,5)==7,"signed stock adjustment");
        check(rejects(()->Rules.newStock(4,-5))&&rejects(()->Rules.newStock(1,0)),"negative and zero stock change rejected");
        check(rejects(()->Rules.newStock(1,Rules.MAX_STOCK)),"maximum stock enforced");
        check(Rules.total(0,109,3)==327&&Rules.total(327,50,2)==427,"integer paise totals");
        check(rejects(()->Rules.total(Rules.MAX_TOTAL,1,1)),"total limit");
        check(rejects(()->Rules.integer(1.1,0,100,"qty")),"floating quantity rejected");
        Map<String,Object> a=new HashMap<>();a.put("id",10);a.put("qty",2);
        Map<String,Object> b=new HashMap<>();b.put("id",1);b.put("qty",3);
        check(Rules.cartKey(Rules.cart(List.of(a,b))).equals("1:3;10:2;"),"canonical sorted cart");
        check(Rules.cartKey(Rules.cart(List.of(a,b))).equals(Rules.cartKey(Rules.cart(List.of(b,a)))),"same cart order-independent");
        check(rejects(()->Rules.cart(List.of(a,a)))&&rejects(()->Rules.cart(List.of())),"empty/duplicate cart denied");
        check(Rules.request("0123456789abcdef0123456789abcdef").length()==32&&rejects(()->Rules.request("different")),"idempotency request format");
        System.out.println("Rules tests passed: "+count);
    }
}
