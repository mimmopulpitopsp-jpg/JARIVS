package it.marklviii.stanza;

import android.app.Activity;
import android.graphics.Color;
import android.os.Bundle;
import android.view.ViewGroup;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.ScrollView;
import android.widget.TextView;
import android.view.View;
import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.net.URLEncoder;
import java.util.ArrayList;
import java.util.List;
import org.json.JSONArray;
import org.json.JSONObject;

public final class Video extends Activity {
    private WebView web;
    private ProgressBar progress;
    private LinearLayout results;
    private boolean waitingForVideo;

    @Override protected void onCreate(Bundle state){
        super.onCreate(state);
        String query=getIntent().getStringExtra("query");
        String key=getSharedPreferences("widget",0).getString("youtube_api_key","");
        boolean autoplay=getIntent().getBooleanExtra("autoplay",false);
        waitingForVideo=autoplay;
        if(query==null||query.trim().isEmpty()||(!autoplay&&key.trim().isEmpty())){
            fallback(query==null?"":query);
            return;
        }
        LinearLayout root=new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(Color.rgb(6,16,42));
        Button close=new Button(this);
        close.setText("Chiudi video");
        close.setOnClickListener(v->finish());
        root.addView(close,new LinearLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT,ViewGroup.LayoutParams.WRAP_CONTENT));
        progress=new ProgressBar(this);
        progress.setIndeterminate(true);
        root.addView(progress,new LinearLayout.LayoutParams(
            ViewGroup.LayoutParams.WRAP_CONTENT,ViewGroup.LayoutParams.WRAP_CONTENT));
        TextView heading=new TextView(this);
        heading.setText(autoplay?"Cerco su YouTube…":"Scegli un video");
        heading.setTextColor(Color.WHITE);
        heading.setTextSize(24);
        root.addView(heading,new LinearLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT,ViewGroup.LayoutParams.WRAP_CONTENT));
        results=new LinearLayout(this);
        results.setOrientation(LinearLayout.VERTICAL);
        ScrollView list=new ScrollView(this);
        list.addView(results);
        root.addView(list,new LinearLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT,0,1));
        web=new WebView(this);
        WebSettings settings=web.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(false);
        settings.setAllowFileAccess(false);
        settings.setAllowContentAccess(false);
        settings.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        settings.setMediaPlaybackRequiresUserGesture(false);
        web.setWebViewClient(new WebViewClient(){
            @Override public boolean shouldOverrideUrlLoading(WebView view,WebResourceRequest request){
                return request.isForMainFrame();
            }
        });
        web.setVisibility(View.GONE);
        root.addView(web,new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT,0,1));
        setContentView(root);
        new Thread(()->{
            try{
                if(autoplay){
                    String id=resolve(query,key);
                    runOnUiThread(()->{
                        if(isFinishing()||isDestroyed())return;
                        waitingForVideo=false;
                        if(id!=null&&Cook.watch(this,id))finish();
                        else fallback(query);
                    });
                    return;
                }
                List<VideoItem> videos=findVideos(query,key,false);
                runOnUiThread(()->{
                    if(isFinishing()||isDestroyed())return;
                    progress.setVisibility(android.view.View.GONE);
                    for(VideoItem video:videos){
                        Button choice=new Button(this);
                        choice.setText(video.title);
                        choice.setOnClickListener(v->{
                            heading.setVisibility(View.GONE);
                            Music.stop();
                            list.setVisibility(View.GONE);
                            Button external=new Button(this);
                            external.setText("Apri in YouTube");
                            external.setOnClickListener(t->{if(Cook.watch(this,video.id))finish();});
                            root.addView(external);
                            web.setVisibility(View.VISIBLE);
                            web.loadDataWithBaseURL("https://it.marklviii.stanza/",
                                playerPage(video.id),"text/html","UTF-8",null);
                        });
                        results.addView(choice,new LinearLayout.LayoutParams(
                            ViewGroup.LayoutParams.MATCH_PARENT,ViewGroup.LayoutParams.WRAP_CONTENT));
                    }
                });
            }catch(Exception e){
                android.util.Log.w("Stanza","Ricerca video YouTube non riuscita · "+e.getClass().getSimpleName());
                runOnUiThread(()->{if(!isFinishing()&&!isDestroyed())fallback(query);});
            }
        },"JarvisVideoSearch").start();
    }

    private String resolve(String query,String key)throws Exception{
        if(!key.trim().isEmpty()){
            try{return findVideos(query,key,true).get(0).id;}
            catch(Exception unavailable){/* use the public results page below */}
        }
        // Like the desktop search, read only result metadata. YouTube handles playback.
        // A generic search cannot guarantee a live broadcast, so let the user choose.
        if(query.matches("(?i).*\\bdiretta\\b.*"))return null;
        String url="https://www.youtube.com/results?search_query="+URLEncoder.encode(query,"UTF-8")+
            "&sp=EgIQAQ%253D%253D";
        HttpURLConnection con=(HttpURLConnection)new URL(url).openConnection();
        con.setConnectTimeout(3500);
        con.setReadTimeout(4000);
        con.setInstanceFollowRedirects(false);
        try{
            if(con.getResponseCode()!=200)return null;
            try(InputStream in=con.getInputStream();ByteArrayOutputStream out=new ByteArrayOutputStream()){
                byte[] buf=new byte[8192];
                int n;
                while(out.size()<2*1024*1024&&(n=in.read(buf))!=-1)out.write(buf,0,n);
                return VideoId.first(out.toString("UTF-8"));
            }
        }finally{con.disconnect();}
    }

    private List<VideoItem> findVideos(String query,String key,boolean autoplay)throws Exception{
        boolean live=query.toLowerCase(java.util.Locale.ROOT).contains("diretta");
        String term=query.replaceAll("(?i)(in )?diretta( di)?","").trim();
        String url="https://www.googleapis.com/youtube/v3/search?part=id,snippet&type=video"
            +(autoplay?"&maxResults=1":"&videoEmbeddable=true&maxResults=5")+(live?"&eventType=live":"")
            +"&key="+URLEncoder.encode(key,"UTF-8")+"&q="+URLEncoder.encode(term,"UTF-8");
        HttpURLConnection con=(HttpURLConnection)new URL(url).openConnection();
        con.setConnectTimeout(7000);
        con.setReadTimeout(7000);
        try{
            int code=con.getResponseCode();
            InputStream stream=code>=400?con.getErrorStream():con.getInputStream();
            if(code>=400)throw new java.io.IOException("YouTube API "+code);
            try(InputStream in=stream;ByteArrayOutputStream out=new ByteArrayOutputStream()){
                byte[] buf=new byte[8192];
                int n;
                while((n=in.read(buf))!=-1)out.write(buf,0,n);
                JSONArray items=new JSONObject(out.toString("UTF-8")).optJSONArray("items");
                List<VideoItem> videos=new ArrayList<>();
                if(items!=null)for(int i=0;i<items.length();i++){
                    JSONObject item=items.optJSONObject(i);
                    if(item==null)continue;
                    JSONObject idObject=item.optJSONObject("id");
                    JSONObject snippet=item.optJSONObject("snippet");
                    if(idObject==null||snippet==null)continue;
                    String id=idObject.optString("videoId","");
                    if(id.matches("[A-Za-z0-9_-]{11}"))
                        videos.add(new VideoItem(id,snippet.optString("title","Video YouTube")));
                }
                if(videos.isEmpty())throw new java.io.IOException("Nessun video incorporabile");
                return videos;
            }
        }finally{con.disconnect();}
    }

    private static final class VideoItem {
        final String id,title;
        VideoItem(String id,String title){this.id=id;this.title=title;}
    }

    private String playerPage(String id){
        return "<!doctype html><html lang=\"it\"><meta charset=\"utf-8\">"
            +"<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
            +"<style>html,body{height:100%;margin:0;background:#06102a}"
            +"iframe{width:100%;height:100%;border:0}</style>"
            +"<iframe src=\"https://www.youtube-nocookie.com/embed/"+id
            +"?autoplay=1&playsinline=1\" allow=\"autoplay; encrypted-media; picture-in-picture\" "
            +"allowfullscreen title=\"Video YouTube\"></iframe></html>";
    }

    private void fallback(String query){
        String result=Cook.youtube(this,query);
        android.widget.Toast.makeText(this,result,android.widget.Toast.LENGTH_SHORT).show();
        finish();
    }

    @Override protected void onStop(){
        super.onStop();
        // A later voice command or switching apps cancels this pending launch.
        if(waitingForVideo&&!isChangingConfigurations())finish();
    }

    @Override public void onBackPressed(){finish();}

    @Override protected void onDestroy(){
        if(web!=null){web.stopLoading();web.destroy();web=null;}
        super.onDestroy();
    }
}
