from datetime import datetime, timezone, timedelta
import pytest
from models import Device, Printer
from alerts import evaluate_device_alerts, evaluate_printer_alerts

NOW = datetime(2026, 10, 9, 12, tzinfo=timezone.utc)


def rules(**values):
    device = Device(id="test", name="test", signal_data_status="mock", **values)
    return {a.rule_id: a for a in evaluate_device_alerts(device, NOW)}


@pytest.mark.parametrize("seconds,expected", [(1799, False), (1800, False), (1801, True)])
def test_offline_boundary(seconds, expected):
    result = rules(online=False, last_seen=(NOW - timedelta(seconds=seconds)).isoformat())
    assert ("offline" in result) is expected


@pytest.mark.parametrize("timestamp", [None, "invalid", "2026-10-09T11:00:00", "2026-10-10T12:00:00Z"])
def test_offline_requires_valid_past_timestamp(timestamp):
    assert "offline" not in rules(online=False, last_seen=timestamp)


@pytest.mark.parametrize("duration,age,expected", [(None, 0, False), (599, 0, False), (600, 0, True), (900, 121, False)])
def test_cpu_requires_measured_duration_and_fresh_data(duration, age, expected):
    result = rules(cpu_percent=95, cpu_high_duration_seconds=duration,
                   telemetry_collected_at=(NOW - timedelta(seconds=age)).isoformat())
    assert ("cpu_alta" in result) is expected


def test_mock_never_labeled_real():
    result = rules(os="Windows", bitlocker_status="disabled", total_storage_gb=100,
                   free_storage_gb=5, inventory_data_status="mock")
    assert result
    assert all(a.data_status == "simulado" and a.action == "exibir_no_painel" for a in result.values())


def test_real_disk_and_unavailable_signal():
    device = Device(id="a", name="a", total_storage_gb=100, free_storage_gb=5,
                    inventory_data_status="real", os="Windows", bitlocker_status="disabled")
    result = evaluate_device_alerts(device, NOW)
    assert [a.rule_id for a in result] == ["disco_baixo"]
    assert result[0].data_status == "disponivel"


def test_printer_mock():
    result = evaluate_printer_alerts(Printer(id="p", name="p", toner_ok=False, data_status="mock"))
    assert result[0].data_status == "simulado"
