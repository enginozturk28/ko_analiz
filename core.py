# -*- coding: utf-8 -*-
"""KO Takip - çekirdek: ekran okuma, algılama, drop sayacı, rapor.
Sadece ekran görüntüsüne bakar; oyuna müdahale etmez, oyun belleğine dokunmaz."""
import os, re, sys, json, time, difflib, datetime, html, collections, threading

import numpy as np
import cv2

import safeio, ocrpaket

# 5.0: OpenCV tek iş parçacığıyla çalışır. Uygulamanın işlediği kesitler küçüktür (mesaj kutusu 430x272, barlar, altın
# alanı): OpenCV'nin iş parçacığı havuzu (çekirdek sayısı kadar: 16 çekirdekte 16) bunlarda hız kazandırmaz, ama havuzun
# boşta bekleyen iş parçacıkları işlemciyi meşgul eder. Ölçüm (2.12.2026, gerçek kareler, saniyede 4 tur, OCR'sız):
# 16 iş parçacığıyla bir çekirdeğin %42'si, tek iş parçacığıyla %8'i; tur süresi aynı (19-20 ms). Canlı uygulamada
# sürecin yükünün beşte dördü buydu. Zayıf bilgisayarda bu yük oyunla ve Tesseract'la aynı çekirdekleri paylaşır.
try:
    cv2.setNumThreads(1)
except Exception:
    pass

VERSION = "5.4"
# Deneme derlemesinin etiketi (5.0): yayınlanmış sürümle karıştırılmasın diye arayüzde sürümün yanında ve durum.json'da
# görünür. Sürüm numarası DEĞİŞMEZ (güncelleme denetimi yayınlanan sürümü yine önerir). Yayınlanan sürümde boştur:
# yayinla.py sürümü yazarken boşaltır.
BUILD = ""
FROZEN = getattr(sys, "frozen", False)
# Ayarlar, raporlar, geçmiş: exe'nin / betiğin yanında. Gömülü dosyalar (Tesseract): exe'nin içinde.
APP_DIR = os.path.dirname(os.path.abspath(sys.executable if FROZEN else __file__))
RES_DIR = getattr(sys, "_MEIPASS", APP_DIR)
HERE = APP_DIR

TESS_INFO = {"path": "", "note": ""}          # hangi Tesseract kullanılıyor (teşhis kaydı için)


def tesseract_setup():
    """Tesseract'ı arar ve pytesseract'a bağlar. İçe aktarmada bir kez çağrılır; OCR bileşeni sonradan indirilirse
    (5.0; bkz. ocrpaket, Engine.ocr_ensure) yeniden çağrılır. Dönüş: kullanılan tesseract yolu ya da "".
    Sıra: uygulamanın kendi Tesseract'ı (exe'nin içindeki / daha önce açılmış / exe'nin yanındaki paket; yalnızca exe
    olarak çalışırken) -> eski derleme düzeni -> bilgisayarda kurulu Tesseract."""
    if pytesseract is None:
        return ""
    exe = "tesseract.exe" if os.name == "nt" else "tesseract"
    own, note = ocrpaket.find(exe, RES_DIR, APP_DIR) if FROZEN else (None, "")
    TESS_INFO.update(path="", note=note)
    for p in (own or "",                                           # uygulamanın kendi Tesseract'ı (ayrı klasöre açılır)
              os.path.join(RES_DIR, "tesseract", exe),            # eski derleme düzeni
              os.path.join(APP_DIR, "tesseract", exe),
              r"C:\Program Files\Tesseract-OCR\tesseract.exe",
              r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
              os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Tesseract-OCR", "tesseract.exe")):
        if p and os.path.exists(p):
            pytesseract.pytesseract.tesseract_cmd = p
            TESS_INFO["path"] = p
            td = os.path.join(os.path.dirname(p), "tessdata")
            if os.path.isdir(td) and (p == own or os.path.dirname(p).startswith((RES_DIR, APP_DIR))):
                os.environ["TESSDATA_PREFIX"] = td         # uygulamanın kendi Tesseract'ı kendi dil dosyasını bulsun
            return p
    return ""


try:
    import pytesseract
except ImportError:  # pragma: no cover
    pytesseract = None
tesseract_setup()

# ---------------------------------------------------------------- ayarlar
DEFAULT_CONFIG = {
    # bölgeler: [x0, y0, x1, y1] (birincil monitörün piksel koordinatları)
    "regions": {
        "log":   [1323, 351, 1664, 1007],   # sistem/loot mesajları kutusu
        "alert": [480, 330, 1440, 750],     # ekran ortası: DC / ölüm kutusu
        "hud":   [13, 10, 237, 29],         # sol üst: karakter adı
        "chat":  [198, 825, 835, 985],      # sohbet kutusu (Genie mesajları)
        "party_hp": [1660, 160, 1810, 580], # sağdaki parti paneli (can barları)
        "inventory": [1549, 415, 1899, 613], # envanter penceresindeki ana slot ızgarası (7x4)
        "gold": [1596, 378, 1726, 396],     # envanterdeki altın miktarı (ör. 3.703.472)
        "self": [14, 30, 254, 76],          # sol üst: kendi can ve mana barların (karakter adının altı)
    },
    "alarm_sound": True,
    "topmost": False,
    "autosave_min": 5,
    "fps": 3,
    "only_blue": True,      # drop satırları mavi renktedir
    "capture": "auto",      # auto: önce oyun penceresinden, olmazsa ekrandan | window | screen
    "game_process": "KnightOnline.exe", "game_title": "",
    # bölgelerin bulunduğu / kaydedildiği oyun görüntüsünün boyutu [genişlik, yükseklik]; boş = bilinmiyor (4.17 ve öncesi).
    # Görüntünün boyutu bundan farklıysa (yeni monitör / çözünürlük) bölgeler yeniden bulunur (autodetect.refit).
    "regions_size": [],
    "ui_scale": 1.0,             # bölgelerin bulunduğu / kaydedildiği arayüz ölçeği (oyun ayarı; takipte değişirse yeniden bulunur)
    # uyarılar (aç/kapa)
    "alarm_dead": True, "alarm_dc": True, "alarm_party": True, "alarm_game": True,
    "genie_enabled": True, "genie_minutes": 5, "genie_party": False,
    "hp_enabled": True, "hp_threshold": 30, "hp_seconds": 3,
    "gold_enabled": True,
    "party_coin_est": True,     # diğer parti üyelerine benim topladığım kadar coin yaz (parti kazancı tahmini)
    "self_enabled": True, "self_hp_enabled": True, "self_hp_threshold": 20,   # kendi can/mana barların
    "alarm_freeze": True, "freeze_sec": 45,                                    # oyun dondu / yanıt vermiyor
    "alarm_read": True,         # mesaj kutusu izlenemiyor (kutu küçük / üstü örtülü): drop ve coin satırları kaçar
    "inv_warn_min": 10,         # envanter şu kadar dakika içinde dolacaksa önceden haber ver (0 = kapalı)
    "auto_follow": True,        # parti paneli / envanter oyunda taşınırsa bölgeyi yeniden bul
    "inv_enabled": True, "inv_free": 0, "inv_cols": 7, "inv_rows": 4, "inv_msg": False,
    "inv_grade": True,          # 5.2: kendi dropunun + seviyesini envanterden oku (yeni dolan slotun köşesindeki '+N')
    "inv_keywords": "inventory is full|inventory full|not enough space|cannot carry|can't carry|bag is full",
    "valuable_enabled": True, "valuable_scope": "all",
    "shots_enabled": True, "shots_valuable": True,
    "tg_enabled": False, "tg_token": "", "tg_chat": "", "tg_alarm": True, "tg_valuable": True,
    "tg_photo": True, "tg_commands": True, "tg_hourly": True,
    # sistem
    "status_file": True,    # canlı durum dosyası (durum.json): hep yazılır; anahtar arayüzde yoktur (sınamalar kapatır)
    "tray_enabled": True, "autostart": False,
    "digit_shadow": True,   # 4.19: rakam okuyucu çalışsın (öğrenir, Tesseract'la karşılaştırılır)
    "log_color": True,      # 5.0: mesaj kutusunda yazı zeminden RENGİNE göre ayrılsın (kapalıysa 4.22'deki gibi parlaklığa göre)
    # 5.0: satır belleği — "acik" (görülmüş satır Tesseract'sız tanınır; varsayılan) | "golge" (yalnızca denetlenir: her
    # satırı yine Tesseract okur, belleğin yanıtı onunla karşılaştırılır) | "kapali". Deneme sürümünde varsayılan gölgeydi:
    # 03.12.2026'daki iki gerçek oturumda (6 saat, iki karakter, saydam kutu dahil) ~5.100 karşılaştırmada fark çıkmadı.
    "line_memory": "acik",
    "cfg_rev": 1,           # ayar dosyasının düzeni (bkz. load_config: eski düzendeki değerlerin bir kezlik dönüşümü)
    "digit_primary": True,  # 4.20: okuyucu hazır olduğunda altını ve coin tutarını O okusun (emin değilse Tesseract);
                            # kapalıysa 4.19'daki gibi yalnızca gölgede çalışır, sayım Tesseract'ındır
    "recon_fix": True,      # 4.21: satırı okunamayan coin, cüzdandaki artıştan eklensin (kapalıysa sağlama yalnızca ölçülür)
    # güncelleme (depodaki surum.json + GitHub Releases'teki KO_Takip.exe)
    "update_check": True, "update_auto": False,
    "update_repo": "https://github.com/enginozturk28/ko_analiz", "update_branch": "main",
    "prices_auto": True, "prices_merged": "",      # depodaki varsayılan fiyat listesi (özet = son alınan)
    # değerli eşyaların piyasa fiyatı: Pazar Fiyat API (market.py). 'Şimdi güncelle' ile; market_auto açılırsa takip
    # sürerken market_minutes dakikada bir de sorulur (servis fiyatları saatte bir tazeler; sorgu sınırı yoktur).
    # Anahtar kişisel ayar dosyasında kalır, depoya girmez.
    "market_auto": False, "market_minutes": 60, "market_server": "CARNAC",
    "market_url": "https://test.theai.com.tr", "market_api_key": "",
    "gb_coin": 100000000,       # 1 GB kaç coin eder (TL karşılığı: gb_manual ile; bkz. gb_price)
    # 5.3: toplama (loot) fiyat eşiği önerisi (toplama.py): çanta kaç slot dolunca şehre gidilir, tur kaç dakika;
    # uyurken kaç saatte en çok kaç slot dolsun
    "loot_bag": 45, "loot_trip_min": 4, "loot_sleep_h": 2, "loot_sleep_n": 16,
    # pencereler: 'küçük pencere' = oyunun yanında duran özet (tarayıcı penceresi); 'mini' = oyunun ÜSTÜNDE duran,
    # arka planı saydam gösterge (overlay.py). mini_start 4.9'a kadar bugünkü küçük pencereyi açardı (bkz. load_config).
    "mini_start": False, "kucuk_start": False,
    "overlay_pos": "sol-orta",      # sol-ust | sol-orta | sol-alt | sag-ust | sag-orta | sag-alt (oyun penceresine göre)
    "overlay_size": "orta",         # kucuk | orta | buyuk
    "overlay_alpha": 95,            # opaklık (%)
    "overlay_game_only": True,      # yalnızca oyun (ya da KO Takip) öndeyken göster
    "goal": 0,                      # oturum hedefi (coin); 0 = yok
    "overlay_fields": "sure,kazanc,tl,saatte,mob",     # mini pencerede gösterilen satırlar (bkz. OVERLAY_FIELDS)
    # masraf: Genie ve Magic Hammer 'cash' ile alınır (TL); iksirler coin ile. Genie süreden, Hammer ve iksirler
    # mesaj kutusundaki 'Using ...' satırlarından sayılır.
    "cost_enabled": True, "cash_tl": "0,5875",          # 1 Cash kaç TL
    "cost_genie": True, "genie_cash": 149, "genie_hours": 20,      # 1 paket Genie: kaç Cash, kaç saat çalışır
    "cost_hammer": True, "hammer_cash": 99, "hammer_count": 30,    # 1 paket Magic Hammer: kaç Cash, kaç adet
    "cost_pots": True,
    "cost_party": True,             # parti görünümünde masraf: her üyenin benim kadar masraf yaptığı varsayılır (tahmini)
    # 5.1: 'ikinci karakterim' diye işaretlenmiş parti üyelerinin adları (virgülle). Arayüzdeki işaretle yönetilir
    # (Drop'lar → kişi → 'Bu benim ikinci karakterim'); o ad partide görülünce kendiliğinden tanınır.
    "my_chars": "",
    "gb_manual": "",                # GB fiyatı (TL): elle girilir; coin tutarlarının TL karşılığı bununla hesaplanır
    # kritik uyarıda telefon araması (Telegram araması olarak gelir): kullanıcının İKİNCİ Telegram hesabı ana hesabını
    # arar (ko_arama.py; yalnızca zil). 5.0'a kadar ikinci bir yöntem de vardı (CallMeBot'un ortak hattı; yoğunken
    # aramayı atlardı); kullanan kalmadığı için 5.1'de kaldırıldı.
    "call_ring_sec": 35,
    "ub_api_id": "", "ub_api_hash": "", "ub_phone": "",        # ikinci hesap: my.telegram.org bilgileri + numara
    "call_enabled": False, "call_user": "", "call_events": "dead,dc,oyun,donma",
    "call_delay": 45,               # uyarıdan kaç sn sonra aransın (bu sürede uyarı görülürse arama iptal olur)
    "call_gap": 60, "call_per_hour": 6, "call_per_day": 30,     # uygulamanın kendi istek sınırları (servisi yormamak için)
    "call_retries": 4,              # açılmazsa / aranamazsa en çok kaç kez yeniden denensin
    "_calls": [],                   # gönderilen arama isteklerinin zamanları (sınır hesabı; yeniden açılışta da geçerli)
    "tg_buttons": True,             # Telegram bildirimlerinin altında hazır düğmeler
    "live_detail": False,           # Canlı sayfasında durum şeridinin altındaki ayrıntı kartları açık mı
    "scope": "me",
    "drops_sort": "",           # Drop'lar tablosunun sıralaması (başlığa tıklanır): '' = uygulamanın sırası | bkz. DROPS_SORT
    "feed_filter": "all",       # Canlı sayfasındaki 'Son droplar': all = hepsi | items = yalnızca eşyalar | valuable = yalnızca değerli
    "spot": "",
    "spots": "",            # kayıtlı spot adları, virgülle
}

REGION_NAMES = collections.OrderedDict([
    ("log", "mesaj kutusu"), ("alert", "ekran ortası"), ("hud", "karakter adı"),
    ("chat", "sohbet kutusu"), ("party_hp", "parti paneli (can barları)"), ("inventory", "envanter ızgarası"), ("gold", "envanterdeki altın"),
    ("self", "kendi can/mana barların")])

ITEM_VOCAB = [
    "Weapon Fragment", "Potion of Sagacity", "Potion of Soul", "Rainworm",
    "Golden Pendant", "Urkthron's Essence", "Kekuri Ring", "Blessed Upgrade Scroll",
    "Upgrade Scroll", "Monster Stone", "Sword of Beast",
]

def _valid_box(v):
    return (isinstance(v, (list, tuple)) and len(v) == 4
            and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in v)
            and v[2] > v[0] and v[3] > v[1])


