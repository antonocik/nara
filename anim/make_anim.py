import math, os, subprocess, shutil
from PIL import Image, ImageDraw, ImageFont, ImageFilter
import imageio_ffmpeg

W, H, FPS, DUR = 800, 450, 30, 5.0
N = int(FPS * DUR)
OUT = os.path.dirname(os.path.abspath(__file__))
FRAMES = os.path.join(OUT, "frames")
shutil.rmtree(FRAMES, ignore_errors=True)
os.makedirs(FRAMES, exist_ok=True)

FONT_B = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
FONT_R = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"

def lerp(a, b, t):
    return tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(3))

def ease_out(t):
    return 1 - (1 - t) ** 3

def clamp(x, lo=0.0, hi=1.0):
    return max(lo, min(hi, x))

BG_TOP, BG_BOT = (10, 14, 34), (58, 22, 86)
ACCENT = [(0, 224, 255), (120, 140, 255), (190, 110, 255), (255, 120, 200), (90, 255, 210)]

# pre-render background gradient once
bg = Image.new("RGB", (W, H))
bd = ImageDraw.Draw(bg)
for y in range(H):
    bd.line([(0, y), (W, y)], fill=lerp(BG_TOP, BG_BOT, (y / H) ** 0.9))

def radial_glow(size, color, strength):
    g = Image.new("L", (size, size), 0)
    gd = ImageDraw.Draw(g)
    steps = 60
    for i in range(steps):
        r = size / 2 * (1 - i / steps)
        a = int(255 * strength * (i / steps) ** 2)
        gd.ellipse([size/2 - r, size/2 - r, size/2 + r, size/2 + r], fill=a)
    g = g.filter(ImageFilter.GaussianBlur(size / 12))
    glow = Image.new("RGB", (size, size), color)
    return glow, g

glow_img, glow_mask = radial_glow(520, (90, 70, 220), 0.85)

vignette = Image.new("L", (W, H), 0)
vd = ImageDraw.Draw(vignette)
for i in range(40):
    inset = -60 + i * 6
    vd.rectangle([inset, inset, W - inset, H - inset], outline=int(255 * (1 - i / 40) ** 2))
vignette = vignette.filter(ImageFilter.GaussianBlur(40))

def render(i):
    t = i / N
    img = bg.copy()

    # pulsing glow behind title
    pulse = 0.55 + 0.18 * math.sin(2 * math.pi * 1.1 * t)
    g = glow_img.copy()
    if pulse != 1.0:
        g = g.point(lambda v, p=pulse: int(v * p))
    img.paste(g, (W // 2 - 260, H // 2 - 260), glow_mask)

    d = ImageDraw.Draw(img, "RGBA")

    # orbiting particles
    for k in range(9):
        ang = 2 * math.pi * (t * 0.9 + k / 9)
        rad_x = 250 + 30 * math.sin(2 * math.pi * (t * 1.4 + k / 5))
        rad_y = rad_x * 0.52
        x = W / 2 + rad_x * math.cos(ang)
        y = H / 2 + rad_y * math.sin(ang)
        rr = 3.5 + 2.5 * (0.5 + 0.5 * math.sin(2 * math.pi * (t * 2.2 + k / 3)))
        col = ACCENT[k % len(ACCENT)]
        d.ellipse([x - rr, y - rr, x + rr, y + rr], fill=col + (215,))

    # expanding thin rings
    for k in range(3):
        ph = (t * 1.5 + k / 3) % 1.0
        rx = 70 + 300 * ph
        ry = rx * 0.52
        a = int(120 * (1 - ph) ** 2)
        d.ellipse([W/2 - rx, H/2 - ry, W/2 + rx, H/2 + ry], outline=(140, 190, 255, a), width=2)

    # title
    title = "NARA"
    size = int(96 * (0.86 + 0.14 * ease_out(clamp(t / 0.55))))
    f = ImageFont.truetype(FONT_B, size)
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer)
    spacing = size * 0.10
    widths = [ld.textlength(ch, font=f) for ch in title]
    total = sum(widths) + spacing * (len(title) - 1)
    x = (W - total) / 2
    y = H / 2 - size * 0.62
    ta = int(255 * ease_out(clamp((t - 0.10) / 0.5)))
    for ch, w in zip(title, widths):
        ld.text((x, y), ch, font=f, fill=(255, 255, 255, ta))
        x += w + spacing
    layer = layer.filter(ImageFilter.GaussianBlur(max(0.0, (1 - ease_out(clamp((t - 0.10) / 0.45))) * 6)))
    img = Image.alpha_composite(img.convert("RGBA"), layer).convert("RGB")

    # subtitle
    d = ImageDraw.Draw(img, "RGBA")
    sub = "Asisten AI serba bisa"
    fs = ImageFont.truetype(FONT_R, 26)
    sa = int(235 * ease_out(clamp((t - 0.42) / 0.4)))
    sw = d.textlength(sub, font=fs)
    d.text(((W - sw) / 2, H / 2 + 44), sub, font=fs, fill=(220, 226, 255, sa))

    # underline that draws itself
    uw = 150 * ease_out(clamp((t - 0.55) / 0.45))
    if uw > 1:
        cy = H / 2 + 96
        d.line([(W/2 - uw/2, cy), (W/2 + uw/2, cy)], fill=(0, 224, 255, 220), width=3)

    # fade out at the end
    fade = clamp((t - 0.88) / 0.12)
    if fade > 0:
        ov = Image.new("RGB", (W, H), (0, 0, 0))
        img = Image.blend(img, ov, fade * 0.95)

    img.paste(Image.new("RGB", (W, H), (0, 0, 0)), (0, 0), vignette.point(lambda v: int(v * 0.55)))
    return img

frames = []
for i in range(N):
    fr = render(i)
    fr.save(os.path.join(FRAMES, f"f_{i:04d}.png"))
    frames.append(fr)

ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
mp4 = os.path.join(OUT, "nara_animasi.mp4")
subprocess.run([ffmpeg, "-y", "-loglevel", "error", "-framerate", str(FPS),
                "-i", os.path.join(FRAMES, "f_%04d.png"),
                "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18",
                "-movflags", "+faststart", mp4], check=True)

gif = os.path.join(OUT, "nara_animasi.gif")
small = [f.resize((480, 270), Image.LANCZOS) for f in frames[::2]]
small[0].save(gif, save_all=True, append_images=small[1:], duration=int(1000/FPS*2),
              loop=0, optimize=True, disposal=2)

for p in (mp4, gif):
    print(p, round(os.path.getsize(p)/1024, 1), "KB")
