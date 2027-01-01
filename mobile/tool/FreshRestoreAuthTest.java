package com.kanakkupillai.mobile;
import java.util.Arrays;
final class FreshRestoreAuthTest {
    static int n;
    static void ok(boolean v){if(!v)throw new AssertionError("check "+(n+1));n++;}
    public static void main(String[] args){
        BackupTicket.Registry r=new BackupTicket.Registry();
        BackupTicket t=r.issueNew(10);
        ok(t.operation==BackupTicket.Operation.RESTORE_NEW);ok(t.actorId==0);
        ok(!t.sameActor(0,"","ADMIN"));ok(!t.sameActor(1,"owner","ADMIN"));
        ok(r.claim(t.token,11)==t);ok(r.claim(t.token,12)==null);ok(!t.valid(9));ok(!t.valid(11+BackupTicket.MAX_AGE));
        try{r.issue(1,"owner",BackupTicket.Operation.RESTORE_NEW,20);throw new AssertionError();}catch(IllegalArgumentException expected){n++;}
        byte[] salt=Rules.salt(),hash=Rules.hash("Synthetic backed-up admin password 2027",salt,Rules.ITERATIONS);
        ok(Rules.verify("Synthetic backed-up admin password 2027",salt,hash,Rules.ITERATIONS));
        ok(!Rules.verify("Synthetic wrong owner password",salt,hash,Rules.ITERATIONS));
        Arrays.fill(salt,(byte)0);Arrays.fill(hash,(byte)0);
        System.out.println("Fresh installation restore ticket/actual owner password checks passed: "+n);
    }
}
