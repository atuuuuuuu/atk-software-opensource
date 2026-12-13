import json

import pytest

from atk import protocol as p
from atk.mouse import Asleep, Mouse, MouseError
from fake import FakeDongle


@pytest.fixture
def dongle():
    return FakeDongle()


@pytest.fixture
def mouse(dongle, tmp_path):
    return Mouse(dongle, backup_dir=tmp_path)


def test_packet_matches_hub_capture():
    assert p.build(p.Cmd.GET_EEPROM, 0x0060, length=8).hex() == "080000600800000000000000000000dd"


def test_reply_checksum_verified():
    raw = bytes.fromhex("1000000003022a2900000000000000e5")
    assert p.parse(raw).data[:2] == b"\x02\x2a"
    with pytest.raises(p.ProtocolError):
        p.parse(raw[:-1] + b"\x00")


def test_info_and_settings(mouse):
    info = mouse.info()
    assert (info.model, info.sensor, info.tested, info.writable) == ("ATK F1 Ultimate", "PAW3950Ultra", True, True)
    s = mouse.settings()
    assert s.polling_rate == 1000
    assert s.stages == [(400, 400), (800, 800), (1000, 1000), (1600, 1600)]
    assert s.active_stage == 2
    assert s.colors == ["#ff0000", "#00ff00", "#0000ff", "#ff00ff"]
    assert mouse.battery() == 100


def test_apply_writes_and_verifies(mouse, dongle):
    s = mouse.apply(polling_rate=8000, stages=[400, (1600, 800), 3200], active_stage=0)
    assert s.polling_rate == 8000
    assert s.stages == [(400, 400), (1600, 800), (3200, 3200)]
    assert s.active_stage == 0
    assert s.colors == ["#ff0000", "#00ff00", "#0000ff"]


def test_only_changed_chunks_are_written(mouse, dongle):
    mouse.apply(active_stage=1)
    writes = dongle.writes()
    assert len(writes) == 1 and writes[0][2:4] == b"\x00\x00"


def test_noop_writes_nothing(mouse, dongle):
    mouse.apply()
    assert dongle.writes() == []


def test_never_writes_outside_whitelist(mouse, dongle):
    mouse.apply(polling_rate=125, stages=[100 * i for i in range(1, 9)], colors=["#123456"] * 8)
    for w in dongle.writes():
        assert p.is_writable(w[2] << 8 | w[3], w[4])
    with pytest.raises(p.ProtocolError):
        p.build(p.Cmd.SET_EEPROM, 0x60, b"\x01\x54")  # button mapping is not whitelisted
    with pytest.raises(p.ProtocolError):
        p.build(0x09)  # factory reset is not an allowed command


@pytest.mark.parametrize("kwargs, msg", [
    ({"polling_rate": 3000}, "Polling rate"),
    ({"stages": []}, "1 to 8"),
    ({"stages": [400] * 9}, "1 to 8"),
    ({"stages": [1234]}, "nearest"),
    ({"stages": [50000]}, "outside"),
    ({"active_stage": 4}, "Active stage"),
    ({"active_stage": -1}, "Active stage"),
    ({"colors": ["red"]}, "#rrggbb"),
])
def test_invalid_input_writes_nothing(mouse, dongle, kwargs, msg):
    with pytest.raises(MouseError, match=msg):
        mouse.apply(**kwargs)
    assert dongle.writes() == []


def test_fewer_stages_moves_active_stage(mouse):
    assert mouse.apply(stages=[400, 800]).active_stage == 1


def test_backup_written_before_first_change(mouse, tmp_path, dongle):
    before = bytes(dongle.eeprom)
    mouse.apply(polling_rate=2000)
    files = list(tmp_path.glob("*.json"))
    assert len(files) == 1
    backup = json.loads(files[0].read_text())
    assert bytes.fromhex(backup["eeprom"]["0x0000"]) == before[:6]
    mouse.restore(backup)
    assert bytes(dongle.eeprom) == before


