"""Offline contract tests for the authenticated historical trips adapter."""

from __future__ import annotations

import asyncio
import importlib.util
import sys
import types
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
from urllib.parse import parse_qs, urlsplit


MODULE_PATH = (
    Path(__file__).parents[1]
    / "custom_components"
    / "sv_dashboard"
    / "server_history_transport.py"
)
SPEC = importlib.util.spec_from_file_location("sv_dashboard_server_history_transport", MODULE_PATH)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(MODULE)


class FakeConnector:
    def __init__(self, closed=False):
        self.closed = closed


class FakeSession:
    def __init__(self, *, closed=False, connector_closed=False):
        self.closed = closed
        self.connector = FakeConnector(connector_closed)

    async def close(self):
        self.closed = True
        self.connector.closed = True


class FakeClient:
    __module__ = "fake_upstream.stellantis"

    def __init__(self, pages, *, session=None, fail_closed_once=False):
        self.pages = iter(pages)
        self.urls = []
        self.headers = []
        self._session = session
        self._shutting_down = False
        self.fail_closed_once = fail_closed_once
        self.request_attempts = 0
        self.created_sessions = 0
        self.close_calls = 0

    def apply_query_params(self, url, params, vehicle):
        resolved_url = url.replace("{#vehicle_id#}", vehicle["vehicle_id"])
        return f"{resolved_url}?client_id=resolved&vehicle_id={vehicle['vehicle_id']}"

    def apply_dict_params(self, headers):
        return {**headers, "Authorization": "Bearer [filtered]"}

    def start_session(self):
        if not self._session:
            self._session = FakeSession()
            self.created_sessions += 1

    async def close_session(self):
        self.close_calls += 1
        if not self._session or self._session.closed:
            return
        await self._session.close()
        self._session = None

    async def make_http_request(self, url, method="GET", headers=None, **_kwargs):
        assert method == "GET"
        self.request_attempts += 1
        self.start_session()
        if self.fail_closed_once:
            self.fail_closed_once = False
            self._session.connector.closed = True
            raise RuntimeError("Connector is closed.")
        if self._session.closed or self._session.connector.closed:
            raise RuntimeError("Connector is closed.")
        self.urls.append(url)
        self.headers.append(headers)
        return next(self.pages)


def install_fake_upstream_constants():
    package = types.ModuleType("fake_upstream")
    package.__path__ = []
    client_module = types.ModuleType("fake_upstream.stellantis")
    const_module = types.ModuleType("fake_upstream.const")
    client_module.CAR_API_GET_VEHICLE_TRIPS_URL = "https://api.example/trips"
    const_module.CAR_API_GET_VEHICLE_TRIPS_URL = client_module.CAR_API_GET_VEHICLE_TRIPS_URL
    const_module.CLIENT_ID_QUERY_PARAMS = {"client_id": "{#client_id#}"}
    const_module.CAR_API_HEADERS = {"Authorization": "Bearer {#oauth|access_token#}"}
    sys.modules["fake_upstream"] = package
    sys.modules["fake_upstream.stellantis"] = client_module
    sys.modules["fake_upstream.const"] = const_module


def one_page(trip_id="a"):
    return {"_embedded": {"trips": [{"id": trip_id}]}, "_links": {}}


class NativeOnlyClient:
    """2026.9.4+ public contract without private transport helpers."""

    __module__ = "native_upstream.stellantis"

    def __init__(self, pages):
        self.pages = iter(pages)
        self.calls = []
        self._session = None
        self._shutting_down = False

    async def get_vehicle_trips(self, vehicle, since=None, page_token=None):
        self.calls.append((vehicle, since, page_token))
        return next(self.pages)


def test_native_transport_is_preferred_and_paginates():
    client = NativeOnlyClient(
        [
            {
                "_embedded": {"trips": [{"id": "a"}, {"id": "b"}]},
                "_links": {"next": {"href": "https://api.example/trips?pageToken=one"}},
            },
            {
                "_embedded": {"trips": [{"id": "b", "updated": True}, {"id": "c"}]},
                "_links": {},
            },
        ]
    )
    vehicle = {"vehicle_id": "vehicle-1"}
    since = "2026-09-01T00:00:00+00:00"

    assert MODULE.historical_transport_available(client)
    assert MODULE.historical_transport_mode(client) == "native_get_vehicle_trips"
    result = asyncio.run(MODULE.async_fetch_historical_trips(client, vehicle, since=since))

    assert [item["id"] for item in result["trips"]] == ["a", "b", "c"]
    assert client.calls == [
        (vehicle, "2026-09-01T00:00:00Z", None),
        (vehicle, "2026-09-01T00:00:00Z", "one"),
    ]


