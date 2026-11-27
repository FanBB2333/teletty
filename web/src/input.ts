import { useCallback, useEffect, useRef } from 'react';
import type { KeyName, Typed } from './types';
import { englishLabels } from './labels';

const namedKeys: Record<string, KeyName> = {
  Enter: 'enter', Escape: 'esc', Backspace: 'backspace', ArrowUp: 'up', ArrowDown: 'down',
  ArrowLeft: 'left', ArrowRight: 'right', PageUp: 'pageup', PageDown: 'pagedown',
};
const controlKeys: Record<string, KeyName> = { c: 'ctrl+c', d: 'ctrl+d', o: 'ctrl+o', t: 'ctrl+t' };

export function keyName(e: Pick<KeyboardEvent, 'key' | 'ctrlKey' | 'metaKey' | 'altKey' | 'shiftKey'>): KeyName | null {
  if (e.ctrlKey && !e.metaKey && !e.altKey) {
    const name = controlKeys[e.key.toLowerCase()];
    if (name) return name;
  }
  if (e.key === 'Tab') return e.shiftKey ? 'shift+tab' : 'tab';
  return namedKeys[e.key] ?? null;
}

export function useTyper(send: (input: Typed) => Promise<unknown>, settled?: () => void, fail?: (message: string) => void) {
  const queue = useRef<Typed[]>([]);
  const running = useRef(false);
  const mounted = useRef(false);
  const redraws = useRef(new Set<number>());
  const callbacks = useRef({ send, settled, fail });
  callbacks.current = { send, settled, fail };
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      for (const timer of redraws.current) clearTimeout(timer);
      redraws.current.clear();
    };
  }, []);
  return useCallback((input: Typed) => {
    const last = queue.current.at(-1);
    if ('text' in input && last && 'text' in last) last.text += input.text;
    else queue.current.push({ ...input });
    if (running.current) return;
    running.current = true;
    void (async () => {
      while (queue.current.length) {
        const next = queue.current.shift()!;
        try {
          await callbacks.current.send(next);
        } catch (error) {
          queue.current = [];
          callbacks.current.fail?.(englishLabels.error(error));
        }
      }
      running.current = false;
      if (mounted.current) {
        const timer = window.setTimeout(() => {
          redraws.current.delete(timer);
          callbacks.current.settled?.();
        }, 150);
        redraws.current.add(timer);
      }
    })();
  }, []);
}
