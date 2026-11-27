"""VBR Downloader engine: yt-dlp + ffmpeg, no GUI code here."""
import os
import re
import shutil
import subprocess
import sys
import threading
import queue
import uuid

import yt_dlp

MODES = ("video", "audio")

URL_RE = re.compile(r"https?://[^\s<>\"']+", re.I)
SUPPORTED_HOSTS = (
    "youtube.com", "youtu.be", "tiktok.com", "instagram.com",
    "vm.tiktok.com", "vt.tiktok.com", "music.youtube.com",
)

# Browsers to borrow a login from when a site asks for one (Instagram mostly).
BROWSERS_WIN = ("firefox", "edge", "chrome", "brave", "opera")
BROWSERS_MAC = ("safari", "chrome", "firefox", "edge", "brave", "arc")


def find_urls(text):
    return [u.rstrip(").,;") for u in URL_RE.findall(text or "")]


def is_supported(url):
    u = url.lower()
    return any(h in u for h in SUPPORTED_HOSTS)


def platform_of(url):
    u = url.lower()
    if "tiktok" in u:
        return "tiktok"
    if "instagram" in u:
        return "instagram"
    if "youtu" in u:
        return "youtube"
    return "web"


def ffmpeg_path():
    """Bundled ffmpeg first, then imageio-ffmpeg, then system."""
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    exe = "ffmpeg.exe" if os.name == "nt" else "ffmpeg"
    p = os.path.join(base, "bin", exe)
    if os.path.isfile(p):
        return p
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return shutil.which("ffmpeg")


def _no_window():
    if os.name == "nt":
        return {"creationflags": 0x08000000}  # CREATE_NO_WINDOW
    return {}


class Job:
    def __init__(self, url, mode, folder):
        self.id = uuid.uuid4().hex[:8]
        self.url = url
        self.mode = mode
        self.folder = folder
        self.platform = platform_of(url)
        self.title = url
        self.status = "queued"  # queued, downloading, processing, done, error
        self.progress = 0.0
        self.detail = ""
        self.file = None
        self.error = None

    def to_dict(self):
        return {k: getattr(self, k) for k in (
            "id", "url", "mode", "platform", "title", "status",
            "progress", "detail", "file", "error")}


