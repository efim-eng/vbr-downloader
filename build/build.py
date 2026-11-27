"""Build VBR Downloader for the current OS. Run from repo root:
    python build/build.py <version>
Produces dist/VBR Downloader (Windows folder) or dist/VBR Downloader.app (Mac).
"""
import json
import os
import shutil
import subprocess
import sys

import imageio_ffmpeg
import PyInstaller.__main__

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.path.join(ROOT, "app")
version = sys.argv[1] if len(sys.argv) > 1 else "dev"
repo = os.environ.get("GITHUB_REPOSITORY", "")

with open(os.path.join(APP, "version.json"), "w") as f:
    json.dump({"version": version, "repo": repo}, f)

# icons from the vector mark (Pillow only, no binary files in the repo)
def make_icons():
    import re
    from PIL import Image, ImageDraw
    svg = open(os.path.join(APP, "ui", "assets", "mark.svg"), encoding="utf-8").read()
    vb = [float(x) for x in re.search(r'viewBox="([^"]+)"', svg).group(1).split()]
    d = re.search(r' d="([^"]+)"', svg).group(1)
    polys, cur, x, y = [], [], 0.0, 0.0
    for cmd, args in re.findall(r"([MLHVZ])([^MLHVZ]*)", d):
        n = [float(v) for v in args.split()]
        if cmd == "M":
            if cur: polys.append(cur)
            x, y = n; cur = [(x, y)]
        elif cmd == "L":
            x, y = n; cur.append((x, y))
        elif cmd == "H":
            x = n[0]; cur.append((x, y))
        elif cmd == "V":
            y = n[0]; cur.append((x, y))
        elif cmd == "Z":
            polys.append(cur); cur = []
    S = 1024
    side = max(vb[2], vb[3]) / 0.70
    k = S / side
    ox = vb[0] + vb[2] / 2 - side / 2
    oy = vb[1] + vb[3] / 2 - side / 2
    big = Image.new("RGBA", (S * 4, S * 4), "#0C0C0C")
    dr = ImageDraw.Draw(big)
    for poly in polys:
        dr.polygon([((px - ox) * k * 4, (py - oy) * k * 4) for px, py in poly], fill="#2DE388")
    img = big.resize((S, S), Image.LANCZOS)
    out = os.path.join(ROOT, "build")
    img.save(os.path.join(out, "icon.png"))
    img.save(os.path.join(out, "icon.ico"), sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    img.save(os.path.join(out, "icon.icns"))


make_icons()

# fonts: Geist from npm if not present
fonts = os.path.join(APP, "ui", "fonts")
if not os.path.isfile(os.path.join(fonts, "Geist-Variable.woff2")):
    tmp = os.path.join(ROOT, "pyi-work", "npm")
    os.makedirs(tmp, exist_ok=True)
    subprocess.run("npm i --silent --prefix . geist", shell=True, cwd=tmp, check=True)
    g = os.path.join(tmp, "node_modules", "geist", "dist", "fonts")
    os.makedirs(fonts, exist_ok=True)
    shutil.copy2(os.path.join(g, "geist-sans", "Geist-Variable.woff2"), fonts)
    shutil.copy2(os.path.join(g, "geist-mono", "GeistMono-Variable.woff2"), fonts)
    shutil.copy2(os.path.join(tmp, "node_modules", "geist", "LICENSE.txt"), os.path.join(fonts, "LICENSE.txt"))

# bundle ffmpeg
bindir = os.path.join(APP, "bin")
shutil.rmtree(bindir, ignore_errors=True)
os.makedirs(bindir)
src = imageio_ffmpeg.get_ffmpeg_exe()
dst = os.path.join(bindir, "ffmpeg.exe" if os.name == "nt" else "ffmpeg")
shutil.copy2(src, dst)
os.chmod(dst, 0o755)
enc = subprocess.run([dst, "-hide_banner", "-encoders"], capture_output=True, text=True).stdout
for need in ("libx264", "libmp3lame", " aac "):
    if need not in enc:
        sys.exit(f"bundled ffmpeg lacks {need.strip()}")

sep = ";" if os.name == "nt" else ":"
icon = os.path.join(ROOT, "build", "icon.ico" if os.name == "nt" else "icon.icns")
args = [
    os.path.join(APP, "main.py"),
    "--name", "VBR Downloader",
    "--windowed", "--noconfirm", "--clean",
    "--icon", icon,
    "--add-data", f"{os.path.join(APP, 'ui')}{sep}ui",
    "--add-data", f"{os.path.join(APP, 'bin')}{sep}bin",
    "--add-data", f"{os.path.join(APP, 'version.json')}{sep}.",
    "--collect-all", "webview",
    "--collect-all", "yt_dlp",
    "--collect-submodules", "curl_cffi",
    "--paths", APP,
    "--workpath", os.path.join(ROOT, "pyi-work"),
    "--specpath", os.path.join(ROOT, "pyi-work"),
    "--distpath", os.path.join(ROOT, "dist"),
]
if sys.platform == "darwin":
    args += ["--osx-bundle-identifier", "com.vbrmusic.downloader"]
PyInstaller.__main__.run(args)
