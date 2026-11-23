# -*- coding: utf-8 -*-
"""KO Takip — değerli eşyaların piyasa fiyatı (enucuzgb.com pazar araması).

Adres (GET):  <market_url>?query=<eşya adı>&minPrice=&maxPrice=&server=<sunucu>&grade=&type=sell&priceshort=asc&stats=
Yanıt (JSON): {"success": true, "items": [{"ItemName", "ItemPrice", "strUserName", "strServerName", ...}], "total_count": N}

Fiyat nasıl seçilir (estimate):
  - Yalnızca adı eşyanın adıyla BİREBİR aynı olan ilanlar sayılır (arama metni başka eşyaları da getirebilir).
  - Her satıcının en ucuz ilanı alınır; aynı satıcının 12 ilanı fiyatı 12 kez etkilemez.
  - En ucuz 5 satıcının ORTANCA fiyatı kullanılır: tek bir yanlış/kandırmaca ucuz ilan da, 46 milyonluk şaka ilanlar
    da sonucu bozmaz. 2 satıcı varsa ikisinin ortalaması, tek satıcı varsa onun fiyatı.
Pazar sorgusu yalnızca kullanıcı 'Şimdi güncelle' dediğinde yapılır (4.8); istekler arasında beklenir. Site isteği
reddederse (403/429) hemen durulur ve yeniden denenmez: engeli aşmaya çalışılmaz.

GB fiyatı (TL) ayrı ve resmî bir servisten gelir: EnUcuzGB Fiyat Geçmişi API v1 (https://www.enucuzgb.com/api/docs/prices)
  GET https://www.enucuzgb.com/api/v1/prices/current?game=knight&server=<sunucu kodu>     başlık: X-API-Key: <anahtar>
  Kayıt alanları: game, server (ör. server1), source, buy_price / sell_price ("375.0000" gibi yazı).
  Oyun kodları: knight, rise, risemobile. Limit anahtar başına, uç nokta başına dakikalıktır (varsayılan 60/dk);
  aşılırsa 429 döner. Uygulama en sık 10 dakikada bir sorar; 429'da API'nin söylediği süre kadar bekler.
  4.9: istek yalnızca oyun koduyla yapılır (oyunun BÜTÜN sunucuları tek yanıtta gelir); istenen sunucu yanıttan
  seçilir. Böylece arayüzde sunucu listesi gösterilebilir ve sunucu, kodu ya da adıyla (CARNAC) yazılabilir.
  Site isteği API'ye ulaşmadan güvenlik doğrulamasına (Cloudflare) takarsa bu ayrı bildirilir: anahtar/sunucu
  hatası değildir ve aşılmaya çalışılmaz."""
import re, json, time, urllib.request, urllib.parse, urllib.error

DEFAULT_URL = "https://www.enucuzgb.com/api/market/ares"
GAP = 6.5                  # iki istek arası bekleme (sn): kuyruk dakikada en çok ~9 istek yollar (sınır: 10)
GB_URL = "https://www.enucuzgb.com/api/v1/prices/current"
TOP_SELLERS = 5


def _norm(s):
    return re.sub(r"\s+", " ", str(s or "")).strip().lower()


def query_url(cfg, name):
    base = str(cfg.get("market_url") or DEFAULT_URL).strip()
    if not base.lower().startswith("https://"):
        raise ValueError("Piyasa adresi https:// ile başlamalı")
    q = urllib.parse.urlencode([("query", _norm(name)), ("minPrice", ""), ("maxPrice", ""),
                                ("server", str(cfg.get("market_server") or "").strip()), ("grade", ""),
                                ("type", "sell"), ("priceshort", "asc"), ("stats", "")])
    return base + "?" + q


def http_get(url, timeout=12):
    rq = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) KO-Takip",
        "Accept": "application/json, text/plain, */*", "Accept-Language": "tr,en;q=0.8"})
    with urllib.request.urlopen(rq, timeout=timeout) as r:
        return r.read(4 * 1024 * 1024).decode("utf-8", "replace")


def estimate(items, name):
    """İlan listesinden piyasa fiyatı. Dönüş: (fiyat ya da None, bilgi sözlüğü)."""
    want = _norm(name)
    per_seller, count, others = {}, 0, set()
    for it in items or []:
        if not isinstance(it, dict):
            continue
        nm = _norm(it.get("ItemName"))
        try:
            price = int(it.get("ItemPrice") or 0)
        except (TypeError, ValueError):
            continue
        if nm != want:
            if nm:
                others.add(str(it.get("ItemName")).strip())
            continue
        if price <= 0:
            continue
        count += 1
        seller = str(it.get("strUserName") or "?") + "@" + str(it.get("strServerName") or "")
        if seller not in per_seller or price < per_seller[seller]:
            per_seller[seller] = price
    info = {"count": count, "sellers": len(per_seller), "others": sorted(others)[:6]}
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


