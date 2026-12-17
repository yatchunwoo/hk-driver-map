# 香港車主地圖

網址：https://hk-driver-map.pages.dev/（Cloudflare Pages，每次 push 到 main 自動部署）

手機用的香港地圖：由你的位置搵最近的油站、充電站、停車場（即時空位）、公廁、石油氣站，畫出路線，再開 Google 地圖導航。放大地圖會顯示路邊上落客貨限制（單／雙黃線）同咪錶位。

資料來源（香港政府開放數據）：地政總署 iGeoCom 及地圖 API、運輸署道路網絡及停車場空位 API、環境保護署電動車充電站、食物環境衞生署設施位置。路線由 OpenStreetMap（FOSSGIS OSRM）提供。

更新資料：下載最新政府資料後執行 `tools/build_pois.py`、`tools/build_data.py` 及 `tools/build_places.py`（用法見檔案開頭）。

搜尋地點：地標來自地政總署 iGeoCom（`data/places.json`），地址來自政府資訊科技總監辦公室「地址查詢服務」（als.gov.hk，即時查詢）。

## 車種

第一次開會問司機揸咩車（私家車汽油／柴油、電動車、的士、輕型貨車、電單車），影響隧道費級別、油費／電費估算、上落客限制、路邊車位同優先顯示嘅設施。可以喺 🗺️ 改。

## 收費資料

- 隧道費：運輸署道路網絡（`data/tolls.json`，`tools/build_tolls.py`，私家車，海隧／東隧／西隧／大欖按時段收費；星期日當假期計，公眾假期未有計入）。
- 停車場時租同限高：運輸署停車場基本資料（即時讀取，約 150 個有時租）。
- 充電站：環保署即時數據（`functions/api/ev.js` 經 Cloudflare 轉發，每分鐘更新）：每種充電器功率、數量、即時空位、每度／每小時收費、佔用費、營運商。
- 油費：按消委會牌價同用戶設定嘅油耗（預設每公升 10 公里）估算。

## 網頁內導航

撳「▶ 開始導航」喺網頁入面導航（「G」掣仍然可以開 Google 地圖）：轉彎提示、車道建議（路線服務有車道資料先有）、限速牌（運輸署限速，冇記錄嘅路當 50）、超速警告、攝影機提示、偏離路線自動重新計。冇實線位置數據，所以只會提早提醒轉線。
測試：開發者工具輸入 `NAV.simOk = true` 再撳開始導航，然後 `navSim(50, 8)`（50 km/h、8 倍速）模擬行車。

## 燈位

`data/signals.json`：運輸署交通輔助設施圖則嘅交通燈位置，40 米內嘅車輛燈頭合併做一個路口（約 1,900 個）。路線 30 米內嘅路口計做一個燈位，天橋經過路口上面都會計入，所以係大約數。更新：`python tools/build_signals.py data`（幾個月一次就夠）。

## 油價

`data/oilprice.json` 由 GitHub Actions（`.github/workflows/oilprice.yml`）每日 06:15 同 12:15 自動由消委會更新。手動更新：`python tools/update_oilprice.py data`。油站每日折扣（`data/oildiscount.json`，消委會油價資訊通一周折扣表）都係同一個 workflow 更新：`python tools/build_oildiscount.py data`。即時路況嘅路段形狀（`data/speed_segments.json`）好少變，運輸署加新路段先需要重做：`python tools/build_speedsegs.py data CENTERLINE.gml speed_segments_info.csv`。

## 優惠（泊車／商場）

用戶喺網頁㩒「報料優惠」會開一個 GitHub Issue。核實後，加入 `data/offers.json`：

```json
[
  {
    "name": "商場或停車場名",
    "name_en": "English name",
    "address": "地址",
    "lat": 22.2817,
    "lng": 114.1585,
    "offer": {"zh-HK": "消費滿 $300 免費泊 2 小時", "en": "Spend $300, park free for 2 hours"},
    "until": "2026-12-31",
    "sponsor": false,
    "url": "https://優惠來源網址",
    "source": "商場網站"
  }
]
```

- `sponsor: true` 會顯示「贊助」標籤（付費刊登一定要設為 true）。贊助唔會改變「最近」嘅排序。
- 過咗 `until` 日期會自動唔再顯示。
- 優惠會自動連結到 80 米內嘅停車場／油站，喺嗰度顯示 🎁。

## 廣告（Google AdSense）

1. 用自己嘅域名（AdSense 唔接受 `pages.dev`），喺 Cloudflare Pages 加 Custom domain。
2. 喺 https://adsense.google.com 用你自己嘅 Google 帳戶申請，填網站域名。
3. 批咗之後：
   - `index.html` 入面 `const ADSENSE = {client:'', slot:''}` 填上 `ca-pub-…` 同廣告單元編號。
   - 將 `ads.txt.example` 改名做 `ads.txt`，換上你嘅 `pub-…` 編號。
4. 冇填編號之前，網頁完全唔會載入任何廣告程式。

`guide.html`（油價、隧道費、停車場時租表）由 `tools/build_guide.py` 每日自動產生。

## 常用地點、泊車位置、夜間模式、天氣警告

