import type {
  Backends, KeyName, OpenTerminalOptions, ScreenOptions, ScreensNow, TerminalDetail, TerminalInfo,
} from './types';

export class TelettyHTTPError extends Error {
  constructor(readonly status: number, message: string, readonly code?: string) {
    super(message);
    this.name = 'TelettyHTTPError';
  }
}

/** The base URL is the server or mount point, before /api. An empty string uses the same origin. */
export function createClient(baseUrl: string, token?: string) {
  const api = baseUrl.replace(/\/+$/, '') + '/api';
  async function request<T>(path: string, method = 'GET', body?: unknown): Promise<T> {
    const headers = new Headers({ Accept: 'application/json' });
    if (token) headers.set('Authorization', 'Bearer ' + token);
    if (body !== undefined) headers.set('Content-Type', 'application/json');
    const response = await fetch(api + path, { method, headers, body: JSON.stringify(body) });
    if (!response.ok) {
      const error = await response.json().catch(() => null);
      const message = typeof error?.detail === 'string' ? error.detail : response.statusText || String(response.status);
      throw new TelettyHTTPError(response.status, message, error?.code);
    }
    return response.json() as Promise<T>;
  }
  const path = (id: string) => '/terminals/' + encodeURIComponent(id);
  const post = (id: string, action: string, body: unknown) =>
    request<{ ok: true }>(path(id) + '/' + action, 'POST', body);
  return {
    health: () => request<{ ok: true; app: string; version: string }>('/health'),
    backends: () => request<Backends>('/backends'),
    terminals: () => request<{ terminals: TerminalInfo[] }>('/terminals'),
    open: (options: OpenTerminalOptions) => request<TerminalInfo>('/terminals', 'POST', options),
    terminal: (id: string, { styled = false, history = false }: ScreenOptions = {}) =>
      request<TerminalDetail>(path(id) + '?styled=' + Number(styled) + '&history=' + Number(history)),
    screens: () => request<ScreensNow>('/screens'),
    keys: (id: string, keys: readonly KeyName[]) => post(id, 'keys', { keys }),
    type: (id: string, text: string, paste = false) => post(id, 'type', { text, paste }),
    submit: (id: string, text: string) => post(id, 'submit', { text }),
    answer: (id: string, digest: string, option: number) => post(id, 'prompt', { digest, option }),
    close: (id: string) => request<{ ok: true }>(path(id), 'DELETE'),
  };
}
export type TelettyClient = ReturnType<typeof createClient>;
