"""Offline tests of actual HTTP clients and their shared retry policy."""

import asyncio
from datetime import datetime, timezone
import importlib
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import AsyncMock, patch

PACKAGE = "_retry_tests"
ROOT = Path(__file__).resolve().parents[1] / "custom_components" / "speidel_braumeister"
pkg = types.ModuleType(PACKAGE)
pkg.__path__ = [str(ROOT)]
sys.modules[PACKAGE] = pkg
policy = importlib.import_module(f"{PACKAGE}.request_policy")
web = importlib.import_module(f"{PACKAGE}.web_auth")


def module(name, **attrs):
    obj = types.ModuleType(name)
    obj.__dict__.update(attrs)
    return obj


def payload():
    return ""


class Response:
    def __init__(self, status=200, headers=None, body=None):
        self.status = status
        self.headers = headers or {}
        self.body = body or payload()

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        pass

    async def text(self):
        return self.body


class Session:
    def __init__(self, status=429, headers=None):
        self.calls = 0
        self.status = status
        self.headers = headers

    def get(self, *args, **kwargs):
        self.calls += 1
        return Response(self.status, self.headers)

    post = get


class HeaderTests(unittest.TestCase):
    def test_seconds_dates_and_invalid_headers(self):
        now = datetime(2026, 10, 31, tzinfo=timezone.utc)
        for value, expected in [
            ("120", 120),
            (" 0 ", 0),
            ("Sat, 31 Oct 2026 00:02:00 GMT", 120),
            ("Fri, 30 Oct 2026 00:00:00 GMT", 0),
            ("-1", None),
            ("NaN", None),
            ("inf", None),
            ("1.5", None),
            ("", None),
            (None, None),
        ]:
            with self.subTest(value=value):
                self.assertEqual(policy.retry_after_seconds(value, now), expected)

    def test_backoff_cap(self):
        self.assertEqual([policy.error_delay(30, n) for n in range(1, 8)], [30, 60, 120, 240, 300, 300, 300])
        self.assertEqual(policy.error_delay(600, 8), 600)


class RequestTests(unittest.IsolatedAsyncioTestCase):
    async def test_429_503_cooldown_blocks_network_then_expires(self):
        for status in [429, 503, 500]:
            guard = policy.RequestPolicy()
            session = Session(status, {"Retry-After": "120"})
            for now in [100, 110, 219]:
                with patch.object(policy, "monotonic", return_value=now):
                    with self.assertRaises(policy.RetryLater) as caught:
                        async with guard.request(session.get, "test"):
                            pass
                    self.assertEqual(caught.exception.deadline, 220)
            self.assertEqual(session.calls, 1)
            session.status = 200
            with patch.object(policy, "monotonic", return_value=220):
                async with guard.request(session.get, "test"):
                    pass
            self.assertEqual(session.calls, 2)

    async def test_missing_or_invalid_header_uses_30_seconds(self):
        for value in [None, "bad"]:
            with patch.object(policy, "monotonic", return_value=100):
                with self.assertRaises(policy.RetryLater) as caught:
                    async with policy.RequestPolicy().request(Session(headers={"Retry-After": value}).get, "test"):
                        pass
                self.assertEqual(caught.exception.deadline, 130)

    async def test_transport_error_and_cancellation(self):
        def timeout(*args, **kwargs):
            raise TimeoutError()

        with self.assertRaises(policy.PollingError):
            async with policy.RequestPolicy().request(timeout, "test"):
                pass

        def cancel(*args, **kwargs):
            raise asyncio.CancelledError()

        with self.assertRaises(asyncio.CancelledError):
            async with policy.RequestPolicy().request(cancel, "test"):
                pass

    async def test_server_error_logged_at_debug_while_quiet(self):
        class Response:
            status = 500
            headers = {}

            async def __aenter__(self):
                return self

            async def __aexit__(self, *exc):
                return False

        for quiet, level in ((False, "WARNING"), (True, "DEBUG")):
            request_policy = policy.RequestPolicy()
            request_policy.quiet = quiet
            with self.subTest(quiet=quiet), self.assertLogs(policy._LOGGER, "DEBUG") as logs:
                with self.assertRaises(policy.RetryLater):
                    async with request_policy.request(lambda *a, **k: Response(), "https://x.invalid/a/b"):
                        pass
            self.assertEqual([r.levelname for r in logs.records], [level])

    async def test_repeated_transport_errors_do_not_start_or_escalate_cooldown(self):
        for error in (TimeoutError, policy.ClientError):
            request_policy = policy.RequestPolicy()
            def fail(*args, **kwargs):
                raise error()
            for _ in range(6):
                with self.assertRaises(policy.PollingError) as caught:
                    async with request_policy.request(fail, "test"):
                        pass
                self.assertNotIsInstance(caught.exception, policy.RetryLater)
                self.assertEqual(request_policy.failures, 0)
                self.assertEqual(request_policy.not_before, 0)

    async def test_all_web_paths_stop_on_overload(self):
        # Includes metadata and login, not just the fast status endpoint.
        for operation in ["login", "status", "metadata", "device_recipes", "account_recipes"]:
            session = Session()
            client = web.SpeidelWebAuth("", "", session)
            client.ensure_logged_in = AsyncMock(return_value=True)
            client._metadata_due = client._recipes_due = float("inf")
            with self.subTest(operation=operation):
                with self.assertRaises(policy.RetryLater):
                    if operation == "login":
                        await client.login()
                    elif operation == "status":
                        await client.get_device_status("TEST.123")
                    elif operation == "metadata":
                        await client._fetch_device_info_json(["TEST", "123"])
                    elif operation == "device_recipes":
                        await client._fetch_device_recipes("TEST")
                    else:
                        await client._fetch_account_recipes()
                self.assertEqual(session.calls, 1)


