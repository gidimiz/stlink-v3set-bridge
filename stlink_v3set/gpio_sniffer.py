"""Decode best-effort host-polled GPIO samples. No instrument dependencies."""
from bisect import bisect_left


def decode(protocol, samples, rate=0, mode=0, limit=100, capture_miso=True):
    events = []
    total = 0

    def emit(**event):
        nonlocal total
        total += 1
        if len(events) < limit:
            events.append(event)

    def bit(value, pin):
        return (value >> pin) & 1

    if protocol == "raw":
        return {"events": [], "truncated": False}

    if protocol == "spi":
        selected = False
        words = []
        mosi = miso = bits = 0
        ambiguous = False
        cpol, cpha = mode >> 1, mode & 1
        start = 0
        for (old_t, old), (t, new) in zip(samples, samples[1:]):
            edge = (old_t + t) // 2
            if bit(old, 3) and not bit(new, 3):
                selected, start = True, edge
                words, mosi, miso, bits = [], 0, 0, 0
                ambiguous = bit(old, 0) != bit(new, 0)
            elif not bit(old, 3) and bit(new, 3):
                if selected:
                    emit(kind="spi", start_ns=start, end_ns=edge, words=words,
                         partial_bits=bits, uncertain=ambiguous)
                selected = False
            if selected and not bit(new, 3) and bit(old, 0) != bit(new, 0):
                leading = bit(new, 0) != cpol
                if leading == (cpha == 0):
                    if bit(old, 1) != bit(new, 1) or (
                            capture_miso and bit(old, 2) != bit(new, 2)):
                        ambiguous = True
                    mosi = (mosi << 1) | bit(new, 1)
                    miso = (miso << 1) | bit(new, 2)
                    bits += 1
                    if bits == 8:
                        words.append({"mosi": f"{mosi:02X}",
                                      "miso": f"{miso:02X}" if capture_miso else None})
                        mosi = miso = bits = 0
        if selected:
            emit(kind="spi_incomplete", start_ns=start, words=words, partial_bits=bits,
                 uncertain=True)

    elif protocol == "i2c":
        active = False
        uncertain = False
        bits = value = index = 0
        for (old_t, old), (t, new) in zip(samples, samples[1:]):
            edge = (old_t + t) // 2
            scl0, scl1 = bit(old, 0), bit(new, 0)
            sda0, sda1 = bit(old, 1), bit(new, 1)
            if scl0 and scl1 and sda0 != sda1:
                if sda1 == 0:
                    emit(kind="restart" if active else "start", time_ns=edge)
                    active, bits, value, index = True, 0, 0, 0
                    uncertain = False
                else:
                    if active:
                        emit(kind="stop", time_ns=edge, partial_bits=bits)
                    active, bits, value = False, 0, 0
            elif active and not scl0 and scl1:
                uncertain = uncertain or sda0 != sda1
                if bits < 8:
                    value = (value << 1) | sda1
                    bits += 1
                else:
                    emit(kind="i2c_byte", time_ns=edge, index=index,
                         value_hex=f"{value:02X}", ack=(sda1 == 0),
                         uncertain=uncertain or sda0 != sda1)
                    bits, value, index = 0, 0, index + 1
                    uncertain = False

    elif protocol == "uart":
        times = [s[0] for s in samples]
        period = 1e9 / rate

        def nearest(target):
            i = bisect_left(times, target)
            candidates = [j for j in (i - 1, i) if 0 <= j < len(times)]
            return min(candidates, key=lambda j: abs(times[j] - target))

        i = 1
        while i < len(samples):
            if bit(samples[i - 1][1], 0) and not bit(samples[i][1], 0):
                start = (times[i - 1] + times[i]) / 2
                end = start + 10 * period
                if end > times[-1]:
                    break
                indexes = [nearest(start + (n + 0.5) * period) for n in range(10)]
                last = bisect_left(times, end)
                gaps = [times[j] - times[j - 1] for j in range(i, min(last + 1, len(times)))]
                uncertain = (not gaps or max(gaps) > period / 2 or
                             any(abs(times[j] - (start + (n + 0.5) * period)) > period / 4
                                 for n, j in enumerate(indexes)))
                levels = [bit(samples[j][1], 0) for j in indexes]
                if levels[0] == 0:
                    value = sum(levels[n + 1] << n for n in range(8))
                    emit(kind="uart_8n1", start_ns=round(start), value_hex=f"{value:02X}",
                         framing_error=not bool(levels[9]), uncertain=uncertain)
                i = max(i + 1, last)
            else:
                i += 1

    elif protocol in ("pwm", "pulse"):
        rising = falling = None
        for (old_t, old), (t, new) in zip(samples, samples[1:]):
            if bit(old, 0) == bit(new, 0):
                continue
            edge = (old_t + t) // 2
            if protocol == "pulse":
                if rising is not None:
                    emit(kind="pulse", level=0, start_ns=rising, width_ns=edge - rising)
                    rising = None
                if falling is not None:
                    emit(kind="pulse", level=1, start_ns=falling, width_ns=edge - falling)
                    falling = None
                if bit(new, 0):
                    falling = edge
                else:
                    rising = edge
            elif bit(new, 0):
                if rising is not None and falling is not None:
                    period = edge - rising
                    high = falling - rising
                    if period > 0:
                        emit(kind="pwm", start_ns=rising, period_ns=period,
                             high_ns=high, frequency_hz=1e9 / period,
                             duty=high / period)
                rising, falling = edge, None
            elif rising is not None:
                falling = edge
    else:
        raise ValueError("Unsupported protocol")
    return {"events": events, "event_count": total, "truncated": total > limit}
