"""Pure-Python tests for the DP map helpers (no Home Assistant needed)."""
from custom_components.nuwave import dp_map as dp


def test_speed_roundtrip():
    for s in dp.FAN_SPEEDS:
        assert dp.percentage_to_speed(dp.speed_to_percentage(s)) == s


def test_percentage_bounds():
    assert dp.percentage_to_speed(1) == dp.FAN_SPEEDS[0]
    assert dp.percentage_to_speed(100) == dp.FAN_SPEEDS[-1]


def test_unknown_speed():
    assert dp.speed_to_percentage("warp") is None
    assert dp.speed_to_percentage(None) is None


def test_dp_ids_unique():
    ids = [s.dp for s in dp.SENSORS + dp.SWITCHES + dp.BUTTONS + dp.SELECTS]
    ids += [dp.DP_POWER, dp.DP_MODE, dp.DP_FAN_SPEED]
    assert len(ids) == len(set(ids))
