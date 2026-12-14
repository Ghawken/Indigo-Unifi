"""Saving the dialog must not restart the controller. Run: python3 -m pytest"""

import pytest

from conftest import FakeDevice


def _dev(props, type_id="unifiController"):
    return FakeDevice(1, props=props, type_id=type_id)


def test_only_result_and_folder_changed_does_not_restart(env):
    p, _ = env
    a = _dev({"address": "h", "createFolderId": "0", "createResult": "Created 2"})
    b = _dev({"address": "h", "createFolderId": "7", "createResult": ""})
    assert p.didDeviceCommPropertyChange(a, b) is False


def test_missing_ignored_keys_on_one_side_do_not_count(env):
    p, _ = env
    a = _dev({"address": "h"})
    b = _dev({"address": "h", "createFolderId": "7", "createResult": "x"})
    assert p.didDeviceCommPropertyChange(a, b) is False
    assert p.didDeviceCommPropertyChange(b, a) is False


def test_address_change_restarts(env):
    p, _ = env
    a = _dev({"address": "h", "createResult": "x"})
    b = _dev({"address": "other", "createResult": ""})
    assert p.didDeviceCommPropertyChange(a, b) is True


def test_other_device_types_defer_to_base(env):
    p, _ = env
    a = _dev({"createResult": "x"}, type_id="protectCamera")
    b = _dev({"createResult": ""}, type_id="protectCamera")
    assert p.didDeviceCommPropertyChange(a, b) == "BASE"


def test_validate_blanks_create_result_for_controller(env):
    p, _ = env
    vd = {"address": "h", "createResult": "Created 2"}
    ok, out = p.validateDeviceConfigUi(vd, "unifiController", 1)
    assert ok is True and out["createResult"] == ""


def test_validate_leaves_other_types_alone(env):
    p, _ = env
    vd = {"createResult": "keep"}
    ok, out = p.validateDeviceConfigUi(vd, "protectCamera", 1)
    assert ok is True and out["createResult"] == "keep"