def test_native_transport_wins_over_legacy_private_helpers():
    install_fake_upstream_constants()

    class HybridClient(FakeClient):
        async def get_vehicle_trips(self, vehicle, since=None, page_token=None):
            self.native_called = True
            return one_page("native")

    client = HybridClient([one_page("legacy")])
    client.native_called = False

    result = asyncio.run(MODULE.async_fetch_historical_trips(client, {"vehicle_id": "vehicle-1"}))

    assert [item["id"] for item in result["trips"]] == ["native"]
    assert client.native_called is True
    assert client.request_attempts == 0
    assert MODULE.historical_transport_mode(client) == "native_get_vehicle_trips"


def test_since_pagination_dedupe_and_cycle_guard():
    install_fake_upstream_constants()
    client = FakeClient(
        [
            {
                "_embedded": {"trips": [{"id": "a"}, {"id": "b"}]},
                "_links": {"next": {"href": "https://api.example/trips?pageToken=one"}},
            },
            {
                "_embedded": {"trips": [{"id": "b", "updated": True}, {"id": "c"}]},
                "_links": {"next": {"href": "https://api.example/trips?pageToken=two"}},
            },
            {
                "_embedded": {"trips": [{"id": "d"}]},
                "_links": {"next": {"href": "https://api.example/trips?pageToken=one"}},
            },
        ]
    )

    result = asyncio.run(
        MODULE.async_fetch_historical_trips(
            client, {"vehicle_id": "vehicle-1"}, since="2026-09-01T00:00:00+00:00"
        )
    )

    assert [item["id"] for item in result["trips"]] == ["a", "b", "c", "d"]
    assert len(client.urls) == 3
    first_query = parse_qs(urlsplit(client.urls[0]).query)
    assert first_query["timestamps"] == ["2026-09-01T00:00:00Z/"]
    assert "+" not in client.urls[0]
    assert "%2B" not in client.urls[0]
    assert first_query["distance"] == ["0.1-"]
    assert parse_qs(urlsplit(client.urls[1]).query)["pageToken"] == ["one"]
    assert all(headers["Authorization"] == "Bearer [filtered]" for headers in client.headers)


def test_history_since_is_utc_and_dst_safe():
    """The same local wall time can represent two different UTC instants."""
    berlin = ZoneInfo("Europe/Berlin")
    winter = datetime(2026, 1, 15, 12, 34, tzinfo=berlin)
    summer = datetime(2026, 7, 15, 12, 34, tzinfo=berlin)
    fall_first = datetime(2026, 10, 25, 2, 30, tzinfo=berlin, fold=0)
    fall_second = datetime(2026, 10, 25, 2, 30, tzinfo=berlin, fold=1)

    assert MODULE._utc_history_since(winter) == "2026-01-15T11:34:00Z"
    assert MODULE._utc_history_since(summer) == "2026-07-15T10:34:00Z"
    assert MODULE._utc_history_since(fall_first) == "2026-10-25T00:30:00Z"
    assert MODULE._utc_history_since(fall_second) == "2026-10-25T01:30:00Z"
    assert MODULE._utc_history_since("2026-10-25T02:30:00+01:00") == "2026-10-25T01:30:00Z"
    assert MODULE._utc_history_since("2026-03-29T03:30:00+02:00") == "2026-03-29T01:30:00Z"
    assert MODULE._utc_history_since("2026-09-01T00:00:00Z") == "2026-09-01T00:00:00Z"
    assert MODULE._utc_history_since(None) is None


def test_history_since_rejects_naive_timestamps():
    for invalid in ("2026-10-25T02:30:00", datetime(2026, 10, 25, 2, 30)):
        try:
            MODULE._utc_history_since(invalid)
        except ValueError as error:
            assert "timezone" in str(error)
        else:
            raise AssertionError("timezone-naive history window must fail closed")


