"""_fire_trigger must not execute disabled triggers.

indigo.triggers.iter("self") returns disabled triggers too, and
indigo.trigger.execute() runs a trigger regardless of its enabled flag, so the
plugin has to check ``trigger.enabled`` itself.
"""

import types

import pytest


class DisabledTriggerExecuted(BaseException):
    """BaseException so no ``except Exception`` in the code can swallow it."""


class FakeTrigger:
    def __init__(self, trig_id, type_id="motionDetected", props=None, enabled=True):
        self.id = trig_id
        self.name = f"trigger {trig_id}"
        self.pluginTypeId = type_id
        self.pluginProps = dict(props or {})
        if enabled is not None:  # None = object with no `enabled` attribute at all
            self.enabled = enabled


def _install(fake, triggers):
    executed = []

    def execute(trigger):
        if getattr(trigger, "enabled", True) is False:
            raise DisabledTriggerExecuted(trigger.id)
        executed.append(trigger.id)

    fake.triggers = types.SimpleNamespace(iter=lambda _filter=None: list(triggers))
    fake.trigger = types.SimpleNamespace(execute=execute)
    return executed


def _device(dev_id=42):
    return types.SimpleNamespace(id=dev_id, name="Camera")


def test_disabled_matching_trigger_is_not_executed(env):
    plugin, fake = env
    executed = _install(fake, [FakeTrigger(1, enabled=False)])
    plugin._fire_trigger("motionDetected", _device())
    assert executed == []


def test_enabled_matching_trigger_executes_once(env):
    plugin, fake = env
    executed = _install(fake, [FakeTrigger(1, enabled=True)])
    plugin._fire_trigger("motionDetected", _device())
    assert executed == [1]


def test_mixed_only_enabled_executes(env):
    plugin, fake = env
    executed = _install(fake, [FakeTrigger(1, enabled=False), FakeTrigger(2, enabled=True)])
    plugin._fire_trigger("motionDetected", _device())
    assert executed == [2]


@pytest.mark.parametrize("props, expected", [
    ({"device": "any"}, True),
    ({"device": ""}, True),
    ({}, True),
    ({"device": "42"}, True),
    ({"deviceId": "42"}, True),
    ({"device": "43"}, False),
])
def test_device_filter_still_works_for_enabled(env, props, expected):
    plugin, fake = env
    executed = _install(fake, [FakeTrigger(1, props=props, enabled=True)])
    plugin._fire_trigger("motionDetected", _device(42))
    assert executed == ([1] if expected else [])


def test_trigger_without_enabled_attribute_still_fires(env):
    plugin, fake = env
    executed = _install(fake, [FakeTrigger(1, enabled=None)])
    plugin._fire_trigger("motionDetected", _device())
    assert executed == [1]


@pytest.mark.parametrize("enabled", [True, False])
def test_non_matching_type_not_executed(env, enabled):
    plugin, fake = env
    executed = _install(fake, [FakeTrigger(1, type_id="otherEvent", enabled=enabled)])
    plugin._fire_trigger("motionDetected", _device())
    assert executed == []
