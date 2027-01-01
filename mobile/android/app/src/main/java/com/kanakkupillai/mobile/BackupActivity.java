package com.kanakkupillai.mobile;

import android.app.Activity;
import android.content.Intent;
import android.net.Uri;
import android.os.Bundle;
import android.os.SystemClock;
import android.provider.DocumentsContract;
import android.text.Editable;
import android.text.InputFilter;
import android.text.InputType;
import android.view.View;
import android.view.WindowManager;
import android.widget.*;
import java.io.*;
import java.util.Arrays;
import java.util.Map;

import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/** Private, one-shot, explicit file selection and same-admin reauthentication.
 * Never a live restore, never a persistent URI grant, no plaintext file. */
public final class BackupActivity extends Activity {
    static final BackupTicket.Registry TICKETS=new BackupTicket.Registry();
    private static final int PICK=1742;
    private final BackupTicket.Flow flow=new BackupTicket.Flow();
    private final ExecutorService worker=Executors.newSingleThreadExecutor();
    private volatile boolean activityResumed,windowFocused;
    private BackupTicket ticket;
    private Uri document;
    private LinearLayout content,credentials;
    private EditText password,passphrase,confirmation;
    private Button pick,submit,back;
    private CheckBox rehearsalConfirm;
    private TextView status;
    private boolean export(){return ticket.operation==BackupTicket.Operation.EXPORT;}
    private boolean rehearse(){return ticket.operation==BackupTicket.Operation.REHEARSE;}
    private boolean restoreNew(){return ticket.operation==BackupTicket.Operation.RESTORE_NEW;}

