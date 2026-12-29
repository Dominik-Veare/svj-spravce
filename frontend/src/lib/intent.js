import { useEffect, useRef } from 'react';

/**
 * Jednorázový úmysl předaný mezi obrazovkami, např. „otevři Výdaje a rovnou formulář nového výdaje“.
 *   odesílatel:  requestIntent('new-expense')   (a přepnutí obrazovky)
 *   příjemce:    useIntent('new-expense', openForm, ready)
 */
const EVENT = 'svj:intent';
let pending = null;

export function requestIntent(name) {
  pending = name;
  window.dispatchEvent(new Event(EVENT));
}

export function useIntent(name, handler, ready = true) {
  const handlerRef = useRef(handler);
  useEffect(() => {
    handlerRef.current = handler;
  });
  useEffect(() => {
    if (!ready) return undefined;
    const run = () => {
      if (pending !== name) return;
      pending = null;
      handlerRef.current();
    };
    run();
    window.addEventListener(EVENT, run);
    return () => window.removeEventListener(EVENT, run);
  }, [name, ready]);
}
