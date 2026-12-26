package it.marklviii.stanza;

import java.util.*;

final class ClockReply {
    static boolean matches(String s) {
        String q=s.toLowerCase(Locale.ITALY).replaceAll("[^a-zàèéìòù]+"," ").trim();
        q=q.replaceAll("\\b(per favore|per piacere|per cortesia|adesso|attualmente|in questo momento|in italia)\\b"," ")
           .replaceAll("\\s+"," ").trim();
        // Strip polite lead-ins but keep place names and requests about schedules.
        String prefix="jarvis|giarvis|già vis|già visto|già|ehi|senti|allora|mi|puoi|potresti|sapresti|sai|"
            +"voglio|vorrei|dirmi|dire|dici|dimmi|dammi|leggi|leggere|leggermi|sapere|qual è|qual e|l|il|la";
        q=q.replaceFirst("^(?:(?:"+prefix+") )+","");
        return q.matches("(che )?(ore|ora|orario|lora|lorario|or è)( (sono|son|so|so no|è|e|siamo|abbiamo|fai))?"
            +"( (ora|qui|esatta|esatto|esattamente|attuale|precise))?");
    }

    static String number(int n) {
        String[] small={"zero","uno","due","tre","quattro","cinque","sei","sette","otto","nove",
            "dieci","undici","dodici","tredici","quattordici","quindici","sedici","diciassette","diciotto","diciannove"};
        if(n<20)return small[n];
        String ten=new String[]{"","","venti","trenta","quaranta","cinquanta"}[n/10];
        int u=n%10;
        if(u==0)return ten;
        if(u==1||u==8)ten=ten.substring(0,ten.length()-1);
        return ten+(u==3?"tré":small[u]);
    }

    static String phrase(int hour,int minute) {
        String h=hour==0?"È mezzanotte":hour==1?"È l’una":"Sono le "+number(hour);
        if(minute==0)return h+" in punto.";
        if(minute==1)return h+" e un minuto.";
        return h+" e "+number(minute)+".";
    }

    static boolean isTimePhrase(String text){
        return text.startsWith("Sono le ") || text.startsWith("È l’una") || text.startsWith("È mezzanotte");
    }

    static String normalized(String text){
        return text.toLowerCase(Locale.ITALY).replaceAll("[^a-zàèéìòù0-9]","")
            .replaceFirst("^signore","").replaceFirst("signore$","");
    }

    static boolean sameTime(String expected,String spoken){
        if(normalized(expected).equals(normalized(spoken)))return true;
        java.util.regex.Matcher m=java.util.regex.Pattern.compile(
            "(?i)^(?:signore,? )?(?:sono le |è l.?)?([01]?[0-9]|2[0-3])[:.]([0-5][0-9])(?:,? signore)?[.!]?$").matcher(spoken.trim());
        return m.matches() && expected.equals(phrase(Integer.parseInt(m.group(1)),Integer.parseInt(m.group(2))));
    }

    static String now(){
        Calendar local=Calendar.getInstance();
        return phrase(local.get(Calendar.HOUR_OF_DAY),local.get(Calendar.MINUTE));
    }
}
