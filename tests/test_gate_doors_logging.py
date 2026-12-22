"""Gate / garage-door use, Access door states and log levels (3.13.0-3.14.4).
Run: python3 -m pytest tests
"""

import logging
import threading
import time as real_time
import types

import pytest

import conftest  # noqa: F401  (installs the fake indigo before plugin import)
import plugin

DOOR = "2508117f-eacf-416e-b4ad-ed5266c033de"


class Dev:
    def __init__(self, props, dev_id=7):
        self.id, self.name, self.deviceTypeId, self.pluginProps = dev_id, "Gate", "accessDoor", props
        self.states = {"isLocked": True, "doorState": ""}

    def updateStatesOnServer(self, changes):
        for c in changes:
            self.states[c["key"]] = c["value"]
            if "uiValue" in c:
                self.states[c["key"] + ".ui"] = c["uiValue"]

    def updateStateOnServer(self, key, value, **kw):
        self.states[key] = value


class Logger:
    def __init__(self):
        self.lines = []

    def __getattr__(self, level):
        return lambda msg, *a, **k: self.lines.append((level, msg))

    def of(self, level):
        return [m for lv, m in self.lines if lv == level]


class Api:
    """Access door API: get_door returns the position as it was when the read
    started, optionally slowly (to provoke the stale-read race)."""

    def __init__(self):
        self.pos, self.pulses, self.slow = "close", [], threading.local()

    def get_door(self, door_id):
        pos = self.pos
        if getattr(self.slow, "on", False):
            real_time.sleep(0.3)
        return {"name": "Gate", "door_lock_relay_status": "lock", "door_position_status": pos}

    def unlock_door(self, door_id):
        self.pulses.append(self.pos)

    def set_door_lock_rule(self, door_id, rule):
        pass


@pytest.fixture
def gate(env, monkeypatch):
    p, fake = env
    clock = [1000.0]
    monkeypatch.setattr(plugin.time, "time", lambda: clock[0])
    p._debug = True
    p.logger = Logger()
    p._fire_trigger = lambda *a: None
    dev = fake.devices.add(Dev({"doorId": DOOR, "doorUse": "gate", "gateTravelSec": "20",
                                "gateReportObstructed": True}))
    api = Api()
    controller = {"access_api": api, "doors": {DOOR: dev.id}}
    p.controllers = {1: controller}

    g = types.SimpleNamespace(p=p, dev=dev, api=api, c=controller, clock=clock)
    g.upd = lambda: p._update_door_states(1, DOOR)
    g.cmd = lambda open_it: p._gate_command(dev, controller, 1, DOOR, open_it)

    def wait(sec):
        clock[0] += sec
        g.upd()
    g.wait = wait
    g.state = lambda: dev.states["doorState"]
    g.ui = lambda: dev.states.get("onOffState.ui")
    g.upd()
    return g


def test_closed_at_start(gate):
    assert (gate.state(), gate.dev.states["onOffState"], gate.ui()) == ("closed", False, "Closed")


def test_open_then_close(gate):
    gate.cmd(True)
    assert (gate.state(), gate.ui(), len(gate.api.pulses)) == ("opening", "Opening", 1)
    gate.api.pos = "open"
    gate.wait(5)
    assert gate.state() == "opening"            # sensor opens as soon as it moves
    gate.wait(16)
    assert (gate.state(), gate.ui()) == ("open", "Open")   # text changes, onOffState stays True
    gate.cmd(False)
    gate.wait(10)
    assert gate.state() == "closing"
    gate.api.pos = "close"
    gate.wait(5)
    assert (gate.state(), gate.dev.states["obstructed"]) == ("closed", False)
    assert not gate.p.logger.of("warning")


def test_stale_read_cannot_overwrite_newer(gate):
    gate.api.pos = "open"
    gate.wait(1)                                # opened locally: opening ...
    gate.wait(25)                               # ... then open after the travel time
    assert gate.state() == "open"

    def slow_poll():
        gate.api.slow.on = True
        gate.upd()
    t = threading.Thread(target=slow_poll)
    t.start()
    real_time.sleep(0.05)
    gate.api.pos = "close"                      # gate shuts while the poll is reading
    gate.upd()
    t.join()
    assert (gate.state(), gate.dev.states["obstructed"]) == ("closed", False)
    assert "move" not in gate.c["gates"][DOOR]


def test_debug_line_has_read_time_and_thread(gate):
    gate.cmd(True)
    assert any(" on " in m and "read " in m for m in gate.p.logger.of("debug"))


def test_no_pulse_mid_move_runs_after(gate):
    gate.cmd(True)
    gate.api.pos = "open"
    gate.wait(3)
    gate.cmd(False)                             # close while opening: wait
    assert len(gate.api.pulses) == 1 and gate.state() == "opening"
    gate.wait(18)
    assert len(gate.api.pulses) == 2 and gate.state() == "closing"