def load_real_api():
    """The actual api.py with stubbed data models (no Pydantic/HA needed; parsing isn't reached)."""
    models = module(
        "models",
        **{name: object for name in ["AuthResponse", "OnOffStatus", "ProcessStatus"]},
        ConnectionStatus=types.SimpleNamespace(OFFLINE="offline"),
        DeviceDataResult=lambda **kw: types.SimpleNamespace(**kw),
    )
    const = module("const", API_BASE_URL="https://example.invalid", WEB_API_BASE_URL="https://example.invalid")
    spec = importlib.util.spec_from_file_location(f"{PACKAGE}.real_api_test", ROOT / "api.py")
    api = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, {f"{PACKAGE}.models": models, f"{PACKAGE}.const": const}):
        spec.loader.exec_module(api)
    return api


class FallbackClientTests(unittest.IsolatedAsyncioTestCase):
    async def test_legacy_xhr_stops_on_429(self):
        legacy = importlib.import_module(f"{PACKAGE}.xhr_client")
        session = Session()
        client = legacy.SpeidelXHRClient("", "", session)
        client.ensure_logged_in = AsyncMock(return_value=True)
        with self.assertRaises(policy.RetryLater):
            await client.get_device_status("TEST.123")
        self.assertEqual(session.calls, 1)

    async def test_cloud_auth_and_get_stop_on_503(self):
        api = load_real_api()
        for operation in ["auth", "get", "web", "fallback"]:
            session = Session(503, {"Retry-After": "120"})
            client = api.SpeidelBraumeisterAPI("", "", session)
            client.ensure_authenticated = AsyncMock()
            with self.subTest(operation=operation):
                with self.assertRaises(policy.RetryLater):
                    if operation == "auth":
                        await client.authenticate()
                    elif operation == "get":
                        await client._request("GET", "/status")
                    elif operation == "web":
                        await client._get_device_status_web("TEST.123")
                    else:
                        client._get_xhr_client = lambda: types.SimpleNamespace(
                            get_device_status=AsyncMock(side_effect=policy.RetryLater(1000))
                        )
                        client._get_device_status_web = AsyncMock()
                        client._get_device_status_cloud = AsyncMock()
                        await client.get_latest_data("TEST")
                if operation == "fallback":
                    client._get_device_status_web.assert_not_awaited()
                    client._get_device_status_cloud.assert_not_awaited()
                    self.assertEqual(session.calls, 0)
                else:
                    self.assertEqual(session.calls, 1)


    async def test_legacy_fallback_warns_once_per_source(self):
        """A legacy source that delivers data is logged once, as a removal candidate."""
        api = load_real_api()
        client = api.SpeidelBraumeisterAPI("", "", Session())

        def parsed(data, result):
            result.temperature = data["temperature"]
            return result

        client._get_xhr_client = lambda: types.SimpleNamespace(
            get_device_status=AsyncMock(return_value={"temperature": 52.0})
        )
        client._parse_xhr_data = parsed
        with self.assertLogs(api._LOGGER, "WARNING") as logs:
            for _ in range(3):
                self.assertEqual((await client.get_latest_data("TEST")).data_source, "xhr")
            api._LOGGER.warning("end")
        legacy = [line for line in logs.output if "legacy 'xhr' fallback" in line]
        self.assertEqual(len(legacy), 1)

