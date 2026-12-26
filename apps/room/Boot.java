package it.marklviii.stanza;

import android.app.*;
import android.content.*;

public final class Boot extends BroadcastReceiver {
    @Override public void onReceive(Context c, Intent i){
        if(!Intent.ACTION_BOOT_COMPLETED.equals(i.getAction()))return;
        Alerts.restore(c);
        if(!c.getSharedPreferences("service",0).getBoolean("resume",false))return;
        NotificationManager m=c.getSystemService(NotificationManager.class);
        m.createNotificationChannel(new NotificationChannel("restore","Riattiva ascolto",NotificationManager.IMPORTANCE_DEFAULT));
        PendingIntent open=PendingIntent.getActivity(c,2,new Intent(c,Home.class)
            .setAction("it.marklviii.stanza.RESUME"),PendingIntent.FLAG_IMMUTABLE);
        m.notify(42,new Notification.Builder(c,"restore")
            .setSmallIcon(android.R.drawable.ic_btn_speak_now).setContentTitle("JARVIS Stanza")
            .setContentText("Tocca per riprendere l’ascolto dopo il riavvio.")
            .setContentIntent(open).setAutoCancel(true).build());
    }
}
