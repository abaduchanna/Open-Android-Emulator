# Generates icon.png + icon.ico: Apple-style squircle, dark-to-teal gradient, phone with Android-green play triangle.
from PIL import Image, ImageDraw, ImageFilter
S = 1024
def squircle(size, n=5.0):
    m = Image.new('L', (size*2, size*2), 0); px = m.load(); r = size
    for y in range(size*2):
        for x in range(size*2):
            if abs((x-r)/r)**n + abs((y-r)/r)**n <= 1: px[x, y] = 255
    return m.resize((size, size), Image.LANCZOS)
bg = Image.new('RGB', (S, S)); d = ImageDraw.Draw(bg)
top, bot = (22, 34, 56), (13, 110, 110)
for y in range(S):
    t = y / (S-1); d.line([(0, y), (S, y)], fill=tuple(int(top[i]+(bot[i]-top[i])*t) for i in range(3)))
icon = bg.convert('RGBA')
ov = Image.new('RGBA', (S, S), (0, 0, 0, 0)); o = ImageDraw.Draw(ov)
# phone body
px0, py0, px1, py1 = 292, 150, 732, 874
o.rounded_rectangle((px0, py0, px1, py1), 92, fill=(246, 248, 250, 255))
o.rounded_rectangle((px0+34, py0+70, px1-34, py1-70), 40, fill=(18, 28, 46, 255))
o.rounded_rectangle((462, py0+22, 562, py0+38), 8, fill=(190, 198, 208, 255))
# Android-green play triangle
cx, cy, h = 512, 512, 150
o.polygon([(cx-h*0.62, cy-h), (cx-h*0.62, cy+h), (cx+h*0.95, cy)], fill=(61, 220, 132, 255))
shadow = ov.split()[3].filter(ImageFilter.GaussianBlur(26)).point(lambda v: int(v*0.45))
sh = Image.new('RGBA', (S, S), (0, 0, 0, 0)); sh.putalpha(shadow)
icon = Image.alpha_composite(icon, sh.transform(sh.size, Image.AFFINE, (1, 0, 0, 0, 1, -14)))
icon = Image.alpha_composite(icon, ov)
icon.putalpha(squircle(S))
icon.save('icon.png')
icon.save('icon.ico', sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (24, 24), (16, 16)])
