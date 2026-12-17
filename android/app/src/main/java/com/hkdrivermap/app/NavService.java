package com.hkdrivermap.app;

import android.app.*;
import android.content.*;
import android.content.pm.ServiceInfo;
import android.os.*;

/** A visible notification with the next turn. While it shows, Android keeps the app and its GPS running with the screen off. */
public class NavService extends Service {
    static final String CH = "nav", STOP = "stop";
    static String title = "", text = "", endLabel = "";
    static NavService live;

    static Notification note(Context c) {
        PendingIntent open = PendingIntent.getActivity(c, 0, new Intent(c, MainActivity.class), PendingIntent.FLAG_IMMUTABLE);
        PendingIntent stop = PendingIntent.getService(c, 1, new Intent(c, NavService.class).setAction(STOP), PendingIntent.FLAG_IMMUTABLE);
        return new Notification.Builder(c, CH).setSmallIcon(R.drawable.ic_note).setColor(c.getColor(R.color.brand))
            .setContentTitle(title.isEmpty() ? c.getString(R.string.app_name) : title).setContentText(text)
            .setContentIntent(open).setOngoing(true).setOnlyAlertOnce(true).setCategory(Notification.CATEGORY_NAVIGATION)
            .setVisibility(Notification.VISIBILITY_PUBLIC)
            .addAction(new Notification.Action.Builder(null, endLabel.isEmpty() ? "End" : endLabel, stop).build()).build();
    }
    static void update() { if (live != null) live.getSystemService(NotificationManager.class).notify(1, note(live)); }

    @Override public int onStartCommand(Intent i, int flags, int id) {
        if (i != null && STOP.equals(i.getAction())) { if (MainActivity.live != null) MainActivity.live.sendRaw("{\"t\":\"end\"}"); else stopSelf(); return START_NOT_STICKY; }
        live = this;
        getSystemService(NotificationManager.class).createNotificationChannel(new NotificationChannel(CH, getString(R.string.app_name), NotificationManager.IMPORTANCE_LOW));
        try {
            if (Build.VERSION.SDK_INT >= 29) startForeground(1, note(this), ServiceInfo.FOREGROUND_SERVICE_TYPE_LOCATION);
            else startForeground(1, note(this));
        } catch (RuntimeException e) { stopSelf(); } // location was not allowed: navigation still works on screen
        return START_NOT_STICKY;
    }
    @Override public void onDestroy() { live = null; super.onDestroy(); }
    @Override public IBinder onBind(Intent i) { return null; }
}
