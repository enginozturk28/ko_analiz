# -*- coding: utf-8 -*-
"""https doğrulaması: Windows deposu + uygulamayla gelen kök sertifika listesi (5.2.1, sertifika.py).

Neden var: bir arkadaşın bilgisayarında güncelleme "CERTIFICATE_VERIFY_FAILED ... unable to get local issuer certificate"
diye indirilemedi; Windows sertifika deposunda github.com'un kökü ('USERTrust ECC Certification Authority') yoktu.
Ağ kullanmaz. --canli verilirse o bilgisayar taklit edilir (kök depodan okunurken atlanır) ve GitHub'daki gerçek
yayına salt okunur bakılır: sürüm bilgisi + exe'nin ilk baytları (hiçbir şey kaydedilmez)."""
import os, re, ssl, sys, glob, tempfile, threading, urllib.error, urllib.request
sys.dont_write_bytecode = True
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import sertifika, updater, ocrpaket

fails = []
GH = "https://github.com/enginozturk28/ko_analiz"
GERCEK_DEPO = ssl.SSLContext._load_windows_store_certs
GERCEK_URLOPEN = urllib.request.urlopen


def check(name, ok, extra=""):
    print(("  TAMAM  " if ok else "  HATA   ") + name + (" · " + str(extra)[:260] if extra != "" else ""))
    if not ok:
        fails.append(name)


def kokler(ctx):
    """Bağlamdaki kök / ara sertifikaların adları."""
    out = set()
    for c in ctx.get_ca_certs():
        d = {k: v for rdn in c.get("subject", ()) for k, v in rdn}
        out.add(d.get("commonName") or d.get("organizationalUnitName") or d.get("organizationName") or "?")
    return out


def depo_taklidi(eksik=None):
    """Windows deposu yerine geçer. eksik=None: depo BOŞ · eksik=(baytlar...): bu adları taşıyan kökler atlanır."""
    def yukle(self, storename, purpose):
        if eksik is None:
            return
        for cert, encoding, trust in ssl.enum_certificates(storename):
            if encoding == "x509_asn" and (trust is True or purpose.oid in trust) and not any(k in cert for k in eksik):
                try:
                    self.load_verify_locations(cadata=cert)
                except ssl.SSLError:
                    pass
    ssl.SSLContext._load_windows_store_certs = yukle
    sertifika.reset()


def paketsiz(on):
    """on=True: certifi yokmuş gibi (import hata verir) · False: geri al."""
    if on:
        paketsiz.eski = sys.modules.get("certifi")
        sys.modules["certifi"] = None
    else:
        if getattr(paketsiz, "eski", None) is not None:
            sys.modules["certifi"] = paketsiz.eski
        else:
            sys.modules.pop("certifi", None)
    sertifika.reset()


def sertifika_hatasi():
    e = ssl.SSLCertVerificationError(1, "[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed: unable to get local "
                                        "issuer certificate (_ssl.c:1081)")
    e.verify_message = "unable to get local issuer certificate"
    return urllib.error.URLError(e)


