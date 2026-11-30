// Cloudflare Pages Function: GET /api/macau
// Relays Macau DSAT public car park data (details + live vacancy) from the Macao
// government open data platform (data.gov.mo), which browsers cannot read directly.
// The APPCODE below is the public code the platform shows on the dataset pages
// "停車場資料" and "停車場車位資訊" (open condition: 完全開放).

const BASE = 'https://dsat.apigateway.data.gov.mo/';
const APPCODE = '09d43a591fba407fb862412970667de4';

const attrs = tag => {
  const o = {};
  for (const m of tag.matchAll(/(\w+)="([^"]*)"/g)) o[m[1]] = m[2].replace(/&amp;/g, '&').replace(/&quot;/g, '"').replace(/&lt;/g, '<').replace(/&gt;/g, '>').trim();
  return o;
};
const items = xml => [...xml.matchAll(/<Car_park_info\b([^>]*)>/g)].map(m => attrs(m[1]));
const num = v => (v === '' || v == null || isNaN(+v) ? null : +v);
const lines = v => (v || '').split('##').map(s => s.trim()).filter(s => s && s !== '-').join('\n');

export function merge(detailXml, liveXml) {
  const live = Object.fromEntries(items(liveXml).map(x => [x.ID, x]));
  return items(detailXml).filter(d => num(d.X_coords) && num(d.Y_coords)).map(d => {
    const l = live[d.CP_ID] || {};
    return {
      id: d.CP_ID, n: d.NameC, ne: d.NameP, a: d.LocationC, ae: d.LocationP,
      // the platform calls them X/Y, but X_coords holds the latitude
      y: num(d.X_coords), x: num(d.Y_coords),
      entry: d.CarParkEntryC, entryE: d.CarParkEntryP,
      h: /\d/.test(d.height || '') ? d.height : '',
      fee: lines(d.Lcar_price_C), feeE: lines(d.Lcar_price_E || d.Lcar_price_P),
      moto: lines(d.moto_price_C), tel: d.ContactNo,
      heavy: /重型/.test(d.NameC || ''),
      vac: l.maintenance === '1' ? null : num(l.Car_CNT), mb: num(l.MB_CNT), ev: num(l.ELC_CNT),
      t: l.Time || '', maint: l.maintenance === '1',
    };
  });
}

export async function onRequest() {
  try {
    const get = ep => fetch(BASE + ep, {headers: {Authorization: 'APPCODE ' + APPCODE}, cf: {cacheTtl: ep === 'car_park_detail' ? 3600 : 30, cacheEverything: true}})
      .then(r => { if (!r.ok) throw new Error(ep + ' ' + r.status); return r.text(); });
    const [detail, live] = await Promise.all([get('car_park_detail'), get('car_park_maintance')]);
    return new Response(JSON.stringify({t: Date.now(), d: merge(detail, live)}), {headers: {
      'content-type': 'application/json; charset=utf-8',
      'cache-control': 'public, max-age=30',
      'access-control-allow-origin': '*',
    }});
  } catch (err) {
    return new Response(JSON.stringify({error: String(err)}), {status: 502, headers: {'content-type': 'application/json'}});
  }
}
