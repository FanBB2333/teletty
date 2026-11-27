import assert from 'node:assert/strict';
import { test } from 'node:test';
import React, { createRef } from 'react';
import { act, create } from 'react-test-renderer';
import { ScreenWall, TerminalScreen, promptDismissed, usePrompt, useScreens, useTyper } from '../src/index';
import { App } from '../app/App';

test('standalone wall labels an unavailable terminal alongside the healthy one', async () => {
  globalThis.React = React; // tsx uses classic JSX for the separately configured Vite app.
  globalThis.location = { hash: '' };
  globalThis.document = { hidden: false };
  globalThis.window = Object.assign(new EventTarget(), { setTimeout });
  const client = {
    terminals: async () => ({ terminals: [
      { id: 'up', name: 'Ready', backend: 'tmux', status: 'running' },
      { id: 'down', name: 'Offline', backend: 'herdr', status: 'unavailable', error: 'Host offline' },
    ] }),
    screens: async () => ({ screens: {} }),
  };
  let tree;
  try {
    await act(async () => { tree = create(<App client={client} />); });
    const statuses = tree.root.findAllByProps({ className: 'status' });
    assert.deepEqual(statuses.map(s => s.children.filter(child => typeof child === 'string').join('')), ['Running', 'Unavailable']);
    assert.ok(JSON.stringify(tree.toJSON()).includes('Host offline'));
  } finally {
    act(() => tree?.unmount());
  }
});

test('a host owns the viewport across text and style updates', () => {
  const viewport = { scrollTop: 12, scrollHeight: 900, clientHeight: 120 };
  const ref = createRef();
  let scrolled;
  const scroll = { ref, onScroll: e => { scrolled = e.currentTarget; } };
  let tree;
  act(() => { tree = create(<TerminalScreen text="one" scroll={scroll} />, { createNodeMock: () => viewport }); });
  assert.equal(ref.current, viewport);
  tree.root.findByType('pre').props.onScroll({ currentTarget: viewport });
  assert.equal(scrolled, viewport);
  act(() => tree.update(<TerminalScreen text="two" scroll={scroll} />));
  assert.equal(viewport.scrollTop, 12);
  act(() => tree.unmount());
});

test('wall distinguishes a loading message and rich empty content', () => {
  const empty = <div className="tw-blank"><b>Title</b><p>Details</p></div>;
  const tree = create(<ScreenWall items={null} screens={null} empty={empty} labels={{ loading: 'Wait' }} />);
  assert.deepEqual(tree.root.findByType('p').children, ['Wait']);
  tree.update(<ScreenWall items={[]} screens={null} empty={empty} />);
  assert.deepEqual(tree.root.findByType('b').children, ['Title']);
  assert.deepEqual(tree.root.findByType('p').children, ['Details']);
  tree.unmount();
});

test('a host can keep the wall container when switching to a room', () => {
  function Page({ wall }) {
    return <div className={wall ? 'tw-body' : 'room'}>
      {wall ? <ScreenWall container={false} items={[]} screens={null} /> : <pre>Room</pre>}
    </div>;
  }
  const tree = create(<Page wall />);
  const container = tree.root.findByType('div');
  assert.equal(container.props.className, 'tw-body');
  tree.update(<Page wall={false} />);
  assert.equal(tree.root.findByType('div'), container);
  tree.unmount();
});

test('pausing a wall retains its snapshot and ignores an outstanding response', async () => {
  globalThis.document = { hidden: false };
  globalThis.window = globalThis;
  let result, finish, calls = 0, tree;
  const read = async () => {
    calls++;
    if (calls === 2) await new Promise(resolve => { finish = resolve; });
    return { screens: { a: { error: String(calls) } } };
  };
  function Wall({ delay }) {
    result = useScreens(read, delay);
    return null;
  }
  await act(async () => { tree = create(<Wall delay={60000} />); });
  assert.equal(result.screens.a.error, '1');
  act(() => { result.refresh(); });
  act(() => tree.update(<Wall delay={null} />));
  await act(async () => { finish(); });
  result.refresh();
  assert.equal(calls, 2);
  assert.equal(result.screens.a.error, '1');
  await act(async () => tree.update(<Wall delay={60000} />));
  assert.equal(result.screens.a.error, '3');
  act(() => tree.unmount());
});

test('each drained batch redraws and the host sees failures after navigation', async () => {
  globalThis.window = globalThis;
  const errors = [];
  let input, tree, reject, redraws = 0;
  async function send(event) {
    if (event.text === 'fail') await new Promise((_, fail) => { reject = fail; });
  }
  function Room() {
    input = useTyper(send, () => { redraws++; }, message => errors.push(message));
    return null;
  }
  act(() => { tree = create(<Room />); });
  input({ text: 'a' });
  await Promise.resolve();
  input({ text: 'b' });
  await new Promise(resolve => setTimeout(resolve, 180));
  assert.equal(redraws, 2);
  input({ text: 'fail' });
  act(() => tree.unmount());
  reject(new Error('lost reply'));
  await Promise.resolve();
  await Promise.resolve();
  assert.deepEqual(errors, ['lost reply']);
});

test('a successful prompt answer stays dismissed after navigating away', async () => {
  globalThis.window = new EventTarget();
  let prompt, finish, tree, closed = false;
  const id = 'room:digest';
  function Dialog() {
    prompt = usePrompt({ id, choices: [{ label: 'OK', pick: () => new Promise(resolve => { finish = resolve; }) }],
      onClose: () => { closed = true; } });
    return null;
  }
  act(() => { tree = create(<Dialog />); });
  let answer;
  act(() => { answer = prompt.run(0); });
  act(() => tree.unmount());
  finish();
  await answer;
  assert.equal(promptDismissed(id), true);
  assert.equal(closed, false);
});
