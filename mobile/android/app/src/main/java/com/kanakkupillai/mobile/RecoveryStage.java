package com.kanakkupillai.mobile;

import android.database.sqlite.SQLiteDatabase;
import java.io.IOException;

/** Owns only a fresh in-memory SQLite stage. No plaintext database file, no live handle. */
final class RecoveryStage implements AutoCloseable {
    private SQLiteDatabase db;
    private RecoveryStage(SQLiteDatabase db){this.db=db;}
    static RecoveryStage create()throws IOException {
        SQLiteDatabase stage=SQLiteDatabase.create(null);
        try {
            if(!":memory:".equals(stage.getPath()))throw new IOException("Disposable database required.");
            stage.setForeignKeyConstraintsEnabled(true);
            stage.execSQL("PRAGMA temp_store=MEMORY");
            stage.beginTransaction();
            try {
                ShopStore.createPortableSchema(stage);
                stage.setVersion(BackupEnvelope.SCHEMA);
                stage.setTransactionSuccessful();
            } finally {stage.endTransaction();}
            return new RecoveryStage(stage);
        } catch(IOException|RuntimeException e){stage.close();throw e;}
    }
    SQLiteDatabase checkedDatabase()throws IOException {
        if(db==null||!db.isOpen()||!":memory:".equals(db.getPath()))
            throw new IOException("Invalid disposable database.");
        return db;
    }
    @Override public void close(){if(db!=null){db.close();db=null;}}
}
