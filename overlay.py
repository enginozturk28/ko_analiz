# -*- coding: utf-8 -*-
"""KO Takip — mini pencere: oyunun üstünde duran, arka planı SAYDAM küçük gösterge (oyun içi sohbet/ses
katmanları gibi). Yalnızca kritik sayıları satır satır gösterir: süre, kazanç, TL karşılığı, saatlik ortalama, mob.

Tarayıcı penceresi saydam olamadığı için bu pencere yereldir (tkinter). Kendi iş parçacığında çalışır; bütün tkinter
çağrıları o iş parçacığından yapılır. Pencere tıklamaları geçirir (oyuna gider) ve odak almaz; açıp kapatmak için
ana penceredeki düğme ya da tepsi menüsü kullanılır. Oyun 'pencere' ya da 'kenarlıksız pencere' kipinde olmalıdır;
tam ekran (exclusive) kipte hiçbir pencere oyunun üstünde görünmez."""
import sys, time, threading

KEY = "#010203"                 # saydam sayılan renk (yazı kenarları koyu kalsın diye siyaha yakın)
EDGE = "#06080B"                # yazının kenar çizgisi (KEY ile aynı OLMAMALI, yoksa o da saydamlaşır)
COLORS = {"fg": "#E8ECF1", "mut": "#B4BECC", "gold": "#F0C255", "green": "#4BE09A", "cyan": "#6FD0FF",
          "red": "#FF6B6F", "amber": "#F6B44C"}
SIZES = {"kucuk": (9, 12), "orta": (10, 14), "buyuk": (12, 17)}      # (etiket, değer) punto
POSITIONS = ("sol-ust", "sol-orta", "sol-alt", "sag-ust", "sag-orta", "sag-alt")


