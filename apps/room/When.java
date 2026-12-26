package it.marklviii.stanza;

import java.util.*;
import java.util.regex.*;

final class When {
    static final Pattern INTERVAL=Pattern.compile("(?<![a-z0-9])([a-z0-9]+)\\s+(second[oi]|minut[oi]|or[ae])\\b");
    static final Pattern AT=Pattern.compile("\\b(?:alle|all |ore|per le|le)\\s*([a-z0-9]+)(?:(?: e |:| )([a-z0-9]+))?");
    final String kind,body;
    final long due;
    When(String k,String b,long d){kind=k;body=b;due=d;}

    static int number(String word){
        if(word==null)return 0;
        if(word.matches("[0-9]{1,4}"))return Integer.parseInt(word);
        if(word.equals("un")||word.equals("una"))return 1;
        if(word.equals("mezza")||word.equals("mezzo"))return 30;
        for(int i=0;i<60;i++)if(ClockReply.number(i).replace('é','e').equals(word.replace('é','e')))return i;
        return -1;
    }

    static When parse(String request,long now){
        String q=request.toLowerCase(Locale.ITALY).replace('’','\'').replace("un'ora","una ora")
            .replace("mezz'ora","trenta minuti").replace("mezzora","trenta minuti")
            .replace("all'una","alle una").replace(" e un quarto"," e quindici")
            .replaceAll("\\s+"," ").trim();
        boolean timer=q.matches(".*\\b(timer|taimer|conto alla rovescia)\\b.*");
        boolean alarm=q.matches(".*\\b(sveglia|svegliami|allarme)\\b.*")&&!q.contains("computer");
        boolean reminder=q.matches(".*\\b(ricordami|ricordarmi|promemoria|avvisami)\\b.*");
        if(!timer&&!alarm&&!reminder)return null;
        if(q.matches(".*\\b(come funziona|cos è|spiegami|che cos'è)\\b.*"))return null;
        String kind=timer?"timer":alarm?"alarm":"reminder";
        long due=0;
        Matcher interval=INTERVAL.matcher(q);
        long seconds=0;
        while(interval.find()){
            int n=number(interval.group(1));
            if(n<1||n>9999)return new When(kind,"",0);
            String unit=interval.group(2);
            seconds+=n*(unit.startsWith("or")?3600:unit.startsWith("min")?60:1);
        }
        String body=q;
        if(seconds>0 && seconds<=86400L*365){
            due=now+seconds*1000;
            body=interval.replaceAll(" ");
        }else{
            Matcher at=AT.matcher(q);
            if(at.find()){
                int hour=number(at.group(1)),minute=number(at.group(2));
                boolean skip=minute<0 && at.group(2)!=null && at.group(2).matches("di|del|per|domani|oggi|lunedì|la|il");
                if(skip)minute=0;
                if(hour<0||hour>=24||minute<0||minute>=60)return new When(kind,"",0);
                if(hour<12 && q.matches(".*(pomeriggio|sera).*"))hour+=12;
                Calendar cal=Calendar.getInstance();
                cal.setTimeInMillis(now);
                cal.set(Calendar.HOUR_OF_DAY,hour);cal.set(Calendar.MINUTE,minute);
                cal.set(Calendar.SECOND,0);cal.set(Calendar.MILLISECOND,0);
                if(q.contains("domani")||cal.getTimeInMillis()<=now)cal.add(Calendar.DAY_OF_MONTH,1);
                due=cal.getTimeInMillis();
                body=q.substring(0,at.start())+" "+q.substring(skip?at.start(2):at.end());
            }
        }
        body=body.replaceFirst("^.*?\\b(ricordami|ricordarmi|promemoria|avvisami|svegliami|sveglia|allarme|timer|taimer|conto alla rovescia)\\b","")
            .replaceAll("\\b(tra|fra|domani|oggi)\\b"," ").replaceAll("\\s+"," ").trim()
            .replaceFirst("^(?:di |per |da |a )+","").trim();
        if(body.matches("di|per|da|e|a|del mattino|della sera"))body="";
        if(reminder&&body.isEmpty())due=0;
        return new When(kind,body,due);
    }
}
