import math, os, subprocess, shutil, tempfile
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageChops

try:
    import imageio_ffmpeg
    FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
except Exception:
    FFMPEG = shutil.which("ffmpeg")

W, H, FPS, DUR = 800, 450, 30, 5
N = int(FPS * DUR)


def font(sz, bold=True):
    cands = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    ]
    for p in cands:
        if os.path.exists(p):
            return ImageFont.truetype(p, sz)
    return ImageFont.load_default()


F_TITLE = font(86)
F_SUB = font(22, bold=False)
F_TAG = font(15, bold=False)

base = Image.new("RGB", (W, H))
bd = ImageDraw.Draw(base)
for y in range(H):
    k = y / (H - 1)
    bd.line([(0, y), (W, y)], fill=(int(6 + 24 * k), int(10 + 26 * k), int(34 + 86 * k)))

# vignette supaya pojok tidak datar
vig = Image.new("L", (W, H), 0)
ImageDraw.Draw(vig).ellipse([-W * 0.25, -H * 0.35, W * 1.25, H * 1.35], fill=255)
vig = vig.filter(ImageFilter.GaussianBlur(90))

frames = []
for i in range(N):
    t = i / N
    tau = 2 * math.pi * t
    img = base.copy()
    d = ImageDraw.Draw(img)

    # cincin berputar
    for r_i, (rw, rh, spd, col) in enumerate([
        (250, 150, 1.0, (52, 96, 168)),
        (190, 108, -1.6, (40, 76, 140)),
    ]):
        off = tau * spd + r_i * 0.8
        for k in range(2):
            a0 = math.degrees(off) + k * 180
            d.arc([W / 2 - rw, H / 2 - rh, W / 2 + rw, H / 2 + rh],
                  a0, a0 + 110, fill=col, width=2)

    # partikel orbit
    for j in range(18):
        ang = tau + 2 * math.pi * j / 18
        rad = 150 + 30 * math.sin(tau * 1.5 + j * 0.9)
        cx = W / 2 + rad * math.cos(ang) * 1.55
        cy = H / 2 + rad * math.sin(ang) * 0.82
        s = 2.0 + 2.6 * abs(math.sin(tau * 2 + j))
        col = (110 + int(100 * abs(math.cos(ang))), 200, 255)
        d.ellipse([cx - s, cy - s, cx + s, cy + s], fill=col)

    # glow inti
    glow = Image.new("RGB", (W, H), (0, 0, 0))
    pr = 78 + 14 * math.sin(tau * 2)
    ImageDraw.Draw(glow).ellipse([W / 2 - pr, H / 2 - pr, W / 2 + pr, H / 2 + pr],
                                 fill=(40, 96, 190))
    img = ImageChops.add(img, glow.filter(ImageFilter.GaussianBlur(46)))
    img = ImageChops.multiply(img, Image.merge("RGB", (vig, vig, vig)))
    img = Image.blend(base, img, 1.0)

    # kilau menyapu
    sweep = Image.new("L", (W, H), 0)
    sx = -300 + (t * (W + 600))
    ImageDraw.Draw(sweep).polygon(
        [(sx, 0), (sx + 150, 0), (sx + 40, H), (sx - 110, H)], fill=70)
    sweep = sweep.filter(ImageFilter.GaussianBlur(38))
    white = Image.new("RGB", (W, H), (120, 170, 255))
    img = ImageChops.add(img, Image.composite(white, Image.new("RGB", (W, H)), sweep))

    # teks
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer)
    bob = 7 * math.sin(tau * 1.5)
    bb = ld.textbbox((0, 0), "NARA", font=F_TITLE)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    ld.text(((W - tw) / 2 - bb[0], (H - th) / 2 - bb[1] - 26 + bob), "NARA",
            font=F_TITLE, fill=(255, 255, 255, 242))
    sub = "asisten AI serba bisa"
    sb = ld.textbbox((0, 0), sub, font=F_SUB)
    ld.text(((W - (sb[2] - sb[0])) / 2 - sb[0], H / 2 + 44 + bob * 0.5), sub,
            font=F_SUB, fill=(170, 215, 255, 235))
    tag = "animasi dibuat secara programatik"
    tb = ld.textbbox((0, 0), tag, font=F_TAG)
    ld.text(((W - (tb[2] - tb[0])) / 2 - tb[0], H - 44), tag,
            font=F_TAG, fill=(120, 160, 205, 210))
    img = Image.alpha_composite(img.convert("RGBA"), layer).convert("RGB")
    frames.append(img)

small = [f.resize((640, 360), Image.LANCZOS).quantize(colors=96, dither=Image.FLOYDSTEINBERG)
         for f in frames[::2]]
small[0].save("nara_animasi.gif", save_all=True, append_images=small[1:],
              duration=int(2000 / FPS), loop=0, optimize=True)
print("GIF:", round(os.path.getsize("nara_animasi.gif") / 1024), "KB", "15fps 640x360")

if FFMPEG:
    tmp = tempfile.mkdtemp()
    for idx, fr in enumerate(frames):
        fr.save(os.path.join(tmp, f"f{idx:04d}.png"))
    subprocess.run([FFMPEG, "-y", "-loglevel", "error", "-framerate", str(FPS),
                    "-i", os.path.join(tmp, "f%04d.png"), "-c:v", "libx264",
                    "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
                    "nara_animasi.mp4"], check=True)
    shutil.rmtree(tmp)
    print("MP4:", round(os.path.getsize("nara_animasi.mp4") / 1024), "KB")
else:
    print("ffmpeg tidak tersedia")
print("SELESAI", N, "frame", f"{W}x{H} @{FPS}fps", f"{DUR}s")
