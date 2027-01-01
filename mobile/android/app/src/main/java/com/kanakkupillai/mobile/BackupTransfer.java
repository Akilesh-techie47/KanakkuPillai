package com.kanakkupillai.mobile;

import java.io.*;
import java.util.Arrays;
import java.security.MessageDigest;

/** Encrypted bytes only. Never accepts an arbitrary filesystem path. */
final class BackupTransfer {
    static final int MAX_FILE=BackupEnvelope.HEADER+BackupEnvelope.TAG+BackupEnvelope.MAX_PAYLOAD;
    interface Guard {void check() throws IOException;}
    private BackupTransfer(){}
    static byte[] read(InputStream source,Guard guard)throws IOException{
        if(source==null)throw new IOException("Input unavailable.");
        try(InputStream in=source){
            guard.check();
            ByteArrayOutputStream out=new ByteArrayOutputStream();
            byte[] chunk=new byte[8192];
            try{
                while(true){
                    guard.check();int n=in.read(chunk);
                    guard.check();if(n==-1)break;
                    if(n<=0||n>chunk.length||n>MAX_FILE-out.size())throw new IOException("Backup size invalid.");
                    out.write(chunk,0,n);
                }
                guard.check();return out.toByteArray();
            }finally{Arrays.fill(chunk,(byte)0);}
        }
    }
    static void write(OutputStream target,byte[] encrypted,Guard guard)throws IOException{
        if(target==null)throw new IOException("Output unavailable.");
        try(OutputStream out=target){
            guard.check();
            if(encrypted==null||encrypted.length<BackupEnvelope.HEADER+BackupEnvelope.TAG+1||encrypted.length>MAX_FILE)
                throw new IOException("Backup size invalid.");
            for(int offset=0;offset<encrypted.length;){
                guard.check();int n=Math.min(8192,encrypted.length-offset);
                out.write(encrypted,offset,n);guard.check();offset+=n;
            }
            guard.check();out.flush();guard.check();
        }
        guard.check();
    }
    static void verifyReadback(byte[] expected,byte[] actual)throws IOException{
        if(expected==null||actual==null||!MessageDigest.isEqual(expected,actual))throw new IOException("Readback mismatch.");
    }
}
