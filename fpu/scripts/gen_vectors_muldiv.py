#!/usr/bin/env python3
"""Generate self-checking vectors for fp_mul / fp_div (same format as gen_vectors.py).

Output line format:  <a:8hex> <b:8hex> <expected:8hex> <flags:1hex>
flags = {invalid, overflow, underflow, inexact}
"""
import random
from gen_vectors import OUT, QNAN, INF, DIRECTED, decode, is_snan, round_f32


def _zero(kind, val):
    return kind == "finite" and val == 0


def ref_mul(ab, bb):
    ka, sa, va = decode(ab)
    kb, sb, vb = decode(bb)
    sign = sa ^ sb
    if ka == "nan" or kb == "nan":
        return QNAN, (int(is_snan(ab) or is_snan(bb)), 0, 0, 0)
    za, zb = _zero(ka, va), _zero(kb, vb)
    if (ka == "inf" and zb) or (kb == "inf" and za):
        return QNAN, (1, 0, 0, 0)                      # inf * 0
    if ka == "inf" or kb == "inf":
        return (sign << 31) | INF, (0, 0, 0, 0)
    if za or zb:
        return sign << 31, (0, 0, 0, 0)
    return round_f32(va * vb)


def ref_div(ab, bb):
    ka, sa, va = decode(ab)
    kb, sb, vb = decode(bb)
    sign = sa ^ sb
    if ka == "nan" or kb == "nan":
        return QNAN, (int(is_snan(ab) or is_snan(bb)), 0, 0, 0)
    za, zb = _zero(ka, va), _zero(kb, vb)
    if (ka == "inf" and kb == "inf") or (za and zb):
        return QNAN, (1, 0, 0, 0)                      # inf/inf, 0/0
    if ka == "inf":
        return (sign << 31) | INF, (0, 0, 0, 0)
    if kb == "inf":
        return sign << 31, (0, 0, 0, 0)
    if zb:                                             # x/0 -> inf (no div-by-zero flag yet)
        return (sign << 31) | INF, (0, 0, 0, 0)
    if za:
        return sign << 31, (0, 0, 0, 0)
    return round_f32(va / vb)


def _clamp(x):
    return min(254, max(1, x))


def _num(rng, e):
    return (rng.getrandbits(1) << 31) | (_clamp(e) << 23) | rng.getrandbits(23)


def build_pairs(op):
    pairs = set()
    for a in DIRECTED:
        for b in DIRECTED:
            pairs.add((a, b))
    if op == "mul":
        pairs.update([(0x3F800800, 0x3F800800), (0x3F800800, 0xBF800800),
                      (0x7F7FFFFF, 0x40000000), (0x00800000, 0x3F000000),
                      (0x00000001, 0x3F000000), (0x007FFFFF, 0x3F800001)])
    else:
        pairs.update([(0x3F800000, 0x40400000), (0x3F800000, 0x3F800001),
                      (0x7F7FFFFF, 0x3F000000), (0x00800000, 0x40000000),
                      (0x00000001, 0x40000000), (0x40490FDB, 0x40490FDB)])

    rng = random.Random(20261118)
    for _ in range(2000):
        pairs.add((rng.getrandbits(32), rng.getrandbits(32)))

    for target in list(range(-6, 8)) + list(range(248, 262)):
        for _ in range(150):
            ea = rng.randint(1, 254)
            eb = (target + 127 - ea) if op == "mul" else (ea + 127 - target)
            pairs.add((_num(rng, ea), _num(rng, eb)))

    for _ in range(2500):
        ea = rng.randint(64, 190)
        eb = rng.randint(64, 190)
        pairs.add((_num(rng, ea), _num(rng, eb)))

    for _ in range(1200):
        a = (rng.getrandbits(1) << 31) | rng.randint(0, 0x7FFFFF)
        b = _num(rng, rng.randint(100, 154)) if rng.random() < 0.5 \
            else (rng.getrandbits(1) << 31) | rng.randint(0, 0x7FFFFF)
        pairs.add((a, b))
        pairs.add((b, a))
    return sorted(pairs)


def write_vectors(path, pairs, ref):
    lines = []
    for a, b in pairs:
        y, fl = ref(a, b)
        f = (fl[0] << 3) | (fl[1] << 2) | (fl[2] << 1) | fl[3]
        lines.append(f"{a:08x} {b:08x} {y:08x} {f:x}")
    path.write_text("\n".join(lines) + "\n", encoding="ascii")
    return len(lines)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    print("mul_vectors.txt:", write_vectors(OUT / "mul_vectors.txt", build_pairs("mul"), ref_mul))
    print("div_vectors.txt:", write_vectors(OUT / "div_vectors.txt", build_pairs("div"), ref_div))


if __name__ == "__main__":
    main()