def fetch(cfg, name):
    """Bir eşyanın piyasa fiyatını sorar. Dönüş: {"ok", "price", "count", "sellers", "low"} ya da {"ok": False, "error"}."""
    try:
        data = json.loads(http_get(query_url(cfg, name)))
    except urllib.error.HTTPError as e:
        if e.code in (403, 429):
            return {"ok": False, "blocked": True,
                    "error": "site isteği reddetti (%d): istek sınırı ya da erişim engeli; daha sonra yeniden dene" % e.code}
        return {"ok": False, "error": "site %d yanıtı verdi" % e.code}
    except (urllib.error.URLError, OSError) as e:
        return {"ok": False, "error": "siteye ulaşılamadı (%s)" % str(getattr(e, "reason", e))[:60]}
    except ValueError as e:
        return {"ok": False, "error": str(e) if "https" in str(e) else "yanıt okunamadı (JSON değil)"}
    if not isinstance(data, dict) or not data.get("success", True) or not isinstance(data.get("items"), list):
        return {"ok": False, "error": "beklenmeyen yanıt"}
    price, info = estimate(data["items"], name)
    if price is None:
        other = (" (benzer adlar: %s)" % ", ".join(info["others"])) if info["others"] else ""
        return {"ok": False, "error": "bu adla satış ilanı yok" + other, "empty": True}
    return dict(info, ok=True, price=price)


def fetch_many(cfg, names, stop=None):
    """Sırayla sorar (aralarında bekleyerek). Dönüş: {ad: sonuç}. stop(): True dönerse yarıda kesilir."""
    out = {}
    for i, n in enumerate(names):
        if stop and stop():
            break
        if i:
            time.sleep(GAP)
        out[n] = fetch(cfg, n)
        if out[n].get("blocked") or (not out[n]["ok"] and not out[n].get("empty") and i == 0):
            break                              # site reddediyor / yanıt vermiyor: kalanları sorma
    return out


# ====================================================================== GB fiyatı (TL) — Fiyat Geçmişi API v1
_F = {"server": ("server", "server_code", "sunucu"), "name": ("server_name", "server_title", "sunucu_adi"),
      "source": ("source", "source_name", "kaynak", "site"), "game": ("game", "game_code", "oyun")}
_SIDE = {"buy": (("buy_price", "buy", "alis", "alış", "buyprice", "alis_fiyat"), ("buy", "alis", "alış")),
         "sell": (("sell_price", "sell", "satis", "satış", "sellprice", "satis_fiyat"), ("sell", "satis", "satış"))}
_NOT_PRICE = ("change", "prev", "old", "min", "max", "avg", "diff", "percent", "pct", "_at", "date", "time", "count",
              "url", "_id", "volume", "open", "close", "high", "low")


def _num(v):
    """Fiyat değeri: sayı ya da sayı gibi yazı ('375.0000', '1.250,50'). 'Stok yok' gibi yazılar None.
    Tek nokta ondalık ayırıcıdır (API böyle yazar); nokta ancak virgülle birlikteyse ya da birden çoksa binliktir."""
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v) if 0 < v < 1e7 else None
    if isinstance(v, dict):
        for k in ("price", "value", "fiyat", "amount", "last", "current"):
            if k in v:
                return _num(v[k])
        return None
    s = str(v or "").strip().replace("₺", "").replace("TL", "").replace(" ", "")
    if "," in s or s.count(".") > 1:
        s = s.replace(".", "").replace(",", ".")
    try:
        f = float(s)
        return f if 0 < f < 1e7 else None
    except ValueError:
        return None