def load_coordinator(package, root):
    import importlib
    import sys
    import types
    from unittest.mock import patch

    def mod(name, **attrs):
        result = types.ModuleType(name)
        result.__dict__.update(attrs)
        return result

    class Base:
        def __class_getitem__(cls, key):
            return cls

        def __init__(self, *args, update_interval=None, **kwargs):
            self.update_interval = update_interval
            self.hass = None
            self.data = None

    class UpdateFailed(RuntimeError):
        """Home Assistant's UpdateFailed takes translation keyword arguments."""

        def __init__(self, *args, **kwargs):
            super().__init__(*args)
            self.kwargs = kwargs

    stubs = {
        "homeassistant.util": mod("util", dt=types.SimpleNamespace(now=lambda: datetime.now(timezone.utc))),
        "homeassistant.core": mod("core", HomeAssistant=object, callback=lambda fn: fn),
        "homeassistant.exceptions": mod("exceptions", ConfigEntryAuthFailed=type("AuthFailed", (Exception,), {})),
        "homeassistant.helpers.aiohttp_client": mod("aiohttp", async_get_clientsession=lambda hass: None),
        "homeassistant.helpers.update_coordinator": mod(
            "coordinator", DataUpdateCoordinator=Base, UpdateFailed=UpdateFailed
        ),
        f"{package}.const": mod(
            "const", BRIDGE_MAX_AGE=10, BRIDGE_STATUS_URL="http://localhost", LOCAL_SCAN_INTERVAL=5, DEFAULT_SCAN_INTERVAL=30,
            DOMAIN="speidel_braumeister",
        ),
        f"{package}.api": mod(
            "api",
            SpeidelBraumeisterAPI=object,
            SpeidelAuthError=type("AuthError", (Exception,), {}),
            SpeidelApiError=type("ApiError", (Exception,), {}),
            SpeidelPaymentRequiredError=type("PaymentError", (Exception,), {}),
        ),
    }
    with patch.dict(sys.modules, stubs):
        return importlib.import_module(f"{package}.coordinator")


