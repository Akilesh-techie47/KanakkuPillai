package com.kanakkupillai.mobile;
import java.io.*;
import java.util.Arrays;

/** Synthetic test-only stdin/stdout transport; never reads a shop file or logs plaintext. */
final class RestoreRehearsalEnvelopeHarness {
    public static void main(String[] args)throws Exception {
        byte[] data=null,result=null;
        char[] pass=("wrong".equals(args[0])?"Synthetic incorrect backup phrase":"Synthetic restore rehearsal phrase 2027").toCharArray();
        try {
            data=System.in.readAllBytes();
            if("seal".equals(args[0])){
                byte[] sealed=BackupEnvelope.seal(pass,data);
                try{
                    ByteArrayOutputStream sink=new ByteArrayOutputStream();
                    BackupTransfer.write(sink,sealed,()->{});
                    result=BackupTransfer.read(new ByteArrayInputStream(sink.toByteArray()),()->{});
                    BackupTransfer.verifyReadback(sealed,result);
                }finally{Arrays.fill(sealed,(byte)0);}
            }else{
                byte[] checked=BackupTransfer.read(new ByteArrayInputStream(data),()->{});
                try{result=BackupEnvelope.open(pass,checked);}
                finally{Arrays.fill(checked,(byte)0);}
            }
            System.out.write(result);System.out.flush();
        }catch(Exception e){System.exit(3);}
        finally {
            Arrays.fill(pass,'\0');
            if(data!=null)Arrays.fill(data,(byte)0);
            if(result!=null)Arrays.fill(result,(byte)0);
        }
    }
}
