"""Tests for the Kevo cloud client (no network)."""

from __future__ import annotations

import asyncio
import base64
from collections import deque
import json
import logging
import time
from typing import Any, Self
from unittest.mock import MagicMock, patch
import uuid

import aiohttp
import pytest
from yarl import URL

from custom_components.kevo_plus import api as kevo
from custom_components.kevo_plus.api import (
    KevoApi,
    KevoAuthError,
    KevoConnectionError,
    KevoLock,
    KevoPermissionError,
)

DEVICE = uuid.UUID("8f14e45f-ceea-467f-a0f6-6f1d3c4b5a69")


def jwt(sub: str = "user-1") -> str:
    """Build an unsigned JWT with a subject."""
    payload = base64.urlsafe_b64encode(json.dumps({"sub": sub}).encode()).decode()
    return f"e30.{payload.rstrip('=')}.sig"


TOKENS = {
    "access_token": "access",
    "refresh_token": "refresh",
    "expires_in": 3600,
    "id_token": jwt(),
}
LOGIN_PAGE = (
    '<input name="__RequestVerificationToken" type="hidden" value="rvt" />\n'
    '<input type="hidden" name="SerializedClient" value="a&amp;b" />'
)


class FakeResponse:
    """Minimal aiohttp response stand-in."""

    def __init__(
        self, status: int = 200, body: Any = "", headers: dict[str, str] | None = None
    ) -> None:
        """Store the scripted reply."""
        self.status = status
        self.headers = headers or {}
        self._body = body if isinstance(body, str) else json.dumps(body)

    async def text(self) -> str:
        """Return the body."""
        return self._body

    async def __aenter__(self) -> Self:
        """Enter the context."""
        return self

    async def __aexit__(self, *args: object) -> None:
        """Exit the context."""


class FakeSession:
    """Replays scripted responses and records requests."""

    def __init__(self, *responses: FakeResponse | Exception) -> None:
        """Queue responses in order."""
        self.responses: deque[FakeResponse | Exception] = deque(responses)
        self.requests: list[tuple[str, str, dict[str, Any]]] = []

    def request(self, method: str, url: str, **kwargs: Any) -> FakeResponse:
        """Return the next scripted response."""
        self.requests.append((method, url, kwargs))
        item = self.responses.popleft()
        if isinstance(item, Exception):
            raise item
        return item


def nonce() -> FakeResponse:
    """Server nonce reply."""
    return FakeResponse(200, "", {"x-unikey-nonce": base64.b64encode(b"n").decode()})


def login_script(final_login: FakeResponse | None = None) -> list[FakeResponse]:
    """Responses for a successful login."""
    return [
        FakeResponse(302, "", {"Location": "/account/login?ReturnUrl=x"}),
        FakeResponse(200, LOGIN_PAGE),
        final_login or FakeResponse(302, "", {"Location": "/connect/authorize/cb"}),
        FakeResponse(
            302, "", {"Location": "https://mykevo.com/#/token?code=abc&state=s"}
        ),
        FakeResponse(200, TOKENS),
    ]


async def logged_in(*extra: FakeResponse | Exception) -> tuple[KevoApi, FakeSession]:
    """Return a client that has completed login, then serves ``extra``."""
    session = FakeSession(*login_script(), *extra)
    client = KevoApi(session, DEVICE)  # type: ignore[arg-type]
    await client.login("me@example.com", "pw")
    return client, session


async def test_login_happy_path() -> None:
    """Login walks the redirect chain and stores tokens and user id."""
    client, session = await logged_in()
    assert client.user_id == "user-1"
    methods = [(m, u.split("?")[0]) for m, u, _ in session.requests]
    assert methods == [
        ("GET", f"{kevo.LOGIN_URL_BASE}/connect/authorize"),
        ("GET", f"{kevo.LOGIN_URL_BASE}/account/login"),
        ("POST", f"{kevo.LOGIN_URL_BASE}/account/login"),
        ("GET", f"{kevo.LOGIN_URL_BASE}/connect/authorize/cb"),
        ("POST", f"{kevo.LOGIN_URL_BASE}/connect/token"),
    ]
    form = session.requests[2][2]["data"]
    assert form["SerializedClient"] == "a&b"
    assert form["__RequestVerificationToken"] == "rvt"
    assert session.requests[4][2]["data"]["code"] == "abc"
    assert all(kw["allow_redirects"] is False for _, _, kw in session.requests)


@pytest.mark.parametrize(
    "final",
    [
        FakeResponse(302, "", {"Location": kevo.INVALID_LOGIN_URL}),
        FakeResponse(200, "<form>login again</form>"),
    ],
)
async def test_login_invalid_credentials(final: FakeResponse) -> None:
    """Rejected credentials raise KevoAuthError."""
    session = FakeSession(*login_script(final)[:3])
    with pytest.raises(KevoAuthError):
        await KevoApi(session, DEVICE).login("me", "bad")  # type: ignore[arg-type]


