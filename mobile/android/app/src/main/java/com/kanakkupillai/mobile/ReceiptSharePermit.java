package com.kanakkupillai.mobile;
import java.security.MessageDigest;
import java.util.UUID;

/** A preview may be used once by the same active actor/role/receipt, within two minutes. */
final class ReceiptSharePermit {
    static final long TTL=120000;
    final long receipt,actor,issued;
    final String role,token;
    private final byte[] digest;
    private boolean used;
    ReceiptSharePermit(long receipt,long actor,String role,String text,long now){
        if(receipt<=0||actor<=0||now<0||now>Long.MAX_VALUE-TTL||
            !(Rules.ADMIN.equals(role)||Rules.CASHIER.equals(role)))throw Rules.denied();
        this.receipt=receipt;this.actor=actor;this.role=role;issued=now;
        token=UUID.randomUUID().toString();digest=ReceiptShareText.digest(text);
    }
    synchronized boolean discard(long id,long actorId,String currentRole,String key){
        if(used||receipt!=id||actor!=actorId||!role.equals(currentRole)||!token.equals(key))return false;
        used=true;return true;
    }
    synchronized void consume(long id,long actorId,String currentRole,String key,long now,String text){
        if(used)throw Rules.denied();used=true;
        if(receipt!=id||actor!=actorId||!role.equals(currentRole)||!token.equals(key)||now<issued||now-issued>TTL||
            !MessageDigest.isEqual(digest,ReceiptShareText.digest(text)))throw Rules.denied();
    }
}
