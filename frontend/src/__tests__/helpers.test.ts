import { describe, expect, it } from 'vitest';
import { toBusPoints, toTrafficPoints } from '../types';
import { congestionPctColor, LEVEL_COLORS } from '../constants';
import { parkingLevel } from '../components/illustrations';

describe('toBusPoints', () => {
  it('sorts by line number so deck.gl keeps each bus at the same index', () => {
    const points = toBusPoints([
      { hatNo: '413', enlem: 39.9, boylam: 32.8 },
      { hatNo: '135', enlem: 39.95, boylam: 32.85, hiz: 30 },
    ]);
    expect(points.map(p => p.hatNo)).toEqual(['135', '413']);
  });

  it('puts longitude first, as the map expects', () => {
    const [p] = toBusPoints([{ hatNo: '135', enlem: 39.95, boylam: 32.85 }]);
    expect(p.position).toEqual([32.85, 39.95]);
    expect(p.hiz).toBeUndefined();
  });
});

describe('toTrafficPoints', () => {
  it('treats a missing closed flag as an open road', () => {
    const [p] = toTrafficPoints({
      type: 'FeatureCollection',
      features: [{
        type: 'Feature',
        geometry: { type: 'Point', coordinates: [32.85, 39.93] },
        properties: { currentSpeed: 40, freeFlowSpeed: 80, congestionRatio: 0.5 },
      }],
    } as never);
    expect(p).toMatchObject({ position: [32.85, 39.93], congestionRatio: 0.5, closed: false });
  });
});

describe('congestionPctColor', () => {
  it.each([
    [0, LEVEL_COLORS.free], [19.9, LEVEL_COLORS.free],
    [20, LEVEL_COLORS.slow], [40, LEVEL_COLORS.busy],
    [60, LEVEL_COLORS.jam], [100, LEVEL_COLORS.jam],
  ])('%s%% → its level colour', (pct, colour) => {
    expect(congestionPctColor(pct)).toBe(colour);
  });
});

describe('parkingLevel', () => {
  it('is unknown without free places or capacity', () => {
    expect(parkingLevel(undefined, 100)).toBe('unknown');
    expect(parkingLevel(10, 0)).toBe('unknown');
  });

  it('follows occupancy: under 70% free, under 90% mid, else full', () => {
    expect(parkingLevel(40, 100)).toBe('free');   // %60 dolu
    expect(parkingLevel(20, 100)).toBe('mid');    // %80 dolu
    expect(parkingLevel(5, 100)).toBe('full');    // %95 dolu
  });
});
