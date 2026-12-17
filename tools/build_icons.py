"""App icon: a map pin holding a road. Writes icons/*.png (python tools/build_icons.py)"""
from PIL import Image, ImageDraw
N = 2048
def art(scale, round_):
    im = Image.new('RGBA', (N, N), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    if round_: d.rounded_rectangle((0, 0, N - 1, N - 1), N * .22, fill='#0f3d3e')
    else: d.rectangle((0, 0, N, N), fill='#0f3d3e')
    P = lambda x, y: (N / 2 + (x - .5) * N * scale, N / 2 + (y - .5) * N * scale)
    cx, cy, r = .5, .39, .31
    box = lambda q: (*P(cx - q, cy - q), *P(cx + q, cy + q))
    d.polygon([P(cx - r * .86, cy + r * .51), P(cx + r * .86, cy + r * .51), P(.5, .97)], fill='white'); d.ellipse(box(r), fill='white')
    # the road inside the pin, clipped to a circle
    road = Image.new('RGBA', (N, N), (0, 0, 0, 0)); g = ImageDraw.Draw(road)
    g.ellipse(box(.235), fill='#8fd0b0'); g.polygon([P(.455, .12), P(.545, .12), P(.69, .68), P(.31, .68)], fill='#24343b')
    for a, b, w in ((.2, .27, .011), (.33, .42, .016), (.49, .62, .023)): g.polygon([P(.5 - w, a), P(.5 + w, a), P(.5 + w * 1.3, b), P(.5 - w * 1.3, b)], fill='#f2b705')
    m = Image.new('L', (N, N), 0); ImageDraw.Draw(m).ellipse(box(.235), fill=255)
    im.paste(road, (0, 0), m); return im
for name, size, scale, rnd in (('icon-192', 192, .86, True), ('icon-512', 512, .86, True), ('maskable-512', 512, .64, False), ('apple-180', 180, .8, False), ('../ios/App/Assets.xcassets/AppIcon.appiconset/icon', 1024, .8, False)):
    im = art(scale, rnd).resize((size, size), Image.LANCZOS); (im if rnd else im.convert('RGB')).save(f'icons/{name}.png', optimize=True)