async def test_login_page_changed() -> None:
    """An unrecognised login page is a connection error, not a crash."""
    session = FakeSession(login_script()[0], FakeResponse(200, "<html></html>"))
    with pytest.raises(KevoConnectionError):
        await KevoApi(session, DEVICE).login("me", "pw")  # type: ignore[arg-type]


async def test_network_error_is_wrapped() -> None:
    """aiohttp and timeout errors become KevoConnectionError."""
    for err in (aiohttp.ClientConnectionError("boom"), TimeoutError()):
        session = FakeSession(err)
        with pytest.raises(KevoConnectionError):
            await KevoApi(session, DEVICE).login("me", "pw")  # type: ignore[arg-type]


async def test_get_locks_parses_states() -> None:
    """REST lock list is parsed, including jam states."""
    body = {
        "locks": [
            {"id": "a", "name": "A", "boltState": "Locked", "batteryLevel": 90},
            {"id": "b", "name": "B", "boltState": "UnlockedBoltJam"},
            {"id": "c", "name": "C", "boltState": "LockedBoltJam"},
            {"id": "d", "name": "D", "boltState": "Unlocked"},
            {"id": "e", "name": "E", "boltState": "BoltJam"},
            {"id": "f", "name": "F"},
            {"id": "g", "name": "G", "boltState": "SomethingNew"},
        ]
    }
    client, session = await logged_in(nonce(), FakeResponse(200, body))
    locks = await client.get_locks()
    assert [(lk.lock_id, lk.is_locked, lk.is_jammed) for lk in locks] == [
        ("a", True, False),
        ("b", False, True),
        ("c", True, True),
        ("d", False, False),
        # Jammed with unknown position, and missing/unknown states, are
        # unknown rather than "unlocked".
        ("e", None, True),
        ("f", None, False),
        ("g", None, False),
    ]
    assert locks[0].battery_level == 90
    method, url, kwargs = session.requests[-1]
    assert (method, url) == ("GET", f"{kevo.API_URL_BASE}/api/v2/users/user-1/locks")
    assert kwargs["headers"]["Authorization"] == "Bearer access"


async def test_403_refreshes_token_then_succeeds() -> None:
    """A 403 triggers one forced token refresh and a retry."""
    refreshed = {**TOKENS, "access_token": "access2"}
    client, session = await logged_in(
        nonce(),
        FakeResponse(403),
        FakeResponse(200, refreshed),
        nonce(),
        FakeResponse(200, {}),
    )
    await client.lock("a")
    _method, url, kwargs = session.requests[-1]
    assert url.endswith("/locks/a/commands")
    assert kwargs["json"] == {"command": kevo.BOLT_LOCKED}
    assert kwargs["headers"]["Authorization"] == "Bearer access2"


async def test_403_twice_is_auth_error() -> None:
    """Still forbidden after a refresh means credentials are bad."""
    client, _ = await logged_in(
        nonce(),
        FakeResponse(403),
        FakeResponse(200, TOKENS),
        nonce(),
        FakeResponse(403),
    )
    with pytest.raises(KevoAuthError):
        await client.unlock("a")


async def test_401_is_permission_error() -> None:
    """401 means the account lacks rights on the lock."""
    client, _ = await logged_in(nonce(), FakeResponse(401))
    with pytest.raises(KevoPermissionError):
        await client.unlock("a")


async def test_expired_refresh_token_is_auth_error() -> None:
    """A rejected refresh token raises KevoAuthError."""
    client, _ = await logged_in(FakeResponse(400, {"error": "invalid_grant"}))
    client._expires_at = 0
    with pytest.raises(KevoAuthError):
        await client.lock("a")


async def test_not_logged_in() -> None:
    """Calls before login raise KevoAuthError."""
    with pytest.raises(KevoAuthError):
        await KevoApi(FakeSession(), DEVICE).get_locks()  # type: ignore[arg-type]


def _client_with_lock() -> tuple[KevoApi, KevoLock, list[KevoLock]]:
    client = KevoApi(MagicMock(), DEVICE)
    lock = KevoLock("a", "A", None, None, 50, False, False)
    client._locks = {"a": lock}
    seen: list[KevoLock] = []
    client.register_lock_callback(seen.append)
    return client, lock, seen


def _msg(**data: Any) -> str:
    return json.dumps({"messageType": "LockStatus", "messageData": data})


