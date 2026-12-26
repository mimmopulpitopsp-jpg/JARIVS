package it.marklviii.stanza;

import android.Manifest;
import android.app.Activity;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.os.*;
import android.view.*;
import android.webkit.*;
import org.json.*;

/** Schermata "display smart": interfaccia in assets/show.html, impostazioni in Home. */
public final class Show extends Activity {
    private final Handler h=new Handler(Looper.getMainLooper());
    private WebView web;
    private volatile String answer="", notice="";
    private volatile long answerAt=0;

    @Override public void onCreate(Bundle b){
        super.onCreate(b);
        awake(true);
        RoomMemory.start(this);
        new Thread(()->{
            try{Link.identity(this);Brain.store(this);}
            catch(Exception e){android.util.Log.w("Stanza","Abbinamento USB non disponibile");}
        },"StanzaPair").start();
        if(!android.provider.Settings.canDrawOverlays(this))
            startActivity(new Intent(android.provider.Settings.ACTION_MANAGE_OVERLAY_PERMISSION,
                android.net.Uri.parse("package:"+getPackageName())));
        web=new WebView(this);
        web.setBackgroundColor(0xff081220);
        web.getSettings().setJavaScriptEnabled(true);
        web.getSettings().setDomStorageEnabled(true);
        web.getSettings().setAllowFileAccess(false);
        web.getSettings().setAllowContentAccess(false);
        web.getSettings().setMediaPlaybackRequiresUserGesture(false);
        web.setWebChromeClient(new WebChromeClient());
        Alerts.restore(this);
        web.setWebViewClient(new WebViewClient(){
            @Override public boolean shouldOverrideUrlLoading(WebView v,WebResourceRequest r){return r.isForMainFrame();}
        });
        web.addJavascriptInterface(new Bridge(),"J");
        setContentView(web);
        try(java.io.InputStream in=getAssets().open("show.html")){
            java.io.ByteArrayOutputStream out=new java.io.ByteArrayOutputStream();
            byte[] buf=new byte[8192];int n;
            while((n=in.read(buf))>0)out.write(buf,0,n);
            web.loadDataWithBaseURL("https://it.marklviii.stanza/",out.toString("UTF-8"),"text/html","UTF-8",null);
        }catch(java.io.IOException e){throw new RuntimeException(e);}
    }
    private void requestMic(){
        requestPermissions(Build.VERSION.SDK_INT>=33?new String[]{Manifest.permission.RECORD_AUDIO,
                Manifest.permission.POST_NOTIFICATIONS}:new String[]{Manifest.permission.RECORD_AUDIO},10);
    }
    private PowerManager.WakeLock lock;
    private View keeper;
    /** Finestra invisibile di 1 pixel: tiene acceso lo schermo anche sopra le altre app. */
    private void overlay(boolean on){
        WindowManager wm=(WindowManager)getApplicationContext().getSystemService(WINDOW_SERVICE);
        if(on && keeper==null && android.provider.Settings.canDrawOverlays(this)){
            keeper=new View(getApplicationContext());
            wm.addView(keeper,new WindowManager.LayoutParams(1,1,
                WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
                WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE|WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE
                    |WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON,
                android.graphics.PixelFormat.TRANSLUCENT));
        }else if(!on && keeper!=null){wm.removeView(keeper);keeper=null;}
    }
    /** Schermo sempre acceso, anche quando davanti c'è un'altra app. */
    private void awake(boolean on){
        if(on)getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        else getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        if(Build.VERSION.SDK_INT>=27){setShowWhenLocked(on);setTurnScreenOn(on);}
        if(lock==null){
            lock=getSystemService(PowerManager.class).newWakeLock(PowerManager.SCREEN_DIM_WAKE_LOCK,"jarvis:schermo");
            lock.setReferenceCounted(false);
        }
        if(on)lock.acquire();else if(lock.isHeld())lock.release();
        overlay(on);
    }
    @Override protected void onDestroy(){
        if(lock!=null && lock.isHeld())lock.release();
        overlay(false);
        web.removeJavascriptInterface("J");
        web.destroy();
        super.onDestroy();
    }
    private void listen(){
        if(checkSelfPermission(Manifest.permission.RECORD_AUDIO)==PackageManager.PERMISSION_GRANTED)
            startForegroundService(new Intent(this,Voice.class));
    }
    @Override public void onRequestPermissionsResult(int c,String[] p,int[] g){
        if(c==10){
            if(g.length>0 && g[0]==PackageManager.PERMISSION_GRANTED)listen();
            else{
                getSharedPreferences("service",0).edit().putBoolean("resume",false).apply();
                notice="Consenti il microfono nelle impostazioni di Android.";
            }
        }
    }
    @Override public void onResume(){
        super.onResume();
        if(lock!=null && lock.isHeld())overlay(true);
        getWindow().getDecorView().setSystemUiVisibility(View.SYSTEM_UI_FLAG_FULLSCREEN
            |View.SYSTEM_UI_FLAG_HIDE_NAVIGATION|View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY);
        Voice.onAnswer=t->h.post(()->{answer=t;answerAt=System.currentTimeMillis();});
        if(!Voice.running && getSharedPreferences("service",0).getBoolean("resume",true)){
            if(checkSelfPermission(Manifest.permission.RECORD_AUDIO)==PackageManager.PERMISSION_GRANTED)listen();
            else requestMic();
        }
    }
    @Override public void onPause(){
        Voice.onAnswer=null;
        super.onPause();
    }
    private void work(Task t){
        new Thread(()->{
            try{String r=t.run();h.post(()->notice=r);}
            catch(Exception e){h.post(()->notice="Non riuscito: "+e.getMessage());}
        }).start();
    }
    private interface Task{String run() throws Exception;}

