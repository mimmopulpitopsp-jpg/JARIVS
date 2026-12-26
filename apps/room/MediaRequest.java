package it.marklviii.stanza;

import java.util.Locale;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** Italian commands after the wake word. No Android dependencies. */
final class MediaRequest {
    enum Target { SPOTIFY, YOUTUBE }
    final Target target;
    final String query;
    final boolean search;

    private MediaRequest(Target target,String query,boolean search){
        this.target=target;
        this.query=query.trim();
        this.search=search;
    }

    private static final Pattern START=Pattern.compile(
        "^(mettimi|metti|mettere|mettermi|riproduci|riprodurre|avvia|avviare|apri|aprire|cercami|cerca|cercare|mostrami|mostrare|mostra|guarda|"+
        "(?:fammi|fai|farmi|far) (?:ascoltare|sentire|vedere|guardare|partire)|vorrei (?:vedere|sentire|ascoltare)|"+
        "voglio (?:vedere|ascoltare|sentire)|ascolta|suona)\\b\\s*");
    private static final Pattern SERVICE=Pattern.compile(
        "\\b(?:(?:su|da|con|in|tramite) )?(spotify|youtube)\\b");
    private static final Pattern VISUAL=Pattern.compile(
        "^(?:(?:il|un|una|la|dei|l'ultimo|ultimo|i) )?(video ?ricetta|video|videoclip|filmato|diretta)\\b\\s*");
    private static final Pattern AUDIO=Pattern.compile(
        "^(?:un po['’]? di |della |delle |la |il |una |un |le |dei )?"+
        "(musica|canzon[ei]|brano|brani|playlist|album|pezzo|podcast)\\b\\s*");

    static MediaRequest parse(String raw){
        String text=raw.toLowerCase(Locale.ITALY).replace('’','\'').replaceAll("[,?!]+"," ")
            .replaceAll("\\byou tube\\b|\\byu tub[e]?\\b","youtube")
            .replaceAll("\\bspot ?i ?(?:fy|fai|fi)\\b","spotify")
            .replaceAll("\\s+"," ").trim().replaceFirst("^jarvis ","")
            .replaceFirst("^(?:per favore |puoi |mi puoi |potresti |mi )+","")
            .replaceFirst("\\s+(?:per favore|grazie)$","")
            .replaceAll("\\b(?:sul|dal|nel) (?:mio )?(?:telefono|cellulare|samsung)\\b","").trim();
        if(text.matches("(?:canzone |brano )?(?:successiv[oa]|precedente|avanti|prossim[oa](?: canzone)?)"))return null;
        if(RoomCommand.desktop(text)||text.matches("(?:metti )?(?:la )?musica (?:su|sull.|dall.|da) ?echo( dot)?"))return null;
        text=text.replaceFirst(" (su|sull.|dall.|da) ?echo( dot)?$","");
        Matcher platform=SERVICE.matcher(text);
        String service=platform.find()?platform.group(1):"";
        boolean serviceFirst=!service.isEmpty()&&platform.start()==0;
        text=SERVICE.matcher(text).replaceAll(" ").replaceAll("\\s+"," ").trim();
        Matcher start=START.matcher(text);
        String verb=start.find()?start.group(1):"";
        if(!verb.isEmpty())text=text.substring(start.end());
        boolean search=verb.startsWith("cerca");
        if(text.matches("(?:in )?pausa|stop|riprendi|ferma|avanti|indietro|successiva|precedente"))return null;
        Matcher visual=VISUAL.matcher(text), audio=AUDIO.matcher(text);
        boolean video=visual.find(), song=audio.find();
        if(verb.isEmpty()&&!serviceFirst&&!video&&!song)return null;
        if(text.startsWith("radio")&&service.isEmpty())return null;
        if(service.equals("youtube")||video&&!service.equals("spotify")){
            if(video){
                String type=visual.group(1);
                text=text.substring(visual.end()).replaceFirst("^(di|del|della|dei|delle|su) ","");
                if(type.contains("ricetta"))text="ricetta "+text;
                if(type.equals("diretta"))text="diretta "+text;
            }
            return new MediaRequest(Target.YOUTUBE,text,search);
        }
        if(service.equals("spotify")||song){
            if(song){
                String type=audio.group(1);
                text=text.substring(audio.end()).replaceFirst("^(di|del|della|dei|delle) ","");
                if(type.equals("playlist")||type.equals("podcast")||type.equals("album"))
                    text=type+" "+text;
            }
            return new MediaRequest(Target.SPOTIFY,text,search);
        }
        return null;
    }
}