@pytest.mark.parametrize(
    ("bolt", "locked", "jammed"),
    [
        (kevo.BOLT_LOCKED, True, False),
        (kevo.BOLT_UNLOCKED, False, False),
        (kevo.BOLT_LOCKED_JAMMED, True, True),
        (kevo.BOLT_UNLOCKED_JAMMED, False, True),
        (kevo.BOLT_JAMMED, False, True),  # keeps previous locked value
        (99, None, None),
    ],
)
def test_process_message_bolt_states(
    bolt: int, locked: bool | None, jammed: bool | None
) -> None:
    """Websocket bolt states map onto the lock."""
    client, lock, seen = _client_with_lock()
    client.process_message(_msg(lockId="a", boltState=bolt, batteryLevel=40))
    assert (lock.is_locked, lock.is_jammed, lock.battery_level) == (
        locked,
        jammed,
        40,
    )
    assert seen == [lock]


def test_process_message_command_progress() -> None:
    """Command status drives locking/unlocking flags."""
    client, lock, _ = _client_with_lock()
    client.process_message(
        _msg(
            lockId="a",
            boltState=kevo.BOLT_UNLOCKED,
            command={"status": kevo.COMMAND_PROCESSING, "type": kevo.BOLT_LOCKED},
        )
    )
    assert (lock.is_locking, lock.is_unlocking) == (True, False)
    client.process_message(
        _msg(
            lockId="a",
            boltState=kevo.BOLT_LOCKED,
            command={"status": kevo.COMMAND_COMPLETE, "type": kevo.BOLT_LOCKED},
        )
    )
    assert (lock.is_locking, lock.is_unlocking, lock.is_locked) == (False, False, True)


@pytest.mark.parametrize(
    "message",
    [
        "not json",
        json.dumps(["list"]),
        json.dumps({"messageType": "Other"}),
        _msg(lockId="unknown", boltState=kevo.BOLT_LOCKED),
        json.dumps({"messageType": "LockStatus", "messageData": ["a"]}),
        json.dumps({"messageType": "LockStatus", "messageData": "a"}),
        json.dumps({"messageType": "LockStatus"}),
    ],
)
def test_process_message_ignored(message: str) -> None:
    """Irrelevant or malformed messages are ignored without callbacks."""
    client, lock, seen = _client_with_lock()
    client.process_message(message)
    assert seen == []
    assert lock.is_locked is False


def test_callback_unsubscribe() -> None:
    """Unsubscribing stops callbacks."""
    client, _, seen = _client_with_lock()
    client._lock_callbacks.clear()
    unsub = client.register_lock_callback(seen.append)
    unsub()
    client.process_message(_msg(lockId="a", boltState=kevo.BOLT_LOCKED))
    assert seen == []


def _legacy_certificate(device_id: str, now: int, rand: list[int]) -> str:
    """Reference implementation copied from aiokevoplus 4.3.0."""

    def int_val(v: int) -> list[int]:
        return [(v >> (8 * i)) & 255 for i in range(4)]

    def short_val(v: int) -> list[int]:
        return [(v >> (8 * i)) & 255 for i in range(2)]

    def uuid_to_bytes(guid: str) -> list[int]:
        import re  # noqa: PLC0415

        out: list[int] = []
        for i, part in enumerate(guid.split("-")):
            pieces = re.findall(".{1,2}", part)
            if i < 3:
                pieces = list(reversed(pieces))
            out.extend(int(p, 16) for p in pieces)
        return list(reversed(out))

    def enc(tag: int, arr: list[int]) -> list[int]:
        return [tag, *short_val(len(arr)), *arr]

    s = [17, 1, 0, 1, 19, 1, 0, 1, 16, 1, 0, 48]
    s += enc(18, int_val(1)) + enc(20, int_val(now)) + enc(21, int_val(now))
    s += [*enc(22, int_val(now + 86400)), 48, 1, 0, 6]
    s += enc(49, uuid_to_bytes("00000000-0000-0000-0000-000000000000"))
    s += enc(50, uuid_to_bytes(device_id))
    s += enc(53, rand[:32]) + enc(54, rand[32:])
    return base64.b64encode(bytearray(s)).decode()


def test_certificate_matches_legacy_library() -> None:
    """The device certificate is byte-identical to aiokevoplus's."""
    rand = list(range(64))
    ours = kevo.generate_device_certificate(
        DEVICE, 1_700_000_000, bytes(rand[:32]), bytes(rand[32:])
    )
    assert ours == _legacy_certificate(str(DEVICE), 1_700_000_000, rand)


def test_pkce_pair() -> None:
    """PKCE challenge is the S256 of the verifier."""
    import hashlib  # noqa: PLC0415

    verifier, challenge = kevo.generate_pkce_pair()
    assert 43 <= len(verifier) <= 128
    expected = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
    assert challenge == expected.decode().rstrip("=")


