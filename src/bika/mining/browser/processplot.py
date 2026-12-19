# -*- coding: utf-8 -*-
"""Printable, evenly spaced categorical chart with a shared numeric scale."""
from math import ceil, floor, isinf, isnan, log10
from xml.sax.saxutils import escape


def number(raw):
    try:
        value = float(raw)
    except (ValueError, TypeError, OverflowError):
        return None
    return None if isnan(value) or isinf(value) else value


def point_labels(groups, spacing):
    """Wrap horizontal labels within their share of the plot width."""
    import cairocffi as cairo
    pen = cairo.Context(cairo.ImageSurface(cairo.FORMAT_A8, 1, 1))
    pen.select_font_face("sans-serif")
    pen.set_font_size(13)
    # Leave room for differences between browser and PDF font metrics.
    available = spacing * .90 - 6
    labels = []
    for name, _ in groups:
        lines = []
        remaining = name.strip()
        while pen.text_extents(remaining)[4] > available:
            start, end = 1, len(remaining)
            while start < end:
                mid = (start + end + 1) // 2
                if pen.text_extents(remaining[:mid])[4] <= available:
                    start = mid
                else:
                    end = mid - 1
            split = remaining.rfind(u" - ", 0, start + 1)
            if split > 0:
                split += 2
            else:
                split = remaining.rfind(u" ", 0, start + 1)
            if split <= 0:
                split = remaining.rfind(u"-", 0, start) + 1 or start
            lines.append(remaining[:split].rstrip())
            remaining = remaining[split:].lstrip()
        labels.append(lines + [remaining])
    return labels


def axis_ticks(low, high):
    """Choose round marks near six intervals, including room for limits."""
    pad = (high - low) * .08 or abs(low) * .05 or 1
    span = high - low
    target = (span + 2 * pad) / 6.0
    exponent = int(floor(log10(target)))
    scale = 10.0 ** exponent
    factors = (1, 2, 5, 10) if exponent <= 0 else (1, 5, 10)
    steps = [factor * scale for factor in factors]
    if span > 10:
        steps = [step for step in steps if step >= 2]
    step = min(steps, key=lambda size: abs(target / size - 1))
    first = int(floor((low - pad) / step))
    last = int(ceil((high + pad) / step))
    precision = max(0, -int(floor(log10(step))))
    return [i * step for i in range(first, last + 1)], precision


def chart(groups, services, unit, limits, printing=False):
    values = [r["value"] for _, rows in groups for r in rows
              if r["value"] is not None]
    if not values:
        return u""
    values.extend(v for pair in limits for v in pair if v is not None)
    low, high = min(values), max(values)
    ticks, precision = axis_ticks(low, high)
    low, high = ticks[0], ticks[-1]
    diagonal = len(groups) > 6
    width = max(880, 130 + len(groups) * 85)
    left, right = 95, width - 35
    top, bottom = 85, 365
    if diagonal:
        height = bottom + max(90, max(len(name) for name, _ in groups) * 6) + 40
    else:
        labels = point_labels(groups, float(right - left) / len(groups))
        height = bottom + 16 * max(map(len, labels)) + 40
    colors = ["#1257a6", "#bc3e26"]

    def x(index):
        return left + (index + .5) * (right - left) / len(groups)

    def y(value):
        return bottom - (value - low) * (bottom - top) / (high - low)

    size = (u'width="%d" height="%d"' % (2 * width, 2 * height)
            if printing else u'style="width:100%%;min-width:%dpx"' % width)
    svg = [u'<svg xmlns="http://www.w3.org/2000/svg" role="img" '
           u'aria-label="Process results by sample point" viewBox="0 0 %d %d" '
           u'%s font-size="13" font-family="sans-serif" fill="#24384c">'
           % (width, height, size)]

    def line(x1, y1, x2, y2, color, dash="", weight=1):
        svg.append(u'<line x1="%g" y1="%g" x2="%g" y2="%g" stroke="%s" '
                   u'stroke-width="%s" stroke-dasharray="%s"/>' %
                   (x1, y1, x2, y2, color, weight, dash or "none"))

    def text(a, b, label, anchor="start", angle=0):
        svg.append(u'<text transform="translate(%g %g) rotate(%d)" '
                   u'text-anchor="%s">%s</text>' %
                   (a, b, angle, anchor, escape(label)))

    for val in ticks:
        line(left, y(val), right, y(val), "#dbe3eb")
        text(left - 9, y(val) + 4, u"%.*f" % (precision, val), "end")
    line(left, top, left, bottom, "#627385")
    line(left, bottom, right, bottom, "#627385")
    text(16, (top + bottom) / 2, unit or u"Result", "middle", -90)
    text((left + right) / 2, height - 9, u"Sample Points", "middle")
    if diagonal:
        for j, (name, _) in enumerate(groups):
            text(x(j), bottom + 17, name, "end", -40)
    else:
        for j, lines in enumerate(labels):
            for k, label in enumerate(lines):
                text(x(j), bottom + 20 + 16 * k, label, "middle")
    for i, service in enumerate(services):
        color = colors[i]
        pos = 23 + 26 * i
        line(left, pos, left + 30, pos, color, weight=3)
        text(left + 38, pos + 4, service)
        for k, bound in enumerate(limits[i]):
            if bound is None:
                continue
            dash = ("3 4", "9 4")[k]
            line(left, y(bound), right, y(bound), color, dash, 1.5)
            a = right - 320 + 165 * k
            line(a, pos, a + 30, pos, color, dash, 2)
            text(a + 36, pos + 4, u"%s %g" % (("Min", "Max")[k], bound))
        previous = None
        for j, (name, rows) in enumerate(groups):
            results = [r for r in rows if r["series"] == i
                       and r["value"] is not None]
            if not results:
                previous = None
                continue
            current = (x(j), y(results[-1]["value"]))
            if previous:
                line(previous[0], previous[1], current[0], current[1],
                     color, weight=2)
            previous = current
            for row in results:
                tooltip = u"%s · %s · %s · %s %s" % (
                    name, row["sample"], service, row["result"], unit)
                svg.append(u'<circle cx="%g" cy="%g" r="4" stroke="%s" '
                           u'fill="%s"><title>%s</title></circle>' %
                           (x(j), y(row["value"]), color,
                            color if row is results[-1] else "white",
                            escape(tooltip)))
    return u"".join(svg) + u"</svg>"
