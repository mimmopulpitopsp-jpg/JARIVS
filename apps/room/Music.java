package it.marklviii.stanza;

import android.content.*;
import android.media.*;
import android.view.KeyEvent;
import java.io.*;
import java.net.*;
import org.json.*;

/** Radio online gratuite (radio-browser.info) e Spotify. Chiamare play/command fuori dal thread UI. */
final class Music {
    static volatile String title="";
    static volatile boolean playing=false;
    private static MediaPlayer player;
    private static int request=0;
    static volatile boolean echo=false;

    /** Uscita della radio: Echo (Bluetooth) oppure altoparlante del telefono. */
    private static void route(Context c){
        if(player==null)return;
        int wanted=echo?AudioDeviceInfo.TYPE_BLUETOOTH_A2DP:AudioDeviceInfo.TYPE_BUILTIN_SPEAKER;
        for(AudioDeviceInfo d:c.getSystemService(AudioManager.class).getDevices(AudioManager.GET_DEVICES_OUTPUTS))
            if(d.getType()==wanted){player.setPreferredDevice(d);return;}
    }
    static synchronized String output(Context c,boolean toEcho){
        echo=toEcho;route(c);
        if(player!=null||title.isEmpty())return toEcho?"Musica sull'Echo Dot.":"Musica sul telefono.";
        try{c.startActivity(new Intent(android.provider.Settings.ACTION_BLUETOOTH_SETTINGS).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));}
        catch(Exception ignored){}
        return "Per Spotify scegli l'uscita dal Bluetooth del telefono.";
    }
    static String song(Context c,String query){
        return Spotify.request(c,query,false);
    }

    static String radio(Context c,String query) throws Exception {
        Spotify.cancelRetry();
        int mine;
        synchronized(Music.class){mine=++request;}
        String base="https://all.api.radio-browser.info/json/stations/search?hidebroken=true&order=clickcount&reverse=true&limit=1&countrycode=IT&";
        String q=URLEncoder.encode(query.trim(),"UTF-8");
        JSONArray found=get(base+"name="+q);
        if(found.length()==0)found=get(base.replace("countrycode=IT&","")+"tag="+q);
        if(found.length()==0)return "Non ho trovato radio per "+query+".";
        JSONObject s=found.getJSONObject(0);
        synchronized(Music.class){
            if(mine!=request)return "Va bene.";
            release();
            final MediaPlayer p=new MediaPlayer();
            player=p;
            p.setAudioAttributes(Voice.media());
            p.setDataSource(s.getString("url_resolved"));
            route(c);
            p.setOnPreparedListener(x->{synchronized(Music.class){if(player==p){p.start();playing=true;}}});
            p.setOnErrorListener((x,a,b)->{playing=false;title="Stazione non disponibile";return true;});
            title=s.getString("name").trim();
            p.prepareAsync();
        }
        return "Metto "+title+".";
    }
    private static JSONArray get(String url) throws Exception {
        HttpURLConnection h=(HttpURLConnection)new URL(url).openConnection();
        h.setConnectTimeout(6000);h.setReadTimeout(6000);
        h.setRequestProperty("User-Agent","JarvisStanza/1.6");
        try(InputStream in=h.getInputStream();ByteArrayOutputStream out=new ByteArrayOutputStream()){
            byte[] b=new byte[8192];int n;
            while((n=in.read(b))>0)out.write(b,0,n);
            return new JSONArray(out.toString("UTF-8"));
        }
    }
    private static void key(Context c,int code){
        AudioManager a=c.getSystemService(AudioManager.class);
        a.dispatchMediaKeyEvent(new KeyEvent(KeyEvent.ACTION_DOWN,code));
        a.dispatchMediaKeyEvent(new KeyEvent(KeyEvent.ACTION_UP,code));
    }
    static synchronized void toggle(Context c){
        Spotify.cancelRetry();
        if(player==null){key(c,KeyEvent.KEYCODE_MEDIA_PLAY_PAUSE);return;}
        try{
            if(player.isPlaying()){player.pause();playing=false;}else{player.start();playing=true;}
        }catch(IllegalStateException ignored){}
    }
    static void next(Context c){Spotify.cancelRetry();key(c,KeyEvent.KEYCODE_MEDIA_NEXT);}
    private static void release(){
        if(player!=null){player.release();player=null;}
        playing=false;title="";
    }
    static synchronized void stop(){Spotify.cancelRetry();request++;release();}

    /** Restituisce la risposta parlata, oppure null se non è un comando musicale. */
    static String command(Context c,String q){
        String t=q.toLowerCase(Brain.IT).trim().replaceAll("[?!.]+$","");
        try{
            if(t.matches("((metti|manda|sposta) )?(la )?(musica |audio )?(su|sull.|dall.|da) ?echo( dot)?"))return output(c,true);
            if(t.matches("((metti|manda|sposta) )?(la )?(musica |audio )?(sul|dal) telefono"))return output(c,false);
            if(t.matches("(metti )?(in )?pausa( la musica| spotify| il video)?|riprendi( la musica| spotify| il video)?|ferma (spotify|il video)")){
                Spotify.cancelRetry();
                boolean resume=t.startsWith("riprendi");
                if(t.endsWith("spotify")){
                    android.media.session.MediaController session=NowPlaying.find(c,Spotify.APP);
                    if(session!=null){
                        if(resume)session.getTransportControls().play();else session.getTransportControls().pause();
                        return "Ok.";
                    }
                    if(resume)return song(c,"");
                }
                if(player==null)key(c,resume?KeyEvent.KEYCODE_MEDIA_PLAY:KeyEvent.KEYCODE_MEDIA_PAUSE);
                else if(playing!=resume)toggle(c);
                return "Ok.";
            }
            if(t.matches("(ferma|stop|spegni) (la )?(musica|radio)")){
                Spotify.cancelRetry();
                if(player==null)key(c,KeyEvent.KEYCODE_MEDIA_PAUSE);else stop();
                return "Musica ferma.";
            }
            if(t.matches("(canzone |brano )?precedente")){
                Spotify.cancelRetry();key(c,KeyEvent.KEYCODE_MEDIA_PREVIOUS);return "Indietro.";
            }
            if(t.matches("(canzone |brano )?(successiv[oa]|avanti|prossim[oa]( canzone)?)")){next(c);return "Avanti.";}
            if(t.matches("(metti|accendi|riproduci) (la )?radio( .+)?")){
                String n=t.replaceAll("^(metti|accendi|riproduci) (la )?radio ?","");
                return radio(c,n.isEmpty()?"pop":n);
            }
            if(t.matches("(metti|mettimi|riproduci|fammi sentire|fammi ascoltare|suona) .+")
                    && !t.matches(".*\\b(timer|sveglia|promemoria|nota|volume|luce|luci)\\b.*")){
                if(t.matches(".+ (su|sull.) ?echo( dot)?"))echo=true;
                String name=t.replaceAll("^(metti|mettimi|riproduci|fammi sentire|fammi ascoltare|suona) (la canzone |il brano )?| (su|con) spotify$| (su|sull.) ?echo( dot)?$","");
                return song(c,name);
            }
        }catch(Exception e){return "Non riesco ad avviare la riproduzione sul telefono.";}
        return null;
    }
}
