package it.marklviii.stanza;

import android.content.Context;
import android.content.SharedPreferences;
import java.io.*;
import java.net.*;
import java.nio.charset.StandardCharsets;
import java.util.*;
import org.json.*;

public final class HomeAssistant {
    private static final String PREF_DEVICES = "smarthome_devices";
    private static final int TIMEOUT = 6000;

    private HomeAssistant() {}

    /* ── dispositivi smart generici (HTTP diretto, nessun server centrale) ── */

    static Set<String> deviceIds(Context c){
        SharedPreferences p = c.getSharedPreferences(PREF_DEVICES,0);
        return p.getString("ids","").isEmpty()
            ? Collections.<String>emptySet()
            : new HashSet<>(Arrays.asList(p.getString("ids","").split(",")));
    }

    static void saveDevice(Context c, SmartDevice d) throws Exception {
        SharedPreferences.Editor e = c.getSharedPreferences(PREF_DEVICES,0).edit();
        e.putString("device_" + d.id, d.toJson().toString());
        Set<String> ids = deviceIds(c);
        ids.add(d.id);
        StringBuilder sb = new StringBuilder();
        for(String i : ids){
            if(sb.length()>0) sb.append(',');
            sb.append(i);
        }
        e.putString("ids", sb.toString());
        e.apply();
    }

    static SmartDevice loadDevice(Context c, String id) throws Exception {
        String s = c.getSharedPreferences(PREF_DEVICES,0).getString("device_" + id, null);
        if(s == null) return null;
        return SmartDevice.fromJson(new JSONObject(s));
    }

    static List<SmartDevice> listDevices(Context c) throws Exception {
        List<SmartDevice> out = new ArrayList<>();
        for(String id : deviceIds(c)){
            SmartDevice d = loadDevice(c, id);
            if(d != null) out.add(d);
        }
        return out;
    }

    static void removeDevice(Context c, String id){
        SharedPreferences.Editor e = c.getSharedPreferences(PREF_DEVICES,0).edit();
        e.remove("device_" + id);
        Set<String> ids = deviceIds(c);
        ids.remove(id);
        StringBuilder sb = new StringBuilder();
        for(String i : ids){
            if(sb.length()>0) sb.append(',');
            sb.append(i);
        }
        e.putString("ids", sb.toString());
        e.apply();
    }

    static String httpGet(String urlSpec) throws Exception {
        URL url = new URL(urlSpec);
        if(!"http".equalsIgnoreCase(url.getProtocol()) || url.getUserInfo()!=null)
            throw new IOException("Sono consentite solo richieste HTTP locali");
        requirePrivateLanHost(url.getHost());
        requirePort(url.getPort());
        HttpURLConnection con = (HttpURLConnection) url.openConnection();
        con.setRequestMethod("GET");
        con.setConnectTimeout(TIMEOUT);
        con.setReadTimeout(TIMEOUT);
        int code = con.getResponseCode();
        try(InputStream is = con.getInputStream()){
            byte[] buf=new byte[8192];int n;
            while((n=is.read(buf))>0){}
        }
        if(code >= 400) throw new IOException("HTTP " + code);
        return "OK " + code;
    }

    static String turnOn(Context c, String id) throws Exception {
        SmartDevice d = loadDevice(c, id);
        if(d == null) throw new IOException("Dispositivo non trovato");
        return httpGet(d.urlOn());
    }

    static String turnOff(Context c, String id) throws Exception {
        SmartDevice d = loadDevice(c, id);
        if(d == null) throw new IOException("Dispositivo non trovato");
        return httpGet(d.urlOff());
    }

    static SmartDevice findByName(Context c, String name) throws Exception {
        String q = name.toLowerCase(Locale.ITALY).trim();
        for(SmartDevice d : listDevices(c)){
            if(d.name.toLowerCase(Locale.ITALY).equals(q)
                || d.name.toLowerCase(Locale.ITALY).contains(q)
                || q.contains(d.name.toLowerCase(Locale.ITALY))) {
                return d;
            }
        }
        return null;
    }

    /* ── Home Assistant (opzionale, se il PC è acceso con HA) ── */

    private static final String PREF_HA = "homeassistant";

    static void saveHaConfig(Context c, String host, int port, String token){
        SharedPreferences.Editor e = c.getSharedPreferences(PREF_HA,0).edit();
        e.putString("host",host).putInt("port",port).putString("token",token).apply();
    }

    static String[] loadHaConfig(Context c){
        SharedPreferences p = c.getSharedPreferences(PREF_HA,0);
        return new String[]{
            p.getString("host",""),
            String.valueOf(p.getInt("port",8123)),
            p.getString("token","")
        };
    }

