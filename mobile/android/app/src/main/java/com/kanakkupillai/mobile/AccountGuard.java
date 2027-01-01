package com.kanakkupillai.mobile;

import android.database.Cursor;
import android.database.sqlite.SQLiteDatabase;
import java.util.Map;
import java.util.Base64;
import static com.kanakkupillai.mobile.ShopStore.*;

/** Device-local account proofs. Never serialize this table in portable business backups. */
final class AccountGuard {
    private AccountGuard(){}
    static final long YEAR_MS=365L*86400000;
    static void migrate(SQLiteDatabase d){
        if(!d.inTransaction())throw new IllegalStateException("Migration transaction required.");
        d.execSQL("CREATE TABLE account_guard(actor INTEGER PRIMARY KEY REFERENCES users(id),epoch INTEGER NOT NULL DEFAULT 1 CHECK(epoch>0),proof BLOB,proof_salt BLOB,issued INTEGER,expires INTEGER,CHECK((proof IS NULL AND proof_salt IS NULL AND issued IS NULL AND expires IS NULL) OR (proof IS NOT NULL AND proof_salt IS NOT NULL AND issued IS NOT NULL AND expires IS NOT NULL AND length(proof)=32 AND length(proof_salt)=16 AND expires>issued)))");
        d.execSQL("INSERT INTO account_guard(actor) SELECT id FROM users");
        d.execSQL("CREATE TRIGGER guard_new AFTER INSERT ON users BEGIN INSERT INTO account_guard(actor) VALUES(NEW.id); END");
        d.execSQL("CREATE TRIGGER guard_change AFTER UPDATE OF hash,salt,iterations,active,username,role ON users BEGIN UPDATE account_guard SET epoch=epoch+1,proof=NULL,proof_salt=NULL,issued=NULL,expires=NULL WHERE actor=NEW.id; SELECT CASE WHEN changes()<>1 THEN RAISE(ABORT,'Missing account state') END; END");
        d.execSQL("CREATE TABLE recovery_throttle(id INTEGER PRIMARY KEY CHECK(id=1),failures INTEGER NOT NULL DEFAULT 0,locked_until INTEGER NOT NULL DEFAULT 0)");
        d.execSQL("INSERT INTO recovery_throttle(id) VALUES(1)");
    }

    private static void throttle(SQLiteDatabase d,String table,boolean ok,long time){
        long locked=count(d,"SELECT locked_until FROM "+table+" WHERE id=1");
        if(locked>time)throw new Rules.Invalid("locked","Please wait before trying again.");
        long failures=ok?0:1+(locked>0?0:count(d,"SELECT failures FROM "+table+" WHERE id=1"));
        if(d.update(table,values("failures",failures,"locked_until",failures>=5?time+30000L:0L),"id=1",null)!=1)
            throw Rules.denied();
    }
    private static void reset(SQLiteDatabase d,long id,long epoch,String pass){
        byte[] salt=Rules.salt();
        if(d.update("users",values("hash",Rules.hash(pass,salt,Rules.ITERATIONS),"salt",salt,"iterations",Rules.ITERATIONS),
                "id=? AND active=1",args(id))!=1)throw Rules.denied();
        // Trigger must invalidate both the credential version and any outstanding proof.
        if(count(d,"SELECT COUNT(*) FROM account_guard WHERE actor=? AND epoch=? AND proof IS NULL",
                args(id,epoch+1))!=1)throw Rules.denied();
    }

    /** Owner session + fresh password. Writes and throttling use the login write lock. */
    static String manage(ShopStore store,SQLiteDatabase d,Map<?,?> a,boolean issue){
        if(!Boolean.TRUE.equals(a.get("confirmed")))throw Rules.denied();
        String password=Rules.password(a.get("password"));
        String next=issue?null:Rules.password(a.get("newPassword"));
        long target=issue?0:Rules.integer(a.get("id"),1,Long.MAX_VALUE,"Employee");
        boolean ok;
        String result=null;
        d.beginTransaction();
        try{
            long actor=store.requireOwner(d);
            long time=now();
            if(count(d,"SELECT locked_until FROM throttle WHERE id=1")>time)throw Rules.denied();
            try(Cursor c=d.rawQuery("SELECT salt,hash,iterations FROM users WHERE id=? AND role='ADMIN' AND active=1",args(actor))){
                if(!c.moveToFirst())throw Rules.denied();
                ok=Rules.verify(password,c.getBlob(0),c.getBlob(1),c.getInt(2));
            }
            throttle(d,"throttle",ok,time);
            if(ok && issue){
                byte[] salt=Rules.salt();
                result=Base64.getUrlEncoder().withoutPadding().encodeToString(Rules.salt());
                if(d.update("account_guard",values("proof",Rules.hash(result,salt,Rules.ITERATIONS),
                        "proof_salt",salt,"issued",time,"expires",time+YEAR_MS),"actor=?",args(actor))!=1)
                    throw Rules.denied();
                audit(d,actor,"RECOVERY_ROTATED",actor);
            }else if(ok){
                if(target==actor)throw Rules.denied();
                long epoch=count(d,"SELECT g.epoch FROM users u JOIN account_guard g ON g.actor=u.id WHERE u.id=? AND u.active=1 AND u.role IN ('CASHIER','STOCK_MANAGER')",args(target));
                reset(d,target,epoch,next);
                audit(d,actor,"STAFF_PASSWORD_RESET",target);
            }
            d.setTransactionSuccessful();
        }finally{d.endTransaction();}
        if(!ok)throw Rules.denied();
        return result;
    }

    /** Generic failure, even for unconfigured accounts. Successful reset never signs in. */
    static void redeem(SQLiteDatabase d,Map<?,?> a){
        if(!Boolean.TRUE.equals(a.get("confirmed")))throw Rules.denied();
        String user=Rules.username(a.get("username")),next=Rules.password(a.get("newPassword"));
        String code=Rules.text(a.get("code"),1,64,"Recovery code");
        boolean ok=false;
        d.beginTransaction();
        try{
            long time=now(),actor=0,epoch=0;
            if(count(d,"SELECT locked_until FROM recovery_throttle WHERE id=1")>time)
                throw new Rules.Invalid("locked","Please wait before trying again.");
            try(Cursor c=d.rawQuery("SELECT g.actor,g.epoch,g.proof_salt,g.proof FROM users u JOIN account_guard g ON g.actor=u.id WHERE u.username=? AND u.active=1 AND u.role='ADMIN' AND g.issued<=? AND g.expires>? AND g.proof IS NOT NULL",args(user,time,time))){
                if(c.moveToFirst()){
                    actor=c.getLong(0);epoch=c.getLong(1);
                    ok=Rules.verify(code,c.getBlob(2),c.getBlob(3),Rules.ITERATIONS);
                }else Rules.hash(code,new byte[16],Rules.ITERATIONS);
            }
            throttle(d,"recovery_throttle",ok,time);
            if(ok){
                reset(d,actor,epoch,next);
                audit(d,actor,"OWNER_RECOVERED",actor);
            }
            d.setTransactionSuccessful();
        }finally{d.endTransaction();}
        if(!ok)throw new Rules.Invalid("auth","Recovery unavailable or code invalid.");
    }
}
