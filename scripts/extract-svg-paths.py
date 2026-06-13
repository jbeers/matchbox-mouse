#!/usr/bin/env python3
"""
Flatten SVG bezier curves into point arrays for mouse drawing.
Outputs BoxLang array literals. No external dependencies.
"""
import re, math, json

# SVG path data from horn-gradient.svg (viewBox is 109.56 x 119.04)
PATHS = [
    # Path 1: main horn arc
    "M37.96,18.29l10.66-8.95h.01s.02,0,.02,0c.38.06,.75.12,1.13,.19,22.89,4.56,37.72,26.84,33.15,49.7-4.52,22.67-26.4,37.42-49.02,33.27,4.88-1.11,9.57-3.35,13.67-6.78,13.73-11.52,15.53-32,4-45.74-6.61-7.87-16.15-11.81-25.68-11.58l12.06-10.12Z",
    # Path 2: small circle
    "M1.45,99.56c-2.21-2.63-1.86-6.55,.77-8.75,2.63-2.21,6.55-1.86,8.75,.77,2.21,2.63,1.86,6.55-.77,8.75-2.63,2.21-6.55,1.86-8.75-.77Z",
    # Path 3: outer curve
    "M61.42,117.85c-19.21,3.86-38.12-1.94-51.7-14.04,.79-.34,1.55-.79,2.25-1.38,1.42-1.19,2.38-2.74,2.85-4.4,2.97,1.71,6.12,3.16,9.43,4.3,28.27,9.72,59.04-5.34,68.73-33.6,9.74-28.27-5.32-59.04-33.6-68.73,24.61,4.05,44.13,22.9,48.99,47.31,6.52,32.45-14.5,64.02-46.95,70.54Z",
]

SCALE = 5
STEPS_PER_BEZIER = 16
MAX_DELTA = 100  # stay under i8 max of 127 for safety

def parse_numbers(s):
    """Parse a comma/space separated list of signed floats from SVG path data."""
    # Split on commas and spaces, handle negative numbers glued to previous
    tokens = re.findall(r'-?\d+\.?\d*', s)
    return [float(t) for t in tokens]

def flatten_cubic(x0, y0, cx1, cy1, cx2, cy2, x1, y1, steps=STEPS_PER_BEZIER):
    """Flatten a cubic bezier into line segments."""
    pts = []
    for i in range(1, steps + 1):
        t = i / steps
        u = 1 - t
        x = u**3*x0 + 3*u**2*t*cx1 + 3*u*t**2*cx2 + t**3*x1
        y = u**3*y0 + 3*u**2*t*cy1 + 3*u*t**2*cy2 + t**3*y1
        pts.append((x, y))
    return pts

