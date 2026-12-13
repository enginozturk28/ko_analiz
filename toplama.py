# -*- coding: utf-8 -*-
"""Toplama (loot) fiyat eşiği önerisi (5.3): Genie'nin toplama ayarına yazılacak fiyat eşiği.

Oyundaki toplama filtresi eşyanın ÜSTÜNDEKİ fiyat etiketine (NPC satış fiyatı) bakar; pazar fiyatına değil.
- Değerli olmayan eşyada Eşyalar'daki fiyat zaten bu etikettir ('Ad (+N)' için o seviyenin fiyatı).
- Değerli eşyada fiyat pazar fiyatıdır; etiket ayrıca girilir (eşyanın 'np' alanı). Girilmemişse bilinmez.
- Etiketi bilinmeyen eşya (fiyatı 0 / listede yok / değerli ve 'np' yok) eşiğe göre sınıflanamaz: HER eşikte
  toplanıyor sayılır (çantayı doldurur) ve ayrıca listelenir.

Veri: yalnızca kullanıcının 'filtresiz farm' diye işaretlediği oturumlar ve yalnızca bu bilgisayardaki karakterin
(oturumun 'main'i) dropları: filtre o karakterin çantasına gireni belirler.

Hesap. T eşiği için 'etiketi T ve üstü olan' eşyalar toplanır:
  r(T) = saatte dolan slot (istiflenen eşya her düşüşte slot açmaz: türü başına 1 slot sayılır)
  v(T) = saatte toplanan eşya değeri (kazanca sayıldığı fiyatla; değersiz / kazanç dışı eşya 0)
PC başında: çanta 'bag' slot dolunca 'trip_min' dakikalık şehir turu. Farmda geçen sürenin oranı
  f = dolma süresi / (dolma süresi + tur);  net(T) = (coin + v(T)) × f.  En yüksek neti veren eşik önerilir.
  (Neti binde 5'ten az farkla veren daha düşük bir eşik varsa o önerilir: anlamlı kazanç yokken eşya atılmaz.)
Uyurken: 'sleep_h' saatte en çok 'sleep_n' slot dolacak en düşük eşik.
Önerilen sayı 'dışarıda kalan en yüksek etiket + 1'dir: filtre 'eşik ve üstü' de 'eşikten büyük' de dese aynı
eşyalar toplanır (yalnızca etiketi tam bu sayıya eşit bir eşya varsa fark eder; o durum 'tie' ile bildirilir)."""
import collections

NEAR = 0.005                         # bundan az net farkı 'aynı' sayılır: düşük eşik (daha çok toplayan) yeğlenir


def _rows(sessions, db):
    """Oturumlardaki (main'in) droplar: [{label, n, tag, value, kind, stack, why}] — çok düşenden aza."""
    tot = collections.Counter()
    for s in sessions:
        # 'junk': kendi karakterinin 'Değersiz' işaretli dropları (5.3'ten beri kaydedilir; 'items'ta yoktur)
        for src in ((s.get("items") or {}).get(s.get("main")) or {}, s.get("junk") or {}):
            for label, n in src.items():
                try:
                    n = int(n or 0)
                except (TypeError, ValueError):
                    n = 0
                if n > 0:
                    tot[label] += n
    rows = []
    for label, n in sorted(tot.items(), key=lambda e: (-e[1], e[0])):
        base, lv = db.resolve(label)
        v = db.items.get(base)
        if v is None:
            rows.append({"label": label, "n": n, "tag": None, "value": 0, "kind": "unknown", "stack": False,
                         "fixed": False, "why": "listede yok"})
            continue
        kind = db.kind(label)
        price = int(db.price(label) or 0)
        # 'Ad (+N)': etiket o seviyenin etiketidir. Seviye fiyatı tanımlı değilse (fiyat varsayılan seviyeninkine düşer)
        # ya da eşya değerliyse ('np' yalnızca varsayılan seviyenin etiketidir) o seviyenin etiketi BİLİNMEZ.
        odd = lv is not None and lv != db.base_grade(base)
        if kind == "valuable":
            tag = None if odd else (int(v.get("np") or 0) or None)
            why = "" if tag else ("değerli: bu + seviyesinin etiketi bilinmiyor" if odd else "değerli: oyundaki fiyat etiketi girilmemiş")
        elif odd and db.level_price(label) is None:
            tag, why = None, "bu + seviyesinin fiyatı girilmemiş"
        else:
            tag = price or None
            why = "" if tag else "fiyatı girilmemiş"
        rows.append({"label": label, "n": n, "tag": tag, "value": price if kind in ("normal", "valuable") else 0,
                     "kind": kind, "stack": bool(v.get("st") or v.get("use")), "fixed": bool(v.get("use")), "why": why})
    return rows


