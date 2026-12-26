package it.marklviii.stanza;

import android.app.*;
import android.content.*;
import android.media.*;
import android.os.*;
import android.speech.tts.*;
import java.io.*;
import java.util.Locale;
import java.util.concurrent.*;
import javax.net.ssl.SSLSocket;
import org.json.JSONObject;
import org.vosk.Model;
import org.vosk.Recognizer;

import java.util.function.Consumer;

public final class Voice extends Service {
    static volatile String status="In pausa";
    static volatile String heardText="";
    static volatile long heardAt=0;
    static volatile long wakeAt=0;
    static volatile boolean running=false;
    static volatile Consumer<String> onAnswer;
    static volatile String phase="idle";
    private static volatile float level;
    private static volatile long measuredAt;

    static void meter(byte[] pcm,int offset,int size){
        level=RoomCommand.level(pcm,offset,size);
        measuredAt=SystemClock.elapsedRealtime();
    }
    static float amplitude(){
        return SystemClock.elapsedRealtime()-measuredAt<180?level:0;
    }
    static volatile String caption="";
    static volatile long captionUntil=0;
    static final String GRAMMAR="[\"jarvis\",\"[unk]\"]";
    private volatile boolean active;
    private volatile String stoppedStatus="In pausa";
    private Thread worker;
    private TextToSpeech tts;
    private PowerManager.WakeLock cpu;
    private volatile CountDownLatch spoken;
    private volatile SSLSocket link;
    private final CountDownLatch initialized=new CountDownLatch(1);
    private volatile boolean italian;
    private static Model wake, speech;

    static synchronized Model model(Context c, boolean keyword) throws Exception {
        if (keyword && wake!=null) return wake;
        if (!keyword && speech!=null) return speech;
        String folder=keyword?"vosk":"italian";
        File dir=new File(c.getFilesDir(),folder);
        File stamp=new File(dir,"ready");
        if (!stamp.exists()) {
            unpack(c,folder,dir);
            stamp.createNewFile();
        }
        Model m=new Model(dir.getAbsolutePath());
        if(keyword) wake=m; else speech=m;
        return m;
    }

    private static void unpack(Context c,String path,File dest) throws IOException {
        String[] parts=c.getAssets().list(path);
        if(parts.length==0) {
            try(InputStream in=c.getAssets().open(path); FileOutputStream out=new FileOutputStream(dest)){
                byte[] buf=new byte[65536];
                int n;
                while((n=in.read(buf))!=-1) out.write(buf,0,n);
            }
        } else {
            dest.mkdirs();
            for(String part:parts) unpack(c,path+"/"+part,new File(dest,part));
        }
    }

    static boolean heard(Recognizer rec,byte[] buf,int count) throws Exception {
        boolean end=rec.acceptWaveForm(buf,count);
        String words=new JSONObject(end?rec.getResult():rec.getPartialResult())
            .optString(end?"text":"partial","");
        return words.equals("jarvis") || words.endsWith(" jarvis");
    }

    @Override public IBinder onBind(Intent intent){return null;}

    private Notification notification(String text) {
        PendingIntent open=PendingIntent.getActivity(this,0,new Intent(this,Home.class),PendingIntent.FLAG_IMMUTABLE);
        PendingIntent stop=PendingIntent.getService(this,1,new Intent(this,Voice.class).setAction("STOP"),PendingIntent.FLAG_IMMUTABLE);
        return new Notification.Builder(this,"room").setContentTitle("JARVIS Stanza")
            .setSmallIcon(android.R.drawable.ic_btn_speak_now).setContentText(text)
            .setOngoing(true).setContentIntent(open).addAction(android.R.drawable.ic_media_pause,"Ferma",stop).build();
    }

    private void state(String stage,String value) {
        if(!active)return;
        status=value;
        phase=stage;
        getSystemService(NotificationManager.class).notify(41,notification(value));
    }

