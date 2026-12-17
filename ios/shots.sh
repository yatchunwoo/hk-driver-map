#!/bin/bash
# Takes the App Store pictures (6.9-inch iPhone, 1320 x 2868) in Chinese and English. Pictures go to ios/build/shots.
set -euo pipefail
cd "$(dirname "$0")"; OUT="$PWD/build/shots"; mkdir -p "$OUT"
APP=com.hkdrivermap.app
sudo systemsetup -settimezone Asia/Hong_Kong >/dev/null 2>&1 || true # arrival times in the pictures
xcodegen generate
xcodebuild -project HKDriverMap.xcodeproj -scheme HKDriverMap -configuration Debug -sdk iphonesimulator -destination 'generic/platform=iOS Simulator' -derivedDataPath build/dd build -quiet
D=$(xcrun simctl list devices available -j | python3 -c "import json,sys;print([x['udid'] for k,v in json.load(sys.stdin)['devices'].items() if 'iOS' in k for x in v if x['name'].endswith('Pro Max')][-1])")
xcrun simctl boot "$D" || true; xcrun simctl bootstatus "$D" -b
S() { xcrun simctl "$@"; }
S ui "$D" appearance light
S status_bar "$D" override --time 10:00 --batteryState charged --batteryLevel 100 --cellularMode active --cellularBars 4 --wifiBars 3 || true
S install "$D" build/dd/Build/Products/Debug-iphonesimulator/HKDriverMap.app
S privacy "$D" grant location $APP
COMMON="
 const wait = s => new Promise(r => setTimeout(r, s * 1000));
 const show = t => { const e = [...document.querySelectorAll('#body *')].find(x => !x.children.length && x.textContent.includes(t)); e?.scrollIntoView({block:'start'}); document.querySelector('#body').scrollTop -= 6; };
 nightPref = 'off'; lsSet('night', 'off'); applyNight();
 if (!state.vehicle) document.querySelector('#vehGrid button').click();"
scene() { # name, position, wait, script
  S location "$D" set "$2"
  export SIMCTL_CHILD_TEST_JS="$COMMON $4"
  S launch --terminate-running-process "$D" $APP -AppleLanguages "($LANG_ID)" -AppleLocale "$LOCALE" >/dev/null
  sleep "$3"; S io "$D" screenshot "$OUT/$L-$1.png"
  cp "$(S get_app_container "$D" $APP data)/Documents/diary.txt" "$OUT/$L-$1.txt"
}
for L in zh en; do
  if [ $L = zh ]; then LANG_ID=zh-HK; LOCALE=zh_HK; else LANG_ID=en-GB; LOCALE=en_GB; fi
  scene warmup 22.2800,114.1588 25 ""
  scene nav 22.2800,114.1588 50 "await startNav({n:T.en ? 'Wan Chai Pier' : '灣仔碼頭', y:22.2833, x:114.1757}); await wait(12); navSim(30);"
  scene dest 22.2988,114.1722 45 "await setDest({n:T.en ? 'Stanley' : '赤柱', y:22.2190, x:114.2130}); await wait(4); document.querySelector('#body').scrollTop = 0;"
  scene cost 22.2988,114.1722 45 "await setDest({n:T.en ? 'Stanley' : '赤柱', y:22.2190, x:114.2130}); await wait(6); show(T.costTitle);"
  scene park 22.2800,114.1588 45 "await findNearest('park'); await wait(6); show('💲');"
  scene fuel 22.2988,114.1722 45 "await findNearest('fuel'); await wait(6); show(T.en ? '/L' : '/公升');"
done
ls -la "$OUT"
