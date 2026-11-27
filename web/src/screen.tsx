import { useLayoutEffect, useRef, type ComponentProps } from 'react';
import { keyName } from './input';
import { englishLabels, type Labels } from './labels';
import type { ScreenRun, StyledScreen, Typed } from './types';

export function styledOf(screen: Partial<StyledScreen>): StyledScreen | null {
  const { lines, styles, theme } = screen;
  return lines && styles && theme ? { lines, styles, theme } : null;
}

export function tail(text: string, lines = 18) {
  return lines > 0 ? text.split('\n').filter(line => line.trim()).slice(-lines).join('\n') : '';
}

function blank(line: ScreenRun[], screen: StyledScreen) {
  return line.every(([text, index]) => !text.trim() && !screen.styles[index]?.bg);
}

export function tailOf(screen: StyledScreen, keep = 40): StyledScreen {
  let end = screen.lines.length;
  while (end && blank(screen.lines[end - 1], screen)) end--;
  return { ...screen, lines: screen.lines.slice(Math.max(0, end - keep), end) };
}

export function StyledLines({ screen, labels }: { screen: StyledScreen; labels?: Labels }) {
  const shown: number[] = [];
  let wasBlank = false;
  screen.lines.forEach((line, index) => {
    const isBlank = blank(line, screen);
    if (!isBlank || !wasBlank) shown.push(index);
    wasBlank = isBlank;
  });
  if (wasBlank) shown.pop();
  if (!shown.length) return <>{labels?.empty ?? englishLabels.empty}</>;
  return <>{shown.map(i => <span key={i}>{screen.lines[i].map(([text, index], j) => {
    const st = screen.styles[index];
    if (!st || !(st.fg || st.bg || st.b || st.i || st.u || st.s)) return text;
    return <span key={j} style={{
      color: st.fg, background: st.bg, fontWeight: st.b ? 700 : undefined, fontStyle: st.i ? 'italic' : undefined,
      textDecoration: [st.u && 'underline', st.s && 'line-through'].filter(Boolean).join(' ') || undefined,
    }}>{text}</span>;
  })}{'\n'}</span>)}</>;
}

export interface TerminalScreenProps {
  text?: string | null;
  screen?: StyledScreen | null;
  onInput?: (input: Typed) => void;
  labels?: Labels;
  /** Let a host coordinate this viewport with another tab or its composer. */
  scroll?: Pick<ComponentProps<'pre'>, 'ref' | 'onScroll'>;
}

export function TerminalScreen({ text, screen, onInput, labels, scroll }: TerminalScreenProps) {
  const words = { ...englishLabels, ...labels };
  const pane = useRef<HTMLPreElement>(null);
  const follow = useRef(true);
  useLayoutEffect(() => {
    if (pane.current && follow.current) pane.current.scrollTop = pane.current.scrollHeight;
  }, [text, screen]);
  function type(input: Typed) {
    follow.current = true;
    onInput?.(input);
  }
  return <pre className="terminal-screen" ref={scroll ? scroll.ref : pane} tabIndex={0} aria-label={words.screen}
    data-typing={onInput ? '' : undefined} title={onInput ? words.typeHint : undefined}
    style={screen ? { color: screen.theme.fg, background: screen.theme.bg } : undefined}
    onScroll={scroll ? scroll.onScroll : ({ currentTarget: el }) => { follow.current = el.scrollHeight - el.scrollTop - el.clientHeight < 60; }}
    onKeyDown={e => {
      if (!onInput || e.nativeEvent.isComposing || e.metaKey) return;
      const name = keyName(e);
      if (name) { e.preventDefault(); type({ keys: [name] }); }
      else if (e.key.length === 1 && !e.ctrlKey) { e.preventDefault(); type({ text: e.key }); }
    }}
    onPaste={e => {
      if (!onInput) return;
      const pasted = e.clipboardData.getData('text');
      if (pasted) { e.preventDefault(); type({ paste: pasted }); }
    }}>
    {screen ? <StyledLines screen={screen} labels={labels} /> :
      text == null ? words.loading : text.replace(/\n(?:[ \t]*\n){2,}/g, '\n\n') || words.empty}
  </pre>;
}
