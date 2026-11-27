import { useEffect, useId, useRef, useState, type FormEvent, type ReactNode } from 'react';
import type { BackendName, Backends, TelettyClient } from '@teletty/web';
import type { AppLabels } from './labels';

function Modal({ title, close, children }: { title: string; close: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  useEffect(() => {
    const dialog = ref.current!;
    dialog.showModal();
    return () => dialog.close();
  }, []);
  return <dialog ref={ref} aria-labelledby={titleId} onCancel={e => { e.preventDefault(); close(); }}>
    <h2 id={titleId}>{title}</h2>
    {children}
  </dialog>;
}

interface DialogProps { client: TelettyClient; labels: AppLabels; onClose: () => void }

export function OpenDialog({ client, labels, onClose, onOpen }: DialogProps & { onOpen: (id: string) => void }) {
  const [argv, setArgv] = useState(''), [name, setName] = useState(''), [cwd, setCwd] = useState('');
  const [backend, setBackend] = useState<BackendName | ''>('');
  const [available, setAvailable] = useState<Backends | null>(null);
  const [busy, setBusy] = useState(false), [error, setError] = useState('');
  useEffect(() => {
    let alive = true;
    void client.backends().then(result => {
      if (alive) setAvailable(result);
    }, e => { if (alive) setError(labels.error(e)); });
    return () => { alive = false; };
  }, [client, labels]);
  async function open(e: FormEvent) {
    e.preventDefault();
    if (busy) return;
    setBusy(true);
    setError('');
    try {
      const info = await client.open({ argv: argv.split('\n'), name: name || undefined, cwd: cwd || undefined, backend: backend || undefined });
      onOpen(info.id);
    } catch (e) { setError(labels.error(e)); }
    finally { setBusy(false); }
  }
  return <Modal title={labels.newTerminal} close={() => { if (!busy) onClose(); }}>
    <form onSubmit={open}>
      <label>{labels.command}
        <textarea autoFocus required rows={3} value={argv} spellCheck={false} placeholder={labels.commandExample}
          aria-describedby="argv-help" onChange={e => setArgv(e.target.value)} />
      </label>
      <p className="field-help" id="argv-help">{labels.commandHelp}</p>
      <label>{labels.name}<input value={name} placeholder={labels.optional} onChange={e => setName(e.target.value)} /></label>
      <label>{labels.cwd}<input value={cwd} placeholder={labels.optional} spellCheck={false} onChange={e => setCwd(e.target.value)} /></label>
      <label>{labels.backend}
        <select value={backend} onChange={e => setBackend(e.target.value as BackendName | '')}>
          <option value="">{labels.defaultBackend}</option>
          {(Object.keys(labels.backends) as BackendName[]).map(b =>
            <option value={b} key={b} disabled={available?.[b]?.ok === false}>{labels.backends[b]}</option>)}
        </select>
      </label>
      {backend && available?.[backend]?.note && <p className="field-help">{available[backend].note}</p>}
      {error && <p role="alert">{error}</p>}
      <div className="actions">
        <button type="button" disabled={busy} onClick={onClose}>{labels.cancel}</button>
        <button className="primary" disabled={busy || !argv.split('\n')[0].trim() || (!!backend && available?.[backend]?.ok === false)}>{labels.newTerminal}</button>
      </div>
    </form>
  </Modal>;
}

export function CloseDialog({ client, labels, onClose, id, name, onClosed }: DialogProps & {
  id: string; name: string; onClosed: () => void;
}) {
  const [busy, setBusy] = useState(false), [error, setError] = useState('');
  async function closeTerminal() {
    if (busy) return;
    setBusy(true);
    try { await client.close(id); onClosed(); }
    catch (e) { setError(labels.error(e)); setBusy(false); }
  }
  return <Modal title={labels.confirmClose(name)} close={() => { if (!busy) onClose(); }}>
    <p>{labels.closeDetail}</p>
    {error && <p role="alert">{error}</p>}
    <div className="actions">
      <button autoFocus type="button" disabled={busy} onClick={onClose}>{labels.cancel}</button>
      <button className="danger" type="button" disabled={busy} onClick={() => void closeTerminal()}>{labels.closeTerminal}</button>
    </div>
  </Modal>;
}
