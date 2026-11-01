"""Draw the Pipstock app icons (the logo from the page header) as PNG files.
Run once: python3 make_icons.py. "maskable" icons keep the logo inside the safe zone."""

from PIL import Image, ImageDraw

BLUE, WHITE = (33, 72, 201, 255), (255, 255, 255, 255)


def icon(size, maskable=False):
    ss = 4  # draw large, then shrink for smooth edges
    n = size * ss
    im = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    if maskable:
        d.rectangle([0, 0, n, n], fill=BLUE)
        k, off = n * 0.62 / 30, n * 0.19
    else:
        d.rounded_rectangle([0, 0, n - 1, n - 1], radius=int(n * 7 / 30), fill=BLUE)
        k, off = n / 30, 0
    P = lambda x, y: (off + x * k, off + y * k)  # noqa: E731
    d.line([P(11, 5), P(11, 25)], fill=WHITE, width=max(1, int(1.6 * k)))
    d.rounded_rectangle([P(8, 8), P(14, 19)], radius=int(1 * k), fill=WHITE)
    w = max(1, int(2.2 * k))
    d.line([P(14, 9), P(18, 9)], fill=WHITE, width=w)
    d.line([P(14, 17), P(18, 17)], fill=WHITE, width=w)
    r = 4 + 1.1  # bowl centre (18, 13); the outer edge lines up with the 2.2-wide strokes
    x0, y0 = P(18 - r, 13 - r)
    x1, y1 = P(18 + r, 13 + r)
    d.arc([x0, y0, x1, y1], start=270, end=90, fill=WHITE, width=w)
    return im.resize((size, size), Image.LANCZOS)


if __name__ == "__main__":
    for s in (192, 512):
        icon(s).save(f"icon-{s}.png")
        icon(s, True).save(f"icon-maskable-{s}.png")
    icon(180).save("apple-touch-icon.png")
    icon(32).save("favicon-32.png")
