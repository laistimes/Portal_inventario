import asyncio
import json
import pytest
import httpx
from fastapi import HTTPException
from fastapi.testclient import TestClient
import app as portal
import auth
import printer_reports
from cache import DeviceCache
from connectors import intune, vicarius, signals
from settings import validate_configuration


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("USE_MOCK_DATA", "true")
    with TestClient(portal.app) as c:
        yield c
    portal.app.dependency_overrides.clear()


def test_demo_end_to_end(client):
    assert client.get("/api/health").json()["status"] == "ok"
    devices = client.get("/api/devices").json()
    assert len(devices) >= 6
    assert all(d["inventory_data_status"] == "mock" for d in devices)
    alerts = client.get("/api/alerts").json()
    assert alerts and all(a["data_status"] == "simulado" for a in alerts)
    assert client.get("/api/me").json()["can_operate"]
    device_id = devices[0]["id"]
    assert client.post(f"/api/devices/{device_id}/actions/sync").json()["status"] == "simulado"
    assert client.post(f"/api/devices/{device_id}/actions/remediation").status_code == 501
    assert client.post("/api/refresh").status_code == 200
    snapshot = json.loads(portal._snapshot_payload(portal.device_cache)[6:])
    assert snapshot["mode"] == "demo" and snapshot["sourceError"] is None


def test_demo_never_calls_vendor_even_with_credentials(client, monkeypatch):
    monkeypatch.setenv("INTUNE_CLIENT_SECRET", "dummy")
    monkeypatch.setenv("VICARIUS_API_KEY", "dummy")
    def unexpected(*args, **kwargs):
        raise AssertionError("External request in demo")
    monkeypatch.setattr(intune, "_get_access_token", unexpected)
    monkeypatch.setattr(vicarius, "_fetch_from_api", unexpected)
    assert client.post("/api/refresh").status_code == 200


def test_production_does_not_fallback_to_fixtures(monkeypatch):
    monkeypatch.setenv("USE_MOCK_DATA", "false")
    monkeypatch.delenv("INTUNE_CLIENT_SECRET", raising=False)
    assert intune._use_mock() is False
    assert vicarius._use_mock() is False
    assert signals.get_alert_signals("anything") == {}
    assert signals.get_printers() == []
    monkeypatch.setenv("VICARIUS_ENABLED", "false")
    assert vicarius.get_assets() == []
    with pytest.raises(RuntimeError):
        validate_configuration()


def test_auth_missing_config_fails_closed(monkeypatch):
    monkeypatch.setenv("USE_MOCK_DATA", "false")
    monkeypatch.setattr(auth, "AUTH_TENANT_ID", "")
    with pytest.raises(HTTPException) as exc:
        auth.require_user("")
    assert exc.value.status_code == 503


def test_operator_permissions(monkeypatch):
    monkeypatch.setenv("AUTH_OPERATOR_GROUP_ID", "operators")
    with pytest.raises(HTTPException) as exc:
        auth.require_operator({"sub": "viewer", "groups": ["viewers"]})
    assert exc.value.status_code == 403
    assert auth.require_operator({"sub": "operator", "groups": ["operators"]})["sub"] == "operator"


def test_viewer_can_read_but_cannot_operate(client, monkeypatch):
    monkeypatch.setenv("AUTH_OPERATOR_GROUP_ID", "operators")
    portal.app.dependency_overrides[auth.require_user] = lambda: {"sub": "reader", "groups": ["readers"]}
    assert client.get("/api/devices").status_code == 200
    assert client.get("/api/me").json()["can_operate"] is False
    device_id = client.get("/api/devices").json()[0]["id"]
    assert client.post(f"/api/devices/{device_id}/actions/sync").status_code == 403
    assert client.post("/api/refresh").status_code == 403


def test_vendor_failure_not_success(client, monkeypatch):
    def fail(*args):
        raise httpx.ConnectError("unavailable")
    monkeypatch.setattr(intune, "sync_device", fail)
    device_id = client.get("/api/devices").json()[0]["id"]
    assert client.post(f"/api/devices/{device_id}/actions/sync").status_code == 502
    monkeypatch.setattr(portal.device_cache, "_build_devices_fn", fail)
    assert client.post("/api/refresh").status_code == 503
    assert client.get("/api/health").json()["status"] == "degraded"
    assert client.get("/api/devices").json()  # preserves last known good snapshot


def test_report_validation_and_production_block(client, monkeypatch, tmp_path):
    monkeypatch.setattr(portal, "PRINTER_REPORT_API_KEY", "x" * 32)
    monkeypatch.setattr(printer_reports, "STORE_FILE", tmp_path / "reports.db")
    headers = {"Authorization": "Bearer " + "x" * 32}
    payload = {"deviceName": "PC-1", "collectedAt": "2026-01-01T00:00:00Z",
               "printers": [{"name": "Printer", "portName": "IP_1", "isCorporate": False}]}
    assert client.post("/api/devices/report-printers", json=payload).status_code == 401
    assert client.post("/api/devices/report-printers", json=payload, headers=headers).status_code == 200
    bad = dict(payload, printers=[{"driver": "missing name"}])
    assert client.post("/api/devices/report-printers", json=bad, headers=headers).status_code == 422
    monkeypatch.setenv("USE_MOCK_DATA", "false")
    assert printer_reports.get_installed_printers("PC-1")[0]["port_name"] == "IP_1"
    assert client.post("/api/devices/report-printers", json=payload, headers=headers).status_code == 501


def test_printer_store_rejects_older_report(monkeypatch, tmp_path):
    monkeypatch.setenv("USE_MOCK_DATA", "false")
    monkeypatch.setattr(printer_reports, "STORE_FILE", tmp_path / "reports.db")
    printer_reports.save_report("PC", [{"name": "new"}], "2026-10-09T12:00:00+00:00")
    printer_reports.save_report("PC", [{"name": "old"}], "2026-10-08T12:00:00+00:00")
    assert printer_reports.get_installed_printers("pc") == [{"name": "new"}]


def test_refresh_failure_recovery_and_serialization():
    async def scenario():
        calls = 0
        def build():
            nonlocal calls
            calls += 1
            if calls == 1:
                raise RuntimeError("source offline")
            return ["device"]
        cache = DeviceCache(build, lambda devices: [])
        assert await cache.refresh_once() is False
        assert cache.last_error and cache.updated_at is None
        assert await cache.refresh_once() is True
        assert cache.last_error is None and cache.devices == ["device"]
        await asyncio.gather(cache.refresh_once(), cache.refresh_once())
        assert calls == 4 and cache.version == 4
    asyncio.run(scenario())
