# -*- coding: utf-8 -*-
"""KO Takip — değerli eşyaların piyasa fiyatı: Pazar Fiyat API (https://test.theai.com.tr/docs).

İstek (GET):  <market_url>/api/v1/market?item=<eşyanın TEMEL adı>&server=<CARNAC | CARNAC4 ...>&side=sell
              &match=contains&limit=1000&wait=false                              başlık: X-API-Key: <anahtar>
Yanıt (JSON): {"cache":   {"status": "HIT" | "MISS" | "STALE", "refreshing", "retry_after_seconds", "refresh_error"},
               "summary": {"total", "total_quantity", "returned", "best_price", "price_updated_at"},
               "items":   [{"item_name", "item_price", "quantity", "user_name", "server_name", ...}]}

+ SEVİYESİ (derece eki): pazarda eşyanın adı derecesiyle yazılır ('Raptor (+1)', 'Raptor (+7)'); +0'ın adında ek yoktur
('Kekuri Ring' = +0, 'Kekuri Ring (+1)' = yükseltilmiş) ve hiç derecesi olmayan eşyalar da düz adla yazılır ('Blessed
Upgrade Scroll'). Servis aramayı temel adla yapar; 'match=contains' bir eşyanın BÜTÜN derecelerini tek yanıtta verir.
Bu yüzden her eşya için temel adla TEK istek atılır ve istenen etiketler yanıttan seçilir:
  'Raptor'       -> eşyanın varsayılan seviyesi (oyun mesajında derece yazmaz): silah / zırhta '(+1)' ilanları,
                    düz adlı ilanı olan eşyada (takılar) düz adlı = +0 ilanlar; bkz. estimate, itemdb 'bg'
  'Raptor (+7)'  -> yalnızca 'Raptor (+7)' ilanları (kullanıcının +7 diye işaretlediği drop için)
(4.16'nın ilk derlemesinde düz adla 'match=exact' soruluyordu: dereceli eşyaların hepsi 'ilan yok' dönüyordu.)

KUYRUK (bu kaynağın en önemli davranışı): servis fiyatları kendi veritabanından sunar ve saatte bir tazeler. Tazelemek
için asıl veri kaynağına dakikada en çok 5 istek gider; önbellekte olmayan / eskimiş bir eşya sorulunca istek SIRAYA
girer. Uygulamanın kendi sorgu sınırı yoktur. 'wait=false' ile sorulur: bağlantı hemen kapanır ve
  * 200 + status HIT / MISS            -> fiyat güncel, bitti
  * 200 + status STALE + refreshing    -> eldeki ESKİ fiyat döner, tazeleme arka planda sürüyor
  * 202                                -> hiç kayıt yok, tazeleme başladı
  * 200 + status STALE, refreshing yok -> tazelenemedi (cache.refresh_error); eski fiyat 'eski' diye işaretlenir
Sırada bekleyenler için 'Retry-After' başlığı / cache.retry_after_seconds kaç saniye sonra yeniden sorulacağını söyler;
o süre beklenip aynı istek yinelenir (aynı eşya için üst üste gelen istekler tek tazeleme başlatır, sırayı şişirmez).
429 gelirse yine 'Retry-After' kadar beklenir. Böylece hiçbir istek uzun süre açık kalmaz ve arayüz ilerlemeyi gösterir.
(wait=true ile bağlantı 150 sn'ye kadar açık kalırdı.)

Fiyat nasıl seçilir (estimate):
  - Yalnızca adı (ve derecesi) istenen etiketle BİREBİR aynı olan ilanlar sayılır.
  - Her satıcının en ucuz ilanı alınır; aynı satıcının 12 ilanı fiyatı 12 kez etkilemez.
  - En ucuz 5 satıcının ORTANCA fiyatı kullanılır: tek bir yanlış/kandırmaca ucuz ilan da, şaka ilanlar da sonucu
    bozmaz. 2 satıcı varsa ikisinin ortalaması, tek satıcı varsa onun fiyatı.

GB'nin TL fiyatı bu servisten gelmez (pazar ilanları coin iledir); Ayarlar > Fiyatlar'da elle girilir (core.gb_price).
4.15'e kadar kullanılan EnUcuzGB bağlantıları (pazar araması ve GB fiyatı API'si) 4.16'da kaldırıldı."""
import re, json, time, collections, urllib.request, urllib.parse, urllib.error

