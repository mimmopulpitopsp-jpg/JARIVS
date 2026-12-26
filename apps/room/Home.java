package it.marklviii.stanza;

import android.Manifest;
import android.app.Activity;
import android.app.AlertDialog;
import android.content.*;
import android.content.pm.PackageManager;
import android.database.Cursor;
import android.graphics.*;
import android.graphics.drawable.GradientDrawable;
import android.media.*;
import android.net.Uri;
import android.os.*;
import android.provider.OpenableColumns;
import android.text.InputType;
import android.view.*;
import android.view.WindowManager;
import android.widget.*;
import java.io.*;
import java.util.ArrayList;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.Locale;
import java.util.List;
import java.util.Map;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import org.vosk.Recognizer;

public final class Home extends Activity {
    private static final int PICK_FILE = 1001;
    private static final int PICK_MUSIC = 1002;
    private static final int PICK_VIDEO = 1003;
    private final Handler h=new Handler(Looper.getMainLooper());
    private TextView status, info, route, clock, answer, pcStatus, devicesList, haStatus;
    private Button start, btEcho, btSmart, btHa, btnAttach, btnSendPC;
    private Button btnMusic;
    private ImageView imagePreview;
    private LinearLayout column, sectionHost, navBar;
    private final Map<String,LinearLayout> sections=new LinkedHashMap<>();
    private final Map<String,TextView> tabs=new LinkedHashMap<>();
    private Uri selectedUri;
    private String selectedName;
    private MediaPlayer musicPlayer;
    private boolean testing;
    private int d(int n){return Math.round(n*getResources().getDisplayMetrics().density);}
    private GradientDrawable rounded(int color,int radius){
        GradientDrawable bg=new GradientDrawable();
        bg.setCornerRadius(d(radius));bg.setColor(color);
        return bg;
    }
    private TextView label(String value,int size,int color){
        TextView t=new TextView(this);
        t.setText(value);t.setTextColor(color);t.setTextSize(size);
        t.setTypeface(Typeface.MONOSPACE);
        t.setPadding(0,d(10),0,d(10));
        column.addView(t);
        return t;
    }
    private Button button(String text,boolean primary,View.OnClickListener tap){
        Button b=new Button(this);
        b.setBackground(rounded(primary?0xff00a8ff:0xff152c40,12));
        b.setText(text);b.setAllCaps(false);b.setTextSize(16);
        b.setTextColor(primary?0xff00121f:0xffb7edf7);
        b.setOnClickListener(tap);
        LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(-1,d(62));
        lp.topMargin=d(14);column.addView(b,lp);return b;
    }
    private LinearLayout newSection(String key,String title){
        LinearLayout card=new LinearLayout(this);
        card.setOrientation(LinearLayout.VERTICAL);
        card.setPadding(d(18),d(10),d(18),d(18));
        card.setBackground(rounded(0xff0b1622,20));
        LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(-1,-2);
        lp.topMargin=d(10);
        sectionHost.addView(card,lp);
        column=card;
        label(title,20,0xff00d2ff).setTypeface(Typeface.DEFAULT,Typeface.BOLD);
        column=card;
        sections.put(key,card);
        card.setVisibility(View.GONE);
        return card;
    }
    private void addTab(String key,String title){
        TextView tab=new TextView(this);
        tab.setText(title);tab.setTextSize(14);tab.setGravity(Gravity.CENTER);
        tab.setPadding(d(16),d(12),d(16),d(12));
        tab.setTextColor(0xffa4c7df);tab.setBackground(rounded(0xff0b1622,18));
        LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(-2,-2);
        lp.rightMargin=d(8);
        navBar.addView(tab,lp);
        tab.setOnClickListener(v->showSection(key));
        tabs.put(key,tab);
    }
    private void showSection(String key){
        for(Map.Entry<String,LinearLayout> entry:sections.entrySet())
            entry.getValue().setVisibility(entry.getKey().equals(key)?View.VISIBLE:View.GONE);
        for(Map.Entry<String,TextView> entry:tabs.entrySet()){
            boolean selected=entry.getKey().equals(key);
            entry.getValue().setTextColor(selected?0xff00121f:0xffa4c7df);
            entry.getValue().setBackground(rounded(selected?0xff00d2ff:0xff0b1622,18));
        }
    }
    @Override public void onCreate(Bundle b){
        super.onCreate(b);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_DISMISS_KEYGUARD);
        ScrollView scroll=new ScrollView(this);scroll.setBackgroundColor(0xff050a11);
        column=new LinearLayout(this);column.setOrientation(LinearLayout.VERTICAL);
        column.setPadding(d(20),d(24),d(20),d(32));scroll.addView(column);
        setContentView(scroll);
        TextView brand=label("J A R V I S   /   S T A N Z A",16,0xff00d2ff);
        brand.setTypeface(Typeface.DEFAULT,Typeface.BOLD);
        status=label("In pausa",30,Color.WHITE);
        pcStatus=label("PC: collegamento automatico…",15,0xff71e4cc);
        clock=label("",18,0xff71e4cc);
        route=label("",15,0xffa4c7df);
        answer=label("",22,0xffe6f4ff);
        answer.setVisibility(View.GONE);
        info=label("Il microfono del telefono è indipendente da quello del PC.",14,0xff71e4cc);
        HorizontalScrollView tabsScroll=new HorizontalScrollView(this);
        tabsScroll.setHorizontalScrollBarEnabled(false);
        navBar=new LinearLayout(this);navBar.setOrientation(LinearLayout.HORIZONTAL);
        tabsScroll.addView(navBar);
        column.addView(tabsScroll);
        sectionHost=new LinearLayout(this);sectionHost.setOrientation(LinearLayout.VERTICAL);
        column.addView(sectionHost);
        addTab("home","Inizio");
        addTab("echo","Echo Dot");
        addTab("smart","Casa");
        addTab("files","File");

