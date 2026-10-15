"""
Cache em memoria de devices/alertas, atualizado por um scheduler em
background.

Por que existe: sem isso, toda chamada a /api/devices dispararia de novo
uma chamada ao Graph + Vicarius (lento, e arrisca rate limit se o
frontend ficar dando refresh). Com o cache, o refresh acontece sozinho a
cada REFRESH_INTERVAL_SECONDS e as rotas so leem o resultado mais
recente -- resposta instantanea.

Tambem e a base do "quase tempo real": o endpoint /api/stream (SSE, ver
app.py) fica esperando em wait_for_update() e acorda no instante em que
um refresh novo termina, em vez de ficar em polling.
"""

import asyncio
import logging
import os
import time

logger = logging.getLogger(__name__)

REFRESH_INTERVAL_SECONDS = float(os.getenv("REFRESH_INTERVAL_SECONDS", "20"))


class DeviceCache:
    def __init__(self, build_devices_fn, build_alerts_fn):
        self._build_devices_fn = build_devices_fn
        self._build_alerts_fn = build_alerts_fn
        self.devices: list = []
        self.alerts: list = []
        self.updated_at: float | None = None
        self.version = 0
        self._condition = asyncio.Condition()
        self._refresh_lock = asyncio.Lock()
        self.last_error: str | None = None
        self._task: asyncio.Task | None = None

    async def refresh_once(self) -> bool:
        async with self._refresh_lock:
            try:
                devices = await asyncio.to_thread(self._build_devices_fn)
                alerts = await asyncio.to_thread(self._build_alerts_fn, devices)
            except Exception:
                logger.exception("Falha ao atualizar fontes")
                async with self._condition:
                    self.last_error = "Falha ao consultar fontes; dados podem estar desatualizados"
                    self.version += 1
                    self._condition.notify_all()
                return False
            async with self._condition:
                self.devices = devices
                self.alerts = alerts
                self.updated_at = time.time()
                self.last_error = None
                self.version += 1
                self._condition.notify_all()
            return True

    async def _loop(self) -> None:
        while True:
            try:
                await self.refresh_once()
            except Exception:
                logger.exception("Falha ao atualizar cache de dispositivos")
            await asyncio.sleep(REFRESH_INTERVAL_SECONDS)

    def start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    async def wait_for_update(self, since_version: int, timeout: float = 25.0) -> int:
        """Bloqueia ate haver uma versao mais nova que since_version, ou ate o timeout (usado como heartbeat do SSE)."""
        async with self._condition:
            if self.version > since_version:
                return self.version
            try:
                await asyncio.wait_for(self._condition.wait(), timeout=timeout)
            except asyncio.TimeoutError:
                pass
            return self.version

    def find_device(self, device_id: str):
        for d in self.devices:
            if d.id == device_id:
                return d
        return None
