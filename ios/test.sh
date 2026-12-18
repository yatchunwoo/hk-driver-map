#!/bin/bash
# Builds the iPhone app and drives one real route in the simulator: start, screen away, end. Pictures and the message diary go to ios/build/out.
set -euo pipefail
cd "$(dirname "$0")"; OUT="$PWD/build/out"; mkdir -p "$OUT"
APP=com.hkdrivermap.app
xcodegen generate
# the real-iPhone build, unsigned: ios/release.py signs it on the owner's computer, so no Apple key is ever on GitHub
xcodebuild -project HKDriverMap.xcodeproj -scheme HKDriverMap -configuration Release -destination generic/platform=iOS -archivePath build/app.xcarchive CODE_SIGNING_ALLOWED=NO archive -quiet
ditto -c -k --keepParent build/app.xcarchive/Products/Applications/HKDriverMap.app "$OUT/unsigned-app.zip"
xcodebuild -project HKDriverMap.xcodeproj -scheme HKDriverMap -configuration Debug -sdk iphonesimulator -destination 'generic/platform=iOS Simulator' -derivedDataPath build/dd build -quiet
D=$(xcrun simctl list devices available -j | python3 -c "import json,sys;print([x['udid'] for k,v in json.load(sys.stdin)['devices'].items() if 'iOS' in k for x in v if x['name'].endswith('Pro Max')][-1])")
xcrun simctl boot "$D" || true; xcrun simctl bootstatus "$D" -b
S() { xcrun simctl "$@"; }
shot() { S io "$D" screenshot "$OUT/$1.png"; }
S status_bar "$D" override --time 9:41 --batteryState charged --batteryLevel 100 || true
S install "$D" build/dd/Build/Products/Debug-iphonesimulator/HKDriverMap.app
S location "$D" set 22.3193,114.1694
ZH=(-AppleLanguages "(zh-HK)" -AppleLocale zh_HK)
S privacy "$D" grant location $APP # before the first start, or its question stays on the screen
seen() { for _ in $(seq 1 40); do grep -q "$1" "$DIARY" 2>/dev/null && return 0; sleep 5; done; echo "never saw: $1"; cp "$DIARY" "$OUT/diary-stuck.txt" || true; shot stuck; return 1; } # the machines can be very slow
S launch "$D" $APP "${ZH[@]}"
DATA=$(S get_app_container "$D" $APP data); DIARY="$DATA/Documents/diary.txt"; seen "front page"; sleep 10; shot 1-home; cp "$DIARY" "$OUT/diary-home.txt"
S terminate "$D" $APP
export SIMCTL_CHILD_TEST_JS="
 const log = o => AppNative.postMessage(JSON.stringify({t:'log', ...o}));
 document.querySelector('#vehModal').hidden = true;
 const sw = await navigator.serviceWorker?.getRegistration(); log({sw: !!sw, gps: state.gps, safeTop: getComputedStyle(document.querySelector('#top')).top});
 const vs = document.querySelector('#voiceSel'); askVoices(); await new Promise(r => setTimeout(r, 2000)); log({voices:[...vs.options].map(o => o.text + '=' + o.value)}); vs.selectedIndex = vs.options.length - 1; vs.onchange({target:vs}); log({chosen: vs.value, pro: PRO}); await new Promise(r => setTimeout(r, 5000));
 const d = {n:'測試目的地', y:22.2988, x:114.1722};
 await startNav(d); log({on: NAV.on, pts: NAV.route.pts.map(p => p.map(v => +v.toFixed(6)))});
 setInterval(() => log({pos: Math.round(NAV.pos), kmh: Math.round(NAV.kmh), on: NAV.on}), 5000);"
S launch "$D" $APP "${ZH[@]}"; seen '"pts"'
python3 - "$DIARY" > build/route.txt <<'P'
import json,sys
for l in open(sys.argv[1],encoding='utf8'):
    if '"pts"' in l:
        for p in json.loads(l[l.index('{'):])['pts']: print(f'{p[0]},{p[1]}')
        break
P
wc -l build/route.txt
S location "$D" start --speed=8 --interval=1 - < build/route.txt
sleep 25; shot 2-navigating
S launch "$D" com.apple.Preferences; sleep 4; shot 3-away; sleep 56
S launch "$D" $APP; sleep 5; shot 4-back; cp "$DIARY" "$OUT/diary-nav.txt"
export SIMCTL_CHILD_TEST_JS="document.querySelector('#vehModal').hidden = true; document.querySelector('#mic').click();"
S terminate "$D" $APP; S launch "$D" $APP "${ZH[@]}"; sleep 25; shot 5-microphone-question; cp "$DIARY" "$OUT/diary-mic.txt"
unset SIMCTL_CHILD_TEST_JS
S terminate "$D" $APP; S privacy "$D" reset location $APP; S launch "$D" $APP "${ZH[@]}"; sleep 20; shot 6-location-question
S privacy "$D" grant location $APP; export SIMCTL_CHILD_TEST_JS="document.querySelector('#vehModal').hidden = true; await new Promise(r => setTimeout(r, 3000)); AppNative.postMessage(JSON.stringify({t:'log', proInfo: PRO.info})); showPro();"
S terminate "$D" $APP; S launch "$D" $APP "${ZH[@]}"; sleep 25; shot 7-pro; cp "$DIARY" "$OUT/diary-pro.txt"; unset SIMCTL_CHILD_TEST_JS
S terminate "$D" $APP
S spawn "$D" log show --last 10m --predicate 'process == "HKDriverMap" AND messageType == error' --style compact | tail -60 > "$OUT/errors.txt" || true
ls ~/Library/Logs/DiagnosticReports 2>/dev/null | grep -i HKDriver > "$OUT/crashes.txt" || echo "no crashes" > "$OUT/crashes.txt"
cut -c1-220 "$OUT/diary-nav.txt" | grep -v '"pts"' | tail -150
