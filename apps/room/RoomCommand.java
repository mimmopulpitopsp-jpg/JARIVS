package it.marklviii.stanza;

import java.util.Locale;
import java.util.regex.Pattern;

/** Vosk can spell PC as two separate words. An explicit target wins over media intents. */
final class RoomCommand {
    private static final String PC="(?:computer|pc|pi ci|desktop|windows)";
    private static final Pattern TARGET=Pattern.compile("\\b"+PC+"\\b");

    static boolean desktop(String text){
        return TARGET.matcher(text.toLowerCase(Locale.ITALY)).find();
    }

    static boolean powerOn(String text){
        return text.matches("(accendi|sveglia) (il )?(computer|pc|pi ci)");
    }

    static float level(byte[] data,int offset,int size){
        double sum=0;
        int end=offset+size;
        for(int i=offset;i+1<end;i+=2){
            int sample=(data[i]&255)|(data[i+1]<<8);
            sum+=sample*sample;
        }
        double rms=Math.sqrt(sum/Math.max(1,size/2));
        return (float)Math.min(1,Math.sqrt(Math.max(0,rms-75)/5200));
    }
}
