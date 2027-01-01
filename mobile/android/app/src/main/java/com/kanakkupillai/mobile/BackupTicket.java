package com.kanakkupillai.mobile;

import java.util.UUID;

/** In-process, one-shot authorizations; no URI or credential persisted. */
final class BackupTicket {
    static final long MAX_AGE=5*60*1000L;
    enum Operation { EXPORT, VERIFY, REHEARSE, RESTORE_NEW }
    final String token;
    final long actorId,expires;
    final String username;
    final Operation operation;
    private BackupTicket(long id,String username,Operation operation,long now){
        if(operation==null||username==null||now<0||now>Long.MAX_VALUE-MAX_AGE)throw new IllegalArgumentException();
        if(operation==Operation.RESTORE_NEW ? id!=0||!username.isEmpty() : id<=0||username.isEmpty())
            throw new IllegalArgumentException();
        this.token=UUID.randomUUID().toString();this.actorId=id;this.username=username;
        this.operation=operation;this.expires=now+MAX_AGE;
    }
    boolean valid(long now){return now>=0&&now<=expires&&now>=expires-MAX_AGE;}
    boolean sameActor(long id,String user,String role){return operation!=Operation.RESTORE_NEW&&actorId==id&&username.equals(user)&&"ADMIN".equals(role);}
    static final class Registry {
        private BackupTicket pending;
        synchronized BackupTicket issue(long id,String user,Operation op,long now){
            if(op==Operation.RESTORE_NEW)throw new IllegalArgumentException();
            pending=null;pending=new BackupTicket(id,user,op,now);return pending;
        }
        synchronized BackupTicket issueNew(long now){
            pending=null;pending=new BackupTicket(0,"",Operation.RESTORE_NEW,now);return pending;
        }
        synchronized BackupTicket claim(String token,long now){
            BackupTicket t=pending;
            if(t==null||!t.token.equals(token))return null;
            pending=null;
            return t.valid(now)?t:null;
        }
        synchronized void cancel(String token){if(pending!=null&&pending.token.equals(token))pending=null;}
    }
    /** State transitions are one-way, permitting one picker and one submission. */
    static final class Flow {
        enum State { INITIAL, PICKER, SELECTED, RUNNING, FINISHED }
        private volatile State state=State.INITIAL;
        synchronized boolean begin(){if(state!=State.INITIAL)return false;state=State.PICKER;return true;}
        synchronized boolean select(boolean valid){if(state!=State.PICKER)return false;state=valid?State.SELECTED:State.FINISHED;return valid;}
        synchronized boolean submit(){if(state!=State.SELECTED)return false;state=State.RUNNING;return true;}
        synchronized boolean background(){if(state==State.PICKER)return false;state=State.FINISHED;return true;}
        synchronized void finish(){state=State.FINISHED;}
        boolean running(){return state==State.RUNNING;}
        State state(){return state;}
    }
}
