package com.hkdrivermap.app;

import android.Manifest;
import android.app.Activity;
import android.content.*;
import android.content.pm.PackageManager;
import android.graphics.Insets;
import android.location.*;
import android.media.*;
import android.net.Uri;
import android.os.*;
import android.speech.*;
import android.speech.tts.*;
import android.view.*;
import android.webkit.*;
import android.widget.FrameLayout;
import androidx.webkit.*;
import com.android.billingclient.api.*;
import java.io.File;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.nio.file.Files;
import java.util.*;
import org.json.*;

/** Shows the map site and lends it the phone's own GPS, voice and microphone. Messages are JSON with a "t" (type); only our own site can send them. */
public class MainActivity extends Activity implements LocationListener {
    static final String SITE = "https://hk-driver-map.pages.dev", HOST = "hk-driver-map.pages.dev";
    static final int ASK_GPS = 1, ASK_MIC = 2, ASK_NOTE = 3;
    static MainActivity live;

    private WebView web;
    private JavaScriptReplyProxy page;
    private final Handler ui = new Handler(Looper.getMainLooper());
    private LocationManager gps;
    private boolean wantGps, gpsOn, nav, shown, ttsReady, failed;
    private long lastSat;
    private TextToSpeech tts;
    private String askedVoices, ttsLang = "", micLang = "zh-HK";
    private final List<JSONObject> waiting = new ArrayList<>();
    private AudioManager audio;
    private AudioFocusRequest focus;
    private int talking;
    private SpeechRecognizer ear;

