import { describe, expect, it } from 'vitest';
import { ankaraClock, demoBuses, demoTraffic, districtStats, heuristic, prediction, weekly } from '../staticApi';

// backend/export_static.py'nin yazdığı demo.json'un küçük bir örneği
const cfg = {
  groups: [
    [[39.9334, 32.8597], [39.92, 32.8558]],
    [[39.956, 32.8598], [39.954, 32.82]],
  ] as [number, number][][],
  groupFactor: [1.15, 1.05],
  freeFlow: [50, 82],
  hourlyBase: [0.12, 0.08, 0.07, 0.07, 0.1, 0.22, 0.42, 0.72, 0.88, 0.74, 0.58, 0.64,
    0.72, 0.62, 0.54, 0.52, 0.68, 0.84, 0.78, 0.66, 0.55, 0.44, 0.34, 0.22],
  weekendFactor: 0.65,
  lines: [['135', 0], ['Ç1', 1]] as [string, number][],
  tripSeconds: 1200,
  districtBoxes: { 'Kızılay': [39.92, 39.95, 32.84, 32.88] as [number, number, number, number] },
  districtCenters: { 'Kızılay': [39.9334, 32.8597] as [number, number], 'Ulus': [39.949, 32.858] as [number, number] },
};

// Çarşamba 23 Eylül 2026, 05:00 UTC = 08:00 Ankara
const WED_8AM = Date.UTC(2026, 8, 23, 5, 0);

describe('Ankara clock', () => {
  it('is UTC+3 with Monday as day 0, like the backend', () => {
    expect(ankaraClock(WED_8AM)).toEqual({ hour: 8, dow: 2 });
    expect(ankaraClock(Date.UTC(2026, 8, 26, 22, 0))).toEqual({ hour: 1, dow: 6 }); // Pazar 01:00
  });
});

describe('demo traffic', () => {
  it('gives every corridor point a ratio between 0 and 1', () => {
    const fc = demoTraffic(cfg, WED_8AM);
    expect(fc.features).toHaveLength(4);
    for (const f of fc.features) {
      expect(f.properties.congestionRatio).toBeGreaterThanOrEqual(0.03);
      expect(f.properties.congestionRatio).toBeLessThanOrEqual(0.98);
      expect(f.geometry.coordinates[0]).toBeGreaterThan(32);   // önce boylam
    }
  });

  it('stays the same within five minutes, so the map does not flicker', () => {
    expect(demoTraffic(cfg, WED_8AM)).toEqual(demoTraffic(cfg, WED_8AM + 120_000));
  });

  it('is calmer at night than at the morning peak', () => {
    const avg = (ms: number) => {
      const r = demoTraffic(cfg, ms).features.map(f => f.properties.congestionRatio);
      return r.reduce((a, b) => a + b, 0) / r.length;
    };
    expect(avg(WED_8AM - 5 * 3600_000)).toBeGreaterThan(avg(WED_8AM) + 0.3); // 03:00 vs 08:00
  });
});

describe('demo buses', () => {
  it('runs one bus per line along its corridor', () => {
    const buses = demoBuses(cfg, WED_8AM);
    expect(buses.map(b => b.hatNo)).toEqual(['135', 'Ç1']);
    expect(buses[0].enlem).toBeGreaterThanOrEqual(39.92);
    expect(buses[0].enlem).toBeLessThanOrEqual(39.9334);
  });
});

describe('prediction', () => {
  it('uses the Ankara profile and wraps past midnight', () => {
    const late = Date.UTC(2026, 8, 23, 19, 0); // 22:00 Ankara
    const p = prediction(cfg, late, 3);
    expect(p.map(s => s.hour)).toEqual([23, 0, 1]);
    expect(p[0].predictedCongestion).toBe(heuristic(cfg, 23, 2));
    expect(p[0].timestamp.endsWith('+03:00')).toBe(true);
    expect(prediction(cfg, WED_8AM, 1)[0].label).toBe('Yoğun'); // 09:00 → 0.74
  });
});

describe('districts and weekly', () => {
  it('groups points by district box, else the nearest centre', () => {
    const names = districtStats(cfg, demoTraffic(cfg, WED_8AM).features).map(d => d.district);
    expect(names).toContain('Kızılay');
    expect(names).toContain('Ulus');
  });

  it('averages a week of hours for every point', () => {
    const w = weekly(cfg, WED_8AM);
    expect(w.features).toHaveLength(4);
    expect(w.features[0].properties.sampleCount).toBe(168);
  });
});
