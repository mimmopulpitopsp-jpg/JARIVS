package it.marklviii.stanza;

import static it.marklviii.stanza.MediaRequest.Target.*;

public final class MediaRequestTest {
    private static void check(String command,MediaRequest.Target target,String query,boolean search){
        MediaRequest request=MediaRequest.parse(command);
        if(request==null||request.target!=target||!request.query.equals(query)||request.search!=search)
            throw new AssertionError(command+" -> "+(request==null?"null":request.target+" / "+request.query+" / "+request.search));
    }
    public static void main(String[] args){
        check("metti musica su Spotify",SPOTIFY,"",false);
        check("metti della musica jazz su spotify",SPOTIFY,"jazz",false);
        check("Spotify riproduci una canzone di prova",SPOTIFY,"prova",false);
        check("Jarvis, puoi mettermi la musica su Spotify?",SPOTIFY,"",false);
        check("metti su spotify la playlist palestra",SPOTIFY,"playlist palestra",false);
        check("fammi ascoltare le canzoni di prova su spoti fai",SPOTIFY,"prova",false);
        check("cerca un brano di prova su Spotify",SPOTIFY,"prova",true);
        check("metti la radio su spotify",SPOTIFY,"la radio",false);
        check("avvia Spotify",SPOTIFY,"",false);
        check("metti musica",SPOTIFY,"",false);
        check("riproduci il video di prova su YouTube",YOUTUBE,"prova",false);
        check("mi fai vedere un video di scienza",YOUTUBE,"scienza",false);
        check("cerca video di montagne su you tube",YOUTUBE,"montagne",true);
        check("metti su youtube un video sui pianeti",YOUTUBE,"sui pianeti",false);
        check("fammi vedere la video ricetta della pizza",YOUTUBE,"ricetta pizza",false);
        check("mostrami la diretta di prova",YOUTUBE,"diretta prova",false);
        check("apri youtube",YOUTUBE,"",false);
        check("voglio vedere un video di prova sul telefono",YOUTUBE,"prova",false);
        for(String q:new String[]{"metti la radio jazz","pausa spotify","canzone successiva","brano precedente","apri il browser sul PC",
                "riproduci il video sul computer","metti musica su spotify sul pi ci","come funziona spotify",
                "metti un timer","accendi la luce","metti la musica sull'echo","ricetta pizza",
                "come si crea un video su YouTube","quanto costa spotify","che ore sono"})
            if(MediaRequest.parse(q)!=null)throw new AssertionError(q);
        String id="0123456789A";
        for(String url:new String[]{"https://youtu.be/"+id+"?t=10","https://www.youtube.com/watch?v="+id,
                "https://m.youtube.com/shorts/"+id,"youtube.com/live/"+id})
            if(!id.equals(VideoId.link(url)))throw new AssertionError(url);
        for(String url:new String[]{"https://example.com/watch?v="+id,"javascript:alert(1)","https://youtu.be/123"})
            if(VideoId.link(url)!=null)throw new AssertionError(url);
        String html="{\"ad\":{\"videoId\":\"abcdefghijk\"},\"videoRenderer\":{\"videoId\":\"0123456789A\"}}";
        if(!id.equals(VideoId.first(html))||VideoId.first(html+"/shorts/"+id)!=null)
            throw new AssertionError("Risultati YouTube");
        System.out.println("Comandi Spotify e video, destinatario PC, link e risultati verificati");
    }
}
