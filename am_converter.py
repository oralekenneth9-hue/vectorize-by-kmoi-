"""
Convert an SVG (from Vectorizer.AI) into an Alight Motion scene XML.

Format follows the for_tracing_.xml export:
  <scene ...> root, one <shape> per filled path with
  <transform><location value="x,y,z"/></transform>,
  <fillColor value="#AARRGGBB"/>, and <path d="..."/>.
Path points are stored relative to the shape location, so every shape
is placed at the canvas center and its points are offset from it.
"""
import re
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape

NUM_RE = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")
CMD_RE = re.compile(r"[MmLlHhVvCcSsQqTtZzAa]")
SVG_NS_RE = re.compile(r"\{.*\}")


def _local(tag):
    return SVG_NS_RE.sub("", tag)


def _parse_viewbox(root):
    vb = root.get("viewBox")
    if vb:
        x, y, w, h = (float(v) for v in re.split(r"[ ,]+", vb.strip()))
        return x, y, w, h
    w = float(re.sub(r"[^\d.]", "", root.get("width", "0")) or 0)
    h = float(re.sub(r"[^\d.]", "", root.get("height", "0")) or 0)
    if w <= 0 or h <= 0:
        raise ValueError("SVG has no viewBox or usable width/height")
    return 0.0, 0.0, w, h


def _fill_of(el):
    fill = el.get("fill")
    if not fill:
        m = re.search(r"fill\s*:\s*([^;]+)", el.get("style", ""))
        fill = m.group(1).strip() if m else None
    return fill or "#000000"


def _to_argb(color, opacity=1.0):
    """Return #AARRGGBB like Alight Motion, or None if not paintable."""
    color = color.strip().lower()
    if color in ("none", "transparent"):
        return None
    rgb = None
    if color.startswith("#"):
        h = color[1:]
        if len(h) == 3:
            h = "".join(c * 2 for c in h)
        if len(h) == 8:  # #AARRGGBB input: keep RRGGBB
            h = h[2:]
        rgb = h[:6]
    else:
        m = re.match(r"rgba?\(\s*(\d+)[ ,]+(\d+)[ ,]+(\d+)", color)
        if m:
            rgb = "%02x%02x%02x" % tuple(int(v) for v in m.groups())
    if rgb is None:
        rgb = "000000"  # named colors and others: fall back to black
    alpha = max(0, min(255, round(opacity * 255)))
    return "#%02x%s" % (alpha, rgb)


def _parse_path(d):
    """Parse SVG path data into absolute segments in SVG coordinates.

    Output segments: ("M", (x, y)), ("L", (x, y)),
    ("C", (x1, y1), (x2, y2), (x, y)), ("Z",).
    Quadratic curves become cubic. Arcs are approximated by a straight line
    to their endpoint.
    """
    segs = []
    items = []
    for m in re.finditer(r"[MmLlHhVvCcSsQqTtZzAa]|[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?", d):
        items.append(m.group(0))

    def nums(n, i):
        vals = []
        for _ in range(n):
            vals.append(float(items[i]))
            i += 1
        return vals, i

    cur = (0.0, 0.0)
    start = (0.0, 0.0)
    last_c2 = None   # last cubic control point (for S)
    last_q = None    # last quadratic control point (for T)
    cmd = None
    i = 0
    while i < len(items):
        tok = items[i]
        if CMD_RE.fullmatch(tok):
            cmd = tok
            i += 1
            if cmd in "Zz":
                segs.append(("Z",))
                cur = start
                last_c2 = last_q = None
                continue
        if cmd is None:
            raise ValueError("path data does not start with a command")
        rel = cmd.islower()
        c = cmd.upper()
        ox, oy = cur if rel else (0.0, 0.0)

        if c in "ML":
            vals, i = nums(2, i)
            p = (vals[0] + ox, vals[1] + oy)
            if c == "M":
                segs.append(("M", p))
                start = p
                cmd = "l" if rel else "L"  # extra pairs become lineto
            else:
                segs.append(("L", p))
            cur = p
            last_c2 = last_q = None
        elif c == "H":
            vals, i = nums(1, i)
            p = (vals[0] + ox if rel else vals[0], cur[1])
            segs.append(("L", p))
            cur = p
            last_c2 = last_q = None
        elif c == "V":
            vals, i = nums(1, i)
            p = (cur[0], vals[0] + oy if rel else vals[0])
            segs.append(("L", p))
            cur = p
            last_c2 = last_q = None
        elif c == "C":
            vals, i = nums(6, i)
            c1 = (vals[0] + ox, vals[1] + oy)
            c2 = (vals[2] + ox, vals[3] + oy)
            p = (vals[4] + ox, vals[5] + oy)
            segs.append(("C", c1, c2, p))
            cur, last_c2, last_q = p, c2, None
        elif c == "S":
            vals, i = nums(4, i)
            c1 = (2 * cur[0] - last_c2[0], 2 * cur[1] - last_c2[1]) if last_c2 else cur
            c2 = (vals[0] + ox, vals[1] + oy)
            p = (vals[2] + ox, vals[3] + oy)
            segs.append(("C", c1, c2, p))
            cur, last_c2, last_q = p, c2, None
        elif c == "Q":
            vals, i = nums(4, i)
            q = (vals[0] + ox, vals[1] + oy)
            p = (vals[2] + ox, vals[3] + oy)
            segs.append(_quad_to_cubic(cur, q, p))
            cur, last_q, last_c2 = p, q, None
        elif c == "T":
            vals, i = nums(2, i)
            q = (2 * cur[0] - last_q[0], 2 * cur[1] - last_q[1]) if last_q else cur
            p = (vals[0] + ox, vals[1] + oy)
            segs.append(_quad_to_cubic(cur, q, p))
            cur, last_q, last_c2 = p, q, None
        elif c == "A":
            vals, i = nums(7, i)
            p = (vals[5] + ox, vals[6] + oy)
            segs.append(("L", p))  # arc approximated as a line
            cur, last_c2 = p, None
            last_q = None
        else:
            raise ValueError(f"unsupported path command {cmd}")
    return segs