        newSection("home","Voce e stato");
        start=button("Avvia microfono",true,v->{
            if(Voice.running){
                getSharedPreferences("service",0).edit().putBoolean("resume",false).apply();
                stopService(new Intent(this,Voice.class));return;
            }
            if(checkSelfPermission(Manifest.permission.RECORD_AUDIO)!=PackageManager.PERMISSION_GRANTED){
                requestPermissions(Build.VERSION.SDK_INT>=33?new String[]{Manifest.permission.RECORD_AUDIO,
                    Manifest.permission.POST_NOTIFICATIONS}:new String[]{Manifest.permission.RECORD_AUDIO},10);
            }else begin();
        });
        label("Di’ «Jarvis», attendi la vibrazione e fai la tua richiesta.",15,0xffcee0f4);
        label("Esempi: «Che ore sono?» · «Prendi nota comprare il latte» · «Accendi il computer»",14,0xffa4c7df);

        newSection("echo","Riproduzione e contenuti");
        label("La riproduzione usa l’uscita multimediale Bluetooth selezionata sul Samsung.",14,0xffa4c7df);
        btEcho=button("Collega Echo Dot (Bluetooth)",false,v->{
            info.setText("Apri Impostazioni → Bluetooth e associa Echo Dot.");
            startActivity(new Intent(android.provider.Settings.ACTION_BLUETOOTH_SETTINGS));
        });
        btnMusic=button("🎵 Seleziona musica",false,v->pickMedia(PICK_MUSIC,"audio/*"));
        button("⏯ Riproduci / pausa musica",false,v->toggleMusic());
        button("⏹ Ferma musica",false,v->stopMusic());
        button("▶️ Scegli video",false,v->pickMedia(PICK_VIDEO,"video/*"));
        button("🍳 Ricette",false,v->showRecipes());
        button("💰 Prezzi",false,v->showPrices());

        newSection("smart","Casa intelligente");
        devicesList=label("Dispositivi: nessuno configurato",14,0xffa4c7df);
        haStatus=label("Home Assistant: non configurato",14,0xffa4c7df);
        btSmart=button("Aggiungi dispositivo smart",false,v->showAddDeviceDialog());
        btHa=button("Configura Home Assistant",false,v->showHaConfigDialog());

