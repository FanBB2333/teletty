import socket
import threading

import pytest

from teletty import Feed, Fleet, Herdr, HerdrBackend, HerdrError, JsonStore, Messages, Terminal
from teletty.backends import BackendError
from teletty.herdr import EVENTS, _result

from .conftest import eventually
from .fake_herdr import FakeHerdr, agent


@pytest.fixture
def host(short_dir):
    server = FakeHerdr(short_dir / "fixture.sock")
    try:
        yield server
    finally:
        server.close()


def test_client_reads_framing_fallback_and_errors(host):
    client = Herdr(host.server_address, timeout=.8)
    assert client.agents()[0]["title"] == "检查测试"
    pane = "w1:t1"
    assert client.get(pane)["pane_id"] == pane
    assert client.read(pane, 35, True) == "屏幕上的画面\n"
    assert host.calls[-2:] == [
        ("agent.read", {"target": pane, "source": "recent_unwrapped", "lines": 35, "format": "ansi"}),
        ("agent.read", {"target": pane, "source": "visible", "format": "ansi"})]
    host.emit(agent_status="idle")
    assert "处理完成" in client.read(pane)
    client.keys(pane, ["esc"])
    assert host.calls[-1] == ("agent.send_keys", {"target": pane, "keys": ["esc"]})
    host.emit(agent_status="blocked")
    with pytest.raises(HerdrError) as blocked:
        client.prompt(pane, "message")
    assert blocked.value.code == "agent_blocked" and "dialog" in str(blocked.value)
    with pytest.raises(HerdrError) as gone:
        client.get("not-a-pane")
    assert gone.value.code == "agent_not_found"
    host.fail_prompt = True
    host.emit(agent_status="idle")
    with pytest.raises(HerdrError) as lost:
        client.prompt(pane, "once")
    assert lost.value.code == "herdr_disconnected"
    assert [p["text"] for m, p in host.calls if m == "agent.prompt"].count("once") == 1


def test_feed_follows_reconnects_and_closes(host):
    events = []
    feed = Feed(Herdr(host.server_address), events.append)
    try:
        eventually(lambda: feed.live)
        assert events[0]["event"] == "connected"
        host.agents["t2"] = agent("t2")
        host.emit("pane.agent_detected", "t2")
        eventually(lambda: any(e["event"] == "pane.agent_detected" for e in events))
        feed.follow({"w1:t2"})
        expected = [{"type": e} for e in EVENTS] + [{"type": "pane.agent_status_changed", "pane_id": "w1:t2"}]
        eventually(lambda: any(subs == expected for _, subs in host.streams))
        host.emit(id="t2", agent_status="blocked")
        eventually(lambda: {"event": "pane.agent_status_changed", "data": {"pane_id": "w1:t2", "agent_status": "blocked"}} in events)
        with host.lock:
            host.streams[-1][0].request.shutdown(socket.SHUT_RDWR)
        eventually(lambda: sum(m == "events.subscribe" for m, _ in host.calls) >= 3)
        eventually(lambda: feed.live and any(e["event"] == "disconnected" for e in events))
    finally:
        feed.close()
    assert not feed.live and not feed._thread.is_alive()


