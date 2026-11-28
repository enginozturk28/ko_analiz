# -*- coding: utf-8 -*-
"""Sistem tepsisi simgesi (pystray). pystray yoksa ya da çalışmazsa sessizce devre dışı kalır."""
import threading

from PIL import Image, ImageDraw, ImageFont

try:
    import pystray
except Exception:  # pragma: no cover
    pystray = None


def make_icon_image(size=64):
    gold, dark = (214, 170, 60, 255), (24, 31, 46, 255)
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([1, 1, size - 2, size - 2], radius=size // 5, fill=dark, outline=gold,
                        width=max(2, size // 20))
    font = None
    for name in ("arialbd.ttf", "DejaVuSans-Bold.ttf", "segoeuib.ttf"):
        try:
            font = ImageFont.truetype(name, int(size * 0.44))
            break
        except Exception:
            pass
    if font is None:
        font = ImageFont.load_default()
    box = d.textbbox((0, 0), "KO", font=font)
    w, h = box[2] - box[0], box[3] - box[1]
    d.text(((size - w) / 2 - box[0], (size - h) / 2 - box[1]), "KO", fill=gold, font=font)
    return img


def _bg(fn):
    """Menü işini ayrı iş parçacığında çalıştırır. Tepsi simgesinin iş parçacığı Windows mesajlarını işler; bir menü işi
    orada beklerse (ör. motorun kilidini) simge ve ona mesaj gönderen herkes takılır. (4.15'e kadar işler doğrudan o
    iş parçacığında çalışıyordu: 'Çıkış' motoru beklerken uygulama kapanamıyordu.)"""
    if fn:
        threading.Thread(target=fn, name="tepsi-isi", daemon=True).start()


class Tray(object):
    """Menü: Göster, Başlat, Durdur ve Rapor, Çıkış. Menü işleri ayrı iş parçacığında çalışır (bkz. _bg); durum
    soruları (çalışıyor mu, duraklatıldı mı) tepsi iş parçacığında çağrılır ve BEKLEMEMELİDİR."""

    def __init__(self, on_show, on_start, on_stop, on_quit, is_running, on_pause=None, is_paused=lambda: False,
                 on_small=None, on_mini=None, mini_on=lambda: False):
        self.icon = None
        if pystray is None:
            return
        try:
            menu = pystray.Menu(
                pystray.MenuItem("Göster", lambda icon, item: _bg(on_show), default=True),
                pystray.MenuItem("Küçük pencere", lambda icon, item: _bg(on_small), visible=on_small is not None),
                pystray.MenuItem("Mini pencere (oyun üstü)", lambda icon, item: _bg(on_mini),
                                 checked=lambda item: bool(mini_on()), visible=on_mini is not None),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem("Başlat", lambda icon, item: _bg(on_start), enabled=lambda item: not is_running()),
                pystray.MenuItem(lambda item: "Devam et" if is_paused() else "Duraklat",
                                 lambda icon, item: _bg(on_pause), enabled=lambda item: is_running()),
                pystray.MenuItem("Durdur ve Rapor", lambda icon, item: _bg(on_stop), enabled=lambda item: is_running()),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem("Çıkış", lambda icon, item: _bg(on_quit)))
            self.icon = pystray.Icon("ko_takip", make_icon_image(64), "KO Takip", menu)
            self.icon.run_detached()
        except Exception:
            self.icon = None

    @property
    def ok(self):
        return self.icon is not None

    def notify(self, text, title="KO Takip"):
        if self.icon:
            try:
                self.icon.notify(text[:250], title)
            except Exception:
                pass

    def set_title(self, text):
        if self.icon:
            try:
                self.icon.title = text[:120]
            except Exception:
                pass

    def stop(self):
        if self.icon:
            try:
                self.icon.stop()
            except Exception:
                pass
            self.icon = None
