"""Fixtures for Kevo Plus tests."""

from __future__ import annotations

from collections.abc import Generator
from contextlib import ExitStack
from typing import Any
from unittest.mock import AsyncMock, patch

from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.kevo_plus.api import KevoApi, KevoLock
from custom_components.kevo_plus.const import CONF_DEVICE_ID, CONF_LOCKS, DOMAIN

USER_ID = "user-123"
DEVICE_ID = "8f14e45f-ceea-467f-a0f6-6f1d3c4b5a69"
FRONT = "lock-front"
BACK = "lock-back"


def make_locks() -> list[KevoLock]:
    """Return two fresh locks."""
    return [
        KevoLock(FRONT, "Front Door", "1.2", "Kwikset", 90, True, False),
        KevoLock(BACK, "Back Door", "1.2", "Kwikset", 80, False, False),
    ]


@pytest.fixture
def mock_config_entry() -> MockConfigEntry:
    """Return a 2.x config entry."""
    return MockConfigEntry(
        domain=DOMAIN,
        title="me@example.com",
        unique_id=USER_ID,
        version=1,
        minor_version=2,
        data={
            CONF_USERNAME: "me@example.com",
            CONF_PASSWORD: "secret",
            CONF_DEVICE_ID: DEVICE_ID,
            CONF_LOCKS: [FRONT, BACK],
        },
        options={CONF_LOCKS: [FRONT, BACK]},
    )


class ApiMocks:
    """Handles to the patched KevoApi methods."""

    def __init__(self) -> None:
        """Set up default behaviour: login works, two locks, socket connects."""
        self.locks = make_locks()
        self.instances: list[KevoApi] = []

        async def login(api: KevoApi, username: str, password: str) -> None:
            self.instances.append(api)
            api._user_id = USER_ID

        async def get_locks(api: KevoApi) -> list[KevoLock]:
            api._locks = {lock.lock_id: lock for lock in self.locks}
            return self.locks

        async def run_websocket(api: KevoApi, on_auth_failed: Any = None) -> None:
            api._set_connected(True)

        self.side_effects = {
            "login": login,
            "get_locks": get_locks,
            "run_websocket": run_websocket,
            "lock": None,
            "unlock": None,
        }
        self.login: AsyncMock
        self.get_locks: AsyncMock
        self.run_websocket: AsyncMock
        self.lock: AsyncMock
        self.unlock: AsyncMock

    @property
    def api(self) -> KevoApi:
        """Return the most recently created client."""
        return self.instances[-1]


@pytest.fixture
def mock_api() -> Generator[ApiMocks]:
    """Patch the network-facing KevoApi methods."""
    mocks = ApiMocks()
    with ExitStack() as stack:
        for name, effect in mocks.side_effects.items():
            mock = stack.enter_context(
                patch.object(KevoApi, name, autospec=True, side_effect=effect)
            )
            setattr(mocks, name, mock)
        yield mocks
