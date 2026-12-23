"""Parser do protocolo ThinkGear (NeuroSky).

Formato de um pacote:
    [0xAA] [0xAA] [PLENGTH] [PAYLOAD ... PLENGTH bytes] [CHECKSUM]

    CHECKSUM = (~soma(payload)) & 0xFF

Dentro do payload há uma sequência de linhas de dados:
    [EXCODE 0x55]* [CODE] [VLENGTH se CODE >= 0x80] [VALUE]

Códigos que usamos:
    0x02 POOR_SIGNAL   0 = contato bom ... 200 = sensor fora da pele
    0x04 ATTENTION     0-100 (algoritmo proprietário eSense — NÃO é emoção)
    0x05 MEDITATION    0-100 (algoritmo proprietário eSense — NÃO é emoção)
    0x16 BLINK         força da piscada
    0x80 RAW_WAVE      2 bytes, inteiro com sinal big-endian, 512 Hz
    0x83 ASIC_EEG_POWER 8 bandas x 3 bytes sem sinal (unidades arbitrárias)

Este módulo é puro (sem I/O): recebe bytes, devolve dicionários. Por isso é fácil de testar.
"""
from __future__ import annotations

SYNC = 0xAA
EXCODE = 0x55
MAX_PLENGTH = 169

CODE_POOR_SIGNAL = 0x02
CODE_ATTENTION = 0x04
CODE_MEDITATION = 0x05
CODE_BLINK = 0x16
CODE_RAW = 0x80
CODE_ASIC_EEG_POWER = 0x83

BAND_NAMES = (
    "delta", "theta", "low_alpha", "high_alpha",
    "low_beta", "high_beta", "low_gamma", "mid_gamma",
)


def checksum(payload: bytes) -> int:
    return (~sum(payload)) & 0xFF


def build_packet(payload: bytes) -> bytes:
    """Monta um pacote válido (usado pelo simulador e pelos testes)."""
    if len(payload) > MAX_PLENGTH:
        raise ValueError("payload grande demais")
    return bytes([SYNC, SYNC, len(payload)]) + payload + bytes([checksum(payload)])


def raw_payload(value: int) -> bytes:
    return bytes([CODE_RAW, 0x02]) + int(value).to_bytes(2, "big", signed=True)


def metrics_payload(poor_signal: int, attention: int, meditation: int, bands: dict[str, int]) -> bytes:
    asic = b"".join(int(bands[name]).to_bytes(3, "big") for name in BAND_NAMES)
    return (
        bytes([CODE_POOR_SIGNAL, poor_signal])
        + bytes([CODE_ASIC_EEG_POWER, 24]) + asic
        + bytes([CODE_ATTENTION, attention, CODE_MEDITATION, meditation])
    )


def parse_payload(payload: bytes) -> dict:
    result: dict = {}
    i, n = 0, len(payload)
    while i < n:
        excode = 0
        while i < n and payload[i] == EXCODE:
            excode += 1
            i += 1
        if i >= n:
            break
        code = payload[i]
        i += 1
        if code >= 0x80:
            if i >= n:
                break
            vlen = payload[i]
            i += 1
        else:
            vlen = 1
        value = payload[i:i + vlen]
        i += vlen
        if len(value) < vlen:
            break  # linha truncada: descarta o resto
        if excode:
            continue  # códigos estendidos: ignorados por enquanto

        if code == CODE_RAW and vlen == 2:
            result["raw"] = int.from_bytes(value, "big", signed=True)
        elif code == CODE_ASIC_EEG_POWER and vlen == 24:
            result["bands"] = {
                name: int.from_bytes(value[k * 3:k * 3 + 3], "big")
                for k, name in enumerate(BAND_NAMES)
            }
        elif code == CODE_POOR_SIGNAL:
            result["poor_signal"] = value[0]
        elif code == CODE_ATTENTION:
            result["attention"] = value[0]
        elif code == CODE_MEDITATION:
            result["meditation"] = value[0]
        elif code == CODE_BLINK:
            result["blink_strength"] = value[0]
    return result


class ThinkGearParser:
    """Máquina de estados incremental: os bytes podem chegar picados em qualquer ponto."""

    def __init__(self) -> None:
        self._buf = bytearray()
        self.packets_ok = 0
        self.checksum_errors = 0

    def feed(self, data: bytes) -> list[dict]:
        self._buf.extend(data)
        out: list[dict] = []
        buf = self._buf
        while True:
            start = buf.find(b"\xaa\xaa")
            if start < 0:
                # guarda um 0xAA final, que pode ser metade de um sync
                if buf[-1:] == b"\xaa":
                    del buf[:-1]
                else:
                    buf.clear()
                break
            if start > 0:
                del buf[:start]
            if len(buf) < 3:
                break
            plen = buf[2]
            if plen == SYNC:          # sync com 3 bytes 0xAA: avança um
                del buf[0]
                continue
            if plen > MAX_PLENGTH:    # comprimento inválido: ressincroniza
                del buf[:2]
                continue
            if len(buf) < 3 + plen + 1:
                break                 # pacote incompleto: espera mais bytes
            payload = bytes(buf[3:3 + plen])
            chk = buf[3 + plen]
            del buf[:4 + plen]
            if checksum(payload) != chk:
                self.checksum_errors += 1
                continue
            self.packets_ok += 1
            parsed = parse_payload(payload)
            if parsed:
                out.append(parsed)
        return out