    @Override public int onStartCommand(Intent intent,int flags,int id) {
        SharedPreferences prefs=getSharedPreferences("service",0);
        if(intent!=null && "STOP".equals(intent.getAction())) {
            prefs.edit().putBoolean("resume",false).apply();
            stopSelf();return START_NOT_STICKY;
        }
        if(intent==null && !prefs.getBoolean("resume",false)){stopSelf();return START_NOT_STICKY;}
        if(active)return START_STICKY;
        prefs.edit().putBoolean("resume",true).apply();
        getSystemService(NotificationManager.class).createNotificationChannel(
            new NotificationChannel("room","Ascolto locale",NotificationManager.IMPORTANCE_LOW));
        status="Avvio riconoscimento locale…";
        startForeground(41,notification(status));
        active=running=true;
        Alerts.restore(this);
        cpu=getSystemService(PowerManager.class).newWakeLock(PowerManager.PARTIAL_WAKE_LOCK,"jarvis:stanza");
        cpu.acquire();
        tts=new TextToSpeech(this,result->{
            if(result==TextToSpeech.SUCCESS && tts!=null && active){
                italian=tts.setLanguage(Brain.IT)==TextToSpeech.SUCCESS;
                java.util.Set<android.speech.tts.Voice> voices=tts.getVoices();
                boolean italianVoice=false;
                if(voices!=null)for(android.speech.tts.Voice v:voices){
                    if(v.getLocale().getLanguage().equals("it") && !v.isNetworkConnectionRequired()
                        && (v.getFeatures()==null || !v.getFeatures().contains(TextToSpeech.Engine.KEY_FEATURE_NOT_INSTALLED))){
                        tts.setVoice(v);italianVoice=true;break;
                    }
                }
                if(!italianVoice){
                    state("idle","Voce italiana non installata · installa TTS italiano");
                }
                tts.setAudioAttributes(media());
                tts.setOnUtteranceProgressListener(new UtteranceProgressListener(){
                    private boolean pcm16;
                    public void onStart(String s){}
                    @Override public void onBeginSynthesis(String id,int rate,int format,int channels){
                        pcm16=format==AudioFormat.ENCODING_PCM_16BIT;
                    }
                    @Override public void onAudioAvailable(String id,byte[] pcm){
                        if(active && pcm16)meter(pcm,0,pcm.length);
                    }
                    public void onDone(String s){if(spoken!=null)spoken.countDown();}
                    public void onError(String s){onDone(s);}
                });
            }
            initialized.countDown();
        });
        worker=new Thread(this::listen,"JarvisStanza");
        worker.start();
        return START_STICKY;
    }

