# -*- coding: utf-8 -*-
"""KO Takip — dosyaları elektrik kesintisine dayanıklı yazma ve okuma (4.19.1).

Sorun (01.12.2026, gerçek olay): gece elektrik kesildi, bilgisayar kapandı. Kapanmadan saniyeler önce yazılan oturum
kaydı (oturum_devam.dat) ve durum.json DOĞRU BOYUTTA ama TAMAMI SIFIR olarak kaldı; 21 saatlik oturum uygulamadan
kayboldu (uygulamanın beş dakikada bir yazdığı rapor metninden elle geri kuruldu).
Neden: dosyalar "geçici dosyaya yaz, sonra adını değiştir" yöntemiyle yazılıyordu ama içerik diske ZORLANMIYORDU.
Windows ad değişikliğini hemen, içeriği ise birkaç saniye sonra diske işler: arada elektrik giderse yeni ad, içi henüz
yazılmamış bloklara işaret eder. Uygulama çöktüğünde (Windows ayakta) bu olmaz; yalnızca bilgisayarın kendisi kapanınca.

Çözüm
  write(yol, içerik)             içerik önce '<yol>.tmp' dosyasına yazılır ve DİSKE ZORLANIR (fsync), sonra adı
                                 değiştirilir: elektrik hangi anda giderse gitsin dosya ya eski ya yeni hâliyle TAMDIR.
  write(yol, içerik, keep=True)  ayrıca yerini aldığı sürüm '<yol>.onceki' adıyla saklanır. Bu yeni bir kopya değil,
                                 eski dosyanın ikinci adıdır: içeriği çoktan diskte durur. Asıl dosya yine de
                                 okunamazsa (disk hatası, elle bozulmuş JSON) uygulama bir önceki sürümle açılır.
  load(yol, ayrıştır)            asıl dosya VAR ama ayrıştırılamıyorsa '<yol>.bozuk' adıyla kenara alınır (üstüne
                                 yazılıp kaybolmasın), '<yol>.onceki' denenir; işe yararsa asıl dosya ondan onarılır.
                                 Asıl dosya YOKSA yedeğe bakılmaz: ilk açılıştır ya da kullanıcı sıfırlamak için silmiştir.
  remove(yol)                    dosyayı yedeğiyle birlikte siler (vazgeçilen oturum kaydı geri gelmesin).

İki kural veriyi korur:
  * '.onceki' adını yalnızca SAĞLAM olduğu bilinen dosya alır (bu çalışmada yazılmış ya da sorunsuz okunmuş): bozuk bir
    dosya yedeğin yerine geçemez.
  * Sağlam olduğu BİLİNMEYEN bir dosyanın üzerine yazılacaksa (açılışta okunamamıştı: o an başka bir program tutuyordu)
    eski içeriği '.bozuk' adıyla saklanır: okunamayan ayar dosyası varsayılanlarla sessizce ezilmez.

Kullananlar: ayarlar (ko_takip.json), eşya listesi, geçmiş, oturum kaydı -> keep=True; rakam şablonları ve beş dakikalık
rapor kaydı -> yalnızca zorlanmış yazım. durum.json birkaç saniyede bir yeniden yazılan bir aynadır: zorlanmaz."""
import os, time, shutil, threading

PREV = ".onceki"
BAD = ".bozuk"
NOTES = []                      # kullanıcıya bildirilecekler: (dosya adı, "onceki" | None, '.bozuk' kopyası alındı mı)
_good = set()                   # sağlam olduğu bilinen dosyalar
_lock = threading.RLock()


def _key(path):
    return os.path.normcase(os.path.abspath(path))


def _rm(path):
    try:
        os.remove(path)
    except OSError:
        pass


def _sync(f):
    """Dosyanın içeriğini diske zorlar. Desteklemeyen sürücülerde (bazı ağ / sanal sürücüler) sessizce geçilir."""
    f.flush()
    try:
        os.fsync(f.fileno())
    except OSError:
        pass


def _put(path, data):
    """İçeriği '<yol>.tmp' dosyasına yazar ve diske zorlar; dönen: geçici dosyanın yolu. Metin (str) eskisi gibi
    UTF-8 ve Windows satır sonlarıyla yazılır (ayar dosyası Not Defteri'nde açılıp düzenlenebiliyor)."""
    tmp = path + ".tmp"
    if isinstance(data, str):
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(data)
            _sync(f)
    else:
        with open(tmp, "wb") as f:
            f.write(data)
            _sync(f)
    return tmp


