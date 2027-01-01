package com.yuvabiller.yuva_owner;
final class PairingRecoveryTest {
    static int n;
    static void ok(boolean v){if(!v)throw new AssertionError("check "+(n+1));n++;}
    public static void main(String[] args){
        PairingRecovery<String> r=new PairingRecovery<>();
        ok(!r.begin());ok(!r.busy());ok(r.take()==null);
        r.restore(true);ok(r.expected());ok(r.busy());ok(r.needsRetryOnDeath());ok(r.begin());
        ok(!r.expected());ok(r.busy());ok(!r.begin());ok(r.take()==null);
        ok(r.finish("fresh synthetic result"));ok(!r.finish("duplicate"));ok(r.busy());
        ok("fresh synthetic result".equals(r.take()));ok(r.take()==null);ok(!r.busy());ok(!r.begin());
        r.restore(true);ok(r.begin());ok(r.finish("cancelled"));ok("cancelled".equals(r.take()));
        r.restore(true);ok(r.begin());ok(r.finish("missing"));ok("missing".equals(r.take()));
        r.restore(true);ok(r.expireExpected());ok(r.finish("interrupted"));ok(!r.begin());
        ok("interrupted".equals(r.take()));ok(r.take()==null);
        r.restore(true);ok(r.begin());r.clear();ok(!r.finish("late old result"));ok(r.take()==null);
        r.restore(true);ok(r.begin());ok(r.finish("not persisted"));
        PairingRecovery<String> afterProcessDeath=new PairingRecovery<>();
        afterProcessDeath.restore(r.needsRetryOnDeath());ok(afterProcessDeath.take()==null);
        ok(afterProcessDeath.expireExpected());ok(afterProcessDeath.finish("interrupted"));
        ok("interrupted".equals(afterProcessDeath.take()));
        PairingRecovery<String> noBundle=new PairingRecovery<>();
        ok(noBundle.acceptDelivered());ok(noBundle.finish("new system result"));
        ok("new system result".equals(noBundle.take()));ok(!noBundle.acceptDelivered());
        PairingRecovery<String> normal=new PairingRecovery<>();
        normal.observeNormalResult();ok(!normal.acceptDelivered());
        System.out.println("Pairing recovery checks passed: "+n);
    }
}