    @Override protected void onCreate(Bundle b) {
        super.onCreate(b);
        live = this;
        gps = getSystemService(LocationManager.class);
        audio = getSystemService(AudioManager.class);
        WebView.setWebContentsDebuggingEnabled(BuildConfig.DEBUG);
        web = new WebView(this);
        FrameLayout box = new FrameLayout(this);
        box.setBackgroundColor(getColor(R.color.brand));
        box.addView(web, new FrameLayout.LayoutParams(-1, -1));
        // keep clear of the status bar, the gesture bar, camera cut-outs and the keyboard
        box.setOnApplyWindowInsetsListener((v, in) -> {
            if (Build.VERSION.SDK_INT >= 30) {
                Insets i = in.getInsets(WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout() | WindowInsets.Type.ime());
                v.setPadding(i.left, i.top, i.right, i.bottom);
                return WindowInsets.CONSUMED;
            }
            v.setPadding(in.getSystemWindowInsetLeft(), in.getSystemWindowInsetTop(), in.getSystemWindowInsetRight(), in.getSystemWindowInsetBottom());
            return in.consumeSystemWindowInsets();
        });
        setContentView(box);
        if (Build.VERSION.SDK_INT >= 30) getWindow().setDecorFitsSystemWindows(false);

        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setAllowFileAccess(false);
        s.setAllowContentAccess(false);
        s.setMediaPlaybackRequiresUserGesture(false);
        s.setTextZoom(100);
        s.setUserAgentString(s.getUserAgentString() + " HKDriverMapApp/" + BuildConfig.VERSION_NAME);
        web.setRendererPriorityPolicy(WebView.RENDERER_PRIORITY_IMPORTANT, false); // the page must keep working with the screen off
        web.setWebChromeClient(new WebChromeClient());
        web.setWebViewClient(new WebViewClient() {
            @Override public boolean shouldOverrideUrlLoading(WebView v, WebResourceRequest r) {
                Uri u = r.getUrl();
                if ("https".equals(u.getScheme()) && HOST.equals(u.getHost())) return false;
                if (r.isForMainFrame()) openOutside(u);
                return true;
            }
            @Override public void onReceivedError(WebView v, WebResourceRequest r, WebResourceError e) {
                if (r.isForMainFrame()) { failed = true; v.loadDataWithBaseURL(null, OFFLINE, "text/html", "utf-8", null); }
            }
            @Override public boolean onRenderProcessGone(WebView v, RenderProcessGoneDetail d) { endNav(); recreate(); return true; }
        });
        if (WebViewFeature.isFeatureSupported(WebViewFeature.WEB_MESSAGE_LISTENER))
            WebViewCompat.addWebMessageListener(web, "AppNative", Collections.singleton(SITE), (v, m, origin, main, reply) -> { if (main) { page = reply; heard(m.getData()); } });

        tts = new TextToSpeech(this, st -> ui.post(() -> {
            ttsReady = st == TextToSpeech.SUCCESS;
            if (ttsReady) { tts.setAudioAttributes(VOICE); tts.setOnUtteranceProgressListener(TALK); }
            for (JSONObject o : waiting) say(o);
            waiting.clear();
            if (ttsReady && askedVoices != null) try { sendVoices(askedVoices); } catch (JSONException ignored) {}
        }));
        startBilling();
        web.loadUrl(SITE + "/");
    }
    private static final AudioAttributes VOICE = new AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_ASSISTANCE_NAVIGATION_GUIDANCE).setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build();
    private static final String OFFLINE = "<meta name=viewport content='width=device-width'><body style='font:18px sans-serif;background:#0f3d3e;color:#fff;display:grid;place-items:center;height:90vh;text-align:center'><div><p>開唔到地圖，請檢查網絡。<br>Cannot load the map. Check your connection.</p><a href='" + SITE + "/' style='display:inline-block;padding:14px 28px;border-radius:12px;background:#fff;color:#0f3d3e;font-weight:bold;text-decoration:none'>再試 Retry</a></div>";

    private void openOutside(Uri u) {
        if (!Arrays.asList("https", "http", "geo", "tel", "mailto").contains(String.valueOf(u.getScheme()))) return;
        try { startActivity(new Intent(Intent.ACTION_VIEW, u).addCategory(Intent.CATEGORY_BROWSABLE)); } catch (ActivityNotFoundException ignored) {}
    }

    // ---- messages ----
    void sendRaw(String json) { ui.post(() -> { if (page != null) try { page.postMessage(json); } catch (RuntimeException ignored) {} }); }
    private void send(String type, Object... kv) {
        try { JSONObject o = new JSONObject().put("t", type); for (int i = 0; i < kv.length; i += 2) o.put((String) kv[i], kv[i + 1]); sendRaw(o.toString()); } catch (JSONException ignored) {}
    }
    private void heard(String data) {
        try {
            JSONObject o = new JSONObject(data);
            switch (o.getString("t")) {
                case "gps": wantGps = true; startGps(true); break;
                case "say": if (ttsReady) say(o); else if (tts != null) waiting.add(o); break;
                case "voices": if (ttsReady) sendVoices(o.optString("lang", "zh-HK")); else if (tts != null) askedVoices = o.optString("lang", "zh-HK"); break;
                case "hush": waiting.clear(); if (ttsReady) tts.stop(); quiet(); break;
                case "nav": if (o.getBoolean("on")) startNav(o); else endNav(); break;
                case "note": NavService.title = o.optString("title"); NavService.text = o.optString("text"); NavService.update(); break;
                case "listen": micLang = o.optString("lang", "zh-HK"); listen(); break;
                case "unlisten": if (ear != null) ear.cancel(); send("earEnd"); break;
                case "pro": sendPro(null); break;
                case "buy": buy(); break;
                case "restore": checkPro(); break;
                case "manage": openOutside(Uri.parse("https://play.google.com/store/account/subscriptions?sku=" + PRO_ID + "&package=" + getPackageName())); break;
            }
        } catch (JSONException ignored) {}
    }

    // ---- Pro: a monthly subscription through Google Play (3D navigation and the choice of voice). The page only shows or hides; the answer is kept for use without a connection. ----
    static final String PRO_ID = "pro_monthly";
    private BillingClient bill;
    private boolean billReady;
    private ProductDetails proItem;
    private SharedPreferences store() { return getSharedPreferences("pro", MODE_PRIVATE); }
    private void startBilling() {
        bill = BillingClient.newBuilder(this).setListener((r, list) -> ui.post(() -> bought(r, list)))
            .enablePendingPurchases(PendingPurchasesParams.newBuilder().enableOneTimeProducts().build()).enableAutoServiceReconnection().build();
        connectBilling();
    }
    private void connectBilling() {
        if (bill == null || billReady) return;
        bill.startConnection(new BillingClientStateListener() {
            @Override public void onBillingSetupFinished(BillingResult r) { ui.post(() -> { billReady = r.getResponseCode() == BillingClient.BillingResponseCode.OK; if (billReady) { checkPro(); loadItem(); } }); }
            @Override public void onBillingServiceDisconnected() { ui.post(() -> billReady = false); }
        });
    }
    private void checkPro() {
        if (!billReady) { connectBilling(); sendPro(null); return; }
        bill.queryPurchasesAsync(QueryPurchasesParams.newBuilder().setProductType(BillingClient.ProductType.SUBS).build(), (r, list) -> ui.post(() -> {
            if (r.getResponseCode() != BillingClient.BillingResponseCode.OK) { sendPro(null); return; }
            boolean on = false;
            for (Purchase p : list) if (p.getProducts().contains(PRO_ID) && p.getPurchaseState() == Purchase.PurchaseState.PURCHASED) { on = true; acknowledge(p); }
            store().edit().putBoolean("on", on).apply(); sendPro(null);
        }));
    }
    private void loadItem() {
        QueryProductDetailsParams q = QueryProductDetailsParams.newBuilder().setProductList(Collections.singletonList(
            QueryProductDetailsParams.Product.newBuilder().setProductId(PRO_ID).setProductType(BillingClient.ProductType.SUBS).build())).build();
        bill.queryProductDetailsAsync(q, (r, res) -> ui.post(() -> { List<ProductDetails> list = res.getProductDetailsList(); if (!list.isEmpty()) { proItem = list.get(0); sendPro(null); } }));
    }
    /** the offer to buy: the free week if Google says this person may still have it, otherwise the plain monthly price */
    private ProductDetails.SubscriptionOfferDetails offer() {
        List<ProductDetails.SubscriptionOfferDetails> all = proItem == null ? null : proItem.getSubscriptionOfferDetails();
        if (all == null || all.isEmpty()) return null;
        for (ProductDetails.SubscriptionOfferDetails o : all) for (ProductDetails.PricingPhase ph : o.getPricingPhases().getPricingPhaseList()) if (ph.getPriceAmountMicros() == 0) return o;
        return all.get(0);
    }
    private void sendPro(String err) {
        ProductDetails.SubscriptionOfferDetails o = offer();
        String price = ""; boolean trial = false;
        if (o != null) for (ProductDetails.PricingPhase ph : o.getPricingPhases().getPricingPhaseList()) { if (ph.getPriceAmountMicros() == 0) trial = true; else price = ph.getFormattedPrice(); }
        try {
            JSONObject m = new JSONObject().put("t", "pro").put("on", store().getBoolean("on", false)).put("os", "android").put("trial", o == null || trial);
            if (!price.isEmpty()) m.put("price", price);
            if (err != null) m.put("err", err);
            sendRaw(m.toString());
        } catch (JSONException ignored) {}
    }
    private void buy() {
        ProductDetails.SubscriptionOfferDetails o = offer();
        if (!billReady || o == null) { connectBilling(); sendPro("none"); return; }
        BillingFlowParams p = BillingFlowParams.newBuilder().setProductDetailsParamsList(Collections.singletonList(
            BillingFlowParams.ProductDetailsParams.newBuilder().setProductDetails(proItem).setOfferToken(o.getOfferToken()).build())).build();
        int c = bill.launchBillingFlow(this, p).getResponseCode();
        if (c != BillingClient.BillingResponseCode.OK) sendPro(c == BillingClient.BillingResponseCode.ITEM_ALREADY_OWNED ? null : "fail");
        if (c == BillingClient.BillingResponseCode.ITEM_ALREADY_OWNED) checkPro();
    }
    private void bought(BillingResult r, List<Purchase> list) {
        int c = r.getResponseCode();
        if (c == BillingClient.BillingResponseCode.OK && list != null) {
            for (Purchase p : list) if (p.getProducts().contains(PRO_ID) && p.getPurchaseState() == Purchase.PurchaseState.PURCHASED) { acknowledge(p); store().edit().putBoolean("on", true).apply(); }
            sendPro(null);
        } else if (c == BillingClient.BillingResponseCode.ITEM_ALREADY_OWNED) checkPro();
        else sendPro(c == BillingClient.BillingResponseCode.USER_CANCELED ? null : "fail");
    }
    private void acknowledge(Purchase p) { // Google refunds a purchase that is not acknowledged within 3 days
        if (!p.isAcknowledged()) bill.acknowledgePurchase(AcknowledgePurchaseParams.newBuilder().setPurchaseToken(p.getPurchaseToken()).build(), r -> {});
    }

    // ---- GPS ----
    private boolean allowed(String p) { return checkSelfPermission(p) == PackageManager.PERMISSION_GRANTED; }
    private void startGps(boolean ask) {
        if (gpsOn || !wantGps) return;
        boolean fine = allowed(Manifest.permission.ACCESS_FINE_LOCATION), coarse = allowed(Manifest.permission.ACCESS_COARSE_LOCATION);
        if (!fine && !coarse) {
            if (ask) requestPermissions(new String[]{Manifest.permission.ACCESS_FINE_LOCATION, Manifest.permission.ACCESS_COARSE_LOCATION}, ASK_GPS);
            return;
        }
        boolean any = false;
        for (String p : new String[]{LocationManager.GPS_PROVIDER, LocationManager.NETWORK_PROVIDER})
            try {
                if (!gps.getAllProviders().contains(p) || (!fine && p.equals(LocationManager.GPS_PROVIDER))) continue;
                gps.requestLocationUpdates(p, 1000, 0, this, Looper.getMainLooper());
                any |= gps.isProviderEnabled(p);
                Location l = gps.getLastKnownLocation(p);
                if (l != null && System.currentTimeMillis() - l.getTime() < 60000) onLocationChanged(l);
            } catch (SecurityException | IllegalArgumentException ignored) {}
        gpsOn = true;
        if (!any) send("locErr", "code", 2);
    }
    private void stopGps() { gps.removeUpdates(this); gpsOn = false; }
    @Override public void onLocationChanged(Location l) {
        boolean sat = LocationManager.GPS_PROVIDER.equals(l.getProvider());
        if (sat) lastSat = SystemClock.elapsedRealtime();
        else if (SystemClock.elapsedRealtime() - lastSat < 10000) return; // a rough network position must not pull the car off the road
        JSONObject o = new JSONObject();
        try {
            o.put("t", "loc").put("latitude", l.getLatitude()).put("longitude", l.getLongitude()).put("accuracy", l.getAccuracy())
             .put("speed", l.hasSpeed() ? l.getSpeed() : JSONObject.NULL).put("heading", l.hasBearing() ? l.getBearing() : JSONObject.NULL);
            sendRaw(o.toString());
        } catch (JSONException ignored) {}
    }
    @Override public void onProviderEnabled(String p) {}
    @Override public void onProviderDisabled(String p) {}
    @Override public void onStatusChanged(String p, int s, Bundle b) {}

    // ---- navigation ----
    private final Runnable tick = new Runnable() { // page timers slow down with the screen off; tunnels need a steady one
        @Override public void run() { if (!nav) return; if (!shown) send("tick"); ui.postDelayed(this, 1000); }
    };
    private void startNav(JSONObject o) {
        NavService.title = o.optString("title"); NavService.text = ""; NavService.endLabel = o.optString("end");
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        if (!nav) { nav = true; ui.postDelayed(tick, 1000); }
        if (Build.VERSION.SDK_INT >= 33 && !allowed(Manifest.permission.POST_NOTIFICATIONS)) requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, ASK_NOTE);
        if (shown && (allowed(Manifest.permission.ACCESS_FINE_LOCATION) || allowed(Manifest.permission.ACCESS_COARSE_LOCATION)))
            try { startForegroundService(new Intent(this, NavService.class)); } catch (RuntimeException ignored) {}
    }
    private void endNav() {
        nav = false;
        getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        stopService(new Intent(this, NavService.class));
        if (!shown) stopGps();
    }

    // ---- voice ----
    private void say(JSONObject o) {
        String lang = o.optString("lang", "zh-HK");
        if (!ttsReady) { send("noVoice"); return; }
        String want = o.optString("voice"), key = lang + "|" + want;
        if (!key.equals(ttsLang)) {
            boolean ok = false;
            if (!want.isEmpty()) for (Voice v : voices(lang)) if (v.getName().equals(want)) ok = tts.setVoice(v) == TextToSpeech.SUCCESS;
            if (!ok) for (String tag : lang.equals("zh-HK") ? new String[]{"yue-HK", "zh-HK"} : new String[]{lang, lang.split("-")[0]}) {
                int r = tts.setLanguage(Locale.forLanguageTag(tag));
                if (r >= TextToSpeech.LANG_AVAILABLE) { ok = true; break; }
            }
            if (!ok) { send("noVoice"); return; }
            ttsLang = key;
        }
        boolean queue = o.optBoolean("queue");
        if (!queue) talking = 0;
        if (focus == null) focus = new AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN_TRANSIENT_MAY_DUCK).setAudioAttributes(VOICE).build();
        audio.requestAudioFocus(focus); // music gets quieter while we speak
        talking++;
        tts.speak(o.optString("text"), queue ? TextToSpeech.QUEUE_ADD : TextToSpeech.QUEUE_FLUSH, null, "u" + SystemClock.elapsedRealtimeNanos());
    }
    private List<Voice> voices(String lang) { // the ones on this phone for the language; Cantonese and Mandarin must not be mixed up
        List<Voice> l = new ArrayList<>();
        Set<Voice> all = null;
        try { all = tts.getVoices(); } catch (RuntimeException ignored) {} // some speech engines fail here
        if (all != null) for (Voice v : all) {
            String tag = v.getLocale().toLanguageTag();
            boolean fits = lang.equals("zh-HK") ? tag.startsWith("yue") || tag.equals("zh-HK") : lang.equals("zh-CN") ? tag.equals("zh-CN") || tag.equals("cmn-CN") : tag.split("-")[0].equals(lang.split("-")[0]);
            if (fits && !v.getName().endsWith("-language") /* just the default again */ && !v.isNetworkConnectionRequired() && !v.getFeatures().contains(TextToSpeech.Engine.KEY_FEATURE_NOT_INSTALLED)) l.add(v);
        }
        l.sort(Comparator.comparing((Voice v) -> !v.getLocale().toLanguageTag().equals(lang)).thenComparing(Voice::getName));
        return l;
    }
    private void sendVoices(String lang) throws JSONException {
        JSONArray a = new JSONArray();
        int n = 0;
        List<Voice> vs = voices(lang);
        for (Voice v : vs) { String c = v.getLocale().getCountry(); a.put(new JSONObject().put("id", v.getName()).put("g", sexes().getString(v.getName(), "")).put("name", lang.endsWith("-" + c) || c.isEmpty() ? "" : "(" + c + ")")); }
        send("voices", "lang", lang, "list", a);
        probeVoices(lang, vs);
    }

    // ---- male or female? Android does not say, so each voice reads one sentence into a file once and its pitch decides ----
    private TextToSpeech probe;
    private final ArrayDeque<Voice> toProbe = new ArrayDeque<>();
    private String probeLang;
    private SharedPreferences sexes() { return getSharedPreferences("voiceSex", MODE_PRIVATE); }
    private File probeFile() { return new File(getCacheDir(), "voice-probe.wav"); }
    private void probeVoices(String lang, List<Voice> vs) {
        probeLang = lang;
        for (Voice v : vs) if (!sexes().contains(v.getName()) && !toProbe.contains(v)) toProbe.add(v);
        if (toProbe.isEmpty() || probe != null) return;
        probe = new TextToSpeech(this, st -> ui.post(() -> {
            if (probe == null) return;
            if (st != TextToSpeech.SUCCESS) { stopProbe(); return; }
            probe.setOnUtteranceProgressListener(PROBE); nextProbe();
        }));
    }
    private void nextProbe() {
        Voice v = toProbe.poll();
        if (v == null) { stopProbe(); try { sendVoices(probeLang); } catch (JSONException ignored) {} return; }
        String l = v.getLocale().getLanguage();
        boolean zh = l.equals("yue") || l.equals("zh") || l.equals("cmn");
        if (probe.setVoice(v) != TextToSpeech.SUCCESS || probe.synthesizeToFile(zh ? "前面路口左轉，之後請靠左行。" : "At the next junction, turn left, then keep left.", null, probeFile(), v.getName()) != TextToSpeech.SUCCESS) { sexes().edit().putString(v.getName(), "").apply(); nextProbe(); }
    }
    private void stopProbe() { if (probe != null) probe.shutdown(); probe = null; toProbe.clear(); }
    private final UtteranceProgressListener PROBE = new UtteranceProgressListener() {
        @Override public void onStart(String id) {}
        @Override public void onDone(String id) { String s = pitchSex(probeFile()); ui.post(() -> { sexes().edit().putString(id, s).apply(); if (probe != null) nextProbe(); }); }
        @Override public void onError(String id) { ui.post(() -> { sexes().edit().putString(id, "").apply(); if (probe != null) nextProbe(); }); }
    };
    /** "m" or "f" from the voice's middle pitch (below 165 Hz is a man's voice), "" if the file cannot tell */
    static String pitchSex(File f) {
        try {
            byte[] b = Files.readAllBytes(f.toPath());
            ByteBuffer bb = ByteBuffer.wrap(b).order(ByteOrder.LITTLE_ENDIAN);
            int rate = bb.getInt(24), p = 12;
            if (bb.getShort(22) != 1 || bb.getShort(34) != 16) return "";
            while (true) { if (p + 8 > b.length) return ""; int id = bb.getInt(p), len = bb.getInt(p + 4); p += 8; if (id == 0x61746164) break; p += len; } // find the "data" part
            int n = (b.length - p) / 2, win = rate / 25, lo = rate / 400, hi = rate / 70;
            float[] x = new float[n];
            for (int i = 0; i < n; i++) x[i] = bb.getShort(p + 2 * i);
            List<Float> f0 = new ArrayList<>();
            double[] r = new double[hi + 1];
            for (int s = 0; s + win + hi < n; s += win / 2) {
                double e = 0; for (int i = 0; i < win; i++) e += x[s + i] * x[s + i];
                if (e / win < 250000) continue; // too quiet: a pause between words
                double best = 0;
                for (int lag = lo; lag <= hi; lag++) { double c = 0, e2 = 0; for (int i = 0; i < win; i++) { c += x[s + i] * x[s + i + lag]; e2 += x[s + i + lag] * x[s + i + lag]; } r[lag] = c / Math.sqrt(e * e2 + 1); best = Math.max(best, r[lag]); }
                if (best < 0.6) continue; // not a voiced sound
                for (int lag = lo + 1; lag < hi; lag++) if (r[lag] >= 0.9 * best && r[lag] >= r[lag - 1] && r[lag] >= r[lag + 1]) { f0.add((float) rate / lag); break; } // the first strong peak, so a high voice is not read an octave low
            }
            if (f0.size() < 5) return "";
            Collections.sort(f0);
            return f0.get(f0.size() / 2) < 165 ? "m" : "f";
        } catch (Exception e) { return ""; }
    }
    private void quiet() { talking = 0; if (focus != null) audio.abandonAudioFocusRequest(focus); }
    private final UtteranceProgressListener TALK = new UtteranceProgressListener() {
        private void over() { ui.post(() -> { if (--talking <= 0) quiet(); }); }
        @Override public void onStart(String id) {}
        @Override public void onDone(String id) { over(); }
        @Override public void onError(String id) { over(); }
        @Override public void onError(String id, int code) { over(); }
    };

    // ---- microphone ----
    private void listen() {
        if (!SpeechRecognizer.isRecognitionAvailable(this)) { send("earErr", "error", "not-allowed"); send("earEnd"); return; }
        if (!allowed(Manifest.permission.RECORD_AUDIO)) { requestPermissions(new String[]{Manifest.permission.RECORD_AUDIO}, ASK_MIC); return; }
        if (ear == null) {
            ear = SpeechRecognizer.createSpeechRecognizer(this);
            ear.setRecognitionListener(new RecognitionListener() {
                @Override public void onResults(Bundle b) {
                    ArrayList<String> r = b.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION);
                    if (r == null || r.isEmpty()) send("earErr", "error", "no-speech"); else send("ear", "list", new JSONArray(r));
                    send("earEnd");
                }
                @Override public void onError(int e) { send("earErr", "error", e == SpeechRecognizer.ERROR_INSUFFICIENT_PERMISSIONS ? "not-allowed" : "no-speech"); send("earEnd"); }
                @Override public void onReadyForSpeech(Bundle b) {}
                @Override public void onBeginningOfSpeech() {}
                @Override public void onRmsChanged(float v) {}
                @Override public void onBufferReceived(byte[] b) {}
                @Override public void onEndOfSpeech() {}
                @Override public void onPartialResults(Bundle b) {}
                @Override public void onEvent(int t, Bundle b) {}
            });
        }
        ear.startListening(new Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH).putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
            .putExtra(RecognizerIntent.EXTRA_LANGUAGE, micLang.equals("zh-HK") ? "yue-Hant-HK" : micLang).putExtra(RecognizerIntent.EXTRA_MAX_RESULTS, 3));
    }

    @Override public void onRequestPermissionsResult(int code, String[] p, int[] r) {
        boolean ok = false; for (int x : r) ok |= x == PackageManager.PERMISSION_GRANTED;
        if (code == ASK_GPS) { if (ok) startGps(false); else send("locErr", "code", 1); }
        else if (code == ASK_MIC) { if (ok) listen(); else { send("earErr", "error", "not-allowed"); send("earEnd"); } }
        else if (code == ASK_NOTE && ok) NavService.update();
    }

    // ---- life of the screen: without a navigation running, GPS stops as soon as the app is out of sight ----
    @Override protected void onStart() { super.onStart(); shown = true; startGps(false); if (billReady) checkPro(); if (failed) { failed = false; web.loadUrl(SITE + "/"); } }
    @Override protected void onStop() { shown = false; if (!nav) stopGps(); super.onStop(); }
    @Override protected void onDestroy() {
        if (live == this) live = null;
        nav = false; stopGps(); stopService(new Intent(this, NavService.class));
        stopProbe();
        if (bill != null) bill.endConnection();
        if (tts != null) { tts.stop(); tts.shutdown(); } if (ear != null) ear.destroy();
        page = null; web.destroy(); super.onDestroy();
    }
    @SuppressWarnings("deprecation")
    @Override public void onBackPressed() { // first close what is open on the page; then leave the app, keeping a navigation running
        if (!"/".equals(Uri.parse(String.valueOf(web.getUrl())).getPath()) && web.canGoBack()) { web.goBack(); return; }
        web.evaluateJavascript("!!(window.appBack && appBack())", r -> { if (!"true".equals(r)) moveTaskToBack(true); });
    }
}