def _read(path, binary):
    if binary:
        with open(path, "rb") as f:
            return f.read()
    with open(path, encoding="utf-8-sig") as f:      # (Not Defteri'nin eklediği BOM ayrıştırmayı bozmasın)
        return f.read()


def _second_name(path, other):
    """Şimdiki dosyaya geçici bir ikinci ad verir (other); dönen: o ad ya da None. İkinci ad (hard link) kopyalama
    gerektirmez; dosya sistemi desteklemiyorsa (FAT / exFAT, bazı ağ sürücüleri) dosya kopyalanıp diske zorlanır."""
    try:
        _rm(other)
        try:
            os.link(path, other)
        except (OSError, NotImplementedError, AttributeError):
            shutil.copyfile(path, other)
            with open(other, "rb+") as f:
                _sync(f)
        return other
    except OSError:
        _rm(other)
        return None


def write(path, data, keep=False):
    """Dosyayı dayanıklı yazar (bkz. modülün başı). data: str (UTF-8 metin) ya da bytes. Yazılamazsa OSError."""
    with _lock:
        tmp = _put(path, data)
        k = _key(path)
        old, dst = None, None                        # yerini alacağı dosyanın saklanacağı geçici ad -> kalıcı ad
        if keep and os.path.exists(path):
            dst = path + (PREV if k in _good else BAD)
            old = _second_name(path, dst + ".tmp")
        try:
            os.replace(tmp, path)
        except OSError:
            if old:
                _rm(old)                             # yeni sürüm yerine geçemedi: eski yedek olduğu gibi kalsın
            raise
        _good.add(k)
        if old:
            try:
                os.replace(old, dst)
            except OSError:
                _rm(old)


def _read_retry(path, binary):
    """(içerik, durum): "tamam" · "yok" (dosya yok) · "bozuk" (metin çözülemedi) · "kilitli" (açılamadı / okunamadı).
    Açılamayan dosya kısa aralıklarla yeniden denenir: virüs tarayıcı ya da yedekleme aracı o an tutuyor olabilir."""
    for _ in range(5):
        try:
            return _read(path, binary), "tamam"
        except FileNotFoundError:
            return None, "yok"
        except ValueError:                           # UnicodeDecodeError
            return None, "bozuk"
        except OSError:
            time.sleep(0.1)
    return None, "kilitli"


def load(path, parse, binary=False):
    """Dosyayı okur ve parse(içerik) ile ayrıştırır (parse, içerik geçersizse hata fırlatmalıdır).
    Dönüş: (değer, kaynak) — kaynak "asil" | "onceki"; okunacak bir şey yoksa (None, None)."""
    with _lock:
        k = _key(path)
        raw, state = _read_retry(path, binary)
        if state == "yok":
            return None, None
        if state == "tamam":
            try:
                val = parse(raw)
            except Exception:
                state = "bozuk"
            else:
                _good.add(k)
                return val, "asil"
        _good.discard(k)
        bad = False
        if state == "bozuk":
            try:
                os.replace(path, path + BAD)         # bozuk dosya kenara: üstüne yazılıp kaybolmasın
                bad = True
            except OSError:
                pass
        name = os.path.basename(path)
        try:
            praw = _read(path + PREV, binary)
            val = parse(praw)
        except Exception:
            NOTES.append((name, None, bad))
            return None, None
        if bad:                                      # asıl dosya yedekten onarılır (yedek yerinde kalır)
            try:
                os.replace(_put(path, praw), path)
                _good.add(k)
            except OSError:
                pass
        NOTES.append((name, "onceki", bad))
        return val, "onceki"


def remove(path):
    """Dosyayı, yedeğini ve geçici kopyalarını siler ('.bozuk' kalır: incelemek içindir)."""
    with _lock:
        _good.discard(_key(path))
        for p in (path, path + ".tmp", path + PREV, path + PREV + ".tmp", path + BAD + ".tmp"):
            _rm(p)


def take_notes():
    """Birikmiş bildirimleri verir ve boşaltır: [(dosya adı, "onceki" | None, '.bozuk' kopyası alındı mı)]."""
    with _lock:
        out = list(NOTES)
        del NOTES[:]
        return out
