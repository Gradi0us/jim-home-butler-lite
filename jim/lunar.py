"""Âm lịch Việt Nam (múi giờ +7), thuật toán của Hồ Ngọc Đức."""
import math

TZ = 7.0


def _jd(d, m, y):
    a = (14 - m) // 12
    y2, m2 = y + 4800 - a, m + 12 * a - 3
    jd = d + (153 * m2 + 2) // 5 + 365 * y2 + y2 // 4 - y2 // 100 + y2 // 400 - 32045
    if jd < 2299161:
        jd = d + (153 * m2 + 2) // 5 + 365 * y2 + y2 // 4 - 32083
    return jd


def _new_moon(k):
    T = k / 1236.85
    T2, T3 = T * T, T * T * T
    dr = math.pi / 180
    Jd1 = 2415020.75933 + 29.53058868 * k + 0.0001178 * T2 - 0.000000155 * T3
    Jd1 += 0.00033 * math.sin((166.56 + 132.87 * T - 0.009173 * T2) * dr)
    M = 359.2242 + 29.10535608 * k - 0.0000333 * T2 - 0.00000347 * T3
    Mpr = 306.0253 + 385.81691806 * k + 0.0107306 * T2 + 0.00001236 * T3
    F = 21.2964 + 390.67050646 * k - 0.0016528 * T2 - 0.00000239 * T3
    C1 = (0.1734 - 0.000393 * T) * math.sin(M * dr) + 0.0021 * math.sin(2 * dr * M)
    C1 += -0.4068 * math.sin(Mpr * dr) + 0.0161 * math.sin(dr * 2 * Mpr) - 0.0004 * math.sin(dr * 3 * Mpr)
    C1 += 0.0104 * math.sin(dr * 2 * F) - 0.0051 * math.sin(dr * (M + Mpr)) - 0.0074 * math.sin(dr * (M - Mpr))
    C1 += 0.0004 * math.sin(dr * (2 * F + M)) - 0.0004 * math.sin(dr * (2 * F - M))
    C1 += -0.0006 * math.sin(dr * (2 * F + Mpr)) + 0.0010 * math.sin(dr * (2 * F - Mpr)) + 0.0005 * math.sin(dr * (2 * Mpr + M))
    deltat = (-0.000278 + 0.000265 * T + 0.000262 * T2) if T < -11 else (0.5 + 0.1 * T) / 86400 if False else \
        (-0.000278 + 0.000265 * T + 0.000262 * T2)
    return int(Jd1 + C1 - deltat + 0.5 + TZ / 24)


def _sun_long(jdn):
    T = (jdn - 2451545.5 - TZ / 24) / 36525
    T2 = T * T
    dr = math.pi / 180
    M = 357.52910 + 35999.05030 * T - 0.0001559 * T2 - 0.00000048 * T * T2
    L0 = 280.46645 + 36000.76983 * T + 0.0003032 * T2
    DL = (1.914600 - 0.004817 * T - 0.000014 * T2) * math.sin(dr * M)
    DL += (0.019993 - 0.000101 * T) * math.sin(dr * 2 * M) + 0.000290 * math.sin(dr * 3 * M)
    L = (L0 + DL) * dr
    L -= math.pi * 2 * int(L / (math.pi * 2))
    return int(L / math.pi * 6)


def _month11(y):
    off = _jd(31, 12, y) - 2415021
    k = int(off / 29.530588853)
    nm = _new_moon(k)
    return _new_moon(k - 1) if _sun_long(nm) >= 9 else nm


def _leap_offset(a11):
    k = int((a11 - 2415021.076998695) / 29.530588853 + 0.5)
    i, last = 1, 0
    arc = _sun_long(_new_moon(k + i))
    while True:
        last = arc
        i += 1
        arc = _sun_long(_new_moon(k + i))
        if arc == last or i >= 14:
            break
    return i - 1


def solar_to_lunar(dd, mm, yy):
    """Trả về (ngày, tháng, năm âm, nhuận?)."""
    day = _jd(dd, mm, yy)
    k = int((day - 2415021.076998695) / 29.530588853)
    start = _new_moon(k + 1)
    if start > day:
        start = _new_moon(k)
    a11 = _month11(yy)
    b11 = a11
    if a11 >= start:
        ly, a11 = yy, _month11(yy - 1)
    else:
        ly, b11 = yy + 1, _month11(yy + 1)
    lday = day - start + 1
    diff = int((start - a11) / 29)
    leap, lmonth = 0, diff + 11
    if b11 - a11 > 365:
        lo = _leap_offset(a11)
        if diff >= lo:
            lmonth = diff + 10
            if diff == lo:
                leap = 1
    if lmonth > 12:
        lmonth -= 12
    if lmonth >= 11 and diff < 4:
        ly -= 1
    return lday, lmonth, ly, bool(leap)