def suggest(sessions, db, bag=45, trip_min=4.0, sleep_h=2.0, sleep_n=16):
    """Dönüş: {"ok", "n", "sec", "coin_h", "rows", "cands", "best", "none", "sleep", "unknown", "skipped", ...}.
    Veri yoksa {"ok": False, "why": ...}. Bütün hızlar saat başınadır."""
    sessions = [s for s in sessions or [] if s.get("duration", 0) > 0]
    sec = sum(int(s.get("duration", 0)) for s in sessions)
    if not sessions or sec <= 0:
        return {"ok": False, "why": "Bu spotta 'filtresiz farm' diye işaretlenmiş oturum yok.", "n": 0, "sec": 0}
    bag, sleep_n = max(1, int(bag)), max(1, int(sleep_n))
    trip_h, sleep_h = max(0.0, float(trip_min)) / 60.0, max(0.1, float(sleep_h))
    hours = sec / 3600.0
    coin_h = sum(int(s.get("coins", 0) or 0) for s in sessions) / hours
    rows = _rows(sessions, db)
    for r in rows:
        r["per_h"] = r["n"] / hours
    tags = sorted({r["tag"] for r in rows if r["tag"]})
    # Adaylar: (alt sınır 'keep' = toplanan en düşük etiket | None: etiketi bilinen hiçbir şey toplanmaz)
    keeps = [0] + tags[1:] + ([None] if tags else [])     # 0 = filtresiz (hepsi) — tags[0] ile aynı küme, tek aday
    cands = []
    for keep in keeps:
        if keep == 0:
            T, tie = 0, False
        else:
            below = [t for t in tags if keep is None or t < keep]
            T = below[-1] + 1
            tie = keep is not None and keep == T            # (etiketler ardışık: 'eşik ve üstü' / 'büyük' ayrımı önemli)
        took = [r for r in rows if r["tag"] is None or keep == 0 or (keep is not None and r["tag"] >= keep)]
        stacks = sum(1 for r in took if r["stack"])
        slot_h = sum(r["per_h"] for r in took if not r["stack"])
        val_h = sum(r["per_h"] * r["value"] for r in took)
        room = max(1, bag - stacks)
        if slot_h > 0 and trip_h > 0:
            fill = room / slot_h
            f = fill / (fill + trip_h)
            trips = 1.0 / (fill + trip_h)
        else:
            f, trips = 1.0, 0.0
        cands.append({"T": T, "keep": keep, "tie": tie, "slot_h": slot_h, "val_h": val_h, "f": f, "trips_h": trips,
                      "net_h": (coin_h + val_h) * f, "stacks": stacks,
                      "sleep_slots": slot_h * sleep_h + stacks, "kinds": len(took)})
    # En yüksek neti veren eşik; ama kazancı NEAR (binde 5) kadar az farkla veren daha düşük bir eşik varsa o seçilir:
    # anlamlı kazanç yokken eşya dışarıda bırakılmaz (ör. slot açmayan, istiflenen bir iksiri atmak 'kâr' sayılmasın).
    top = max(c["net_h"] for c in cands)
    best = next(i for i, c in enumerate(cands) if c["net_h"] >= top * (1.0 - NEAR))
    fit = [i for i, c in enumerate(cands) if c["sleep_slots"] <= sleep_n]
    sleep = {"i": fit[0] if fit else len(cands) - 1, "fits": bool(fit)}
    for r in rows:                                          # önerilen eşikte toplanır mı (PC / uyku)
        for key, i in (("pc", best), ("sl", sleep["i"])):
            k = cands[i]["keep"]
            r[key] = r["tag"] is None or k == 0 or (k is not None and r["tag"] >= k)
    return {"ok": True, "n": len(sessions), "sec": sec, "coin_h": coin_h, "rows": rows, "cands": cands, "best": best,
            "sleep": sleep, "none": 0,
            # etiketi bilinmeyenler (her eşikte toplanıyor sayıldı): girilirse öneri kesinleşir
            "unknown": [{"label": r["label"], "n": r["n"], "why": r["why"], "kind": r["kind"]} for r in rows if r["tag"] is None],
            # önerilen eşiğin dışarıda bıraktığı değerli eşyalar (etiketi eşiğin altında)
            "skipped": [r["label"] for r in rows if r["kind"] == "valuable" and r["tag"] is not None and not r["pc"]],
            # (5.3.1) uyku eşiğinin dışarıda bıraktığı değerli eşyalar (PC eşiği toplasa bile)
            "skipped_sleep": [r["label"] for r in rows if r["kind"] == "valuable" and r["tag"] is not None and not r["sl"]],
            # değerli ama etiketi bilinmeyen: toplanıyor SAYILDI; oyunda etiketi eşiğin altındaysa toplanmaz
            "unsure": [r["label"] for r in rows if r["kind"] == "valuable" and r["tag"] is None],
            "short": sec < 3600,                            # bir saatten az veri: öneri oynak
            # 5.3 öncesi kayıtlar: 'Değersiz' işaretli droplar kaydedilmemiş (çantayı doldurdukları hâlde hesapta yok)
            "no_junk": sum(1 for s in sessions if "junk" not in s),
            "p": {"bag": bag, "trip_min": float(trip_min), "sleep_h": sleep_h, "sleep_n": sleep_n}}