def gb_records(data):
    """/prices/current yanıtındaki fiyat kayıtları: [{"game", "server", "name", "source", "buy", "sell"}].
    Yanıtın sarmalına bağlı kalmaz (liste, {"data": [...]}, iç içe sözlükler); üstteki oyun/sunucu bilgisi
    alttaki kayıtlara taşınır."""
    out = []

    def walk(o, ctx):
        if isinstance(o, list):
            for x in o:
                walk(x, ctx)
            return
        if not isinstance(o, dict):
            return
        low = {str(k).lower(): v for k, v in o.items()}
        ctx = dict(ctx)
        for f, keys in _F.items():
            for k in keys:
                v = low.get(k)
                if isinstance(v, (str, int)) and not isinstance(v, bool) and str(v).strip():
                    ctx[f] = str(v).strip()
                    break
        rec = {}
        typ = _norm(low.get("type") or low.get("side") or "")
        if typ and any(k in low for k in ("price", "fiyat")):          # {type: buy|sell, price: ...}
            side = next((s for s, (_, parts) in _SIDE.items() if any(p in typ for p in parts)), None)
            v = _num(low.get("price", low.get("fiyat")))
            if side and v:
                rec[side] = v
        for side, (exact, parts) in _SIDE.items():
            if side in rec:
                continue
            v = next((_num(low[k]) for k in exact if k in low and _num(low[k])), None)
            if v is None:
                v = next((_num(x) for k, x in low.items() if any(p in k for p in parts) and not isinstance(x, list)
                          and not any(b in k for b in _NOT_PRICE) and _num(x)), None)
            if v:
                rec[side] = v
        if rec:
            out.append({"game": ctx.get("game", ""), "server": ctx.get("server", ""), "name": ctx.get("name", ""),
                        "source": ctx.get("source", ""), "buy": rec.get("buy"), "sell": rec.get("sell")})
        for k, v in o.items():
            if isinstance(v, (list, dict)) and not (rec and str(k).lower() in _SIDE["buy"][0] + _SIDE["sell"][0]):
                walk(v, ctx)
    walk(data, {})
    return out


def gb_pick(recs, server="", source=""):
    """Kayıtlardan istenen sunucuyu (ve varsa kaynağı) seçer.
    Dönüş: {"ok": True, "buy", "buy_src", "sell", "sell_src", "n", "server"} ya da
           {"ok": False, "error", "choose": [(kod, ad, alış, satış)]}  (sunucu seçilmemiş, yanıtta birden çok sunucu var)."""
    def best(rs):
        b = [(r["buy"], r["source"]) for r in rs if r["buy"]]
        s = [(r["sell"], r["source"]) for r in rs if r["sell"]]
        return (max(b) if b else (None, "")), (min(s) if s else (None, ""))   # satarken en iyi alış, alırken en ucuz satış

    if source:
        w = _norm(source)
        m = [r for r in recs if w == _norm(r["source"])] or [r for r in recs if w in _norm(r["source"])]
        if not m:
            return {"ok": False, "error": "yanıtta '%s' kaynağı yok; gelen kaynaklar: %s" % (
                source, ", ".join(sorted({r["source"] or "?" for r in recs}))[:160])}
        recs = m
    order = []
    for r in recs:
        if r["server"] not in order:
            order.append(r["server"])
    if server:
        w = _norm(server)
        m = [r for r in recs if w in (_norm(r["server"]), _norm(r["name"]))] or \
            [r for r in recs if w in _norm(r["server"]) or w in _norm(r["name"])]
        if not m and len(order) <= 1:
            m = recs                           # API sunucuya göre süzdü; kayıtta sunucu adı yok ya da farklı yazılmış
        if not m:
            return {"ok": False, "error": "yanıtta '%s' sunucusu yok; gelenler: %s" % (server, ", ".join(order)[:160])}
    elif len(order) > 1:
        ch = []
        for code in order[:16]:
            rs = [r for r in recs if r["server"] == code]
            (b, _), (s, _) = best(rs)
            ch.append((code, next((r["name"] for r in rs if r["name"]), ""), b, s))
        return {"ok": False, "choose": ch, "error": "yanıtta %d sunucu var; Sunucu kodu alanına birini yaz" % len(order)}
    else:
        m = recs
    (b, bs), (s, ss) = best(m)
    return {"ok": True, "buy": b, "buy_src": bs, "sell": s, "sell_src": ss, "n": len(m),
            "server": next((r["server"] for r in m if r["server"]), "")}


def gb_servers(recs):
    """Yanıttaki sunucular (arayüzdeki liste için): [{"code", "name", "buy", "sell"}] — alış en yüksek, satış en düşük."""
    out, seen = [], {}
    for r in recs:
        code = r["server"] or r["name"]
        if not code:
            continue
        o = seen.get(code)
        if o is None:
            o = seen[code] = {"code": code, "name": r["name"] if r["name"] and r["name"] != code else "",
                              "buy": None, "sell": None}
            out.append(o)
        if r["buy"] and (o["buy"] is None or r["buy"] > o["buy"]):
            o["buy"] = r["buy"]
        if r["sell"] and (o["sell"] is None or r["sell"] < o["sell"]):
            o["sell"] = r["sell"]
    return out[:60]


def _challenge(code, headers, raw):
    """Yanıt API'den değil, sitenin önündeki güvenlik doğrulamasından (Cloudflare) mı geldi?"""
    try:
        if str(headers.get("cf-mitigated") or "").lower() == "challenge":
            return True
        ctype = str(headers.get("Content-Type") or "").lower()
    except Exception:
        ctype = ""
    head = (raw or "")[:600].lower()
    return code in (403, 503) and "html" in (ctype or head) and (
        "just a moment" in head or "challenge" in head or "cloudflare" in head or "<!doctype html" in head)