@pytest.mark.parametrize("token", ["nodots", "a.!!!.c", f"a.{'e30'}.c"])
def test_bad_jwt(token: str) -> None:
    """Malformed identity tokens raise a connection error."""
    with pytest.raises(KevoConnectionError):
        kevo.decode_jwt_payload(token)


async def test_websocket_url_is_signed_and_preencoded() -> None:
    """The websocket URL carries the signed nonces without re-encoding."""
    client, _ = await logged_in(nonce())
    url = await client._websocket_url()
    assert isinstance(url, URL)
    raw = str(url)
    assert raw.startswith(f"{kevo.WS_URL_BASE}/v3/web/user-1?Authorization=Bearer%20")
    assert "X-unikey-request-verification=" in raw
    assert "X-unikey-message-content-type=application%2Fjson&" in raw


class FakeWs:
    """Async-iterable websocket stand-in."""

    def __init__(self, messages: list[aiohttp.WSMessage]) -> None:
        """Store messages."""
        self._messages = messages
        self.closed = False

    def __aiter__(self) -> FakeWs:
        """Iterate messages."""
        return self

    async def __anext__(self) -> aiohttp.WSMessage:
        """Return the next message."""
        if not self._messages:
            raise StopAsyncIteration
        return self._messages.pop(0)

    async def close(self) -> None:
        """Close."""
        self.closed = True

    async def __aenter__(self) -> Self:
        """Enter."""
        return self

    async def __aexit__(self, *args: object) -> None:
        """Exit."""


class RoutedSession:
    """Fake session for the websocket loop.

    Nonces are always served; lock snapshots and token responses come from
    queues (the snapshot queue falls back to ``default``); websocket sessions
    come from ``sockets`` (a FakeWs, or a callable returning one).
    """

    def __init__(
        self,
        snapshots: list[FakeResponse | Exception],
        sockets: list[Any],
        default: dict[str, Any] | None = None,
        tokens: list[FakeResponse] | None = None,
    ) -> None:
        """Store the scripts."""
        self.snapshots: deque[FakeResponse | Exception] = deque(snapshots)
        self.tokens: deque[FakeResponse] = deque(tokens or [])
        self.sockets = sockets
        self.default = default or {"locks": []}
        self.connects = 0

    def request(self, method: str, url: str, **kwargs: Any) -> FakeResponse:
        """Route by URL."""
        if url.endswith("/api/v2/nonces"):
            return nonce()
        if url.endswith("/locks"):
            item = (
                self.snapshots.popleft()
                if self.snapshots
                else FakeResponse(200, self.default)
            )
            if isinstance(item, Exception):
                raise item
            return item
        if url.endswith("/connect/token"):
            return self.tokens.popleft()
        raise AssertionError(f"unexpected request {method} {url}")

    def ws_connect(self, url: URL, **kwargs: Any) -> FakeWs:
        """Open the next scripted websocket."""
        assert kwargs["heartbeat"] == kevo.WS_HEARTBEAT
        assert kwargs["headers"]["User-Agent"] == kevo.BROWSER_USER_AGENT
        self.connects += 1
        item = self.sockets.pop(0)
        return item() if callable(item) else item


def connected_client(session: RoutedSession) -> KevoApi:
    """Return a client with valid tokens, as after login."""
    client = KevoApi(session, DEVICE)  # type: ignore[arg-type]
    client._access_token = "access"
    client._refresh_token = "refresh"
    client._expires_at = time.time() + 3600
    client._user_id = "user-1"
    return client


def snap(state: str, battery: int = 50, lock_id: str = "a") -> FakeResponse:
    """A one-lock REST snapshot."""
    return FakeResponse(
        200,
        {
            "locks": [
                {
                    "id": lock_id,
                    "name": "A",
                    "boltState": state,
                    "batteryLevel": battery,
                }
            ]
        },
    )


class ClosingWs(FakeWs):
    """A session that asks the loop to stop when it ends."""

    def __init__(self, client: KevoApi, messages: list[aiohttp.WSMessage]) -> None:
        """Remember the client."""
        super().__init__(messages)
        self._client = client

    async def __anext__(self) -> aiohttp.WSMessage:
        """Stop the loop after the last message."""
        if not self._messages:
            self._client._closing = True
        return await super().__anext__()


