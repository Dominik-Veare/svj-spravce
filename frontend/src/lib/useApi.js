import { useCallback, useEffect, useRef, useSyncExternalStore } from 'react';

/**
 * Malá vrstva pro načítání dat (bez externích závislostí).
 *
 *   const { data, loading, error, reload } = useApi('payments/2026', () => getPayments(2026), [2026]);
 *   ...po zápisu:  invalidate('payments', 'dashboard');
 *
 * - Klíče jsou řetězce oddělené lomítkem ("payments/2026", "accounting/2026/to_date").
 * - invalidate(prefix, ...) přenačte všechna připojená data, jejichž klíč je roven prefixu
 *   nebo začíná "prefix/". Nepřipojená data se zahodí z cache. invalidate() bez argumentů = vše.
 * - Při každém připojení komponenty se data načtou znovu (dříve načtená data z cache
 *   se mezitím zobrazí), takže chování odpovídá původnímu „načti při mountu“.
 * - Volitelný 4. parametr: { onError(err), keepPreviousData }
 *     onError – zavolá se při chybě načtení,
 *     keepPreviousData – při změně klíče vrací do načtení nového klíče předchozí data.
 */

const EMPTY = Object.freeze({ data: undefined, loading: true, error: null });

const cache = new Map(); // key -> { data, loading, error }
const inflight = new Map(); // key -> token posledního požadavku
const mounted = new Map(); // key -> Set<{ current: fetcher }>
const listeners = new Set();

function emit() {
  for (const l of listeners) l();
}

function subscribe(listener) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

function getEntry(key) {
  return cache.get(key) || EMPTY;
}

function setEntry(key, patch) {
  cache.set(key, { ...getEntry(key), ...patch });
  emit();
}

async function run(key, fetcher) {
  const token = {};
  inflight.set(key, token);
  setEntry(key, { loading: true });
  try {
    const data = await fetcher();
    if (inflight.get(key) === token) {
      inflight.delete(key);
      setEntry(key, { data, loading: false, error: null });
    }
    return data;
  } catch (error) {
    if (inflight.get(key) === token) {
      inflight.delete(key);
      setEntry(key, { loading: false, error });
    }
    throw error;
  }
}

function keyMatches(key, prefix) {
  return key === prefix || key.startsWith(`${prefix}/`);
}

/** Přenačte (nebo zahodí z cache) data, jejichž klíč odpovídá některému z prefixů. */
export function invalidate(...prefixes) {
  const all = prefixes.length === 0;
  const keys = new Set([...cache.keys(), ...mounted.keys()]);
  for (const key of keys) {
    // Připomínky vycházejí ze všech agend – přepočítají se po každém zápisu
    if (key !== 'alerts' && !all && !prefixes.some((p) => keyMatches(key, p))) continue;
    const refs = mounted.get(key);
    if (refs && refs.size > 0) {
      const [first] = refs;
      run(key, first.current).catch(() => {});
    } else {
      cache.delete(key);
      inflight.delete(key);
    }
  }
}

/** Zneplatní všechna finanční data (platby, výdaje, účetnictví, vyúčtování, nástěnka). */
export function invalidateFinance() {
  invalidate('payments', 'expenses', 'accounting', 'settlement', 'dashboard');
}

export function useApi(key, fetcher, deps = [], options = {}) {
  const fetcherRef = useRef(fetcher);
  const onErrorRef = useRef(options.onError);

  useEffect(() => {
    fetcherRef.current = fetcher;
    onErrorRef.current = options.onError;
  });

  // Registrace + načtení při připojení / změně klíče či závislostí
  useEffect(() => {
    if (key == null) return undefined;
    const ref = { current: (...args) => fetcherRef.current(...args) };
    let set = mounted.get(key);
    if (!set) {
      set = new Set();
      mounted.set(key, set);
    }
    set.add(ref);
    run(key, ref.current).catch(() => {});
    return () => {
      set.delete(ref);
      if (set.size === 0) mounted.delete(key);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, ...deps]);

  const entry = useSyncExternalStore(subscribe, () => (key == null ? EMPTY : getEntry(key)));

  // Hlášení chyb (jednou na každý nový objekt chyby)
  const reportedRef = useRef(null);
  useEffect(() => {
    if (entry.error && entry.error !== reportedRef.current) {
      reportedRef.current = entry.error;
      onErrorRef.current?.(entry.error);
    }
  }, [entry.error]);

  const reload = useCallback(
    () => (key == null ? Promise.resolve(undefined) : run(key, (...args) => fetcherRef.current(...args))),
    [key],
  );

  // Předchozí data pro keepPreviousData (např. při přepnutí filtru nevyskočí prázdný stav)
  const prevDataRef = useRef(undefined);
  useEffect(() => {
    if (entry.data !== undefined) prevDataRef.current = entry.data;
  }, [entry.data]);
  const data =
    entry.data !== undefined || !options.keepPreviousData ? entry.data : prevDataRef.current;

  return { data, loading: entry.loading, error: entry.error, reload };
}
