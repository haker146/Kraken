/**
 * language: JavaScript, file: useSteamDetails.js, runtime: Browser/QWebEngine
 * Fetches game details (description, screenshots, genres, trailers, etc.)
 * via the Python bridge's get_store_game_details slot.
 */
import { useState, useEffect, useRef } from 'react';
import { bridge } from '../lib/bridge';

const CACHE = new Map();
const CACHE_TTL = 30 * 60 * 1000; // 30 min

export function useSteamDetails(appId) {
  const key = String(appId ?? '');
  const [data, setData] = useState(() => CACHE.get(key)?.data ?? null);
  const [loading, setLoading] = useState(() => Boolean(appId) && !CACHE.get(key)?.data);
  const [error, setError] = useState(null);
  const pendingRef = useRef(null);
  const dataRef = useRef(data);

  useEffect(() => {
    dataRef.current = data;
  }, [data]);

  useEffect(() => {
    if (!appId) {
      setLoading(false);
      return undefined;
    }

    // Cache hit — serve immediately
    const cached = CACHE.get(key);
    if (cached && Date.now() - cached.ts < CACHE_TTL) {
      setData(cached.data);
      setLoading(false);
      return undefined;
    }

    setData(null);
    setLoading(true);
    setError(null);
    let cancelled = false;
    pendingRef.current = key;

    const isDev = import.meta.env.DEV;
    const isElectron = typeof window !== 'undefined' && typeof window.KrakenAPI !== 'undefined';

    if (isDev || isElectron) {
      bridge.call('get_store_game_details', key)
        .then(resStr => {
          if (cancelled || pendingRef.current !== key) return;
          const json = typeof resStr === 'string' ? JSON.parse(resStr) : resStr;
          const detail = json?.[key]?.data ?? json ?? null;
          CACHE.set(key, { data: detail, ts: Date.now() });
          setData(detail);
        })
        .catch(e => { if (!cancelled) setError(String(e)); })
        .finally(() => { if (!cancelled) setLoading(false); });
      return () => { cancelled = true; };
    }

    const handler = (raw) => {
      try {
        const payload = typeof raw === 'string' ? JSON.parse(raw) : raw;
        if (payload.task !== 'game_details') return;
        if (String(payload.app_id) !== key) return;
        if (cancelled || pendingRef.current !== key) return;

        if (payload.partial) {
          if (!dataRef.current) {
            setData({
              name: payload.name,
              header_image: payload.header_image,
              screenshots: [],
            });
          }
          return;
        }

        if (payload.extra_only) {
          setData(prev => {
            const merged = { ...(prev || {}), ...payload };
            delete merged.extra_only;
            delete merged.task;
            delete merged.success;
            delete merged.message;
            CACHE.set(key, { data: merged, ts: Date.now() });
            return merged;
          });
          setLoading(false);
          bridge.off('task_finished', handler);
          return;
        }

        const detail = payload.data ?? payload;
        CACHE.set(key, { data: detail, ts: Date.now() });
        setData(detail);
        setLoading(false);
      } catch (e) {
        console.error('[useSteamDetails] parse error:', e);
      }
    };

    bridge.on('task_finished', handler);

    bridge.ready.then(() => {
      if (!cancelled && pendingRef.current === key) {
        bridge.call('get_store_game_details', key);
      }
    });

    const timer = setTimeout(() => {
      if (!cancelled) {
        bridge.off('task_finished', handler);
        setLoading(false);
        if (!dataRef.current) setError('Timeout fetching game details.');
      }
    }, 15000);

    return () => {
      cancelled = true;
      clearTimeout(timer);
      bridge.off('task_finished', handler);
    };
  }, [appId, key]);

  return { data, loading, error };
}
