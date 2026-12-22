"""Tests for the "Create in folder" behaviour. Run: python3 -m pytest"""

from conftest import FakeDevice, FakeFolder, FakeFolders

CTRL = 101
PROPS = {"controllerId": str(CTRL), "cameraId": "cam-1"}


def _add_controller(fake, saved_folder=None):
    props = {} if saved_folder is None else {"createFolderId": saved_folder}
    fake.devices.add(FakeDevice(CTRL, props=props))


def _folders(fake, *pairs):
    fake.devices.folders = FakeFolders([FakeFolder(i, n) for i, n in pairs])


def test_chosen_folder_id_reaches_device_create(env):
    p, fake = env
    _folders(fake, (7, "Cameras"))
    _add_controller(fake)
    folder = p._folder_for({"createFolderId": "7"}, CTRL)
    p._create_or_skip("Patio", "protectCamera", dict(PROPS), folder=folder)
    assert fake.created[0]["folder"] == 7


def test_top_level_passes_no_folder_kwarg_exactly_as_before(env):
    p, fake = env
    _folders(fake, (7, "Cameras"))
    _add_controller(fake)
    for raw in ("0", "", None, 0):
        assert p._folder_for({"createFolderId": raw}, CTRL) == 0
    p._create_or_skip("Patio", "protectCamera", dict(PROPS), folder=0)
    assert "folder" not in fake.created[0]
    assert p.logger.warnings == []


def test_controller_without_the_prop_is_top_level_silently(env):
    p, fake = env
    _add_controller(fake)  # an existing install: prop never saved
    assert p._folder_for(None, CTRL) == 0
    assert p._folder_for({}, CTRL) == 0  # action props: no dialog key
    assert p.logger.warnings == []


def test_missing_folder_falls_back_to_top_level_and_warns_once(env):
    p, fake = env
    _folders(fake)  # folder 9 does not exist
    _add_controller(fake, saved_folder="9")
    assert p._folder_for(None, CTRL) == 0
    assert p._folder_for(None, CTRL) == 0
    assert len(p.logger.warnings) == 1
    assert "no longer exists" in p.logger.warnings[0]


def test_failed_lookup_is_not_reported_as_deleted_and_not_remembered(env):
    p, fake = env
    _folders(fake, (9, "Cameras"))
    fake.devices.folders.raises = RuntimeError("server busy")
    assert p._folder_for({"createFolderId": "9"}, CTRL) == 0
    assert "Could not look up" in p.logger.warnings[0]
    assert "no longer exists" not in p.logger.warnings[0]
    assert p._warned_missing_folders == set()
    # next time the lookup works, the folder is used (nothing was cached as gone)
    fake.devices.folders.raises = None
    assert p._folder_for({"createFolderId": "9"}, CTRL) == 9


def test_unreadable_controller_is_a_warning_not_a_crash(env):
    p, fake = env  # controller 101 not registered -> KeyError on lookup
    assert p._folder_for(None, CTRL) == 0
    assert "Could not read the folder setting" in p.logger.warnings[0]


def test_garbage_folder_value_falls_back_with_warning(env):
    p, fake = env
    assert p._folder_for({"createFolderId": "abc"}, CTRL) == 0
    assert len(p.logger.warnings) == 1


def test_button_callback_uses_unsaved_dialog_value_not_saved_prop(env):
    p, fake = env
    _folders(fake, (7, "Cameras"), (8, "Network"))
    _add_controller(fake, saved_folder="8")  # saved prop says 8
    api = type("Api", (), {"get_devices": lambda self: [{"mac": "AA:BB", "name": "Switch"}]})()
    p.controllers[CTRL] = {"network_api": api}
    dialog = {"createFolderId": "7", "createResult": ""}  # dialog says 7 (unsaved)
    p.createNetworkDevices(dialog, "unifiController", CTRL)
    assert fake.created[0]["folder"] == 7
    assert dialog["createResult"] == "1 network device(s) created, 0 skipped (already exist or see log), in folder Cameras"


def test_action_path_uses_saved_prop(env):
    p, fake = env
    _folders(fake, (8, "Network"))
    _add_controller(fake, saved_folder="8")
    api = type("Api", (), {"get_devices": lambda self: [{"mac": "AA:BB", "name": "Switch"}]})()
    p.controllers[CTRL] = {"network_api": api}
    action_props = {"controllerId": str(CTRL)}  # no dialog keys
    p.createNetworkDevices(action_props, "networkDevice", CTRL)
    assert fake.created[0]["folder"] == 8
    assert "createResult" not in action_props  # actions get no result field written


def test_auto_created_client_follows_saved_folder(env):
    p, fake = env
    _folders(fake, (8, "Clients"))
    _add_controller(fake, saved_folder="8")
    p.controllers[CTRL] = {}
    p._create_client_device(CTRL, {"mac": "AA:BB:CC:DD:EE:FF", "name": "Phone"})
    assert fake.created[0]["folder"] == 8


def test_not_connected_shows_error_in_dialog_not_a_zero_result(env):
    p, fake = env
    _add_controller(fake)
    p.controllers[CTRL] = {}  # no network_api
    dialog = {"createFolderId": "0", "createResult": ""}
    p.createNetworkDevices(dialog, "unifiController", CTRL)
    assert dialog["createResult"].startswith("Cannot create network devices")
    assert fake.created == []


def test_folder_menu_is_sorted_case_insensitively_top_level_first(env):
    p, fake = env
    _folders(fake, (1, "zeta"), (2, "Alpha"), (3, "beta"))
    assert [n for _, n in p.getDeviceFolderList()] == ["(top level)", "Alpha", "beta", "zeta"]