def test_changed_mind_back_cancels(gate):
    gate.cmd(True)
    gate.api.pos = "open"
    gate.wait(2)
    gate.cmd(False)
    gate.cmd(True)
    gate.wait(20)
    assert gate.state() == "open" and len(gate.api.pulses) == 1


def test_waiting_command_dropped_after_failed_move(gate):
    gate.cmd(True)
    gate.cmd(False)
    gate.wait(21)
    assert gate.state() == "stopped" and len(gate.api.pulses) == 1


def test_failed_move_obstruction_clears(gate):
    gate.cmd(True)
    gate.wait(21)
    assert (gate.state(), gate.dev.states["obstructed"], gate.ui()) == ("stopped", True, "Stopped")
    assert "didn't change at all" in gate.p.logger.of("warning")[-1]
    gate.wait(31)
    assert (gate.state(), gate.dev.states["obstructed"]) == ("closed", False)


def test_obstructed_off_by_default(gate):
    gate.dev.pluginProps["gateReportObstructed"] = False
    gate.cmd(True)
    gate.wait(21)
    assert (gate.state(), gate.dev.states["obstructed"]) == ("stopped", False)


def test_new_command_clears_obstruction(gate):
    gate.cmd(True)
    gate.wait(21)
    gate.cmd(True)
    assert (gate.state(), gate.dev.states["obstructed"]) == ("opening", False)


def test_quick_open_and_shut_reads_closed(gate):
    gate.api.pos = "open"
    gate.wait(1)
    assert gate.state() == "opening"            # opened locally
    gate.api.pos = "close"
    gate.wait(5)
    assert (gate.state(), gate.dev.states["obstructed"]) == ("closed", False)


def test_old_reversed_prop_ignored(gate):
    gate.dev.pluginProps["gateInvertDps"] = True
    gate.wait(5)
    assert gate.state() == "closed"


# ------------------------------------------------------------ Access door states
LOG_EVENT = {"event": "access.logs.add", "data": {"_source": {
    "actor": {"display_name": "Access Token"},
    "event": {"type": "access.door.unlock", "result": "ACCESS", "published": 1795816222000},
    "authentication": {"credential_provider": "REMOTE_THROUGH_UAH"},
    "target": [{"type": "UA-Hub-Door-Mini", "id": "cc35"}, {"type": "door", "id": DOOR}]}}}


def test_door_ws_info(gate):
    p, dev = gate.p, gate.dev
    p._on_access_ws(1, LOG_EVENT)
    assert dev.states["lastAccessUser"] == "Access Token"
    assert dev.states["lastAccessMethod"] == "Remote"
    assert dev.states["lastAccessTime"] == real_time.strftime(
        "%Y-%m-%d %H:%M:%S", real_time.localtime(1795816222))

    denied = {"event": "access.logs.add", "data": {"_source": dict(
        LOG_EVENT["data"]["_source"], actor={"display_name": "Stranger"},
        event={"type": "access.door.unlock", "result": "BLOCKED"})}}
    p._on_access_ws(1, denied)
    assert dev.states["lastAccessUser"] == "Access Token" and dev.states["lastDeniedUser"] == "Stranger"

    p._on_access_ws(1, {"event": "access.data.v2.device.update", "data": {
        "id": "cc35", "device_type": "UA-Hub-Door-Mini", "firmware": "v1.5.20.0", "online": True,
        "category": ["hub"], "location_id": DOOR,
        "location_states": [{"location_id": DOOR, "dps_connected": True,
                             "emergency": {"software": "none", "hardware": "none"}}]}})
    assert (dev.states["deviceType"], dev.states["firmwareVersion"]) == ("UA-Hub-Door-Mini", "v1.5.20.0")
    assert dev.states["hubOnline"] is True and dev.states["positionSensorConnected"] is True
    assert dev.states["emergency"] == "none"

    p._on_access_ws(1, {"event": "access.data.v2.device.update", "data": {
        "id": "6b00", "device_type": "UVC G6 Pro Entry", "firmware": "v5", "category": ["camera"],
        "location_id": DOOR}})
    assert dev.states["deviceType"] == "UA-Hub-Door-Mini"   # a camera on the door doesn't win


# ------------------------------------------------------------ log levels
class _Handler:
    def __init__(self):
        self.level = None

    def setLevel(self, level):
        self.level = level

    def setFormatter(self, f):
        pass


def test_file_debug_keeps_event_log_at_info(env):
    p, _ = env
    p.logger = logging.getLogger("unifi-test")
    p.indigo_log_handler, p.plugin_file_handler = _Handler(), _Handler()
    p.controllers = {}
    p._setup_logging({"showDebugLevel": "20", "showDebugFileLevel": "10"})
    assert p._debug is True
    assert p.indigo_log_handler.level == logging.INFO
    assert p.plugin_file_handler.level == logging.DEBUG
    assert "debug" not in vars(p)               # Indigo's own debug property never set


def test_legacy_show_debug_info(env):
    p, _ = env
    assert p._log_levels({"showDebugInfo": True}) == (logging.DEBUG, logging.INFO)
    assert p._log_levels({}) == (logging.INFO, logging.INFO)