import sertifika

from itemdb import split_grade

DEFAULT_URL = "https://test.theai.com.tr"
TOP_SELLERS = 5
GAP = 0.15                 # iki istek arası kısa nefes (sn); sorgu sınırı yok, kuyruğu servis kendisi yönetir
MAX_WAIT = 900             # sırada bekleyen eşyalar için en çok bu kadar saniye beklenir
PAGE = 1000                # bir yanıttaki en çok ilan (servisin üst sınırı)
MAX_PAGES = 5              # bir eşyanın bütün dereceleri bu kadar sayfayı aşarsa kalanı okunmaz
ERRORS = {"E-AUTH": "API anahtarı eksik ya da geçersiz", "E-RATE": "istek sınırı aşıldı", "E-TIMEOUT": "veri kaynağı zaman aşımına uğradı",
          "E-FORMAT": "veri kaynağından beklenmeyen yanıt geldi", "E-HTTP": "veri kaynağına ulaşılamadı", "E-QUEUE": "kuyruk dolu"}


def _norm(s):
    return re.sub(r"\s+", " ", str(s or "")).strip().lower()


def base_url(cfg):
    base = str(cfg.get("market_url") or DEFAULT_URL).strip().rstrip("/")
    if not base.lower().startswith("https://"):
        raise ValueError("Piyasa adresi https:// ile başlamalı")
    return base


def query_url(cfg, name, offset=0):
    """Bir eşyanın (temel adıyla) bütün derecelerini soran adres. name dereceli verilse de temel ad sorulur."""
    q = [("item", split_grade(name)[0]), ("server", str(cfg.get("market_server") or "CARNAC").strip() or "CARNAC"),
         ("side", "sell"), ("match", "contains"), ("limit", str(PAGE))]
    if offset:
        q.append(("offset", str(int(offset))))
    return base_url(cfg) + "/api/v1/market?" + urllib.parse.urlencode(q + [("wait", "false")])


def _get(url, key, timeout=25):
    """Tek istek. Dönüş: (http kodu, başlıklar, gövde metni). HTTP hata kodları istisna DEĞİLDİR; ağ hatasında
    OSError / URLError fırlatır."""
    rq = urllib.request.Request(url, headers={"User-Agent": "pazar-fiyat-istemcisi/1.0", "Accept": "application/json",
                                              "X-API-Key": str(key or "").strip()})
    try:
        with sertifika.urlopen(rq, timeout) as r:
            return r.status, dict(r.headers), r.read(16 * 1024 * 1024).decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        try:
            body = e.read(64 * 1024).decode("utf-8", "replace")
        except Exception:
            body = ""
        return e.code, dict(e.headers or {}), body