async def test_run_websocket_processes_and_reconnects() -> None:
    """Each connect refreshes state first; messages apply; reconnect works."""
    text = aiohttp.WSMessage(
        aiohttp.WSMsgType.TEXT, _msg(lockId="a", boltState=kevo.BOLT_LOCKED), None
    )
    binary = aiohttp.WSMessage(
        aiohttp.WSMsgType.BINARY, _msg(lockId="a", batteryLevel=33).encode(), None
    )
    closed = aiohttp.WSMessage(aiohttp.WSMsgType.CLOSED, None, None)
    sockets: list[Any] = [FakeWs([text, binary, closed, text])]
    session = RoutedSession([snap("Unlocked", 50), snap("Unlocked", 20)], sockets)
    client = connected_client(session)
    sockets.append(ClosingWs(client, []))
    lock = KevoLock("a", "A", None, None, 99, True, False)
    client._locks = {"a": lock}
    states: list[bool] = []
    client.register_connection_callback(states.append)
    seen: list[tuple[bool | None, int | None, bool]] = []
    client.register_lock_callback(
        lambda lk: seen.append((lk.is_locked, lk.battery_level, client.connected))
    )

    with patch.object(kevo.asyncio, "sleep") as sleep:
        await client.run_websocket()

    assert seen == [
        (False, 50, False),  # first connect: snapshot applied before available
        (True, 50, True),  # text push
        (True, 33, True),  # battery-only binary push keeps the position
        (False, 20, False),  # reconnect: fresh snapshot before available again
    ]
    assert client._locks["a"] is lock
    assert session.connects == 2
    assert states == [True, False, True, False]
    sleep.assert_awaited_once_with(2)


async def test_failed_resync_then_recovery_resets_backoff() -> None:
    """A failed refresh keeps entities unavailable; recovery resets backoff.

    ws1 ok -> drop; ws2 refresh fails (500) -> stays unavailable, longer
    backoff; ws3 refresh ok -> available with fresh state -> drop -> backoff
    starts again at the initial delay; ws4 is interrupted by close().
    """
    session = RoutedSession(
        [snap("Locked"), FakeResponse(500), snap("Unlocked", 40)],
        [FakeWs([]), FakeWs([]), FakeWs([])],
        default={"locks": [{"id": "a", "name": "A", "boltState": "Unlocked"}]},
    )
    client = connected_client(session)

    def interrupted() -> FakeWs:
        client._closing = True
        return FakeWs([])

    session.sockets.append(interrupted)
    lock = KevoLock("a", "A", None, None, 50, True, False)
    client._locks = {"a": lock}
    observed: list[tuple[bool, bool | None, int | None]] = []
    client.register_connection_callback(
        lambda up: observed.append((up, lock.is_locked, lock.battery_level))
    )

    with patch.object(kevo.asyncio, "sleep") as sleep:
        await client.run_websocket()

    assert observed == [
        (True, True, 50),  # ws1
        (False, True, 50),  # ws1 dropped; ws2's failed refresh never shows
        (True, False, 40),  # ws3 recovered with the refreshed state
        (False, False, 40),  # ws3 dropped; ws4 never becomes available
    ]
    assert [c.args[0] for c in sleep.await_args_list] == [2, 4, 2]


async def test_close_during_connect_never_becomes_available() -> None:
    """close() while a connection is opening keeps entities unavailable."""
    session = RoutedSession([], [])
    client = connected_client(session)

    def closing() -> FakeWs:
        client._closing = True  # close() lands mid-handshake
        return FakeWs([])

    session.sockets.append(closing)
    states: list[bool] = []
    client.register_connection_callback(states.append)
    await client.run_websocket()
    assert states == []
    assert client.connected is False


async def test_cancelling_the_task_marks_unavailable() -> None:
    """Cancelling the background task (unload/shutdown) clears availability."""
    hold = asyncio.Event()

    class HangingWs(FakeWs):
        async def __anext__(self) -> aiohttp.WSMessage:
            await hold.wait()
            raise StopAsyncIteration

    client = connected_client(RoutedSession([], [HangingWs([])]))
    states: list[bool] = []
    client.register_connection_callback(states.append)
    task = asyncio.create_task(client.run_websocket())
    for _ in range(20):
        if client.connected:
            break
        await asyncio.sleep(0)
    assert client.connected is True
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert client.connected is False
    assert states == [True, False]


async def test_resync_auth_failure_reports() -> None:
    """Credentials rejected during the refresh stop the loop and start reauth."""
    session = RoutedSession(
        [snap("Locked"), FakeResponse(403)],
        [FakeWs([]), FakeWs([])],
        tokens=[FakeResponse(400)],
    )
    client = connected_client(session)
    failed = asyncio.Event()
    with patch.object(kevo.asyncio, "sleep"):
        await client.run_websocket(failed.set)
    assert failed.is_set()
    assert client.connected is False


