import math


def _hex_to_rgb01(hex_str: str) -> tuple[float, float, float]:
    clean = (hex_str or "#e5e7eb").strip().lstrip("#")
    if len(clean) != 6:
        clean = "e5e7eb"
    r = int(clean[0:2], 16) / 255.0
    g = int(clean[2:4], 16) / 255.0
    b = int(clean[4:6], 16) / 255.0

    def _linearize(c: float) -> float:
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    return _linearize(r), _linearize(g), _linearize(b)


def hex_to_lab(hex_str: str) -> tuple[float, float, float]:
    r, g, b = _hex_to_rgb01(hex_str)
    # sRGB to XYZ (D65)
    x = (r * 0.4124564 + g * 0.3575761 + b * 0.1804375) / 0.95047
    y = (r * 0.2126729 + g * 0.7151522 + b * 0.0721750) / 1.00000
    z = (r * 0.0193339 + g * 0.1191920 + b * 0.9503041) / 1.08883

    def _f(t: float) -> float:
        return t ** (1.0 / 3.0) if t > 0.008856 else (7.787 * t) + (16.0 / 116.0)

    fx, fy, fz = _f(x), _f(y), _f(z)
    L = (116.0 * fy) - 16.0
    a = 500.0 * (fx - fy)
    b_val = 200.0 * (fy - fz)
    return L, a, b_val


def ciede2000(hex_a: str, hex_b: str) -> float:
    L1, a1, b1 = hex_to_lab(hex_a)
    L2, a2, b2 = hex_to_lab(hex_b)

    avg_Lp = 0.5 * (L1 + L2)
    C1 = math.hypot(a1, b1)
    C2 = math.hypot(a2, b2)
    avg_C = 0.5 * (C1 + C2)

    avg_C7 = avg_C**7
    G = 0.5 * (1.0 - math.sqrt(avg_C7 / (avg_C7 + 25.0**7)))

    a1p = (1.0 + G) * a1
    a2p = (1.0 + G) * a2
    C1p = math.hypot(a1p, b1)
    C2p = math.hypot(a2p, b2)
    avg_Cp = 0.5 * (C1p + C2p)

    h1p = math.degrees(math.atan2(b1, a1p)) % 360.0 if C1p > 1e-9 else 0.0
    h2p = math.degrees(math.atan2(b2, a2p)) % 360.0 if C2p > 1e-9 else 0.0

    dLp = L2 - L1
    dCp = C2p - C1p

    if C1p * C2p < 1e-9:
        dhp = 0.0
    elif abs(h2p - h1p) <= 180.0:
        dhp = h2p - h1p
    elif h2p - h1p > 180.0:
        dhp = h2p - h1p - 360.0
    else:
        dhp = h2p - h1p + 360.0

    dHp = 2.0 * math.sqrt(C1p * C2p) * math.sin(math.radians(0.5 * dhp))

    avg_Lp_minus_50_sq = (avg_Lp - 50.0) ** 2
    S_L = 1.0 + (0.015 * avg_Lp_minus_50_sq) / math.sqrt(20.0 + avg_Lp_minus_50_sq)
    S_C = 1.0 + 0.045 * avg_Cp

    if C1p * C2p < 1e-9:
        avg_Hp = h1p + h2p
    elif abs(h1p - h2p) <= 180.0:
        avg_Hp = 0.5 * (h1p + h2p)
    elif h1p + h2p < 360.0:
        avg_Hp = 0.5 * (h1p + h2p + 360.0)
    else:
        avg_Hp = 0.5 * (h1p + h2p - 360.0)

    T = (
        1.0
        - 0.17 * math.cos(math.radians(avg_Hp - 30.0))
        + 0.24 * math.cos(math.radians(2.0 * avg_Hp))
        + 0.32 * math.cos(math.radians(3.0 * avg_Hp + 6.0))
        - 0.20 * math.cos(math.radians(4.0 * avg_Hp - 63.0))
    )
    S_H = 1.0 + 0.015 * avg_Cp * T

    d_theta = 30.0 * math.exp(-(((avg_Hp - 275.0) / 25.0) ** 2))
    avg_Cp7 = avg_Cp**7
    R_C = 2.0 * math.sqrt(avg_Cp7 / (avg_Cp7 + 25.0**7))
    R_T = -math.sin(math.radians(2.0 * d_theta)) * R_C

    term_L = dLp / S_L
    term_C = dCp / S_C
    term_H = dHp / S_H

    return math.sqrt(
        term_L**2 + term_C**2 + term_H**2 + R_T * term_C * term_H
    )
