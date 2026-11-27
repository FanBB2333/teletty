import type { ReactNode } from 'react';
import { englishLabels, type Labels } from './labels';
import { StyledLines, tailOf } from './screen';
import type { ScreenNow, ScreensNow } from './types';

export interface ScreenWallProps<T extends { id: string; name?: string }> {
  items: readonly T[] | null;
  screens: ScreensNow['screens'] | null;
  unread?: boolean;
  labels?: Labels;
  empty?: ReactNode;
  container?: boolean;
  href?: (item: T) => string;
  onSelect?: (item: T) => void;
  renderHeader?: (item: T) => ReactNode;
  renderFooter?: (item: T) => ReactNode;
  bucket?: (item: T) => string | undefined;
}

function Preview({ screen, waiting, labels }: { screen?: ScreenNow; waiting: string; labels: Labels }) {
  const styled = screen && 'lines' in screen ? screen : null;
  return <pre className="tw-screen" aria-hidden="true"
    style={styled ? { color: styled.theme.fg, background: styled.theme.bg } : undefined}>
    {styled ? <span className="tw-lines"><StyledLines screen={tailOf(styled)} labels={labels} /></span> :
      <span className="tw-wait">{screen && 'error' in screen ? (labels.error ?? englishLabels.error)(screen.error) : waiting}</span>}
  </pre>;
}

export function ScreenWall<T extends { id: string; name?: string }>({
  items, screens, unread, labels, empty, container = true, href, onSelect, renderHeader, renderFooter, bucket,
}: ScreenWallProps<T>) {
  const words = { ...englishLabels, ...labels };
  const waiting = screens ? words.empty : unread ? words.unread : words.reading;
  const content = !items ? <p className="tw-blank">{words.loading}</p> :
      !items.length ? empty ?? <p className="tw-blank">{words.noTerminals}</p> :
      <div className="tw-grid">{items.map((item, i) => (
        <a key={item.id} className="tw-tile" data-b={bucket?.(item)} style={{ ['--i' as string]: i }}
          href={href?.(item)} title={words.openTerminal} role={!href && onSelect ? 'button' : undefined}
          tabIndex={!href && onSelect ? 0 : undefined}
          onClick={e => {
            if (!onSelect || (href && (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || e.button !== 0))) return;
            e.preventDefault();
            onSelect(item);
          }}
          onKeyDown={e => {
            if (!href && onSelect && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); onSelect(item); }
          }}>
          <header>{renderHeader ? renderHeader(item) : <div className="tw-who"><b>{item.name ?? item.id}</b></div>}</header>
          <Preview screen={screens?.[item.id]} waiting={waiting} labels={words} />
          <footer>{renderFooter ? renderFooter(item) : <em>{words.open}</em>}</footer>
        </a>
      ))}</div>;
  return container ? <div className="tw-body">{content}</div> : content;
}