    static AudioAttributes media(){
        return new AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_MEDIA)
            .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build();
    }

    private void notifyAnswer(String text){
        if(text==null||onAnswer==null)return;
        try{onAnswer.accept(text);}catch(Exception ignored){}
    }

    private void say(String text) throws Exception {
        if(!active)return;
        state("speaking","Risposta dal telefono");
        notifyAnswer(text);
        spoken=new CountDownLatch(1);
        if(tts.speak(text,TextToSpeech.QUEUE_FLUSH,null,"reply")==TextToSpeech.SUCCESS)
            spoken.await(45,TimeUnit.SECONDS);
        Thread.sleep(550);
    }

    private void listen(){
        AudioRecord mic=null;
        String fail=null;
        try(Recognizer gate=new Recognizer(model(this,true),16000,GRAMMAR);
            Recognizer clock=new Recognizer(model(this,false),16000,
                "[\"che ora è\",\"che ore sono\",\"dimmi orario\",\"mi dici che ora è\",\"[unk]\"]");
            Recognizer it=new Recognizer(model(this,false),16000)){
            initialized.await(5,TimeUnit.SECONDS);
            mic=new AudioRecord(MediaRecorder.AudioSource.VOICE_RECOGNITION,16000,
                AudioFormat.CHANNEL_IN_MONO,AudioFormat.ENCODING_PCM_16BIT,64000);
            if(mic.getState()!=AudioRecord.STATE_INITIALIZED)throw new IOException("Microfono non disponibile");
            byte[] buf=new byte[1280];
            byte[][] recent=new byte[9][1280];
            while(active) {
                gate.reset();
                int count=0;
                mic.startRecording();
                state("idle","Di’ «Jarvis»");
                while(active) {
                    int n=read(mic,buf);
                    if(n==buf.length)System.arraycopy(buf,0,recent[count++%recent.length],0,n);
                    if(heard(gate,buf,n))break;
                }
                if(!active)break;
                wakeAt=System.currentTimeMillis();
                state("listening","Ti ascolto");
                startActivity(new android.content.Intent(this,Show.class).addFlags(android.content.Intent.FLAG_ACTIVITY_NEW_TASK|android.content.Intent.FLAG_ACTIVITY_REORDER_TO_FRONT));
                getSystemService(Vibrator.class).vibrate(VibrationEffect.createOneShot(55,100));
                it.reset();
                String q="";
                ByteArrayOutputStream audio=new ByteArrayOutputStream();
                // Preserve the start of a command spoken without a pause after the name.
                for(int i=Math.max(0,count-recent.length);i<count;i++){
                    byte[] frame=recent[i%recent.length];
                    it.acceptWaveForm(frame,frame.length);
                    audio.write(frame);
                }
                for(int i=0;active && i<375;i++){
                    int n=read(mic,buf);
                    meter(buf,0,n);
                    audio.write(buf,0,n);
                    if(it.acceptWaveForm(buf,n)){
                        q=new JSONObject(it.getResult()).optString("text","").trim();
                        if(!q.isEmpty())break;
                    }
                    if(i>=150 && new JSONObject(it.getPartialResult()).optString("partial","").isEmpty())break;
                }
                mic.stop();
                if(!active)break;
                if(q.isEmpty())q=new JSONObject(it.getFinalResult()).optString("text","").trim();
                MediaRequest mediaRequest=MediaRequest.parse(q);
                if(mediaRequest==null && !ClockReply.matches(q) && q.split(" ").length<=5 && !RoomCommand.desktop(q)
                    && !q.contains("nota") && !q.contains("giorno") && !q.contains("ricorda")){
                    clock.reset();
                    byte[] data=audio.toByteArray();
                    clock.acceptWaveForm(data,data.length);
                    String retry=new JSONObject(clock.getFinalResult()).optString("text","").trim();
                    if(retry.matches("(mi dici )?che (ora è|ore sono)"))q=retry;
                }
                if(q.isEmpty())continue;
                heardText=q;heardAt=System.currentTimeMillis();
                if(q.equals("ferma ascolto") || q.equals("smetti di ascoltare")){
                    getSharedPreferences("service",0).edit().putBoolean("resume",false).apply();
                    break;
                }
                state("thinking","Elaboro la richiesta");
                if(mediaRequest!=null){
                    try{
                        String result=mediaRequest.target==MediaRequest.Target.YOUTUBE
                            ?Cook.video(this,mediaRequest.query,!mediaRequest.search)
                            :Spotify.request(this,mediaRequest.query,mediaRequest.search);
                        say(result);
                    }catch(RuntimeException unavailable){
                        say("Non riesco ad aprire l’app sul telefono.");
                    }
                    continue;
                }
                boolean pc=RoomCommand.desktop(q);
                String music=pc?null:Cook.command(this,q);
                if(!pc && music==null)music=Music.command(this,q);
                if(music!=null){say(music);continue;}
                try{
                    desktop(audio.toByteArray());
                    continue;
                }catch(InterruptedException stopped){break;}
                catch(Exception e){
                    if(!active)break;
                    // A request already handed to the PC must never run again locally.
                    if(submitted){
                        say("Ho inviato la richiesta al PC, ma non ho ricevuto conferma.");
                        continue;
                    }
                    if(pc){
                        if(RoomCommand.powerOn(q)){
                            try{say(Brain.local(this,q));continue;}
                            catch(IOException unavailable){/* explain pairing below */}
                        }
                        say(Link.error(e));
                        continue;
                    }
                }
                // Fallback locale solo se il PC è spento o non raggiungibile.
                When timer=When.parse(q,System.currentTimeMillis());
                if(timer!=null && timer.due>0){
                    Alerts.schedule(timer.kind,timer.body,timer.due);
                    say(Alerts.label(timer.kind)+" impostato.");
                    continue;
                }
                // Comandi dispositivi smart diretti (HTTP, PC spento OK).
                String ql = q.toLowerCase(Locale.ITALY);
                boolean on = ql.matches(".*\\b(accendi|attiva|accesa|acceso|on)\\b.*");
                boolean off = ql.matches(".*\\b(spegni|disattiva|spenta|spento|off)\\b.*");
                if(on || off){
                    String nome = ql;
                    nome = nome.replaceAll("\\b(accendi|spegni|attiva|disattiva|accesa|acceso|spenta|spento|on|off|la|le|il|lo|per favore|per piacere)\\b", " ");
                    nome = nome.replaceAll("\\s+", " ").trim();
                    if(!nome.isEmpty()){
                        try{
                            SmartDevice d = HomeAssistant.findByName(this, nome);
                            if(d != null){
                                String res;
                                if(d.haEntity != null && !d.haEntity.isEmpty()){
                                    res = on
                                        ? HomeAssistant.haCallEntity(this,"turn_on",d.haEntity)
                                        : HomeAssistant.haCallEntity(this,"turn_off",d.haEntity);
                                } else {
                                    res = on ? HomeAssistant.turnOn(this, d.id) : HomeAssistant.turnOff(this, d.id);
                                }
                                say(d.name + " · " + res);
                                continue;
                            } else {
                                say("Dispositivo «" + nome + "» non configurato. Aggiungilo dal pulsante Aggiungi dispositivo smart.");
                                continue;
                            }
                        }catch(Exception ex){
                            android.util.Log.w("Stanza","Smart device errore · "+ex.getMessage());
                            say("Errore nel comando al dispositivo " + nome + ".");
                            continue;
                        }
                    }
                }
                state("thinking","Elaborazione sul telefono");
                try{
                    String answer=Brain.local(this,q);
                    if(ClockReply.matches(q)){
                        caption=answer;
                        captionUntil=SystemClock.elapsedRealtime()+15000;
                    }
                    if(answer!=null){
                        say(answer);
                        continue;
                    }
                    String reply=Charon.speak(this,q,false,false);
                    notifyAnswer(reply);
                }catch(InterruptedException stopped){break;}
                catch(Exception unavailable){
                    android.util.Log.w("Stanza","Live non disponibile · "+unavailable.getClass().getSimpleName());
                    if(active)say("Il computer non è raggiungibile. Prova con «computer» oppure riprova più tardi.");
                }
            }
        } catch(Exception e){
            if(active) fail=e instanceof IOException?e.getMessage():"Avvio fallito · "+e.getClass().getSimpleName();
        } finally {
            if(mic!=null)mic.release();
            if(active){
                if(fail!=null)stoppedStatus=fail;
                stopSelf();
            }
        }
    }

    private static int read(AudioRecord mic,byte[] b) throws IOException {
        int n=mic.read(b,0,b.length);
        if(n<=0)throw new IOException("Controlla il microfono");
        return n;
    }

    private volatile boolean submitted;

    private void desktop(byte[] recorded) throws Exception {
        submitted=false;
        state("thinking","Attendo il PC");
        try(SSLSocket s=Link.connect(this,true)){
            link=s;
            if(!active)return;
            submitted=true;
            Thread upload=new Thread(()->{
                try{
                    OutputStream out=s.getOutputStream();
                    byte[] silence=new byte[1280];
                    for(int i=0;active && !s.isClosed();i+=1280){
                        if(i<recorded.length) out.write(recorded,i,Math.min(1280,recorded.length-i));
                        else out.write(silence);
                        Thread.sleep(40);
                    }
                }catch(Exception ignored){}
            });
            upload.start();
            AudioTrack track=new AudioTrack.Builder().setAudioAttributes(media()).setAudioFormat(
                new AudioFormat.Builder().setEncoding(AudioFormat.ENCODING_PCM_16BIT)
                .setChannelMask(AudioFormat.CHANNEL_OUT_MONO).setSampleRate(24000).build())
                .setBufferSizeInBytes(24000).build();
            try {
                track.play();
                DataInputStream in=new DataInputStream(s.getInputStream());
                boolean received=false;
                while(active){
                    int len;
                    try{len=in.readInt();}
                    catch(java.net.SocketTimeoutException e){if(received)break;throw e;}
                    if(len==0){track.pause();track.flush();break;}
                    if(len<0||len>960000)throw new IOException();
                    byte[] chunk=new byte[len];
                    in.readFully(chunk);
                    if(!received){
                        received=true;
                        s.setSoTimeout(2800);
                        state("speaking","Risposta dal PC");
                    }
                    for(int i=0;active && i<len;){
                        int n=track.write(chunk,i,Math.min(1920,len-i));
                        if(n<=0)throw new IOException("Uscita audio non disponibile");
                        meter(chunk,i,n);
                        i+=n;
                    }
                }
            }finally{track.release();upload.interrupt();}
        } finally {link=null;}
    }

    @Override public void onDestroy(){
        active=running=false;
        phase="idle";
        status=stoppedStatus;
        if(worker!=null)worker.interrupt();
        if(link!=null)try{link.close();}catch(IOException ignored){}
        if(tts!=null){tts.stop();tts.shutdown();}
        if(cpu!=null && cpu.isHeld())cpu.release();
        super.onDestroy();
    }
}
