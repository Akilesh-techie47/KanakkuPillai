package com.kanakkupillai.mobile;

import io.flutter.embedding.android.FlutterActivity;
import io.flutter.embedding.engine.FlutterEngine;
import io.flutter.plugin.common.MethodChannel;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

public class MainActivity extends FlutterActivity {
    private final ExecutorService worker=Executors.newSingleThreadExecutor();
    private ShopStore store;
    private android.app.AlertDialog proofDialog;
    private MethodChannel channel;
    private MethodChannel localeChannel;
    private final ForegroundGate privateChooserGate=new ForegroundGate();
    private boolean screenReceiverRegistered;
    private boolean activityResumed;
    private final android.content.BroadcastReceiver screenReceiver=new android.content.BroadcastReceiver(){
        @Override public void onReceive(android.content.Context context,android.content.Intent intent){
            if(android.content.Intent.ACTION_SCREEN_OFF.equals(intent.getAction())){
                privateChooserGate.pause();
                // A deferred screen-off broadcast can arrive after an ordinary resume.
                // Queue native lock before reopening the foreground gate, then notify Dart.
                if(store!=null&&!worker.isShutdown())worker.execute(()->{
                    store.lockWorkspace();
                    runOnUiThread(()->{if(channel!=null&&!isFinishing())channel.invokeMethod("workspaceLocked",null);});
                });
                if(activityResumed&&!screenUnavailable())privateChooserGate.resume();
                if(proofDialog!=null){proofDialog.dismiss();proofDialog=null;}
            }
        }
    };
    private void lockWorkspace(){
        if(store!=null&&!worker.isShutdown())worker.execute(()->store.lockWorkspace());
    }
    private boolean screenUnavailable(){
        try{
            android.os.PowerManager power=(android.os.PowerManager)getSystemService(POWER_SERVICE);
            android.app.KeyguardManager keyguard=(android.app.KeyguardManager)getSystemService(KEYGUARD_SERVICE);
            return power==null||keyguard==null||!power.isInteractive()||keyguard.isKeyguardLocked();
        }catch(RuntimeException e){return true;}
    }
    @Override protected void onCreate(android.os.Bundle savedInstanceState){
        super.onCreate(savedInstanceState);
        // Prevent recents/task snapshots or screenshots exposing the shop.
        getWindow().addFlags(android.view.WindowManager.LayoutParams.FLAG_SECURE);
        try{
            // ACTION_SCREEN_OFF is a protected system-only, dynamically registered broadcast.
            registerReceiver(screenReceiver,new android.content.IntentFilter(android.content.Intent.ACTION_SCREEN_OFF));
            screenReceiverRegistered=true;
        }catch(RuntimeException e){screenReceiverRegistered=false;}
    }
    @Override public void configureFlutterEngine(FlutterEngine engine) {
        super.configureFlutterEngine(engine);
        store=new ShopStore(getApplicationContext());
        channel=new MethodChannel(engine.getDartExecutor().getBinaryMessenger(),"com.kanakkupillai.mobile/shop");
        // Separate allowlisted UI preference, never touches the shop database or credentials.
        final android.content.SharedPreferences prefs = getSharedPreferences("kp_ui_locale", MODE_PRIVATE);
        final java.util.Set<String> supported = new java.util.HashSet<>(java.util.Arrays.asList("as", "bn", "en", "gu", "hi", "kn", "ml", "mr", "ne", "or", "pa", "sa", "sd", "ta", "te", "ur"));
        localeChannel=new MethodChannel(engine.getDartExecutor().getBinaryMessenger(),"com.kanakkupillai.mobile/ui_locale");
        localeChannel.setMethodCallHandler((call,result)->{
            if ("getLocale".equals(call.method)) {
                String code=prefs.getString("selected","en");
                result.success(supported.contains(code) ? code : "en");
            } else if ("setLocale".equals(call.method) && call.arguments instanceof String && supported.contains((String)call.arguments)) {
                prefs.edit().putString("selected",(String)call.arguments).apply();
                result.success(null);
            } else if ("setLocale".equals(call.method)) {
                result.error("locale","This language is not available yet.",null);
            } else result.notImplemented();
        });
        channel.setMethodCallHandler((call,result)->{
          final long requestEpoch=privateChooserGate.capture();
          worker.execute(()->{
            try {
                // A dismissal may arrive during pause. No data is returned and only the exact
                // still-active permit can be discarded; this cannot authorize another action.
                if ("receiptShareDiscard".equals(call.method)){
                    if(!(call.arguments instanceof java.util.Map))throw Rules.denied();
                    java.util.Map<?,?> discard=(java.util.Map<?,?>)call.arguments;
                    if(discard.size()!=2||!discard.containsKey("id")||!discard.containsKey("token"))throw Rules.denied();
                    store.discardReceiptShare(Rules.integer(discard.get("id"),1,Long.MAX_VALUE,"Receipt"),
                        Rules.text(discard.get("token"),36,36,"Preview"));
                    runOnUiThread(()->result.success(null));return;
                }
                if ("receiptSharePreview".equals(call.method)||"receiptShareChooser".equals(call.method)){
                    if(!privateChooserGate.allows(requestEpoch))throw Rules.denied();
                    if(!(call.arguments instanceof java.util.Map))throw Rules.denied();
                    java.util.Map<?,?> a=(java.util.Map<?,?>)call.arguments;
                    boolean preview="receiptSharePreview".equals(call.method);
                    if(a.size()!=(preview?1:2)||!a.containsKey("id")||(!preview&&!a.containsKey("token")))throw Rules.denied();
                    long id=Rules.integer(a.get("id"),1,Long.MAX_VALUE,"Receipt");
                    long now=android.os.SystemClock.elapsedRealtime();
                    if(preview){
                        java.util.Map<String,Object> rendered=store.previewReceiptShare(id,now);
                        String previewToken=(String)rendered.get("token");
                        runOnUiThread(()->{
                            if(!privateChooserGate.allows(requestEpoch)||isFinishing()||!hasWindowFocus()){
                                try{if(!worker.isShutdown())worker.execute(()->{
                                    try{store.discardReceiptShare(id,previewToken);}catch(Exception ignored){}
                                });}catch(RuntimeException ignored){}
                                result.error("share","Preview cancelled.",null);
                            }else result.success(rendered);
                        });return;
                    }
                    String token=Rules.text(a.get("token"),36,36,"Preview");
                    String text=store.consumeReceiptShare(id,token,now);
                    // One explicitly confirmed system chooser; no recipient, external app or send is chosen here.
                    store.call("logout",null);
                    runOnUiThread(()->{
                        if(!privateChooserGate.allows(requestEpoch)||isFinishing()||!hasWindowFocus()){result.error("share","Share cancelled.",null);return;}
                        try{
                            android.content.Intent send=new android.content.Intent(android.content.Intent.ACTION_SEND);
                            send.setType("text/plain");
                            send.putExtra(android.content.Intent.EXTRA_TEXT,text);
                            startActivity(android.content.Intent.createChooser(send,"Share receipt copy"));
                            result.success(null);
                        }catch(RuntimeException e){result.error("share","Receipt chooser unavailable.",null);}
                    });
                    return;
                }
                if ("backupExport".equals(call.method)||"backupVerify".equals(call.method)||"backupRehearse".equals(call.method)||"backupRestoreNew".equals(call.method)){
                    if("backupRestoreNew".equals(call.method))throw Rules.denied();
                    if(!privateChooserGate.allows(requestEpoch))throw Rules.denied();
                    if(!(call.arguments instanceof java.util.Map)||!((java.util.Map<?,?>)call.arguments).isEmpty())
                        throw Rules.denied();
                    BackupTicket.Operation op="backupExport".equals(call.method)?BackupTicket.Operation.EXPORT:
                        ("backupRehearse".equals(call.method)?BackupTicket.Operation.REHEARSE:BackupTicket.Operation.VERIFY);
                    BackupTicket t="backupRestoreNew".equals(call.method)?
                        store.issueNewShopRestoreTicket(BackupActivity.TICKETS,android.os.SystemClock.elapsedRealtime()):
                        store.issueBackupTicket(BackupActivity.TICKETS,op,android.os.SystemClock.elapsedRealtime());
                    store.call("logout",null); // Explicit sign-out before private file workflow; private file workflow still ends the workspace session.
                    runOnUiThread(()->{
                        if(!privateChooserGate.allows(requestEpoch)||isFinishing()||!hasWindowFocus()){
                            BackupActivity.TICKETS.cancel(t.token);result.error("backup","Backup request cancelled.",null);return;
                        }
                        try{
                            android.content.Intent intent=new android.content.Intent(this,BackupActivity.class);
                            intent.putExtra("token",t.token);startActivity(intent);result.success(null);
                        }catch(RuntimeException e){
                            BackupActivity.TICKETS.cancel(t.token);result.error("backup","Backup screen unavailable.",null);
                        }
                    });
                    return;
                }
                if("rotateOwnerCode".equals(call.method)||"resetEmployee".equals(call.method)||"recoverOwner".equals(call.method)){
                    if(!privateChooserGate.allows(requestEpoch))throw Rules.denied();
                    Object outcome=store.call(call.method,call.arguments);
                    runOnUiThread(()->{
                        if(!privateChooserGate.allows(requestEpoch)||isFinishing()||!hasWindowFocus()){
                            result.error("interrupted","Check your account before retrying. If you missed a new code, generate another.",null);
                            return;
                        }
                        if("rotateOwnerCode".equals(call.method)){
                            try{
                                if(proofDialog!=null)proofDialog.dismiss();
                                proofDialog=new android.app.AlertDialog.Builder(this)
                                    .setTitle("Save your recovery code offline")
                                    .setMessage("One use within 365 days. Keep it separate from this phone.\n\n"+(String)outcome)
                                    .setPositiveButton("Done",null).create();
                                proofDialog.getWindow().addFlags(android.view.WindowManager.LayoutParams.FLAG_SECURE);
                                proofDialog.setOnDismissListener(d->{if(proofDialog==d)proofDialog=null;});
                                proofDialog.show();
                            }catch(RuntimeException e){
                                proofDialog=null;
                                result.error("display","Code changed. Generate another to view it.",null);
                                return;
                            }
                        }
                        result.success(true);
                    });
                    return;
                }
                // Ordinary business/auth calls are also bound to their original foreground.
                // Sign out is allowed while backgrounded because it only revokes authority.
                final boolean logout="logout".equals(call.method);
                if (!logout&&!privateChooserGate.allows(requestEpoch))throw Rules.denied();
                Object value=store.call(call.method,call.arguments);
                runOnUiThread(()->{
                    if (!logout&&(!privateChooserGate.allows(requestEpoch)||isFinishing()))
                        result.error("interrupted","Return to the app to continue.",null);
                    else result.success(value);
                });
            } catch(Rules.Invalid e) {
                runOnUiThread(()->result.error(e.code,e.getMessage(),null));
            } catch(LinkageError e) {
                // An unavailable runtime API must fail closed rather than kill the worker/process.
                // No private arguments or implementation details cross the channel.
                runOnUiThread(()->result.error("compatibility","This operation is unavailable on this Android version.",null));
            } catch(Exception e) {
                // Never send database errors, paths, arguments or passwords to the UI.
                runOnUiThread(()->result.error("store","Operation could not be completed safely.",null));
            }
          });
        });
    }
    @Override protected void onResume(){
        // A screen-off receiver remains registered even while the task is stopped.
        // If its registration failed, lock at every stop/resume rather than assume privacy.
        activityResumed=true;
        if(screenUnavailable()||!screenReceiverRegistered)lockWorkspace();
        privateChooserGate.resume();
        super.onResume();
    }
    @Override protected void onPause(){
        activityResumed=false;
        privateChooserGate.pause();
        if(store!=null&&!worker.isShutdown())worker.execute(()->store.suspendWorkspace());
        if(screenUnavailable()||!screenReceiverRegistered)lockWorkspace();
        if(proofDialog!=null){proofDialog.dismiss();proofDialog=null;}
        super.onPause();
    }
    @Override protected void onStop(){
        privateChooserGate.pause();
        // Android 14+ may defer registered broadcasts while a stopped process is cached.
        // Fail closed on a true stop there; pre-34 interactive switches retain the lease.
        if(screenUnavailable()||!screenReceiverRegistered||android.os.Build.VERSION.SDK_INT>=34)lockWorkspace();
        super.onStop();
    }
    @Override protected void onDestroy(){
        if(screenReceiverRegistered){try{unregisterReceiver(screenReceiver);}catch(RuntimeException ignored){}screenReceiverRegistered=false;}
        super.onDestroy();
    }
    @Override public void cleanUpFlutterEngine(FlutterEngine engine){
        if(channel!=null)channel.setMethodCallHandler(null);
        if(localeChannel!=null)localeChannel.setMethodCallHandler(null);
        worker.execute(()->{if(store!=null){store.endWorkspaceSession();store.close();}});
        worker.shutdown();
        super.cleanUpFlutterEngine(engine);
    }
}