def test_herdr_backend_workspace_identity_and_reconnect(host, short_dir):
    client = Herdr(host.server_address)
    backend = HerdrBackend(client)
    spec = {"session": "group", "workspace": "Project", "name": "First", "argv": ["fixture", "arg"],
            "kind": "test-kind", "cwd": str(short_dir), "env": {"SAMPLE": "1"}}
    host.busy_starts = 1
    first = backend.open(spec)
    assert set(first) == {"workspace", "tab", "pane", "session", "terminal"}
    assert host.calls[0] == ("workspace.create", {"cwd": str(short_dir), "env": {"SAMPLE": "1"}, "focus": False,
                                                  "label": "Project"})
    assert host.calls[1] == ("tab.rename", {"tab_id": first["tab"], "label": "First"})
    start = {"name": "First", "kind": "test-kind", "pane_id": first["pane"], "args": ["arg"], "timeout_ms": 4000}
    assert host.calls[2:4] == [("agent.start", start)] * 2
    store = JsonStore(short_dir / "db")
    store.put({"id": "first", "backend": "herdr", "handle": first, "argv": spec["argv"], "cwd": spec["cwd"],
               "created": "2026-01-01T00:00:00Z", "name": "First"})
    resumed = HerdrBackend(client)
    fleet = Fleet(store, {"herdr": resumed})
    assert not fleet.get("first")["typing"]
    assert resumed.workspaces["group"] == first["workspace"]
    second = resumed.open(spec | {"name": "Second"})
    owned = second
    try:
        h = Terminal(resumed, second)
        assert second["workspace"] == first["workspace"] and len(host.workspaces) == 1
        assert ("tab.create", {"workspace_id": first["workspace"], "label": "Second", "focus": False,
                               "env": spec["env"], "cwd": spec["cwd"]}) in host.calls
        assert h.attach() == f"herdr · {second['workspace']} / {second['tab']}"
        assert "处理完成" in h.screen(history=True, styled=True)["text"]
        assert h.preview()["text"] == "屏幕上的画面\n"
        assert host.calls[-1] == ("agent.read", {"target": second["pane"], "source": "visible"})
        host.emit(id=second["terminal"], agent_status="done", completion_seq=4, interactive_ready=True)
        assert h.state() == {"status": "done", "seq": 4, "since": None, "session": None,
                             "ready": True, "terminal": second["terminal"]}
        h.submit("hello")
        h.keys(["1", "enter"])
        assert ("agent.prompt", {"target": second["pane"], "text": "hello"}) in host.calls
        assert host.calls[-1] == ("agent.send_keys", {"target": second["pane"], "keys": ["1", "enter"]})
        with pytest.raises(BackendError) as typing:
            h.type("literal")
        assert typing.value.code == "typing_unsupported"
        host.emit(id=second["terminal"], terminal_id="another-session")
        owned = second | {"terminal": "another-session"}
        assert not h.alive()
        for operation in (h.screen, lambda: h.screen(history=True), h.preview, h.prompt,
                          lambda: h.submit("stale"), lambda: h.keys(["enter"]), lambda: h.type("x")):
            start = len(host.calls)
            with pytest.raises(BackendError) as error:
                operation()
            assert error.value.code == "terminal_exited"
            assert host.calls[start:] == [("agent.get", {"target": second["pane"]})]
        start = len(host.calls)
        h.close()
        assert host.calls[start:] == [("agent.get", {"target": second["pane"]})]
        assert second["tab"] in host.tabs and client.get(second["pane"])["terminal_id"] == "another-session"
    finally:
        resumed.close(owned)
        fleet.close("first")
    assert not host.tabs and not host.workspaces
    # Closing the last tab discards the host workspace. The next open recovers its stale grouping.
    third = resumed.open(spec)
    resumed.close(third)
    assert not host.tabs


def test_error_codes_and_custom_messages(short_dir):
    for enabled, expected in ((False, "herdr_disabled"), (True, "herdr_unavailable")):
        client = Herdr(short_dir / "missing", enabled, .2, messages=Messages({expected: "Offline."}))
        with pytest.raises(HerdrError) as exc:
            client.agents()
        assert (exc.value.code, str(exc.value)) == (expected, "Offline.")
    for data in ({"id": "wrong"}, {"id": "a", "result": []}, {"id": "a", "error": "bad"}):
        with pytest.raises(HerdrError) as exc:
            _result(data, "a")
        assert exc.value.code == "herdr_invalid"
    with pytest.raises(HerdrError) as exc:
        _result({"id": "a", "error": {"code": "vendor_error", "message": "host text"}}, "a",
                Messages({"vendor_error": "Fixture error."}))
    assert (exc.value.code, str(exc.value)) == ("vendor_error", "Fixture error.")


@pytest.mark.parametrize("restart", [False, True])
def test_feed_backoff_caps_at_thirty_seconds(short_dir, restart):
    waits = []

    class Halt:
        def is_set(self):
            return len(waits) >= 7

        def wait(self, seconds):
            waits.append(seconds)
            return self.is_set()

    feed = Feed.__new__(Feed)
    feed.client = Herdr(short_dir / "missing")
    feed.callback = lambda _: pytest.fail("A missing socket has no events")
    feed._halt, feed._lock = Halt(), threading.Lock()
    feed._panes, feed._stream, feed._live, feed._restart = set(), None, False, restart
    feed._run()
    assert waits == [1, 2, 4, 8, 16, 30, 30] and not feed.live


@pytest.mark.parametrize("code,display", [(None, "unknown"), ("tmux_failed", "tmux_failed")])
def test_unknown_host_codes_use_host_text(code, display):
    messages = Messages({"herdr_failed": "host: {host_code}", "herdr_unknown_code": "unknown",
                         "tmux_failed": "tmux: {error}"})
    with pytest.raises(HerdrError) as exc:
        _result({"id": "a", "error": {"code": code}}, "a", messages)
    assert str(exc.value) == "host: " + display
    assert exc.value.code == (code or "herdr_failed")
