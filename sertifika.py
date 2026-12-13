# -*- coding: utf-8 -*-
"""KO Takip — https bağlantılarında sunucu sertifikasının doğrulanması (5.2.1).

Sorun (12.12.2026, bir arkadaşın bilgisayarı)
  "Güncelleme başarısız: indirilemedi: sunucuya ulaşılamadı ([SSL: CERTIFICATE_VERIFY_FAILED] certificate verify
  failed: unable to get local issuer certificate)".
  Python, sunucunun sertifikasını yalnızca Windows sertifika deposunda O AN BULUNAN kök sertifikalarla doğrular. Windows
  ise kökleri gerektikçe indirir; bunu yalnızca Windows'un kendi bağlantı altyapısını kullanan programlar tetikler
  (Python tetiklemez, tarayıcılar da kendi listelerini kullanır). github.com'un sertifika zinciri 'USERTrust ECC
  Certification Authority' köküne dayanır: o kök depoda yoksa sürüm denetimi (raw.githubusercontent.com, kökü ISRG
  Root X1) çalışır ama exe'nin indirilmesi (github.com) doğrulanamaz. Aynı şey Telegram ve pazar fiyatı için de geçerlidir.

Çözüm
  Güvenilen kökler = Windows deposu + uygulamayla gelen kök sertifika listesi (certifi: Mozilla'nın, tarayıcıların da
  kullandığı liste). Doğrulama GEVŞETİLMEZ: sertifika ve sunucu adı denetimi açıktır; yalnızca güvenilen köklerin kümesi
  tamamlanır. Windows deposundaki kökler (ör. şirket ağının ya da antivirüsün kendi kökü) geçerli kalır.
  certifi yoksa ya da okunamazsa eskisi gibi yalnızca Windows deposu kullanılır (hiçbir şey bozulmaz).

Kullanım: ağ çağrısı yapan her modül urllib.request.urlopen yerine sertifika.urlopen kullanır (testler/test_sertifika.py
bunu denetler)."""
import ssl, threading, urllib.request

_lock = threading.Lock()
_ctx = None
_built = False
# depo: Windows deposundan yüklenen kök sayısı · paket: uygulamayla gelen listeden EKLENEN (depoda olmayan) kök sayısı
_info = {"depo": 0, "paket": 0, "not": "henüz kurulmadı"}


def _build():
    """Doğrulama bağlamını kurar. Dönüş: SSLContext ya da None (None = Python'un varsayılanı kullanılır)."""
    try:
        ctx = ssl.create_default_context()               # sertifika + sunucu adı denetimi açık; Windows deposu yüklü
        # urllib, bağlam verilmediğinde kendi kurduğuna şu ikisini de ekler (http.client._create_https_context); bağlamı biz
        # verdiğimiz için aynısını yaparız: 5.2'deki bağlantıdan TEK fark güvenilen köklerin kümesi olsun.
        ctx.set_alpn_protocols(["http/1.1"])
        if ctx.post_handshake_auth is not None:
            ctx.post_handshake_auth = True
    except Exception as e:
        _info.update(depo=0, paket=0)
        _info["not"] = "varsayılan bağlam kurulamadı: %s" % (str(e) or e.__class__.__name__)
        return None
    depo = int(ctx.cert_store_stats().get("x509_ca", 0))
    _info.update(depo=depo, paket=0)
    try:
        import certifi
        ctx.load_verify_locations(cafile=certifi.where())
        _info["paket"] = max(0, int(ctx.cert_store_stats().get("x509_ca", 0)) - depo)
        _info["not"] = ""
    except Exception as e:                               # paket yok / dosya okunamadı: yalnızca Windows deposu
        _info["not"] = "kök sertifika listesi yüklenemedi: %s" % (str(e) or e.__class__.__name__)
    return ctx


def context():
    """https bağlantılarının doğrulama bağlamı (bir kez kurulur, iş parçacıkları ortak kullanır)."""
    global _ctx, _built
    with _lock:
        if not _built:
            _ctx = _build()
            _built = True
        return _ctx


def reset():
    """Bağlamı unutturur; bir sonraki çağrıda yeniden kurulur (testler için)."""
    global _ctx, _built
    with _lock:
        _ctx, _built = None, False
        _info.update(depo=0, paket=0)
        _info["not"] = "henüz kurulmadı"


def info():
    """Tanı bilgisi (durum.json ve /api/state): {"depo": N, "paket": M, "not": metin}."""
    return dict(_info)


def urlopen(rq, timeout=20):
    """urllib.request.urlopen'ın yerine: aynı çağrı, doğrulama bağlamı yukarıdaki (http ve file adreslerinde etkisizdir)."""
    return urllib.request.urlopen(rq, timeout=timeout, context=context())


def is_cert_error(e):
    """Hata 'sunucunun sertifikası doğrulanamadı' mı? (urllib bunu URLError'ın içinde verir.)"""
    return isinstance(e, ssl.SSLCertVerificationError) or isinstance(getattr(e, "reason", None), ssl.SSLCertVerificationError)


def explain(e):
    """Sertifika hatasının kullanıcıya gösterilecek açıklaması (is_cert_error doğruysa)."""
    r = e if isinstance(e, ssl.SSLCertVerificationError) else getattr(e, "reason", e)
    why = str(getattr(r, "verify_message", "") or r)
    return ("güvenli bağlantı kurulamadı: sunucunun sertifikası doğrulanamadı (%s). Antivirüsün 'HTTPS / SSL taraması' ya da "
            "ağdaki bir güvenlik aygıtı araya giriyor olabilir" % why)