class Overlay(object):
    def __init__(self, data_fn, cfg, area_fn=None, log_fn=None):
        """data_fn() -> [(etiket, değer, renk)] satırları; area_fn() -> (x, y, g, y, göster_mi) oyun alanı ya da None."""
        self.data_fn, self.cfg, self.area_fn = data_fn, cfg, area_fn
        self.log_fn = log_fn or (lambda t: None)
        self.want = False
        self.alive = False
        self.failed = ""
        self._stop = threading.Event()
        self._t = None

    # ------------------------------------------------------------ dışarıdan (herhangi bir iş parçacığı)
    def show(self):
        self.want = True
        if not (self._t and self._t.is_alive()):
            self._stop.clear()
            self._t = threading.Thread(target=self._run, name="mini-pencere", daemon=True)
            self._t.start()

    def hide(self):
        self.want = False

    def toggle(self):
        (self.hide if self.want else self.show)()
        return self.want

    def visible(self):
        return bool(self.want and not self.failed)

    def stop(self):
        self.want = False
        self._stop.set()

    # ------------------------------------------------------------ pencere (kendi iş parçacığı)
    def _run(self):
        try:
            import tkinter as tk
            from tkinter import font as tkfont
            root = tk.Tk()
        except Exception as e:                       # tkinter yok / ekran yok
            self.failed = "mini pencere açılamadı: %s" % e
            self.log_fn(self.failed)
            return
        self.failed = ""
        try:
            root.withdraw()
            root.overrideredirect(True)
            root.title("KO Takip mini")
            root.config(bg=KEY)
            root.attributes("-topmost", True)
            try:
                root.attributes("-transparentcolor", KEY)
            except Exception:
                pass                                 # Windows dışı: düz koyu zemin
            cv = tk.Canvas(root, bg=KEY, highlightthickness=0, bd=0, width=10, height=10)
            cv.pack()
            family = "Segoe UI" if "Segoe UI" in tkfont.families(root) else "TkDefaultFont"
            st = {"shown": False, "sig": None, "geo": None, "click": False, "fonts": {}}

            def fonts():
                size = SIZES.get(self.cfg.get("overlay_size"), SIZES["orta"])
                if st["fonts"].get("size") != size:
                    st["fonts"] = {"size": size, "k": tkfont.Font(root=root, family=family, size=size[0]),
                                   "v": tkfont.Font(root=root, family=family, size=size[1], weight="bold")}
                    st["sig"] = None
                return st["fonts"]

            def text(x, y, s, font, color):
                for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (1, 1), (-1, 1), (1, -1), (0, 2), (2, 2)):
                    cv.create_text(x + dx, y + dy, text=s, font=font, fill=EDGE, anchor="nw")
                return cv.create_text(x, y, text=s, font=font, fill=color, anchor="nw")

            def draw(rows):
                f = fonts()
                cv.delete("all")
                y, w = 3, 10
                lh = f["v"].metrics("linespace")
                kw = max([f["k"].measure(k) for k, _v, _c in rows if k] or [0])
                for k, v, c in rows:
                    if k:
                        text(4, y + (lh - f["k"].metrics("linespace")) // 2 + 1, k, f["k"], COLORS["mut"])
                    x = 4 + (kw + 8 if kw else 0)
                    text(x, y, v, f["v"], COLORS.get(c, COLORS["fg"]))
                    w = max(w, x + f["v"].measure(v) + 8)
                    y += lh + 1
                cv.config(width=w, height=y + 5)
                return w, y + 5

            def place(w, h):
                area = None
                try:
                    area = self.area_fn() if self.area_fn else None
                except Exception:
                    area = None
                show = True
                if area:
                    ax, ay, aw, ah, show = area
                else:
                    ax, ay, aw, ah = 0, 0, root.winfo_screenwidth(), root.winfo_screenheight()
                pos = self.cfg.get("overlay_pos") if self.cfg.get("overlay_pos") in POSITIONS else "sol-orta"
                side, vert = pos.split("-")
                x = ax + 10 if side == "sol" else ax + aw - w - 10
                y = {"ust": ay + int(ah * 0.16), "orta": ay + (ah - h) // 2, "alt": ay + int(ah * 0.72) - h // 2}[vert]
                return max(0, x), max(0, y), show

            def clickthrough():
                """Tıklamaları oyuna geçir, odak alma, görev çubuğunda görünme (yalnızca Windows)."""
                if st["click"] or not sys.platform.startswith("win"):
                    return
                try:
                    import ctypes
                    u = ctypes.windll.user32
                    hw = u.GetParent(root.winfo_id()) or root.winfo_id()
                    ex = u.GetWindowLongW(hw, -20)
                    u.SetWindowLongW(hw, -20, ex | 0x00080000 | 0x00000020 | 0x00000080 | 0x08000000)
                    st["click"] = True          # LAYERED | TRANSPARENT | TOOLWINDOW | NOACTIVATE
                except Exception:
                    pass

            def tick():
                if self._stop.is_set():
                    root.destroy()
                    return
                try:
                    if not self.want:
                        if st["shown"]:
                            root.withdraw()
                            st["shown"] = False
                    else:
                        rows = [r for r in (self.data_fn() or []) if r and r[1]]
                        sig = (tuple(rows), self.cfg.get("overlay_size"))
                        if sig != st["sig"]:
                            st["sig"] = sig
                            st["wh"] = draw(rows or [("", "KO Takip", "mut")])
                        w, h = st["wh"]
                        x, y, show = place(w, h)
                        if not show:
                            if st["shown"]:
                                root.withdraw()
                                st["shown"] = False
                        else:
                            geo = "%dx%d+%d+%d" % (w, h, x, y)
                            if geo != st["geo"]:
                                root.geometry(geo)
                                st["geo"] = geo
                            if not st["shown"]:
                                root.deiconify()
                                st["shown"] = True
                                root.update_idletasks()
                                clickthrough()
                            a = max(30, min(100, int(self.cfg.get("overlay_alpha", 95) or 95))) / 100.0
                            if st.get("alpha") != a:
                                st["alpha"] = a
                                root.attributes("-alpha", a)
                            root.attributes("-topmost", True)
                except Exception as e:
                    if not st.get("logged"):         # tek seferlik hata pencereyi kalıcı kapatmasın; bir kez kayda geç
                        st["logged"] = True
                        self.log_fn("mini pencere hatası: %r" % (e,))
                root.after(500, tick)

            self.alive = True
            root.after(50, tick)
            root.mainloop()
        except Exception as e:
            self.failed = "mini pencere hatası: %r" % (e,)
            self.log_fn(self.failed)
        finally:
            self.alive = False
