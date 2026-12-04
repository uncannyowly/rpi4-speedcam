from datetime import UTC, datetime

import pytest

from speedcam.sun import daypart, sun_elevation

CHI = (41.8781, -87.6298)  # Chicago: a well-known place with published sunrise times


def test_solstice_noon_elevation():
	assert sun_elevation(datetime(2026, 6, 21, 17, 52, tzinfo=UTC), *CHI) == pytest.approx(71.5, abs=0.7)


@pytest.mark.parametrize("utc,part", [
	(datetime(2026, 6, 21, 17, 0, tzinfo=UTC), "day"),
	(datetime(2026, 6, 21, 7, 0, tzinfo=UTC), "night"),
	(datetime(2026, 6, 21, 10, 0, tzinfo=UTC), "dawn"),  # 5:00 AM CDT, sunrise 5:16
	(datetime(2026, 6, 22, 1, 45, tzinfo=UTC), "dusk"),  # 8:45 PM CDT, sunset 8:29
])
def test_daypart(utc, part):
	assert daypart(utc, *CHI) == part


def test_naive_time_is_local():
	naive = datetime(2026, 6, 21, 12, 0)
	assert daypart(naive, *CHI) == daypart(naive.astimezone(), *CHI)
