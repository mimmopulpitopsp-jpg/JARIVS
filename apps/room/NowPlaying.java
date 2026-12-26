package it.marklviii.stanza;

import android.content.*;
import android.graphics.Bitmap;
import android.media.MediaMetadata;
import android.media.session.*;
import android.service.notification.NotificationListenerService;
import android.util.Base64;
import java.io.ByteArrayOutputStream;
import org.json.JSONObject;

/** Legge e comanda il brano di Spotify o YouTube Music. Serve "Accesso alle notifiche". */
public final class NowPlaying extends NotificationListenerService {
    static MediaController find(Context c,String app){
        MediaController paused=null;
        try{
            for(MediaController m:c.getSystemService(MediaSessionManager.class)
                    .getActiveSessions(new ComponentName(c,NowPlaying.class))){
                String name=m.getPackageName();
                if(app!=null){
                    if(app.equals(name))return m;
                    continue;
                }
                if(!Spotify.APP.equals(name)&&!"com.google.android.apps.youtube.music".equals(name))continue;
                PlaybackState state=m.getPlaybackState();
                if(state!=null&&state.getState()==PlaybackState.STATE_PLAYING)return m;
                if(paused==null)paused=m;
            }
        }catch(SecurityException ignored){}
        return paused;
    }
    static String info(Context c){
        try{
            MediaController m=find(c,null);
            if(m==null||m.getMetadata()==null)return "{}";
            MediaMetadata d=m.getMetadata();
            PlaybackState p=m.getPlaybackState();
            boolean on=p!=null&&p.getState()==PlaybackState.STATE_PLAYING;
            long pos=p==null?0:p.getPosition();
            if(on)pos+=(long)((android.os.SystemClock.elapsedRealtime()-p.getLastPositionUpdateTime())*p.getPlaybackSpeed());
            JSONObject o=new JSONObject().put("title",d.getString(MediaMetadata.METADATA_KEY_TITLE))
                .put("artist",d.getString(MediaMetadata.METADATA_KEY_ARTIST))
                .put("dur",d.getLong(MediaMetadata.METADATA_KEY_DURATION)).put("pos",pos).put("playing",on);
            Bitmap b=d.getBitmap(MediaMetadata.METADATA_KEY_ALBUM_ART);
            if(b==null)b=d.getBitmap(MediaMetadata.METADATA_KEY_ART);
            if(b!=null){
                ByteArrayOutputStream out=new ByteArrayOutputStream();
                Bitmap.createScaledBitmap(b,300,300,true).compress(Bitmap.CompressFormat.JPEG,80,out);
                o.put("art","data:image/jpeg;base64,"+Base64.encodeToString(out.toByteArray(),Base64.NO_WRAP));
            }
            return o.toString();
        }catch(Exception e){return "{}";}
    }
    static void control(Context c,String what,long ms){
        Spotify.cancelRetry();
        MediaController m=find(c,null);
        if(m==null)return;
        MediaController.TransportControls t=m.getTransportControls();
        if(what.equals("seek"))t.seekTo(Math.max(0,ms));
        else if(what.equals("prev"))t.skipToPrevious();
        else t.skipToNext();
    }
}
