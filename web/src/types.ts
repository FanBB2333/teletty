export const KEYS = [
  'enter', 'esc', 'tab', 'shift+tab', 'space', 'backspace', 'up', 'down', 'left', 'right',
  'pageup', 'pagedown', '1', '2', '3', '4', 'y', 'n', '/', 'ctrl+c', 'ctrl+d', 'ctrl+o', 'ctrl+t',
] as const;
export type KeyName = typeof KEYS[number];
export type Typed = { text: string } | { paste: string } | { keys: KeyName[] };

export type ScreenRun = [text: string, styleIndex: number];
export interface ScreenStyle {
  fg?: string;
  bg?: string;
  b?: boolean;
  i?: boolean;
  u?: boolean;
  s?: boolean;
}
export interface ScreenTheme { fg: string; bg: string }
export interface StyledScreen { lines: ScreenRun[][]; styles: ScreenStyle[]; theme: ScreenTheme }
export type ScreenNow = (StyledScreen & { text: string }) | { error: string };
export interface ScreensNow { screens: Record<string, ScreenNow> }

export interface TermOption { index: number; label: string; current: boolean; key: string | null }
export interface TermPrompt { digest: string; title: string; body: string[]; options: TermOption[]; hint: string }

export type BackendName = 'headless' | 'tmux' | 'herdr';
export type Backends = Record<BackendName, { ok: boolean; note: string }>;
export interface TerminalInfo {
  id: string;
  name: string;
  backend: BackendName;
  cwd: string;
  argv: string[];
  created: string;
  status: 'running' | 'exited' | 'failed' | 'unavailable';
  error?: string;
  typing: boolean;
  attach: string | null;
}
export interface OpenTerminalOptions {
  argv: string[];
  name?: string;
  cwd?: string;
  env?: Record<string, string>;
  backend?: BackendName;
}
export interface TerminalDetail extends Partial<StyledScreen> {
  terminal: TerminalInfo;
  text: string;
  prompt: TermPrompt | null;
}
export interface ScreenOptions { styled?: boolean; history?: boolean }
