// @vitest-environment jsdom
import { act, renderHook } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { useWebSocket } from '../hooks/useWebSocket';

/** Sahte WebSocket: testin açıp kapatabildiği, kaç kez kurulduğunu sayan. */
class FakeSocket {
  static OPEN = 1;
  static made: FakeSocket[] = [];
  readyState = 0;
  onopen: (() => void) | null = null;
  onmessage: ((e: { data: string }) => void) | null = null;
  onclose: ((e: { code: number }) => void) | null = null;
  constructor(public url: string) { FakeSocket.made.push(this); }
  send() {}
  close() {}
  open() { this.readyState = 1; this.onopen?.(); }
  message(data: unknown) { this.onmessage?.({ data: JSON.stringify(data) }); }
  shut(code: number) { this.readyState = 3; this.onclose?.({ code }); }
}

const snapshot = { type: 'snapshot', traffic: { type: 'FeatureCollection', features: [] }, buses: [] };

beforeEach(() => {
  vi.useFakeTimers();
  FakeSocket.made = [];
  vi.stubGlobal('WebSocket', FakeSocket);
  vi.stubGlobal('fetch', vi.fn(() => Promise.reject(new Error('offline'))));
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

describe('useWebSocket reconnecting', () => {
  it('comes back after 2 s when a live connection drops', () => {
    renderHook(() => useWebSocket());
    act(() => { FakeSocket.made[0].open(); FakeSocket.made[0].message(snapshot); });
    act(() => FakeSocket.made[0].shut(1006));
    act(() => { vi.advanceTimersByTime(2_000); });
    expect(FakeSocket.made).toHaveLength(2);
  });

  it('waits at least 30 s when the server says it is full (1013)', () => {
    renderHook(() => useWebSocket());
    // Sunucu dolu: bağlantıyı açar ve veri göndermeden 1013 ile kapatır
    act(() => { FakeSocket.made[0].open(); FakeSocket.made[0].shut(1013); });
    act(() => { vi.advanceTimersByTime(29_000); });
    expect(FakeSocket.made).toHaveLength(1);
    act(() => { vi.advanceTimersByTime(1_000); });
    expect(FakeSocket.made).toHaveLength(2);
  });

  it('keeps backing off while the server opens and closes without data', () => {
    renderHook(() => useWebSocket());
    act(() => { FakeSocket.made[0].open(); FakeSocket.made[0].shut(1006); });
    act(() => { vi.advanceTimersByTime(2_000); });
    act(() => { FakeSocket.made[1].open(); FakeSocket.made[1].shut(1006); });
    // Açılış süreyi sıfırlamaz: ikinci deneme 4 sn sonra
    act(() => { vi.advanceTimersByTime(2_000); });
    expect(FakeSocket.made).toHaveLength(2);
    act(() => { vi.advanceTimersByTime(2_000); });
    expect(FakeSocket.made).toHaveLength(3);
  });

  it('shows the snapshot and reports connected', () => {
    const { result } = renderHook(() => useWebSocket());
    act(() => {
      FakeSocket.made[0].open();
      FakeSocket.made[0].message({ ...snapshot, buses: [{ hatNo: '135', enlem: 39.9, boylam: 32.8 }] });
    });
    expect(result.current.connected).toBe(true);
    expect(result.current.busData[0].hatNo).toBe('135');
  });
});
