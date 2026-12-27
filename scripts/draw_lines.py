"""Generate original SVG equipment illustrations. Run from the project directory."""

from pathlib import Path

OUT = Path("web/public")
INK = "#36565a"
METAL = ("#f8fcfc", "#dbe7e7", "#adbec3")
WHITE = ("#ffffff", "#f6f9f9", "#dce8e9")
DARK = ("#637f83", "#425f63", "#28464a")
GREEN = ("#69d7bd", "#22af91", "#13816f")
LIGHT = ("#d2f5eb", "#a4e9d8", "#65bfa9")
TAN = ("#ffe4b1", "#edba72", "#cd8a49")
GOLD = ("#ffe2a4", "#ffb342", "#c87425")
BLUE = ("#e7fafb", "#c0e7eb", "#94cacc")
parts = []


def p(x, y, z):
    return 78 + x - 0.69 * y, 92 + 0.274 * x + 0.418 * y - z


def coords(pt):
    return ",".join(f"{n:.2f}" for n in pt)


def poly(points, fill, stroke=INK, width=1):
    pairs = " ".join(coords(p(*point)) for point in points)
    parts.append(
        f'<polygon points="{pairs}" fill="{fill}" stroke="{stroke}" stroke-width="{width}"/>'
    )


def seg(a, b, stroke=INK, width=1):
    parts.append(
        f'<path d="M{coords(p(*a))} L{coords(p(*b))}" fill="none" stroke="{stroke}" stroke-width="{width}"/>'
    )


def oval(x, y, z, r, fill, ratio=0.46, stroke=INK, width=1):
    cx, cy = p(x, y, z)
    parts.append(
        f'<ellipse cx="{cx:.2f}" cy="{cy:.2f}" rx="{r}" ry="{r * ratio:.2f}" fill="{fill}" stroke="{stroke}" stroke-width="{width}"/>'
    )


def box(x, y, z, w, d, h, colors=METAL, stroke=INK, width=1):
    top, front, side = colors
    X, Y, Z = x + w, y + d, z + h
    poly([(x, Y, z), (X, Y, z), (X, Y, Z), (x, Y, Z)], front, stroke, width)
    poly([(X, Y, z), (X, y, z), (X, y, Z), (X, Y, Z)], side, stroke, width)
    poly([(x, y, Z), (X, y, Z), (X, Y, Z), (x, Y, Z)], top, stroke, width)


def cyl(x, y, z, r, h, colors=METAL):
    top, front, _ = colors
    cx, cy = p(x, y, z)
    parts.append(
        f'<path d="M{cx - r:.2f},{cy - h:.2f} v{h} a{r},{r * 0.46:.2f} 0 0,0 {2 * r},0 v-{h}" fill="{front}"/>'
    )
    seg((x + r * 0.5, y, z + 1), (x + r * 0.5, y, z + h - 1), colors[2], max(r * 0.33, 1))
    oval(x, y, z + h, r, top)


def begin(label):
    parts.clear()
    parts.append(
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 292 190" stroke="{INK}" stroke-linejoin="round" stroke-linecap="round" role="img" aria-label="{label}">'
    )
    parts.append(
        '<defs><filter id="soft" x="-30%" y="-40%" width="160%" height="200%"><feGaussianBlur stdDeviation="3.5"/></filter></defs>'
    )
    parts.append('<g opacity=".15" filter="url(#soft)">')
    poly([(-4, 32, 0), (209, 32, 0), (219, 87, 0), (11, 87, 0)], "#497c74", "none")
    parts.append("</g>")


def finish(name):
    parts.append("</svg>")
    (OUT / f"{name}.svg").write_text("\n".join(parts) + "\n")


def leg(x, y):
    box(x - 1, y - 1, 0, 7, 7, 2, DARK)
    box(x, y, 2, 5, 5, 22, METAL)


def belt(x=0, w=208):
    for a in (x + 8, x + w - 12):
        for y in (42, 70):
            leg(a, y)
    box(x, 38, 23, w, 42, 7, DARK)
    box(x, 40, 30, w, 38, 2, METAL)
    for i in range(x + 4, x + w - 1, 7):
        seg((i, 41, 32.4), (i, 77, 32.4), "#8babb0", 0.9)
        seg((i + 1, 41, 32.4), (i + 1, 77, 32.4), "#ffffff", 0.8)
    box(x, 77, 24, w, 3, 6, WHITE)
    for i in range(x + 5, x + w, 17):
        oval(i, 80, 26.6, 1.15, INK, 1, width=0)