class Downloader:
    def __init__(self, on_update, workers=2):
        self.on_update = on_update
        self.q = queue.Queue()
        self.jobs = {}
        self.ffmpeg = ffmpeg_path()
        for _ in range(workers):
            threading.Thread(target=self._worker, daemon=True).start()

    # public
    def add(self, url, mode, folder):
        if mode not in MODES:
            mode = "video"
        os.makedirs(folder, exist_ok=True)
        job = Job(url, mode, folder)
        self.jobs[job.id] = job
        self._emit(job)
        self.q.put(job)
        return job.id

    # internals
    def _emit(self, job):
        try:
            self.on_update(job.to_dict())
        except Exception:
            pass

    def _worker(self):
        while True:
            job = self.q.get()
            try:
                self._run(job)
            except Exception as e:  # never kill the worker
                job.status, job.error = "error", _human_error(str(e))
                self._emit(job)

    def _opts(self, job, cookies_browser=None):
        def hook(d):
            if d.get("status") == "downloading":
                total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
                got = d.get("downloaded_bytes") or 0
                if total:
                    # two streams (video+audio): show overall-ish progress
                    job.progress = min(99.0, got / total * 100)
                job.status = "downloading"
                sp = d.get("speed")
                job.detail = f"{sp / 1048576:.1f} MB/s" if sp else ""
                self._emit(job)
            elif d.get("status") == "finished":
                job.status = "processing"
                job.detail = "склейка"
                self._emit(job)

        o = {
            "outtmpl": os.path.join(job.folder, "%(title).120B [%(id)s].%(ext)s"),
            "windowsfilenames": True,
            "noplaylist": True,
            "quiet": True,
            "no_warnings": True,
            "noprogress": True,
            "progress_hooks": [hook],
            "ffmpeg_location": self.ffmpeg,
            "retries": 5,
            "fragment_retries": 5,
            "concurrent_fragment_downloads": 4,
            "overwrites": False,
        }
        if job.mode == "audio":
            o["format"] = "bestaudio/best"
            o["postprocessors"] = [{
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                "preferredquality": "320",
            }]
        else:
            # Highest resolution and fps first. At the same resolution prefer
            # H.264/AAC so the file opens everywhere without recoding.
            o["format"] = "bv*+ba/b"
            o["format_sort"] = ["res", "fps", "vcodec:h264", "acodec:aac",
                                "vbr", "abr", "size"]
            o["merge_output_format"] = "mp4/mkv"
        if cookies_browser:
            o["cookiesfrombrowser"] = (cookies_browser,)
        return o

    def _extract(self, job):
        try:
            with yt_dlp.YoutubeDL(self._opts(job)) as y:
                return y.extract_info(job.url, download=True), y
        except yt_dlp.utils.DownloadError as e:
            if not _needs_login(str(e)):
                raise
            last = e
        browsers = BROWSERS_WIN if os.name == "nt" else BROWSERS_MAC
        for b in browsers:
            job.detail = f"вход через {b}"
            self._emit(job)
            try:
                with yt_dlp.YoutubeDL(self._opts(job, b)) as y:
                    return y.extract_info(job.url, download=True), y
            except Exception as e:
                last = e
        raise RuntimeError("LOGIN:" + str(last))

    def _run(self, job):
        job.status = "downloading"
        self._emit(job)
        info, ydl = self._extract(job)
        if info.get("_type") == "playlist" and info.get("entries"):
            info = next(e for e in info["entries"] if e)
        job.title = info.get("title") or job.url
        path = _final_path(info, ydl)

        if job.mode == "video" and path and not _is_h264(info):
            job.status, job.detail, job.progress = "processing", "конвертация в mp4", 99
            self._emit(job)
            path = self._to_h264(path, job, info.get("duration"))

        job.file = path
        h = info.get("height")
        fps = info.get("fps")
        if job.mode == "audio":
            job.detail = "mp3 320"
        elif h:
            job.detail = f"mp4 {h}p" + (f"{round(fps)}" if fps and fps > 30 else "")
        else:
            job.detail = ""
        job.status, job.progress = "done", 100
        self._emit(job)

    def _to_h264(self, src, job=None, duration=None):
        base, _ = os.path.splitext(src)
        dst = base + ".mp4"
        tmp = base + ".converting.mp4"
        cmd = [self.ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i", src,
               "-map", "0:v:0", "-map", "0:a:0?",
               "-c:v", "libx264", "-crf", "16", "-preset", "fast",
               "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "320k",
               "-movflags", "+faststart", "-progress", "pipe:1", "-nostats", tmp]
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             text=True, encoding="utf-8", errors="replace",
                             **_no_window())
        err = []
        threading.Thread(target=lambda: err.extend(p.stderr), daemon=True).start()
        for line in p.stdout:
            if job and duration and line.startswith("out_time_us="):
                try:
                    pct = int(line.split("=")[1]) / 1e6 / duration * 100
                    job.detail = f"конвертация {min(99, int(pct))}%"
                    self._emit(job)
                except ValueError:
                    pass
        p.wait()
        if p.returncode != 0 or not os.path.isfile(tmp):
            if os.path.exists(tmp):
                os.remove(tmp)
            raise RuntimeError("Не получилось конвертировать видео: "
                               + "".join(err)[-200:])
        os.remove(src)
        os.replace(tmp, dst)
        return dst


def _final_path(info, ydl):
    reqs = info.get("requested_downloads") or []
    for r in reqs:
        p = r.get("filepath") or r.get("_filename")
        if p and os.path.isfile(p):
            return p
    p = info.get("filepath") or ydl.prepare_filename(info)
    return p if p and os.path.isfile(p) else p


def _is_h264(info):
    vc = (info.get("vcodec") or "").lower()
    ac = (info.get("acodec") or "").lower()
    ok_v = vc.startswith(("avc1", "h264"))
    ok_a = ac in ("", "none") or ac.startswith(("mp4a", "aac"))
    return ok_v and ok_a


def _needs_login(msg):
    m = msg.lower()
    return any(s in m for s in (
        "login", "log in", "sign in", "cookies", "rate-limit", "private",
        "not available", "requested content is not available", "confirm you"))


def _human_error(msg):
    m = msg.lower()
    if msg.startswith("LOGIN:"):
        return ("Нужен вход. Зайди в этот аккаунт в браузере (лучше Firefox"
                " или Safari) и попробуй снова.")
    if "unsupported url" in m:
        return "Эта ссылка не поддерживается."
    if "private" in m:
        return "Видео приватное."
    if "unavailable" in m or "not available" in m:
        return "Видео недоступно или удалено."
    if "urlopen error" in m or "timed out" in m or "connection" in m:
        return "Нет связи с сайтом. Проверь интернет."
    return msg.replace("ERROR: ", "")[:200]
