import { createRoot } from 'react-dom/client';
import { createClient } from '@teletty/web';
import '@teletty/web/styles.css';
import { App } from './App';
import './app.css';

function sessionToken() {
  const url = new URL(location.href);
  const supplied = url.searchParams.get('token');
  if (supplied !== null) {
    url.searchParams.delete('token');
    history.replaceState(history.state, '', url);
  }
  try {
    if (supplied === null) return sessionStorage.getItem('teletty.token') ?? undefined;
    if (supplied) sessionStorage.setItem('teletty.token', supplied);
    else sessionStorage.removeItem('teletty.token');
  } catch { /* The supplied token also works when browser storage is unavailable. */ }
  return supplied || undefined;
}

createRoot(document.getElementById('root')!).render(<App client={createClient('', sessionToken())} />);
