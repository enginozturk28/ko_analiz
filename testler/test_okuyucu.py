# -*- coding: utf-8 -*-
"""Mesaj kutusu okuyucusu (detectors.LineReader) — yapay kayan kutu sınaması.
Her satır bir kimlik çubuğu (barkod) taşır; OCR yerine o okunur. Beklenen: HER satır (mavi olsun olmasın) TAM BİR KEZ okunur.
Kullanım: python test_okuyucu.py [--kaynak <klasör>]   (--kaynak: eski kodla aynı sınamayı çalıştırmak için)"""
import os, sys, random
SRC = sys.argv[sys.argv.index("--kaynak") + 1] if "--kaynak" in sys.argv else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SRC)
import cv2, numpy as np
import core, detectors

W = 489
BLUE, SP, YEL, RED, CYAN, WHITE = (195, 153, 155), (176, 107, 110), (122, 226, 224), (90, 89, 173), (208, 210, 95), (240, 240, 240)
SHORT = [("40 SP Used", RED), ("80 SP Used", RED), ("33 SP Recovered", SP), ("100 SP Recovered", SP), ("Stop Attack", CYAN),
         ("Uruk Tron received 2913 damage", WHITE), ("Using Thrust", YEL), ("Using Light Feet", YEL), ("Beginning attack on Uruk Tron", CYAN)]
DROPS = ["Picked up %d Coins.", "NaughtyThief got Potion of Sagacity", "shh got Priest Cracker", "SilentArcher got Golden Goblet",
         "NaughtyHunter got Blessed Elemental Scroll", "Picked up Golden Goblet"]
# 'döngü' senaryosu: oyundaki gibi hep aynı üç satır döner (aynı görünüm = aynı kimlik); arada tekil satırlar gelir
CYCLE = [(4001, "Using Minor Healing", YEL), (4002, "100 SP Used", RED), (4003, "60 HP Recovered", SP)]
BX = 385                                                    # kimlik çubuklarının başladığı sütun
CX = BX - 12                                                # 'alt uzantı' çubuğu: satırın altı kesikse görünmez