def display(x, y, z):
    box(x, y, z, 18, 5, 21, WHITE)
    box(x + 2, y + 5, z + 9, 14, 1, 9, DARK, width=0.6)
    seg((x + 5, y + 6, z + 15), (x + 12, y + 6, z + 15), "#5ae0c0", 1.3)
    seg((x + 5, y + 6, z + 12), (x + 10, y + 6, z + 12), "#fff", 0.85)
    for i, c in enumerate(["#f0a336", "#11ad89", "#e67055"]):
        oval(x + 4 + i * 5, y + 5, z + 4.5, 1.55, c, 0.95, width=0.7)


def light(x, y, z):
    cyl(x, y, z, 2.4, 5, DARK)
    for i, c in enumerate([GOLD, GREEN]):
        cyl(x, y, z + 5 + i * 5, 3.2, 5, c)


def bottle(x, y):
    cyl(x, y, 33, 5.2, 13, LIGHT)
    cyl(x, y, 46, 3.2, 3, WHITE)
    cyl(x, y, 49, 3.45, 3, GREEN)
    seg((x - 3, y, 36), (x - 3, y, 43), "#ffffff", 1.4)


def crate(x, y, z=33, w=26, d=22, h=20):
    box(x, y, z, w, d, h, TAN, stroke="#895f36", width=0.9)
    seg((x + w / 2, y, z + h + 0.2), (x + w / 2, y + d, z + h + 0.2), "#fff0c9", 3)
    seg((x + w / 2, y + d, z + h - 0.3), (x + w / 2, y + d, z + h * 0.75), "#fff0c9", 3)
    for i in range(2):
        seg((x + 3, y + d, z + 3 + i * 2), (x + 7 + i * 1.5, y + d, z + 3 + i * 2), "#86552f", 0.9)


def fill():
    begin("Bottles on a filling conveyor")
    box(49, 17, 2, 101, 66, 29, WHITE)
    box(50, 19, 32, 96, 8, 55, BLUE)
    for i in range(4):
        x = 68 + i * 18
        cyl(x, 45, 62, 4, 20, METAL)
        cyl(x, 45, 55, 2, 7, DARK)
    belt()
    for x in [8, 23, 38, 60, 78, 96, 114, 162, 179, 196]:
        bottle(x, 55)
    for x in (48, 139):
        box(x, 28, 31, 7, 55, 58, WHITE)
    parts.append('<g opacity=".42">')
    box(55, 80, 35, 84, 3, 51, BLUE)
    parts.append("</g>")
    seg((64, 84, 45), (82, 84, 80), "#fff", 2.2)
    seg((71, 84, 45), (89, 84, 80), "#fff", 1.1)
    for x in (55, 97, 137):
        box(x, 82, 33, 2, 2, 52, METAL)
    box(47, 17, 83, 104, 68, 9, GREEN)
    box(52, 20, 92, 94, 60, 4, WHITE)
    for x in (80, 117):
        cyl(x, 48, 96, 12, 9, METAL)
        cyl(x, 48, 105, 6, 3, DARK)
    light(137, 28, 96)
    box(48, 80, 3, 102, 6, 27, WHITE)
    for x in (81, 115):
        seg((x, 86, 4), (x, 86, 29), "#729294", 0.7)
    box(48, 80, 29, 102, 7, 5, GREEN)
    for i in range(4):
        seg((128, 86, 9 + 2.5 * i), (142, 86, 9 + 2.5 * i), "#789494", 0.8)
    display(128, 85, 49)
    finish("filling")