    @Override public void onCreate(Bundle saved){
        super.onCreate(saved);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE);
        ticket=TICKETS.claim(getIntent().getStringExtra("token"),SystemClock.elapsedRealtime());
        // Process death / recreation has no transferable one-use authorization.
        if(saved!=null||ticket==null){finish();return;}
        ScrollView scroll=new ScrollView(this);content=new LinearLayout(this);content.setOrientation(LinearLayout.VERTICAL);
        int padding=(int)(20*getResources().getDisplayMetrics().density);
        content.setPadding(padding,padding,padding,padding);scroll.addView(content);setContentView(scroll);
        TextView heading=text(export()?"Export encrypted backup":restoreNew()?"Restore to an empty installation":rehearse()?"Restore rehearsal (no live changes)":"Verify backup");heading.setTextSize(23);
        content.addView(heading);
        content.addView(text("Private local shop data (including employee credential verifiers and business records). Use a new, independently generated strong backup passphrase; 20–128 printable ASCII characters. Keep the passphrase separately. If lost, the backup cannot be verified."));
        content.addView(text(export()?"Choose a new file in a trusted storage location. The selected provider receives only authenticated encrypted bytes. The provider may store or sync the encrypted file. On cancellation or failure it may leave an empty or incomplete file; remove only that new file yourself." :restoreNew()?"This creates the shop from your selected encrypted backup ONLY if this installation is empty. Existing shops cannot be overwritten. You need the backed-up owner password and independent backup passphrase. Sign in afterward using the backed-up owner account. Old device recovery codes will not work; create a new code.":rehearse()?"Choose a previously encrypted backup. Records are restored and committed only in a temporary in-memory database, reconciled after commit, and discarded. Your live shop is never replaced.":"Choose a previously encrypted backup. It is checked in a disposable in-memory database only. No records are restored. Live restore unavailable."));
        content.addView(text(restoreNew()?"Enter the backed-up active owner password and backup passphrase after selecting the file. The request expires after five minutes. No file or passphrase is remembered.":
            "You must re-enter the same administrator password after the file picker. Opening the picker signs out the main workspace. Request expires after five minutes. File and passphrase are not remembered."));
        pick=new Button(this);pick.setText(export()?"Select destination":"Select backup file");content.addView(pick);
        pick.setOnClickListener(v->choose());
        credentials=new LinearLayout(this);credentials.setOrientation(LinearLayout.VERTICAL);content.addView(credentials);
        password=secret(restoreNew()?"Backed-up owner password":"Administrator password");credentials.addView(password);
        passphrase=secret("Backup passphrase");credentials.addView(passphrase);
        if(export()){confirmation=secret("Confirm backup passphrase");credentials.addView(confirmation);}
        if(rehearse()||restoreNew()){
            rehearsalConfirm=new CheckBox(this);
            rehearsalConfirm.setText(restoreNew()?"I confirm that this backup is my shop and should create the shop on this empty installation.":"I understand this restores only into a temporary database and does not change my shop.");
            rehearsalConfirm.setSaveEnabled(false);credentials.addView(rehearsalConfirm);
        }
        submit=new Button(this);submit.setText(export()?"Encrypt and write selected file":
            restoreNew()?"Restore to empty installation":rehearse()?"Run disposable restore rehearsal":"Verify backup - no restore");credentials.addView(submit);
        submit.setOnClickListener(v->submit());credentials.setVisibility(View.GONE);
        status=text("");content.addView(status);
        back=new Button(this);back.setText("Cancel / return to sign-in");content.addView(back);
        back.setOnClickListener(v->{flow.finish();clear();finish();});
    }
    private TextView text(String message){TextView t=new TextView(this);t.setText(message);t.setTextSize(16);t.setPadding(0,8,0,8);return t;}
    private EditText secret(String label){
        EditText e=new EditText(this);e.setHint(label);e.setSingleLine(true);
        e.setInputType(InputType.TYPE_CLASS_TEXT|InputType.TYPE_TEXT_VARIATION_PASSWORD|InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS);
        e.setFilters(new InputFilter[]{new InputFilter.LengthFilter(128)});
        e.setImeOptions(android.view.inputmethod.EditorInfo.IME_FLAG_NO_PERSONALIZED_LEARNING);
        e.setSaveEnabled(false);e.setImportantForAutofill(View.IMPORTANT_FOR_AUTOFILL_NO_EXCLUDE_DESCENDANTS);
        return e;
    }
    private static char[] copy(EditText field){Editable v=field.getText();char[] chars=new char[v.length()];v.getChars(0,v.length(),chars,0);v.clear();return chars;}
    private void clear(){for(EditText e:new EditText[]{password,passphrase,confirmation})if(e!=null)e.getText().clear();}
    private boolean fresh(){return ticket!=null&&ticket.valid(SystemClock.elapsedRealtime());}
    private void choose(){
        if(!activityResumed||!windowFocused||!fresh()||!flow.begin()){fail("Backup request expired. Return and start again.");return;}
        pick.setEnabled(false);
        Intent i=new Intent(export()?Intent.ACTION_CREATE_DOCUMENT:Intent.ACTION_OPEN_DOCUMENT);
        i.addCategory(Intent.CATEGORY_OPENABLE);i.setType(export()?"application/octet-stream":"*/*");
        i.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION|(export()?Intent.FLAG_GRANT_WRITE_URI_PERMISSION:0));
        if(export())i.putExtra(Intent.EXTRA_TITLE,"KanakkuPillai-encrypted.kpb");
        try{startActivityForResult(i,PICK);}catch(RuntimeException e){fail("File selection unavailable. No backup operation completed.");}
    }
    @Override public void onActivityResult(int request,int result,Intent data){
        super.onActivityResult(request,result,data);
        if(request!=PICK||flow.state()!=BackupTicket.Flow.State.PICKER)return;
        Uri uri=data==null?null:data.getData();
        int flags=data==null?0:data.getFlags();
        int required=Intent.FLAG_GRANT_READ_URI_PERMISSION|(export()?Intent.FLAG_GRANT_WRITE_URI_PERMISSION:0);
        boolean allowed=fresh()&&result==RESULT_OK&&uri!=null&&"content".equals(uri.getScheme())&&
            (flags&required)==required&&(data.getClipData()==null||data.getClipData().getItemCount()==1);
        try{allowed=allowed&&DocumentsContract.isDocumentUri(this,uri);}catch(RuntimeException e){allowed=false;}
        if(!flow.select(allowed)){fail("No valid file selected or request expired. No backup operation completed.");return;}
        document=uri;
        status.setText("File selected. Reauthenticate before continuing.");
        credentials.setVisibility(View.VISIBLE);
    }
    private void submit(){
        if(!activityResumed||!windowFocused||!fresh()||document==null||flow.state()!=BackupTicket.Flow.State.SELECTED){fail("Backup request expired. Return and start again.");return;}
        if((rehearse()||restoreNew())&&(rehearsalConfirm==null||!rehearsalConfirm.isChecked())){
            status.setText(restoreNew()?"Confirm creating the shop from this backup first.":"Confirm the disposable restore rehearsal first.");return;
        }
        char[] admin=copy(password),pass=copy(passphrase),again=confirmation==null?null:copy(confirmation);
        boolean valid=false;
        try{
            BackupEnvelope.validatePass(pass);
            valid=admin.length>0&&admin.length<=128&&(!export()||Arrays.equals(pass,again));
        }catch(Exception ignored){}
        finally{if(again!=null)Arrays.fill(again,'\0');}
        if(!valid){Arrays.fill(admin,'\0');Arrays.fill(pass,'\0');status.setText("Enter administrator password and a valid matching backup passphrase.");return;}
        if(!flow.submit()){Arrays.fill(admin,'\0');Arrays.fill(pass,'\0');return;}
        // Immutable URI and one-shot ticket bound exclusively to this submitted operation.
        final Uri selected=document;final BackupTicket claimed=ticket;
        credentials.setVisibility(View.GONE);status.setText("Checking authorization and encrypted backup. Keep this screen open.");
        try{worker.execute(()->runBackup(selected,claimed,admin,pass));}
        catch(RuntimeException e){Arrays.fill(admin,'\0');Arrays.fill(pass,'\0');fail("Backup operation unavailable.");}
    }
    private void requireActive()throws IOException{if(!activityResumed||!windowFocused||!flow.running()||!fresh())throw new IOException("Request cancelled.");}
    private byte[] read(Uri selected)throws IOException{
        requireActive();
        return BackupTransfer.read(getContentResolver().openInputStream(selected),this::requireActive);
    }
    private void write(Uri selected,byte[] encrypted)throws IOException{
        requireActive();
        BackupTransfer.write(getContentResolver().openOutputStream(selected,"wt"),encrypted,this::requireActive);
    }
    private void runBackup(Uri selected,BackupTicket claimed,char[] admin,char[] pass){
        byte[] encrypted=null,readback=null;
        String message;
        try(ShopStore store=new ShopStore(getApplicationContext())){
            requireActive();
            if(restoreNew()){
                encrypted=read(selected);
                store.restoreNewShop(claimed,admin,pass,encrypted,true,this::requireActive);
                message="Shop restored to this previously empty installation. Return to sign-in and use the backed-up owner account. Generate a new recovery code.";
            }else{
            store.reauthenticateBackup(claimed,admin);
            try{
                requireActive();
                if(export()){
                    encrypted=store.createEncryptedBackup(pass);
                    requireActive();store.assertBackupActor(claimed);write(selected,encrypted);
                    readback=read(selected);
                    BackupTransfer.verifyReadback(encrypted,readback);
                    store.assertBackupActor(claimed);
                    requireActive();
                    message="Encrypted backup written and read-back verified. Keep your independent backup passphrase separately. Restore unavailable.";
                }else{
                    encrypted=read(selected);
                    store.assertBackupActor(claimed);
                    Map<String,Long> counts=rehearse()?store.recoverDisposableBackup(claimed,pass,encrypted,true,this::requireActive):
                        store.verifyEncryptedBackup(pass,encrypted);
                    store.assertBackupActor(claimed);
                    requireActive();
                    message=(rehearse()?"Restore rehearsal passed. Temporary records committed, read back, reconciled and discarded. No live data restored.":"Verification passed - no data restored. Live restore unavailable.")+"\nProducts: "+counts.get("products")+
                        "; units: "+counts.get("units")+"; sales: "+counts.get("sales")+"; purchases: "+counts.get("purchases")+
                        "; returns: "+counts.get("sale_returns")+"; valued inventory (paise): "+counts.get("valued_paise")+".";
                }
            }finally{store.endBackupSession();}
            }
        }catch(Exception|LinkageError error){
            message=restoreNew()?"Restoration not confirmed. Return to setup/sign-in to check the installation; existing shops are never overwritten.":export()?"Backup not confirmed. Selected file may be empty/incomplete. No plaintext was exported.":rehearse()?"Restore rehearsal failed or interrupted. No live business records restored. Check the file, passphrase or authorization.":"Verification failed. Check the file, passphrase or authorization. No data restored.";
        }finally{
            Arrays.fill(admin,'\0');Arrays.fill(pass,'\0');if(encrypted!=null)Arrays.fill(encrypted,(byte)0);if(readback!=null)Arrays.fill(readback,(byte)0);
        }
        final String result=message;
        runOnUiThread(()->{if(activityResumed&&windowFocused&&flow.running()&&!isFinishing()&&!isDestroyed()){flow.finish();document=null;status.setText(result);back.setText("Return to sign-in");}});
    }
    private void fail(String message){flow.finish();document=null;clear();if(credentials!=null)credentials.setVisibility(View.GONE);if(pick!=null)pick.setEnabled(false);if(status!=null)status.setText(message);}
    private void interruptForLifecycle(){
        // Only the designated SAF picker transition may survive loss of foreground.
        if(flow.background()){document=null;clear();if(!isFinishing())finish();}
    }
    @Override protected void onResume(){
        super.onResume();activityResumed=true;windowFocused=hasWindowFocus();
    }
    @Override public void onWindowFocusChanged(boolean hasFocus){
        super.onWindowFocusChanged(hasFocus);
        boolean wasFocused=windowFocused;windowFocused=hasFocus;
        // A picker result may arrive before the returning Activity gains focus. Do not
        // cancel that initial transition; cancel a later real loss in selected/running.
        BackupTicket.Flow.State state=flow.state();
        if(!hasFocus&&wasFocused&&(state==BackupTicket.Flow.State.SELECTED||state==BackupTicket.Flow.State.RUNNING))
            interruptForLifecycle();
    }
    @Override protected void onPause(){
        activityResumed=false;windowFocused=false;interruptForLifecycle();super.onPause();
    }
    @Override protected void onStop(){
        activityResumed=false;windowFocused=false;interruptForLifecycle();super.onStop();
    }
    @Override protected void onDestroy(){activityResumed=false;windowFocused=false;flow.finish();document=null;clear();worker.shutdown();super.onDestroy();}
}