def decode(im):
    """Kimlik çubukları satırın büyük harf yüksekliğindedir; komşu satırın çubuğu karışmasın diye kırpılan şeridin
    yalnızca orta piksel satırlarına bakılır (şerit, satırın 2 px üstünü ve altını da içerir).
    Satırın altı kesikse (alt uzantı çubuğu görünmüyorsa) OCR'ın bozulmasını taklit etmek için boş döner."""
    if im is None or im.size == 0:
        return ""
    h = im.shape[0]
    mid = im[max(0, h // 3):h // 2 + 1]
    if mid[:, BX - 6:BX - 3].max() < 100:
        return ""
    if im[int(h * 0.55):, CX:CX + 3].max() < 100:
        return ""                                            # alt uzantılar kesik: 'Picked un', 'aot' gibi okunurdu
    return "ID%d" % sum(1 << i for i in range(12) if mid[:, BX + i * 5:BX + i * 5 + 3].max() > 100)


core.prep_for_ocr = lambda bgr, scale=3: bgr                # OCR yerine kimlik çubuğu okunur
core.ocr_lines = lambda imgs: [decode(im) for im in imgs]


def render(lines, pitch, scale, cap, first_top, H, anchor="alt", cover=None, noise=None):
    """lines: [(id, metin, renk)].
    anchor 'alt': en alttaki satır kutunun dibine tam oturur. 'ust': satırlar yukarıdan dizilir; kutu yüksekliği satır
    aralığının tam katı değilse EN YENİ satır altta yarım görünür (oyunun bazı kutu boyutlarında yaptığı gibi).
    cover: (y0, y1) kutunun bu piksel satırları başka bir pencereyle örtülüdür."""
    img = np.full((H, W, 3), 14, np.uint8)
    if anchor == "ust":
        n = int(np.ceil((H - first_top) / float(pitch)))
        vis = lines[-n:]
        y0 = first_top
    else:
        n = int((H - first_top) // pitch)
        vis = lines[-n:]
        y0 = first_top + (n - len(vis)) * pitch
    for k, (lid, text, col) in enumerate(vis):
        top = int(round(y0 + k * pitch))
        cv2.putText(img, text, (10, top + cap), cv2.FONT_HERSHEY_SIMPLEX, scale, col, 1, cv2.LINE_AA)
        img[max(0, top - 2):top + int(pitch) + 2, CX - 2:] = 14      # uzun yazı kimlik çubuklarına taşmasın
        img[top + 1:top + cap, BX - 6:BX - 3] = col
        img[top + cap:top + cap + 3, CX:CX + 3] = col                # alt uzantı çubuğu (satırın dibi)
        for i in range(12):
            if lid >> i & 1:
                img[top + 1:top + cap, BX + i * 5:BX + i * 5 + 3] = col
    if cover:
        img[cover[0]:cover[1]] = noise[cover[0]:cover[1]]
    return img


def run(name, pitch, mix, frames=260, seed=1, max_step=3, first_top=5, cap_ratio=0.68, H=272, anchor="alt", cycle=False,
        covers=(), seyrek=None, sablon=False, pitch2=None, degis=None):
    """covers: [(ilk_kare, son_kare, y0, y1)] — o karelerde kutunun [y0, y1) satırları örtülür.
    seyrek: verilirse her 'seyrek' karede TEK satır gelir (gerçek oyundaki gibi: satırlar arasında saniyeler geçer;
    en yeni satır kutunun dibinde uzun süre bekler).
    sablon: mavi satırlar Tesseract'tan ÖNCE 'şablon okuyucuya' sorulur (4.20, LineReader.pre_text). Üçte birini o okur,
    üçte birinde 'emin değilim' der (satır OCR'a gider), kalanında hata verir (satır yine OCR'a gitmelidir).
    pitch2, degis (5.0): 'degis' numaralı kareden itibaren kutu 'pitch2' aralığıyla (yazı da o ölçüde büyük / küçük) baştan
    çizilir: oyunda yazı boyutu ya da arayüz ölçeği oturum sürerken değiştirilmiştir. Beklenen: okuyucu vazgeçmeden yeni
    aralığa geçer, hiçbir satır iki kez okunmaz; yalnızca geçiş anında (kilitlenene kadar) gelen satırlar okunmayabilir."""
    rnd = random.Random(seed)
    # oyundaki gibi: büyük harf yüksekliği satır aralığının ~2/3'ü; alt uzantılı satır altındakine neredeyse değer
    olcu = {}
    for pp in (pitch, pitch2):
        if pp:
            sc = round(cap_ratio * pp) / float(cv2.getTextSize("A", cv2.FONT_HERSHEY_SIMPLEX, 1.0, 1)[0][1])
            olcu[pp] = (sc, cv2.getTextSize("A", cv2.FONT_HERSHEY_SIMPLEX, sc, 1)[0][1])
    scale, cap = olcu[pitch]
    ilk_pitch = pitch
    nrng = np.random.RandomState(seed)
    noise = (nrng.rand(H // 4 + 1, W // 4 + 1, 1) * 230).astype(np.uint8).repeat(4, axis=0).repeat(4, axis=1)[:H, :W].repeat(3, axis=2)
    r = detectors.LineReader(crop_right=38)
    # Metin önbelleği kapalı: aynı yazılı (mavi olmayan) satırlar gerçekte aynı metni verir; burada ise her satırın
    # kimliği ayrı olduğundan önbellek başka satırın kimliğini döndürür (sınamanın kurgusu, okuyucunun hatası değil).
    r._cached = lambda sig: None
    tpl = {"n": 0, "hata": 0, "ocr": 0}
    if sablon:
        def pre(raw, blue):
            t = decode(raw) if blue else ""
            if not t:
                return None
            k = int(t[2:]) % 3
            if k == 1:
                return None
            if k == 2:
                tpl["hata"] += 1
                raise ValueError("şablon okuyucu hata verdi")
            tpl["n"] += 1
            return t

        def okundu(raw, text, blue):
            tpl["ocr"] += 1

        r.pre_text, r.on_text = pre, okundu
    lines, nid, blue_ids, born, shared = [], 0, {4003: "x"}, {}, {}
    WARM = 12                                                 # ilk kareler: aralık öğrenilir, görünenler okunmuş sayılır
    cyc = [0]

    def add(fr):
        nonlocal nid
        if cycle and fr >= WARM + 8 and rnd.random() < 0.8:  # hep aynı üç satır (kimlikleri ortak)
            lid, t, c = CYCLE[cyc[0] % 3]
            cyc[0] += 1
            lines.append((lid, t, c))
            shared[lid] = shared.get(lid, 0) + 1
            return
        nid += 1
        if rnd.random() < mix:                               # mavi (coin/drop) satır
            t = rnd.choice(DROPS)
            t = t % rnd.randint(500, 1500) if "%d" in t else t
            lines.append((nid, t, BLUE))
            blue_ids[nid] = t
        else:
            t, c = rnd.choice(SHORT)
            lines.append((nid, t, c))
            if c == SP:
                blue_ids[nid] = t                             # 'SP Recovered' de mavidir (okunur, sayılmaz)
        born[nid] = fr

    for _ in range(30):
        add(-1)
    got = []
    for fr in range(frames):
        if degis is not None and fr == degis:
            pitch = pitch2
            scale, cap = olcu[pitch]
        for _ in range((1 if fr % seyrek == 0 else 0) if seyrek else rnd.choice([0, 0, 1, 1, 2, max_step])):
            add(fr)
        cov = next(((y0, y1) for a, b, y0, y1 in covers if a <= fr <= b), None)
        for blue, text in r.read(render(lines, pitch, scale, cap, first_top, H, anchor, cov, noise), lambda b: True):
            got.append((fr, text, blue))
    for _ in range(14):                                       # akış durdu: son (yarım görünen) satır da sonunda okunmalı
        for blue, text in r.read(render(lines, pitch, scale, cap, first_top, H, anchor, None, noise), lambda b: True):
            got.append((frames, text, blue))
    ids = [int(t[2:]) for _f, t, _b in got if t.startswith("ID")]
    junk = [t for _f, t, _b in got if not t.startswith("ID")]
    expect = {i for i in born if born[i] >= WARM}                # tekil satırlar: her biri tam bir kez
    if degis is not None:                                     # geçiş anı: yeni aralığa kilitlenene kadar gelenler sayılmaz
        expect = {i for i in expect if not degis - 1 <= born[i] <= degis + 8}
    cnt = {}
    for i in ids:
        cnt[i] = cnt.get(i, 0) + 1
    dup = sorted(i for i, c in cnt.items() if c > 1 and i not in shared)
    miss = sorted(i for i in expect if i not in cnt)
    wrong = sorted(set(int(t[2:]) for _f, t, b in got if t.startswith("ID") and b != (int(t[2:]) in blue_ids)))   # renk yanlış
    cyc_err = sum(abs(cnt.get(i, 0) - n) for i, n in shared.items())                                               # ortak kimlikli satırlar: adet tutmalı
    st = r.stats
    if anchor == "ust":                                       # akış durunca son satır yarım kalır: en sonda olduğu gibi okunur
        miss = [i for i in miss if i != lines[-1][0]]
        junk = junk[1:]
        if lines[-1][0] in shared:
            cyc_err = max(0, cyc_err - 1)
    if covers:                                                # örtülü karelerde pencerenin dokusu 'satır' diye okunabilir: sayılmaz
        junk = []
        wrong = [i for i in wrong if i in born]
        # örtülüyken görünen bölüm yalnızca dönen satırlardan oluşuyorsa kayma belirsizdir (en az kayma varsayılır):
        # dönen satırların sayımı bir miktar eksik kalabilir; tekil satırlar (coin, drop) yine eksiksiz okunmalıdır
        if cyc_err <= 0.05 * sum(shared.values()):
            cyc_err = 0
    ok = not dup and not miss and not wrong and not junk and not cyc_err
    if degis is not None:
        ok = ok and st["giveup"] == 0 and st["align_fail"] == 0 and st.get("regrid") == 1 and abs(st["pitch"] - pitch2) < 0.3
        name += " [%g -> %g px, yeniden kilit %s, vazgeçme %d]" % (ilk_pitch, pitch2, st.get("regrid"), st["giveup"])
    if sablon:                                                # şablonla okunan satır OCR'a gitmez, öğretmene de verilmez
        ok = ok and tpl["n"] >= 5 and tpl["hata"] >= 3 and st["tpl"] == tpl["n"] and st["ocr"] == tpl["ocr"]
        name += " [şablon %d, OCR %d]" % (st["tpl"], st["ocr"])
    print("%-36s %5.2f px (ölçülen %5.2f) | tekil %3d%s | çift %d · kaçan %d · yanlış %d · okunamayan %d%s | hizalanamayan %d geç %d veto %d atlanan %d  %s" % (
        name, pitch, st["pitch"], len(expect), (" + döngü %d" % sum(shared.values())) if shared else "", len(dup), len(miss), len(wrong), len(junk),
        (" · döngü farkı %d" % cyc_err) if shared else "", st["align_fail"], st["late"], st["veto"], st["skipped"], "TAMAM" if ok else "HATA"))
    return ok


res = [
    run("kısa satır ağırlıklı, 16 px", 16, 0.25),
    run("kısa satır ağırlıklı, 16 px (2)", 16, 0.25, seed=7, max_step=4),
    run("drop ağırlıklı, 16 px", 16, 0.75, seed=3),
    run("yalnızca drop (hep bitişik), 16 px", 16, 1.0, seed=5),
    run("sık yazı (satırlar değiyor), 16 px", 16, 0.4, seed=23, cap_ratio=0.75),
    run("karışık, 15 px", 15, 0.4, seed=11),
    run("karışık, 20 px", 20, 0.4, seed=13),
    run("karışık, 16 px, üstte kesik satır", 16, 0.4, seed=17, first_top=-6),
    run("karışık, 18,5 px (kesirli aralık)", 18.5, 0.4, seed=19),
    # 4.14: oyunun bazı kutu boyutlarında en yeni satır altta yarım görünür (alt uzantılar kesik)
    run("en yeni satır altta yarım, 16 px", 16, 0.4, seed=29, first_top=2, H=332, anchor="ust"),
    run("en yeni satır altta yarım (2), 16 px", 16, 0.7, seed=31, first_top=2, H=330, anchor="ust", max_step=4),
    # 4.14: hep aynı üç satırın döndüğü kutu (kayma miktarı belirsizleşir)
    run("döngü (aynı 3 satır), 16 px", 16, 0.5, seed=37, cycle=True),
    run("döngü + son satır yarım, 16 px", 16, 0.5, seed=41, cycle=True, first_top=2, H=332, anchor="ust"),
    # 4.14: kutunun üst yarısı bir süre başka pencereyle örtülür (beceri penceresi, ipucu kutusu)
    run("üstü örtülen kutu, 16 px", 16, 0.4, seed=43, covers=[(60, 75, 0, 120), (150, 170, 0, 150)]),
    run("üstü örtülen kutu + döngü, 16 px", 16, 0.5, seed=47, cycle=True, covers=[(60, 75, 0, 120), (150, 170, 0, 150)]),
    # 4.19.2: satırlar SEYREK gelirken (aralarında 3 sn) en yeni satır altta kesik. 4.19.1'e kadar kesik satır 2 sn sonra
    # 'olduğu gibi' okunuyor, yanlış okunup kayboluyordu (gerçek oturumda coin ve drop satırlarının yarısı).
    run("seyrek akış, son satırın yazısı kesik, 16 px", 16, 0.6, frames=520, seed=53, first_top=2, H=330, anchor="ust", seyrek=12),
    run("seyrek akış, son satır yarım (2), 16 px", 16, 0.6, frames=520, seed=59, first_top=2, H=333, anchor="ust", seyrek=12),
    run("seyrek akış, yalnızca dibi eksik, 16 px", 16, 0.6, frames=520, seed=61, first_top=2, H=335, anchor="ust", seyrek=12),
    run("seyrek akış, son satır kesik, 18 px", 18, 0.6, frames=520, seed=67, first_top=2, H=300, anchor="ust", seyrek=12),
    # 4.20: mavi satırlar önce şablon okuyucuya sorulur; her satır yine TAM BİR KEZ okunmalı
    run("şablon önce (pre_text), 16 px", 16, 0.6, seed=71, sablon=True),
    run("şablon önce, son satır yarım, 16 px", 16, 0.6, seed=73, first_top=2, H=332, anchor="ust", sablon=True),
    run("şablon önce, seyrek akış kesik satır", 16, 0.6, frames=520, seed=79, first_top=2, H=330, anchor="ust", seyrek=12, sablon=True),
    # 5.0: oyunda yazı boyutu oturum sürerken değiştirilir (gerçek oturum, 03.12.2026: 16 -> 18 px; 12 hizasız kare, 3 vazgeçme,
    # bir coin satırı iki kez sayıldı). Okuyucu art arda üç karede yeni aralığı görünce ona geçer.
    run("yazı boyutu değişir", 16, 0.4, frames=300, seed=83, pitch2=18, degis=140),
    run("yazı boyutu değişir (küçülür)", 18, 0.5, frames=300, seed=89, pitch2=15, degis=120),
    run("yazı boyutu değişir, drop ağırlıklı", 16, 0.75, frames=300, seed=97, pitch2=20, degis=150, max_step=2),
]
print("okuyucu sınamaları:", "TAMAM" if all(res) else "HATA")
sys.exit(0 if all(res) else 1)
