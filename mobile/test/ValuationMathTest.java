package com.kanakkupillai.mobile;
public final class ValuationMathTest{
  static int checks=0;
  static void ok(boolean yes,String name){if(!yes)throw new AssertionError(name);checks++;System.out.println("PASS "+name);}
  static boolean reject(Runnable f){try{f.run();return false;}catch(Rules.Invalid e){return true;}}
  public static void main(String[] args){
    ok(Rules.allows(Rules.ADMIN,"openValuation")&&Rules.allows(Rules.ADMIN,"valuationReport"),"Admin valuation access");
    ok(!Rules.allows(Rules.STOCK,"openValuation")&&!Rules.allows(Rules.STOCK,"valuationReport")&&!Rules.allows(Rules.CASHIER,"openValuation")&&!Rules.allows(Rules.CASHIER,"valuationReport"),"No stock manager or cashier monetary reports");
    ValuationMath.adjustmentPolicy(Rules.STOCK,false);
    ok(reject(()->ValuationMath.adjustmentPolicy(Rules.STOCK,true))&&reject(()->ValuationMath.adjustmentPolicy(Rules.CASHIER,false)),"stock manager unvalued adjustment only; valued Admin review");
    ok(!ValuationMath.returnPolicy(false,false)&&ValuationMath.returnPolicy(true,true),"valued and unvalued returns stay in original cost scope");
    ok(reject(()->ValuationMath.returnPolicy(false,true))&&reject(()->ValuationMath.returnPolicy(true,false)),"legacy cost cannot be invented or discarded on return");
    ValuationMath.Pool opening=ValuationMath.opening(3,100);
    ok(opening.qty==3&&opening.value==300,"explicit reviewed opening");
    ok(ValuationMath.opening(0,0).value==0,"zero quantity empty eligible pool");
    ok(reject(()->ValuationMath.opening(0,100))&&reject(()->ValuationMath.opening(2,-1)),"invalid opening rejected");
    ok(reject(()->ValuationMath.opening(1000000,1000000000)),"opening total bound");
    ValuationMath.Change purchase=ValuationMath.receive(opening,3,202);
    ok(purchase.after.qty==6&&purchase.after.value==502&&purchase.amount==202,"paid/free purchase cost golden");
    ValuationMath.Change sale=ValuationMath.issue(purchase.after,2);
    ok(sale.amount==167&&sale.after.qty==4&&sale.after.value==335,"moving-average COGS exact aggregate rather than rounded unit");
    ValuationMath.Change second=ValuationMath.issue(sale.after,1);
    ok(second.amount==84&&second.after.qty==3&&second.after.value==251,"next cost from remaining pool");
    long firstRestore=ValuationMath.restoredCost(sale.amount,2,0,1),secondRestore=ValuationMath.restoredCost(sale.amount,2,1,1);
    ok(firstRestore==84&&secondRestore==83&&firstRestore+secondRestore==167,"exact original COGS cumulative return golden");
    ValuationMath.Change ret1=ValuationMath.receive(second.after,1,firstRestore),ret2=ValuationMath.receive(ret1.after,1,secondRestore);
    ok(ret2.after.qty==5&&ret2.after.value==418,"return cost reverses original while preserving subsequent cost");
    ValuationMath.Change writeoff=ValuationMath.issue(ret2.after,1);
    ValuationMath.Change gain=ValuationMath.receive(writeoff.after,1,50);
    ok(writeoff.amount==84&&gain.after.qty==5&&gain.after.value==384,"reviewed adjustment conservation");
    ValuationMath.Change last=ValuationMath.issue(gain.after,5);
    ok(last.amount==384&&last.after.qty==0&&last.after.value==0,"depletion closes value exactly");
    ok(ValuationMath.issue(ValuationMath.opening(1,0),1).amount==0,"explicit zero-value stock allowed");
    ok(reject(()->new ValuationMath.Pool(0,10))&&reject(()->new ValuationMath.Pool(-1,0)),"inconsistent/negative pool refused");
    ok(reject(()->ValuationMath.issue(opening,4))&&reject(()->ValuationMath.receive(opening,0,100)),"invalid physical changes denied");
    ok(reject(()->ValuationMath.receive(new ValuationMath.Pool(1,Rules.MAX_TOTAL),1,1))&&reject(()->ValuationMath.receive(new ValuationMath.Pool(Rules.MAX_STOCK,1),1,0)),"qty/value bounds");
    ok(reject(()->ValuationMath.restoredCost(167,2,1,2)),"over-restored cost denied");
    ok(ValuationMath.restoredCost(1,3,0,1)+ValuationMath.restoredCost(1,3,1,1)+ValuationMath.restoredCost(1,3,2,1)==1,"penny partial costs close exactly");
    ok(opening.value+purchase.amount-sale.amount-second.amount+firstRestore+secondRestore-writeoff.amount+gain.amount==gain.after.value,"scoped pool equation reconciles");
    System.out.println("Valuation math checks passed: "+checks);
  }
}
