package com.kanakkupillai.mobile;

import android.content.ContentValues;
import android.database.Cursor;
import android.database.sqlite.SQLiteDatabase;
import java.io.*;
import java.security.MessageDigest;
import java.util.Arrays;

/** Bounded schema-v4 logical rows. Does not copy WAL files, execute imported SQL or replace live data. */
final class BackupRows {
    static final String[] TABLES={"shop","users","throttle","products","suppliers","purchases",
        "purchase_cash_journal","sales","sale_items","sale_financials","sale_line_financials",
        "sale_cash_journal","sale_returns","return_cash_journal","movements","audit",
        "valuation_pool","valuation_events","flow_valuation"};
    static final int MAX_ROWS=20000, MAX_MOVEMENTS=2000, MAX_PRODUCTS=500;
    private BackupRows(){}
    private static IOException invalid(){return new IOException("Snapshot validation failed.");}
    /** Avoid allocating an unbounded serialization buffer before the size check. */
    static final class Bounded extends ByteArrayOutputStream {
        private void room(int n){if(n<0||n>BackupEnvelope.MAX_PAYLOAD-count)throw new IllegalArgumentException("Snapshot is too large.");}
        @Override public synchronized void write(int b){room(1);super.write(b);}
        @Override public synchronized void write(byte[] b,int off,int len){room(len);super.write(b,off,len);}
        void wipe(){Arrays.fill(buf,(byte)0);reset();}
    }
    static byte[] schema(SQLiteDatabase d)throws IOException{
        return schema(d,BackupEnvelope.SCHEMA);
    }
    private static byte[] schema(SQLiteDatabase d,int required)throws IOException{
        if(d.getVersion()!=required)throw invalid();
        Bounded buffer=new Bounded();
        try{
            DataOutputStream out=new DataOutputStream(buffer);
            try(Cursor c=d.rawQuery("SELECT type,name,tbl_name,sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' AND name<>'android_metadata' ORDER BY type,name",null)){
                while(c.moveToNext())for(int i=0;i<4;i++){if(c.isNull(i))throw invalid();out.writeUTF(c.getString(i));}
            }
            try{return MessageDigest.getInstance("SHA-256").digest(buffer.toByteArray());}
            catch(java.security.GeneralSecurityException e){throw invalid();}
        }finally{buffer.wipe();}
    }
    static void verifySchema(SQLiteDatabase d,SQLiteDatabase known)throws IOException{
        if(!MessageDigest.isEqual(schema(d,5),schema(known,5)))throw invalid();
    }
    static void verify(SQLiteDatabase d)throws IOException{
        try(Cursor c=d.rawQuery("PRAGMA integrity_check",null)){
            if(!c.moveToFirst()||!"ok".equals(c.getString(0))||c.moveToNext())throw invalid();
        }
        try(Cursor c=d.rawQuery("PRAGMA foreign_key_check",null)){if(c.moveToFirst())throw invalid();}
        // Strict prototype bounds before correlated checks; future large-shop streaming backup is separate.
        long all=0;
        for(String table:TABLES){
            long n=ShopStore.count(d,"SELECT COUNT(*) FROM "+table);
            if(n<0||n>MAX_ROWS-all)throw invalid();all+=n;
        }
        if(ShopStore.count(d,"SELECT COUNT(*) FROM movements")>MAX_MOVEMENTS||
            ShopStore.count(d,"SELECT COUNT(*) FROM products")>MAX_PRODUCTS)throw invalid();
        // Financial snapshots must not silently lose their linked journals, lines or movements.
        String[] checks={
            "SELECT COUNT(*) FROM shop", // singleton
            "SELECT COUNT(*) FROM throttle", // singleton
            "SELECT COUNT(*) FROM users WHERE role='ADMIN' AND active=1"
        };
        if(ShopStore.count(d,checks[0])!=1||ShopStore.count(d,checks[1])!=1||ShopStore.count(d,checks[2])!=1)throw invalid();
        String[] bad={
            "SELECT COUNT(*) FROM users WHERE length(salt)<>16 OR length(hash)<>32",
            "SELECT COUNT(*) FROM purchases p LEFT JOIN purchase_cash_journal j ON j.purchase_id=p.id LEFT JOIN movements m ON m.purchase_id=p.id WHERE j.purchase_id IS NULL OR m.id IS NULL OR j.debit_inventory_paise<>p.total_paise OR j.credit_cash_paise<>p.total_paise",
            "SELECT COUNT(*) FROM sale_financials f LEFT JOIN sales s ON s.id=f.sale_id LEFT JOIN sale_cash_journal j ON j.sale_id=f.sale_id WHERE j.sale_id IS NULL OR f.total_paise<>s.total_paise OR j.cash_debit_paise<>f.total_paise OR j.revenue_credit_paise<>f.taxable_paise OR j.tax_credit_paise<>f.tax_paise OR f.total_paise<>COALESCE((SELECT SUM(l.total_paise) FROM sale_line_financials l WHERE l.sale_id=f.sale_id),-1) OR f.taxable_paise<>COALESCE((SELECT SUM(l.taxable_paise) FROM sale_line_financials l WHERE l.sale_id=f.sale_id),-1) OR f.tax_paise<>COALESCE((SELECT SUM(l.tax_paise) FROM sale_line_financials l WHERE l.sale_id=f.sale_id),-1) OR f.gross_paise<>COALESCE((SELECT SUM(l.gross_paise) FROM sale_line_financials l WHERE l.sale_id=f.sale_id),-1) OR f.discount_paise<>COALESCE((SELECT SUM(l.discount_paise) FROM sale_line_financials l WHERE l.sale_id=f.sale_id),-1)",
            "SELECT COUNT(*) FROM sale_items i JOIN sale_financials f ON f.sale_id=i.sale LEFT JOIN sale_line_financials l ON l.sale_id=i.sale AND l.product_id=i.product LEFT JOIN movements m ON m.sale_ref=i.sale AND m.product=i.product WHERE l.sale_id IS NULL OR m.id IS NULL OR l.qty<>i.qty OR l.unit_paise<>i.unit_paise",
            "SELECT COUNT(*) FROM sale_returns r LEFT JOIN return_cash_journal j ON j.return_id=r.id LEFT JOIN movements m ON m.return_ref=r.id WHERE j.return_id IS NULL OR m.id IS NULL OR j.cash_credit_paise<>r.total_paise OR j.revenue_debit_paise<>r.taxable_paise OR j.tax_debit_paise<>r.tax_paise",
            "SELECT COUNT(*) FROM products p WHERE p.quantity<>COALESCE((SELECT SUM(m.delta) FROM movements m WHERE m.product=p.id),0)",
            "SELECT COUNT(*) FROM movements m WHERE m.delta<>m.after_qty-m.before_qty OR m.before_qty<>COALESCE((SELECT prior.after_qty FROM movements prior WHERE prior.product=m.product AND prior.id<m.id ORDER BY prior.id DESC LIMIT 1),0)",
            "SELECT COUNT(*) FROM valuation_pool v JOIN products p ON p.id=v.product_id WHERE v.quantity<>p.quantity"
        };
        for(String sql:bad)if(ShopStore.count(d,sql)!=0)throw invalid();
        try(Cursor c=d.rawQuery("SELECT id,quantity FROM products ORDER BY id",null)){
            while(c.moveToNext())ValuationV4.checkPool(d,c.getLong(0),c.getLong(1));
        }
    }
    static byte[] capture(SQLiteDatabase d,SQLiteDatabase portable)throws IOException{
        if(d.getVersion()!=5||!":memory:".equals(portable.getPath()))throw invalid();
        return captureRows(d,schema(portable));
    }
    /** Internal round-trip only: restoreRows validates the owned schema-v4 stage. */
    private static byte[] capture(SQLiteDatabase stage)throws IOException{
        return captureRows(stage,schema(stage));
    }
    private static byte[] captureRows(SQLiteDatabase d,byte[] fingerprint)throws IOException{
        if(!d.inTransaction())throw invalid();
        Bounded buffer=new Bounded();
        try{
            DataOutputStream out=new DataOutputStream(buffer);
            out.write(fingerprint);
            out.writeInt(TABLES.length);
            int total=0;
            for(String table:TABLES){
                out.writeUTF(table);
                try(Cursor c=d.rawQuery("SELECT * FROM "+table+" ORDER BY rowid",null)){
                    int n=c.getCount();if(n<0||n>MAX_ROWS-total)throw invalid();total+=n;
                    out.writeInt(c.getColumnCount());out.writeInt(n);
                    for(String col:c.getColumnNames())out.writeUTF(col);
                    while(c.moveToNext())for(int i=0;i<c.getColumnCount();i++){
                        switch(c.getType(i)){
                            case Cursor.FIELD_TYPE_NULL:out.writeByte(0);break;
                            case Cursor.FIELD_TYPE_INTEGER:out.writeByte(1);out.writeLong(c.getLong(i));break;
                            case Cursor.FIELD_TYPE_STRING:out.writeByte(2);out.writeUTF(c.getString(i));break;
                            case Cursor.FIELD_TYPE_BLOB:
                                byte[] cell=c.getBlob(i);
                                try{if(cell.length>65536)throw invalid();out.writeByte(3);out.writeInt(cell.length);out.write(cell);}
                                finally{Arrays.fill(cell,(byte)0);}break;
                            default:throw invalid();
                        }
                    }
                }
            }
            out.flush();return buffer.toByteArray();
        }finally{buffer.wipe();}
    }
    /** Caller exclusively owns the fresh, in-memory stage; never accepts live database. */
    static void restoreFresh(SQLiteDatabase stage,byte[] data)throws IOException{
        if(!":memory:".equals(stage.getPath()))throw invalid();
        restoreRows(stage,data,schema(stage));
    }
    /** Only the owned, freshly created private staging database is accepted. */
    static void restoreIsolated(RecoveryStage stage,byte[] data)throws IOException{
        if(stage==null)throw invalid();
        SQLiteDatabase d=stage.checkedDatabase();
        restoreRows(d,data,schema(d));
    }
    /** Re-read after the isolated stage's commit, checking exact authenticated rows again. */
    static void verifyCommitted(RecoveryStage stage,byte[] data)throws IOException{
        SQLiteDatabase d=stage.checkedDatabase();
        if(!d.inTransaction()||data==null||data.length>BackupEnvelope.MAX_PAYLOAD)throw invalid();
        verify(d);
        byte[] check=capture(d);
        try{if(!MessageDigest.isEqual(check,data))throw invalid();}
        finally{Arrays.fill(check,(byte)0);}
    }
    /** Fresh installation only. A canonical v5 reference and already verified v4 stage
     * are mandatory. Business rows are inserted in the caller's single live transaction.
     * A configured or partially populated installation can NEVER be replaced here. */
    static void requireEmptyV5(SQLiteDatabase live,SQLiteDatabase reference)throws IOException{
        if(!live.inTransaction()||live.getVersion()!=5||!":memory:".equals(reference.getPath()))throw invalid();
        verifySchema(live,reference);
        for(String table:TABLES){
            long count=ShopStore.count(live,"SELECT COUNT(*) FROM "+table);
            if("throttle".equals(table)?count!=1:count!=0)throw invalid();
        }
        if(ShopStore.count(live,"SELECT COUNT(*) FROM account_guard")!=0||
            ShopStore.count(live,"SELECT COUNT(*) FROM recovery_throttle")!=1)throw invalid();
    }
    static void restoreEmptyV5(SQLiteDatabase live,SQLiteDatabase reference,RecoveryStage stage,byte[] data)throws IOException{
        requireEmptyV5(live,reference);
        SQLiteDatabase verified=stage.checkedDatabase();
        if(!verified.inTransaction())throw invalid();
        verifyCommitted(stage,data);
        restoreRows(live,data,schema(verified));
        if(ShopStore.count(live,"SELECT COUNT(*) FROM account_guard")!=ShopStore.count(live,"SELECT COUNT(*) FROM users")||
            ShopStore.count(live,"SELECT COUNT(*) FROM account_guard WHERE epoch<>1 OR proof IS NOT NULL OR proof_salt IS NOT NULL OR issued IS NOT NULL OR expires IS NOT NULL")!=0)
            throw invalid();
    }
    private static void restoreRows(SQLiteDatabase stage,byte[] data,byte[] expectedFingerprint)throws IOException{
        if(!stage.inTransaction()||data==null||data.length>BackupEnvelope.MAX_PAYLOAD)throw invalid();
        try(DataInputStream in=new DataInputStream(new ByteArrayInputStream(data))){
            byte[] fingerprint=new byte[32];in.readFully(fingerprint);
            if(!MessageDigest.isEqual(fingerprint,expectedFingerprint)||in.readInt()!=TABLES.length)throw invalid();
            // Schema creates a singleton throttle row. No other existing rows allowed.
            for(String table:TABLES){
                long actual=ShopStore.count(stage,"SELECT COUNT(*) FROM "+table);
                if("throttle".equals(table)){if(actual!=1)throw invalid();stage.delete(table,null,null);}
                else if(actual!=0)throw invalid();
            }
            int total=0;
            for(String table:TABLES){
                if(!table.equals(in.readUTF()))throw invalid();
                String[] cols;
                try(Cursor c=stage.rawQuery("SELECT * FROM "+table+" LIMIT 0",null)){cols=c.getColumnNames();}
                int colCount=in.readInt(),n=in.readInt();
                if(colCount!=cols.length||n<0||n>MAX_ROWS-total)throw invalid();total+=n;
                for(String col:cols)if(!col.equals(in.readUTF()))throw invalid();
                for(int row=0;row<n;row++){
                    ContentValues v=new ContentValues();
                    byte[][] blobs=new byte[cols.length][];
                    try{
                        for(int i=0;i<cols.length;i++){
                            switch(in.readUnsignedByte()){
                                case 0:v.putNull(cols[i]);break;
                                case 1:v.put(cols[i],in.readLong());break;
                                case 2:v.put(cols[i],in.readUTF());break;
                                case 3:
                                    int size=in.readInt();if(size<0||size>65536||size>in.available())throw invalid();
                                    blobs[i]=new byte[size];in.readFully(blobs[i]);v.put(cols[i],blobs[i]);break;
                                default:throw invalid();
                            }
                        }
                        stage.insertOrThrow(table,null,v);
                    }finally{for(byte[] b:blobs)if(b!=null)Arrays.fill(b,(byte)0);v.clear();}
                }
                if(ShopStore.count(stage,"SELECT COUNT(*) FROM "+table)!=n)throw invalid();
            }
            if(in.read()!=-1)throw invalid();
            verify(stage);
            byte[] roundTrip=captureRows(stage,expectedFingerprint);
            try{if(!MessageDigest.isEqual(roundTrip,data))throw invalid();}
            finally{Arrays.fill(roundTrip,(byte)0);}
        }
    }
}