        newSection("files","Invio al PC");
        label("Seleziona una foto o un file: verrà trasferito in modo sicuro al PC abbinato.",14,0xffa4c7df);
        btnAttach=button("📎 Allega foto / file",false,v->pickFile());
        imagePreview=new ImageView(this);
        imagePreview.setLayoutParams(new LinearLayout.LayoutParams(-1,d(220)));
        imagePreview.setScaleType(ImageView.ScaleType.CENTER_INSIDE);
        imagePreview.setBackground(rounded(0xff152c40,12));
        column.addView(imagePreview);
        imagePreview.setVisibility(View.GONE);
        btnSendPC=button("Invia al PC",true,v->sendFileToPC());
        btnSendPC.setVisibility(View.GONE);
        showSection("home");
        try{RoomMemory.start(this);}catch(Exception ignored){}
        keepPcAlive();
    }
    private void keepPcAlive(){
        new Thread(()->{
            while(!isFinishing() && !isDestroyed()){
                try{
                    File pc=Link.external(this,"pc.json");
                    if(pc.isFile()){
                        try(javax.net.ssl.SSLSocket s=Link.connect(this,false)){
                            h.post(()->pcStatus.setText("PC collegato"));
                        }catch(Exception e){
                            h.post(()->pcStatus.setText("PC: non raggiunto · "+e.getMessage()));
                        }
                    }else{
                        h.post(()->pcStatus.setText("PC: abbina via USB (pair.py)"));
                    }
                }catch(Exception ignored){}
                try{Thread.sleep(20000);}catch(InterruptedException e){break;}
            }
        },"JarvisPcKeepAlive").start();
    }
    private void showAnswer(String text){
        h.post(()->{
            answer.setText(text);
            answer.setVisibility(text==null||text.isEmpty()?View.GONE:View.VISIBLE);
        });
    }
    private void stateUI(String text){
        h.post(()->status.setText(text));
    }
    private void sayLocal(String text){
        new Thread(()->{
            try{
                showAnswer(text);
                sayTts(text);
            }catch(Exception e){
                h.post(()->info.setText("Sintesi vocale non disponibile: "+e.getMessage()));
            }
        },"JarvisSayLocal").start();
    }
    private void sayTts(String text) throws Exception {
        CountDownLatch initialized=new CountDownLatch(1);
        CountDownLatch completed=new CountDownLatch(1);
        int[] initResult={android.speech.tts.TextToSpeech.ERROR};
        android.speech.tts.TextToSpeech tts=new android.speech.tts.TextToSpeech(
            this,result->{initResult[0]=result;initialized.countDown();});
        if(!initialized.await(8,TimeUnit.SECONDS)){
            tts.shutdown();
            throw new IOException("Inizializzazione TTS scaduta");
        }
        if(initResult[0]!=android.speech.tts.TextToSpeech.SUCCESS
            || tts.setLanguage(Brain.IT)<android.speech.tts.TextToSpeech.LANG_AVAILABLE){
            tts.shutdown();
            throw new IOException("Voce italiana non disponibile");
        }
        tts.setPitch(1.0f);
        tts.setSpeechRate(1.0f);
        tts.setAudioAttributes(Voice.media());
        tts.setOnUtteranceProgressListener(new android.speech.tts.UtteranceProgressListener(){
            public void onStart(String id){}
            public void onDone(String id){completed.countDown();}
            public void onError(String id){completed.countDown();}
        });
        int result=tts.speak(text,android.speech.tts.TextToSpeech.QUEUE_FLUSH,null,"jarvis-local");
        if(result!=android.speech.tts.TextToSpeech.SUCCESS){
            tts.shutdown();
            throw new IOException("Sintesi vocale non avviata");
        }
        completed.await(45,TimeUnit.SECONDS);
        tts.shutdown();
    }
    private void pickFile(){
        pickMedia(PICK_FILE,"*/*");
    }
    private void pickMedia(int request,String mime){
        Intent intent=new Intent(Intent.ACTION_OPEN_DOCUMENT);
        intent.addCategory(Intent.CATEGORY_OPENABLE);
        intent.setType(mime);
        startActivityForResult(intent,request);
    }
    @Override protected void onActivityResult(int req,int res,Intent data){
        super.onActivityResult(req,res,data);
        if(res!=RESULT_OK || data==null)return;
        if(req==PICK_MUSIC || req==PICK_VIDEO){
            Uri uri=data.getData();
            if(uri==null)return;
            try{
                getContentResolver().takePersistableUriPermission(uri,Intent.FLAG_GRANT_READ_URI_PERMISSION);
                if(req==PICK_MUSIC)playMusic(uri);else playVideo(uri);
            }catch(Exception e){
                info.setText("Apertura file multimediale fallita: "+e.getMessage());
            }
            return;
        }
        if(req!=PICK_FILE)return;
        selectedUri=data.getData();
        if(selectedUri==null)return;
        try{
            getContentResolver().takePersistableUriPermission(
                selectedUri,Intent.FLAG_GRANT_READ_URI_PERMISSION);
            ContentResolver cr=getContentResolver();
            String name=null;
            try(Cursor c=cr.query(selectedUri,new String[]{OpenableColumns.DISPLAY_NAME},null,null,null)){
                if(c!=null && c.moveToFirst())name=c.getString(0);
            }
            final String displayName=name;
            selectedName=displayName;
            Bitmap bm=null;
            String mime=cr.getType(selectedUri);
            if(mime!=null && mime.startsWith("image/")){
                BitmapFactory.Options bounds=new BitmapFactory.Options();
                bounds.inJustDecodeBounds=true;
                try(InputStream is=cr.openInputStream(selectedUri)){
                    if(is!=null)BitmapFactory.decodeStream(is,null,bounds);
                }
                BitmapFactory.Options scaled=new BitmapFactory.Options();
                int sample=1;
                while(bounds.outWidth/sample>900 || bounds.outHeight/sample>900)sample*=2;
                scaled.inSampleSize=sample;
                try(InputStream is=cr.openInputStream(selectedUri)){
                    if(is!=null)bm=BitmapFactory.decodeStream(is,null,scaled);
                }
            }
            final Bitmap preview=bm;
            h.post(()->{
                imagePreview.setImageBitmap(preview);
                imagePreview.setVisibility(View.VISIBLE);
                btnSendPC.setVisibility(View.VISIBLE);
                info.setText("File selezionato: "+(displayName!=null?displayName:""));
            });
        }catch(Exception e){
            h.post(()->info.setText("Errore selezione file: "+e.getMessage()));
        }
    }
    private void sendFileToPC(){
        if(selectedUri==null){info.setText("Nessun file selezionato.");return;}
        final Uri fileUri=selectedUri;
        final String fileName=selectedName;
        btnSendPC.setEnabled(false);
        btnAttach.setEnabled(false);
        new Thread(()->{
            try{
                try(javax.net.ssl.SSLSocket socket=Link.connect(this,3,8003);
                    DataOutputStream dout=new DataOutputStream(socket.getOutputStream());
                    InputStream is=getContentResolver().openInputStream(fileUri)){
                    socket.setSoTimeout(600000);
                    if(is==null)throw new IOException("File non leggibile");
                    byte[] nameBytes=(fileName!=null?fileName:"file").getBytes("UTF-8");
                    dout.writeByte(0x03); // file marker
                    dout.writeInt(nameBytes.length);dout.write(nameBytes);
                    long total=0;
                    byte[] buf=new byte[16384];int n;
                    while((n=is.read(buf))>0){
                        dout.writeInt(n);dout.write(buf,0,n);total+=n;
                    }
                    dout.writeInt(0); // end marker
                    dout.flush();
                    int ack=socket.getInputStream().read();
                    if(ack=='E')throw new IOException("Il PC ha rifiutato il file (limite 500 MB o dati non validi)");
                    if(ack!='K')throw new IOException("Il PC non ha confermato il trasferimento");
                    final long sent=total;
                    h.post(()->{
                        info.setText("File caricato sul PC ("+sent+" byte).");
                        btnSendPC.setVisibility(View.GONE);
                        btnAttach.setEnabled(true);
                        imagePreview.setVisibility(View.GONE);
                        selectedUri=null;
                        selectedName=null;
                    });
                }
            }catch(Exception e){
                h.post(()->{
                    info.setText("Invio fallito: "+Link.error(e));
                    btnSendPC.setEnabled(true);
                    btnAttach.setEnabled(true);
                });
            }
        },"JarvisSendFile").start();
    }
    private void playMusic(Uri uri) throws IOException {
        stopMusic();
        MediaPlayer player=new MediaPlayer();
        musicPlayer=player;
        player.setAudioAttributes(new AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_MEDIA)
            .setContentType(AudioAttributes.CONTENT_TYPE_MUSIC).build());
        player.setDataSource(this,uri);
        player.setOnPreparedListener(mp->{
            if(musicPlayer!=mp){mp.release();return;}
            mp.start();
            stateUI("Musica in riproduzione · uscita multimediale Bluetooth");
            btnMusic.setText("🎵 Cambia brano");
        });
        player.setOnCompletionListener(mp->{
            if(musicPlayer==mp){
                mp.release();musicPlayer=null;btnMusic.setText("🎵 Seleziona musica");
                stateUI("Musica terminata");
            }
        });
        player.setOnErrorListener((mp,what,extra)->{
            if(musicPlayer==mp){
                mp.release();musicPlayer=null;btnMusic.setText("🎵 Seleziona musica");
            }
            h.post(()->info.setText("Impossibile riprodurre il file audio."));
            return true;
        });
        player.prepareAsync();
        info.setText("Caricamento brano…");
    }
    private void toggleMusic(){
        if(musicPlayer==null){pickMedia(PICK_MUSIC,"audio/*");return;}
        if(musicPlayer.isPlaying()){
            musicPlayer.pause();stateUI("Musica in pausa");return;
        }
        musicPlayer.start();stateUI("Musica in riproduzione · uscita multimediale Bluetooth");
    }
    private void stopMusic(){
        if(musicPlayer==null)return;
        musicPlayer.release();musicPlayer=null;
        if(btnMusic!=null)btnMusic.setText("🎵 Seleziona musica");
    }
    private void playVideo(Uri uri){
        stopMusic();
        VideoView video=new VideoView(this);
        video.setAudioAttributes(new AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_MEDIA)
            .setContentType(AudioAttributes.CONTENT_TYPE_MOVIE).build());
        MediaController controls=new MediaController(this);
        controls.setAnchorView(video);
        video.setMediaController(controls);
        video.setOnPreparedListener(MediaPlayer::start);
        video.setOnCompletionListener(mp->stateUI("Video terminato"));
        video.setOnErrorListener((mp,what,extra)->{
            h.post(()->info.setText("Impossibile riprodurre il video selezionato."));
            return true;
        });
        video.setVideoURI(uri);
        AlertDialog dialog=new AlertDialog.Builder(this).setTitle("Video").setView(video)
            .setNegativeButton("Chiudi",null).create();
        dialog.setOnDismissListener(v->video.stopPlayback());
        dialog.show();
        dialog.getWindow().setLayout(-1,d(320));
        stateUI("Video in riproduzione · audio sull’uscita Bluetooth");
    }
    private void showRecipes(){
        Recipe[] recipes={
            new Recipe("Pasta al pomodoro","320 g pasta\n400 g pomodori\n1 spicchio d’aglio\nOlio, basilico e sale",
                "Cuoci la pasta in acqua salata. Rosola l’aglio nell’olio, aggiungi i pomodori e cuoci per 15 minuti. Unisci basilico e pasta scolata."),
            new Recipe("Pollo al curry","500 g pollo\n1 cipolla\n200 ml latte di cocco\n2 cucchiaini curry\nOlio e sale",
                "Rosola la cipolla. Aggiungi il pollo a dadini e cuoci finché dorato. Unisci curry e latte di cocco, poi cuoci a fuoco basso per 15 minuti."),
            new Recipe("Tiramisù","300 g savoiardi\n250 g mascarpone\n2 uova\n60 g zucchero\nCaffè e cacao",
                "Separa le uova e monta i tuorli con lo zucchero. Incorpora il mascarpone e gli albumi montati. Alterna savoiardi bagnati nel caffè e crema; raffredda e spolvera con cacao."),
            new Recipe("Pizza margherita","500 g impasto per pizza\n200 g passata\n200 g mozzarella\nBasilico e olio",
                "Stendi l’impasto e coprilo con passata e un filo d’olio. Cuoci in forno preriscaldato a 250 °C per circa 8 minuti. Aggiungi mozzarella e basilico e termina la cottura.")
        };
        String[] names=new String[recipes.length];
        for(int i=0;i<recipes.length;i++)names[i]=recipes[i].name;
        new AlertDialog.Builder(this).setTitle("Ricette").setItems(names,(dialog,which)->{
            Recipe recipe=recipes[which];
            String details="Ingredienti\n"+recipe.ingredients+"\n\nPreparazione\n"+recipe.steps;
            new AlertDialog.Builder(this).setTitle(recipe.name).setMessage(details)
                .setPositiveButton("Leggi",(d,w)->sayLocal(recipe.name+". Ingredienti: "+recipe.ingredients
                    +". Preparazione: "+recipe.steps))
                .setNegativeButton("Chiudi",null).show();
        }).show();
    }
    private void showPrices(){
        Map<String,?> entries=getSharedPreferences("prices",0).getAll();
        ArrayList<String> keys=new ArrayList<>(entries.keySet());
        Collections.sort(keys,Collections.reverseOrder());
        StringBuilder list=new StringBuilder();
        for(String key:keys){
            Object value=entries.get(key);
            if(value instanceof String)list.append("• ").append(value).append('\n');
        }
        if(list.length()==0)list.append("Nessun prezzo salvato.");
        new AlertDialog.Builder(this).setTitle("Prezzi salvati").setMessage(list.toString())
            .setPositiveButton("Aggiungi",(dialog,which)->addPrice())
            .setNeutralButton("Svuota",(dialog,which)->new AlertDialog.Builder(this)
                .setMessage("Eliminare tutti i prezzi salvati?")
                .setPositiveButton("Elimina",(d,w)->{
                    getSharedPreferences("prices",0).edit().clear().apply();
                    showPrices();
                }).setNegativeButton("Annulla",null).show())
            .setNegativeButton("Chiudi",null).show();
    }
    private void addPrice(){
        EditText input=new EditText(this);
        input.setHint("Prodotto e prezzo (es. Latte 1 L — 1,49 €)");
        input.setInputType(InputType.TYPE_CLASS_TEXT);
        new AlertDialog.Builder(this).setTitle("Aggiungi prezzo").setView(input)
            .setPositiveButton("Salva",(dialog,which)->{
                String value=input.getText().toString().trim();
                if(value.isEmpty()){info.setText("Inserisci un prodotto o prezzo.");return;}
                getSharedPreferences("prices",0).edit()
                    .putString("price_"+System.currentTimeMillis(),value).apply();
                stateUI("Prezzo salvato");
                showPrices();
            }).setNegativeButton("Annulla",null).show();
    }
    private static final class Recipe {
        final String name,ingredients,steps;
        Recipe(String name,String ingredients,String steps){
            this.name=name;this.ingredients=ingredients;this.steps=steps;
        }
    }
    private void showHaConfigDialog(){
        LinearLayout form=new LinearLayout(this);
        form.setOrientation(LinearLayout.VERTICAL);
        form.setPadding(d(16),d(16),d(16),d(16));
        final EditText etHost=new EditText(this);etHost.setHint("Host (es. 192.168.1.50)");
        final EditText etPort=new EditText(this);etPort.setHint("Porta (8123)");etPort.setInputType(InputType.TYPE_CLASS_NUMBER);
        final EditText etTok=new EditText(this);etTok.setHint("Token lunga durata HA");
        for(EditText e:new EditText[]{etHost,etPort,etTok}){e.setTextSize(16);form.addView(e);}
        String[] cfg=HomeAssistant.loadHaConfig(this);
        etHost.setText(cfg[0]);etPort.setText(cfg[1]);etTok.setText(cfg[2]);
        new AlertDialog.Builder(this)
            .setTitle("Configura Home Assistant")
            .setView(form)
            .setPositiveButton("Salva",(dialog,which)->{
                String host=etHost.getText().toString().trim();
                String portS=etPort.getText().toString().trim();
                String tok=etTok.getText().toString().trim();
                int port;
                try{
                    HomeAssistant.requirePrivateLanHost(host);
                    port=Integer.parseInt(portS);
                    if(port<1 || port>65535)throw new NumberFormatException();
                }catch(IOException | NumberFormatException e){
                    info.setText("Inserisci un IP privato della LAN e una porta valida.");
                    return;
                }
                if(tok.isEmpty()){info.setText("Il token Home Assistant è obbligatorio.");return;}
                HomeAssistant.saveHaConfig(this,host,port,tok);
                info.setText("Home Assistant configurato.");
                render.run();
            })
            .setNegativeButton("Annulla",null)
            .show();
    }
    private void showAddDeviceDialog(){
        LinearLayout form=new LinearLayout(this);
        form.setOrientation(LinearLayout.VERTICAL);
        form.setPadding(d(16),d(16),d(16),d(16));
        final EditText etName=new EditText(this);etName.setHint("Nome (es. Luce salotto)");
        final EditText etHost=new EditText(this);etHost.setHint("Indirizzo IP (es. 192.168.1.42)");
        final EditText etPort=new EditText(this);etPort.setHint("Porta (es. 80)");etPort.setInputType(InputType.TYPE_CLASS_NUMBER);
        final EditText etOn=new EditText(this);etOn.setHint("Percorso ACCESO (es. /on)");
        final EditText etOff=new EditText(this);etOff.setHint("Percorso SPENTO (es. /off)");
        final EditText etHa=new EditText(this);etHa.setHint("Entity ID HA (opzionale, es. switch.luce)");
        for(EditText e:new EditText[]{etName,etHost,etPort,etOn,etOff,etHa}){e.setTextSize(16);form.addView(e);}
        new AlertDialog.Builder(this)
            .setTitle("Nuovo dispositivo smart")
            .setView(form)
            .setPositiveButton("Salva",(dialog,which)->{
                String name=etName.getText().toString().trim();
                String host=etHost.getText().toString().trim();
                String portS=etPort.getText().toString().trim();
                String pathOn=etOn.getText().toString().trim();
                String pathOff=etOff.getText().toString().trim();
                String ha=etHa.getText().toString().trim();
                if(name.isEmpty()||host.isEmpty()||portS.isEmpty()){
                    info.setText("Compila nome, indirizzo e porta.");
                    return;
                }
                int port;
                try{
                    HomeAssistant.requirePrivateLanHost(host);
                    port=Integer.parseInt(portS);
                    if(port<1 || port>65535)throw new NumberFormatException();
                }catch(IOException | NumberFormatException e){
                    info.setText("Inserisci un IP privato della LAN e una porta valida.");
                    return;
                }
                if(!pathOn.startsWith("/"))pathOn="/"+pathOn;
                if(!pathOff.startsWith("/"))pathOff="/"+pathOff;
                String id=java.util.UUID.randomUUID().toString().replace("-","").substring(0,12);
                try{
                    SmartDevice sd=new SmartDevice(id,name,host,port,pathOn,pathOff,"http",ha);
                    HomeAssistant.saveDevice(this,sd);
                    info.setText("Dispositivo «"+name+"» salvato. Di’ «accendi "+name+"» o «spegni "+name+"».");
                }catch(Exception e){
                    info.setText("Errore salvataggio: "+e.getMessage());
                }
            })
            .setNegativeButton("Annulla",null)
            .show();
    }
    private void testDevice(final String id){
        new Thread(()->{
            try{
                HomeAssistant.turnOn(this,id);
                h.post(()->info.setText("Dispositivo acceso (test OK)."));
            }catch(Exception e){
                h.post(()->info.setText("Test fallito: "+e.getMessage()));
            }
        },"SmartDeviceTest").start();
    }
    @Override public void onRequestPermissionsResult(int code,String[] p,int[] grant){
        if(grant.length>0&&grant[0]==PackageManager.PERMISSION_GRANTED)begin();
        else info.setText("Consenti il microfono nelle impostazioni dell’app.");
    }
    private void begin(){startForegroundService(new Intent(this,Voice.class));}
    @Override protected void onDestroy(){
        stopMusic();
        super.onDestroy();
    }
    private final Runnable render=new Runnable(){
        public void run(){
            status.setText(Voice.status);
            clock.setVisibility(SystemClock.elapsedRealtime()<Voice.captionUntil?View.VISIBLE:View.GONE);
            clock.setText(Voice.caption);
            start.setText(Voice.running?"Ferma microfono":"Avvia microfono");
            String bt=null;
            for(AudioDeviceInfo a:getSystemService(AudioManager.class).getDevices(AudioManager.GET_DEVICES_OUTPUTS))
                if(a.getType()==AudioDeviceInfo.TYPE_BLUETOOTH_A2DP)bt=a.getProductName().toString();
            route.setText(bt!=null?"Echo: "+bt+" · audio sull’Echo Dot":"Audio telefono · Collega Echo via Bluetooth");
            try{
                List<SmartDevice> devs=HomeAssistant.listDevices(Home.this);
                if(devs.isEmpty()){
                    devicesList.setText("Dispositivi: nessuno configurato");
                }else{
                    StringBuilder sb=new StringBuilder("Dispositivi: ");
                    for(int i=0;i<devs.size();i++){
                        if(i>0)sb.append(" · ");
                        sb.append(devs.get(i).name);
                    }
                    devicesList.setText(sb.toString());
                }
            }catch(Exception ignored){
                devicesList.setText("Dispositivi: errore lettura");
            }
            try{
                haStatus.setText(HomeAssistant.haConfigured(Home.this)
                    ?"Home Assistant: configurato"
                    :"Home Assistant: non configurato");
            }catch(Exception ignored){
                haStatus.setText("Home Assistant: errore");
            }
            h.postDelayed(this,450);
        }
    };
    @Override public void onResume(){
        super.onResume();Voice.onAnswer=this::setAnswer;render.run();
        if(!Voice.running && getSharedPreferences("service",0).getBoolean("resume",true)
            && checkSelfPermission(Manifest.permission.RECORD_AUDIO)==PackageManager.PERMISSION_GRANTED)begin();
    }
    @Override public void onPause(){Voice.onAnswer=null;h.removeCallbacks(render);super.onPause();}
    public void setAnswer(String text){showAnswer(text);}
    private void check(boolean test){
        if(testing)return;
        testing=true;
        info.setText("Verifica in corso…");
        new Thread(()->{
            String result="";
            try{
                Link.identity(this);Brain.store(this);
                Voice.model(this,true);Voice.model(this,false);
                result="Modelli vocali pronti";
                if(test){
                    File sample=Link.external(this,"wake.pcm");
                    if(sample.isFile()){
                        try(Recognizer rec=new Recognizer(Voice.model(this,true),16000,Voice.GRAMMAR);
                            InputStream input=new FileInputStream(sample)){
                            byte[] buf=new byte[1280];int n;boolean detected=false;
                            while((n=input.read(buf))>0)if(Voice.heard(rec,buf,n)){detected=true;break;}
                            result+=detected?" · Nome OK":" · Nome da verificare";
                        }
                        sample.delete();
                    }
                }
                try{
                    Brain.apiKey(this);
                    if(test){
                        String time=ClockReply.now();
                        String spoken=Charon.speak(this,time,true,true);
                        android.util.Log.i("Stanza","Test ora · "+ClockReply.sameTime(time,spoken));
                    }
                    result+=test?" · Charon OK":" · Charon configurato";
                }catch(Exception e){
                    result+=e instanceof java.nio.file.NoSuchFileException?" · Configurazione USB necessaria":
                        " · Gemini da verificare";
                    android.util.Log.i("Stanza", "AI "+e.getClass().getSimpleName()+
                        (e.getClass()==IOException.class?" "+e.getMessage():""));
                }
                if(test)try(javax.net.ssl.SSLSocket s=Link.connect(this,false)){result+=" · PC online";}
                    catch(Exception e){result+=" · PC non disponibile";}
            }catch(Throwable e){result="Verifica fallita · "+e.getClass().getSimpleName();}
            final String message=result;
            android.util.Log.i("Stanza",message);
            h.post(()->{info.setText(message);testing=false;});
        }).start();
    }
}
