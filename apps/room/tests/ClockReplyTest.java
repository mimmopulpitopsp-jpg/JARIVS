package it.marklviii.stanza;

public final class ClockReplyTest {
    public static void main(String[] args) {
        for(String q:new String[]{"Che ore sono?", "Che ora è?", "Dimmi l'orario", "Ora",
            "Jarvis che ore sono", "Sai dirmi che ore sono adesso?", "mi puoi dire l'ora esatta",
            "mi dici l’orario per favore","Qual è l'ora attuale?","che ore sono in Italia"})
            if(!ClockReply.matches(q))throw new AssertionError(q);
        for(String q:new String[]{"ora raccontami una storia","che ore sono a New York","a che ora apre",
            "quante ore mancano","che orario ha il treno","accendi il computer","prendi nota che ore sono"})
            if(ClockReply.matches(q))throw new AssertionError(q);
        if(!ClockReply.phrase(0,0).equals("È mezzanotte in punto.")
            || !ClockReply.phrase(1,1).equals("È l’una e un minuto.")
            || !ClockReply.phrase(21,38).equals("Sono le ventuno e trentotto."))
            throw new AssertionError();
        if(!ClockReply.sameTime(ClockReply.phrase(20,38),"Sono le 20:38, signore.")
            || ClockReply.sameTime(ClockReply.phrase(20,38),"Sono le 20:39.")
            || ClockReply.sameTime(ClockReply.phrase(20,38),"Sono le venti e trentotto. Altre domande?"))
            throw new AssertionError();
        for(int h=0;h<24;h++)for(int m=0;m<60;m++)
            if(ClockReply.phrase(h,m).matches(".*[0-9].*"))throw new AssertionError();
        System.out.println("16 frasi e 1440 orari verificati");
    }
}
