import AVFoundation
import CoreLocation
import Speech
import StoreKit
import UIKit
import WebKit

let HOST = "hk-driver-map.pages.dev", SITE = URL(string: "https://hk-driver-map.pages.dev/")!

@main class AppDelegate: UIResponder, UIApplicationDelegate {
    var window: UIWindow?
    func application(_ a: UIApplication, didFinishLaunchingWithOptions o: [UIApplication.LaunchOptionsKey: Any]?) -> Bool {
        window = UIWindow(frame: UIScreen.main.bounds)
        window!.rootViewController = MapScreen()
        window!.makeKeyAndVisible()
        return true
    }
}

/// Shows the map site and lends it the phone's own GPS, voice and microphone.
/// Same messages as the Android app (android/): JSON with a "t" (type); only our own site can send them.
class MapScreen: UIViewController, WKScriptMessageHandler, WKNavigationDelegate, WKUIDelegate, CLLocationManagerDelegate, AVSpeechSynthesizerDelegate {
    private var web: WKWebView!
    private let offline = UIStackView()
    private let gps = CLLocationManager()
    private var wantGps = false, gpsOn = false, nav = false, shown = true
    private var ticker: Timer?
    private let voice = AVSpeechSynthesizer()
    private var talking = 0
    private var engine: AVAudioEngine?, request: SFSpeechAudioBufferRecognitionRequest?, hearing: SFSpeechRecognitionTask?, silence: Timer?
    private var listening = false

