// Cloudflare Pages Function: GET /api/ev
// Relays the Environmental Protection Department's live EV charger feed (which
// browsers cannot read directly) in a compact form, cached for one minute.
// Source: https://ev-charger.epd.gov.hk/resource/ev_charger_avail/evca_ver_1_0.json

const SOURCE = 'https://ev-charger.epd.gov.hk/resource/ev_charger_avail/evca_ver_1_0.json';
const num = v => (v === null || v === undefined || v === '' ? null : Number(v));
const per = (v, unit, base) => (num(v) === null || !unit ? null : Math.round(num(v) * base / unit * 100) / 100);

// operator field looks like "English name;中文名" (possibly several operators)
function operators(s) {
  const parts = String(s || '').split(';').map(x => x.trim()).filter(Boolean);
  const zh = parts.filter(x => /[㐀-鿿]/.test(x)), en = parts.filter(x => !/[㐀-鿿]/.test(x));
  return [zh.join('、'), en.join(', ')];
}

export function slim(json) {
  return (json.data || []).filter(e => e.location).map(e => {
    const [opZh, opEn] = operators(e.chargerOperatorAll);
    const live = e.isEnable !== false; // false = this site does not report live availability
    return {
      id: e.carParkId, n: e.carParkCName, ne: e.carParkEName,
      y: e.location.lat, x: e.location.lng, op: opZh, ope: opEn,
      a: live ? num(e.availableCharger) : null, t: num(e.numOfCharger), u: e.lastUpdateDate,
      h: e.openingHoursCh || '', he: e.openingHoursEn || '',
      c: (e.chargerTotalByCombinations || []).map(c => ({
        tc: c.typeCName, ts: c.typeScName, te: c.typeEName,
        n: num(c.numOfCharger), a: live ? num(c.availableCharger) : null,
        kwh: per(c.chargingFeeByEnergy, c.chargingFeeByEnergyUnit, 1000),  // $ per kWh
        hr: per(c.chargingFeeByTime, c.chargingFeeByTimeUnit, 3600),        // $ per hour of charging
        idle: per(c.idleChargingFee, c.idleChargingFeeUnit, 3600),          // $ per hour after charging ends
      })),
    };
  });
}

export async function onRequest() {
  try {
    const r = await fetch(SOURCE, {cf: {cacheTtl: 60, cacheEverything: true}});
    if (!r.ok) throw new Error('upstream ' + r.status);
    const body = JSON.stringify({t: Date.now(), d: slim(await r.json())});
    return new Response(body, {headers: {
      'content-type': 'application/json; charset=utf-8',
      'cache-control': 'public, max-age=60',
      'access-control-allow-origin': '*',
    }});
  } catch (err) {
    return new Response(JSON.stringify({error: String(err)}), {status: 502, headers: {'content-type': 'application/json'}});
  }
}