def parse_svg_path(d):
    """Parse SVG path d attribute into absolute (x,y) points.
    Handles: M, m, L, l, H, h, V, v, C, c, S, s, Z, z
    """
    points = []
    cx, cy = 0.0, 0.0
    sx, sy = 0.0, 0.0  # subpath start
    pcx, pcy = 0.0, 0.0  # previous control point for S/s

    # Tokenize: extract commands and their numeric args
    tokens = re.findall(r'[a-zA-Z]|-?\d+\.?\d*', d)
    i = 0
    while i < len(tokens):
        if tokens[i].isalpha():
            cmd = tokens[i]
            i += 1
        else:
            # implicit continuation of previous command
            cmd = prev_cmd
        # gather numeric args
        args = []
        while i < len(tokens) and not tokens[i].isalpha():
            args.append(float(tokens[i]))
            i += 1

        if cmd in ('M', 'm'):
            # first pair is moveTo, rest are implicit lineTo
            x, y = args[0], args[1]
            if cmd == 'm':
                x += cx; y += cy
            cx, cy = x, y
            sx, sy = x, y
            points.append((cx, cy))
            # implicit lineTos
            j = 2
            while j + 1 < len(args):
                if cmd == 'M':
                    cx, cy = args[j], args[j+1]
                else:
                    cx += args[j]; cy += args[j+1]
                points.append((cx, cy))
                j += 2
        elif cmd in ('L', 'l'):
            j = 0
            while j + 1 < len(args):
                if cmd == 'L':
                    cx, cy = args[j], args[j+1]
                else:
                    cx += args[j]; cy += args[j+1]
                points.append((cx, cy))
                j += 2
        elif cmd in ('H', 'h'):
            for v in args:
                if cmd == 'H': cx = v
                else: cx += v
                points.append((cx, cy))
        elif cmd in ('V', 'v'):
            for v in args:
                if cmd == 'V': cy = v
                else: cy += v
                points.append((cx, cy))
        elif cmd in ('C', 'c'):
            j = 0
            while j + 5 < len(args):
                x0, y0 = cx, cy
                if cmd == 'C':
                    c1x, c1y, c2x, c2y, x1, y1 = args[j:j+6]
                else:
                    c1x, c1y = cx+args[j], cy+args[j+1]
                    c2x, c2y = cx+args[j+2], cy+args[j+3]
                    x1, y1 = cx+args[j+4], cy+args[j+5]
                pts = flatten_cubic(x0, y0, c1x, c1y, c2x, c2y, x1, y1)
                points.extend(pts)
                pcx, pcy = c2x, c2y
                cx, cy = x1, y1
                j += 6
        elif cmd in ('S', 's'):
            # smooth cubic: reflect previous control point
            j = 0
            while j + 3 < len(args):
                x0, y0 = cx, cy
                # reflect prev control point
                rcx, rcy = 2*cx - pcx, 2*cy - pcy
                if cmd == 'S':
                    c2x, c2y, x1, y1 = args[j:j+4]
                else:
                    c2x, c2y = cx+args[j], cy+args[j+1]
                    x1, y1 = cx+args[j+2], cy+args[j+3]
                pts = flatten_cubic(x0, y0, rcx, rcy, c2x, c2y, x1, y1)
                points.extend(pts)
                pcx, pcy = c2x, c2y
                cx, cy = x1, y1
                j += 4
        elif cmd in ('Z', 'z'):
            # line back to subpath start
            if (abs(cx - sx) > 0.01 or abs(cy - sy) > 0.01):
                points.append((sx, sy))
            cx, cy = sx, sy

        prev_cmd = cmd.lower() if cmd in 'MmLlHhVvCcSsZz' else cmd

    return points

def chunks_delta(pts, scale, max_delta=MAX_DELTA):
    """Convert absolute points to chunked HID delta moves (max max_delta per report)."""
    moves = []
    px, py = 0, 0  # actual mouse position (in scaled coords, but we track accumulated)
    sx = pts[0][0] * scale
    sy = pts[0][1] * scale

    # First: move mouse to start without clicking (we handle that in code)
    # Compute total delta from current mouse pos (0,0) to start
    # We'll let the BoxLang code handle the initial moveTo

    for i in range(1, len(pts)):
        tx = int(round(pts[i][0] * scale))
        ty = int(round(pts[i][1] * scale))
        dx = tx - int(round(pts[i-1][0] * scale))
        dy = ty - int(round(pts[i-1][1] * scale))
        if dx == 0 and dy == 0:
            continue
        # chunk large deltas
        steps = max(1, math.ceil(max(abs(dx), abs(dy)) / max_delta))
        cdx = dx // steps
        cdy = dy // steps
        for s in range(steps):
            moves.append((cdx, cdy))

    return moves


# --- Main ---
print("// BoxLang coordinate arrays for horn-grad.svg drawing")
print("// Scale: {}x  |  Steps/bezier: {}".format(SCALE, STEPS_PER_BEZIER))
print()

for pi, d in enumerate(PATHS):
    pts = parse_svg_path(d)
    moves = chunks_delta(pts, SCALE)
    start_x = int(round(pts[0][0] * SCALE))
    start_y = int(round(pts[0][1] * SCALE))

    print(f"// Path {pi+1}: start=({start_x},{start_y}), {len(moves)} delta moves")

    # Build delta array: [dx, dy, dx, dy, ...]
    flat = []
    for dx, dy in moves:
        flat.extend([dx, dy])

    # Print as BoxLang array, 8 values per line (4 moves)
    line_parts = []
    for i in range(0, len(flat), 8):
        chunk = flat[i:i+8]
        line_parts.append("    " + ", ".join(str(v) for v in chunk))

    print(f"application.hornPath{pi+1} = [")
    print(",\n".join(line_parts))
    print("];")
    print(f"application.hornPath{pi+1}StartX = {start_x};")
    print(f"application.hornPath{pi+1}StartY = {start_y};")
    print()
