"""Fontes de bytes: o headset real (porta serial Bluetooth) ou um simulador.

Ambos têm a mesma interface (open/read/close). O resto do agente não sabe qual está usando.
É isso que permite trocar de dispositivo ou testar sem hardware.
"""
from __future__ import annotations

import math
import random
import time
from typing import Protocol

from . import thinkgear as tg


class Transport(Protocol):
    def open(self) -> None: ...
    def read(self, size: int = 1024) -> bytes: ...
    def close(self) -> None: ...


class SerialTransport:
    """NeuroSky via Bluetooth SPP: o sistema operacional expõe uma porta serial.

    Windows: pareie o headset; em "Mais opções de Bluetooth > Portas COM" veja a porta de SAÍDA.
    Linux:   sudo rfcomm bind 0 <MAC_DO_HEADSET>  ->  /dev/rfcomm0
    """

    def __init__(self, port: str, baudrate: int):
        self.port = port
        self.baudrate = baudrate
        self._ser = None

    def open(self) -> None:
        import serial  # pyserial

        self._ser = serial.Serial(self.port, self.baudrate, timeout=1)

    def read(self, size: int = 1024) -> bytes:
        if self._ser is None:
            raise ConnectionError("porta serial não aberta")
        data = self._ser.read(1)  # bloqueia até 1 s (timeout); vazio = nada chegou
        waiting = self._ser.in_waiting
        if data and waiting:
            data += self._ser.read(min(waiting, size))
        return data

    def close(self) -> None:
        if self._ser is not None:
            try:
                self._ser.close()
            finally:
                self._ser = None


class SimulatedTransport:
    """Gera bytes ThinkGear reais, em tempo real, com um sinal sintético.

    O sinal alterna lentamente entre fases com mais alpha (~10 Hz) e mais beta (~20 Hz),
    para você ver o site mudar de cor. Também simula sensor solto e quedas de conexão.
    """

    def __init__(self, sample_rate: int, artifact_every_s: float = 0.0, disconnect_every_s: float = 0.0):
        self.fs = sample_rate
        self.artifact_every_s = artifact_every_s
        self.disconnect_every_s = disconnect_every_s
        self._t0 = 0.0
        self._sent = 0
        self._rng = random.Random()

    def open(self) -> None:
        self._t0 = time.monotonic()
        self._sent = 0

    def _in_artifact(self, t: float) -> bool:
        return self.artifact_every_s > 0 and t > 5 and (t % self.artifact_every_s) < 3.0

    def _sample(self, t: float) -> int:
        mix = 0.5 + 0.5 * math.sin(2 * math.pi * t / 40.0)  # ciclo de 40 s
        alpha = 60 * mix * math.sin(2 * math.pi * 10 * t)
        beta = 35 * (1 - mix) * math.sin(2 * math.pi * 20 * t + 0.3)
        theta = 20 * math.sin(2 * math.pi * 6 * t)
        noise = self._rng.gauss(0, 12)
        value = alpha + beta + theta + noise
        if self._in_artifact(t):
            value = self._rng.choice([-1, 1]) * self._rng.uniform(800, 2047)
        return int(max(-32768, min(32767, value)))

    def read(self, size: int = 1024) -> bytes:
        time.sleep(0.03)
        elapsed = time.monotonic() - self._t0
        if self.disconnect_every_s > 0 and elapsed > self.disconnect_every_s:
            raise ConnectionError("simulador: queda de conexão simulada")
        target = int(elapsed * self.fs)
        out = bytearray()
        while self._sent < target:
            t = self._sent / self.fs
            out += tg.build_packet(tg.raw_payload(self._sample(t)))
            self._sent += 1
            if self._sent % self.fs == 0:  # 1x por segundo, como o headset real
                poor = 200 if self._in_artifact(t) else 0
                bands = {name: self._rng.randint(1_000, 500_000) for name in tg.BAND_NAMES}
                out += tg.build_packet(tg.metrics_payload(
                    poor, self._rng.randint(20, 80), self._rng.randint(20, 80), bands))
        return bytes(out)

    def close(self) -> None:
        pass