try:
    print("1) doğrulama gevşetilmedi; kökler = Windows deposu + paket")
    sertifika.reset()
    check("kurulmadan önce tanı bilgisi 'henüz kurulmadı'", sertifika.info() == {"depo": 0, "paket": 0, "not": "henüz kurulmadı"}, sertifika.info())
    ctx = sertifika.context()
    varsayilan = ssl.create_default_context()
    check("sertifika denetimi zorunlu, sunucu adı denetimi açık", ctx is not None and ctx.verify_mode == ssl.CERT_REQUIRED and ctx.check_hostname is True)
    check("doğrulama bayrakları Python'un varsayılanıyla aynı", ctx.verify_flags == varsayilan.verify_flags, ctx.verify_flags)
    check("en düşük TLS sürümü Python'un varsayılanıyla aynı", ctx.minimum_version == varsayilan.minimum_version, ctx.minimum_version)

    def ilk_ileti(c):
        """Bağlamın sunucuya göndereceği ilk el sıkışma iletisi (ağ yok: bellekte üretilir)."""
        gelen, giden = ssl.MemoryBIO(), ssl.MemoryBIO()
        o = c.wrap_bio(gelen, giden, server_hostname="ornek.invalid")
        try:
            o.do_handshake()
        except ssl.SSLWantReadError:
            pass
        return giden.read()
    import http.client
    urllib_baglami = http.client._create_https_context(11) if hasattr(http.client, "_create_https_context") else None
    check("el sıkışma urllib'in kendi kurduğu bağlamla aynı uzantıları taşır (ALPN http/1.1, el sıkışma sonrası kimlik)",
          b"\x08http/1.1" in ilk_ileti(ctx) and ctx.post_handshake_auth is True
          and (urllib_baglami is None or (len(ilk_ileti(ctx)) == len(ilk_ileti(urllib_baglami))
                                          and ctx.post_handshake_auth == urllib_baglami.post_handshake_auth)),
          "ALPN: %s · PHA: %s" % (b"\x08http/1.1" in ilk_ileti(ctx), ctx.post_handshake_auth))
    i = sertifika.info()
    # (paket = depoda OLMAYIP listeden eklenen kök sayısı: deposu çok dolu bir bilgisayarda 0 da olabilir)
    check("tanı bilgisi dolu: depodan ve paketten gelen kök sayısı", i["depo"] == varsayilan.cert_store_stats()["x509_ca"]
          and i["depo"] + i["paket"] >= 100 and i["not"] == "", i)
    check("Windows deposundaki kökler yerinde (hiçbiri çıkarılmadı)", kokler(varsayilan) <= kokler(ctx), sorted(kokler(varsayilan) - kokler(ctx))[:5])
    check("bağlam bir kez kurulur (aynı nesne)", sertifika.context() is ctx)
    sertifika.reset()
    alinan = []
    ts = [threading.Thread(target=lambda: alinan.append(sertifika.context())) for _ in range(8)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    check("8 iş parçacığı aynı anda isterse tek bağlam kurulur", len(alinan) == 8 and len({id(c) for c in alinan}) == 1)

    print("2) Windows deposu BOŞ olsa da GitHub'ın kökleri güvenilir (arkadaşın bilgisayarındaki durum)")
    depo_taklidi(None)
    paketsiz(True)
    ctx = sertifika.context()
    i = sertifika.info()
    check("karşılaştırma (5.2 davranışı): paket yokken hiç kök yok", ctx is not None and i["depo"] == 0 and i["paket"] == 0
          and "yüklenemedi" in i["not"] and not kokler(ctx), i)
    check("paket yokken de doğrulama zorunlu kalır", ctx.verify_mode == ssl.CERT_REQUIRED and ctx.check_hostname is True)
    paketsiz(False)
    ctx = sertifika.context()
    i, adlar = sertifika.info(), kokler(ctx)
    check("paketle: depo boşken en az 100 kök", i["depo"] == 0 and i["paket"] >= 100 and i["not"] == "", i)
    for ad in ("USERTrust ECC Certification Authority", "ISRG Root X1", "USERTrust RSA Certification Authority", "DigiCert Global Root G2"):
        check("paketle güvenilen kök: %s" % ad, ad in adlar)
    check("paketle de doğrulama zorunlu", ctx.verify_mode == ssl.CERT_REQUIRED and ctx.check_hostname is True)

    print("3) çağrılar")
    ssl.SSLContext._load_windows_store_certs = GERCEK_DEPO
    sertifika.reset()
    gorulen = {}

    def sahte(rq, timeout=None, context=None, **kw):
        gorulen.update(rq=rq, timeout=timeout, context=context, kw=kw)
        return "yanit"
    urllib.request.urlopen = sahte
    try:
        r = sertifika.urlopen("https://ornek.invalid/x", 7)
    finally:
        urllib.request.urlopen = GERCEK_URLOPEN
    check("sertifika.urlopen: bağlam ve zaman aşımı urllib'e geçer", r == "yanit" and gorulen["context"] is sertifika.context()
          and gorulen["timeout"] == 7 and not gorulen["kw"], gorulen)
    with tempfile.TemporaryDirectory() as td:
        p = os.path.join(td, "dosya.txt")
        with open(p, "wb") as f:
            f.write(b"merhaba")
        with sertifika.urlopen("file:///" + p.replace(os.sep, "/"), 5) as r:
            check("https olmayan adres (file) eskisi gibi açılır", r.read() == b"merhaba")
    with sertifika.urlopen("data:text/plain,selam", 5) as r:
        check("https olmayan adres (data) eskisi gibi açılır", r.read() == b"selam")
    izinli = {"sertifika.py", "ko_baslat.py", "yayinla.py"}      # ko_baslat: yalnızca kendi yerel sunucusu (http://127.0.0.1)
    cikan = []
    for path in sorted(glob.glob(os.path.join(ROOT, "*.py"))):
        if os.path.basename(path) in izinli:
            continue
        with open(path, encoding="utf-8") as f:
            src = f.read()
        if re.search(r"urllib\.request\.urlopen\(|\burlopen\(", src.replace("sertifika.urlopen(", "")):
            cikan.append(os.path.basename(path))
    check("uygulamada doğrudan urlopen çağıran modül yok (hepsi sertifika.urlopen)", not cikan, cikan)
    for ad in ("updater.py", "ocrpaket.py", "market.py", "ko_telegram.py"):
        with open(os.path.join(ROOT, ad), encoding="utf-8") as f:
            check("%s sertifika.urlopen kullanıyor" % ad, "sertifika.urlopen(" in f.read())

    print("4) hata metinleri")
    e = sertifika_hatasi()
    check("sertifika hatası tanınır (URLError içinde ve yalın)", sertifika.is_cert_error(e) and sertifika.is_cert_error(e.reason))
    check("başka ağ hatası sertifika hatası sayılmaz", not sertifika.is_cert_error(urllib.error.URLError("timed out"))
          and not sertifika.is_cert_error(OSError("x")) and not sertifika.is_cert_error(ssl.SSLError("el sıkışma")))
    m = updater._friendly(e)
    check("güncelleyici: sertifika hatası anlaşılır yazılır", "sertifikası doğrulanamadı" in m and "unable to get local issuer certificate" in m
          and "Antivirüs" in m and "_ssl.c" not in m, m)
    check("OCR paketi: sertifika hatası anlaşılır yazılır", "sertifikası doğrulanamadı" in ocrpaket._friendly(e), ocrpaket._friendly(e))
    check("başka ağ hatasının metni değişmedi", updater._friendly(urllib.error.URLError("timed out")) == "sunucuya ulaşılamadı (timed out)"
          and ocrpaket._friendly(urllib.error.URLError("timed out")) == "sunucuya ulaşılamadı (timed out)")
    check("404 metni değişmedi", "404" in updater._friendly(urllib.error.HTTPError("u", 404, "x", {}, None)))
    import market, ko_telegram

    def al_sertifika(url, key, timeout=25):
        raise sertifika_hatasi()

    def al_zaman(url, key, timeout=25):
        raise urllib.error.URLError("timed out")
    gercek_get = market._get
    try:
        market._get = al_sertifika
        r = market.ask_base({"market_api_key": "x", "market_url": "https://ornek.invalid"}, "Deneme")
        check("pazar fiyatı: sertifika hatasında neden kesilmeden yazılır", r.get("net") is True
              and "unable to get local issuer certificate" in r.get("error", "") and "Antivirüs" in r.get("error", ""), r)
        market._get = al_zaman
        r = market.ask_base({"market_api_key": "x", "market_url": "https://ornek.invalid"}, "Deneme")
        check("pazar fiyatı: başka ağ hatasının metni değişmedi", r.get("error") == "servise ulaşılamadı (timed out)", r)
    finally:
        market._get = gercek_get
    m = ko_telegram.err_text(e)
    check("Telegram: sertifika hatası anlaşılır yazılır", "sertifikası doğrulanamadı" in m and "Antivirüs" in m and "_ssl.c" not in m, m)
    check("Telegram: başka hatanın metni değişmedi (200 karakterde kesilir)", ko_telegram.err_text(RuntimeError("x" * 300)) == "x" * 200
          and ko_telegram.err_text(urllib.error.URLError("timed out")) == "<urlopen error timed out>")
    bilgi = {"base": GH, "branch": "main", "release": "v9.9", "exe": "KO_Takip.exe", "size": 10, "sha256": "0" * 64}
    gercek_open = updater._open
    try:
        with tempfile.TemporaryDirectory() as td:
            def ac_sertifika(url, timeout=20):
                raise sertifika_hatasi()
            updater._open = ac_sertifika
            try:
                updater.download(bilgi, td)
                m = "(hata vermedi)"
            except updater.UpdateError as ex:
                m = str(ex)
            check("indirme sertifika yüzünden olmazsa elle indirme yolu söylenir", m.startswith("indirilemedi: ") and GH + "/releases/latest" in m
                  and "KO_Takip.exe" in m and not os.listdir(td), m)
            try:
                updater.download(dict(bilgi, base="https://git.ornek.com/kisi/depo", release=""), td)
                m = "(hata vermedi)"
            except updater.UpdateError as ex:
                m = str(ex)
            check("GitHub dışındaki depoda elle indirme adresi uydurulmaz", "releases/latest" not in m and "sertifikası doğrulanamadı" in m, m)

            def ac_zaman(url, timeout=20):
                raise urllib.error.URLError("timed out")
            updater._open = ac_zaman
            try:
                updater.download(bilgi, td)
                m = "(hata vermedi)"
            except updater.UpdateError as ex:
                m = str(ex)
            check("başka ağ hatasında metin eskisi gibi", m == "indirilemedi: sunucuya ulaşılamadı (timed out)", m)
    finally:
        updater._open = gercek_open

    print("5) paketleme ve tanı")
    with open(os.path.join(ROOT, "requirements.txt"), encoding="utf-8") as f:
        check("requirements.txt: certifi", "certifi" in f.read().split())
    with open(os.path.join(ROOT, "KO_Takip.spec"), encoding="utf-8") as f:
        spec = f.read()
    check("KO_Takip.spec: sertifika ve certifi exe'ye girer", '"sertifika"' in spec and '"certifi"' in spec)
    with open(os.path.join(ROOT, "Kur_ve_Baslat.bat"), "rb") as f:
        yoklama = [l for l in f.read().splitlines() if b"import numpy" in l]
    check("Kur_ve_Baslat.bat: paket yoklaması certifi'yi de arar (kaynaktan çalıştıranlarda kurulsun)",
          len(yoklama) == 1 and b"certifi" in yoklama[0], yoklama)
    import certifi
    check("kök sertifika listesi yerinde ve okunuyor", os.path.getsize(certifi.where()) > 100 * 1024, certifi.where())
    with open(os.path.join(ROOT, "engine.py"), encoding="utf-8") as f:
        eng = f.read()
    with open(os.path.join(ROOT, "tracker.py"), encoding="utf-8") as f:
        trk = f.read()
    check("tanı bilgisi durumda ve durum.json'da", '"ca": sertifika.info()' in eng and '"kok_sertifika": sertifika.info()' in trk)

    if "--canli" in sys.argv:
        print("6) canlı: deposunda github.com'un kökü olmayan bilgisayar taklidi (salt okunur)")
        EKSIK = (b"USERTrust ECC Certification Authority", b"Sectigo Public Server Authentication Root E46")
        depo_taklidi(EKSIK)
        paketsiz(True)
        res = updater.check({}, "0")
        check("5.2 davranışı: sürüm denetimi çalışır", res.get("ok") is True, res.get("error") or res.get("version"))
        if res.get("ok"):
            try:
                with updater._open(updater.exe_urls(res)[0], 30) as r:
                    m = "(açıldı: %r)" % r.read(2)
            except Exception as ex:
                m = updater._friendly(ex)
            check("5.2 davranışı: exe indirmesi sertifika hatası verir (arkadaşın gördüğü)", "unable to get local issuer certificate" in m, m)
        paketsiz(False)
        depo_taklidi(EKSIK)
        res = updater.check({}, "0")
        check("5.2.1: sürüm denetimi çalışır", res.get("ok") is True, res.get("error") or res.get("version"))
        if res.get("ok"):
            try:
                with updater._open(updater.exe_urls(res)[0], 30) as r:
                    bas, sunucu = r.read(2), r.geturl().split("/")[2]
                check("5.2.1: exe indirmesi açılır (ilk baytlar 'MZ')", bas == b"MZ", "%s · %s" % (sunucu, sertifika.info()))
            except Exception as ex:
                check("5.2.1: exe indirmesi açılır", False, updater._friendly(ex))
finally:
    ssl.SSLContext._load_windows_store_certs = GERCEK_DEPO
    urllib.request.urlopen = GERCEK_URLOPEN
    paketsiz(False)

print("\nSONUÇ:", "TAMAM" if not fails else "HATA (%d): %s" % (len(fails), "; ".join(fails)))
sys.exit(1 if fails else 0)