def test_native_transport_receives_utc_z_even_for_non_utc_offset():
    client = NativeOnlyClient([one_page("utc")])
    vehicle = {"vehicle_id": "vehicle-1"}
    result = asyncio.run(MODULE.async_fetch_historical_trips(
        client, vehicle, since="2026-11-01T03:15:00+01:00"
    ))
    assert [item["id"] for item in result["trips"]] == ["utc"]
    assert client.calls == [(vehicle, "2026-11-01T02:15:00Z", None)]


def test_legacy_transport_uses_same_canonical_utc_filter():
    install_fake_upstream_constants()
    client = FakeClient([one_page("legacy")])
    result = asyncio.run(MODULE.async_fetch_historical_trips(
        client, {"vehicle_id": "vehicle-1"}, since="2026-07-15T12:34:00+02:00"
    ))
    assert [item["id"] for item in result["trips"]] == ["legacy"]
    assert parse_qs(urlsplit(client.urls[0]).query)["timestamps"] == ["2026-07-15T10:34:00Z/"]
    assert "+" not in client.urls[0]


def test_stranded_closed_session_is_cleared_before_request():
    install_fake_upstream_constants()
    stranded = FakeSession(closed=True, connector_closed=True)
    client = FakeClient([one_page()], session=stranded)

    result = asyncio.run(
        MODULE.async_fetch_historical_trips(client, {"vehicle_id": "vehicle-1"})
    )

    assert [item["id"] for item in result["trips"]] == ["a"]
    assert client._session is not stranded
    assert client.created_sessions == 1
    # The exact upstream bug returns early from close_session() for an already
    # closed session, so the shim clears only that dead private reference.
    assert client.close_calls == 0


def test_closed_connector_uses_upstream_cleanup_before_recreation():
    install_fake_upstream_constants()
    client = FakeClient(
        [one_page()],
        session=FakeSession(closed=False, connector_closed=True),
    )

    result = asyncio.run(
        MODULE.async_fetch_historical_trips(client, {"vehicle_id": "vehicle-1"})
    )

    assert [item["id"] for item in result["trips"]] == ["a"]
    assert client.close_calls == 1
    assert client.created_sessions == 1


def test_closed_connector_race_retries_exactly_once():
    install_fake_upstream_constants()
    client = FakeClient([one_page()], fail_closed_once=True)

    result = asyncio.run(
        MODULE.async_fetch_historical_trips(client, {"vehicle_id": "vehicle-1"})
    )

    assert [item["id"] for item in result["trips"]] == ["a"]
    assert client.request_attempts == 2
    assert client.close_calls == 1
    assert client.created_sessions == 2


def test_shutting_down_client_is_not_resurrected():
    install_fake_upstream_constants()
    client = FakeClient([one_page()])
    client._shutting_down = True

    try:
        asyncio.run(
            MODULE.async_fetch_historical_trips(client, {"vehicle_id": "vehicle-1"})
        )
    except MODULE.HistoricalTripsTransportUnavailable as error:
        assert str(error) == "upstream_client_shutting_down"
    else:  # pragma: no cover - defensive assertion
        raise AssertionError("shutting-down upstream client was reused")
    assert client.request_attempts == 0
    assert client.created_sessions == 0


def test_generic_authenticated_get_reuses_upstream_query_and_headers():
    install_fake_upstream_constants()
    client = FakeClient([{"ok": True}])

    result = asyncio.run(
        MODULE.async_authenticated_get(
            client,
            {"vehicle_id": "vehicle-1"},
            "https://api.example/vehicles/{#vehicle_id#}/status",
            query={"pageSize": 1, "extension": "onboardCapabilities"},
        )
    )

    assert result == {"ok": True}
    query = parse_qs(urlsplit(client.urls[0]).query)
    assert query["client_id"] == ["resolved"]
    assert query["vehicle_id"] == ["vehicle-1"]
    assert query["pageSize"] == ["1"]
    assert query["extension"] == ["onboardCapabilities"]
    assert client.headers[0]["Authorization"] == "Bearer [filtered]"


