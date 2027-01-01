package com.kanakkupillai.mobile;
final class RestoreRehearsalTicketTest {
    static int n;
    static void ok(boolean x){if(!x)throw new AssertionError("check "+(n+1));n++;}
    public static void main(String[] args){
        BackupTicket.Registry r=new BackupTicket.Registry();
        BackupTicket t=r.issue(7,"synthetic",BackupTicket.Operation.REHEARSE,10);
        ok(t.operation==BackupTicket.Operation.REHEARSE);
        ok(r.claim("wrong",11)==null);ok(r.claim(t.token,11)==t);ok(r.claim(t.token,12)==null);
        ok(t.sameActor(7,"synthetic","ADMIN"));ok(!t.sameActor(7,"synthetic","STOCK_MANAGER"));
        ok(!t.sameActor(7,"synthetic","CASHIER"));ok(!t.sameActor(8,"synthetic","ADMIN"));
        ok(!t.sameActor(7,"other","ADMIN"));ok(!t.valid(9));ok(t.valid(10+BackupTicket.MAX_AGE));
        ok(!t.valid(11+BackupTicket.MAX_AGE));
        BackupTicket u=r.issue(7,"synthetic",BackupTicket.Operation.REHEARSE,100);
        r.cancel(u.token);ok(r.claim(u.token,101)==null);
        BackupTicket.Flow flow=new BackupTicket.Flow();
        ok(flow.begin());ok(flow.select(true));ok(flow.submit());ok(flow.running());
        ok(flow.background());ok(!flow.running());ok(!flow.submit());
        System.out.println("Restore rehearsal ticket checks passed: "+n);
    }
}