async def test_lock_missing_from_snapshot_is_unavailable_until_listed() -> None:
    """A known lock the cloud stops listing is marked unavailable, then back."""
    both = {
        "locks": [
            {"id": "a", "name": "A", "boltState": "Locked"},
            {"id": "b", "name": "B", "boltState": "Locked"},
        ]
    }
    only_a = {"locks": [{"id": "a", "name": "A", "boltState": "Locked"}]}
    client = connected_client(
        RoutedSession(
            [
                FakeResponse(200, both),
                FakeResponse(200, only_a),
                FakeResponse(200, both),
            ],
            [],
        )
    )
    await client.get_locks()
    b = client._locks["b"]
    notified: list[tuple[str, bool]] = []
    client.register_lock_callback(
        lambda lk: notified.append((lk.lock_id, lk.available))
    )

    await client.get_locks()
    assert b.available is False
    assert client._locks["a"].available is True
    await client.get_locks()
    assert b.available is True
    assert notified == [("b", False), ("b", True)]


async def test_run_websocket_auth_failure_stops() -> None:
    """If the refresh token dies the loop stops and reports it."""
    client, _ = await logged_in(FakeResponse(401))
    client._expires_at = 0
    failed = asyncio.Event()
    await client.run_websocket(failed.set)
    assert failed.is_set()
    assert client.connected is False


async def test_run_websocket_backoff_is_capped() -> None:
    """Connection failures back off exponentially up to the cap."""
    client, session = await logged_in()
    errors = [aiohttp.ClientConnectionError()] * 9
    delays: list[float] = []

    def ws_connect(url: URL, **kwargs: Any) -> FakeWs:
        raise errors.pop()

    async def fake_nonce() -> str:
        return base64.b64encode(b"n").decode()

    async def sleep(delay: float) -> None:
        delays.append(delay)
        if not errors:
            client._closing = True

    session.ws_connect = ws_connect  # type: ignore[attr-defined]
    with (
        patch.object(client, "_server_nonce", fake_nonce),
        patch.object(kevo.asyncio, "sleep", sleep),
    ):
        await client.run_websocket()
    assert delays == [2, 4, 8, 16, 32, 64, 128, 240, 240]


async def test_get_locks_updates_existing_objects_in_place() -> None:
    """Refetching keeps the objects entities hold, and adds new locks."""
    first = {"locks": [{"id": "a", "name": "A", "boltState": "Locked"}]}
    second = {
        "locks": [
            {"id": "a", "name": "A2", "boltState": "Unlocked", "batteryLevel": 5},
            {"id": "b", "name": "B", "boltState": "Locked"},
        ]
    }
    client, _ = await logged_in(
        nonce(), FakeResponse(200, first), nonce(), FakeResponse(200, second)
    )
    (original,) = await client.get_locks()
    refreshed = await client.get_locks()
    assert refreshed[0] is original
    assert (original.name, original.is_locked, original.battery_level) == (
        "A2",
        False,
        5,
    )
    assert refreshed[1].lock_id == "b"
    # Pushes still reach the original object.
    client.process_message(_msg(lockId="a", boltState=kevo.BOLT_LOCKED))
    assert original.is_locked is True


