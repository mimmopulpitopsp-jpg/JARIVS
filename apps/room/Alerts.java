package it.marklviii.stanza;

import android.app.AlarmManager;
import android.app.PendingIntent;
import android.content.*;
import android.media.AudioManager;
import android.media.ToneGenerator;
import android.os.SystemClock;
import android.speech.tts.TextToSpeech;
import java.util.*;
import org.json.*;

public final class Alerts extends BroadcastReceiver {
    private static final String PREF = "alerts";
    private static final String ACTION = "it.marklviii.stanza.ALERT";
    private static Context c;
    private static AlarmManager am;
    private static TextToSpeech tts;

    @Override
    public void onReceive(Context context, Intent intent) {
        c = context.getApplicationContext();
        am = (AlarmManager) c.getSystemService(Context.ALARM_SERVICE);
        if (ACTION.equals(intent.getAction())) {
            String key=intent.getStringExtra("key");
            if(key!=null)c.getSharedPreferences(PREF,0).edit().remove(key).apply();
            announce(intent.getStringExtra("kind"), intent.getStringExtra("text"));
        }
    }

    private static SharedPreferences init(Context context){
        c=context.getApplicationContext();
        am=c.getSystemService(AlarmManager.class);
        return c.getSharedPreferences(PREF,0);
    }

    static synchronized void restore(Context context){
        SharedPreferences prefs=init(context);
        for(Map.Entry<String,?> entry:prefs.getAll().entrySet()){
            String key=entry.getKey();
            if(!key.startsWith("t_"))continue;
            try{
                JSONObject o=new JSONObject(String.valueOf(entry.getValue()));
                long due=o.getLong("due");
                if(due<=System.currentTimeMillis()){prefs.edit().remove(key).apply();continue;}
                // Older versions used the due time as the local request code.
                if(key.equals("t_"+(due%100000000))){
                    String local="t_local_"+key.substring(2);
                    prefs.edit().remove(key).putString(local,o.toString()).apply();
                    key=local;
                }
                arm(key,o);
            }catch(JSONException ignored){}
        }
    }

    static synchronized void mirror(Context context,JSONArray alerts) throws JSONException {
        SharedPreferences prefs=init(context);
        SharedPreferences.Editor edit=prefs.edit();
        Set<String> seen=new HashSet<>();
        for(int i=0;i<alerts.length();i++){
            JSONArray row=alerts.getJSONArray(i);
            String key="t_pc_"+row.getString(0);
            long due=row.getLong(1);
            if(due<=System.currentTimeMillis())continue;
            seen.add(key);
            JSONObject o=new JSONObject().put("kind",row.getString(2))
                .put("text",row.optString(3,"")).put("due",due);
            String value=o.toString();
            if(!value.equals(prefs.getString(key,null))){
                arm(key,o);
                edit.putString(key,value);
            }
        }
        for(String key:prefs.getAll().keySet()){
            if(key.startsWith("t_")&&!key.startsWith("t_local_")&&!seen.contains(key)){
                // Preserve pending local entries from 1.4 until restore migrates them.
                if(!key.startsWith("t_pc_")){
                    JSONObject old=new JSONObject(prefs.getString(key,"{}"));
                    if(key.equals("t_"+(old.optLong("due")%100000000)))continue;
                }
                disarm(key);
                edit.remove(key);
            }
        }
        edit.apply();
    }

    static synchronized void schedule(String kind,String text,long due){
        if(c==null)return;
        if(due<=System.currentTimeMillis()){announce(kind,text);return;}
        String key="t_local_"+UUID.randomUUID();
        try{
            JSONObject o=new JSONObject().put("kind",kind).put("text",text).put("due",due);
            arm(key,o);
            c.getSharedPreferences(PREF,0).edit().putString(key,o.toString()).apply();
        }catch(JSONException ignored){}
    }

    private static Intent alarm(String key){
        return new Intent(c,Alerts.class).setAction(ACTION)
            .setData(android.net.Uri.fromParts("stanza",key,null)).putExtra("key",key);
    }

    private static void arm(String key,JSONObject o) throws JSONException {
        Intent intent=alarm(key).putExtra("kind",o.getString("kind")).putExtra("text",o.optString("text",""));
        long due=o.getLong("due");
        PendingIntent pi=PendingIntent.getBroadcast(c,0,intent,
            PendingIntent.FLAG_UPDATE_CURRENT|PendingIntent.FLAG_IMMUTABLE);
        try{
            am.setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP,due,pi);
        }catch(SecurityException unavailable){
            am.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP,due,pi);
        }
    }

    private static void disarm(String key){
        PendingIntent pi=PendingIntent.getBroadcast(c,0,alarm(key),
            PendingIntent.FLAG_NO_CREATE|PendingIntent.FLAG_IMMUTABLE);
        if(pi!=null)am.cancel(pi);
    }

    static synchronized boolean cancel(String id){
        if(c==null||!id.startsWith("local_"))return false;
        disarm("t_"+id);
        c.getSharedPreferences(PREF,0).edit().remove("t_"+id).apply();
        return true;
    }

    static String label(String kind) {
        if (kind.equals("timer")) return "Timer";
        if (kind.equals("alarm")) return "Sveglia";
        return "Promemoria";
    }

    static volatile String fired = "";
    static volatile long firedAt = 0;

    private static void announce(String kind, String text) {
        if (c == null) return;
        fired = label(kind) + (text == null || text.isEmpty() ? "" : ": " + text);
        firedAt = System.currentTimeMillis();
        try {
            c.startActivity(new Intent(c, Show.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_REORDER_TO_FRONT));
        } catch (Exception ignored) {}
        try {
            new ToneGenerator(AudioManager.STREAM_ALARM, 80)
                .startTone(ToneGenerator.TONE_CDMA_ALERT_CALL_GUARD, 500);
        } catch (Exception ignored) {}
        if (tts == null) tts = new TextToSpeech(c, result -> {});
        String say;
        if (kind.equals("timer")) say = "Timer terminato.";
        else if (kind.equals("alarm")) say = "Sveglia.";
        else say = "Promemoria: " + text + ".";
        final Context ctx = c;
        final String echo = say;
        new Thread(() -> {
            boolean announced=false;
            try { announced=HomeAssistant.haAnnounce(ctx, echo); }
            catch (Exception e) {
                android.util.Log.w("Stanza", "Annuncio Echo Home Assistant fallito · "+e.getClass().getSimpleName());
            }
            if(!announced && tts!=null)tts.speak(echo,TextToSpeech.QUEUE_FLUSH,null,"alert");
        }).start();
        Voice.caption = say;
        Voice.captionUntil = SystemClock.elapsedRealtime() + 15000;
    }
}
