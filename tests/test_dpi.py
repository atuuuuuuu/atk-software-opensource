import pytest

from atk.dpi import SENSORS, DpiError

ULTRA = SENSORS["PAW3950Ultra"]


def test_ultra_matches_bytes_read_from_real_mouse():
    assert ULTRA.encode(400).hex() == "27270007"
    assert ULTRA.encode(800).hex() == "4f4f00b7"
    assert ULTRA.encode(1000).hex() == "6363008f"
    assert ULTRA.encode(1600).hex() == "9f9f0017"
    assert ULTRA.encode(3200).hex() == "3f3f4493"  # uses the high index bits
    assert ULTRA.decode(bytes.fromhex("3f3f4493")) == (3200, 3200)


@pytest.mark.parametrize("name", [n for n, s in SENSORS.items() if s.family])
def test_every_storable_value_round_trips(name):
    s = SENSORS[name]
    seen = set()
    for want in range(s.min_dpi, s.max_dpi + 1, 10):
        d = s.snap(want)
        seen.add(d)
    for d in seen:
        assert s.decode(s.encode(d)) == (d, d), (name, d)
        assert s.min_dpi <= d <= s.max_dpi


@pytest.mark.parametrize("name", [n for n, s in SENSORS.items() if s.family])
def test_index_fits_ten_bits(name):
    s = SENSORS[name]
    stage = s.encode(s.max_dpi)
    index = (stage[2] >> 2 & 3) << 8 | stage[0]
    assert index <= 0x3FF


def test_split_xy():
    assert ULTRA.decode(ULTRA.encode(12000, 800)) == (12000, 800)


def test_ultra_ranges():
    assert ULTRA.snap(10020) == 10050  # high range starts at 10050
    assert ULTRA.snap(31234) == 31200
    assert ULTRA.snap(99999) == 42000
    assert ULTRA.snap(1) == 10


def test_rejects_unstorable_and_out_of_range():
    with pytest.raises(DpiError, match="nearest is 1250"):
        SENSORS["PAW3395"].encode(1234)
    with pytest.raises(DpiError, match="outside"):
        ULTRA.encode(50000)
    with pytest.raises(DpiError, match="not supported"):
        SENSORS["PAW3955MASTER"].encode(800)


def test_bad_check_byte():
    with pytest.raises(DpiError, match="check byte"):
        ULTRA.decode(bytes.fromhex("27270008"))


def test_shared_vectors():
    from atk.spec import SPEC
    for name, dpi, hexbytes in SPEC["dpi_vectors"]:
        assert SENSORS[name].encode(dpi).hex() == hexbytes, (name, dpi)
