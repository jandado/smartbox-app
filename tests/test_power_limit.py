"""Box power-limit validation: 0 is unlimited, otherwise the vendor minimum."""

from __future__ import annotations

from typing import cast

import pytest
from smartbox.session import SmartboxSession

from smartbox_app.writes import WriteError, write_device


class FakeWrites:
    def __init__(self) -> None:
        self.limits: list[int] = []

    async def set_power_limit(self, dev_id: str, limit: int) -> None:
        self.limits.append(limit)


class FakeSession:
    def __init__(self) -> None:
        self.writes = FakeWrites()


async def test_power_limit_accepts_unlimited_and_the_minimum() -> None:
    session = FakeSession()
    await write_device(cast("SmartboxSession", session), "d1", "set_power_limit", 0)
    await write_device(cast("SmartboxSession", session), "d1", "set_power_limit", 1000)
    assert session.writes.limits == [0, 1000]


@pytest.mark.parametrize("value", [1, 100, 999, 900, 60_001])
async def test_power_limit_rejects_out_of_range_values(value: int) -> None:
    session = FakeSession()
    with pytest.raises(WriteError, match="0 \\(no limit\\) or 1000"):
        await write_device(
            cast("SmartboxSession", session), "d1", "set_power_limit", value
        )
    assert session.writes.limits == []
