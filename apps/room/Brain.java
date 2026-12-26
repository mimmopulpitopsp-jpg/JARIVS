package it.marklviii.stanza;

import android.content.Context;
import android.security.keystore.*;
import java.io.*;
import java.net.*;
import java.nio.file.Files;
import java.security.*;
import java.util.*;
import javax.crypto.Cipher;
import javax.net.ssl.HttpsURLConnection;
import org.json.*;

final class Brain {
    private static final String ALIAS = "stanza";
    static final Locale IT = Locale.ITALY;
    static final ArrayDeque<JSONObject> turns = new ArrayDeque<>();
    private static long last = 0;

    static synchronized KeyStore store(Context context) throws Exception {
        KeyStore ks = KeyStore.getInstance("AndroidKeyStore");
        ks.load(null);
        if (!ks.containsAlias(ALIAS)) {
            KeyPairGenerator gen = KeyPairGenerator.getInstance("RSA","AndroidKeyStore");
            gen.initialize(new KeyGenParameterSpec.Builder(ALIAS,KeyProperties.PURPOSE_DECRYPT)
                .setKeySize(2048).setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_RSA_OAEP)
                .setDigests(KeyProperties.DIGEST_SHA256,KeyProperties.DIGEST_SHA1).build());
            gen.generateKeyPair();
        }
        Files.write(Link.external(context,"public.der").toPath(),ks.getCertificate(ALIAS).getPublicKey().getEncoded());
        return ks;
    }

    static String apiKey(Context c) throws Exception {
        KeyStore ks = store(c);
        Cipher cipher = Cipher.getInstance("RSA/ECB/OAEPWithSHA-256AndMGF1Padding");
        cipher.init(Cipher.DECRYPT_MODE,ks.getKey(ALIAS,null));
        File file = new File(c.getFilesDir(),"gemini.bin");
        File update = Link.external(c,"new.bin");
        if (update.exists()) {
            byte[] data = Files.readAllBytes(update.toPath());
            byte[] key = cipher.doFinal(data);
            Files.write(file.toPath(),data);
            update.delete();
            return new String(key,"UTF-8");
        }
        return new String(cipher.doFinal(Files.readAllBytes(file.toPath())),"UTF-8");
    }

    static JSONObject turn(String role,String text) throws JSONException {
        return new JSONObject().put("role",role).put("parts",new JSONArray().put(new JSONObject().put("text",text)));
    }

    static synchronized JSONArray history(){
        if (System.currentTimeMillis()-last>300000) turns.clear();
        return new JSONArray(turns);
    }

    static synchronized void remember(String question,String answer) throws JSONException {
        if(answer.trim().isEmpty())return;
        turns.add(turn("user",question));
        turns.add(turn("model",answer));
        while(turns.size()>8) turns.removeFirst();
        last=System.currentTimeMillis();
    }

    static synchronized String ask(Context c,String text,boolean test) throws Exception {
        String key = apiKey(c);
        JSONObject question = turn("user",text);
        JSONArray contents = test ? new JSONArray() : history();
        JSONObject request = new JSONObject().put("contents",contents.put(question))
            .put("systemInstruction",new JSONObject().put("parts",new JSONArray().put(new JSONObject().put("text",
                "Sei Jarvis, l’assistente vocale su Android. Parla in italiano, in due frasi brevi senza formattazione. "+
                "Rispondi solo a domande. Non hai strumenti, accesso in tempo reale o controllo diretto dei dispositivi. "+
                "Non dichiarare di aver compiuto azioni."))));
        for (String model:new String[]{"gemini-flash-lite-latest","gemini-flash-latest"}) {
            HttpsURLConnection http=(HttpsURLConnection)new URL(
                "https://generativelanguage.googleapis.com/v1beta/models/"+model+":generateContent").openConnection();
            try {
                http.setConnectTimeout(4000);
                http.setReadTimeout(8000);
                http.setInstanceFollowRedirects(false);
                http.setRequestMethod("POST");
                http.setRequestProperty("x-goog-api-key",key);
                http.setRequestProperty("Content-Type","application/json; charset=utf-8");
                http.setDoOutput(true);
                try(OutputStream out=http.getOutputStream()){out.write(request.toString().getBytes("UTF-8"));}
                int status=http.getResponseCode();
                if (status==429 || status==503 || status==404) continue;
                if (status!=200) throw new IOException("Gemini HTTP "+status);
                try(Scanner scanner=new Scanner(http.getInputStream(),"UTF-8").useDelimiter("\\A")){
                    JSONObject r=new JSONObject(scanner.next());
                    String reply=r.getJSONArray("candidates").getJSONObject(0).getJSONObject("content")
                        .getJSONArray("parts").getJSONObject(0).getString("text").trim();
                    if (reply.isEmpty()) throw new IOException();
                    if (!test) {
                        turns.add(question);
                        turns.add(turn("model",reply));
                        while (turns.size()>8) turns.removeFirst();
                        last=System.currentTimeMillis();
                    }
                    return reply;
                }
            } finally { http.disconnect(); }
        }
        throw new IOException("Gemini occupato o quota esaurita");
    }

    static String local(Context c,String q) throws Exception {
        String text=q.toLowerCase(IT).trim().replaceAll("[?!.]+$","");
        if(ClockReply.matches(text))return ClockReply.now();
        if(text.matches("(dimmi )?(la data|che giorno è( oggi)?|che giorno abbiamo|data di oggi)"))
            return new java.text.SimpleDateFormat("EEEE d MMMM yyyy",IT).format(new Date());
        if(text.matches("(ci sei|sei online|stato|sei attivo|sei operativo)"))
            return "Operativo sul telefono.";
        if(text.matches("batteria( del telefono)?|quanta batteria (ho|rimane|hai)")) {
            int value=c.getSystemService(android.os.BatteryManager.class)
                .getIntProperty(android.os.BatteryManager.BATTERY_PROPERTY_CAPACITY);
            return "Batteria al "+value+" per cento.";
        }
        if(RoomCommand.powerOn(text)) {
            JSONObject p=new JSONObject(new String(Files.readAllBytes(Link.external(c,"pc.json").toPath()),"UTF-8"));
            String[] mac=p.getString("mac").split(":");
            byte[] packet=new byte[102];
            Arrays.fill(packet,0,6,(byte)255);
            for(int i=6;i<packet.length;i++) packet[i]=(byte)Integer.parseInt(mac[i%6],16);
            try(DatagramSocket socket=new DatagramSocket()){
                socket.setBroadcast(true);
                socket.send(new DatagramPacket(packet,packet.length,InetAddress.getByName(p.getString("broadcast")),9));
            }
            return "Ho inviato il segnale di accensione al computer.";
        }
        android.content.SharedPreferences notes=c.getSharedPreferences("notes",0);
        if(text.startsWith("prendi nota ") || text.startsWith("ricorda che ")){
            notes.edit().putString("last",text.substring(12)).apply();
            return "Nota salvata sul telefono.";
        }
        if(text.matches("(leggi )?(l.ultima nota|ultima nota|la nota|la mia nota)"))
            return notes.getString("last","Non hai ancora salvato una nota.");
        if(text.matches("cancella (la nota|l.ultima nota)")){
            notes.edit().remove("last").apply();
            return "Nota cancellata.";
        }
        if(text.matches("grazie|basta|stop|annulla|lascia stare")) return "Va bene.";
        return null;
    }
}
