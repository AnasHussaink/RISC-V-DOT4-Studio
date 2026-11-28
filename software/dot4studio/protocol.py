"""DOT4 UART protocol constants and the host-side reference model.

PC   -> FPGA : A5 | A0 A1 A2 A3 | B0 B1 B2 B3        signed INT8 operands
FPGA -> PC   : 5A | STATUS | R0 R1 R2 R3             signed int32, little-endian
"""
import math

BAUD = 115200
TX_HEADER = 0xA5
RX_HEADER = 0x5A
RX_LEN = 6
RX_TIMEOUT_S = 1.5
DOT4_WORD = 0x0031028B                 # DOT4 x5, x2, x3  (custom-0 opcode)
FTDI_VID, FT2232H_PID = 0x0403, 0x6010  # Arty A7 on-board FT2232H USB bridge
WIRE_MS = (9 + 6) * 10 / BAUD * 1000    # 15 bytes x 10 bit-times (8N1) = theoretical line time
RESULT_MIN, RESULT_MAX = 4 * (-128 * 127), 4 * (-128 * -128)   # -65 024 … +65 536


def dot4(a, b) -> int:
    return sum(x * y for x, y in zip(a, b))


def packed(v) -> int:
    return sum((x & 0xFF) << (8 * i) for i, x in enumerate(v))


def hex32(v: int) -> str:
    return f'0x{v & 0xFFFFFFFF:08X}'


def signed_bits(v: int) -> int:
    return (v if v >= 0 else ~v).bit_length() + 1


def nice_ceiling(m: float) -> float:
    if m <= 0:
        return 1
    exp = 10 ** math.floor(math.log10(m))
    for f in (1, 1.5, 2, 3, 4, 5, 6, 8, 10):
        if f * exp >= m:
            return f * exp
    return 10 * exp


def fmt_tick(v: float) -> str:
    if v == 0:
        return '0'
    if abs(v) >= 1000:
        return f'{v / 1000:+g}k'
    return f'{v:+g}'


def directed_vectors():
    """Hand-picked corner cases: known demo values, INT8 extremes, one-hot lanes
    (catch byte-order / lane wiring faults) and cross-lane zeros (catch lane swaps)."""
    v = [
        ([1, 2, 3, 4], [5, 6, 7, 8]), ([-1, 2, -3, 4], [5, -6, 7, -8]),
        ([-1, 1, 127, -128], [-2, 3, 2, -1]), ([0] * 4, [0] * 4),
        ([127] * 4, [127] * 4), ([-128] * 4, [-128] * 4), ([-128] * 4, [127] * 4),
        ([127] * 4, [-128] * 4), ([1] * 4, [-1] * 4), ([-1] * 4, [-1] * 4),
        ([127, -128, 127, -128], [-128, 127, -128, 127]), ([1, 2, 4, 8], [1, 16, 32, 64]),
    ]
    for lane in range(4):
        for x, y in ((-128, -128), (127, -128), (-1, 1), (85, -86)):
            a, b = [0] * 4, [0] * 4
            a[lane], b[lane] = x, y
            v.append((a, b))
        a, b = [0] * 4, [0] * 4
        a[lane], b[(lane + 1) % 4] = 100, 100
        v.append((a, b))
    return v