    override func viewDidLoad() {
        super.viewDidLoad()
        view.backgroundColor = UIColor(named: "Brand")
        let c = WKWebViewConfiguration()
        c.limitsNavigationsToAppBoundDomains = true
        c.allowsInlineMediaPlayback = true
        c.mediaTypesRequiringUserActionForPlayback = []
        c.applicationNameForUserAgent = "HKDriverMapApp/1.0"
        if #available(iOS 17.0, *) { c.preferences.inactiveSchedulingPolicy = .none } // the page must keep working with the screen off
        c.userContentController.add(Weak(self), name: "app")
        c.userContentController.addUserScript(WKUserScript(source: "if (location.origin === 'https://\(HOST)') window.AppNative = {postMessage(s) { webkit.messageHandlers.app.postMessage(s); }};", injectionTime: .atDocumentStart, forMainFrameOnly: true))
        web = WKWebView(frame: .zero, configuration: c)
        web.navigationDelegate = self
        web.uiDelegate = self
        web.allowsBackForwardNavigationGestures = true
        web.allowsLinkPreview = false
        web.isOpaque = false
        web.backgroundColor = .clear
        web.scrollView.contentInsetAdjustmentBehavior = .never // the page keeps clear of the notch by itself
        web.scrollView.bounces = false
        #if DEBUG
        if #available(iOS 16.4, *) { web.isInspectable = true }
        #endif
        fill(web)

        let t = UILabel()
        t.text = "開唔到地圖，請檢查網絡。\nCannot load the map. Check your connection."
        t.numberOfLines = 0; t.textAlignment = .center; t.textColor = .white; t.font = .preferredFont(forTextStyle: .body)
        let b = UIButton(configuration: .filled(), primaryAction: UIAction(title: "再試 Retry") { [weak self] _ in self?.load() })
        b.configuration?.baseBackgroundColor = .white
        b.configuration?.baseForegroundColor = UIColor(named: "Brand")
        offline.axis = .vertical; offline.spacing = 20; offline.alignment = .center; offline.isHidden = true
        offline.addArrangedSubview(t); offline.addArrangedSubview(b)
        offline.translatesAutoresizingMaskIntoConstraints = false
        view.addSubview(offline)
        NSLayoutConstraint.activate([offline.centerYAnchor.constraint(equalTo: view.centerYAnchor), offline.leadingAnchor.constraint(equalTo: view.leadingAnchor, constant: 24), offline.trailingAnchor.constraint(equalTo: view.trailingAnchor, constant: -24)])

        gps.delegate = self
        gps.desiredAccuracy = kCLLocationAccuracyBest
        gps.pausesLocationUpdatesAutomatically = false
        voice.delegate = self
        let n = NotificationCenter.default
        n.addObserver(self, selector: #selector(hidden), name: UIApplication.didEnterBackgroundNotification, object: nil)
        n.addObserver(self, selector: #selector(visible), name: UIApplication.willEnterForegroundNotification, object: nil)
        startStore()
        load()
    }
    private func fill(_ v: UIView) { v.frame = view.bounds; v.autoresizingMask = [.flexibleWidth, .flexibleHeight]; view.addSubview(v) }
    private func load() { offline.isHidden = true; web.isHidden = false; web.load(URLRequest(url: SITE)) }

    // ---- life of the screen: without a navigation running, GPS stops as soon as the app is out of sight ----
    @objc private func hidden() { shown = false; if !nav { stopGps() }; if listening { stopListening(nil) } }
    @objc private func visible() { shown = true; startGps(); Task { await checkPro() }; if !offline.isHidden { load() } }

    // ---- the web page ----
    func webView(_ w: WKWebView, decidePolicyFor a: WKNavigationAction, decisionHandler done: @escaping (WKNavigationActionPolicy) -> Void) {
        guard let u = a.request.url else { return done(.cancel) }
        if u.scheme == "https", u.host == HOST {
            if a.targetFrame == nil { w.load(a.request); return done(.cancel) }
            return done(.allow)
        }
        if a.targetFrame?.isMainFrame ?? true, u.scheme != "about" { outside(u) }
        done(.cancel)
    }
    func webView(_ w: WKWebView, createWebViewWith c: WKWebViewConfiguration, for a: WKNavigationAction, windowFeatures f: WKWindowFeatures) -> WKWebView? {
        if let u = a.request.url { if u.scheme == "https", u.host == HOST { w.load(a.request) } else { outside(u) } }
        return nil
    }
    private func outside(_ u: URL) { if ["https", "http", "tel", "mailto"].contains(u.scheme ?? "") { UIApplication.shared.open(u) } }
    func webView(_ w: WKWebView, didFailProvisionalNavigation n: WKNavigation!, withError e: Error) {
        let x = e as NSError
        if (x.domain == NSURLErrorDomain && x.code == NSURLErrorCancelled) || x.code == 102 { return } // we stopped it ourselves
        endNav(); web.isHidden = true; offline.isHidden = false
    }
    func webViewWebContentProcessDidTerminate(_ w: WKWebView) { endNav(); load() }
    func webView(_ w: WKWebView, requestMediaCapturePermissionFor o: WKSecurityOrigin, initiatedByFrame f: WKFrameInfo, type: WKMediaCaptureType, decisionHandler d: @escaping (WKPermissionDecision) -> Void) { d(.deny) } // the page uses our own microphone code

    // ---- messages ----
    private func send(_ type: String, _ more: [String: Any] = [:]) {
        guard web.url?.host == HOST, let j = try? JSONSerialization.data(withJSONObject: more.merging(["t": type]) { $1 }),
              let s = try? JSONSerialization.data(withJSONObject: [String(decoding: j, as: UTF8.self)]) else { return }
        note("out", type)
        web.evaluateJavaScript("window.AppNative?.onmessage?.({data: \(String(decoding: s, as: UTF8.self))[0]}); 0")
    }
    func userContentController(_ c: WKUserContentController, didReceive m: WKScriptMessage) {
        guard m.frameInfo.isMainFrame, m.frameInfo.securityOrigin.protocol == "https", m.frameInfo.securityOrigin.host == HOST, let s = m.body as? String,
              let o = try? JSONSerialization.jsonObject(with: Data(s.utf8)) as? [String: Any], let t = o["t"] as? String else { return }
        note("in", s)
        switch t {
        case "gps": wantGps = true; startGps()
        case "say": say(o["text"] as? String ?? "", o["lang"] as? String ?? "zh-HK", queue: o["queue"] as? Bool ?? false, voice: o["voice"] as? String)
        case "voices": let l = o["lang"] as? String ?? "zh-HK"; send("voices", ["lang": l, "list": voices(l)])
        case "hush": voice.stopSpeaking(at: .immediate)
        case "nav": o["on"] as? Bool == true ? startNav() : endNav()
        case "listen": listen(o["lang"] as? String ?? "zh-HK")
        case "unlisten": stopListening(nil)
        case "pro": sendPro()
        case "buy": buy()
        case "restore": Task { try? await AppStore.sync(); await self.checkPro() }
        case "manage": Task { if let s = self.view.window?.windowScene { try? await AppStore.showManageSubscriptions(in: s) } else { self.outside(URL(string: "https://apps.apple.com/account/subscriptions")!) } }
        default: break
        }
    }

    // ---- Pro: a monthly subscription through the App Store (3D navigation and the choice of voice). The answer is kept for use without a connection. ----
    private let proId = "hkdrivermap.pro.monthly"
    private var proItem: Product?, trial = true, watcher: Task<Void, Never>?
    private func startStore() {
        watcher = Task { [weak self] in
            for await u in Transaction.updates { if case .verified(let t) = u { await t.finish() }; await self?.checkPro() }
        }
        Task {
            await checkPro()
            proItem = try? await Product.products(for: [proId]).first
            if let s = proItem?.subscription { let ok = await s.isEligibleForIntroOffer; trial = ok && s.introductoryOffer != nil }
            sendPro()
        }
    }
    private func checkPro() async {
        var on = false
        for await e in Transaction.currentEntitlements { if case .verified(let t) = e, t.productID == proId, t.revocationDate == nil { on = true } }
        UserDefaults.standard.set(on, forKey: "pro"); sendPro()
    }
    private func sendPro(_ err: String? = nil) {
        var m: [String: Any] = ["on": UserDefaults.standard.bool(forKey: "pro"), "os": "ios", "trial": trial]
        if let p = proItem { m["price"] = p.displayPrice }
        if let e = err { m["err"] = e }
        send("pro", m)
    }
    private func buy() {
        Task {
            guard let p = proItem else { return sendPro("none") }
            do {
                switch try await p.purchase() {
                case .success(.verified(let t)): await t.finish(); await checkPro()
                case .success(.unverified): sendPro("fail")
                case .pending, .userCancelled: sendPro()
                @unknown default: sendPro()
                }
            } catch { sendPro("fail") }
        }
    }

    // ---- GPS ----
    private func startGps() {
        if gpsOn || !wantGps { return }
        switch gps.authorizationStatus {
        case .notDetermined: gps.requestWhenInUseAuthorization()
        case .denied, .restricted: send("locErr", ["code": 1])
        default: gpsOn = true; gps.startUpdatingLocation()
        }
    }
    private func stopGps() { gps.stopUpdatingLocation(); gpsOn = false }
    func locationManagerDidChangeAuthorization(_ m: CLLocationManager) {
        if m.authorizationStatus == .denied || m.authorizationStatus == .restricted { gpsOn = false }
        if m.authorizationStatus != .notDetermined { startGps() }
    }
    func locationManager(_ m: CLLocationManager, didUpdateLocations l: [CLLocation]) {
        guard let p = l.last, p.horizontalAccuracy >= 0, -p.timestamp.timeIntervalSinceNow < 60 else { return }
        send("loc", ["latitude": p.coordinate.latitude, "longitude": p.coordinate.longitude, "accuracy": p.horizontalAccuracy,
                     "speed": p.speed >= 0 ? p.speed : NSNull(), "heading": p.course >= 0 ? p.course : NSNull()])
    }
    func locationManager(_ m: CLLocationManager, didFailWithError e: Error) {
        if (e as? CLError)?.code != .locationUnknown { send("locErr", ["code": (e as? CLError)?.code == .denied ? 1 : 2]) }
    }

    // ---- navigation ----
    private func startNav() {
        nav = true
        UIApplication.shared.isIdleTimerDisabled = true
        gps.activityType = .automotiveNavigation
        gps.allowsBackgroundLocationUpdates = true // keeps guiding with the screen off; only between "start" and "end" of a navigation
        gps.showsBackgroundLocationIndicator = true
        ticker?.invalidate()
        ticker = Timer.scheduledTimer(withTimeInterval: 1, repeats: true) { [weak self] _ in // page timers slow down with the screen off; tunnels need a steady one
            guard let self, self.nav, !self.shown else { return }
            self.send("tick")
        }
    }
    private func endNav() {
        nav = false
        ticker?.invalidate(); ticker = nil
        UIApplication.shared.isIdleTimerDisabled = false
        gps.allowsBackgroundLocationUpdates = false
        gps.activityType = .other
        if !shown { stopGps() }
    }

    // ---- voice ----
    private func say(_ text: String, _ lang: String, queue: Bool, voice id: String?) {
        guard let v = id.flatMap({ AVSpeechSynthesisVoice(identifier: $0) }) ?? AVSpeechSynthesisVoice(language: lang) ?? AVSpeechSynthesisVoice.speechVoices().first(where: { $0.language.prefix(2) == lang.prefix(2) && !lang.hasPrefix("zh") }) else { return send("noVoice") }
        if listening { stopListening(nil) }
        if !queue { voice.stopSpeaking(at: .immediate) }
        let s = AVAudioSession.sharedInstance()
        try? s.setCategory(.playback, mode: .voicePrompt, options: [.duckOthers, .interruptSpokenAudioAndMixWithOthers]) // music gets quieter while we speak
        try? s.setActive(true)
        let u = AVSpeechUtterance(string: text)
        u.voice = v
        talking += 1
        voice.speak(u)
    }
    private func voices(_ lang: String) -> [[String: String]] { // the ones on this phone for the language; Chinese needs the exact region
        AVSpeechSynthesisVoice.speechVoices().filter { v in
            if #available(iOS 17.0, *), v.voiceTraits.contains(.isNoveltyVoice) { return false }
            return !v.identifier.contains("eloquence") && (lang.hasPrefix("zh") ? v.language == lang : v.language.prefix(2) == lang.prefix(2))
        }.sorted { ($0.language == lang ? 0 : 1, -$0.quality.rawValue, $0.name) < ($1.language == lang ? 0 : 1, -$1.quality.rawValue, $1.name) }
        .map { ["id": $0.identifier, "g": $0.gender == .male ? "m" : $0.gender == .female ? "f" : "", "name": $0.name + ($0.quality == .default ? "" : " ★") + ($0.language == lang ? "" : " (\($0.language))")] }
    }
    private func over() {
        talking = max(0, talking - 1)
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.3) { [weak self] in
            guard let self, self.talking == 0, !self.listening else { return }
            try? AVAudioSession.sharedInstance().setActive(false, options: .notifyOthersOnDeactivation)
        }
    }
    func speechSynthesizer(_ s: AVSpeechSynthesizer, didFinish u: AVSpeechUtterance) { note("spoken", u.speechString); DispatchQueue.main.async { self.over() } }
    func speechSynthesizer(_ s: AVSpeechSynthesizer, didCancel u: AVSpeechUtterance) { DispatchQueue.main.async { self.over() } }

    // ---- microphone ----
    private func listen(_ lang: String) {
        if listening { return }
        listening = true
        SFSpeechRecognizer.requestAuthorization { ok in
            AVAudioSession.sharedInstance().requestRecordPermission { mic in
                DispatchQueue.main.async {
                    guard self.listening else { return }
                    if ok == .authorized && mic { self.hear(lang) } else { self.stopListening("not-allowed") }
                }
            }
        }
    }
    private func hear(_ lang: String) {
        guard let r = SFSpeechRecognizer(locale: Locale(identifier: lang)), r.isAvailable else { return stopListening("not-allowed") }
        let s = AVAudioSession.sharedInstance()
        try? s.setCategory(.playAndRecord, mode: .measurement, options: [.duckOthers, .defaultToSpeaker, .allowBluetoothHFP])
        try? s.setActive(true, options: .notifyOthersOnDeactivation)
        let e = AVAudioEngine(), q = SFSpeechAudioBufferRecognitionRequest(), f = e.inputNode.outputFormat(forBus: 0)
        guard f.sampleRate > 0, f.channelCount > 0 else { return stopListening("not-allowed") } // no microphone
        q.shouldReportPartialResults = true
        q.taskHint = .search
        e.inputNode.installTap(onBus: 0, bufferSize: 1024, format: f) { b, _ in q.append(b) }
        engine = e; request = q
        do { try e.start() } catch { return stopListening("not-allowed") }
        wait(6) // nothing said at all
        hearing = r.recognitionTask(with: q) { [weak self] res, err in
            DispatchQueue.main.async {
                guard let self, self.listening, self.request === q else { return }
                if let res, res.isFinal || err != nil {
                    let l = res.transcriptions.prefix(3).map(\.formattedString).filter { !$0.isEmpty }
                    if l.isEmpty { self.stopListening("no-speech") } else { self.send("ear", ["list": l]); self.stopListening(nil) }
                } else if err != nil { self.stopListening("no-speech") }
                else if res != nil { self.wait(1.5) } // stopped talking
            }
        }
    }
    private func wait(_ sec: TimeInterval) {
        silence?.invalidate()
        silence = Timer.scheduledTimer(withTimeInterval: sec, repeats: false) { [weak self] _ in
            guard let self, let q = self.request else { return }
            self.engine?.stop(); q.endAudio() // the final result follows
            self.silence = Timer.scheduledTimer(withTimeInterval: 4, repeats: false) { [weak self] _ in self?.stopListening("no-speech") }
        }
    }
    private func stopListening(_ error: String?) {
        guard listening else { return }
        listening = false
        silence?.invalidate(); silence = nil
        engine?.inputNode.removeTap(onBus: 0); engine?.stop(); engine = nil
        request = nil; hearing?.cancel(); hearing = nil
        if let error { send("earErr", ["error": error]) }
        send("earEnd")
        if talking == 0 { try? AVAudioSession.sharedInstance().setActive(false, options: .notifyOthersOnDeactivation) }
    }

    // ---- test builds only: a diary of messages, and a script to run on the page (ios/test.sh) ----
    #if DEBUG
    private lazy var diary: FileHandle? = {
        let f = FileManager.default.urls(for: .documentDirectory, in: .userDomainMask)[0].appendingPathComponent("diary.txt")
        FileManager.default.createFile(atPath: f.path, contents: nil)
        return try? FileHandle(forWritingTo: f)
    }()
    private func note(_ kind: String, _ s: String) { diary?.write(Data("\(Int(Date().timeIntervalSince1970)) \(shown ? "front" : "BACK") \(kind) \(s)\n".utf8)) }
    func webView(_ w: WKWebView, didFinish n: WKNavigation!) {
        note("page", w.url?.absoluteString ?? "")
        guard let js = ProcessInfo.processInfo.environment["TEST_JS"] else { return }
        DispatchQueue.main.asyncAfter(deadline: .now() + 6) { w.evaluateJavaScript("(async () => { \(js) })().catch(e => AppNative.postMessage(JSON.stringify({t:'log', error:String(e)}))); 0") { _, e in if let e { self.note("jsError", "\(e)") } } }
    }
    #else
    @inline(__always) private func note(_ kind: String, _ s: String) {}
    #endif
}

/// The web view keeps its message handler forever; this keeps that from holding on to the screen.
class Weak: NSObject, WKScriptMessageHandler {
    weak var to: WKScriptMessageHandler?
    init(_ t: WKScriptMessageHandler) { to = t }
    func userContentController(_ c: WKUserContentController, didReceive m: WKScriptMessage) { to?.userContentController(c, didReceive: m) }
}