def _config_dict(raw):
    d = json.loads(raw)
    if not isinstance(d, dict):
        raise ValueError("ayar dosyası bir sözlük değil")
    return d


def load_config(path):
    """Ayarlar: varsayılanların üzerine dosyadaki değerler. Dosya yoksa varsayılanlar. Dosya VAR ama okunamıyorsa
    (elektrik kesintisinde yarım kalmış, elle bozulmuş) bir önceki sağlam sürüm ('<dosya>.onceki') kullanılır ve bozuk
    dosya '.bozuk' adıyla saklanır (bkz. safeio): 4.19'a kadar bu durumda sessizce varsayılanlara dönülüyor, ilk
    kayıtta da bütün ayarlar (Telegram, bölgeler, masraf) varsayılanlarla eziliyordu."""
    cfg = json.loads(json.dumps(DEFAULT_CONFIG))
    user, _src = safeio.load(path, _config_dict)
    if user is None:
        return cfg
    if "kucuk_start" not in user and user.get("mini_start") is True:
        user["kucuk_start"], user["mini_start"] = True, False      # 4.9: eski 'mini' artık 'küçük pencere'
    if "cfg_rev" not in user and user.get("line_memory") == "golge":
        # 5.0'ın ilk deneme sürümü satır belleğini 'gölge' varsayılanıyla dosyaya yazmıştı; gölge sınandı, varsayılan artık
        # 'açık'. Düzen numarası olmayan dosyadaki 'gölge' o eski varsayılandır (elle seçilmiş değil): bir kez dönüştürülür.
        user["line_memory"] = "acik"
    ur = user.get("regions")
    if isinstance(ur, dict) and "self" not in ur and _valid_box(ur.get("hud")):
        h = [int(x) for x in ur["hud"]]         # 4.3 öncesi ayar: can/mana barları ad satırının hemen altında
        ur["self"] = [h[0], h[3], h[0] + 240, h[3] + 46]
    for k, v in user.items():
        if k == "regions" and isinstance(v, dict):
            for rk, rv in v.items():
                if rk in cfg["regions"] and _valid_box(rv):
                    cfg["regions"][rk] = [int(x) for x in rv]
        elif k in cfg and k != "regions":
            d = cfg[k]
            if isinstance(d, bool):
                if isinstance(v, bool):
                    cfg[k] = v
            elif isinstance(d, int):
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    cfg[k] = int(v)
            elif isinstance(v, type(d)):
                cfg[k] = v
    return normalize_config(cfg)


# Drop'lar tablosu: sütun + yön ('+' artan, '-' azalan)
DROPS_SORT = ("", "label+", "label-", "n+", "n-", "price+", "price-", "value+", "value-")
_LIMITS = {"self_hp_threshold": (1, 90), "freeze_sec": (15, 600), "inv_warn_min": (0, 120), "fps": (1, 6), "genie_minutes": (1, 120), "inv_free": (0, 20), "inv_cols": (1, 12), "inv_rows": (1, 10),
           "hp_threshold": (1, 99), "hp_seconds": (0, 120),
           "autosave_min": (1, 120), "market_minutes": (15, 240),
           "gb_coin": (1, 10 ** 12), "loot_bag": (1, 500), "loot_trip_min": (0, 120), "loot_sleep_h": (1, 24), "loot_sleep_n": (1, 500), "overlay_alpha": (30, 100), "goal": (0, 10 ** 13),
           "genie_cash": (0, 100000), "genie_hours": (1, 10000), "hammer_cash": (0, 100000), "hammer_count": (1, 10000),
           "call_delay": (0, 900), "call_gap": (30, 3600), "call_per_hour": (1, 60),
           "call_per_day": (1, 500), "call_retries": (0, 10), "call_ring_sec": (10, 80)}

# mini pencerede (oyun üstü) gösterilebilen satırlar, gösterim sırasıyla
OVERLAY_FIELDS = collections.OrderedDict([
    ("sure", "Süre"), ("kazanc", "Kazanç"), ("tl", "TL karşılığı"), ("saatte", "Saatlik ortalama"),
    ("saatte_tl", "Saatlik TL"), ("coin", "Coin"), ("mob", "Kesilen mob"), ("masraf", "Masraf"), ("net", "Net kazanç"),
    ("hedef", "Hedef"), ("envanter", "Envanter"), ("parti", "Parti"), ("can", "Can"), ("son", "Son drop")])
CALL_EVENTS = collections.OrderedDict([
    ("dead", "Karakter öldü"), ("dc", "Bağlantı koptu"), ("oyun", "Oyun kapandı"), ("donma", "Oyun dondu"),
    ("envanter", "Envanter dolu"), ("parti", "Parti azaldı"), ("can", "Can düşük"), ("genie", "Genie kapalı")])


def parse_dec(v, default=0.0):
    """Ondalıklı sayı: '0,5875' / '0.5875' / 380 -> float (anlaşılamazsa default)."""
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return float(v)
    s = str(v or "").strip().replace("₺", "").replace("TL", "").replace(" ", "")
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return default


def gb_price(cfg):
    """Kullanılacak GB fiyatı (TL): (fiyat ya da None, kaynak 'elle' | '').
    4.16: fiyat yalnızca elle girilir (Ayarlar > Fiyatlar ya da Canlı'daki TL karosu). 4.15'e kadar EnUcuzGB'nin fiyat
    API'sinden de alınabiliyordu; o bağlantı kaldırıldı."""
    man = parse_dec(cfg.get("gb_manual"), 0.0)
    return (man, "elle") if 0 < man < 1e7 else (None, "")


def costs(cfg, active_sec, hammers, uses, prices, use_kinds):
    """Oturumun masrafı. Genie süreden (aktif süre boyunca çalıştığı varsayılır), Magic Hammer ve iksirler sayıdan.
    Genie ve Hammer 'cash' ile alınır (TL); iksirler coin ile. GB fiyatı biliniyorsa ikisi birbirine çevrilir.
    Dönüş: {"on", "rows": [{"k", "label", "n", "unit", "tl", "coin"}], "cash_tl", "pot_coin",
            "tl" (toplam TL; GB fiyatı yoksa yalnızca cash kısmı), "coin" (toplam coin karşılığı ya da None),
            "partial" (GB fiyatı olmadığı için toplam eksik mi)}"""
    if not cfg.get("cost_enabled"):
        return {"on": False}
    rate = parse_dec(cfg.get("cash_tl"), 0.0)
    gbp, _src = gb_price(cfg)
    per_gb = int(cfg.get("gb_coin") or 0)
    conv = bool(gbp and per_gb)
    rows, cash, pot = [], 0.0, 0
    if cfg.get("cost_genie") and rate > 0:
        per_h = int(cfg.get("genie_cash") or 0) * rate / max(1, int(cfg.get("genie_hours") or 1))
        tl = max(0, active_sec) / 3600.0 * per_h
        rows.append({"k": "genie", "label": "Genie", "n": int(active_sec), "unit": per_h, "tl": tl, "coin": None})
        cash += tl
    if cfg.get("cost_hammer") and rate > 0:
        per = int(cfg.get("hammer_cash") or 0) * rate / max(1, int(cfg.get("hammer_count") or 1))
        rows.append({"k": "hammer", "label": "Magic Hammer", "n": int(hammers), "unit": per, "tl": hammers * per, "coin": None})
        cash += hammers * per
    if cfg.get("cost_pots"):
        for kind, label in (("hp", "Can potu"), ("mp", "Mana potu")):
            its = {l: c for l, c in (uses or {}).items() if use_kinds.get(l) == kind}
            if its:
                coin = sum(c * prices.get(l, 0) for l, c in its.items())
                rows.append({"k": kind, "label": label, "n": sum(its.values()), "unit": None, "coin": coin,
                             "tl": coin / float(per_gb) * gbp if conv else None, "items": its,
                             "noprice": sorted(l for l in its if not prices.get(l))})     # fiyatı olmayanlar (5.1)
                pot += coin
    return {"on": True, "rows": rows, "cash_tl": cash, "pot_coin": pot,
            "tl": cash + (pot / float(per_gb) * gbp if conv else 0.0),
            "coin": int(pot + cash / gbp * per_gb) if conv else (pot if not cash else None),
            "partial": bool(pot and not conv),          # iksirlerin TL karşılığı bilinmiyor (GB fiyatı yok)
            "gb": gbp}


def fmt_tl(v):
    """TL tutarı: 1.234,50 / 250"""
    v = float(v or 0)
    s = ("%.2f" % v) if abs(v - round(v)) >= 0.005 else ("%d" % round(v))
    whole, _, frac = s.partition(".")
    whole = re.sub(r"(?<=\d)(?=(\d{3})+$)", ".", whole)
    return whole + ("," + frac if frac else "")


def normalize_config(cfg):
    """Değerleri geçerli aralığa çeker. Hem dosyadan okurken hem Ayarlar'dan kaydederken kullanılır
    (ör. ızgara sütunu 0 yazılırsa envanter okuması her turda hata veriyordu)."""
    if cfg.get("capture") not in ("auto", "window", "screen"):
        cfg["capture"] = "auto"
    rs = cfg.get("regions_size")
    if not (isinstance(rs, list) and len(rs) == 2 and all(isinstance(v, int) and not isinstance(v, bool) and v >= 200 for v in rs)):
        cfg["regions_size"] = []
    if "enucuzgb" in str(cfg.get("market_url") or "").lower() or not str(cfg.get("market_url") or "").strip():
        cfg["market_url"] = DEFAULT_CONFIG["market_url"]        # 4.16: piyasa fiyatları Pazar Fiyat API'sinden
    for k, (lo, hi) in _LIMITS.items():
        try:
            v = int(cfg.get(k, DEFAULT_CONFIG[k]))
        except (TypeError, ValueError):
            v = DEFAULT_CONFIG[k]
        cfg[k] = max(lo, min(hi, v))
    if cfg.get("line_memory") not in ("acik", "golge", "kapali"):
        cfg["line_memory"] = DEFAULT_CONFIG["line_memory"]
    cfg["cfg_rev"] = DEFAULT_CONFIG["cfg_rev"]
    if cfg.get("valuable_scope") not in ("all", "me"):
        cfg["valuable_scope"] = "all"
    if cfg.get("scope") not in ("me", "party"):
        cfg["scope"] = "me"
    if cfg.get("feed_filter") not in ("all", "items", "valuable"):
        cfg["feed_filter"] = "all"
    if cfg.get("drops_sort") not in DROPS_SORT:
        cfg["drops_sort"] = ""
    if cfg.get("overlay_pos") not in ("sol-ust", "sol-orta", "sol-alt", "sag-ust", "sag-orta", "sag-alt"):
        cfg["overlay_pos"] = "sol-orta"
    if cfg.get("overlay_size") not in ("kucuk", "orta", "buyuk"):
        cfg["overlay_size"] = "orta"
    repo = str(cfg.get("update_repo") or "").strip().rstrip("/")
    if repo.lower().endswith(".git"):
        repo = repo[:-4]
    if not repo.lower().startswith("https://"):       # güncelleme sadece https üzerinden
        repo = DEFAULT_CONFIG["update_repo"]
    if repo.lower() == "https://git.uxidee.com/engin/ko_analiz":
        repo = DEFAULT_CONFIG["update_repo"]          # 4.17: depo GitHub'a taşındı; eski adres kayıtlıysa yenisi
    cfg["update_repo"] = repo
    cfg["update_branch"] = str(cfg.get("update_branch") or "").strip() or "main"
    return cfg


def save_config(path, cfg):
    """Ayarları dayanıklı yazar: diske zorlanır, bir önceki sürüm '<dosya>.onceki' olarak kalır (bkz. safeio)."""
    safeio.write(path, json.dumps(cfg, ensure_ascii=False, indent=2), keep=True)


def clamp_box(box, W, H, min_w=20, min_h=8):
    """Bölgeyi ekran sınırına kırpar; geçersiz/çok küçükse None."""
    if not _valid_box(box):
        return None
    x0, y0, x1, y1 = [int(v) for v in box]
    x0, y0 = max(0, x0), max(0, y0)
    x1, y1 = min(W, x1), min(H, y1)
    if x1 - x0 < min_w or y1 - y0 < min_h:
        return None
    return x0, y0, x1, y1


def widen_hud(box, scale=1.0):
    """4.17'ye kadar otomatik bulunan 'karakter adı' kutusu dardı (141 x ölçek piksel): 15+ harfli adların sonu kutunun
    dışında kalıyordu. Böyle bir kutu sağa doğru, can barının sağ ucuna kadar genişletilir (ad satırının orası boştur).
    Geniş (yeni bulunan ya da elle çizilmiş) kutuya dokunulmaz."""
    if not _valid_box(box):
        return box
    try:
        k = float(scale or 1.0)
    except (TypeError, ValueError):
        k = 1.0
    k = k if 0.5 <= k <= 2.5 else 1.0
    x0, y0, x1, y1 = box
    return [x0, y0, max(x1, x0 + int(round(205 * k))), y1] if x1 - x0 < 170 * k else list(box)


def boxes_overlap(a, b):
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


