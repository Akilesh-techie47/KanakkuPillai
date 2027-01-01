package com.kanakkupillai.mobile;

/** M4 explicitly opened, bounded moving weighted-average stock value in integer paise. */
final class ValuationMath {
    static final class Pool {
        final long qty,value;
        Pool(long qty,long value){
            if(qty<0||qty>Rules.MAX_STOCK||value<0||value>Rules.MAX_TOTAL||(qty==0&&value!=0))
                throw Rules.bad("Inventory valuation does not reconcile.");
            this.qty=qty;this.value=value;
        }
    }
    static final class Change {
        final Pool before,after;
        final long amount;
        Change(Pool before,Pool after,long amount){this.before=before;this.after=after;this.amount=amount;}
    }
    static Pool opening(long qty,long unit){
        if(unit<0||unit>Rules.MAX_PRICE||(qty==0&&unit!=0))throw Rules.bad("Invalid opening cost or empty-stock value.");
        if(qty<0||qty>Rules.MAX_STOCK)throw Rules.bad("Invalid opening quantity.");
        long amount=Math.multiplyExact(qty,unit);
        return new Pool(qty,amount);
    }
    static Change receive(Pool pool,long qty,long value){
        if(qty<1||qty>Rules.MAX_STOCK||value<0||value>Rules.MAX_TOTAL-pool.value)
            throw Rules.bad("Invalid incoming stock valuation.");
        return new Change(pool,new Pool(Rules.newStock(pool.qty,qty),pool.value+value),value);
    }
    static Change issue(Pool pool,long qty){
        if(qty<1||qty>pool.qty)throw Rules.bad("Insufficient valued stock.");
        long cost=SaleMath.share(pool.value,qty,pool.qty);
        return new Change(pool,new Pool(pool.qty-qty,pool.value-cost),cost);
    }
    static void adjustmentPolicy(String role,boolean valued){
        Rules.require(role,"adjustStock");
        if(valued&&!Rules.ADMIN.equals(role))throw Rules.bad("Admin review is required for this stock adjustment.");
    }
    static boolean returnPolicy(boolean originalValued,boolean poolValued){
        if(!originalValued&&poolValued)throw Rules.bad("Original sale has no verified cost. Admin valuation review is required before returning into valued stock.");
        if(originalValued&&!poolValued)throw Rules.bad("Original valued sale cannot be restored without its valuation pool.");
        return originalValued;
    }
    static long restoredCost(long originalCost,long originalQty,long prior,long quantity){
        if(originalQty<=0||prior<0||quantity<1||prior>originalQty||quantity>originalQty-prior||originalCost<0||originalCost>Rules.MAX_TOTAL)
            throw Rules.bad("Original cost return allocation unavailable.");
        return SaleMath.share(originalCost,prior+quantity,originalQty)-SaleMath.share(originalCost,prior,originalQty);
    }
}
