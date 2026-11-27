"""An isolated, fragmented-frame herdr protocol 22 host."""
import json
import socket
import socketserver
import threading
from copy import deepcopy

def agent(id='t1', **fields):
    return dict(terminal_id=id, pane_id=f'w1:{id}', workspace_id='w1', tab_id='tab1',
                agent='codex', name='Reviewer', title='检查测试', cwd='/unrelated', foreground_cwd=None,
                agent_status='working', completion_seq=None, state_change_seq=1, focused=False, revision=1) | fields


class FakeHerdr(socketserver.ThreadingUnixStreamServer):
    daemon_threads = True

    def __init__(self, path):
        super().__init__(str(path), Handler)
        self.agents = {'t1': agent()}
        self.calls, self.streams = [], []
        self.lock = threading.RLock()
        self.stopped = threading.Event()
        self.fail_prompt = False
        self.workspaces, self.tabs = {}, {}
        self.tab_seq = 0
        self.hosted_ready = True
        self.busy_starts = 0  # agent.start answers agent_pane_busy this many times, like a shell still loading
        self.thread = threading.Thread(target=self.serve_forever, kwargs={'poll_interval': 0.01}, daemon=True)
        self.thread.start()

    def emit(self, event='pane.agent_status_changed', id='t1', **fields):
        with self.lock:
            a = self.agents[id]
            a.update(fields)
            a['state_change_seq'] += 1
            data = {'pane_id': a['pane_id'], 'agent_status': a['agent_status']}
            for handler, subscriptions in list(self.streams):
                if any(s['type'] == event and s.get('pane_id', a['pane_id']) == a['pane_id'] for s in subscriptions):
                    try:
                        handler.send({'event': event, 'data': data})
                    except OSError:
                        self.streams.remove((handler, subscriptions))

    def close(self):
        self.stopped.set()
        with self.lock:
            for handler, _ in self.streams:
                try:
                    handler.request.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
        self.shutdown()
        self.server_close()
        self.thread.join(1)


class Handler(socketserver.StreamRequestHandler):
    def send(self, value):
        wire = (json.dumps(value, ensure_ascii=False) + '\n').encode()
        # Fragment JSON and UTF-8 so clients cannot assume recv() returns a whole frame.
        for offset in range(0, len(wire), 7):
            self.request.sendall(wire[offset:offset + 7])

    def handle(self):
        try:
            request = json.loads(self.rfile.readline())
            method, p = request['method'], request['params']
            host = self.server
            with host.lock:
                host.calls.append((method, deepcopy(p)))
                # Protocol 22 resolves agent targets by pane ID or assigned name, never terminal ID.
                a = next((a for a in host.agents.values() if p.get('target') in (a['pane_id'], a.get('name'))), None)
                error = None
                if method == 'events.subscribe':
                    subs = p['subscriptions']
                    assert all('pane_id' in s for s in subs if s['type'] == 'pane.agent_status_changed')
                    self.send({'id': request['id'], 'result': {'type': 'subscription_started'}})
                    host.streams.append((self, subs))
                    result = None
                elif method == 'agent.list':
                    result = {'type': 'agent_list', 'agents': list(host.agents.values())}
                elif method == 'workspace.create':
                    wid = 'ws' + str(len(host.workspaces) + 1)
                    host.workspaces[wid] = p
                    host.tab_seq += 1
                    tid = 'tab' + str(host.tab_seq)
                    host.tabs[tid] = p | {'workspace_id': wid}
                    result = {'workspace': {'workspace_id': wid}, 'tab': {'tab_id': tid}, 'root_pane': {'pane_id': wid + ':' + tid}}
                elif method == 'tab.rename':
                    host.tabs[p['tab_id']]['label'] = p['label']
                    result = {'type': 'tab_info'}
                elif method == 'tab.create' and p['workspace_id'] not in host.workspaces:
                    error = 'workspace_not_found'
                elif method == 'tab.create':
                    host.tab_seq += 1
                    tid = 'tab' + str(host.tab_seq)
                    host.tabs[tid] = p
                    result = {'tab': {'tab_id': tid}, 'root_pane': {'pane_id': p['workspace_id'] + ':' + tid}}
                elif method == 'agent.start' and host.busy_starts:
                    host.busy_starts -= 1
                    error = 'agent_pane_busy'
                elif method == 'agent.start':
                    tid = p['pane_id'].split(':')[-1]
                    tab = host.tabs[tid]
                    ident = 'hosted-' + tid
                    a = agent(ident, pane_id=p['pane_id'], workspace_id=tab['workspace_id'], tab_id=tid,
                              agent=p['kind'], name=p['name'], cwd=tab['cwd'], interactive_ready=host.hosted_ready,
                              agent_status='idle' if host.hosted_ready else 'blocked', completion_seq=0)
                    host.agents[ident] = a
                    result = {'agent': a, 'argv': [p['kind'], *p['args']]}
                elif method == 'tab.close':
                    gone = host.tabs.pop(p['tab_id'], None)
                    # Like herdr: closing a workspace's last tab closes the workspace.
                    if gone and not any(t['workspace_id'] == gone['workspace_id'] for t in host.tabs.values()):
                        host.workspaces.pop(gone['workspace_id'], None)
                    host.agents = {k: v for k, v in host.agents.items() if v['tab_id'] != p['tab_id']}
                    result = {'type': 'ok'}
                elif a is None:
                    error = 'agent_not_found'
                elif method == 'agent.get':
                    result = {'type': 'agent_info', 'agent': a}
                elif method == 'agent.read':
                    if p['source'] == 'recent_unwrapped' and a['agent_status'] == 'working':
                        # Like herdr with a full-screen agent: history scrolls back only while idle.
                        error = 'agent_not_idle'
                    elif p['source'] == 'visible':
                        result = {'type': 'pane_read', 'read': {'text': '屏幕上的画面\n'}}
                    else:
                        assert p['source'] == 'recent_unwrapped'
                        result = {'type': 'pane_read', 'read': {'text': '第一行\n处理完成 ✓\n'}}
                elif method == 'agent.prompt':
                    if a['agent_status'] == 'blocked':
                        error = 'agent_blocked'
                    elif host.fail_prompt:
                        return
                    else:
                        result = {'type': 'agent_prompted', 'agent': a}
                elif method == 'agent.send_keys':
                    result = {'type': 'ok'}
                else:
                    raise AssertionError(method)
                if method != 'events.subscribe':
                    self.send({'id': request['id'], 'error': {'code': error, 'message': 'Host error'}} if error
                              else {'id': request['id'], 'result': result})
            if method == 'events.subscribe':
                host.stopped.wait(10)
        except (BrokenPipeError, ConnectionResetError):
            pass


