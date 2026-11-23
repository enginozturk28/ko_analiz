# -*- coding: utf-8 -*-
"""KO Takip — yeni arayüzün pencereleri.

Arayüz bir web sayfasıdır; Windows'ta hazır gelen Microsoft Edge'in 'uygulama kipi' (--app) ile adres çubuğu olmayan
ayrı bir pencerede açılır (Edge yoksa Chrome, o da yoksa varsayılan tarayıcı). Ek kütüphane gerekmez. Edge kendi ayrı
profil klasörünü kullanır (%LOCALAPPDATA%\\KO_Takip\\pencere): tarayıcı geçmişine/oturumlarına dokunmaz.

Pencere kapatılınca uygulama tepside çalışmaya devam eder. 'kucuk' pencere, üstte duran küçük özettir (eski adı
'mini'). Oyunun üstündeki saydam 'mini' pencere tarayıcı penceresi değildir: overlay.py."""
import os, sys, time, threading, subprocess, webbrowser

import capture

IS_WIN = sys.platform.startswith("win")
TITLES = {"main": "KO Takip", "kucuk": "KO Takip küçük"}
OLD_TITLES = ("KO Takip mini",)                  # 4.8 ve öncesinin 'mini' penceresi (güncellemeden kalmış olabilir)
SIZES = {"main": (1380, 920), "kucuk": (360, 176)}

if IS_WIN:
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                    wintypes.UINT]
    user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.GetSystemMetrics.argtypes = [ctypes.c_int]


def find_browser():
    """Uygulama kipini destekleyen tarayıcı: önce Edge, sonra Chrome."""
    cands = []
    for env in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
        base = os.environ.get(env)
        if base:
            cands.append(os.path.join(base, "Microsoft", "Edge", "Application", "msedge.exe"))
    for env in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
        base = os.environ.get(env)
        if base:
            cands.append(os.path.join(base, "Google", "Chrome", "Application", "chrome.exe"))
    for c in cands:
        if os.path.exists(c):
            return c
    return None


class Shell(object):
    def __init__(self, server):
        self.server = server
        self.browser = find_browser() if IS_WIN else None
        base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
        self.profile = os.path.join(base, "KO_Takip", "pencere")

    # ------------------------------------------------------------ pencere bulma
    def hwnd(self, name):
        if not IS_WIN:
            return None
        want = TITLES.get(name, name)
        for w in capture.list_windows():
            t = w["title"].strip()
            if (w["proc"] or "").lower() not in ("msedge.exe", "chrome.exe"):
                continue
            # başlık sayfanın adıdır; tarayıcı başına/sonuna kendi ekini koyabilir ("KO Takip - Microsoft Edge")
            if t == want or t.startswith(want + " -") or t.endswith("- " + want) or (" - " + want + " - ") in t:
                return w["hwnd"]
        return None

    def titles(self):
        """Teşhis: açık tarayıcı pencerelerinin başlıkları (anahtar içeren adres çubuğu metni kırpılır)."""
        if not IS_WIN:
            return []
        out = []
        for w in capture.list_windows():
            if (w["proc"] or "").lower() in ("msedge.exe", "chrome.exe"):
                t = w["title"].strip()
                out.append("%s: %r" % (w["proc"], t.split("?k=")[0][:60]))
        return out

    def exists(self, name):
        """Pencere açık mı (simge durumunda olsa da)? Bilinemiyorsa (uygulama kipi yok / Windows değil) None."""
        if not (IS_WIN and self.browser):
            return None
        return self.hwnd(name) is not None

    def close_all(self):
        for n in tuple(TITLES) + OLD_TITLES:
            try:
                self.close(n)
            except Exception:
                pass

    # ------------------------------------------------------------ açma
    def open(self, name="main"):
        url = self.server.url("kucuk" if name == "kucuk" else "canli", name)
        w, h = SIZES[name]
        if self.browser:
            args = [self.browser, "--app=" + url, "--user-data-dir=" + self.profile, "--no-first-run",
                    "--no-default-browser-check", "--disable-sync", "--disable-extensions", "--disable-background-mode",
                    "--window-size=%d,%d" % (w, h)]
            if name == "kucuk":
                x = max(0, user32.GetSystemMetrics(0) - w - 24) if IS_WIN else 40
                args.append("--window-position=%d,%d" % (x, 60))
            try:
                os.makedirs(self.profile, exist_ok=True)
                self._spawn(args)
                if name == "kucuk":
                    threading.Thread(target=self._place_small, daemon=True).start()
                return True
            except Exception:
                pass
        try:
            webbrowser.open(url)
            return True
        except Exception:
            return False

    @staticmethod
    def _spawn(args):
        """Tarayıcıyı ayrı süreç olarak başlatır. Tek dosyalık exe'den çalışırken (PyInstaller) sürecin DLL arama
        klasörü ve ortam değişkenleri exe'nin geçici klasörünü gösterir; tarayıcıya bunlar taşınmamalı."""
        env = None
        mei = getattr(sys, "_MEIPASS", None)
        try:
            import updater
            env = updater.clean_env()
            env.pop("PYINSTALLER_RESET_ENVIRONMENT", None)
        except Exception:
            env = None
        if IS_WIN and mei:
            ctypes.windll.kernel32.SetDllDirectoryW(None)
        try:
            subprocess.Popen(args, close_fds=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, env=env,
                             creationflags=0x00000008 if IS_WIN else 0)                         # DETACHED_PROCESS
        finally:
            if IS_WIN and mei:
                ctypes.windll.kernel32.SetDllDirectoryW(mei)

    def _place_small(self):
        """Küçük pencere açılınca: boyutunu ayarla, sağ üste koy, her zaman üstte tut."""
        w, h = SIZES["kucuk"]
        for _ in range(40):
            time.sleep(0.25)
            hw = self.hwnd("kucuk")
            if hw:
                x = max(0, user32.GetSystemMetrics(0) - w - 24)
                user32.SetWindowPos(hw, -1, x, 60, w, h, 0x0040)          # HWND_TOPMOST, SWP_SHOWWINDOW
                return

    def show(self, name="main"):
        hw = self.hwnd(name)
        if hw:
            user32.ShowWindow(hw, 9)                                      # SW_RESTORE
            user32.SetForegroundWindow(hw)
            return True
        return self.open(name)

    def close(self, name):
        hw = self.hwnd(name)
        if hw:
            user32.PostMessageW(hw, 0x0010, 0, 0)                         # WM_CLOSE

    def toggle(self, name):
        if self.hwnd(name):
            self.close(name)
        else:
            self.open(name)

    def set_topmost(self, name, on):
        hw = self.hwnd(name)
        if hw:
            user32.SetWindowPos(hw, -1 if on else -2, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)   # NOSIZE | NOMOVE | NOACTIVATE

    def flash(self):
        """Uyarıda görev çubuğundaki pencereyi yanıp söndür."""
        hw = self.hwnd("main")
        if not hw:
            return
        try:
            class FLASHWINFO(ctypes.Structure):
                _fields_ = [("cbSize", ctypes.c_uint), ("hwnd", ctypes.c_void_p), ("dwFlags", ctypes.c_uint),
                            ("uCount", ctypes.c_uint), ("dwTimeout", ctypes.c_uint)]
            info = FLASHWINFO(ctypes.sizeof(FLASHWINFO), hw, 0x3 | 0xC, 0, 0)
            ctypes.windll.user32.FlashWindowEx(ctypes.byref(info))
        except Exception:
            pass