async def test_websocket_errors_never_log_the_token(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A failed handshake logs the error type/status, not the tokened URL."""
    caplog.set_level(logging.DEBUG)
    client, session = await logged_in(nonce())
    seen_url: list[str] = []

    def ws_connect(url: URL, **kwargs: Any) -> FakeWs:
        client._closing = True
        seen_url.append(str(url))
        raise aiohttp.WSServerHandshakeError(
            MagicMock(real_url=url, url=url), (), status=401, message="nope"
        )

    session.ws_connect = ws_connect  # type: ignore[attr-defined]
    await client.run_websocket()
    assert "Authorization=Bearer%20access" in seen_url[0]  # token really in URL
    assert "WSServerHandshakeError (HTTP 401)" in caplog.text
    assert "Bearer" not in caplog.text
    assert "resi-prd-ws" not in caplog.text


async def test_request_errors_are_sanitised() -> None:
    """Wrapped REST errors carry the type, not the aiohttp message."""
    err = aiohttp.ClientConnectionError("https://x/?Authorization=Bearer%20secret")
    with pytest.raises(KevoConnectionError) as exc:
        await KevoApi(FakeSession(err), DEVICE).login("me", "pw")  # type: ignore[arg-type]
    assert "secret" not in str(exc.value)
    assert "ClientConnectionError" in str(exc.value)


@pytest.mark.parametrize(
    ("response", "refresh_token"),
    [
        ({"access_token": "a2", "expires_in": 3600}, "refresh"),
        ({"access_token": "a2", "expires_in": 3600, "refresh_token": "r2"}, "r2"),
        (
            {"access_token": "a2", "expires_in": 3600, "id_token": jwt("user-1")},
            "refresh",
        ),
    ],
)
async def test_refresh_response_may_omit_fields(
    response: dict[str, Any], refresh_token: str
) -> None:
    """A refresh without refresh_token/id_token keeps the stored values."""
    client, _ = await logged_in(FakeResponse(200, response))
    client._expires_at = 0
    await client._ensure_token()
    assert client._access_token == "a2"
    assert client._refresh_token == refresh_token
    assert client.user_id == "user-1"
    assert client._expires_at > 0


async def test_login_token_response_stays_strict() -> None:
    """Login still requires the refresh and identity tokens."""
    script = login_script()
    script[-1] = FakeResponse(200, {"access_token": "a", "expires_in": 60})
    with pytest.raises(KevoConnectionError):
        await KevoApi(FakeSession(*script), DEVICE).login("me", "pw")  # type: ignore[arg-type]


class PushDuringFetch(FakeResponse):
    """A locks response during which a websocket push arrives."""

    def __init__(self, client_ref: list[KevoApi], push: str, body: Any) -> None:
        """Store the push to deliver mid-request."""
        super().__init__(200, body)
        self._client_ref = client_ref
        self._push = push

    async def text(self) -> str:
        """Deliver the push, then return the (older) snapshot."""
        self._client_ref[0].process_message(self._push)
        return await super().text()


async def test_push_during_fetch_wins_over_older_snapshot() -> None:
    """A push received while get_locks() awaits is not overwritten.

    Cached: locked. Snapshot (taken before the push): locked. Push: unlocked.
    The lock must end up unlocked, with only the push notified.
    """
    snapshot = {
        "locks": [
            {"id": "a", "name": "A renamed", "boltState": "Locked", "batteryLevel": 9},
            {"id": "b", "name": "B", "boltState": "Unlocked", "batteryLevel": 70},
        ]
    }
    ref: list[KevoApi] = []
    push = _msg(lockId="a", boltState=kevo.BOLT_UNLOCKED, batteryLevel=60)
    client, _ = await logged_in(nonce(), PushDuringFetch(ref, push, snapshot))
    ref.append(client)
    a = KevoLock("a", "A", None, None, 60, True, False)
    b = KevoLock("b", "B", None, None, 80, True, False)
    client._locks = {"a": a, "b": b}
    notified: list[tuple[str, bool | None]] = []
    client.register_lock_callback(
        lambda lk: notified.append((lk.lock_id, lk.is_locked))
    )

    await client.get_locks()

    # Pushed state kept for "a"; descriptive fields still refreshed.
    assert (a.is_locked, a.battery_level, a.name) == (False, 60, "A renamed")
    # "b" had no push: the snapshot applies and listeners hear about it.
    assert (b.is_locked, b.battery_level) == (False, 70)
    assert notified == [("a", False), ("b", False)]


async def test_fetch_without_changes_does_not_notify() -> None:
    """An identical snapshot causes no state writes."""
    body = {
        "locks": [{"id": "a", "name": "A", "boltState": "Locked", "batteryLevel": 9}]
    }
    client, _ = await logged_in(
        nonce(), FakeResponse(200, body), nonce(), FakeResponse(200, body)
    )
    await client.get_locks()
    notified: list[KevoLock] = []
    client.register_lock_callback(notified.append)
    await client.get_locks()
    assert notified == []


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        # Odd field types are ignored field by field; nothing raises.
        ({"boltState": [1], "batteryLevel": "high"}, (None, 50, False)),
        ({"boltState": True, "command": "lock"}, (None, 50, False)),
        ({"boltState": kevo.BOLT_LOCKED, "command": ["x"]}, (True, 50, False)),
        (
            {"batteryLevel": 77.0, "command": {"status": [1], "type": {}}},
            (False, 77, False),
        ),
    ],
)
def test_process_message_tolerates_unexpected_types(
    data: dict[str, Any], expected: tuple[bool | None, int | None, bool]
) -> None:
    """Structurally unexpected LockStatus fields never raise."""
    client, lock, seen = _client_with_lock()
    client.process_message(_msg(lockId="a", **data))
    assert (lock.is_locked, lock.battery_level, lock.is_locking) == expected
    assert seen == [lock]


def test_failing_listener_does_not_break_processing(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A listener that raises is logged; other listeners still run."""
    client, lock, seen = _client_with_lock()

    def boom(_: KevoLock) -> None:
        raise RuntimeError("listener bug")

    client._lock_callbacks.insert(0, boom)
    client.process_message(_msg(lockId="a", boltState=kevo.BOLT_LOCKED))
    assert seen == [lock]
    assert "Error in Kevo lock update listener" in caplog.text


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("1e309", 50),  # json -> inf: rejected, previous value kept
        ("-1e309", 50),
        ("NaN", 50),
        ("Infinity", 50),
        ("150", 100),  # clamped to a valid percentage
        ("-5", 0),
        ("77.0", 77),
    ],
)
def test_battery_values_are_finite_and_clamped(raw: str, expected: int) -> None:
    """Non-finite battery values are ignored and later messages still apply."""
    client, lock, _ = _client_with_lock()
    message = (
        '{"messageType": "LockStatus", "messageData": '
        f'{{"lockId": "a", "batteryLevel": {raw}}}}}'
    )
    client.process_message(message)
    assert lock.battery_level == expected
    client.process_message(_msg(lockId="a", boltState=kevo.BOLT_LOCKED))
    assert lock.is_locked is True


