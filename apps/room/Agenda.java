package it.marklviii.stanza;

import android.Manifest;
import android.content.*;
import android.content.pm.PackageManager;
import android.database.Cursor;
import android.provider.CalendarContract;
import java.util.Map;
import org.json.*;

/** Dati per i widget: calendario del telefono (40 giorni) e avvisi in programma. */
final class Agenda {
    private static JSONArray cache=new JSONArray();
    private static long read=0;

    static synchronized JSONArray events(Context c){
        long now=System.currentTimeMillis();
        if(c.checkSelfPermission(Manifest.permission.READ_CALENDAR)!=PackageManager.PERMISSION_GRANTED)return new JSONArray();
        if(now-read<60000)return cache;
        read=now;
        JSONArray out=new JSONArray();
        android.net.Uri.Builder u=CalendarContract.Instances.CONTENT_URI.buildUpon();
        ContentUris.appendId(u,now);
        ContentUris.appendId(u,now+40L*86400000);
        try(Cursor r=c.getContentResolver().query(u.build(),new String[]{"title","begin","allDay"},"visible=1",null,"begin ASC")){
            while(r!=null && r.moveToNext() && out.length()<60)
                out.put(new JSONObject().put("title",r.getString(0)).put("begin",r.getLong(1)).put("allDay",r.getInt(2)==1));
        }catch(Exception ignored){}
        return cache=out;
    }
    static JSONArray alerts(Context c){
        JSONArray out=new JSONArray();
        long now=System.currentTimeMillis();
        for(Map.Entry<String,?> e:c.getSharedPreferences("alerts",0).getAll().entrySet()){
            if(!e.getKey().startsWith("t_"))continue;
            try{
                JSONObject o=new JSONObject(String.valueOf(e.getValue()));
                if(o.getLong("due")>now)out.put(o.put("id",e.getKey().substring(2)).put("label",Alerts.label(o.getString("kind"))));
            }catch(Exception ignored){}
        }
        return out;
    }
}
