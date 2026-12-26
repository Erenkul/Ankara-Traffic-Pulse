/**
 * Sunucusuz yayın (GitHub Pages): API istekleri tarayıcıda cevaplanır.
 *
 * Metro, otopark, bisiklet ve teleferik derleme sırasında OpenStreetMap'ten alınıp
 * `static-data/` altına yazılır (backend/export_static.py). Trafik ve otobüsler,
 * backend'deki demo modunun aynısıdır: aynı koridorlar, aynı saatlik Ankara profili;
 * ayarlar demo.json'dan okunur, böylece iki tarafın sayıları ayrışmaz. Arayüz bu
 * verinin demo olduğunu her yerde gösterir.
 */

import { STATIC_API } from './constants';

interface DemoConfig {
  groups: [number, number][][];      // (enlem, boylam)
  groupFactor: number[];
  freeFlow: number[];
  hourlyBase: number[];
  weekendFactor: number;
  lines: [string, number][];
  tripSeconds: number;
  districtBoxes: Record<string, [number, number, number, number]>;
  districtCenters: Record<string, [number, number]>;
}

const DATA = `${import.meta.env.BASE_URL}static-data/`;
let configPromise: Promise<DemoConfig> | null = null;
const config = () => (configPromise ??= fetchJson<DemoConfig>('demo.json'));

async function fetchJson<T>(name: string): Promise<T> {
  const r = await realFetch(DATA + name);
  if (!r.ok) throw new Error(`${name}: ${r.status}`);
  return r.json() as Promise<T>;
}

/** Ankara saati (Türkiye 2016'dan beri sabit UTC+3). */
export function ankaraClock(ms: number) {
  const d = new Date(ms + 3 * 3600_000);
  return { hour: d.getUTCHours(), dow: (d.getUTCDay() + 6) % 7 };  // Pazartesi = 0
}

export function heuristic(cfg: DemoConfig, hour: number, dow: number) {
  return Math.round(cfg.hourlyBase[hour] * (dow >= 5 ? cfg.weekendFactor : 1) * 1000) / 1000;
}

