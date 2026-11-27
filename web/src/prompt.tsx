import { useEffect, useId, useRef, useState, type ReactNode } from 'react';
import { englishLabels, type Labels } from './labels';
import type { TermPrompt } from './types';

export interface PromptChoice { label: string; tone?: 'primary' | 'danger'; pick: () => Promise<unknown> | void }

export function paragraphs(lines: readonly string[]) {
  const result: string[] = [];
  for (const line of lines) {
    const last = result.at(-1);
    if (last && /\s/.test(last) && /\s/.test(line) && !/[.?!:。？！：]$/.test(last)) result[result.length - 1] += ' ' + line;
    else result.push(line);
  }
  return result;
}

const dismissed = new Set<string>();
export const promptDismissed = (id: string) => dismissed.has(id);

export interface PromptOptions {
  id: string;
  choices: readonly PromptChoice[];
  onClose: () => void;
  labels?: Labels;
}

/** Mount for the lifetime of an open dialog. Scope id to both the terminal and the digest. */
export function usePrompt({ id, choices, onClose, labels }: PromptOptions) {
  const [busy, setBusy] = useState(-1);
  const [error, setError] = useState('');
  const pending = useRef(false);
  const active = useRef(false);
  useEffect(() => {
    active.current = true;
    return () => { active.current = false; };
  }, []);
  function finish() {
    dismissed.add(id);
    onClose();
  }
  function close() {
    if (!pending.current) finish();
  }
  async function run(i: number) {
    if (pending.current || !choices[i]) return;
    pending.current = true;
    setBusy(i);
    setError('');
    try {
      await choices[i].pick();
      if (active.current) finish();
    } catch (e) {
      if (active.current) setError((labels?.error ?? englishLabels.error)(e));
    } finally {
      pending.current = false;
      if (active.current) setBusy(-1);
    }
  }
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if (e.defaultPrevented || e.metaKey || e.ctrlKey || e.altKey || e.isComposing ||
          (e.target instanceof Element && e.target.closest('input, textarea, [contenteditable=true]'))) return;
      const n = Number(e.key);
      if (Number.isInteger(n) && n >= 1 && n <= choices.length) { e.preventDefault(); void run(n - 1); }
    };
    window.addEventListener('keydown', key);
    return () => window.removeEventListener('keydown', key);
  });
  return { busy, error, run, close };
}

export interface PromptDialogProps {
  id: string;
  prompt: TermPrompt;
  onAnswer: (digest: string, option: number) => Promise<unknown>;
  onClose: () => void;
  labels?: Labels;
  children?: ReactNode;
}

export function PromptDialog(props: PromptDialogProps) {
  return <OpenPrompt key={props.id + '/' + props.prompt.digest} {...props} />;
}

function OpenPrompt({ id, prompt, onAnswer, onClose, children, labels }: PromptDialogProps) {
  const words = { ...englishLabels, ...labels };
  const titleId = useId();
  const dialog = useRef<HTMLDialogElement>(null);
  const choices = prompt.options.map(option => ({ label: option.label, pick: () => onAnswer(prompt.digest, option.index) }));
  const { busy, error, run, close } = usePrompt({ id, choices, onClose, labels });
  useEffect(() => {
    const el = dialog.current!;
    el.showModal();
    return () => el.close();
  }, []);
  return <dialog ref={dialog} aria-labelledby={titleId} onCancel={e => { e.preventDefault(); close(); }}>
    <h2 id={titleId}>{prompt.title || words.promptTitle}</h2>
    {paragraphs(prompt.body.filter(line => line !== prompt.title)).map((line, i) => <p key={i}>{line}</p>)}
    <div role="group" aria-label={words.choices}>
      {prompt.options.map((option, i) => <button type="button" key={option.index} data-current={option.current || undefined}
        aria-busy={busy === i} disabled={busy >= 0} onClick={() => void run(i)}>
        <kbd aria-hidden="true">{words.shortcut(i + 1)}</kbd> {option.label}
      </button>)}
    </div>
    {prompt.hint && <p>{prompt.hint}</p>}
    {children}
    {error && <p role="alert">{error}</p>}
    <button type="button" disabled={busy >= 0} onClick={close}>{words.dismiss}</button>
  </dialog>;
}
