from app import thinkgear as tg


def test_raw_roundtrip():
    parser = tg.ThinkGearParser()
    out = parser.feed(tg.build_packet(tg.raw_payload(-1234)))
    assert out == [{"raw": -1234}]


def test_metrics_roundtrip():
    bands = {name: i * 1000 for i, name in enumerate(tg.BAND_NAMES)}
    out = tg.ThinkGearParser().feed(tg.build_packet(tg.metrics_payload(0, 55, 40, bands)))
    assert out[0]["poor_signal"] == 0
    assert out[0]["attention"] == 55
    assert out[0]["meditation"] == 40
    assert out[0]["bands"] == bands


def test_bytes_split_across_reads():
    data = tg.build_packet(tg.raw_payload(100)) + tg.build_packet(tg.raw_payload(-5))
    parser = tg.ThinkGearParser()
    results = []
    for b in data:  # um byte por vez
        results += parser.feed(bytes([b]))
    assert results == [{"raw": 100}, {"raw": -5}]


def test_bad_checksum_is_discarded_and_counted():
    pkt = bytearray(tg.build_packet(tg.raw_payload(7)))
    pkt[-1] ^= 0xFF
    parser = tg.ThinkGearParser()
    assert parser.feed(bytes(pkt) + tg.build_packet(tg.raw_payload(8))) == [{"raw": 8}]
    assert parser.checksum_errors == 1


def test_resync_after_garbage():
    garbage = b"\x01\x02\xaa\x03\xff"
    out = tg.ThinkGearParser().feed(garbage + tg.build_packet(tg.raw_payload(42)))
    assert out == [{"raw": 42}]