def _gb_get(key, params):
    """Tek istek. Dönüş: (http kodu, başlıklar, gövde metni); ağ hatasında OSError/URLError fırlatır."""
    q = [p for p in params if p[1]]
    url = GB_URL + ("?" + urllib.parse.urlencode(q) if q else "")
    rq = urllib.request.Request(url, headers={"X-API-Key": key, "Accept": "application/json", "User-Agent": "KO-Takip"})
    try:
        with urllib.request.urlopen(rq, timeout=15) as r:
            return r.status, r.headers, r.read(4 * 1024 * 1024).decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        try:
            raw = e.read(256 * 1024).decode("utf-8", "replace")
        except Exception:
            raw = ""
        return e.code, e.headers, raw


def gb_fetch(cfg):
    """GB'nin TL fiyatını sorar. Dönüş: gb_pick sonucu + "servers" (yanıttaki sunucular) + "raw" (yanıt metni);
    hata durumunda {"ok": False, "error", "limited": bool, "retry": sn, "blocked": bool, "raw"}.
    Anahtar hiçbir çıktıya/kayda yazılmaz."""
    key = str(cfg.get("gb_api_key") or "").strip()
    if not key:
        return {"ok": False, "error": "API anahtarı girilmemiş (Ayarlar → GB fiyatı)"}
    game = str(cfg.get("gb_game") or "").strip()
    server = str(cfg.get("gb_server") or "").strip()
    try:
        code, headers, raw = _gb_get(key, [("game", game)])
        if code in (400, 404, 422) and server and not _challenge(code, headers, raw):
            code, headers, raw = _gb_get(key, [("game", game), ("server", server)])   # API sunucusuz isteği kabul etmedi
    except (urllib.error.URLError, OSError) as e:
        return {"ok": False, "error": "API'ye ulaşılamadı (%s)" % str(getattr(e, "reason", e))[:60]}
    if _challenge(code, headers, raw):
        note = {"not": "API yanıtı değil: sitenin güvenlik doğrulaması (Cloudflare) sayfası döndü", "http": code}
        return {"ok": False, "blocked": True, "http": code, "raw": json.dumps(note, ensure_ascii=False),
                "error": "site isteği güvenlik doğrulamasına (Cloudflare) taktı, API'ye ulaşmadı (HTTP %d). Anahtar ya da "
                         "sunucu hatası değil: site o an herkesi doğruluyor ya da bu bağlantıyı (IP) kısıtlamış olabilir. "
                         "Daha sonra yeniden dene; sürerse EnUcuzGB'ye API isteklerinin doğrulamaya takıldığını bildir" % code}
    if code >= 400:
        try:
            err = json.loads(raw).get("error")
            msg = str(err.get("message", "") if isinstance(err, dict) else err or "")[:100]
        except Exception:
            msg = ""
        if code == 429:
            try:
                retry = min(3600, max(30, int(float(headers.get("Retry-After") or 60))))
            except (TypeError, ValueError, AttributeError):
                retry = 60
            return {"ok": False, "limited": True, "retry": retry, "raw": raw,
                    "error": "istek sınırı aşıldı (429); %d sn sonra yeniden denenebilir" % retry}
        hint = {401: "API anahtarı kabul edilmedi", 403: "bu anahtarın bu oyun/sunucu için yetkisi yok",
                404: "oyun ya da sunucu kodu bulunamadı", 400: "oyun ya da sunucu kodu geçersiz",
                422: "oyun ya da sunucu kodu geçersiz"}.get(code, "")
        return {"ok": False, "raw": raw, "error": "API %d yanıtı verdi%s%s" % (
            code, (": " + msg) if msg else "", (" — " + hint) if hint else "")}
    try:
        data = json.loads(raw)
    except ValueError:
        return {"ok": False, "raw": raw[:2000], "error": "yanıt okunamadı (JSON değil)"}
    if isinstance(data, dict) and data.get("success") is False:
        err = data.get("error")
        return {"ok": False, "raw": raw, "error": "API hata döndü: %s" % str(
            err.get("message", "") if isinstance(err, dict) else err or "")[:100]}
    recs = gb_records(data)
    if not recs:
        return {"ok": False, "raw": raw, "error": "yanıtta fiyat yok (oyun kodunu denetle; yanıt gb_yanit.json dosyasında)"}
    res = gb_pick(recs, server, str(cfg.get("gb_source") or "").strip())
    res["servers"] = gb_servers(recs)
    res["raw"] = raw
    return res