# ------------------------------------------------------- görüntü işleme
def prep_for_ocr(bgr, scale=3):
    """Renkli (mavi/kırmızı/sarı/beyaz) yazıları tek tip, açık zemin üzerinde koyu OCR girdisine çevirir."""
    mx = bgr.max(axis=2)
    big = cv2.resize(mx, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    bg = cv2.GaussianBlur(big, (0, 0), 25)
    d = cv2.subtract(big, bg)
    d = cv2.normalize(d, None, 0, 255, cv2.NORM_MINMAX)
    return 255 - d


LAST_ERR = [""]


def tesseract_version():
    if pytesseract is None:
        return None
    try:
        return str(pytesseract.get_tesseract_version())
    except Exception:
        return None


def ocr_text(img, psm=6, whitelist=None):
    """Tesseract ile okur.
    NOT: Karakter listesi (whitelist) bilerek kullanılmıyor. Windows'ta pytesseract tırnaklı
    parametreyi bölüyor; boşluksuz liste de Tesseract'ın kelime aralarındaki boşlukları silmesine
    yol açıyordu ('Pickedup518Coins'). Listesiz okuma aynı doğrulukta ve boşlukları koruyor."""
    if pytesseract is None or img is None or img.size == 0:
        return ""
    t0 = time.time()
    try:
        return pytesseract.image_to_string(img, config="--psm %d" % psm, timeout=8)
    except Exception as e:
        LAST_ERR[0] = "%s %s" % (datetime.datetime.now().strftime("%H:%M"), repr(e)[:70])
        return ""
    finally:
        _ocr_spent(t0)


# launch / sec (5.0): Tesseract'ın kaç kez BAŞLATILDIĞI ve toplam kaç saniye beklendiği. Her çağrı ayrı bir süreçtir:
# hızlı bir bilgisayarda ~0,1 sn, zayıf bir bilgisayarda ~0,5 sn sürer ve o süre boyunca okuyan döngü bekler; takipçi
# bu sayaçlarla mesaj kutusu dışındaki okumaların payını sınırlar (bkz. Tracker._ocr_gate).
OCR_STATS = {"calls": 0, "lines": 0, "batches": 0, "fallback": 0, "launch": 0, "sec": 0.0}


def _ocr_spent(t0):
    OCR_STATS["launch"] += 1
    OCR_STATS["sec"] += max(0.0, time.time() - t0)


BATCH_GAP = 36         # toplu okumada satırlar arasındaki beyaz boşluk (piksel, büyütülmüş görüntüde)
BATCH_MAX = 8           # tek çağrıda en çok satır


def ocr_lines(imgs):
    """Hazırlanmış (prep_for_ocr) tek satırlık görüntüleri okur; dönüş: her görüntü için metin.

    Tesseract her çağrıda ayrı bir süreç olarak başlar (Windows'ta ~0,1 sn ve işlemci yükü). Aynı turda birden çok
    yeni satır varsa hepsi alt alta tek görüntüde, TEK çağrıyla okunur; kelimeler konumlarına göre ait oldukları
    satıra dağıtılır. Toplu okuma bir satırda hiç kelime bulamazsa o satır tek başına yeniden okunur (güvenlik ağı)."""
    imgs = [im for im in imgs]
    if not imgs:
        return []
    if pytesseract is None:
        return [""] * len(imgs)
    out = [None] * len(imgs)
    if len(imgs) > 1:
        for s in range(0, len(imgs), BATCH_MAX):
            part = imgs[s:s + BATCH_MAX]
            if len(part) < 2:
                break
            got = _ocr_batch(part)
            if got is not None:
                OCR_STATS["batches"] += 1
                for j, t in enumerate(got):
                    if t:
                        out[s + j] = t
    for i, im in enumerate(imgs):
        if out[i] is None:
            if len(imgs) > 1:
                OCR_STATS["fallback"] += 1
            OCR_STATS["calls"] += 1
            out[i] = ocr_text(im, psm=7)
    OCR_STATS["lines"] += len(imgs)
    return out


def _ocr_batch(imgs):
    """Birden çok satır görüntüsünü tek Tesseract çağrısıyla okur. Dönüş: metin listesi ya da None (çağrı başarısız)."""
    t0 = time.time()
    try:
        return _ocr_batch_run(imgs)
    finally:
        _ocr_spent(t0)


def _ocr_batch_run(imgs):
    try:
        w = max(im.shape[1] for im in imgs) + 2 * BATCH_GAP
        bands, parts, y = [], [np.full((BATCH_GAP, w), 255, np.uint8)], BATCH_GAP
        for im in imgs:
            if im.ndim == 3:
                im = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY)
            row = np.full((im.shape[0], w), 255, np.uint8)
            row[:, BATCH_GAP:BATCH_GAP + im.shape[1]] = im
            parts += [row, np.full((BATCH_GAP, w), 255, np.uint8)]
            bands.append((y - BATCH_GAP // 2, y + im.shape[0] + BATCH_GAP // 2))
            y += im.shape[0] + BATCH_GAP
        OCR_STATS["calls"] += 1
        d = pytesseract.image_to_data(np.vstack(parts), config="--psm 6", timeout=12,
                                      output_type=pytesseract.Output.DICT)
    except Exception as e:
        LAST_ERR[0] = "%s %s" % (datetime.datetime.now().strftime("%H:%M"), repr(e)[:70])
        return None
    words = [[] for _ in imgs]
    for i, t in enumerate(d.get("text", [])):
        t = (t or "").strip()
        if not t:
            continue
        cy = d["top"][i] + d["height"][i] / 2.0
        for k, (a, b) in enumerate(bands):
            if a <= cy < b:
                words[k].append(((d["block_num"][i], d["par_num"][i], d["line_num"][i]), d["left"][i], t))
                break
    res = []
    for ws in words:
        # Bir bantta Tesseract birden çok satır gördüyse (kaydırma anında üst üste binmiş yazı) toplu sonuç güvenilmez:
        # boş bırakılır, o satır tek başına (psm 7) yeniden okunur.
        if len(set(w[0] for w in ws)) != 1:
            res.append("")
            continue
        ws.sort(key=lambda x: x[1])
        res.append(" ".join(w[2] for w in ws))
    return res


def text_mask(bgr):
    """Yazı piksellerini yerel kontrasta göre bulur."""
    mx = bgr.max(axis=2)
    bg = cv2.GaussianBlur(mx, (0, 0), 6)
    # 4.0.1: eşik 110 -> 70. KO'nun mavi (coin/drop) ve kırmızı satırları koyu zeminde ~100-130 parlaklıkta;
    # eski eşikte bu satırlar karede kare görünüp kayboluyor, satır sırası kayıyor ve eski satırlar yeniden sayılıyordu.
    return (mx.astype(np.int16) - bg.astype(np.int16) > 32) & (mx > 70)


# ------------------------------------------------------- mesaj kutusunun yazı renkleri (5.0)
# Oyun, mesaj kutusundaki yazıyı beş KESİN renkle çizer; kenar yumuşatması rengi yalnızca karartır (aynı oranla: sarı
# (0,255,255) -> (0,219,219), (0,182,182), (0,144,144) ...), kanalların oranını bozmaz. İki bilgisayarda, arayüz ölçeği
# 1.0 ve 1.1'de, koyu ve saydam zeminli kutuda ölçüldü (6.768 satır): hepsi bu beş renkten biri.
#   sarı    'Using ...', 'Earned N Experience Points'      kırmızı 'N HP Damage', 'N MP Used', 'You have lost ...'
#   mor     COIN ve DROP satırları ('Picked up ...', '<ad> got ...')
#   beyaz   '<mob> received N damage'                       mavi    'N HP Recovered', 'N SP Recovered'
# text_mask (yerel kontrast) yazıyı zeminden PARLAKLIĞA göre ayırır: kutu karartılmamışsa (saydam zemin) arkadaki sahnenin
# parlak pikselleri de maskeye girer ve sahne değiştikçe satırların imzası oynar (2.12.2026, ikinci bilgisayar: kareler
# 2 sn arayla okununca gerçekte aynı olan satırların %45'i 'aynı' eşiğini aşıyordu; renge göre ayırınca %0).
LOG_PALETTE = ((0, 255, 255), (59, 59, 255), (255, 155, 155), (255, 255, 255), (255, 101, 101))       # BGR
PAL_YELLOW, PAL_RED, PAL_VIOLET, PAL_WHITE, PAL_BLUE = 0, 1, 2, 3, 4
PAL_NAMES = ("sarı", "kırmızı", "mor", "beyaz", "mavi")


def _pack(bgr):
    return (bgr[..., 0].astype(np.uint32) << 16) | (bgr[..., 1].astype(np.uint32) << 8) | bgr[..., 2].astype(np.uint32)


def palette_layers(bgr, colors=LOG_PALETTE, dark=80):
    """Her renk için TAM o renkteki piksellerin maskesi: [maske, ...] — harflerin ÇEKİRDEĞİ.
    Harfin gövdesi tam palet rengindedir; kenar yumuşatması yapılmış pikseller (rengin kararmış tonları) kutunun arkasındaki
    şeyle karışır: koyu kutuda siyahla (ton kesindir), saydam kutuda sahneyle (ton sahneye göre değişir). Çekirdek ise
    arkada ne olursa olsun aynıdır. Ölçüm (iki bilgisayar; 6.912 + 2.304 satır görüntüsü): çekirdek piksellerinden çıkan
    anahtar ile satırın metni bire bir eşleşiyor (85 anahtar = 85 metin; saydam kutuda 291 = 291); kenar tonları da
    katılınca saydam kutuda aynı metin yüzlerce ayrı kalıba dağılıyordu.
    Ek koşul: pikselin 5x5 komşuluğunda KOYU bir piksel olmalı (en parlak kanalı <= dark). Oyun yazıyı koyu bir kenar
    çizgisiyle çizer (koyu kutuda zeminin kendisi koyudur): ölçülen bütün yazı çekirdeklerinin komşuluğunda koyu piksel
    vardır (iki bilgisayar, %100). Oyun dünyasında aynı renge rastlayan pikseller (karın, parlak göğün doymuş beyazı)
    böyle bir komşuya sahip değildir ve katmana girmez."""
    packed = _pack(bgr)
    near_dark = cv2.dilate((bgr.max(axis=2) <= dark).astype(np.uint8), np.ones((5, 5), np.uint8)).astype(bool)
    out = []
    for c in colors:
        out.append((packed == np.uint32((int(c[0]) << 16) | (int(c[1]) << 8) | int(c[2]))) & near_dark)
    return out


def palette_exact(bgr, colors=LOG_PALETTE):
    """Görüntü KAYIPSIZ mı (renkler oyunun çizdiği gibi mi)? Dönüş: (tam renkteki piksel sayısı, yakın renkteki sayı,
    ölçülen palet).
    Kayıpsız görüntüde yazının gövdesi TEK bir kesin renktedir: bir palet rengine yakın (±12) piksellerin hemen hepsi
    aynı değerdedir. Sıkıştırılmış ya da yeniden örneklenmiş görüntüde (JPEG, ölçeklenmiş pencere) renkler dağılır.
    Ölçüm: kayıpsız 269 karede (koyu ve saydam kutu) oran hep 1,00; JPEG'den gelen karelerde 0,07-0,57.
    Ölçülen palet: her renk için o karede en sık görülen kesin değer (beklenen değerin ±2 yakınında, en az 20 piksel);
    yoksa beklenen değer. Böylece başka bir ekran kartında renk bir birim kaysa da katmanlar boş kalmaz."""
    p = bgr.astype(np.int16)
    packed = _pack(bgr)
    ex = near = 0
    cal = []
    for c in colors:
        d = np.abs(p - np.array(c, np.int16)).max(axis=2)
        n = int((d <= 12).sum())
        chroma = max(c) - min(c) > 8
        best = tuple(int(v) for v in c)
        top = 0
        if n:
            keys, cnt = np.unique(packed[d <= 2], return_counts=True)
            if len(keys):
                i = int(cnt.argmax())
                top = int(cnt[i])
                if top >= 20:
                    k = int(keys[i])
                    best = (k >> 16, (k >> 8) & 255, k & 255)
        # Oran yalnızca RENKLİ yazı renklerinden ölçülür: beyaza yakın pikseller oyun dünyasında da boldur (kar, sis,
        # parlak gök); saydam kutunun arkasında böyle bir sahne varken 'yakın' sayısı şişer ve kayıpsız görüntü kayıplı
        # sanılırdı. Sarıya / kırmızıya / mora / maviye bu kadar yakın pikseller sahnede seyrektir.
        if chroma:
            near += n
            ex += top
        cal.append(best)
    return ex, near, tuple(cal)


def text_sig(bgr, color=None, min_px=20, bright=150, dark=80):
    """Kesitteki arayüz yazısının İMZASI: (renk, boyut, bitler) ya da None (yazı yok / görüntü kayıpsız değil).
    Oyun arayüz yazılarını (parti panelindeki adlar, sol üstteki ad satırı) da tek, KESİN bir renkle ve koyu bir gölgeyle
    çizer: o rengin 'yakınında koyu piksel olan' pikselleri yazı aynı kaldıkça birebir aynıdır; yazının arkasından geçen
    oyun dünyası imzayı değiştirmez. Ölçüm (kayıpsız kareler): parti panelinde üç üyenin imzası 200 karenin 200'ünde
    aynı (üyeler arası fark 44-104 piksel); ad satırının imzası arka planı değişen 6 karede aynı.
    color None: kesitte en sık geçen aday renk seçilir (okuma anında). color verilirse o rengin imzası döner: sonraki
    bakışta 'aynı yazı mı' sorusu, aday renk yeniden seçilmeden, eski imzanın rengiyle sorulur.
    Kullanım: yazı Tesseract'la okunduğunda imzası saklanır; imza değişmedikçe yeniden okumaya gerek yoktur."""
    if bgr is None or bgr.ndim != 3 or bgr.size == 0:
        return None
    mx = bgr.max(axis=2)
    near_dark = cv2.dilate((mx <= dark).astype(np.uint8), np.ones((5, 5), np.uint8)).astype(bool)
    packed = _pack(bgr)
    if color is None:
        cand = (mx >= bright) & near_dark
        if int(cand.sum()) < min_px:
            return None
        vals, counts = np.unique(packed[cand], return_counts=True)
        i = int(np.argmax(counts))
        if int(counts[i]) < min_px:
            return None
        color = int(vals[i])
    m = (packed == np.uint32(color)) & near_dark
    if int(m.sum()) < min_px:
        return None
    return int(color), m.shape, np.packbits(m).tobytes()


def gap_phase(fold):
    """Satır aralığına KATLANMIŞ yazı yoğunluğundan (fold[r] = r. piksel satırındaki yazı pikseli toplamı, r = y mod
    aralık) ızgaranın konumu: satırlar arası boşluğun (yoğunluğun en az olduğu satırların) hemen ardındaki piksel satırı.
    Tam sayıdır: satır başlarının ortalamasından ölçülen faz (line_phase) satırdaki harflere göre 1-2 piksel oynar ve
    buçuğa denk gelebilir; boşluk ise yazı tipinin ölçüsüdür, kareden kareye değişmez. Yazı yoksa None."""
    f = np.asarray(fold, np.float64)
    P = len(f)
    if P < 4 or f.max() <= 0:
        return None
    # Boşluk = yoğunluğu çok düşük satırların EN UZUN (dairesel) koşusu. Alt uzantıların (g, p, y) çekirdek pikselleri
    # boşluğun içinde tek bir satırda küçük bir tepe yapar ve boşluğu ikiye böler: uzun parça yazının üstündeki kısımdır.
    low = f <= 0.03 * f.max()
    if not low.any():
        return float((int(np.argmin(f)) + 1) % P)
    if low.all():
        return None
    best, i = (0, 0), 0
    start = next(k for k in range(P) if not low[k])           # koşular, boş olmayan bir satırdan başlanarak sayılır
    while i < P:
        k = (start + i) % P
        if low[k]:
            n = 1
            while low[(k + n) % P]:
                n += 1
            if n > best[0]:
                best = (n, (k + n - 1) % P)
            i += n
        else:
            i += 1
    return float((best[1] + 1) % P)


def segment_runs(mask, min_h=6, gap=2):
    """Yazı blokları: boş piksel satırlarıyla ayrılan aralıklar (en çok 'gap' boş satır birleştirilir).
    Dönüş: (bloklar [(üst, alt)], piksel satırı başına yazı pikseli sayısı).
    Alt uzantılı bir satırla (g, p, y) altındaki satır arasında boşluk kalmayabilir: böyle bitişik satırlar TEK blok
    görünür; bu yüzden mesaj kutusu satırları bloklardan değil satır ızgarasından alınır (bkz. grid_rows).
    Bloklar yalnızca satır aralığını ve ızgaranın konumunu ölçmek için kullanılır."""
    prof = mask.sum(axis=1)
    on = prof >= 2
    rows, start = [], None
    for i, v in enumerate(on):
        if v and start is None:
            start = i
        elif not v and start is not None:
            rows.append([start, i])
            start = None
    if start is not None:
        rows.append([start, len(on)])
    merged = []
    for r in rows:
        if merged and r[0] - merged[-1][1] <= gap:
            merged[-1][1] = r[1]
        else:
            merged.append(r)
    return [(a, b) for a, b in merged if b - a >= min_h], prof


def pitch_estimate(runs, prof):
    """Tek kareden satır aralığı tahmini (bulunamazsa None).
    Blokların üst kenarları gerçek satır başlarıdır: bunlara en iyi oturan periyot aranır (tarak uydurma). Kutu
    baştan sona bitişik satırlarla doluysa (blok sayısı az) aralık, yazı yoğunluğunun dikey periyodundan bulunur."""
    H = len(prof)
    starts = np.array([a for a, _b in runs if a > 0], np.float64)
    hs = sorted(b - a for a, b in runs if a > 0 and b < H)
    if len(starts) >= 5 and hs and hs[len(hs) // 4] >= 5:
        h1 = hs[len(hs) // 4]                                 # tek satırlık blokların tipik yüksekliği (alt çeyrek)
        cand = np.arange(h1 + 1.0, 2.0 * h1 + 2.0, 0.05)      # aralık, yazı yüksekliğinden büyük ve iki katından küçüktür
        fit = np.abs(np.exp(1j * starts[None, :] * (2 * np.pi / cand[:, None])).sum(axis=1)) / len(starts)
        i = int(fit.argmax())
        return float(cand[i]) if fit[i] >= 0.75 else None
    if H >= 60 and float(prof.sum()) > 0:
        w = prof.astype(np.float64) - float(prof.mean())
        cand = np.arange(10.0, min(40.0, H / 3.0) + 0.01, 0.1)
        y = np.arange(H, dtype=np.float64)
        fit = np.abs((w[None, :] * np.exp(-2j * np.pi * y[None, :] / cand[:, None])).sum(axis=1)) / max(1.0, float(np.abs(w).sum()))
        i = int(fit.argmax())
        return float(cand[i]) if fit[i] >= 0.35 else None
    return None


def line_phase(runs, pitch):
    """Tek kareden ızgaranın konumu: satır başlarının satır aralığına göre yeri (0..pitch); bulunamazsa None.
    (Blokların üst kenarlarının dairesel ortalaması; üst kenarda kesilmiş blok sayılmaz.)"""
    starts = [a for a, _b in runs if a > 0]
    if not starts:
        return None
    ang = np.array(starts, np.float64) * 2 * np.pi / float(pitch)
    return float((np.arctan2(np.sin(ang).sum(), np.cos(ang).sum()) * pitch / (2 * np.pi)) % pitch)


def grid_top(phase, pitch, k):
    """k. ızgara hücresinin satır başı (piksel; hücre 0: üst kenarda kesilmiş satır).
    Oyun satırları tam piksel aralıkla çizer: aralık tam sayıysa faz ÖNCE tam sayıya yuvarlanır, böylece bütün hücreler
    aynı kesirle yuvarlanmış olur. 5.0'a kadar her hücre ayrı ayrı 'round(faz + k x aralık)' ile bulunuyordu: faz tam
    buçuğa denk gelince (satırların yarısı 1., yarısı 2. pikselde başlıyorsa ölçüm 1,5 çıkar) Python'un 'buçuğu çift sayıya
    yuvarla' kuralı hücreleri dönüşümlü olarak 1 piksel kaydırıyor, aynı satırın imzası kareden kareye tutmuyordu
    (ikinci bilgisayarın yazı tipinde, renk maskesiyle görüldü)."""
    P = round(pitch)
    if abs(pitch - P) < 1e-6:
        return int(np.floor(phase + 0.5)) + (k - 1) * int(P)
    return int(np.floor(phase + (k - 1) * pitch + 0.5))


def grid_rows(prof, pitch, phase, min_h=6):
    """Mesaj kutusunun satırları, satır ızgarasından: [(hücre, üst, alt, satır_başı)].

    KO'da satırlar sabit aralıklıdır; k. hücrenin satırı 'phase + (k-1)*pitch' pikselinde başlar (hücre 0: üst kenarda
    kesilmiş satır). Her hücrenin bandında yazı varsa satır vardır; (üst, alt) o banttaki yazının sınırlarıdır.

    4.12'ye kadar satırlar aradaki BOŞLUKLARA göre ayrılıyor, birbirine değen satırlar 'ortanca satır yüksekliğine'
    bölünüyordu. Kutuda kısa satırlar çoğalınca ('40 SP Used', '33 SP Recovered': alt uzantı yok, ~10 px) ortanca
    küçülüyor, iki satırlık ~32 px'lik blok ÜÇE bölünüyordu: satırlar yarım okunuyor (anlamsız isimler: 'UsingThrust',
    'ctomattack'), satır aralığı tahmini bozuluyor (16 yerine 14 px) ve aynı satır kutuda kayarken yeniden sayılıyordu
    (tek değerli drop 3 kez yazıldı). Boşluğa dayalı bölme ayrıca kareden kareye değişebiliyordu (kutunun arkasından
    parlak bir şey geçince satırlar bitişik görünür). Izgara ise karenin içeriğinden bağımsızdır: aynı satır her
    karede aynı piksellerden okunur."""
    H = len(prof)
    P = int(round(pitch))
    out = []
    for k in range(int((H - phase) / pitch) + 2):
        top = grid_top(phase, pitch, k)
        y0, y1 = max(0, top - 1), min(H, top - 1 + P)
        if y1 - y0 < 3:
            continue
        ink = np.nonzero(prof[y0:y1] >= 2)[0]
        if len(ink) and ink[-1] + 1 - ink[0] >= min_h:
            out.append((k, y0 + int(ink[0]), y0 + int(ink[-1]) + 1, top))
    return out


def segment_rows(mask, min_h=6, gap=2):
    """Satır aralığı bilinmeden kaba satır bölme (bölge bulma ve ilk kareler için). Mesaj kutusu okuyucusu satır
    aralığını öğrendikten sonra satırları ızgaradan alır (grid_rows)."""
    merged, _prof = segment_runs(mask, min_h, gap)
    if not merged:
        return []
    hs = sorted(b - a for a, b in merged)
    med = hs[len(hs) // 2]
    out = []
    for a, b in merged:           # birleşmiş (dokunan) satırları böl
        h = b - a
        n = max(1, int(round(h / float(med)))) if h > 1.6 * med else 1
        for k in range(n):
            out.append((a + int(round(k * h / float(n))), a + int(round((k + 1) * h / float(n)))))
    return out


def row_sig(mask_row):
    a = cv2.resize(mask_row.astype(np.uint8) * 255, (128, 12), interpolation=cv2.INTER_AREA)
    return a.astype(np.float32)


def sig_dist(a, b):
    d = np.sort(np.abs(a - b).reshape(12, 16, 8).mean(axis=(0, 2)))
    return float(d[:12].mean())        # en kötü 4 blok (kaydırma çubuğu, parlak leke) sayılmaz


def row_is_blue(bgr_row, mask_row):
    px = bgr_row[mask_row]
    if len(px) < 8:
        return False
    lum = px.astype(np.int32).sum(axis=1)
    top = px[lum >= np.percentile(lum, 60)].astype(np.float32)
    b, g, r = top.mean(axis=0)
    return b > r + 20 and b > g + 20


# ---------------------------------------------------------- metin işleme
def _ds(x):
    return re.sub(r"[^a-z0-9]", "", (x or "").lower())


def _ratio(a, b):
    return difflib.SequenceMatcher(None, a, b).ratio()


_NAME_FIX = str.maketrans({"5": "s", "4": "a", "0": "o", "1": "l", "2": "z", "8": "b", "6": "g",
                           "3": "e", "7": "t", "9": "g", "|": "l"})


def _nk(x):
    """İsim karşılaştırma anahtarı: küçük harf + OCR'ın karıştırdığı rakamlar harf (54mGG -> samgg)."""
    return re.sub(r"[^a-z]", "", (x or "").lower().translate(_NAME_FIX)).replace("rn", "m")


def _clean_name(s):
    return re.sub(r"[^A-Za-z0-9_]", "", s or "")


def fuzzy_find(text, key, thr=0.78):
    text, key = text.lower(), key.lower()
    L = len(key)
    if len(text) < L - 2:
        return False
    for i in range(0, max(1, len(text) - L + 3)):
        if difflib.SequenceMatcher(None, text[i:i + L], key).ratio() >= thr:
            return True
    return False


def fmt_coin(n):
    n = int(n)
    if n < 0:                                   # (divmod eksi sayıda aşağı yuvarlar: -2,3M "-3M 657K" çıkıyordu)
        return "-" + fmt_coin(-n)
    m, r = divmod(n, 1000000)
    k = r // 1000
    if m:
        return "%dM %dK" % (m, k) if k else "%dM" % m
    if n >= 10000:
        return "%dK" % (n // 1000)
    return str(n)


def fmt_int(n):
    return format(int(n), ",").replace(",", ".")


def fmt_dur(sec):
    """Kısa süre (olay metinleri için): '45 sn' · '12 dk' (90 saniyeden itibaren dakika)."""
    sec = max(0.0, float(sec or 0))
    return "%d dk" % round(sec / 60.0) if sec >= 90 else "%d sn" % sec


def fmt_short(n):
    """Kısa tutar (arayüzdeki gibi): 13,78M · 912K · 8.540"""
    n = int(round(n or 0))
    a = abs(n)
    if a >= 1000000:
        return ("%.2f" % (n / 1e6)).replace(".", ",") + "M"
    if a >= 10000:
        return "%dK" % round(n / 1000.0)
    return fmt_int(n)


class Clusters(object):
    """OCR varyantlarını kümeler. Anahtar = ilk görülen yazım; görünen ad = en sık yazım
    (ya da kullanıcının sabitlediği ad)."""

    def __init__(self, keyfn=None):
        self.spell = collections.OrderedDict()   # anahtar -> Counter(yazım)
        self.fixed = {}
        self.keyfn = keyfn or _ds

    def scores(self, s, keys=None):
        d = self.keyfn(s)
        out = []
        for k in (self.spell if keys is None else keys):
            cands = [v for v, _ in self.spell[k].most_common(4)]
            if k in self.fixed:
                cands.append(self.fixed[k])
            best = max(_ratio(d, self.keyfn(v)) for v in cands)
            out.append((best, k))
        out.sort(key=lambda x: -x[0])
        return out

    def add(self, s, key=None):
        if key is None:
            key = s
        self.spell.setdefault(key, collections.Counter())[s] += 1
        return key

    def display(self, key):
        if key in self.fixed:
            return self.fixed[key]
        c = self.spell.get(key)
        return c.most_common(1)[0][0] if c else key


def _lev(a, b):
    """İki kısa metin arasındaki düzenleme uzaklığı (harf ekleme / silme / değiştirme sayısı)."""
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j - 1] + (ca != cb), prev[j] + 1, cur[j - 1] + 1))
        prev = cur
    return prev[-1]


def other_person(book, nm, key, cut=False):
    """'nm', 'key' kişisinin adıyla aynı BAŞLAYIP farklı BİTEN (ya da 2+ harf uzun / kısa olan) düzgün bir ad mı?
    Öyleyse BAŞKA bir kişidir: 'PressDreasen' / 'PressDreas', 'PressBoss' / 'PressNova', 'Dreasen' / 'Dreas'. (4.17)
    Ölçü: ilk 4+ harf aynı ve kalan kısımlar en az 2 harf farklı. OCR bir adı böyle değiştirmez: harf bozar (kalan
    kısım 1 harf farklı kalır: 'PressDreaz'), rakam karıştırır ('Pre55Dreas' = aynı ad) ya da satırın BAŞINI keser
    ('essDreas'; bkz. NameBook._clipped). Drop satırında adın sonu kesilmez (ardından ' got ' gelir).
    4.16'ya kadar böyle bir ad yeterince 'benzediği' için ilk görülen kişiye bağlanıyordu: 29.11 oturumunda
    PressDreasen'in dropları (iki Mirage Dagger dahil) PressDreas'a yazıldı.
    book: Clusters (parti üyeleri ya da aday adlar).
    cut: kişinin bilinen adı parti panelinden okunmuştur ve SONU KESİK olabilir (panel uzun adları sığdığı kadar
    gösterir: 'PressNaughtyHun'); okunan ad onunla başlayıp uzuyorsa ('PressNaughtyHunter') aynı kişidir. (4.18)
    Karşılaştırma kişinin GÖRÜNEN adıyla (ve varsa sabitlenmiş adıyla) yapılır; 4.17'de 'en sık 4. yazım' da
    ölçüydü: araya öğrenilmiş bozuk bir yazım girince ikiz adlar yeniden birbirine karışabiliyordu."""
    d = _nk(nm)
    sp = [v for v, _ in book.spell.get(key, collections.Counter()).most_common(4)]
    if key in book.fixed:
        sp.append(book.fixed[key])
    if not sp or d in [_nk(v) for v in sp]:
        return False
    for v in {book.display(key)} | ({book.fixed[key]} if key in book.fixed else set()):
        e = _nk(v)
        n = 0
        while n < min(len(d), len(e)) and d[n] == e[n]:
            n += 1
        if cut and len(d) > len(e) and n >= len(e) - 1:
            return False                                  # kesik adın (neredeyse) tamamı okunan adın başı
        if n < 4 or _lev(d[n:], e[n:]) < 2:
            return False
    return True


class NameBook(object):
    """Oyuncu adları. Parti tablosundan ve ayarlardan gelen adlar güvenilirdir; drop satırındaki
    OCR'lı ad bunlara ancak yeterince benziyor ve ikinci en iyi adayla karışmıyorsa bağlanır.
    (Eski sürüm %55 benzerlikle bağlıyordu: SilentArcher/SilentBoss gibi adlar karışabiliyordu.)"""

    PANEL_CUT = 13          # parti paneli bu uzunluktan itibaren adın sonunu kesebilir (gözlenen: 15 harf)
    CUT_FUZZY = 0.9         # kesilmiş okuma, bilinen uzun adın başına en az bu kadar benzemeli (12-19 harfte: tek harf farkı)

    def __init__(self):
        self.party = Clusters(_nk)
        self.other = Clusters(_nk)
        # parti panelinden öğrenilen, henüz hiçbir drop satırında görülmemiş üyeler (4.18): yazımları kesin değildir
        # (panel yazısı oyun dünyasının üstünde durur; uzun adların sonu kesilir). Drop satırında görülünce o yazım geçer.
        self.soft = set()

    def _other(self, nm, key):
        """nm, 'key' üyesine çok benzeyen ama BAŞKA bir kişinin adı mı? (bkz. other_person)"""
        cut = key in self.soft and len(_nk(self.party.display(key))) >= self.PANEL_CUT
        return other_person(self.party, nm, key, cut)

    def _near(self, nm, thr):
        """nm'ye en çok benzeyen (>= thr) parti üyesinin anahtarı; adı 2+ harf uzun/kısa olan başka kişiler sayılmaz."""
        for r, k in self.party.scores(nm):
            if r < thr:
                break
            if not self._other(nm, k):
                return k
        return None

    def add_panel(self, raw):
        """Parti panelinde aynı yazımla tekrar tekrar okunan, bilinmeyen bir ad: yeni parti üyesi (anahtar döner).
        4.17'ye kadar panel okuması deftere kişi eklemiyordu: üyeler ancak Ayarlar'daki listeye yazılmışsa ya da ilk
        dropları düştüğünde tanınıyor, o zamana kadar coin tahmini 'adı bilinmeyenler' payında bekliyordu."""
        nm = _clean_name(raw)
        if len(nm) < 3:
            return None
        key = self._near(nm, 0.85)
        if key is None:
            key = self.party.add(nm)
            self.soft.add(key)
        return ("p", key)

    def drop(self, key):
        """Panelden öğrenilmiş ve hiç doğrulanmamış (soft) bir üyeyi defterden siler: adı, başka bir üyenin bozuk
        okunuşuydu (bkz. Tracker._panel_ghosts). Kesinleşmiş ya da elle sabitlenmiş üyeler silinmez. Dönüş: silindi mi."""
        if key and key[0] == "p" and key[1] in self.soft and key[1] not in self.party.fixed:
            self.party.spell.pop(key[1], None)
            self.soft.discard(key[1])
            return True
        return False

    def respell(self, key, nm):
        """Panelden öğrenilmiş (soft) üyenin yazımını değiştirir (panelde çoğunluk başka yazımda / drop satırında görüldü)."""
        nm = _clean_name(nm)
        if key[0] == "p" and key[1] in self.soft and len(nm) >= 3 and key[1] not in self.party.fixed:
            self.party.spell[key[1]] = collections.Counter({nm: 1})

    def confirm(self, key, nm):
        """Drop satırındaki 'nm' adı 'key' üyesine bağlandı. Üye panelden öğrenilmişse (soft) yazımı artık drop
        satırındaki addır (mesaj kutusu, panelden çok daha temiz okunur; ad orada kesilmez) ve kişi kesinleşir.
        Zaten kesin bir üyede yalnızca harf harf aynı (büyük/küçük harfi farklı olabilen) yazım sayılır: görünen ad en
        sık okunan yazım olur (sol üstten 'Silentarcher' diye okunan ad, drop satırlarındaki 'SilentArcher'a döner).
        Bir harfi farklı okunuşlar SAYILMAZ: iki kez bozuk okunan ad, bir kez doğru okunmuş adın yerine geçmesin."""
        if key is None or key[0] != "p" or key[1] not in self.party.spell:
            return
        nm = _clean_name(nm)
        d, e = _nk(nm), _nk(self.party.display(key[1]))
        r = _ratio(d, e)
        if key[1] in self.soft:
            # (zayıf benzerlikle bağlanmış ad yazım sayılmaz: bağlama yanlışsa kişi başka birinin adını almasın)
            if r >= 0.8 or (len(e) >= self.PANEL_CUT and len(d) > len(e) and d.startswith(e[:-1])):
                self.respell(key, nm)
                self.soft.discard(key[1])
        elif d == e:
            self.party.add(nm, key[1])

    def merge(self, src, dst):
        """src kişisini dst kişisine katar (ör. '54mGG' aslında 'SamGG'). Anahtarlar ('p'|'o', k)."""
        sb = self.party if src[0] == "p" else self.other
        db = self.party if dst[0] == "p" else self.other
        if src == dst or src[1] not in sb.spell:
            return
        for sp, c in sb.spell.pop(src[1]).items():
            db.spell.setdefault(dst[1], collections.Counter())[sp] += c
        sb.fixed.pop(src[1], None)
        if src[0] == "p":
            self.soft.discard(src[1])

    def find(self, display):
        for ns, b in (("p", self.party), ("o", self.other)):
            for k in b.spell:
                if b.display(k) == display:
                    return (ns, k)
        return None

    def add_party(self, rows):
        """rows: parti tablosundaki her satır için o satırın okunan yazımları (liste).
        Aynı satırın farklı okumaları aynı kişiye; farklı satırlar farklı kişilere gider."""
        used = set()
        for spells in rows:
            if isinstance(spells, str):
                spells = [spells]
            spells = [x for x in (_clean_name(v) for v in spells) if len(x) >= 3]
            if not spells:
                continue
            best = None
            for sp in spells:
                for r, k in self.party.scores(sp):
                    if k not in used:
                        if r >= 0.85 and (best is None or r > best[0]):
                            best = (r, k)
                        break
            if best:
                key = best[1]
            else:
                key = collections.Counter(spells).most_common(1)[0][0]
                while key in used:          # aynı okumadaki iki ayrı satır tek kişiye karışmasın
                    key += "_"
            for sp in spells:
                self.party.add(sp, key)
            used.add(key)

    def add_main(self, name, fixed=False):
        nm = _clean_name(name)
        if len(nm) < 3:
            return None
        key = self._near(nm, 0.85) or nm
        self.party.add(nm, key)
        if fixed:
            self.party.fixed[key] = nm
        return ("p", key)

    def score(self, raw):
        nm = _clean_name(raw)
        if len(nm) < 3 or not self.party.spell:
            return 0.0
        return self.party.scores(nm)[0][0]

    def match(self, raw):
        """Parti panelinden okunan adı BİLİNEN parti üyelerine eşler; deftere hiçbir şey eklemez.
        (Panel yazısı oyun dünyasının üstünde durduğu için bozuk okunabilir; bozuk okuma yeni bir kişi sayılırsa
        drop tablosunda hayalet kişiler oluşur.) Dönüş: (anahtar ya da None, benzerlik)."""
        nm = _clean_name(raw)
        if len(nm) < 3 or not self.party.spell:
            return None, 0.0
        d, sc = _nk(nm), []
        for r, k in self.party.scores(nm):
            e = _nk(self.party.display(k))
            if len(d) >= self.PANEL_CUT and len(e) > len(d) and e.startswith(d[:-1]):
                r = max(r, 0.95)                # panel uzun adın sonunu kesmiş: 'PressNaughtyHun' = PressNaughtyHunter
            elif len(d) >= self.PANEL_CUT and len(e) > len(d) and _ratio(d[:-1], e[:len(d) - 1]) >= self.CUT_FUZZY:
                # ... ve kesilmiş adın bir harfini de yanlış okumuş: 'PressNeughtyHu' = PressNaughtyHunter (5.0). Böyle bir
                # okuma ne tam ön ek sayılıyor ne de 'ikiz ad' kuralından geçiyordu; aynı yazım üç kez okununca AYRI bir
                # kişi açılıyor, o üyenin tahmini coin'i iki ada bölünüyordu (gerçek oturum, 03.12.2026: 413K + 231K).
                r = max(r, 0.9)
            elif self._other(nm, k):
                continue                        # adı baştan aynı, 2+ harf farklı ('PressDreas' / 'PressDreasen'): başka kişi
            sc.append((r, k))
        if not sc:
            return None, 0.0
        sc.sort(key=lambda x: -x[0])
        b1 = sc[0][0]
        b2 = sc[1][0] if len(sc) > 1 else 0.0
        if b1 >= 0.8 or (b1 >= 0.6 and b1 - b2 >= 0.12):
            return ("p", sc[0][1]), b1
        return None, b1

    def resolve(self, raw, party_only=False, strict=False, create=True):
        """party_only: partideyken drop satırları sadece parti üyelerinden gelir; en yakın üye seçilir.
        create=False: bilinen kimseye bağlanamayan ad için YENİ KİŞİ AÇILMAZ, None döner; yeni kişi açıp açmamaya
        çağıran karar verir (bkz. Tracker._owner: bozuk okunan her ad ayrı bir kişi olmasın).
        strict: parti panelinde adı bilinmeyen bir üye var ('Üye 6'). Bu durumda bilinen bir üyeye yalnızca gerçekten
        benzeyen (>= 0,8) ad bağlanır; orta benzerlikteki düzgün bir ad büyük olasılıkla O yeni üyedir.
        (4.9: listede olmayan NaughtyHunter'ın dropları, adı benzediği için NaughtyThief'e yazılabiliyordu.)"""
        nm = _clean_name(raw)
        if len(nm) < 3:
            return None
        every = self.party.scores(nm)
        # 4.17: adı baştan aynı, 2+ harf uzun/kısa olan üye ('PressDreas' <-> 'PressDreasen') aday DEĞİLDİR: başka kişi
        sc = [(r, k) for r, k in every if not self._other(nm, k)]
        if every:
            b1 = sc[0][0] if sc else 0.0
            b2 = sc[1][0] if len(sc) > 1 else 0.0
            if sc and (b1 >= 0.8 or (not strict and b1 >= 0.6 and b1 - b2 >= 0.15)):
                return ("p", sc[0][1])
            if sc and not strict and b1 >= 0.75 and b1 - b2 >= 0.1:
                return ("p", sc[0][1])
            # 4.0.1: yalnızca rakam içeren (OCR'ın bozduğu: 54mGG, 2aMGsS) adlar en yakın üyeye bağlanır.
            # 'SilentBoss' gibi düzgün okunmuş ama listede olmayan bir ad ayrı kişidir; SilentArcher'a yazılmaz.
            if sc and party_only and any(ch.isdigit() for ch in nm) and b1 >= 0.4 and b1 - b2 >= 0.1:
                self.party.add(nm, sc[0][1])
                return ("p", sc[0][1])
            if party_only:
                k = self._clipped(nm)
                if k is not None:
                    return ("p", k)             # başı kesik okunmuş ad: yeni (sahte) kişi açma, yazımı da öğrenme
                if not create:
                    return None
                return ("p", self.party.add(nm))
        if party_only and not create:
            return None
        so = self.other.scores(nm)
        if so and so[0][0] >= 0.8:
            return ("o", self.other.add(nm, so[0][1]))
        return ("o", self.other.add(nm))

    def _clipped(self, nm):
        """Satırın başı kesik okunmuşsa ad, bir parti üyesinin adının SONU olur: 'herif' <- Degisikherif.
        Kesilen yer bir harfin ortasına denk gelebilir ('wcher' <- SilentArcher): ilk harf atılarak da denenir.
        Yalnızca TEK bir üyeye uyuyorsa o üyenin anahtarı döner. (Mesaj kutusu bölgesi yazıyı keserse — 4.9'da
        böyle bir oturumda değerli drop 'wcher' adlı sahte bir kişiye yazılmıştı — dropların sahibi şaşmasın.)"""
        d = _nk(nm)
        for tail, need in ((d, 4), (d[1:], 3)):
            if len(tail) < need:
                continue
            hits = [k for k in self.party.spell
                    if len(_nk(self.party.display(k))) >= len(tail) + 2 and _nk(self.party.display(k)).endswith(tail)]
            if len(hits) == 1:
                return hits[0]
            if hits:
                return None
        return None

    def display(self, key):
        ns, k = key
        return (self.party if ns == "p" else self.other).display(k)


# ---- aynı eşya mı, yoksa adı benzeyen BAŞKA bir eşya mı? (4.17)
# Adın tamamına bakan benzerlik (%82) OCR hatalarını tolere eder ama aynı kalıptaki farklı eşyaları da yutar:
# 'Blessed Enchant Scroll(INT)' ile '(HP)' %89, 'Priest Cracker' ile 'Priest Hacker' %88, 'Great Axe' ile 'Great Mace' %82
# benzer. Listede yalnızca biri varsa diğeri sessizce onun adına (ve fiyatına) sayılıyordu.
# OCR hatası harfleri bozar; farklı eşya ise bir KELİMEYİ değiştirir. Bu yüzden benzerlik eşiğini geçen aday, kelime
# kelime de denetlenir: listedeki adın her kelimesi okunan metinde en çok 1 harf (8+ harfli kelimede 2 harf) farkla
# bulunmalıdır. Ayırt edici kısa ekler — parantez içindekiler, BÜYÜK harfli kısaltmalar (HP, MP, INT), sayılar — 3 harfe
# kadar birebir tutmalıdır ('(HP)' ile '(MP)' tek harf farkla ayrı eşyadır).
_OCR_FOLD = str.maketrans({"0": "o", "1": "l", "i": "l", "5": "s", "8": "b", "6": "g", "9": "g", "q": "g",
                           "2": "z", "3": "e", "4": "a", "7": "t"})
_ITEM_WORD = re.compile(r"[A-Za-z0-9]+")


def _item_words(name):
    """Eşya adının kelimeleri: [(OCR'ın karıştırdığı harfler katlanmış kelime, ayırt edici mi)]."""
    s = re.sub(r"['’`´]", "", name or "")
    out, depth, pos = [], 0, 0
    for m in _ITEM_WORD.finditer(s):
        for ch in s[pos:m.start()]:
            depth += 1 if ch in "([{" else -1 if ch in ")]}" and depth else 0
        pos = m.end()
        w = m.group(0)
        strict = depth > 0 or (len(w) >= 2 and w.isupper()) or any(ch.isdigit() for ch in w)
        f = w.lower().translate(_OCR_FOLD).replace("rn", "m").replace("vv", "w")
        if f:
            out.append((f, strict))
    return out


def _word_budget(n, strict):
    if strict and n <= 3:
        return 0
    return 1 if n <= 7 else 2


def same_item(raw, cand):
    """Okunan 'raw' metni, 'cand' adındaki eşyanın (OCR hatalı da olsa) kendisi olabilir mi? Kelimelerinden biri
    bütünüyle farklıysa — ya da okunan metinde fazladan / eksik bir kelime varsa — başka bir eşyadır."""
    cw = _item_words(cand)
    a = "".join(w for w, _s in _item_words(raw))
    b = "".join(w for w, _s in cw)
    if a == b:
        return True
    if not a or not b:
        return False
    word_of = [k for k, (w, _s) in enumerate(cw) for _ in w]         # b'nin her harfi hangi kelimede
    n, m = len(a), len(b)
    D = [list(range(m + 1))] + [[i] + [0] * m for i in range(1, n + 1)]
    for i in range(1, n + 1):
        ai, row, up = a[i - 1], D[i], D[i - 1]
        for j in range(1, m + 1):
            row[j] = min(up[j - 1] + (ai != b[j - 1]), up[j] + 1, row[j - 1] + 1)
    cost = [0] * len(cw)
    i, j = n, m
    while i > 0 or j > 0:
        if i > 0 and j > 0 and D[i][j] == D[i - 1][j - 1] + (a[i - 1] != b[j - 1]):
            if a[i - 1] != b[j - 1]:
                cost[word_of[j - 1]] += 1                             # harf değişmiş
            i, j = i - 1, j - 1
        elif j > 0 and D[i][j] == D[i][j - 1] + 1:
            cost[word_of[j - 1]] += 1                                 # addaki harf okunan metinde yok
            j -= 1
        else:                                                         # okunan metinde fazladan harf: iki kelimenin
            for k in {word_of[j - 1] if j > 0 else None, word_of[j] if j < m else None} - {None}:
                cost[k] += 1                                          # arasındaysa ikisine de yazılır
            i -= 1
    return all(c <= _word_budget(len(w), s) for c, (w, s) in zip(cost, cw))


class ItemBook(object):
    """Eşya adları: bilinen listeye (ad + takma adlar) benzerse oraya bağlanır;
    bilinmeyen adlar kendi aralarında kümelenir (OCR varyantları tek satırda toplanır).
    Benzerlik tek başına yetmez: aday ayrıca same_item() denetiminden geçmelidir (adı benzeyen başka eşya yutulmasın)."""

    def __init__(self, vocab):
        self.unk = Clusters()
        self.set_vocab(vocab)

    def set_vocab(self, vocab):
        self.vds = []
        for v in vocab:
            m, c = (v, v) if isinstance(v, str) else v
            d = _ds(m)
            if d:
                self.vds.append((d, c, m))

    def match_vocab(self, raw):
        d = _ds(raw)
        if len(d) < 3 or not self.vds:
            return None
        best, cands = {}, []
        for vd, c, m in self.vds:
            r = _ratio(d, vd)
            if r > best.get(c, 0):
                best[c] = r
            if r >= 0.72:
                cands.append((r, c, m))
        cands.sort(key=lambda x: -x[0])                  # (sıralama kararlı: eşit benzerlikte listedeki sıra korunur)
        for b1, c1, m in cands:
            if b1 < 0.82:
                b2 = max([r for c, r in best.items() if c != c1] or [0.0])
                if b1 - b2 < 0.15:
                    continue
            if same_item(raw, m):
                return c1
        return None

    def resolve(self, raw):
        raw = re.sub(r"\s+", " ", raw or "").strip(" .,:;'\"-*_|")
        if len(_ds(raw)) < 3:
            return None
        c = self.match_vocab(raw)
        if c:
            return ("v", c)
        if " " not in raw:
            raw = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", raw)
        for r, k in self.unk.scores(raw):                # tanınmayan adlar da kelime denetimiyle kümelenir:
            if r < 0.85:                                 # '…Scroll(STR)' ile '…Scroll(DEX)' ayrı satırlarda kalır
                break
            sp = [v for v, _ in self.unk.spell[k].most_common(4)] + ([self.unk.fixed[k]] if k in self.unk.fixed else [])
            if any(same_item(raw, v) for v in sp):
                return ("u", self.unk.add(raw, k))
        return ("u", self.unk.add(raw))

    def display(self, key):
        ns, k = key
        return k if ns == "v" else self.unk.display(k)


# OCR'ın sık karıştırdığı harf→rakam düzeltmeleri (sadece coin miktarında kullanılır)
_DIGIT_FIX = str.maketrans({"O": "0", "o": "0", "D": "0", "Q": "0", "I": "1", "l": "1", "|": "1",
                            "i": "1", "Z": "2", "z": "2", "S": "5", "s": "5", "B": "8", "G": "6",
                            "g": "9", "q": "9"})
# ('un': satırın altı kesik görünürken 'p'nin kuyruğu okunmaz; 'aot': aynı durumda 'got')
PICK_RE = re.compile(r"^[^A-Za-z]{0,3}[Pp][il1|][cs]\w{0,4}\s*u[pqn]\s*(.*)$")
COINNUM_RE = re.compile(r"^([0-9ODQIl|iZzSsBGgq.,]{1,12})[^A-Za-z0-9]{0,3}([A-Za-z]{2,6})")
GOT_SPACED = re.compile(r"\s[gqa][o0]t\s", re.I)
GOT_ANY = re.compile(r"[gq][o0]t", re.I)


def parse_line(text, name_score=None):
    """Bir log satırını çözer:
      ('coin', miktar) | ('coin_bad',) | ('pickup', eşya) | ('item', isim, eşya) | None
    'Picked up <eşya>' kendi aldığın eşyadır; partide hemen ardından '<sen> got <eşya>' gelir."""
    raw = (text or "").strip()
    ds = re.sub(r"\s+", "", raw)
    if len(ds) < 6:
        return None
    low = ds.lower()
    if "damage" in low or "received" in low or "recovered" in low:
        return None

    pm = PICK_RE.match(raw) or PICK_RE.match(ds)
    if pm:
        rest = pm.group(1).strip()
        cm = COINNUM_RE.match(rest)
        w = cm.group(2).lower() if cm else ""
        ndig = sum(ch.isdigit() for ch in cm.group(1)) if cm else 0
        if cm and (_ratio(w, "coins") >= 0.6 or w[:2] in ("co", "ca", "c0", "go", "ga")
                   or (ndig >= 2 and w[:1] in ("c", "g"))):
            num = re.sub(r"[.,]", "", cm.group(1).translate(_DIGIT_FIX))
            if num.isdigit() and 1 <= int(num) <= 50000000:
                return ("coin", int(num))
            return ("coin_bad",)
        if re.search(r"c[o0a][il1]n", rest.lower()):
            return ("coin_bad",)
        item = rest.strip(" .,:;")
        return ("pickup", item) if len(_ds(item)) >= 3 else None

    # '<isim> got <eşya>'
    sm = GOT_SPACED.search(raw)
    if sm:
        name, item = raw[:sm.start()], raw[sm.end():]
        toks = name.split()                     # satır başındaki tek karakterlik OCR artığı ('_', '|', "'") ad değildir
        while len(toks) > 1 and len(_clean_name(toks[0]).strip("_")) <= 1:
            toks.pop(0)
        name = "".join(toks)
        if len(_clean_name(name)) >= 3 and len(_ds(item)) >= 3:
            return ("item", _clean_name(name), item.strip(" .,:;"))
    # boşluksuz/bozuk metin: her 'got' adayını dene, ad kısmı parti adına en çok benzeyeni seç
    best = None
    for m in GOT_ANY.finditer(ds):
        name, item = _clean_name(ds[:m.start()]), ds[m.end():].strip(" .,:;")
        if len(name) < 3 or len(_ds(item)) < 3:
            continue
        sc = name_score(name) if name_score else 0.0
        if best is None or sc > best[0] + 1e-9:
            best = (sc, name, item)
        if not name_score:
            break
    if best:
        return ("item", best[1], best[2])
    return None


def alert_flags(txt):
    t = (txt or "").lower()
    dc = fuzzy_find(t, "disconnected from server") or fuzzy_find(t, "disconnected")
    dead = (fuzzy_find(t, "teleport back") or fuzzy_find(t, "re-spawn point")
            or fuzzy_find(t, "respawn point"))
    return dc, dead


def parse_gold(txt):
    """Envanterdeki altın yazısı: '3.703.472' -> 3703472 (okunamazsa None)."""
    best = None
    for g in re.findall(r"[0-9OoDIlSB][0-9OoDIlSB.,' ]{2,16}", txt or ""):
        d = re.sub(r"[^0-9]", "", g.translate(_DIGIT_FIX))
        if len(d) >= 1 and (best is None or len(d) > len(best)):
            best = d
    if not best or len(best) > 10:
        return None
    v = int(best)
    return v if v <= 2100000000 else None


def read_gold(frame):
    """Altını üç ölçekte okur, en az ikisi aynıysa o değeri döndürür (tek okumaya güvenmez).
    5.0: üçüncü okuma yalnızca sonucu değiştirebilecekse yapılır. İlk ikisi aynı değeri verdiyse karar bellidir; ikisi
    de okuyamadıysa üçüncü tek başına iki oy edemez. Sonuç 4.22 ile birebir aynıdır; Tesseract çağrısı çoğu okumada
    üçten ikiye iner (okunamayan alanda da: her çağrı ayrı bir süreçtir, zayıf bilgisayarda ~0,5 sn)."""
    a = parse_gold(ocr_text(prep_for_ocr(frame, 3), psm=7))
    b = parse_gold(ocr_text(prep_for_ocr(frame, 4), psm=7))
    if a == b:
        return a                                            # (ikisi de None: okunamadı)
    c = parse_gold(ocr_text(prep_for_ocr(frame, 5), psm=7))
    return c if c is not None and c in (a, b) else None


# Sol üstteki ad satırı: 'Lv70 SilentArcher'. Ad, SEVİYE SAYISINDAN SONRA gelen kelimedir.
# 4.17'ye kadar kalıp 'Lv' harflerini de arıyordu; 'L' harfi çerçevenin sol süsüne değdiği için sık bozuk okunur
# ('.v70 SilentArcher', '\v70 …', '1v70 …', '~" 70 …'): ad doğru okunduğu hâlde satır tanınmıyordu (gerçek ekran
# görüntülerinin üçte birinde). Sayı aranır: 'o' sayının içinde rakam sayılır ('7o'), sayı ile ad bitişik olabilir.
HUD_RE = re.compile(r"(?=(\d[\doO]{0,2}?)\s*([A-Za-z][A-Za-z0-9]{2,20}))")


def hud_name(text):
    """Ad satırının OCR metninden karakter adı ('* _Lv70 SilentArcher |' -> 'SilentArcher'); bulunamazsa None.
    Birden çok aday varsa (satır başındaki süsten okunan rakam: '2 lv70 SilentArcher') en uzun ad alınır."""
    best = None
    for m in HUD_RE.finditer(text or ""):
        nm = m.group(2)
        if sum(c.isalpha() for c in nm) >= 3 and (best is None or len(nm) >= len(best)):
            best = nm
    return best


def read_hud_all(frame, which=None):
    """Ad satırını iki ayrı hazırlıkla okur: [ad ya da None, ad ya da None] (çağıran oylar: Tracker.read_main_name).
    Tek kelime kipi (psm 8) kullanılır: satır kipinde (psm 7) Tesseract, çerçeve süsü yüzünden gerçek görüntülerin
    beşte birinde hiçbir şey döndürmüyordu (183 karede doğru okuma: eski yöntem 126, bu yöntem 182).
    which (5.0): 0 / 1 verilirse yalnızca o hazırlık okunur ve tek öğeli liste döner: takip sırasında iki hazırlık art
    arda iki turda okunur (her turda en çok bir Tesseract çağrısı; bkz. Tracker.read_main_name)."""
    if frame is None or frame.size == 0:
        return [None, None] if which is None else [None]
    frame = _hud_trim(frame)
    preps = (lambda: prep_for_ocr(frame, 4),
             lambda: 255 - cv2.resize(frame.max(axis=2), None, fx=4, fy=4, interpolation=cv2.INTER_CUBIC))
    use = preps if which is None else (preps[int(which) % 2],)
    return [hud_name(ocr_text(p(), psm=8)) for p in use]


def _hud_trim(frame):
    """Ad satırı kesitini yazının bittiği yerde keser. Kutu, uzun adlar sığsın diye geniştir; kısa bir adın sağında kalan
    geniş boşluk tek kelime kipinde adın sonuna uydurma harfler ekletebiliyor ('PressNova' -> 'PressNovaits')."""
    mx = frame.max(axis=2)
    hi = int(mx.max())
    cols = np.flatnonzero((mx >= max(90, 0.6 * hi)).sum(axis=0) >= 2) if hi >= 90 else ()
    if not len(cols):
        return frame
    x1 = int(cols[-1]) + 1 + max(6, frame.shape[0] // 3)
    return frame[:, :x1] if 24 <= x1 < frame.shape[1] else frame


def read_hud(frame):
    """Sol üstteki karakter adı (tek seferlik okuma: kurulum / 'Test et'); okunamazsa None."""
    return next((n for n in read_hud_all(frame) if n), None)


# --------------------------------------------------------------- rapor
EVENT_KINDS = {"dead": "ölüm", "dc": "bağlantı kopması", "parti": "parti uyarısı", "oyun": "oyun kapanması", "donma": "oyun donması",
               "genie": "Genie uyarısı", "envanter": "envanter dolu", "can": "düşük can", "degerli": "değerli drop",
               "okuma": "mesaj kutusu izlenemedi"}


def report_rows(s):
    """[(karakter, toplam_eşya, değer, [(etiket, adet_metni, bilinmeyen_mi, değer)])] — ana karakter en üstte.
    Etiketi 'Coin' ile başlayan satır coin'dir ('Coin (tahmini)': diğer üyeye yazılan tahmini coin).
    'Kazanç dışı' eşyaların (s["track"]) değeri satırda görünür ama kişinin toplamına katılmaz."""
    names = list(s["items"].keys())
    if s["main"] not in names:
        names.insert(0, s["main"])
    prices = s.get("prices", {})
    est = s.get("coin_est") or {}
    out = []
    for n in sorted(names, key=lambda x: (x != s["main"], x.lower())):
        rows = []
        if n == s["main"] and s["coins"]:
            rows.append(("Coin", fmt_coin(s["coins"]), False, s["coins"]))
        elif n != s["main"] and est.get(n):
            rows.append(("Coin (tahmini)", fmt_coin(est[n]), False, est[n]))
        ctr = s["items"].get(n, collections.Counter())
        for item, c in sorted(ctr.items(), key=lambda x: (-x[1], x[0])):
            rows.append((item, str(c), item in s["unknown"], c * prices.get(item, 0)))
        out.append((n, sum(ctr.values()), s.get("value", {}).get(n, 0), rows))
    return out


def drop_rates(items, mobs, limit=None):
    """Düşme oranı (5.1): [(eşya, adet, bir düşüş için kesilen mob | None)] — çok düşenden aza, eşitlikte ada göre.
    items: {kişi: {eşya: adet}} ya da {eşya: adet}. mobs: kesilen mob sayısı (her mobun kutusundan bir coin satırı
    gelir); 0 ise oran None. Partide oran bütün partinin droplarına göredir (moblar birlikte kesilir)."""
    tot = collections.Counter()
    for k, v in (items or {}).items():
        if isinstance(v, dict):
            for label, n in v.items():
                tot[label] += int(n or 0)
        else:
            tot[k] += int(v or 0)
    rows = sorted(((l, n) for l, n in tot.items() if n > 0), key=lambda e: (-e[1], e[0]))
    if limit:
        rows = rows[:limit]
    return [(l, n, (mobs / float(n)) if mobs else None) for l, n in rows]


def fmt_rate(per):
    """'her 37 mobda 1' · 'her 3,4 mobda 1' · bir mobdan birden çok düşüyorsa 'mob başına 1,3'."""
    if per is None:
        return ""
    if per >= 10:
        return "her %s mobda 1" % fmt_int(round(per))
    if per >= 1:
        return "her %s mobda 1" % ("%.1f" % per).replace(".", ",")
    return "mob başına %s" % ("%.1f" % (1.0 / per)).replace(".", ",")


def rates(s):
    """Saatlik hızlar (aktif süreye göre): kendi ve parti için ayrı ayrı 'sadece coin' ve 'coin + eşya'.
    {"me": {"coin", "items", "total", "coin_h", "total_h"}, "party": {...}} — süre 2 dakikadan kısaysa hızlar 0."""
    sec = max(1, int(s.get("active_sec") or 0))
    k = 3600.0 / sec if sec >= 120 else 0.0
    me_coin, me_total = s.get("coins_me", s["coins"]), s.get("value_me", s["coins"])     # (coins_me: + ikinci karakterinin payı)
    p_coin = s.get("coins_party", s["coins"])
    p_total = s.get("value_total", me_total)
    out = {}
    for key, coin, total in (("me", me_coin, me_total), ("party", p_coin, p_total)):
        out[key] = {"coin": coin, "items": total - coin, "total": total, "coin_h": coin * k, "total_h": total * k}
    return out


def mob_stats(s):
    """Kesilen mob: {"n": adet, "per_h": saatte (süre 2 dakikadan kısaysa 0), "coin_per": mob başına ortalama coin}.
    Mob sayısı coin satırlarından gelir: her mobun kutusundan bir 'Picked up N Coins' satırı düşer."""
    n = int(s.get("mobs", s.get("coin_lines", 0) + s.get("coin_bad", 0)) or 0)
    sec = max(1, int(s.get("active_sec") or 0))
    lines = int(s.get("coin_lines") or 0)
    return {"n": n, "per_h": n * 3600.0 / sec if sec >= 120 else 0.0,
            "coin_per": int(round(s.get("coins", 0) / float(lines))) if lines else 0}


def _duration(s):
    if "active_sec" in s:                       # duraklatılan süre hariç
        return max(0, int(s["active_sec"]))
    return max(0, int((s["ended"] or time.time()) - s["started"]))


def _hms(sec):
    return "%02d:%02d:%02d" % (sec // 3600, sec % 3600 // 60, sec % 60)


def _event_summary(s):
    ev = [e for e in s["events"] if (len(e) > 3 and e[3] in ("alarm", "valuable")) or e[1] in ("parti", "oyun", "okuma", "devam")]
    c = collections.Counter(e[1] for e in s["events"] if len(e) > 3 and e[3] in ("alarm", "valuable"))
    parts = ["%d %s" % (c[k], v) for k, v in EVENT_KINDS.items() if c[k]]
    return ev, (", ".join(parts) if parts else "uyarı yok")


def _notes(s):
    notes = ["Coin = yerden toplanan (brüt). 'Altın net' ise envanterdeki bakiyenin değişimi: Genie'nin pot alımı,"
             " tamir, ışınlanma gibi harcamalar düşülmüş hâlidir. Coin sadece kendi karakterin için görünür."]
    if s.get("mobs") or s.get("coin_lines"):
        notes.append("Kesilen mob = coin satırı sayısı (her mobun kutusundan bir coin satırı düşer).")
    if s.get("value_total"):
        notes.append("Tahmini kazanç = coin + (eşya adedi × Eşyalar sekmesindeki fiyat).")
    if s.get("track"):
        notes.append("'Kazanç dışı' işaretli eşyalar (%s) sayılır ve değeri gösterilir ama kazanca katılmaz."
                     % ", ".join(sorted(s["track"])[:6]))
    if s.get("coin_est"):
        notes.append("Parti toplamında diğer üyelerin coin'i TAHMİNİDİR: her üyeye, partide olduğu sürede senin "
                     "topladığın kadar coin yazılır (oyun başkasının topladığı coin'i göstermez).")
    if s.get("alts"):
        notes.append("Kazancına ikinci karakterinin (%s) dropları ve tahmini coin payı dahildir (her üyeye senin "
                     "topladığın kadar coin yazılır)." % ", ".join(s["alts"]))
    if (s.get("cost") or {}).get("party"):
        fr = s["cost"]["party"].get("free") or []
        notes.append("Parti masrafı TAHMİNİDİR: her üyenin senin kadar masraf yaptığı varsayılır "
                     "(senin masrafın × masraf yapan üye sayısı)."
                     + (" Masraf yapmıyor diye işaretlediğin üyeler sayılmaz: %s." % ", ".join(fr) if fr else ""))
    rcn = s.get("recon") or {}
    if rcn.get("n") and (rcn.get("fixing") or rcn.get("fix")):
        notes.append("Sağlama: topladığın her coin cüzdanını aynı tutarda artırır. Envanter açıkken cüzdandaki coin artışı ile "
                     "aynı sürede sayılan coin karşılaştırılır; satırı mesaj kutusundan okunamayan coin cüzdandaki artıştan "
                     "eklenir%s. Satırı sayılıp cüzdanda karşılığı görülmeyen coin sayımdan düşülmez." % (
                         " (bu oturumda %d kez, %s coin: o sıradaki DROP satırları da kaçmış olabilir)" % (
                             rcn.get("fix_n", 0), fmt_int(rcn.get("fix", 0))) if rcn.get("fix") else ""))
    elif rcn.get("n"):
        notes.append("Sağlama (gözlem): topladığın her coin cüzdanını aynı tutarda artırır. Envanter açıkken cüzdandaki coin "
                     "artışı ile aynı sürede sayılan coin karşılaştırılır; fark, okunamayan ya da yanlış okunan satırları "
                     "gösterir. Düzeltme kapalı ('recon_fix'): yalnızca ölçülür.")
    gp = s.get("recon_gaps") or {}
    if gp.get("n"):
        gw, gc = int(gp.get("wallet") or 0), int(gp.get("counted") or 0)
        notes.append("Cüzdan %d kez, toplam %s görülemedi: envanter penceresi kapalıydı (AFK farmda Genie, Transformation Scroll "
                     "basınca kapatır) ya da altın alanı örtülüydü. O sırada altın, sağlama ve doluluk izlenemez; coin ve drop mesaj "
                     "kutusundan sayılmaya devam eder. O sürelerde cüzdan %s%s, satırlardan sayılan coin %s%s." % (
                         gp["n"], fmt_dur(int(gp.get("sec") or 0)), "+" if gw >= 0 else "−", fmt_int(abs(gw)), fmt_int(gc),
                         " (fark +%s: arada satış yapılmadıysa satırı okunamayan coin)" % fmt_int(gw - gc)
                         if gw - gc > max(3000, 0.05 * max(gw, 0)) else ""))
    if s["coin_bad"]:
        notes.append("%d coin satırının miktarı okunamadı; toplam coin biraz eksik olabilir." % s["coin_bad"])
    bad = int(s.get("read_bad_sec") or 0)
    if bad:
        notes.append("Mesaj kutusu toplam yaklaşık %s İZLENEMEDİ (kutu küçük ya da üstü örtülü); bu sürede gelen drop ve "
                     "coin satırları kaçmış olabilir. Saatleri 'Olaylar'da; kutunun o anki görüntüleri "
                     "Raporlar/teshis_hizalama klasöründe." % fmt_dur(bad))
    elif s["gaps"]:
        notes.append("%d karede mesaj kutusu hizalanamadı; birkaç drop kaçmış olabilir." % s["gaps"])
    if s["unknown"]:
        notes.append("'?' işaretli eşya adları OCR tahminidir; Drop'lar sekmesinde seçip listeye ekleyebilirsin.")
    if s.get("junk_hidden"):
        notes.append("%d değersiz eşya listelenmedi (Eşyalar sekmesinde 'Değersiz' işaretli)." % s["junk_hidden"])
    return notes


def build_report(t):
    s = t.snapshot() if hasattr(t, "snapshot") else t
    dur = _duration(s)
    fmt = "%d.%m.%Y %H:%M:%S"
    lines = ["KO Takip Raporu (v%s)" % VERSION]
    if s.get("spot"):
        lines.append("Spot      : %s" % s["spot"])
    lines += ["Başlangıç : %s" % datetime.datetime.fromtimestamp(s["started"]).strftime(fmt),
              "Bitiş     : %s" % datetime.datetime.fromtimestamp(s["ended"] or time.time()).strftime(fmt),
              "Süre      : %s" % _hms(dur)]
    if s.get("gold_net") is not None:
        lines.append("Altın      : %s → %s  (net %s%s, harcamalar dahil)" % (
            fmt_int(s["gold_start"]), fmt_int(s["gold_now"]), "+" if s["gold_net"] >= 0 else "-", fmt_int(abs(s["gold_net"]))))
    rc = s.get("recon") or {}
    if rc.get("n") and (rc.get("fixing") or rc.get("fix")):  # 4.21: sağlama sayımı düzeltir (bkz. Tracker._recon_fix)
        left = int(rc.get("left") or 0)
        lines.append("Sağlama    : cüzdandaki coin artışı %s · satırlardan sayılan %s · sağlamadan eklenen %s%s · kalan fark %s" % (
            fmt_int(rc["wallet"]), fmt_int(rc["counted"]), fmt_int(rc.get("fix", 0)),
            " (%d kez)" % rc.get("fix_n", 0) if rc.get("fix") else "",
            "yok" if left == 0 else ("+" if left > 0 else "-") + fmt_int(abs(left))))
    elif rc.get("n"):                                        # düzeltme kapalı (4.19 / 4.20 davranışı): yalnızca ölçülür
        d = int(rc.get("diff") or 0)
        lines.append("Sağlama    : cüzdandaki coin artışı %s · aynı sürede sayılan coin %s · fark %s  (gözlem; sayımı değiştirmez)" % (
            fmt_int(rc["wallet"]), fmt_int(rc["counted"]), "yok" if d == 0 else ("+" if d > 0 else "-") + fmt_int(abs(d))))
    dg = s.get("digits") or {}
    if dg and dg.get("primary"):                             # 4.20: okuyucu asıl okuyucu (bkz. digits.Shadow)
        g, c = dg.get("gold") or {}, dg.get("coin") or {}
        lines.append("Rakam okuyucu: altın %d kez şablondan, %d kez Tesseract'tan · coin tutarı %d şablondan, %d Tesseract'tan"
                     " · Tesseract'la karşılaştırma: %d aynı, %d farklı" % (
                         g.get("tpl", 0), g.get("ocr", 0), c.get("tpl", 0), c.get("ocr", 0),
                         g.get("same", 0) + c.get("same", 0), g.get("diff", 0) + c.get("diff", 0)))
    elif dg:
        def part(name, c):
            return "%s %d aynı, %d farklı, %d emin değil" % (name, c.get("same", 0), c.get("diff", 0), c.get("unsure", 0))
        lines.append("Rakam okuyucu (gölge): %s · %s · coin satırı tanıma %d / %d" % (
            part("altın", dg.get("gold") or {}), part("coin", dg.get("coin") or {}),
            (dg.get("line") or {}).get("hit", 0), (dg.get("line") or {}).get("hit", 0) + (dg.get("line") or {}).get("miss", 0)))
    if s.get("value_total"):
        me = s.get("value_me", s["value_total"])
        v = "Tahmini kazancın: %s" % fmt_coin(me)
        if dur >= 300:
            # (sadece coin: kazançla aynı tabandan — ikinci karakterimin tahmini coin payı dahil; Canlı sayfasıyla aynı)
            v += "  (saatte ~%s · sadece coin ~%s/sa)" % (fmt_coin(me * 3600.0 / dur),
                                                         fmt_coin(s.get("coins_me", s["coins"]) * 3600.0 / dur))
        lines.append(v)
        v = "Parti toplamı   : %s" % fmt_coin(s["value_total"])
        if dur >= 300:
            v += "  (saatte ~%s%s)" % (fmt_coin(s["value_total"] * 3600.0 / dur),
                                      " · coin tahmini dahil" if s.get("coin_est") else "")
        lines.append(v)
        tv = sum((s.get("track_value") or {}).values())
        if tv:
            lines.append("Kazanç dışı     : %s (kazanca katılmadı)" % fmt_coin(tv))
    co = s.get("cost") or {}
    if co.get("on") and co.get("rows"):
        parts = []
        for r in co["rows"]:
            if r["k"] == "genie":
                parts.append("Genie %s × %s TL/sa = %s TL" % (_hms(r["n"]), fmt_tl(round(r["unit"], 2)), fmt_tl(round(r["tl"], 2))))
            elif r["k"] == "hammer":
                parts.append("Magic Hammer %d × %s TL = %s TL" % (r["n"], fmt_tl(round(r["unit"], 2)), fmt_tl(round(r["tl"], 2))))
            else:
                parts.append("%s %d adet = %s coin%s" % (r["label"], r["n"], fmt_coin(r["coin"]),
                                                       " (%s TL)" % fmt_tl(round(r["tl"], 2)) if r.get("tl") is not None else ""))
        lines.append("Masraf          : ~%s TL%s" % (fmt_tl(round(co["tl"], 2)), " + iksirler (GB fiyatı yok)" if co.get("partial") else ""))
        lines += ["   " + p for p in parts]
        if co.get("coin") is not None and co.get("gb"):
            me = s.get("value_me", 0)
            per_gb_tl = co["gb"]
            lines.append("Net kazancın    : %s coin%s" % (
                fmt_coin(me - co["coin"]), "  (~%s TL)" % fmt_tl(round((me - co["coin"]) * per_gb_tl / float(max(1, s.get("gb_coin") or 100000000)), 2))))
        pc = co.get("party")
        if pc:
            lines.append("Parti masrafı   : ~%s TL  (senin masrafın × %s üye; tahmini)" % (
                fmt_tl(round(pc["tl"], 2)), ("%.1f" % pc["k"]).replace(".", ",")))
            if pc.get("free"):
                lines.append("                  masraf yapmıyor sayılan: %s" % ", ".join(pc["free"]))
            if pc.get("coin") is not None and co.get("gb") and s.get("value_total"):
                pn = s["value_total"] - pc["coin"]
                lines.append("Parti neti      : %s coin  (~%s TL)" % (
                    fmt_coin(pn), fmt_tl(round(pn * co["gb"] / float(max(1, s.get("gb_coin") or 100000000)), 2))))
    mb = mob_stats(dict(s, active_sec=dur))
    if mb["n"]:
        v = "Kesilen mob     : %s" % fmt_int(mb["n"])
        extra = []
        if dur >= 300:
            extra.append("saatte ~%s" % fmt_int(round(mb["n"] * 3600.0 / dur)))
        if mb["coin_per"]:
            extra.append("mob başına ~%s coin" % fmt_int(mb["coin_per"]))
        lines.append(v + ("  (%s)" % " · ".join(extra) if extra else ""))
    lines.append("")
    dr = drop_rates(s.get("items"), s.get("mobs") or 0, 15) if s.get("mobs") else []
    if dr:                                               # 5.1: düşme oranı (en çok düşen 15 eşya)
        lines.append("Düşme oranı (%s mob%s):" % (fmt_int(s["mobs"]), "" if s.get("solo") else " · bütün parti"))
        w = max(len(l) for l, _n, _p in dr)
        for l, n, per in dr:
            lines.append("   %-*s %5d adet   %s" % (w, l, n, fmt_rate(per)))
        lines.append("")
    for n, total, value, rows in report_rows(s):
        head = n + ("   (%d eşya)" % total if total else "")
        if value and value != s["coins"]:
            head += "   ~%s" % fmt_coin(value)
        lines.append(head)
        if not rows:
            lines.append("   (drop yok)")
        for label, val, unk, v in rows:
            if label == "Coin":
                extra = "%d satır" % s["coin_lines"]
                if fmt_coin(s["coins"]) != str(s["coins"]):
                    extra = "%s · %s" % (fmt_int(s["coins"]), extra)
                if dur >= 300:
                    extra += " · saatte ~%s" % fmt_coin(s["coins"] * 3600.0 / dur)
                lines.append("   %s Coin   (%s)" % (val, extra))
            else:
                lines.append("   %s %s%s%s%s" % (val, label, " ?" if unk else "", "   ~%s" % fmt_coin(v) if v else "",
                                               "  (kazanç dışı)" if label in (s.get("track") or ()) else ""))
        lines.append("")
    ev, summary = _event_summary(s)
    lines.append("Olaylar: " + summary)
    lines += ["   %s  %s%s" % (e[0], e[2], "  [görüntü]" if len(e) > 4 and e[4] else "") for e in ev] or ["   (olay yok)"]
    lines.append("")
    lines.append("Notlar:")
    lines += [" - " + x for x in _notes(s)]
    return "\n".join(lines)


def report_summary(t):
    """Durdurma sonrası 'Oturum özeti' (5.2): arayüzün çizdiği yalın sözlük (JSON'a çevrilebilir).
    Metin raporu (build_report) her şeyi tek sütunda sayar; sağlama ve okuyucu satırları sonucun önüne geçtiği için
    okuması güçtü. Özet önce SONUCU verir (kazanç, saatlik hız, masraf düşülünce kalan), sonra nereden geldiğini (coin,
    en çok kazandıran eşyalar, değerli droplar, parti), en sonda yalnızca DİKKAT gerektirenleri (kaçmış olabilecek
    satırlar, fiyatı olmayan / tanınmayan eşyalar). Rakamlar build_report ile aynı kaynaktan gelir."""
    s = t.snapshot() if hasattr(t, "snapshot") else t
    dur = _duration(s)
    rt = rates(dict(s, active_sec=dur))
    mb = mob_stats(dict(s, active_sec=dur))
    fmt = "%d.%m.%Y %H:%M"
    main = s.get("main") or ""
    alts = [a for a in (s.get("alts") or []) if a != main]
    # 'Benim' sayılan adlar: ekrandaki karakter, oturumun önceki karakterleri (karakter değiştirdiysem) ve ikinci
    # karakterlerim. Kazanç (value_me) bunların toplamıdır: döküm de aynı adlardan çıkmalı, yoksa toplamı tutmaz.
    mine = list(s.get("mine") or [main] + alts)
    est = s.get("coin_est") or {}
    est_other = any(v for k, v in est.items() if k not in mine)
    people = report_rows(s)
    # Parti oturumu mu? Anlık panel durumuna (s["solo"]) bakılmaz: parti durdurmadan önce dağıldıysa ya da oturum
    # 'Raporla ve bitir' ile kapatıldıysa panel görünmez, ama oturumun verisinde diğer üyeler durur.
    solo = bool(s.get("solo")) and not est_other and not any(n not in mine and (total or value)
                                                             for n, total, value, _r in people)
    track, prices, unknown = set(s.get("track") or ()), s.get("prices") or {}, set(s.get("unknown") or ())
    val = set(lab for _t, _w, lab in s.get("drops_valuable") or [])
    mit = collections.Counter()
    for n in mine:
        mit.update((s.get("items") or {}).get(n) or {})
    rows = sorted(((lab, c, c * prices.get(lab, 0)) for lab, c in mit.items() if lab not in track),
                  key=lambda x: (-x[2], -x[1], x[0]))
    top = [{"label": l, "n": c, "value": v, "valuable": l in val} for l, c, v in rows if v > 0]
    noprice = [l for l, _c, v in rows if not v and l not in unknown]
    unk = [l for l in mit if l in unknown]
    out = {"spot": s.get("spot") or "", "dur": dur, "solo": solo, "main": main, "alts": alts,
           "coin_own": s.get("coins", 0),                    # yerden topladığım (me.coin: + ikinci karakterimin tahmini payı)
           "start": datetime.datetime.fromtimestamp(s["started"]).strftime(fmt),
           "end": datetime.datetime.fromtimestamp(s.get("ended") or time.time()).strftime(fmt),
           "me": rt["me"], "party": rt["party"], "mobs": mb, "gold_net": s.get("gold_net"),
           "drops": sum(mit.values()), "top": top[:8],
           "top_rest": {"n": max(0, len(top) - 8), "value": sum(x["value"] for x in top[8:])},
           "track_value": sum((s.get("track_value") or {}).values()),
           "valuable": [{"t": time.strftime("%H:%M", time.localtime(t0)), "who": w, "label": lab, "me": w in mine}
                        for t0, w, lab in (s.get("drops_valuable") or [])][-12:],
           "valuable_n": len(s.get("drops_valuable") or []),
           "people": [] if solo else [{"who": n, "me": n in mine, "n": total, "value": value}
                                      for n, total, value, _r in people]}
    co = s.get("cost") or {}
    if co.get("on") and co.get("rows"):
        c = {"tl": co.get("tl"), "coin": co.get("coin"), "partial": bool(co.get("partial")),
             "rows": [{"label": "Genie" if r["k"] == "genie" else "Magic Hammer" if r["k"] == "hammer" else r.get("label"),
                       "k": r["k"], "n": r["n"], "tl": r.get("tl"), "coin": r.get("coin")} for r in co["rows"]]}
        if co.get("coin") is not None and co.get("gb"):
            c["net"] = s.get("value_me", 0) - co["coin"]
            c["net_tl"] = c["net"] * co["gb"] / float(max(1, s.get("gb_coin") or 100000000))
        out["cost"] = c
    ev, summary = _event_summary(s)
    out["events"] = {"text": summary, "rows": [[e[0], e[2]] for e in ev if len(e) > 3 and e[3] == "alarm"][-6:]}
    w = []
    bad = int(s.get("read_bad_sec") or 0)
    if bad:
        w.append("Mesaj kutusu yaklaşık %s izlenemedi (kutu küçük ya da üstü örtülü): bu sürede gelen drop ve coin "
                 "satırları kaçmış olabilir." % fmt_dur(bad))
    elif s.get("gaps"):
        w.append("%d karede mesaj kutusu hizalanamadı; birkaç drop kaçmış olabilir." % s["gaps"])
    if s.get("coin_bad"):
        w.append("%d coin satırının tutarı okunamadı; toplam coin biraz eksik olabilir." % s["coin_bad"])
    rc = s.get("recon") or {}
    if rc.get("fix"):
        w.append("Satırı okunamayan %s coin cüzdandaki artıştan eklendi (%d kez); o sıradaki drop satırları da kaçmış "
                 "olabilir." % (fmt_coin(rc["fix"]), rc.get("fix_n", 0)))
    if unk:
        w.append("%d eşya adı listede yok: Drop'lar sayfasından listeye ekleyip fiyat verebilirsin." % len(unk))
    if noprice:
        w.append("%d eşyanın fiyatı yok, kazanca katılmadı: %s%s." % (len(noprice), ", ".join(noprice[:4]),
                                                                    " ve %d eşya daha" % (len(noprice) - 4) if len(noprice) > 4 else ""))
    if co.get("on") and co.get("partial"):                   # (partial: iksirlerin fiyatı VAR, GB fiyatı yok)
        w.append("GB fiyatı girilmediği için iksir masrafı TL'ye çevrilemedi; masraf düşülmüş kazanç hesaplanmadı "
                 "(Ayarlar > Fiyatlar).")
    nopot = sorted(set(l for r in (co.get("rows") or []) for l in (r.get("noprice") or []))) if co.get("on") else []
    if nopot:
        w.append("Fiyatı olmayan iksirler masrafa katılmadı: %s%s." % (
            ", ".join(nopot[:4]), " ve %d iksir daha" % (len(nopot) - 4) if len(nopot) > 4 else ""))
    if est_other:
        w.append("Parti toplamında diğer üyelerin coin'i tahminidir (oyun başkasının topladığı coin'i göstermez).")
    out["warn"] = w
    return out


def build_html(t, base_dir=None):
    s = t.snapshot() if hasattr(t, "snapshot") else t
    e = html.escape
    dur = _duration(s)
    fmt = "%d.%m.%Y %H:%M"
    parts = ["<!DOCTYPE html><html lang='tr'><head><meta charset='utf-8'><title>KO Takip Raporu</title><style>",
             "body{font-family:Segoe UI,Arial,sans-serif;background:#14171c;color:#e6e6e6;margin:0;padding:24px}",
             "h1{font-size:20px;margin:0 0 4px}.meta{color:#9aa4b2;margin-bottom:18px}.big{font-size:18px;color:#ffd166;margin-bottom:14px}",
             ".grid{display:flex;flex-wrap:wrap;gap:14px}.card{background:#1d2128;border-radius:8px;padding:12px 16px;min-width:260px}",
             ".card h2{font-size:15px;margin:0 0 8px;color:#7fb2ff}.card h2 small{color:#ffd166;font-weight:normal;margin-left:6px}",
             "table{border-collapse:collapse;width:100%}td{padding:3px 6px;border-bottom:1px solid #2a2f38}",
             "td.n{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}td.v{color:#9aa4b2;text-align:right}",
             ".unk{color:#ffb020}.ev{margin-top:20px}.ev li{margin:4px 0}.note{color:#9aa4b2;font-size:13px}",
             ".shots{display:flex;flex-wrap:wrap;gap:10px;margin-top:10px}.shots a{color:#9aa4b2;font-size:12px;text-decoration:none}",
             ".shots img{display:block;width:320px;border-radius:6px;border:1px solid #2a2f38}",
             "</style></head><body>"]
    title = "KO Takip Raporu" + (" · " + e(s["spot"]) if s.get("spot") else "")
    mb = mob_stats(dict(s, active_sec=dur))
    parts.append("<h1>%s</h1><div class='meta'>%s – %s · süre %s%s</div>" % (
        title, e(datetime.datetime.fromtimestamp(s["started"]).strftime(fmt)),
        e(datetime.datetime.fromtimestamp(s["ended"] or time.time()).strftime(fmt)), _hms(dur),
        " · %s mob%s" % (fmt_int(mb["n"]), " (saatte ~%s)" % fmt_int(round(mb["n"] * 3600.0 / dur)) if dur >= 300 else "")
        if mb["n"] else ""))
    if s.get("value_total"):
        me = s.get("value_me", s["value_total"])
        parts.append("<div class='big'>Tahmini kazancın: %s%s <small>(parti toplamı %s)</small></div>" % (
            fmt_coin(me), " · saatte ~%s" % fmt_coin(me * 3600.0 / dur) if dur >= 300 else "", fmt_coin(s["value_total"])))
    parts.append("<div class='grid'>")
    for n, total, value, rows in report_rows(s):
        parts.append("<div class='card'><h2>%s%s</h2><table>" % (
            e(n), "<small>~%s</small>" % fmt_coin(value) if value else ""))
        if not rows:
            parts.append("<tr><td class='note'>drop yok</td></tr>")
        for label, val, unk, v in rows:
            title = " title='%s'" % fmt_int(s["coins"]) if label == "Coin" else ""
            trk = label in (s.get("track") or ())
            parts.append("<tr><td class='n'%s>%s</td><td%s>%s%s%s</td><td class='v'>%s</td></tr>" % (
                title, e(val), " class='unk'" if unk else "", e(label), " ?" if unk else "",
                " <small style='color:#38bdf8'>kazanç dışı</small>" if trk else "",
                fmt_coin(v) if v and label != "Coin" else ""))
        parts.append("</table></div>")
    parts.append("</div>")
    ev, summary = _event_summary(s)
    items = []
    shots = []
    for x in ev:
        items.append("<li>%s &nbsp; %s</li>" % (e(x[0]), e(x[2])))
        if len(x) > 4 and x[4]:
            rel = os.path.relpath(x[4], base_dir).replace("\\", "/") if base_dir else x[4]
            shots.append("<a href='%s'><img src='%s'>%s %s</a>" % (e(rel), e(rel), e(x[0]), e(x[2])))
    parts.append("<div class='ev'><b>Olaylar:</b> %s<ul>%s</ul></div>" % (e(summary), "".join(items) or "<li>olay yok</li>"))
    if shots:
        parts.append("<div class='shots'>%s</div>" % "".join(shots))
    parts.append("<div class='note'>%s</div></body></html>" % "<br>".join(e(x) for x in _notes(s)))
    return "".join(parts)


def build_csv(t):
    s = t.snapshot() if hasattr(t, "snapshot") else t
    prices = s.get("prices", {})
    rows = ["karakter;kalem;adet;birim_fiyat;deger"]
    rows.append("%s;Coin;%d;1;%d" % (s["main"], s["coins"], s["coins"]))
    for n, ctr in s["items"].items():
        for item, k in sorted(ctr.items(), key=lambda x: -x[1]):
            p = prices.get(item, 0)
            rows.append("%s;%s;%d;%d;%d" % (n.replace(";", ","), item.replace(";", ","), k, p, p * k))
    return "\n".join(rows)
