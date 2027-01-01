package com.kanakkupillai.mobile;

import java.nio.ByteBuffer;
import java.security.GeneralSecurityException;
import java.security.SecureRandom;
import java.util.Arrays;
import javax.crypto.Cipher;
import javax.crypto.SecretKeyFactory;
import javax.crypto.spec.GCMParameterSpec;
import javax.crypto.spec.PBEKeySpec;
import javax.crypto.spec.SecretKeySpec;

/** Versioned authenticated container. Internal only; not a public export API. */
final class BackupEnvelope {
    private static final byte[] MAGIC={'K','P','M','B','A','K','0','1'};
    static final int SCHEMA=4, MAX_PAYLOAD=8*1024*1024;
    static final int ITERATIONS=600000, HEADER=8+4*3+16+12, TAG=16;
    private static final SecureRandom RANDOM=new SecureRandom();
    private BackupEnvelope(){}
    private static GeneralSecurityException invalid(){return new GeneralSecurityException("Backup verification failed.");}
    static void validatePass(char[] pass) throws GeneralSecurityException {
        if(pass==null||pass.length<20||pass.length>128)throw invalid();
        boolean different=false;
        for(char c:pass){if(c<32||c>126)throw invalid();if(c!=pass[0])different=true;}
        if(!different||pass[0]==' '||pass[pass.length-1]==' ')throw invalid();
    }
    private static byte[] key(char[] pass,byte[] salt)throws GeneralSecurityException{
        PBEKeySpec spec=new PBEKeySpec(pass,salt,ITERATIONS,256);
        try{return SecretKeyFactory.getInstance("PBKDF2WithHmacSHA256").generateSecret(spec).getEncoded();}
        finally{spec.clearPassword();}
    }
    static byte[] seal(char[] pass,byte[] payload)throws GeneralSecurityException{
        validatePass(pass);
        if(payload==null||payload.length<1||payload.length>MAX_PAYLOAD)throw invalid();
        byte[] salt=new byte[16],nonce=new byte[12];RANDOM.nextBytes(salt);RANDOM.nextBytes(nonce);
        byte[] header=ByteBuffer.allocate(HEADER).put(MAGIC).putInt(SCHEMA).putInt(ITERATIONS)
            .putInt(payload.length).put(salt).put(nonce).array();
        byte[] k=key(pass,salt);
        try{
            Cipher c=Cipher.getInstance("AES/GCM/NoPadding");
            c.init(Cipher.ENCRYPT_MODE,new SecretKeySpec(k,"AES"),new GCMParameterSpec(128,nonce));
            c.updateAAD(header);
            byte[] ciphertext=c.doFinal(payload);
            return ByteBuffer.allocate(HEADER+ciphertext.length).put(header).put(ciphertext).array();
        }finally{Arrays.fill(k,(byte)0);}
    }
    static byte[] open(char[] pass,byte[] blob)throws GeneralSecurityException{
        validatePass(pass);
        if(blob==null||blob.length<HEADER+TAG+1||blob.length>HEADER+TAG+MAX_PAYLOAD)throw invalid();
        ByteBuffer b=ByteBuffer.wrap(blob);
        byte[] magic=new byte[8];b.get(magic);
        int schema=b.getInt(),iterations=b.getInt(),size=b.getInt();
        if(!Arrays.equals(magic,MAGIC)||schema!=SCHEMA||iterations!=ITERATIONS||
            size<1||size>MAX_PAYLOAD||blob.length!=HEADER+TAG+size)throw invalid();
        byte[] salt=new byte[16],nonce=new byte[12];b.get(salt);b.get(nonce);
        byte[] k=key(pass,salt);
        try{
            Cipher c=Cipher.getInstance("AES/GCM/NoPadding");
            c.init(Cipher.DECRYPT_MODE,new SecretKeySpec(k,"AES"),new GCMParameterSpec(128,nonce));
            c.updateAAD(blob,0,HEADER);
            return c.doFinal(blob,HEADER,size+TAG);
        }catch(GeneralSecurityException e){throw invalid();}
        finally{Arrays.fill(k,(byte)0);}
    }
}