def labeling():
    begin("Label reels and conveyor rollers")
    box(49, 12, 2, 102, 63, 31, WHITE)
    box(51, 12, 32, 97, 22, 27, METAL)
    for i in (70, 132):
        box(i, 22, 48, 5, 6, 30, DARK)
        cyl(i, 27, 68, 20, 14, WHITE)
        cyl(i, 27, 82, 7, 3, GREEN)
        oval(i, 27, 85, 3, DARK[2])
    seg((70, 55, 76), (132, 55, 76), INK, 8)
    seg((70, 55, 76), (132, 55, 76), "#78cfbc", 6)
    box(84, 13, 60, 20, 21, 27, GREEN)
    light(95, 23, 87)
    belt()
    for x in (10, 28, 47, 150, 169, 188):
        cyl(x, 57, 32, 7.7, 19, WHITE)
        if x > 80:
            cyl(x, 57, 35, 7.9, 11, GREEN)
        cyl(x, 57, 51, 8, 3, METAL)
    for x in (63, 116):
        cyl(x, 59, 32, 8, 32, DARK)
        cyl(x, 59, 64, 5, 5, WHITE)
    box(66, 38, 51, 54, 17, 9, METAL)
    box(88, 53, 35, 15, 8, 20, GREEN)
    box(47, 76, 3, 105, 8, 26, WHITE)
    box(46, 77, 28, 107, 8, 5, GREEN)
    for x in (81, 116):
        seg((x, 84, 4), (x, 84, 27), "#739496", 0.8)
        seg((x - 5, 84, 21), (x - 5, 84, 15), INK, 1.7)
    box(137, 72, 29, 5, 5, 42, DARK)
    display(131, 76, 57)
    finish("labeling")


def cartoning():
    begin("Cartons entering a case sealer")
    belt()
    for x in (1, 36, 75, 121, 165):
        crate(x, 46, w=30, d=28, h=23)
    for x in (53, 133):
        box(x, 25, 1, 11, 56, 25, WHITE)
        box(x, 26, 25, 11, 9, 56, METAL)
        box(x, 76, 24, 11, 9, 54, WHITE)
        box(x + 2, 84, 33, 7, 1, 34, GREEN)
        box(x - 1, 24, 76, 13, 62, 9, METAL)
    box(52, 25, 79, 94, 61, 11, GREEN)
    box(57, 29, 90, 84, 54, 5, WHITE)
    box(67, 52, 56, 60, 15, 12, METAL)
    box(80, 56, 68, 31, 9, 9, DARK)
    cyl(94, 52, 95, 14, 9, TAN)
    cyl(94, 52, 104, 6, 3, WHITE)
    box(49, 78, 7, 98, 7, 18, WHITE)
    box(48, 80, 23, 100, 6, 6, GREEN)
    for i in range(5):
        seg((64 + i * 3, 85, 11), (64 + i * 3, 85, 20), "#789494", 1.25)
    light(134, 40, 95)
    display(115, 85, 44)
    finish("cartoning")


def arm(a, b, width):
    seg(a, b, INK, width + 2)
    seg(a, b, "#13816f", width)
    seg(
        tuple(v + q for v, q in zip(a, (0, 0, 2), strict=True)),
        tuple(v + q for v, q in zip(b, (0, 0, 2), strict=True)),
        "#39bda0",
        width * 0.68,
    )
    for point in (a, b):
        oval(*point, width * 0.6, METAL[1], 1)
        oval(*point, width * 0.32, DARK[0], 1, width=0.9)


def palletizing():
    begin("Robotic arm stacking a pallet of boxes")
    box(-5, 20, 1, 84, 63, 9, METAL)
    cyl(35, 51, 10, 27, 11, DARK)
    cyl(35, 51, 21, 23, 17, GREEN)
    cyl(35, 51, 38, 18, 7, METAL)
    arm((35, 50, 46), (9, 47, 83), 18)
    arm((9, 47, 83), (85, 37, 106), 15)
    arm((85, 37, 106), (126, 38, 99), 12)
    cyl(126, 38, 83, 6, 12, DARK)
    box(108, 25, 79, 36, 29, 5, METAL)
    crate(113, 28, 59, w=26, d=22, h=20)
    for x in (107, 143):
        box(x, 33, 66, 3, 17, 14, GREEN)
    box(100, 26, 1, 104, 61, 5, TAN)
    for x in (102, 147, 192):
        box(x, 26, 5, 10, 61, 5, TAN)
    box(100, 26, 10, 104, 61, 3, TAN)
    for y in (31, 57):
        for x in (103, 135, 167):
            crate(x, y, 13, w=30, d=24, h=19)
    for y in (31, 57):
        for x in (135, 167):
            crate(x, y, 32, w=30, d=24, h=19)
    box(138, 31, 51, 56, 49, 1, WHITE)
    finish("palletizing")


if __name__ == "__main__":
    for draw in (fill, labeling, cartoning, palletizing):
        draw()