def test_any_failure_applying_a_message_is_contained(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """An unexpected error while applying one message is logged, not raised."""
    client, lock, seen = _client_with_lock()
    with patch.object(kevo, "_apply_bolt_state", side_effect=ValueError("bug")):
        client.process_message(_msg(lockId="a", boltState=kevo.BOLT_LOCKED))
    assert "failed to apply" in caplog.text
    client.process_message(_msg(lockId="a", boltState=kevo.BOLT_LOCKED))
    assert lock.is_locked is True
    assert seen == [lock]


class DelayedResponse(FakeResponse):
    """A response whose body is only available once ``release`` is set."""

    def __init__(self, release: asyncio.Event, body: Any) -> None:
        """Store the gate."""
        super().__init__(200, body)
        self._release = release

    async def text(self) -> str:
        """Wait for the gate."""
        await self._release.wait()
        return await super().text()


async def test_concurrent_fetches_apply_in_request_order() -> None:
    """An older snapshot can't land after a newer one.

    Fetch 1 (older: locked) is slow; fetch 2 (newer: unlocked) starts while
    it is in flight. The newer snapshot must be the one that sticks.
    """
    release = asyncio.Event()
    older = DelayedResponse(
        release, {"locks": [{"id": "a", "name": "A", "boltState": "Locked"}]}
    )
    newer = snap("Unlocked")
    client = connected_client(RoutedSession([older, newer], []))
    lock = KevoLock("a", "A", None, None, 50, None, False)
    client._locks = {"a": lock}

    first = asyncio.create_task(client.get_locks())
    await asyncio.sleep(0)
    second = asyncio.create_task(client.get_locks())
    await asyncio.sleep(0)
    release.set()
    await asyncio.gather(first, second)
    assert lock.is_locked is False


async def test_refresh_for_a_different_account_is_rejected() -> None:
    """A refreshed token for another account raises and stores nothing."""
    other = {
        "access_token": "a2",
        "refresh_token": "r2",
        "expires_in": 3600,
        "id_token": jwt("someone-else"),
    }
    client, _ = await logged_in(FakeResponse(200, other))
    client._expires_at = 0
    with pytest.raises(KevoAuthError):
        await client._ensure_token()
    assert (client._access_token, client._refresh_token, client.user_id) == (
        "access",
        "refresh",
        "user-1",
    )


@pytest.mark.parametrize(
    ("push", "expected"),
    [
        # Battery-only push: REST position applies, pushed battery kept.
        ({"batteryLevel": 11}, (False, 11)),
        # Position-only push: pushed position kept, REST battery applies.
        ({"boltState": kevo.BOLT_LOCKED}, (True, 70)),
        # Both pushed: both kept.
        ({"boltState": kevo.BOLT_LOCKED, "batteryLevel": 11}, (True, 11)),
    ],
)
async def test_fetch_merges_per_pushed_field(
    push: dict[str, Any], expected: tuple[bool, int]
) -> None:
    """Only the fields a mid-fetch push actually set are protected."""
    snapshot = {
        "locks": [{"id": "a", "name": "A", "boltState": "Unlocked", "batteryLevel": 70}]
    }
    ref: list[KevoApi] = []
    response = PushDuringFetch(ref, _msg(lockId="a", **push), snapshot)
    client, _ = await logged_in(nonce(), response)
    ref.append(client)
    lock = KevoLock("a", "A", None, None, 50, True, False)
    client._locks = {"a": lock}
    await client.get_locks()
    assert (lock.is_locked, lock.battery_level) == expected


async def test_lock_added_callback_only_for_new_locks() -> None:
    """Locks first seen by a later fetch are announced once."""
    one = {"locks": [{"id": "a", "name": "A", "boltState": "Locked"}]}
    two = {
        "locks": [
            {"id": "a", "name": "A", "boltState": "Locked"},
            {"id": "b", "name": "B", "boltState": "Locked"},
        ]
    }
    client = connected_client(
        RoutedSession(
            [FakeResponse(200, one), FakeResponse(200, two), FakeResponse(200, two)],
            [],
        )
    )
    await client.get_locks()
    added: list[str] = []
    unsub = client.register_lock_added_callback(lambda lk: added.append(lk.lock_id))
    await client.get_locks()
    await client.get_locks()
    assert added == ["b"]
    unsub()
    assert client._lock_added_callbacks == []