def _price_of(rows):
    """Aynı eşyanın (aynı derecenin) ilanlarından fiyat: (fiyat | None, bilgi)."""
    per_seller, count = {}, 0
    for it in rows:
        try:
            price = int(it.get("item_price") or 0)
        except (TypeError, ValueError):
            continue
        if price <= 0:
            continue
        try:
            count += max(1, int(it.get("quantity") or 1))
        except (TypeError, ValueError):
            count += 1
        seller = str(it.get("user_name") or "?") + "@" + str(it.get("server_name") or "")
        if seller not in per_seller or price < per_seller[seller]:
            per_seller[seller] = price
    info = {"count": count, "sellers": len(per_seller)}
    if not per_seller:
        return None, info
    lows = sorted(per_seller.values())
    top = lows[:TOP_SELLERS]
    if len(top) >= 3:
        price = top[len(top) // 2] if len(top) % 2 else (top[len(top) // 2 - 1] + top[len(top) // 2]) // 2
    else:
        price = sum(top) // len(top)
    info.update(low=lows[0], used=len(top))
    return int(price), info


def estimate(items, label, base_grade=None):
    """İlan listesinden 'label' için piyasa fiyatı. Dönüş: (fiyat ya da None, bilgi sözlüğü).
    Pazarda +0'ın adında ek yoktur ('Kekuri Ring'); bu yüzden düz adlı ilanlar 0. derecedir.
    label 'Raptor (+7)' ise yalnızca +7 ilanları. label ekisiz ('Raptor') ise eşyanın VARSAYILAN seviyesi:
      base_grade 0 / 1 -> o seviye;  None (bilinmiyor) -> düz adlı ilan varsa +0 (takılar), yoksa +1 (silah / zırh).
    Hiç dereceli ilanı olmayan eşya (ör. Blessed Upgrade Scroll) her durumda düz adıyla eşleşir.
    bilgi: count, sellers, low, used, grades (ilanı olan dereceler; 0 = düz ad), form ('plus': dereceli eşya |
    'plain': + eki olmayan eşya | ''), base (ekisiz etiket için kullanılan derece), others (benzer adlar)."""
    base, lv = split_grade(label)
    want = _norm(base)
    by, others = collections.defaultdict(list), set()
    for it in items or []:
        if not isinstance(it, dict):
            continue
        b, g = split_grade(it.get("item_name"))
        if _norm(b) != want:
            if b:
                others.add(str(it.get("item_name")).strip())
            continue
        by[g or 0].append(it)
    grades = sorted(by)
    only_plain = grades == [0]
    use = lv
    if lv is None:
        use = 0 if only_plain else base_grade if base_grade in (0, 1) else (0 if 0 in by else 1)
    price, info = _price_of(by.get(use, []))
    info.update(grades=grades, form="plain" if only_plain else ("plus" if grades else ""), others=sorted(others)[:6])
    if lv is None:
        info["base"] = use
    return price, info


def _retry_after(headers, cache=None, default=10):
    """Kaç saniye sonra yeniden sorulacağı: gövdedeki cache.retry_after_seconds, yoksa Retry-After başlığı."""
    for v in ((cache or {}).get("retry_after_seconds"), next((v for k, v in (headers or {}).items() if k.lower() == "retry-after"), None)):
        try:
            if v is not None and float(v) >= 0:
                return max(2, min(180, int(float(v)) + 1))
        except (TypeError, ValueError):
            pass
    return default


def _detail(body):
    try:
        d = json.loads(body).get("detail")
    except (ValueError, AttributeError):
        return ""
    if isinstance(d, str):
        return ERRORS.get(d.strip(), d.strip())[:140]
    if isinstance(d, list) and d and isinstance(d[0], dict):                 # 422: doğrulama hatası
        return ("%s: %s" % (".".join(str(x) for x in d[0].get("loc", [])[1:]), d[0].get("msg", "")))[:140]
    return ""


def _more_pages(cfg, name, key, items, total):
    """İlk sayfaya sığmayan ilanlar (çok dereceli / çok ilanlı eşya): kayıt önbellekte olduğu için hemen döner."""
    for _ in range(MAX_PAGES - 1):
        if len(items) >= total:
            break
        try:
            code, _h, body = _get(query_url(cfg, name, offset=len(items)), key)
            more = json.loads(body).get("items") if code == 200 else None
        except (ValueError, AttributeError, urllib.error.URLError, OSError):
            more = None
        if not isinstance(more, list) or not more:
            break
        items.extend(more)
    return items


def ask_base(cfg, name):
    """Bir eşyanın bütün derecelerinin ilanlarını bir kez sorar (beklemeden). Dönüş, üç biçimden biri:
      {"ok": True, "items": [...], "stale": bool, "updated": metin[, "note"]}                ilanlar hazır
      {"pending": True, "retry": sn, "have": <eski ilanlarla 'ok' sonucu> | None, "why"}      sırada: sonra yeniden sor
      {"ok": False, "error": metin, "fatal"?: True, "net"?: True}                             olmadı (fatal: hepsini durdur)"""
    key = str(cfg.get("market_api_key") or "").strip()
    if not key:
        return {"ok": False, "fatal": True, "error": "API anahtarı girilmemiş (Ayarlar → Fiyatlar)"}
    try:
        code, headers, body = _get(query_url(cfg, name), key)
    except ValueError as e:
        return {"ok": False, "fatal": True, "error": str(e)}
    except (urllib.error.URLError, OSError) as e:
        why = sertifika.explain(e) if sertifika.is_cert_error(e) else str(getattr(e, "reason", e))[:60]
        return {"ok": False, "net": True, "error": "servise ulaşılamadı (%s)" % why}
    if code in (401, 403):
        return {"ok": False, "fatal": True, "error": "API anahtarı eksik ya da geçersiz (Ayarlar → Fiyatlar)"}
    if code == 422:
        return {"ok": False, "fatal": True, "error": "istek kabul edilmedi (%s) — sunucu adını denetle" % (_detail(body) or "422")}
    if code == 429:
        return {"pending": True, "retry": _retry_after(headers, default=30), "have": None, "why": "istek sınırı"}
    if code == 202:
        try:
            cache = json.loads(body).get("cache") or {}
        except (ValueError, AttributeError):
            cache = {}
        return {"pending": True, "retry": _retry_after(headers, cache), "have": None, "why": "sırada"}
    if code == 503:                                          # tazelenemedi ve yerel kayıt yok: biraz sonra yeniden denenir
        return {"pending": True, "retry": _retry_after(headers, default=20), "have": None, "soft": True,
                "why": _detail(body) or "veri kaynağı şu an yanıt vermiyor"}
    if code != 200:
        return {"ok": False, "error": "servis %d yanıtı verdi%s" % (code, (": " + _detail(body)) if _detail(body) else "")}
    try:
        data = json.loads(body)
        cache, items = data.get("cache") or {}, data["items"]
        if not isinstance(items, list):
            raise ValueError
    except (ValueError, KeyError, AttributeError, TypeError):
        return {"ok": False, "error": "beklenmeyen yanıt (JSON değil ya da 'items' yok)"}
    summ = data.get("summary") or {}
    try:
        total = int(summ.get("total") or 0)
    except (TypeError, ValueError):
        total = 0
    if total > len(items) and len(items) >= 100:
        items = _more_pages(cfg, name, key, list(items), total)
    stale = str(cache.get("status") or "").upper() == "STALE"
    res = {"ok": True, "items": items, "stale": stale, "updated": str(summ.get("price_updated_at") or "")[:19].replace("T", " ")}
    if stale and cache.get("refresh_error"):
        res["note"] = ERRORS.get(str(cache["refresh_error"]), str(cache["refresh_error"]))[:80]
    if cache.get("refreshing"):                              # eski kayıt + tazeleme sürüyor: birazdan yeniden sor
        return {"pending": True, "retry": _retry_after(headers, cache), "have": res if items else None, "why": "tazeleniyor"}
    return res


def _grades_text(grades):
    return ", ".join("+%d" % g for g in grades[:10])


def label_result(r, label, base_grade=None):
    """ask_base sonucundan bir etiketin ('Ad' / 'Ad (+N)') sonucu (base_grade: eşyanın varsayılan seviyesi, bkz. estimate):
      {"ok": True, "price", "count", "sellers", "low", "grades", "form", "base"?, "stale", "updated"[, "note"]}
      {"ok": False, "error", "empty"?: True, "grades", "form", "base"?}"""
    if not r.get("ok"):
        return {k: v for k, v in r.items() if k != "items"}
    price, info = estimate(r["items"], label, base_grade)
    if price is None:
        lv = split_grade(label)[1]
        if info["form"] == "plus":
            err = "+%d ilanı yok (pazarda: %s)" % (lv if lv is not None else info.get("base", 1), _grades_text(info["grades"]))
        elif lv is not None and info["form"] == "plain":
            err = "bu eşyanın pazarda + seviyesi yok"
        else:
            err = "bu adla satış ilanı yok" + ((" (benzer adlar: %s)" % ", ".join(info["others"])) if info["others"] else "")
        return dict({"ok": False, "empty": True, "error": err, "grades": info["grades"], "form": info["form"]},
                    **({"base": info["base"]} if "base" in info else {}))
    res = dict(info, ok=True, price=price, stale=bool(r.get("stale")), updated=r.get("updated") or "")
    if r.get("note"):
        res["note"] = r["note"]
    return res


def ask(cfg, label, base_grade=None):
    """Tek etiketi bir kez sorar (beklemeden): label_result biçiminde sonuç ya da
    {"pending": True, "retry": sn, "have": <eski fiyatla sonuç> | None, "why"}."""
    r = ask_base(cfg, label)
    if r.get("pending"):
        have = label_result(r["have"], label, base_grade) if r.get("have") else None
        return dict(r, have=have if have and have.get("ok") else None)
    return label_result(r, label, base_grade)


def fetch_many(cfg, names, stop=None, progress=None, max_wait=MAX_WAIT, base_grades=None):
    """Etiketleri ('Ad' / 'Ad (+N)') sorar; her eşya (temel ad) için TEK istek atılır, sıraya girenler servisin
    söylediği süre kadar beklenip yeniden sorulur. Dönüş: {etiket: sonuç}.
    stop(): True dönerse yarıda kesilir. progress({"done", "total", "queued", "wait"}): ilerleme bildirimi (etiket sayısı).
    base_grades: {temel ad: 0 | 1 | None} eşyaların varsayılan seviyesi (ekisiz etiket hangi dereceyle eşleşecek).
    Sırada bekleme toplamda max_wait saniyeyi aşarsa kalanlar için eldeki eski fiyat ('eski' işaretli) kullanılır;
    o da yoksa 'yanıt gelmedi' denir."""
    bgs = base_grades or {}
    groups = collections.OrderedDict()                       # temel ad -> etiketler
    for n in names:
        groups.setdefault(split_grade(n)[0], []).append(n)
    bases = list(groups)
    got, pend = {}, {}                                       # got: temel ad -> ask_base sonucu; pend: temel ad -> [zaman, eski sonuç, neden, deneme]
    stopped = lambda: bool(stop and stop())
    count = lambda keys: sum(len(groups[b]) for b in keys)

    def tell(wait=0):
        if progress:
            try:
                progress({"done": count(got), "total": len(names), "queued": count(pend), "wait": int(max(0, wait))})
            except Exception:
                pass

    def take(b, r, tries=0):
        """Yanıtı işler. Dönüş: hepsini durduracak hata metni ya da None."""
        if r.get("pending"):
            if r.get("soft") and tries >= 3:                 # art arda 'veri yok' yanıtı: daha fazla beklenmez
                pend.pop(b, None)
                got[b] = {"ok": False, "error": r.get("why") or "veri kaynağı yanıt vermiyor"}
                return None
            pend[b] = [time.time() + r["retry"], r.get("have") or (pend.get(b) or [0, None])[1], r.get("why") or "sırada", tries + 1]
            return None
        pend.pop(b, None)
        got[b] = r
        return r["error"] if r.get("fatal") else None

    fatal = None
    for i, b in enumerate(bases):                            # 1. tur: hepsi bir kez sorulur (beklemeden)
        if stopped():
            break
        if i:
            time.sleep(GAP)
        r = ask_base(cfg, b)
        fatal = take(b, r)
        if fatal or (r.get("net") and i == 0):               # anahtar hatası / servise hiç ulaşılamıyor: kalanları sorma
            fatal = fatal or r["error"]
            break
        tell()
    if fatal:
        return {n: {"ok": False, "error": fatal} for n in names}
    deadline = time.time() + max_wait
    while pend and not stopped() and time.time() < deadline: # 2. tur: sıradakiler, süreleri doldukça yeniden sorulur
        due = min(v[0] for v in pend.values())
        tell(due - time.time())
        while time.time() < min(due, deadline) and not stopped():
            time.sleep(min(0.5, max(0.05, due - time.time())))
        for b in [k for k, v in pend.items() if v[0] <= time.time()]:
            if stopped():
                break
            fatal = take(b, ask_base(cfg, b), pend[b][3])
            if fatal:
                break
            time.sleep(GAP)
        if fatal:
            break
    out = {}
    for b, labels in groups.items():
        if b in got:
            for n in labels:
                out[n] = label_result(got[b], n, bgs.get(b))
        elif b in pend:                                      # süre doldu / durduruldu: eldeki eski fiyat varsa o kullanılır
            _t, have, why, _k = pend[b]
            for n in labels:
                r = label_result(have, n, bgs.get(b)) if have else None
                if r and r.get("ok"):
                    out[n] = dict(r, stale=True, note="tazelenemedi (%s)" % why)
                elif r:                                      # eski kayıt var ama bu etiketin ilanı yok
                    out[n] = r
                else:
                    out[n] = {"ok": False, "queued": True, "error": "servis sırada bekletiyor (%s): yanıt gelmedi, daha sonra yeniden dene" % why}
    tell()
    return out


def servers(cfg, timeout=10):
    """Servisin bildirdiği sunucu listesi: [{"value", "label"}] (anahtar gerekmez); alınamazsa []."""
    try:
        code, _h, body = _get(base_url(cfg) + "/api/v1/meta", "", timeout)
        return [s for s in (json.loads(body).get("servers") or []) if isinstance(s, dict) and s.get("value")] if code == 200 else []
    except Exception:
        return []