參考 Google 地圖／高德／百度：
- 撳搜尋框會出「🏠 屋企」「🏢 公司」、⭐ 收藏同最近搜尋；地點卡可以收藏或設為屋企／公司；講「返屋企」「返公司」都得。全部只存喺用戶手機（localStorage）。
- 「🅿️ 記住泊車位置」：地圖出 🚗（可以拖），「行返去」開 Google 步行導航；咪錶提醒到鐘前 10 分鐘同到鐘會響（要開住網頁）。
- 夜間模式：自動（晚上 7 點至朝早 7 點）／開／關，喺 🗺️ 揀。衞星圖唔會變色。
- 天文台警告（data.weather.gov.hk warnsum／warningInfo，每 5 分鐘）：頂部顯示，紅色暴雨、黑雨、八號或以上風球、海嘯、山泥傾瀉會提醒避免駕駛。

## 行人／遊客：廁所（連商場）、飲水機、景點

`data/tour.json`（`tools/build_tour.py`，來源同下載方法見檔案開頭，一年更新一兩次就夠）：
- 飲水機：康文署、環保署名單，再加 OpenStreetMap。
- 商場洗手間：OpenStreetMap 有記錄位置嘅直接用；其他大商場（`est`）只標商場位置，網頁會寫明樓層未核實。
- 景點：旅遊事務署主要景點、地政總署地名，再加 OpenStreetMap 嘅博物館同觀景台。`top` = 熱門，排名會優先。
- OpenStreetMap 資料用 ODbL 授權，網頁要保留「© OpenStreetMap contributors」。

## 3D 導航同行車線

- `nav3d.js`：開始導航時先載入 MapLibre GL，用 OpenFreeMap 向量地圖，跟車頭方向轉、斜角、3D 大廈。電話唔支援或者載入唔到，會自動用返原本嘅平面地圖。
- 行車線箭嘴來自路線伺服器（OpenStreetMap `turn:lanes`）。冇箭嘴資料嘅路口只顯示行車線數目（`data/lanes/`，由 `tools/build_lanes.py` 整），同埋提早靠左／靠右，唔會估箭嘴。
- 語音：限速 70 或以上喺 2 公里、1 公里、400 米提早講；市區 600 米、250 米。

## 彩色地圖同 3D 瀏覽

- `view3d.js`：預設底圖係 OpenFreeMap 向量地圖（`VecBase`）。網絡慢會先顯示地政總署地圖；載入唔到就一直用地政總署地圖。🗺️ 可以揀彩色／地政／衛星。
- 右上「3D」掣打開斜角 3D 地圖（`V3`）。佢會抄 Leaflet 上面所有圖釘、路線同黃線，㩒落去會傳返俾 Leaflet，所以新功能唔使為 3D 另外寫。
- 地圖樣式（日／夜）同地點圖示喺 `nav3d.js` 嘅 `style()`，導航、彩色底圖、3D 瀏覽共用。

## 路線步驟同停車場限高

- 目的地卡會寫「行邊條路」（收費隧道同最長嗰幾條路）同逐步路線連行車線圖；㩒一步會跳去嗰個路口。直行但有啲線要轉走嘅路口（`straightLanes`），導航會顯示行車線同出聲：快速路前 1 公里、市區前 400 米。導航時㩒上面綠色欄睇餘下步驟，㩒 🛣️ 睇全程。
- 限高來自運輸署 `basic_info_all.json` 同澳門交通事務局，只有部分停車場有。冇資料就寫明冇，唔會估。車主可以喺 🗺️ 填車高：入唔到嘅停車場會排最後同提示。

## 塞車時間

- 路線時間 = OSRM 暢通時間 + 運輸署即時車速計出嚟嘅延誤（`trafficPieces`）。只計同方向、成段都喺路線上嘅感應路段；只會加時間，唔會減。
- 車速超過 15 分鐘未更新、揀咗第二個出發時間或者行路，就唔計，並寫明「未計塞車」。
- 有其他路線快 2 分鐘或以上，會自動揀嗰條；用戶自己揀過就跟用戶。
- 路面限高（低橋、隧道、限高架）喺 `data/heights.json`，來自 OpenStreetMap，只收低過 4.6 米嘅。更新：`python tools/build_heights.py`。真係要行嗰段路先會提，喺上面或者下面跨過唔會。有其他路線就自動避開過唔到嘅路。

## 實路導航

- 隧道內冇 GPS：`data/tunnels.json`（`python tools/build_tunnels.py` 更新）標明邊段係隧道，用最後車速推算位置，最多去到出口。
- GPS 誤差大過 100 米會忽略；冇網絡時每 10 秒靜靜哋再試一次；返到畫面會重新開螢幕長亮同定位。
- `test.html`：試車檢查表同車主問卷。唔會上傳資料，由用戶自己傳送結果。

## 安裝做 app

- `manifest.webmanifest`、`icons/`（`python tools/build_icons.py`）同 `sw.js` 令網站可以裝落手機主畫面。
- `sw.js`：自己嘅檔案永遠先攞最新，冇網絡或者等超過 6 秒先用舊版；即時資料同地圖圖塊唔會儲存。

## Android app

- `android/`：原生外殼，開網站本身，用手機原生 GPS、語音同咪；導航時有通知，熄螢幕都繼續。只有我哋網站先可以同原生功能溝通。
- 砌測試版：`cd android && ./gradlew assembleDebug`。上架簽名用 `android/keystore.properties`（唔會上傳）。
