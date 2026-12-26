package it.marklviii.stanza;

import android.content.*;
import java.util.*;
import java.io.*;
import java.nio.charset.StandardCharsets;
import javax.net.ssl.SSLSocket;
import org.json.*;

final class RoomMemory implements AutoCloseable {
    private final Context c;
    private volatile SSLSocket socket;
    private final Thread worker;
    static volatile boolean online;
    static volatile Boolean pcMicMuted;
    private static RoomMemory instance;

    static synchronized void start(Context context) {
        if(instance==null)instance=new RoomMemory(context);
    }
    static volatile int count;

    RoomMemory(Context context) {
        c=context.getApplicationContext();
        count=facts(c).length();
        worker=new Thread(this::run,"JarvisMemoria");
        worker.start();
    }

    static SharedPreferences store(Context c){return c.getSharedPreferences("roommemory",0);}

    private static JSONArray facts(Context c) {
        try{return new JSONArray(store(c).getString("facts","[]"));}
        catch(JSONException e){return new JSONArray();}
    }

    private static JSONObject pending(Context c) throws Exception {
        JSONObject notes=new JSONObject();
        for(Map.Entry<String,?> entry:store(c).getAll().entrySet()){
            if(entry.getKey().startsWith("out_")) notes.put(entry.getKey().substring(4),entry.getValue());
            if(notes.length()>=16)break;
        }
        return notes;
    }

    private void run() {
        while(!worker.isInterrupted()){
            try(SSLSocket channel=Link.connect(c,2)){
                socket=channel;
                DataInputStream in=new DataInputStream(channel.getInputStream());
                DataOutputStream out=new DataOutputStream(channel.getOutputStream());
                while(!worker.isInterrupted()){
                    byte[] data=pending(c).toString().getBytes(StandardCharsets.UTF_8);
                    out.writeInt(data.length);out.write(data);out.flush();
                    int size=in.readInt();
                    if(size<=0||size>1048576)throw new IOException();
                    byte[] response=new byte[size];in.readFully(response);
                    JSONObject state=new JSONObject(new String(response,StandardCharsets.UTF_8));
                    if(worker.isInterrupted())break;
                    SharedPreferences.Editor edit=store(c).edit();
                    if(state.has("facts")){
                        JSONArray list=state.getJSONArray("facts");
                        count=list.length();
                        edit.putString("facts",list.toString());
                    }
                    JSONArray saved=state.optJSONArray("saved");
                    if(saved!=null)for(int i=0;i<saved.length();i++)edit.remove("out_"+saved.getString(i));
                    edit.apply();
                    Alerts.mirror(c,state.getJSONArray("alerts"));
                    if(!online)android.util.Log.i("Stanza","Sync OK · ricordi "+count+" · avvisi "+state.getJSONArray("alerts").length());
                    pcMicMuted=state.has("pcMicMuted")?state.getBoolean("pcMicMuted"):null;
                    online=true;
                }
            }catch(Exception e){
                online=false;
                try{Thread.sleep(10000);}catch(InterruptedException stopped){break;}
            }finally{socket=null;}
        }
        online=false;
    }

    public void close(){
        worker.interrupt();
        SSLSocket s=socket;
        if(s!=null)try{s.close();}catch(IOException ignored){}
    }

    private static Set<String> terms(String text){
        Set<String> result=new HashSet<>();
        for(String word:text.toLowerCase(Locale.ITALY).split("[^a-zàèìòùé0-9]+")){
            if(word.length()<3||word.matches("cosa|che|qual|quale|sono|sai|della|delle|del|dello|sul|sulla|sulle|dei|degli|gli|una|con|per|del|ricordi|ricorda|ricordami|memoria|cerca|nella|nella|mia|mio|miei|mie|preferito|preferita|dimmi|come"))continue;
            result.add(word);
        }
        return result;
    }

    static String local(Context c,String q) throws Exception {
        if(q.startsWith("ricorda che ")||q.startsWith("memorizza che ")){
            String note=q.substring(q.indexOf("che ")+4).trim();
            if(note.length()<2||note.length()>380||note.matches(".*(password|codice segreto|credenzial|token|\\bpin\\b|api key|chiave privata|iban).*"))
                return "Evita dati riservati e usa una frase breve.";
            String id=UUID.randomUUID().toString().replace("-","");
            store(c).edit().putString("out_"+id,note).putString("latest",note).apply();
            return "Memorizzato, signore.";
        }
        if(q.matches("(cosa|che cosa) (ti )?ho (appena )?chiesto di ricordare|ultimo ricordo"))
            return store(c).getString("latest","Non ho ancora ricevuto ricordi qui.");
        boolean name=q.matches("come mi chiamo|chi sono( io)?|qual è il mio nome|dimmi il mio nome");
        boolean recall=q.matches(".*(ricordi|nella memoria|in memoria|cosa sai di|mio |mia |miei |mie ).*");
        if(!name&&!recall)return null;
        JSONArray list=facts(c);
        for(Map.Entry<String,?> entry:store(c).getAll().entrySet())
            if(entry.getKey().startsWith("out_"))list.put(new JSONArray().put("notes").put("").put(entry.getValue()));
        String found=null;
        int best=0;
        Set<String> query=terms(q);
        for(int i=0;i<list.length();i++){
            JSONArray row=list.getJSONArray(i);
            String key=row.getString(1),value=row.getString(2);
            if(name){
                if(row.getString(0).equals("identity")&&key.matches("user_name|name|nome"))return "Ti chiami "+value+".";
                continue;
            }
            Set<String> tokens=terms(key+" "+value);
            tokens.retainAll(query);
            if(tokens.size()>best){found=value;best=tokens.size();}
        }
        if(found!=null)return found;
        if(q.matches(".*(ricordi|nella memoria|in memoria).*")||name)
            return "Non trovo questo ricordo. Prova con un’altra parola.";
        return null;
    }
}
