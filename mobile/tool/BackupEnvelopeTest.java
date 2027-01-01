package com.kanakkupillai.mobile;
import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;
import java.security.GeneralSecurityException;
import java.util.Arrays;
final class BackupEnvelopeTest {
    interface Attempt{void run()throws Exception;}
    private static int checks;
    static void check(boolean x){if(!x)throw new AssertionError();checks++;}
    static void reject(Attempt a)throws Exception{try{a.run();throw new AssertionError("Accepted invalid backup");}catch(GeneralSecurityException expected){checks++;}}
    public static void main(String[] args)throws Exception{
        char[] pass="Synthetic backup phrase test 2026".toCharArray();
        byte[] payload="synthetic inventory only, 15 units, INR720.00".getBytes(StandardCharsets.UTF_8);
        byte[] one=BackupEnvelope.seal(pass,payload),two=BackupEnvelope.seal(pass,payload);
        check(Arrays.equals(payload,BackupEnvelope.open(pass,one)));
        check(Arrays.equals(payload,BackupEnvelope.open(pass,two)));
        check(!Arrays.equals(one,two));
        check(!Arrays.equals(Arrays.copyOfRange(one,20,36),Arrays.copyOfRange(two,20,36)));
        check(!Arrays.equals(Arrays.copyOfRange(one,36,48),Arrays.copyOfRange(two,36,48)));
        check(one.length==BackupEnvelope.HEADER+BackupEnvelope.TAG+payload.length);
        check(!new String(one,StandardCharsets.ISO_8859_1).contains("synthetic inventory"));
        reject(()->BackupEnvelope.open("Different synthetic password".toCharArray(),one));
        reject(()->BackupEnvelope.seal("short".toCharArray(),payload));
        reject(()->BackupEnvelope.seal("AAAAAAAAAAAAAAAAAAAAAAAA".toCharArray(),payload));
        reject(()->BackupEnvelope.seal(" leading whitespace password".toCharArray(),payload));
        reject(()->BackupEnvelope.seal("Invalid nonascii character \u0BA4 password".toCharArray(),payload));
        reject(()->BackupEnvelope.seal(pass,new byte[0]));
        reject(()->BackupEnvelope.seal(pass,new byte[BackupEnvelope.MAX_PAYLOAD+1]));
        reject(()->BackupEnvelope.open(pass,Arrays.copyOf(one,one.length-1)));
        reject(()->BackupEnvelope.open(pass,Arrays.copyOf(one,one.length+1)));
        for(int offset:new int[]{0,8,12,16,20,36,BackupEnvelope.HEADER,one.length-1}){
            byte[] b=one.clone();b[offset]^=1;reject(()->BackupEnvelope.open(pass,b));
        }
        byte[] v=one.clone();ByteBuffer.wrap(v).putInt(8,5);reject(()->BackupEnvelope.open(pass,v));
        byte[] k=one.clone();ByteBuffer.wrap(k).putInt(12,Integer.MAX_VALUE);reject(()->BackupEnvelope.open(pass,k));
        byte[] size=one.clone();ByteBuffer.wrap(size).putInt(16,-1);reject(()->BackupEnvelope.open(pass,size));
        Arrays.fill(pass,'\0');Arrays.fill(payload,(byte)0);
        System.out.println("Backup envelope tests passed: "+checks);
    }
}
