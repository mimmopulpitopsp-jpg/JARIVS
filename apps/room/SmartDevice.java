package it.marklviii.stanza;

import org.json.JSONObject;

public final class SmartDevice {
    public final String id;
    public final String name;
    public final String host;
    public final int port;
    public final String pathOn;
    public final String pathOff;
    public final String type;
    public final String haEntity;

    public SmartDevice(String id, String name, String host, int port,
                       String pathOn, String pathOff, String type){
        this(id,name,host,port,pathOn,pathOff,type,"");
    }

    public SmartDevice(String id, String name, String host, int port,
                       String pathOn, String pathOff, String type, String haEntity){
        this.id=id; this.name=name; this.host=host; this.port=port;
        this.pathOn=pathOn; this.pathOff=pathOff; this.type=type;
        this.haEntity=haEntity==null?"":haEntity;
    }

    public String urlOn(){
        return "http://" + host + ":" + port + pathOn;
    }
    public String urlOff(){
        return "http://" + host + ":" + port + pathOff;
    }

    public JSONObject toJson() throws Exception {
        return new JSONObject()
            .put("id",id).put("name",name).put("host",host).put("port",port)
            .put("pathOn",pathOn).put("pathOff",pathOff).put("type",type)
            .put("haEntity",haEntity);
    }

    public static SmartDevice fromJson(JSONObject o) throws Exception {
        return new SmartDevice(
            o.getString("id"), o.getString("name"), o.getString("host"),
            o.getInt("port"), o.getString("pathOn"), o.getString("pathOff"),
            o.getString("type"),o.optString("haEntity","")
        );
    }
}
