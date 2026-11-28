import { useEffect, useState, type FormEvent } from 'react';
import {
  KEYS, PromptDialog, ScreenWall, TerminalScreen, promptDismissed, styledOf, useScreens, useTyper,
  type TelettyClient, type TerminalInfo,
} from '@teletty/web';
import { usePolling } from '../src/poll';
import { CloseDialog, OpenDialog } from './dialogs';
import { appLabels, type AppLabels } from './labels';

type Props = { client: TelettyClient; labels: AppLabels };
const address = (id: string) => '#/' + encodeURIComponent(id);
function selection() {
  try { return location.hash.startsWith('#/') ? decodeURIComponent(location.hash.slice(2)) : ''; }
  catch { return ''; }
}

function Status({ terminal, labels }: { terminal: TerminalInfo; labels: AppLabels }) {
  return <span className="status" data-status={terminal.status} title={terminal.error}><i aria-hidden="true" />{labels[terminal.status]}</span>;
}

function Wall({ client, labels }: Props) {
  const list = usePolling(client.terminals, 2500);
  const wall = useScreens(client.screens);
  const [opening, setOpening] = useState(false);
  const error = list.error ?? wall.error;
  return <>
    <header className="page-heading">
      <div><h1>{labels.terminals}</h1>{list.data && <span className="count">{labels.count(list.data.terminals.length)}</span>}</div>
      <button className="primary" onClick={() => setOpening(true)}>{labels.newTerminal}</button>
    </header>
    {error && <div className="notice" role="alert">{labels.error(error)}
      <button onClick={() => { list.refresh(); wall.refresh(); }}>{labels.retry}</button>
    </div>}
    {(list.data || !list.error) && <ScreenWall items={list.data?.terminals ?? null} screens={wall.screens} unread={wall.unread}
      href={t => address(t.id)} labels={labels}
      renderHeader={t => <><div className="tw-who"><b>{t.name}</b><span>{labels.backends[t.backend]}</span></div><Status terminal={t} labels={labels} /></>}
      renderFooter={t => <><span>{t.cwd}</span><em>{labels.open}</em></>} />}
    {opening && <OpenDialog client={client} labels={labels} onClose={() => setOpening(false)}
      onOpen={id => { setOpening(false); location.hash = address(id); }} />}
  </>;
}

function Room({ client, labels, id }: Props & { id: string }) {
  const { data, error, refresh } = usePolling(() => client.terminal(id, { styled: true, history: true }), 2000);
  const [actionError, setActionError] = useState(''), [closing, setClosing] = useState(false);
  const [asking, setAsking] = useState(false), [draft, setDraft] = useState(''), [submitting, setSubmitting] = useState(false);
  const terminal = data?.terminal, prompt = data?.prompt;
  const promptId = prompt && id + ':' + prompt.digest;
  const running = terminal?.status === 'running';
  useEffect(() => { setAsking(!!promptId && !promptDismissed(promptId)); }, [promptId]);
  const typeIn = useTyper(async input => {
    setActionError('');
    if ('keys' in input) await client.keys(id, input.keys);
    else if ('paste' in input) await client.type(id, input.paste, true);
    else await client.type(id, input.text);
  }, refresh, message => setActionError(labels.error(message)));
  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!draft || submitting) return;
    setSubmitting(true);
    setActionError('');
    try { await client.submit(id, draft); setDraft(''); refresh(); }
    catch (e) { setActionError(labels.error(e)); }
    finally { setSubmitting(false); }
  }
  return <>
    <a className="back" href="#">{labels.back}</a>
    <header className="page-heading">
      <div><h1>{terminal?.name ?? id}</h1>{terminal && <Status terminal={terminal} labels={labels} />}</div>
      {terminal && <button onClick={() => setClosing(true)}>{labels.closeTerminal}</button>}
    </header>
    {terminal && <p className="terminal-context">{labels.backends[terminal.backend]}<span>{terminal.cwd}</span></p>}
    {(error || actionError) && <div className="notice" role="alert">{actionError || labels.error(error)}
      {error && <button onClick={refresh}>{labels.retry}</button>}
    </div>}
    <div className="console">
      <TerminalScreen screen={data && styledOf(data)} text={data?.text} onInput={running && terminal.typing ? typeIn : undefined} labels={labels} />
      <div className="keybar" role="group" aria-label={labels.keys}>
        {KEYS.map(key => <button key={key} disabled={!running} aria-label={labels.keyNames[key] ?? labels.keycaps[key]}
          onClick={() => typeIn({ keys: [key] })}>{labels.keycaps[key]}</button>)}
      </div>
    </div>
    {running && !terminal.typing && <form className="submit" onSubmit={submit}>
      <input value={draft} aria-label={labels.message} placeholder={labels.message} onChange={e => setDraft(e.target.value)} />
      <button disabled={submitting || !draft}>{labels.submit}</button>
    </form>}
    {running && prompt && <button className="prompt-action" onClick={() => setAsking(true)}>{labels.answer}</button>}
    {running && asking && prompt && promptId && <PromptDialog id={promptId} prompt={prompt} labels={labels} onClose={() => setAsking(false)}
      onAnswer={async (digest, option) => { try { await client.answer(id, digest, option); } finally { refresh(); } }} />}
    {closing && terminal && <CloseDialog id={id} name={terminal.name} client={client} labels={labels}
      onClose={() => setClosing(false)} onClosed={() => { location.hash = ''; }} />}
  </>;
}

export function App({ client, labels = appLabels }: { client: TelettyClient; labels?: AppLabels }) {
  const [id, setId] = useState(selection);
  useEffect(() => {
    const change = () => setId(selection());
    window.addEventListener('hashchange', change);
    return () => window.removeEventListener('hashchange', change);
  }, []);
  useEffect(() => { document.title = labels.brand; }, [labels.brand]);
  return <>
    <header className="masthead"><a href="#"><img src="./favicon.svg" alt="" width="24" height="24" />{labels.brand}</a></header>
    <main>{id ? <Room key={id} id={id} client={client} labels={labels} /> : <Wall client={client} labels={labels} />}</main>
  </>;
}
