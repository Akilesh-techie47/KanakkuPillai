package com.kanakkupillai.mobile;

/** No Android dependencies: exact production monotonic lease state machine. */
final class SessionWindowTest {
    private static int checks;
    static void ok(boolean b){if(!b)throw new AssertionError("Lease check "+checks);checks++;}
    public static void main(String[] args){
        final long hour=3600000L, start=7*hour, deadline=start+12*hour;
        SessionWindow w=new SessionWindow();
        ok(!w.valid(0));ok(!w.usable(0));ok(!w.unlock(0));
        w.start(start);ok(w.usable(start));ok(w.remaining(start)==12*hour);
        // Crossing a hypothetical midnight is irrelevant: no civil clock input exists.
        ok(w.usable(start+4*hour));ok(w.remaining(start+4*hour)==8*hour);
        // Frequent use does not slide or refresh the absolute deadline.
        ok(w.usable(deadline-100));ok(w.remaining(deadline-100)==100);
        ok(!w.valid(deadline));ok(!w.usable(deadline+1));
        w.start(start);w.lock(start+hour);ok(w.valid(start+hour));ok(w.isLocked(start+hour));
        ok(!w.usable(start+hour));ok(w.remaining(start+hour)==11*hour);
        ok(w.unlock(start+2*hour));ok(w.usable(start+2*hour));ok(w.remaining(start+2*hour)==10*hour);
        // Unlocking repeatedly or trying to unlock an unlocked window cannot extend it.
        ok(!w.unlock(start+3*hour));w.lock(deadline-1);ok(!w.unlock(deadline));ok(!w.valid(deadline));
        w.start(start);ok(w.valid(start+100));ok(!w.valid(start+99));ok(!w.valid(start+101));
        w.start(start);ok(w.usable(start));w.clear();ok(!w.unlock(start));ok(!w.usable(start));
        // Attempts share a process-local monotonic lockout even if the civil clock changes.
        w.start(start);w.lock(start+1);
        for(int i=0;i<5;i++){ok(w.canAttemptUnlock(start+2+i));w.failedUnlock(start+2+i);}
        ok(!w.canAttemptUnlock(start+7));ok(!w.unlock(start+100));
        ok(w.canAttemptUnlock(start+30006));ok(w.unlock(start+30006));
        ok(w.remaining(start+30006)==12*hour-30006);
        // Process death/reboot reconstructs no lease. Explicit sign out clears it.
        ok(!new SessionWindow().valid(deadline));w.start(-1);ok(!w.valid(0));
        w.start(Long.MAX_VALUE-2);ok(w.valid(Long.MAX_VALUE));ok(!w.valid(Long.MIN_VALUE));
        System.out.println("Session absolute-window checks passed: "+checks);
    }
}