def test_generic_authenticated_href_follows_server_url_unchanged():
    install_fake_upstream_constants()
    client = FakeClient([{"ok": True}])
    href = "https://api.example/trips?client_id=resolved&pageToken=opaque"

    result = asyncio.run(MODULE.async_authenticated_get_href(client, href))

    assert result == {"ok": True}
    assert client.urls == [href]
    assert client.headers[0]["Authorization"] == "Bearer [filtered]"


def test_unsupported_transport_is_explicit_and_does_not_create_auth():
    class UnsupportedClient:
        __module__ = "missing_upstream.client"

    assert not MODULE.historical_transport_available(UnsupportedClient())
    try:
        asyncio.run(MODULE.async_fetch_historical_trips(UnsupportedClient(), {}, since=None))
    except MODULE.HistoricalTripsTransportUnavailable as error:
        assert str(error) == "upstream_authenticated_trips_transport_unavailable"
    else:  # pragma: no cover - defensive assertion
        raise AssertionError("unsupported transport did not fail closed")


def test_retryable_transport_failure_classifier():
    class HttpError(RuntimeError):
        def __init__(self, status):
            super().__init__(f"HTTP {status}")
            self.status = status

    assert MODULE.historical_transport_retryable(RuntimeError("Request timeout"))
    assert MODULE.historical_transport_retryable(TimeoutError("timed out"))
    assert MODULE.historical_transport_retryable(ConnectionResetError("connection reset"))
    assert MODULE.historical_transport_retryable(HttpError(503))
    assert MODULE.historical_transport_retryable(HttpError(429))
    assert MODULE.historical_transport_retryable(
        MODULE.HistoricalTripsTransportUnavailable("upstream_client_shutting_down")
    )

    assert not MODULE.historical_transport_retryable(HttpError(401))
    assert not MODULE.historical_transport_retryable(HttpError(403))
    assert not MODULE.historical_transport_retryable(ValueError("malformed payload"))


def test_retry_state_machine_contract():
    assert MODULE.server_history_retry_allowed("upstream_vehicle_unavailable", False)
    assert MODULE.server_history_retry_allowed("sync_failed", True)
    assert not MODULE.server_history_retry_allowed("sync_failed", False)
    assert not MODULE.server_history_retry_allowed("unsupported_upstream_capability", True)
    assert not MODULE.server_history_retry_allowed("sync_succeeded", True)


def test_ssdp_like_last_trip_only_client_does_not_claim_historical_transport():
    """The SSDP develop client has get_last_trip, not PSA paginated history."""
    class LastTripOnlyClient:
        __module__ = "missing_upstream.ssdp.client"

        async def get_last_trip(self, vehicle):
            raise AssertionError("last-trip lookup is not historical transport")

    client = LastTripOnlyClient()
    assert not MODULE.historical_transport_available(client)
    assert MODULE.historical_transport_mode(client) is None
    try:
        asyncio.run(MODULE.async_fetch_historical_trips(client, {}))
    except MODULE.HistoricalTripsTransportUnavailable as error:
        assert str(error) == "upstream_authenticated_trips_transport_unavailable"
    else:
        raise AssertionError("last-trip-only client was treated as paginated history")


if __name__ == "__main__":
    test_ssdp_like_last_trip_only_client_does_not_claim_historical_transport()
    test_native_transport_is_preferred_and_paginates()
    test_native_transport_wins_over_legacy_private_helpers()
    test_since_pagination_dedupe_and_cycle_guard()
    test_history_since_is_utc_and_dst_safe()
    test_history_since_rejects_naive_timestamps()
    test_native_transport_receives_utc_z_even_for_non_utc_offset()
    test_legacy_transport_uses_same_canonical_utc_filter()
    test_stranded_closed_session_is_cleared_before_request()
    test_closed_connector_uses_upstream_cleanup_before_recreation()
    test_closed_connector_race_retries_exactly_once()
    test_shutting_down_client_is_not_resurrected()
    test_generic_authenticated_get_reuses_upstream_query_and_headers()
    test_generic_authenticated_href_follows_server_url_unchanged()
    test_unsupported_transport_is_explicit_and_does_not_create_auth()
    test_retryable_transport_failure_classifier()
    test_retry_state_machine_contract()
    print("SERVER_HISTORY_TRANSPORT_TEST=PASS")