def test_restore_rejects_other_model_and_damage(mouse, dongle):
    b = mouse.backup()
    with pytest.raises(MouseError, match="not ATK F1 Ultimate"):
        mouse.restore({**b, "mid": 43, "model": "ATK X1 Ultra"})
    bad = json.loads(json.dumps(b))
    bad["eeprom"]["0x0000"] = "01550451025300550055"[:12]  # broken check byte
    with pytest.raises(MouseError):
        mouse.restore(bad)
    with pytest.raises(MouseError):
        mouse.restore({"format": 1, "cid": 2, "mid": 42, "eeprom": {"0x0000": "zz"}})
    assert dongle.writes() == []


def test_untested_model_is_read_only(tmp_path):
    d = FakeDongle(mid=36)  # ATK F1 PRO, PAW3950
    m = Mouse(d, backup_dir=tmp_path)
    assert m.info().writable is False
    with pytest.raises(MouseError, match="read-only"):
        m.apply(polling_rate=2000)
    assert d.writes() == []
    assert Mouse(FakeDongle(mid=36), backup_dir=tmp_path, allow_untested=True).info().writable


def test_unknown_model_is_read_only(tmp_path):
    m = Mouse(FakeDongle(cid=9, mid=9), backup_dir=tmp_path)
    assert m.info().model.startswith("Unknown mouse")
    with pytest.raises(MouseError, match="read-only"):
        m.apply(polling_rate=2000)


def test_asleep(tmp_path):
    m = Mouse(FakeDongle(awake=False), backup_dir=tmp_path)
    assert m.is_awake() is False
    with pytest.raises(Asleep):
        m.settings()


def test_stale_replies_are_ignored(mouse, dongle):
    dongle._reply(p.Cmd.GET_EEPROM, 0x0C, 4, b"\x00\x00\x00\x55")  # leftover from earlier
    assert mouse.settings().stages[0] == (400, 400)


def test_restore_respects_read_only(tmp_path):
    d = FakeDongle(mid=36)
    m = Mouse(d, backup_dir=tmp_path)
    with pytest.raises(MouseError, match="read-only"):
        m.restore(m.backup())
    assert d.writes() == []


def test_repaired_mouse_is_detected(mouse, dongle):
    mouse.info()
    dongle.mid = 36  # a different, untested model was paired
    with pytest.raises(MouseError, match="ATK F1 PRO"):
        mouse.apply(polling_rate=2000)
    assert dongle.writes() == []


def test_float_stage_is_mouse_error(mouse):
    with pytest.raises(MouseError):
        mouse.apply(stages=[800.0])


def test_hid_read_never_blocks_forever(monkeypatch):
    import sys
    import types

    calls = []

    class Dev:
        def open_path(self, path): pass
        def read(self, n, timeout): calls.append(timeout); return []
        def close(self): pass

    monkeypatch.setitem(sys.modules, "hid", types.SimpleNamespace(device=Dev))
    from atk.mouse import HidTransport
    t = HidTransport(b"path")
    assert t.read(0) is None
    assert calls == [1]  # hidapi blocks forever on 0


def test_extras_read_real_values(mouse):
    assert mouse.extras() == {"lift_off": 8, "debounce": 4, "motion_sync": 1, "angle_snapping": 1,
                              "ripple_control": 1, "corded_mode": 0}


def test_extras_write_and_validate(mouse, dongle):
    mouse.apply(extras={"debounce": 8, "motion_sync": 0, "lift_off": 2})
    assert mouse.extras()["debounce"] == 8 and mouse.extras()["motion_sync"] == 0
    for bad in ({"debounce": 3}, {"motion_sync": 2}, {"lift_off": 3}, {"nope": 1}):  # 0.7 mm is PAW3950 only
        with pytest.raises(MouseError):
            mouse.apply(extras=bad)
