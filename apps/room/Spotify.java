package it.marklviii.stanza;

import android.app.SearchManager;
import android.content.Context;
import android.content.Intent;
import android.media.MediaMetadata;
import android.media.session.MediaController;
import android.media.session.PlaybackState;
import android.net.Uri;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.provider.MediaStore;
import java.util.concurrent.atomic.AtomicInteger;

/** Hand playback to the user's Spotify app. Never store a requested title as playing. */
final class Spotify {
    static final String APP="com.spotify.music";
    private static final AtomicInteger generation=new AtomicInteger();
    static volatile String lastQuery="";

    static void cancelRetry(){generation.incrementAndGet();}

    private static boolean launch(Context c,Intent intent){
        try{
            c.startActivity(intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
            return true;
        }catch(android.content.ActivityNotFoundException|SecurityException unavailable){
            return false;
        }
    }

    private static String search(Context c,String query){
        Uri uri=Uri.parse("https://open.spotify.com/").buildUpon().appendPath("search")
            .appendPath(query).build();
        if(query.isEmpty()){
            Intent app=c.getPackageManager().getLaunchIntentForPackage(APP);
            if(app!=null&&launch(c,app))return "Apro Spotify.";
        }
        if(launch(c,new Intent(Intent.ACTION_VIEW,uri).setPackage(APP)))
            return "Apro la ricerca su Spotify.";
        if(launch(c,new Intent(Intent.ACTION_VIEW,uri)))
            return "Apro Spotify dal browser.";
        return "Non trovo Spotify né un browser sul telefono.";
    }

    private static String playIntent(Context c,String query){
        Intent intent=new Intent(MediaStore.INTENT_ACTION_MEDIA_PLAY_FROM_SEARCH).setPackage(APP)
            .putExtra(SearchManager.QUERY,query)
            .putExtra(MediaStore.EXTRA_MEDIA_FOCUS,"vnd.android.cursor.item/*");
        if(launch(c,intent))return query.isEmpty()?"Chiedo a Spotify di riprendere la musica.":"Cerco "+query+" su Spotify.";
        return search(c,query);
    }

    private static String track(MediaController controller){
        MediaMetadata data=controller.getMetadata();
        return data==null?"":data.getString(MediaMetadata.METADATA_KEY_TITLE)+"\n"+
            data.getString(MediaMetadata.METADATA_KEY_ARTIST);
    }

    static String request(Context context,String raw,boolean searchOnly){
        Context c=context.getApplicationContext();
        String query=raw.trim();
        if(!searchOnly)Music.stop();
        int id=generation.incrementAndGet();
        lastQuery=query;
        if(searchOnly)return search(c,query);
        MediaController session=NowPlaying.find(c,APP);
        if(session!=null){
            try{
                PlaybackState before=session.getPlaybackState();
                if(query.isEmpty()){
                    session.getTransportControls().play();
                    return "Chiedo a Spotify di riprendere la musica.";
                }
                if(before!=null&&(before.getActions()&PlaybackState.ACTION_PLAY_FROM_SEARCH)!=0){
                    String previous=track(session);
                    session.getTransportControls().playFromSearch(query,Bundle.EMPTY);
                    // Some sessions advertise search but ignore it. Try the app once,
                    // unless another request or a transport control superseded this one.
                    new Handler(Looper.getMainLooper()).postDelayed(()->{
                        if(generation.get()!=id)return;
                        MediaController current=NowPlaying.find(c,APP);
                        if(current!=null){
                            PlaybackState state=current.getPlaybackState();
                            if(state!=null&&(state.getState()==PlaybackState.STATE_BUFFERING||
                                    state.getState()==PlaybackState.STATE_CONNECTING||
                                    (state.getState()==PlaybackState.STATE_PLAYING&&
                                    (!track(current).equals(previous)||before.getState()!=PlaybackState.STATE_PLAYING||
                                     state.getPosition()<before.getPosition()))))return;
                        }
                        if(generation.compareAndSet(id,id+1))playIntent(c,query);
                    },3500);
                    return "Cerco "+query+" su Spotify.";
                }
            }catch(SecurityException|IllegalStateException unavailable){/* use the app below */}
        }
        return playIntent(c,query);
    }
}