def _quad_to_cubic(p0, q, p):
    c1 = (p0[0] + 2 / 3 * (q[0] - p0[0]), p0[1] + 2 / 3 * (q[1] - p0[1]))
    c2 = (p[0] + 2 / 3 * (q[0] - p[0]), p[1] + 2 / 3 * (q[1] - p[1]))
    return ("C", c1, c2, p)


def _format_path(segs, tx, ty, scale):
    """Transform SVG points to scene points relative to the shape location."""
    def t(pt):
        return pt[0] * scale + tx, pt[1] * scale + ty

    parts = []
    for seg in segs:
        if seg[0] == "Z":
            parts.append("Z")
        elif seg[0] in ("M", "L"):
            x, y = t(seg[1])
            parts.append(f"{seg[0]} {x:.3f} {y:.3f}")
        else:
            (x1, y1), (x2, y2), (x, y) = t(seg[1]), t(seg[2]), t(seg[3])
            parts.append(f"C {x1:.3f} {y1:.3f}, {x2:.3f} {y2:.3f}, {x:.3f} {y:.3f}")
    return " ".join(parts)


def build_project(svg_text, canvas=1080, fps=60, duration_ms=2015):
    root = ET.fromstring(svg_text)
    x0, y0, vw, vh = _parse_viewbox(root)

    # Fit artwork into the square canvas, centered, keeping aspect ratio.
    scale = canvas / max(vw, vh)
    ox = (canvas - vw * scale) / 2 - x0 * scale
    oy = (canvas - vh * scale) / 2 - y0 * scale

    # Shapes sit at the canvas center; points are offset from it.
    center = canvas / 2
    shapes = []
    index = 0
    for el in root.iter():
        if _local(el.tag) != "path":
            continue
        d = el.get("d")
        if not d:
            continue
        opacity = float(el.get("fill-opacity", 1) or 1)
        color = _to_argb(_fill_of(el), opacity)
        if color is None:
            continue
        segs = _parse_path(d)
        if not segs:
            continue
        # Convert SVG coords to scene coords, then make them relative to the center.
        path_d = _format_path(segs, ox - center, oy - center, scale)
        shape_id = 1797602366312000 + index  # unique within this file
        label = el.get("id") or f"path {index}"
        shapes.append(
            f'  <shape id="{shape_id}" label="{escape(label, {chr(34): "&quot;"})}" '
            f'startTime="0" endTime="{duration_ms}" fillType="color" mediaFillMode="fill">\n'
            f'    <transform>\n'
            f'      <location value="{center:.6f},{center:.6f},0.000000" />\n'
            f'    </transform>\n'
            f'    <fillColor value="{color}" />\n'
            f'    <path d="{path_d}" />\n'
            f'  </shape>'
        )
        index += 1

    header = (
        "<?xml version='1.0' encoding='UTF-8' ?>\n"
        f'<scene title="converted trace" width="{canvas}" height="{canvas}" '
        f'exportWidth="{canvas}" exportHeight="{canvas}" precompose="dynamicResolution" '
        f'bgcolor="#ff000000" totalTime="{duration_ms}" fps="{fps}" retime="freeze" '
        f'retimeAdaptFPS="false">'
    )
    body = "\n".join(shapes)
    xml_text = header + ("\n" + body if body else "") + "\n</scene>"
    return xml_text, index
