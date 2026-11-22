# -*- coding: utf-8 -*-
"""KO Takip — değerli eşyaların piyasa fiyatı (enucuzgb.com pazar araması).

Adres (GET):  <market_url>?query=<eşya adı>&minPrice=&maxPrice=&server=<sunucu>&grade=&type=sell&priceshort=asc&stats=
Yanıt (JSON): {"success": true, "items": [{"ItemName", "ItemPrice", "strUserName", "strServerName", ...}], "total_count": N}

Fiyat nasıl seçilir (estimate):
  - Yalnızca adı eşyanın adıyla BİREBİR aynı olan ilanlar sayılır (arama metni başka eşyaları da getirebilir).
  - Her satıcının en ucuz ilanı alınır; aynı satıcının 12 ilanı fiyatı 12 kez etkilemez.
  - En ucuz 5 satıcının ORTANCA fiyatı kullanılır: tek bir yanlış/kandırmaca ucuz ilan da, 46 milyonluk şaka ilanlar
    da sonucu bozmaz. 2 satıcı varsa ikisinin ortalaması, tek satıcı varsa onun fiyatı.
Siteye yük bindirmemek için: istekler arasında beklenir, yalnızca takip çalışırken ve en sık 5 dakikada bir sorulur."""
import re, json, time, urllib.request, urllib.parse, urllib.error

DEFAULT_URL = "https://www.enucuzgb.com/api/market/ares"
GAP = 1.5                  # iki istek arası bekleme (sn)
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
        if not out[n]["ok"] and not out[n].get("empty") and i == 0:
            break                              # site yanıt vermiyor: kalanları boşuna sorma
    return out
