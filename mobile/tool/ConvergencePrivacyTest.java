package com.kanakkupillai.mobile;
import java.io.*;
import java.util.concurrent.*;
import java.util.concurrent.atomic.*;

final class ConvergencePrivacyTest {
    static int count;
    static void ok(boolean x){if(!x)throw new AssertionError();count++;}
    static void await(CountDownLatch l)throws IOException{
        try{if(!l.await(5,TimeUnit.SECONDS))throw new IOException("Test timeout");}
        catch(InterruptedException ex){Thread.currentThread().interrupt();throw new IOException("Interrupted");}
    }
    static BackupTicket.Flow running(){
        BackupTicket.Flow f=new BackupTicket.Flow();ok(f.begin());ok(!f.background());ok(f.select(true));ok(f.submit());return f;
    }
    static void blockedWrite()throws Exception{
        BackupTicket.Flow f=running();
        CountDownLatch entered=new CountDownLatch(1),release=new CountDownLatch(1);
        AtomicInteger chunks=new AtomicInteger(),flushes=new AtomicInteger();
        AtomicBoolean closed=new AtomicBoolean(),failure=new AtomicBoolean(),success=new AtomicBoolean();
        OutputStream sink=new OutputStream(){
            public void write(int b)throws IOException{throw new IOException("wrong overload");}
            public void write(byte[] b,int off,int len)throws IOException{chunks.incrementAndGet();entered.countDown();await(release);}
            public void flush(){flushes.incrementAndGet();}
            public void close(){closed.set(true);}
        };
        Thread worker=new Thread(()->{try{BackupTransfer.write(sink,new byte[20000],()->{if(!f.running())throw new IOException("Cancelled");});success.set(true);}catch(IOException e){failure.set(true);}});
        worker.start();try{await(entered);ok(f.background());}finally{release.countDown();worker.join(6000);}
        ok(!worker.isAlive());ok(failure.get());ok(!success.get());ok(chunks.get()==1);ok(flushes.get()==0);ok(closed.get());
    }
    static void blockedRead()throws Exception{
        BackupTicket.Flow f=running();
        CountDownLatch entered=new CountDownLatch(1),release=new CountDownLatch(1);
        AtomicInteger chunks=new AtomicInteger();
        AtomicBoolean closed=new AtomicBoolean(),failure=new AtomicBoolean(),success=new AtomicBoolean();
        InputStream source=new InputStream(){
            public int read()throws IOException{throw new IOException("wrong overload");}
            public int read(byte[] b)throws IOException{chunks.incrementAndGet();entered.countDown();await(release);b[0]=1;return 1;}
            public void close(){closed.set(true);}
        };
        Thread worker=new Thread(()->{try{BackupTransfer.read(source,()->{if(!f.running())throw new IOException("Cancelled");});success.set(true);}catch(IOException e){failure.set(true);}});
        worker.start();try{await(entered);ok(f.background());}finally{release.countDown();worker.join(6000);}
        ok(!worker.isAlive());ok(failure.get());ok(!success.get());ok(chunks.get()==1);ok(closed.get());
    }
    static void exactDiscard(){
        ReceiptSharePermit p=new ReceiptSharePermit(1,4,Rules.CASHIER,"synthetic",100);
        ok(!p.discard(2,4,Rules.CASHIER,p.token));
        ok(!p.discard(1,5,Rules.CASHIER,p.token));
        ok(!p.discard(1,4,Rules.ADMIN,p.token));
        ok(!p.discard(1,4,Rules.CASHIER,"wrong token"));
        // Wrong actor/token did not invalidate the valid same-session request.
        p.consume(1,4,Rules.CASHIER,p.token,101,"synthetic");ok(true);
        ReceiptSharePermit cancelled=new ReceiptSharePermit(1,4,Rules.CASHIER,"synthetic",100);
        ok(cancelled.discard(1,4,Rules.CASHIER,cancelled.token));
        ok(!cancelled.discard(1,4,Rules.CASHIER,cancelled.token));
        try{cancelled.consume(1,4,Rules.CASHIER,cancelled.token,101,"synthetic");throw new AssertionError();}
        catch(Rules.Invalid expected){ok(true);}
    }
    public static void main(String[] args)throws Exception{
        blockedWrite();blockedRead();exactDiscard();
        System.out.println("Convergence privacy checks passed: "+count);
    }
}