    static boolean haConfigured(Context c){
        String[] cfg = loadHaConfig(c);
        try{
            requirePrivateLanHost(cfg[0]);
            requirePort(Integer.parseInt(cfg[1]));
            return !cfg[2].isEmpty();
        }catch(IOException | NumberFormatException e){
            return false;
        }
    }

    static String haCallService(Context c, String domain, String service, String entityId) throws Exception {
        String[] cfg = loadHaConfig(c);
        if(cfg[0].isEmpty() || cfg[2].isEmpty()) throw new IOException("Home Assistant non configurato");
        requirePrivateLanHost(cfg[0]);
        int port=requirePort(Integer.parseInt(cfg[1]));
        if(!domain.matches("[a-z][a-z0-9_]*") || !service.matches("[a-z][a-z0-9_]*"))
            throw new IOException("Servizio Home Assistant non valido");
        URL url = new URL("http://" + cfg[0] + ":" + port + "/api/services/" + domain + "/" + service);
        HttpURLConnection con = (HttpURLConnection) url.openConnection();
        con.setRequestMethod("POST");
        con.setConnectTimeout(TIMEOUT);
        con.setReadTimeout(TIMEOUT);
        con.setRequestProperty("Authorization", "Bearer " + cfg[2]);
        con.setRequestProperty("Content-Type", "application/json");
        con.setDoOutput(true);
        JSONObject body = new JSONObject();
        if(entityId != null && !entityId.isEmpty()) body.put("entity_id", entityId);
        try(OutputStream os = con.getOutputStream()){
            os.write(body.toString().getBytes(StandardCharsets.UTF_8));
        }
        int code = con.getResponseCode();
        try(InputStream is = code >= 400 ? con.getErrorStream() : con.getInputStream()){
            if(is != null){byte[] buf=new byte[8192];int n;while((n=is.read(buf))>0){}}
        }
        if(code >= 400) throw new IOException("HA " + code);
        return "Home Assistant: comando inviato.";
    }

    /** Passa il messaggio allo script di Home Assistant che fa parlare l'Echo. */
    static boolean haAnnounce(Context c, String message) throws Exception {
        if(!haConfigured(c))return false;
        String[] cfg = loadHaConfig(c);
        HttpURLConnection con = (HttpURLConnection) new URL("http://" + cfg[0] + ":" + cfg[1] + "/api/services/script/jarvis_avviso").openConnection();
        con.setRequestMethod("POST");
        con.setConnectTimeout(TIMEOUT);
        con.setReadTimeout(TIMEOUT);
        con.setRequestProperty("Authorization", "Bearer " + cfg[2]);
        con.setRequestProperty("Content-Type", "application/json");
        con.setDoOutput(true);
        try(OutputStream os = con.getOutputStream()){
            os.write(new JSONObject().put("messaggio",message).toString().getBytes(StandardCharsets.UTF_8));
        }
        try{
            int code=con.getResponseCode();
            if(code>=400)throw new IOException("HA "+code);
            try(InputStream is=con.getInputStream()){
                byte[] buf=new byte[8192];
                while(is.read(buf)>0){}
            }
            return true;
        }finally{con.disconnect();}
    }

    static String haCallEntity(Context c, String service, String entityId) throws Exception {
        if(entityId == null || !entityId.matches("[a-z][a-z0-9_]*\\.[a-z0-9_]+"))
            throw new IOException("Entity ID Home Assistant non valida");
        if(!"turn_on".equals(service) && !"turn_off".equals(service))
            throw new IOException("Servizio Home Assistant non supportato");
        String domain=entityId.substring(0,entityId.indexOf('.'));
        return haCallService(c,domain,service,entityId);
    }

    static boolean isPrivateLanHost(String host){
        if(host==null)return false;
        String[] octets=host.split("\\.",-1);
        if(octets.length!=4)return false;
        int[] ip=new int[4];
        for(int i=0;i<4;i++){
            if(octets[i].isEmpty() || octets[i].length()>3)return false;
            try{ip[i]=Integer.parseInt(octets[i]);}
            catch(NumberFormatException e){return false;}
            if(ip[i]<0 || ip[i]>255 || !Integer.toString(ip[i]).equals(octets[i]))return false;
        }
        return ip[0]==10
            || (ip[0]==172 && ip[1]>=16 && ip[1]<=31)
            || (ip[0]==192 && ip[1]==168);
    }

    static void requirePrivateLanHost(String host) throws IOException {
        if(!isPrivateLanHost(host))
            throw new IOException("Usa un indirizzo IPv4 privato della rete locale");
    }

    private static int requirePort(int port) throws IOException {
        if(port<1 || port>65535)throw new IOException("Porta non valida");
        return port;
    }
}
