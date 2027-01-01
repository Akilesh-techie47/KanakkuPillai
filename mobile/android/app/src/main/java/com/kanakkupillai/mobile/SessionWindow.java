package com.kanakkupillai.mobile;

/** Process-local absolute session window. Never persist credentials or wall-clock state. */
final class SessionWindow {
    static final long LIMIT_MS=12L*60*60*1000;
    private long started=-1,last=-1;
    private boolean locked;
    private int failedUnlocks;
    private long unlockBlockedAt=-1;
    void start(long now){clear();if(now>=0){started=now;last=now;}}
    void clear(){started=-1;last=-1;locked=false;failedUnlocks=0;unlockBlockedAt=-1;}
    boolean valid(long now){
        // elapsedRealtime includes sleep; rollback/overflow is fail closed.
        if(started<0||now<last||now<started||now-started>=LIMIT_MS){clear();return false;}
        last=now;return true;
    }
    boolean usable(long now){return valid(now)&&!locked;}
    boolean isLocked(long now){return valid(now)&&locked;}
    void lock(long now){if(valid(now))locked=true;}
    boolean canAttemptUnlock(long now){
        if(!valid(now)||!locked)return false;
        if(unlockBlockedAt>=0){
            if(now-unlockBlockedAt<30000)return false;
            unlockBlockedAt=-1;failedUnlocks=0;
        }
        return true;
    }
    void failedUnlock(long now){if(canAttemptUnlock(now)&&++failedUnlocks>=5)unlockBlockedAt=now;}
    boolean unlock(long now){
        if(!canAttemptUnlock(now))return false;
        locked=false;failedUnlocks=0;unlockBlockedAt=-1;return true;
    }
    long remaining(long now){return valid(now)?LIMIT_MS-(now-started):0;}
}