    public final class Bridge {
        @JavascriptInterface public float level(){return Voice.amplitude();}
        @JavascriptInterface public String state(){
            try{
                JSONArray list=new JSONArray();
                for(SmartDevice d:HomeAssistant.listDevices(Show.this))
                    list.put(new JSONObject().put("id",d.id).put("name",d.name));
                return new JSONObject().put("status",Voice.status).put("listening",Voice.running)
                    .put("phase",Voice.phase).put("pcOnline",RoomMemory.online)
                    .put("pcMuted",RoomMemory.pcMicMuted)
                    .put("calendar",checkSelfPermission(Manifest.permission.READ_CALENDAR)==PackageManager.PERMISSION_GRANTED)
                    .put("answer",answer).put("answerAt",answerAt).put("heard",Voice.heardText).put("heardAt",Voice.heardAt).put("notice",notice).put("title",Music.title)
                    .put("spotifyQuery",Spotify.lastQuery).put("playing",Music.playing).put("devices",list).put("alerts",Agenda.alerts(Show.this)).put("events",Agenda.events(Show.this))
                    .put("fired",Alerts.fired).put("firedAt",Alerts.firedAt).put("cook",Cook.state()).put("wakeAt",Voice.wakeAt).toString();
            }catch(Exception e){return "{}";}
        }
        @JavascriptInterface public void radio(String q){work(()->Music.radio(Show.this,q));}
        @JavascriptInterface public void spotify(String q){h.post(()->notice=Music.song(Show.this,q));}
        @JavascriptInterface public void spotifySearch(String q){h.post(()->notice=Spotify.request(Show.this,q,true));}
        @JavascriptInterface public void playVideo(String q){h.post(()->notice=Cook.video(Show.this,q,true));}
        @JavascriptInterface public void echo(boolean on){h.post(()->notice=Music.output(Show.this,on));}
        @JavascriptInterface public void recipe(String n){Cook.open(n);}
        @JavascriptInterface public void step(int d){Cook.move(d);}
        @JavascriptInterface public void cookTimer(){h.post(()->notice=Cook.timer(Show.this));}
        @JavascriptInterface public void closeRecipe(){Cook.close();}
        @JavascriptInterface public void video(String q,String key){
            h.post(()->{
                if(key!=null)getSharedPreferences("widget",0).edit().putString("youtube_api_key",key.trim()).apply();
                if(q!=null&&!q.trim().isEmpty())notice=Cook.video(Show.this,q.trim());
            });
        }
        @JavascriptInterface public void youtubeKey(String key){
            h.post(()->getSharedPreferences("widget",0).edit()
                .putString("youtube_api_key",key==null?"":key.trim()).apply());
        }
        @JavascriptInterface public void askCalendar(){h.post(()->requestPermissions(new String[]{Manifest.permission.READ_CALENDAR},11));}
        @JavascriptInterface public void remind(String kind,String text,String due){
            h.post(()->{Alerts.restore(Show.this);Alerts.schedule(kind,text,Long.parseLong(due));});
        }
        @JavascriptInterface public void cancelAlert(String id){
            h.post(()->{if(!Alerts.cancel(id))notice="Questo avviso si annulla dal PC.";});
        }
        @JavascriptInterface public void beep(){
            h.post(()->{
                android.media.ToneGenerator g=new android.media.ToneGenerator(android.media.AudioManager.STREAM_ALARM,90);
                g.startTone(android.media.ToneGenerator.TONE_CDMA_ALERT_CALL_GUARD,600);
                h.postDelayed(g::release,900);
            });
        }
        @JavascriptInterface public void keepOn(boolean on){h.post(()->awake(on));}
        @JavascriptInterface public String now(){return NowPlaying.info(Show.this);}
        @JavascriptInterface public void control(String what,String ms){h.post(()->NowPlaying.control(Show.this,what,Long.parseLong(ms)));}
        @JavascriptInterface public void allowNow(){h.post(()->startActivity(new Intent("android.settings.ACTION_NOTIFICATION_LISTENER_SETTINGS")));}
        @JavascriptInterface public void youtube(String q){h.post(()->notice=Cook.youtube(Show.this,q));}
        @JavascriptInterface public void toggle(){Music.toggle(Show.this);}
        @JavascriptInterface public void next(){Music.next(Show.this);}
        @JavascriptInterface public void stop(){Music.stop();}
        @JavascriptInterface public void device(String id,boolean on){
            work(()->{
                SmartDevice d=HomeAssistant.loadDevice(Show.this,id);
                if(d==null)return "Dispositivo non trovato";
                if(!d.haEntity.isEmpty())HomeAssistant.haCallEntity(Show.this,on?"turn_on":"turn_off",d.haEntity);
                else if(on)HomeAssistant.turnOn(Show.this,id);
                else HomeAssistant.turnOff(Show.this,id);
                return d.name+(on?": acceso inviato":": spento inviato");
            });
        }
        @JavascriptInterface public void mic(){
            h.post(()->{
                boolean run=Voice.running;
                getSharedPreferences("service",0).edit().putBoolean("resume",!run).apply();
                if(run)stopService(new Intent(Show.this,Voice.class));
                else if(checkSelfPermission(Manifest.permission.RECORD_AUDIO)!=PackageManager.PERMISSION_GRANTED)requestMic();
                else listen();
            });
        }
        @JavascriptInterface public void settings(){h.post(()->startActivity(new Intent(Show.this,Home.class)));}
    }
}
