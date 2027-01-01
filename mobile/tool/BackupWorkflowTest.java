package com.kanakkupillai.mobile;
import java.io.*;
import java.util.Arrays;
final class BackupWorkflowTest {
    interface Action{void run()throws Exception;}
    static int count;
    static void ok(boolean x){if(!x)throw new AssertionError();count++;}
    static void reject(Action a)throws Exception{try{a.run();throw new AssertionError("Unexpected success");}catch(IOException expected){count++;}}
    static final BackupTransfer.Guard ACTIVE=()->{};
    public static void main(String[] args)throws Exception{
        BackupTicket.Registry registry=new BackupTicket.Registry();
        BackupTicket a=registry.issue(7,"synthetic",BackupTicket.Operation.EXPORT,100);
        ok(registry.claim("wrong",101)==null);
        ok(registry.claim(a.token,102)==a);
        ok(registry.claim(a.token,103)==null);
        ok(a.sameActor(7,"synthetic","ADMIN"));
        ok(!a.sameActor(8,"synthetic","ADMIN"));
        ok(!a.sameActor(7,"other","ADMIN"));
        ok(!a.sameActor(7,"synthetic","STOCK_MANAGER"));
        ok(!a.sameActor(7,"synthetic","CASHIER"));
        ok(!a.valid(99));
        ok(!a.valid(100+BackupTicket.MAX_AGE+1));
        BackupTicket expired=registry.issue(7,"synthetic",BackupTicket.Operation.VERIFY,200);
        ok(registry.claim(expired.token,200+BackupTicket.MAX_AGE+1)==null);
        ok(registry.claim(expired.token,201)==null);
        BackupTicket first=registry.issue(7,"synthetic",BackupTicket.Operation.EXPORT,300);
        BackupTicket next=registry.issue(7,"synthetic",BackupTicket.Operation.VERIFY,301);
        ok(registry.claim(first.token,302)==null);
        registry.cancel(next.token);ok(registry.claim(next.token,302)==null);
        BackupTicket.Flow f=new BackupTicket.Flow();
        ok(!f.submit());ok(f.begin());ok(!f.begin());ok(!f.background());
        ok(f.select(true));ok(!f.select(true));ok(f.submit());ok(!f.submit());ok(f.running());
        ok(f.background());ok(!f.running());ok(!f.begin());
        BackupTicket.Flow cancelled=new BackupTicket.Flow();ok(cancelled.begin());ok(!cancelled.select(false));ok(!cancelled.submit());
        byte[] data=BackupEnvelope.seal("Synthetic backup phrase 2026".toCharArray(),new byte[12000]);
        ByteArrayOutputStream out=new ByteArrayOutputStream();
        BackupTransfer.write(out,data,ACTIVE);
        byte[] back=BackupTransfer.read(new ByteArrayInputStream(out.toByteArray()),ACTIVE);
        BackupTransfer.verifyReadback(data,back);ok(Arrays.equals(data,back));
        reject(()->BackupTransfer.verifyReadback(data,Arrays.copyOf(back,back.length-1)));
        reject(()->BackupTransfer.read(null,ACTIVE));
        reject(()->BackupTransfer.write(null,data,ACTIVE));
        reject(()->BackupTransfer.write(new ByteArrayOutputStream(),new byte[1],ACTIVE));
        reject(()->BackupTransfer.read(new InputStream(){int remaining=BackupTransfer.MAX_FILE+1;public int read(){return -1;}public int read(byte[] b){if(remaining<=0)return -1;int n=Math.min(b.length,remaining);remaining-=n;return n;}},ACTIVE));
        reject(()->BackupTransfer.read(new InputStream(){public int read(){return -1;}public int read(byte[] b){return 0;}},ACTIVE));
        reject(()->BackupTransfer.write(new OutputStream(){public void write(int b)throws IOException{throw new IOException("fake provider failure");}},data,ACTIVE));
        reject(()->BackupTransfer.write(new ByteArrayOutputStream(){public void close()throws IOException{throw new IOException("fake close failure");}},data,ACTIVE));
        final int[] checks={0};
        reject(()->BackupTransfer.write(new ByteArrayOutputStream(),data,()->{if(++checks[0]>1)throw new IOException("cancel");}));
        reject(()->BackupTransfer.read(new ByteArrayInputStream(data),()->{throw new IOException("cancel");}));
        System.out.println("Backup workflow policy and fake stream checks: "+count);
    }
}
