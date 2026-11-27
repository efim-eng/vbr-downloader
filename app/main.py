"""VBR Downloader: desktop window (pywebview) around engine.py."""
import json
import os
import subprocess
import sys
import threading
import time
import urllib.request

import webview

import engine

APP = "VBR Downloader"
BASE = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))


def _read_version():
    try:
        with open(os.path.join(BASE, "version.json"), encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {"version": "dev", "repo": ""}


VERSION = _read_version()


def config_dir():
    if os.name == "nt":
        d = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), APP)
    else:
        d = os.path.expanduser(f"~/Library/Application Support/{APP}")
    os.makedirs(d, exist_ok=True)
    return d


CFG = os.path.join(config_dir(), "settings.json")


def default_folder():
    return os.path.join(os.path.expanduser("~"), "Downloads", "VBR")


def load_settings():
    s = {"folder": default_folder(), "mode": "video"}
    try:
        with open(CFG, encoding="utf-8") as f:
            s.update(json.load(f))
    except Exception:
        pass
    return s


def save_settings(s):
    try:
        with open(CFG, "w", encoding="utf-8") as f:
            json.dump(s, f, ensure_ascii=False, indent=1)
    except Exception:
        pass


def open_path(path, reveal=False):
    if not path or not os.path.exists(path):
        return
    if os.name == "nt":
        if reveal:
            subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
        else:
            os.startfile(path)
    else:
        subprocess.Popen(["open", "-R", path] if reveal else ["open", path])


class Api:
    def __init__(self):
        self.settings = load_settings()
        self.window = None
        self.dl = engine.Downloader(self._push)

    # called from JS
    def init(self):
        return {"settings": self.settings, "version": VERSION.get("version"),
                "jobs": [j.to_dict() for j in self.dl.jobs.values()]}

    def add(self, text, mode):
        urls = engine.find_urls(text)
        if not urls:
            return {"ok": False, "error": "Тут нет ссылки"}
        ids = [self.dl.add(u, mode, self.settings["folder"]) for u in urls]
        self.set("mode", mode)
        return {"ok": True, "ids": ids}

    def set(self, key, value):
        if key in ("mode", "folder"):
            self.settings[key] = value
            save_settings(self.settings)
        return self.settings

    def open_folder(self):
        os.makedirs(self.settings["folder"], exist_ok=True)
        open_path(self.settings["folder"])

    def reveal(self, path):
        open_path(path, reveal=True)

    def open_url(self, url):
        if url.startswith("https://"):
            import webbrowser
            webbrowser.open(url)

    # background
    def _push(self, job):
        if self.window:
            try:
                self.window.evaluate_js(f"window.vbr && vbr.update({json.dumps(job)})")
            except Exception:
                pass

    def check_update(self):
        repo, cur = VERSION.get("repo"), VERSION.get("version")
        if not repo or not cur or cur == "dev":
            return
        try:
            req = urllib.request.Request(
                f"https://api.github.com/repos/{repo}/releases/latest",
                headers={"User-Agent": APP})
            with urllib.request.urlopen(req, timeout=10) as r:
                data = json.load(r)
            tag = (data.get("tag_name") or "").lstrip("v")
            def v(s):
                return tuple(int(x) for x in s.split(".") if x.isdigit())
            if tag and v(tag) > v(cur):
                self.window.evaluate_js(
                    f"vbr.newVersion({json.dumps(tag)}, {json.dumps(data.get('html_url'))})")
        except Exception:
            pass


def main():
    api = Api()
    win = webview.create_window(
        APP, os.path.join(BASE, "ui", "index.html"), js_api=api,
        width=640, height=560, min_size=(560, 480), background_color="#0C0C0C")
    api.window = win

    def started():
        time.sleep(3)
        api.check_update()

    webview.start(started, debug=False)


if __name__ == "__main__":
    main()
