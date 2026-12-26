package it.marklviii.stanza;

import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** Only accept a YouTube video identifier. Never launch an arbitrary URL from speech. */
final class VideoId {
    private static final Pattern LINK=Pattern.compile(
        "^(?:https?://)?(?:(?:www|m)\\.)?(?:youtu\\.be/|youtube\\.com/(?:watch\\?(?:[^#\\s]*&)?v=|shorts/|live/|embed/))"+
        "([a-zA-Z0-9_-]{11})(?:[?&#][^\\s]*)?$");
    private static final Pattern RESULT=Pattern.compile(
        "\"videoRenderer\"\\s*:\\s*\\{\\s*\"videoId\"\\s*:\\s*\"([a-zA-Z0-9_-]{11})\"");

    static String link(String text){
        Matcher match=LINK.matcher(text.trim());
        return match.matches()?match.group(1):null;
    }

    static String first(String html){
        Matcher match=RESULT.matcher(html);
        while(match.find()){
            String id=match.group(1);
            if(!html.contains("/shorts/"+id))return id;
        }
        return null;
    }
}