class CoordinatorTests(unittest.IsolatedAsyncioTestCase):
    async def test_timeseries_transport_failure_stops_fallback_without_delaying_next_tick(self):
        coordinator = load_coordinator(PACKAGE, ROOT)
        api = types.SimpleNamespace(get_timeseries=AsyncMock(side_effect=policy.PollingError("timeout")),
                                    get_latest_data=AsyncMock())
        obj = coordinator.SpeidelBraumeisterDataCoordinator(None, api, "TEST")
        obj._fetch_bridge = AsyncMock(return_value=None)
        for _ in range(2):
            with self.assertRaises(RuntimeError):
                await obj._async_update_data()
        self.assertEqual(api.get_timeseries.await_count, 2)
        api.get_latest_data.assert_not_awaited()

    async def test_no_fallback_after_retry_later(self):
        coordinator = load_coordinator(PACKAGE, ROOT)
        api = types.SimpleNamespace(get_latest_data=AsyncMock())
        obj = coordinator.SpeidelBraumeisterDataCoordinator(None, api, "TEST")
        obj._fetch_bridge = AsyncMock(return_value=None)
        obj.web_auth = types.SimpleNamespace(get_device_status=AsyncMock(side_effect=policy.RetryLater(1000)))
        with self.assertRaises(RuntimeError):
            await obj._async_update_data()
        api.get_latest_data.assert_not_awaited()
        self.assertEqual(obj.update_interval.total_seconds(), 30)

    async def test_device_known_to_bridge_is_offline_during_cloud_cooldown(self):
        """Switched-off device: the entry starts as offline instead of 'not ready'."""
        coordinator = load_coordinator(PACKAGE, ROOT)
        api = types.SimpleNamespace(get_timeseries=AsyncMock(side_effect=policy.RetryLater(1000)),
                                    get_latest_data=AsyncMock(side_effect=policy.RetryLater(1000)))
        obj = coordinator.SpeidelBraumeisterDataCoordinator(None, api, "TEST")

        async def stale_bridge():
            obj._bridge_knows_device = True
            return None

        obj._fetch_bridge = stale_bridge
        for web_auth in (types.SimpleNamespace(get_device_status=AsyncMock(side_effect=policy.RetryLater(1000))), None):
            obj.web_auth = web_auth
            obj._cloud_retry_at = 0.0
            result = await obj._async_update_data()
            self.assertEqual(result["connection_status"], "offline")
            self.assertEqual(result["data_source"], "bridge")

    async def test_cloud_errors_quiet_only_while_bridge_device_is_off(self):
        """Server errors are expected only while a device known to the Bridge sends nothing."""
        coordinator = load_coordinator(PACKAGE, ROOT)
        request_policy = policy.RequestPolicy()
        api = types.SimpleNamespace(request_policy=request_policy,
                                    get_timeseries=AsyncMock(side_effect=policy.RetryLater(1000)),
                                    get_latest_data=AsyncMock(side_effect=policy.RetryLater(1000)))
        obj = coordinator.SpeidelBraumeisterDataCoordinator(None, api, "TEST")
        obj._add_web_texts = AsyncMock()
        for knows, data, quiet in (
            (True, None, True),
            (True, {"temperature": 50.0}, False),
            (False, None, False),
        ):
            async def bridge(knows=knows, data=data):
                obj._bridge_knows_device = knows
                return data

            obj._fetch_bridge = bridge
            obj._cloud_retry_at = 0.0
            with self.subTest(knows=knows, data=data):
                try:
                    await obj._async_update_data()
                except Exception:
                    pass  # unknown device during cloud pause: update fails, as before
                self.assertIs(request_policy.quiet, quiet)

    async def test_stale_bridge_flag_from_status(self):
        coordinator = load_coordinator(PACKAGE, ROOT)
        obj = coordinator.SpeidelBraumeisterDataCoordinator(None, None, "ABC.1")

        class Response:
            status = 200

            def __init__(self, body):
                self.body = body

            async def json(self):
                return self.body

            async def __aenter__(self):
                return self

            async def __aexit__(self, *exc):
                return False

        for devices, known in (
            ([{"device_id": "abc", "bm_stat": "x", "bm_stat_received": 0}], True),
            ([{"device_id": "other", "bm_stat": "x", "bm_stat_received": 0}], False),
            # After a Bridge restart only the recipe list is restored, not the last status
            ([{"device_id": "abc", "rz": "0X45X45X15X0X0X0X0X0X0X0X0X70X103X60X0X0X0X0X0.Test", "rz_received": 1}], True),
            ([{"device_id": "abc", "rz_received": 1}], False),
            ([], False),
        ):
            session = types.SimpleNamespace(get=lambda *a, body={"now": 1000, "devices": devices}, **k: Response(body))
            with patch.object(coordinator, "async_get_clientsession", lambda hass: session):
                self.assertIsNone(await obj._fetch_bridge())
            self.assertIs(obj._bridge_knows_device, known)

    async def test_short_bridge_outage_keeps_device_known(self):
        """A single Bridge timeout must not turn a switched-off device into an update failure."""
        coordinator = load_coordinator(PACKAGE, ROOT)
        obj = coordinator.SpeidelBraumeisterDataCoordinator(None, None, "ABC.1")

        class Response:
            status = 200

            async def json(self):
                return {"now": 1000, "devices": [{"device_id": "abc", "bm_stat": "x", "bm_stat_received": 0}]}

            async def __aenter__(self):
                return self

            async def __aexit__(self, *exc):
                return False

        def timeout(*args, **kwargs):
            raise asyncio.TimeoutError()

        ok = types.SimpleNamespace(get=lambda *a, **k: Response())
        down = types.SimpleNamespace(get=timeout)
        for session, known in ((ok, True), (down, True), (down, True), (ok, True),
                               (down, True), (down, True), (down, False), (ok, True)):
            with patch.object(coordinator, "async_get_clientsession", lambda hass, s=session: s):
                self.assertIsNone(await obj._fetch_bridge())
            self.assertIs(obj._bridge_knows_device, known)

    async def test_bridge_stays_live_during_cloud_cooldown(self):
        coordinator = load_coordinator(PACKAGE, ROOT)
        obj = coordinator.SpeidelBraumeisterDataCoordinator(None, None, "TEST")
        obj._fetch_bridge = AsyncMock(
            return_value={
                "temperature": 63.0,
                "target_temperature": 63.0,
                "current_step": "1. Rast",
                "process_status": "running",
                "device_mode": "automatic",
            }
        )
        obj.web_auth = types.SimpleNamespace(get_device_info=AsyncMock(side_effect=policy.RetryLater(1000)))
        result = await obj._async_update_data()
        self.assertEqual(result["data_source"], "bridge")
        self.assertEqual(result["temperature"], 63.0)
        self.assertEqual(obj.update_interval.total_seconds(), 30)
