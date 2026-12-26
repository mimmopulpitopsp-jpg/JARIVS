package it.marklviii.stanza;

import android.content.*;
import org.json.*;

/** Ricette guidate, video e timer di cottura. Passo: {testo, minuti di timer}. */
final class Cook {
    private static final Object[][][] BOOK={
        {{"pasta al pomodoro","320 g di pasta, 400 g di pomodori, 1 spicchio d'aglio, olio, basilico, sale"},
         {"Metti a bollire l'acqua salata.",0},{"Rosola l'aglio nell'olio.",2},{"Aggiungi i pomodori e cuoci.",15},{"Cuoci la pasta.",10},{"Scola, unisci al sugo e aggiungi il basilico.",0}},
        {{"pollo al curry","500 g di pollo, 1 cipolla, 200 ml di latte di cocco, 2 cucchiaini di curry, olio, sale"},
         {"Rosola la cipolla.",5},{"Aggiungi il pollo a dadini e doralo.",8},{"Unisci curry e latte di cocco, fuoco basso.",15}},
        {{"tiramisù","300 g di savoiardi, 250 g di mascarpone, 2 uova, 60 g di zucchero, caffè, cacao"},
         {"Separa le uova e monta i tuorli con lo zucchero.",0},{"Incorpora mascarpone e albumi montati.",0},{"Alterna savoiardi nel caffè e crema.",0},{"Lascia in frigo.",120},{"Spolvera con il cacao.",0}},
        {{"pizza margherita","500 g di impasto, 200 g di passata, 200 g di mozzarella, basilico, olio"},
         {"Scalda il forno a 250 gradi.",10},{"Stendi l'impasto con passata e olio.",0},{"Inforna.",8},{"Aggiungi la mozzarella e finisci la cottura.",4},{"Completa con il basilico.",0}}
    };
    private static Object[][] recipe;
    private static int step=0;
    private static long due=0;

    static final String YOUTUBE="com.google.android.youtube";

    static String video(Context c,String query){return video(c,query,false);}

    static String video(Context c,String query,boolean autoplay){
        Spotify.cancelRetry();
        String q=query.trim();
        if(q.isEmpty())return youtube(c,q);
        String id=VideoId.link(q);
        if(id!=null)return watch(c,id)?"Apro il video su YouTube.":youtube(c,q);
        String key=c.getSharedPreferences("widget",0).getString("youtube_api_key","");
        if(!autoplay&&key.trim().isEmpty())return youtube(c,q);
        try{
            c.startActivity(new Intent(c,Video.class).putExtra("query",q)
                .putExtra("autoplay",autoplay).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
            return "Cerco il video su YouTube.";
        }catch(ActivityNotFoundException|SecurityException e){return youtube(c,q);}
    }

    static boolean watch(Context c,String id){
        if(!id.matches("[A-Za-z0-9_-]{11}"))return false;
        android.net.Uri uri=android.net.Uri.parse("https://www.youtube.com/watch?v="+id);
        for(String app:new String[]{YOUTUBE,null}){
            try{
                c.startActivity(new Intent(Intent.ACTION_VIEW,uri).setPackage(app)
                    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
                Music.stop();
                return true;
            }catch(ActivityNotFoundException|SecurityException ignored){}
        }
        return false;
    }

    static String youtube(Context c,String q){
        try{
            Intent intent=q.isEmpty()?c.getPackageManager().getLaunchIntentForPackage(YOUTUBE):
                new Intent(Intent.ACTION_SEARCH).setPackage(YOUTUBE).putExtra("query",q);
            if(intent==null)throw new ActivityNotFoundException();
            c.startActivity(intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
            return q.isEmpty()?"Apro YouTube.":"Apro i risultati su YouTube.";
        }catch(Exception e){
            try{
                c.startActivity(new Intent(Intent.ACTION_VIEW,
                    android.net.Uri.parse("https://www.youtube.com/results?search_query="+android.net.Uri.encode(q)))
                    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
                return "Apro YouTube dal browser.";
            }catch(Exception unavailable){return "YouTube non è disponibile.";}
        }
    }
    static synchronized String open(String q){
        for(Object[][] r:BOOK)if(((String)r[0][0]).contains(q)){
            recipe=r;step=0;due=0;
            return "Ricetta "+r[0][0]+". Ingredienti: "+r[0][1]+". Di' avanti per iniziare.";
        }
        return null;
    }
    static synchronized String move(int delta){
        if(recipe==null)return null;
        step=Math.max(1,Math.min(recipe.length-1,step+delta));
        int min=(Integer)recipe[step][1];
        return "Passo "+step+". "+recipe[step][0]+(min>0?" Di' avvia il timer per "+min+" minuti.":"");
    }
    static synchronized String timer(Context c){
        if(recipe==null||step==0||(Integer)recipe[step][1]==0)return "Questo passaggio non ha un timer.";
        int min=(Integer)recipe[step][1];
        due=System.currentTimeMillis()+min*60000L;
        Alerts.restore(c);
        Alerts.schedule("timer",(String)recipe[0][0],due);
        return "Timer di "+min+" minuti avviato.";
    }
    static synchronized void close(){recipe=null;}
    static synchronized JSONObject state() throws Exception {
        JSONArray names=new JSONArray();
        for(Object[][] r:BOOK)names.put(r[0][0]);
        JSONObject o=new JSONObject().put("names",names);
        if(recipe!=null)o.put("name",recipe[0][0]).put("step",step).put("total",recipe.length-1)
            .put("text",step==0?recipe[0][1]:recipe[step][0]).put("minutes",step==0?0:recipe[step][1])
            .put("left",Math.max(0,(due-System.currentTimeMillis())/1000));
        return o;
    }
    static String command(Context c,String q){
        String t=q.toLowerCase(Brain.IT).trim().replaceAll("[?!.]+$","");
        if(t.matches("(metti|fammi vedere|riproduci|cerca|guarda) .*\\bdiretta\\b.*") && !t.contains("radio"))
            return video(c,t.replaceFirst("^(metti|fammi vedere|riproduci|cerca|guarda) ",""));
        if(t.matches("(metti |fammi vedere |riproduci |cerca )?(il |un )?(video ?ricetta|video)( di| del| della| su)? .+"))
            return video(c,(t.contains("ricetta")?"ricetta ":"")+t.replaceAll("^.*?(video ?ricetta|video)( di| del| della| su)? ",""));
        if(t.matches("(apri |dammi )?(la )?ricetta( di| del| della)? .+")){
            String n=t.replaceAll("^.*?ricetta( di| del| della)? ","");
            String r=open(n);
            return r!=null?r:video(c,"ricetta "+n);
        }
        synchronized(Cook.class){if(recipe==null)return null;}
        if(t.matches("avanti|prossimo( passo)?"))return move(1);
        if(t.matches("indietro|passo precedente"))return move(-1);
        if(t.equals("ripeti"))return move(0);
        if(t.matches("(avvia|fai partire|metti) (il )?timer"))return timer(c);
        if(t.matches("(chiudi|esci dalla) (la )?ricetta")){close();return "Ricetta chiusa.";}
        return null;
    }
}