/** Tohumlu rastgele sayı: aynı 5 dakikada aynı değerler, ekranda titreme olmasın. */
function mulberry32(seed: number) {
  return () => {
    seed |= 0; seed = (seed + 0x6d2b79f5) | 0;
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

export function demoTraffic(cfg: DemoConfig, ms: number) {
  const { hour, dow } = ankaraClock(ms);
  const base = heuristic(cfg, hour, dow);
  const rnd = mulberry32(Math.floor(ms / 300_000));
  const features = cfg.groups.flatMap((group, gi) => group.map(([lat, lng]) => {
    const congestion = Math.min(0.97, Math.max(0.02, base * cfg.groupFactor[gi] + (rnd() * 0.24 - 0.12)));
    const ratio = Math.round((1 - congestion) * 100) / 100;
    const free = cfg.freeFlow[gi];
    return {
      type: 'Feature',
      geometry: { type: 'Point', coordinates: [lng, lat] },
      properties: { currentSpeed: Math.round(free * ratio), freeFlowSpeed: free, congestionRatio: ratio, closed: false },
    };
  }));
  return { type: 'FeatureCollection', features };
}

export function demoBuses(cfg: DemoConfig, ms: number) {
  const t = ms / 1000;
  return cfg.lines.map(([hatNo, gi], i) => {
    const path = cfg.groups[gi];
    const phase = (t / cfg.tripSeconds + i * 0.37) % 2;
    const frac = phase <= 1 ? phase : 2 - phase;           // ileri-geri
    const pos = frac * (path.length - 1);
    const k = Math.min(Math.floor(pos), path.length - 2);
    const u = pos - k;
    const [la1, ln1] = path[k], [la2, ln2] = path[k + 1];
    const heading = ((Math.atan2(ln2 - ln1, la2 - la1) * 180) / Math.PI + 360) % 360;
    return {
      hatNo,
      enlem: +(la1 + (la2 - la1) * u).toFixed(6),
      boylam: +(ln1 + (ln2 - ln1) * u).toFixed(6),
      hiz: 25 + ((i * 7) % 20),
      yon: Math.round(phase <= 1 ? heading : (heading + 180) % 360),
    };
  });
}

function classifyDistrict(cfg: DemoConfig, lat: number, lng: number) {
  for (const [name, [la, lb, lna, lnb]] of Object.entries(cfg.districtBoxes)) {
    if (la <= lat && lat <= lb && lna <= lng && lng <= lnb) return name;
  }
  let nearest = 'Diğer', best = Infinity;
  for (const [name, [dlat, dlng]] of Object.entries(cfg.districtCenters)) {
    const d = (lat - dlat) ** 2 + (lng - dlng) ** 2;
    if (d < best) { best = d; nearest = name; }
  }
  return nearest;
}

type Feature = ReturnType<typeof demoTraffic>['features'][number];

export function districtStats(cfg: DemoConfig, features: Feature[]) {
  const buckets: Record<string, number[]> = {};
  for (const f of features) {
    const [lng, lat] = f.geometry.coordinates;
    (buckets[classifyDistrict(cfg, lat, lng)] ??= []).push(f.properties.congestionRatio);
  }
  return Object.keys(buckets).sort().map(district => {
    const r = buckets[district];
    const avg = r.reduce((a, b) => a + b, 0) / r.length;
    return { district, avgCongestionRatio: +avg.toFixed(3), congestionPct: +((1 - avg) * 100).toFixed(1), sampleCount: r.length };
  });
}

function label(c: number) {
  return c >= 0.75 ? 'Tıkanık' : c >= 0.55 ? 'Yoğun' : c >= 0.35 ? 'Orta' : 'Serbest';
}

export function prediction(cfg: DemoConfig, ms: number, hours: number) {
  return Array.from({ length: hours }, (_, i) => {
    const target = ms + (i + 1) * 3600_000;
    const { hour, dow } = ankaraClock(target);
    const c = heuristic(cfg, hour, dow);
    const local = new Date(target + 3 * 3600_000).toISOString().slice(0, 19);
    return { deltaHours: i + 1, hour, timestamp: `${local}+03:00`, predictedCongestion: c, confidence: 'heuristic', label: label(c) };
  });
}

/** Son 7 günün her saatindeki demo trafiğin ortalaması. */
export function weekly(cfg: DemoConfig, ms: number) {
  const now = demoTraffic(cfg, ms);
  const sums = now.features.map(() => 0);
  for (let h = 0; h < 168; h++) {
    demoTraffic(cfg, ms - h * 3600_000).features.forEach((f, i) => { sums[i] += f.properties.congestionRatio; });
  }
  return {
    type: 'FeatureCollection',
    features: now.features.map((f, i) => ({
      ...f, properties: { congestionRatio: +(sums[i] / 168).toFixed(3), sampleCount: 168 },
    })),
  };
}

const LAYERS = ['parking', 'bikestations', 'bike', 'cablecar'] as const;
const layerCache: Record<string, Promise<{ features: unknown[] }>> = {};
const layer = (key: string) => (layerCache[key] ??= fetchJson<{ features: unknown[] }>(`opendata-${key}.json`)
  .catch(() => ({ type: 'FeatureCollection', features: [], source: null })));

async function answer(path: string, query: URLSearchParams): Promise<unknown> {
  const cfg = await config();
  const now = Date.now();
  switch (path) {
    case 'traffic/live':     return demoTraffic(cfg, now);
    case 'buses/live':       return demoBuses(cfg, now);
    case 'traffic/districts': return districtStats(cfg, demoTraffic(cfg, now).features);
    case 'traffic/weekly':   return weekly(cfg, now);
    case 'traffic/predict':  return prediction(cfg, now, Math.min(12, Math.max(1, Number(query.get('hours') ?? 4))));
    case 'traffic/history': {
      // Bugünün seçilen saati (Ankara): o saatteki demo trafik
      const hour = Math.min(23, Math.max(0, Number(query.get('hour') ?? 8)));
      const { hour: nowHour } = ankaraClock(now);
      return demoTraffic(cfg, now + (hour - nowHour) * 3600_000);
    }
    case 'metro/routes':     return fetchJson('metro-routes.json');
    case 'metro/stations':   return fetchJson('metro-stations.json');
    case 'meta': {
      const counts = await Promise.all(LAYERS.map(k => layer(k)));
      const routes = await fetchJson<{ source?: string }>('metro-routes.json').catch(() => ({ source: 'static' }));
      return {
        sources: { traffic: 'demo', buses: 'demo', metro: routes.source ?? 'static' },
        db: false,
        openData: Object.fromEntries(LAYERS.map((k, i) => [k, counts[i].features.length])),
        openDataProviders: Object.fromEntries(LAYERS.map((k, i) =>
          [k, ((counts[i] as { source?: { provider?: string } }).source?.provider) ?? null])),
        flowTiles: false,
      };
    }
  }
  if (path.startsWith('opendata/')) return layer(path.slice('opendata/'.length));
  throw new Error(`bilinmeyen adres: ${path}`);
}

const realFetch: typeof fetch = globalThis.fetch.bind(globalThis);

/** `fetch` isteklerinden STATIC_API ile başlayanları tarayıcıda cevaplar. */
export function installStaticApi() {
  globalThis.fetch = async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = typeof input === 'string' ? input : input instanceof URL ? input.href : input.url;
    if (!url.startsWith(STATIC_API)) return realFetch(input, init);
    const [path, qs = ''] = url.slice(STATIC_API.length + 1).split('?');
    try {
      const body = await answer(path, new URLSearchParams(qs));
      return new Response(JSON.stringify(body), { headers: { 'Content-Type': 'application/json' } });
    } catch (e) {
      return new Response(JSON.stringify({ detail: String(e) }), { status: 404 });
    }
  };
}
