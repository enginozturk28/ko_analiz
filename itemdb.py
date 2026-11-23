# -*- coding: utf-8 -*-
"""Eşya listesi (fiyat, tür, takma adlar) ve oturum geçmişi; ikisi de JSON dosyasında."""
import os, re, json, time, copy, collections, datetime

KINDS = ("normal", "valuable", "track", "junk")
KIND_LABELS = {"normal": "Normal", "valuable": "Değerli", "track": "Kazanç dışı", "junk": "Değersiz"}


def _atomic_write(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def parse_price(s):
    """'50000', '50.000', '50k', '1.5m', '1m 350k' -> int. Geçersizse ValueError."""
    t = (s or "").strip().lower().replace(" ", "")
    if not t:
        return 0
    total, found = 0.0, False
    for num, suf in re.findall(r"(\d+(?:[.,]\d+)*)([kmb]?)", t):
        found = True
        if suf:
            n = float(num.replace(".", "").replace(",", ".")) if num.count(",") == 1 and "." not in num \
                else float(num.replace(",", "")) if num.count(".") == 1 and "," not in num \
                else float(re.sub(r"[.,]", "", num))
            total += n * {"k": 1e3, "m": 1e6, "b": 1e9}[suf]
        else:
            total += float(re.sub(r"[.,]", "", num))
    if not found or re.sub(r"(\d+(?:[.,]\d+)*)([kmb]?)", "", t):
        raise ValueError("Fiyat anlaşılamadı: %s" % s)
    return int(round(total))


class ItemDB(object):
    """{ad: {"price": int, "valuable": bool, "junk": bool, "track": bool, "aliases": [OCR yazımları], "u": 0/1}}

    Türler (birbirini dışlar):
      normal   : sayılır, kazanca katılır
      valuable : değerli — ayrıca ses + ekran görüntüsü + Telegram
      track    : KAZANÇ DIŞI — sayılır, adedi ve değeri listede görünür ama kazanca/saatlik hıza katılmaz
                 (ör. Potion of Soul: kaç tane düştüğünü görmek istersin ama satmayacaksın)
      junk     : değersiz — sayılmaz, drop listesine ve rapora girmez
    "u": kullanıcı bu eşyayı kendisi düzenledi; güncellemeyle gelen varsayılan fiyat listesi üzerine yazmaz."""
    SCHEMA = 2

    def __init__(self, path=None):
        self.path = path
        self.items = collections.OrderedDict()

    @classmethod
    def load(cls, path, seed_names=()):
        db = cls(path)
        data = None
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError, TypeError):
            pass
        if isinstance(data, dict) and isinstance(data.get("items"), list):
            old = int(data.get("v", 1) or 1) < cls.SCHEMA
            for it in data["items"]:
                if isinstance(it, dict) and it.get("name"):
                    # 4.3 öncesi listede 'u' işareti yoktu: fiyatı/türü elle girilmiş her eşya kullanıcının sayılır
                    u = it.get("u", 1 if old and (it.get("price") or it.get("valuable") or it.get("junk")) else 0)
                    nm = db.set(it["name"], it.get("price", 0), it.get("valuable", False), it.get("aliases", []),
                                junk=it.get("junk", False), track=it.get("track", False), user=bool(u))
                    for k in ("m", "mx", "use"):           # piyasa bilgisi / 'piyasadan güncelleme' / kullanım (iksir)
                        if k in it:
                            db.items[nm][k] = it[k]
        else:                                   # ilk açılış: yerleşik liste (core.ITEM_VOCAB)
            for n in seed_names:
                db.set(n, 0, False)
            if path:
                try:
                    db.save()
                except OSError:
                    pass
        return db

    def save(self):
        if self.path:
            _atomic_write(self.path, {"v": self.SCHEMA, "items": [dict(name=n, **v) for n, v in self.items.items()]})

    def copy(self):
        return copy.deepcopy(self)

    def set(self, name, price=0, valuable=False, aliases=None, old_name=None, junk=False, track=False, user=None):
        name = re.sub(r"\s+", " ", str(name)).strip()
        if not name:
            raise ValueError("Eşya adı boş olamaz")
        prev = self.items.pop(old_name, None) if old_name and old_name != name else self.items.get(name)
        al = list(aliases if aliases is not None else (prev or {}).get("aliases", []))
        if old_name and old_name != name and name in self.items:
            # var olan bir eşyanın adına yeniden adlandırma: o eşyanın takma adları kaybolmasın
            al += [a for a in self.items[name].get("aliases", []) if a not in al]
        try:
            price = int(price)
        except (TypeError, ValueError):
            price = 0
        junk = bool(junk)
        track = bool(track) and not junk
        u = (prev or {}).get("u", 0) if user is None else int(bool(user))
        self.items[name] = {"price": max(0, price), "valuable": bool(valuable) and not junk and not track, "junk": junk,
                            "track": track, "aliases": [a for a in al if a and a != name], "u": u}
        for k in ("m", "mx", "use"):                       # piyasa alanları ve kullanım türü düzenlemede kaybolmasın
            if prev and k in prev:
                self.items[name][k] = prev[k]
        return name

    # ---------------------------------------------------- piyasa fiyatı (market.py)
    def market_names(self):
        """Fiyatı piyasadan güncellenecek eşyalar: 'değerli' olanlar ('mx' işaretliler hariç)."""
        return [n for n, v in self.items.items() if v.get("valuable") and not v.get("mx")]

    def set_market(self, name, res, now):
        """Piyasa sorgusunun sonucunu işler. Dönüş: (eski fiyat, yeni fiyat) fiyat değiştiyse, yoksa None."""
        v = self.items.get(name)
        if v is None:
            return None
        if not res.get("ok"):
            v["m"] = dict(v.get("m") or {}, t=int(now), err=str(res.get("error", ""))[:120])
            return None
        v["m"] = {"p": int(res["price"]), "t": int(now), "n": int(res.get("count", 0)), "s": int(res.get("sellers", 0)),
                  "low": int(res.get("low", res["price"]))}
        old = int(v.get("price") or 0)
        if old == v["m"]["p"]:
            return None
        v["price"] = v["m"]["p"]
        return old, v["price"]

    def set_kind(self, name, kind, user=True):
        v = self.items.get(name, {})
        return self.set(name, v.get("price", 0), kind == "valuable", junk=kind == "junk", track=kind == "track", user=user)

    def kind(self, name):
        v = self.items.get(name) or {}
        return "valuable" if v.get("valuable") else "junk" if v.get("junk") else "track" if v.get("track") else "normal"

    def delete(self, name):
        self.items.pop(name, None)

    def add_alias(self, name, alias):
        if name in self.items and alias and alias != name and alias not in self.items[name]["aliases"]:
            self.items[name]["aliases"].append(alias)

    def price(self, name):
        return self.items.get(name, {}).get("price", 0)

    def valuable(self, name):
        return self.items.get(name, {}).get("valuable", False)

    def junk(self, name):
        return self.items.get(name, {}).get("junk", False)

    def track(self, name):
        return self.items.get(name, {}).get("track", False)

    # ---------------------------------------------------- kullanılan (masraf) eşyalar: iksirler
    USES = ("hp", "mp")                                   # can potu / mana potu

    def set_use(self, name, use):
        v = self.items.get(name)
        if v is not None:
            if use in self.USES:
                v["use"] = use
            else:
                v.pop("use", None)

    def use_kinds(self):
        return {n: v["use"] for n, v in self.items.items() if v.get("use") in self.USES}

    def use_vocab(self):
        """[(eşleşecek_yazım, asıl_ad)] — yalnızca 'kullanım' işaretli eşyalar ('Using <ad>' satırları bunlarla eşlenir)"""
        out = []
        for n, v in self.items.items():
            if v.get("use") in self.USES:
                out.append((n, n))
                out += [(a, n) for a in v.get("aliases", [])]
        return out

    def vocab(self):
        """[(eşleşecek_yazım, asıl_ad)] — ad ve takma adları"""
        out = []
        for n, v in self.items.items():
            out.append((n, n))
            out += [(a, n) for a in v.get("aliases", [])]
        return out

    # ---------------------------------------------------- varsayılan liste (güncellemeyle dağıtılır)
    def export_defaults(self):
        """Yazarın listesinden dağıtılacak varsayılan liste (kişisel 'u' işareti olmadan)."""
        return {"v": self.SCHEMA, "items": [
            dict({"name": n, "price": v["price"], "valuable": v["valuable"], "junk": v["junk"], "track": v.get("track", False),
                  "aliases": list(v.get("aliases", []))}, **({"use": v["use"]} if v.get("use") in self.USES else {}))
            for n, v in self.items.items()]}

    def merge_defaults(self, data):
        """Varsayılan listeyi kişisel listeye katar. Dönüş: (eklenen, güncellenen).
        - listede olmayan eşya eklenir;
        - kullanıcının kendisi düzenlemediği ('u' yok) eşyanın fiyatı ve türü güncellenir;
        - kullanıcının düzenlediği eşyaya dokunulmaz; sadece yeni takma adlar (OCR yazımları) eklenir."""
        added = updated = 0
        if not isinstance(data, dict):
            return 0, 0
        known = {a.lower(): n for n, v in self.items.items() for a in [n] + v.get("aliases", [])}
        for it in data.get("items") or []:
            if not isinstance(it, dict) or not it.get("name"):
                continue
            name = re.sub(r"\s+", " ", str(it["name"])).strip()
            al = [a for a in it.get("aliases", []) if isinstance(a, str) and a]
            cur = known.get(name.lower())
            if cur is None:
                nm = self.set(name, it.get("price", 0), it.get("valuable", False), al, junk=it.get("junk", False),
                              track=it.get("track", False), user=False)
                self.set_use(nm, it.get("use"))
                known[name.lower()] = name
                added += 1
                continue
            v = self.items[cur]
            for a in al:                                 # yeni OCR yazımları herkese yarar
                if a.lower() not in known:
                    v["aliases"].append(a)
                    known[a.lower()] = cur
            if not v.get("u"):
                new = (int(it.get("price", 0) or 0), bool(it.get("valuable")), bool(it.get("junk")), bool(it.get("track")))
                if new != (v["price"], v["valuable"], v["junk"], v.get("track", False)):
                    self.set(cur, new[0], new[1], junk=new[2], track=new[3], user=False)
                    updated += 1
        return added, updated


class History(object):
    """Oturum geçmişi (gecmis.json)."""

    def __init__(self, path):
        self.path = path
        self.sessions = []
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, list):
                self.sessions = [s for s in data if isinstance(s, dict) and s.get("id")]
        except (OSError, ValueError):
            pass

    def save(self):
        _atomic_write(self.path, self.sessions)

    def add(self, s):
        self.sessions.append(s)
        self.save()

    def get(self, sid):
        for s in self.sessions:
            if s["id"] == sid:
                return s
        return None

    def rename(self, sid, spot):
        s = self.get(sid)
        if s:
            s["spot"] = spot.strip()
            self.save()

    def delete(self, sid):
        self.sessions = [s for s in self.sessions if s["id"] != sid]
        self.save()

    def spots(self):
        seen = []
        for s in reversed(self.sessions):
            if s.get("spot") and s["spot"] not in seen:
                seen.append(s["spot"])
        return seen

    def by_spot(self):
        agg = collections.OrderedDict()
        for s in self.sessions:
            k = s.get("spot") or "(adsız)"
            a = agg.setdefault(k, {"n": 0, "sec": 0, "coins": 0, "value": 0, "dead": 0, "mobs": 0, "mob_sec": 0})
            a["n"] += 1
            a["sec"] += s.get("duration", 0)
            if s.get("mobs"):                       # 4.9 öncesi oturumlarda mob sayısı yok: hız yalnızca olanlardan
                a["mobs"] += s["mobs"]
                a["mob_sec"] += s.get("duration", 0)
            a["coins"] += s.get("coins", 0)
            a["value"] += s.get("value_main", s.get("value_total", 0))
            a["dead"] += s.get("counts", {}).get("dead", 0)
        return agg

    def spot_avg(self, spot, min_sec=600):
        """Bu spotun geçmiş ortalaması: (kazanç/saat, oturum sayısı). En az min_sec süren oturumlar sayılır."""
        key = (spot or "").strip().casefold()
        val = sec = n = 0
        for s in self.sessions:
            if (s.get("spot") or "").strip().casefold() == key and s.get("duration", 0) >= min_sec:
                val += s.get("value_main", s.get("value_total", 0))
                sec += s["duration"]
                n += 1
        return (val * 3600.0 / sec if sec else 0.0), n


def session_from_snapshot(s, spot, report_base):
    """Durdurulan takipten geçmiş kaydı."""
    dur = max(1, int(s.get("active_sec") or ((s["ended"] or time.time()) - s["started"])))
    counts = collections.Counter()
    for e in s["events"]:
        if len(e) > 3 and (e[3] in ("alarm", "valuable")):
            counts[e[1]] += 1
    return {
        "id": datetime.datetime.fromtimestamp(s["started"]).strftime("%Y%m%d_%H%M%S"),
        "spot": (spot or "").strip(),
        "start": s["started"], "end": s["ended"] or time.time(), "duration": dur,
        "main": s["main"], "coins": s["coins"], "gold_net": s.get("gold_net"),
        "mobs": int(s.get("mobs", 0) or 0),
        "cost_tl": round(float((s.get("cost") or {}).get("tl") or 0), 2), "cost_coin": (s.get("cost") or {}).get("coin"),
        "hammers": int(s.get("hammers", 0) or 0),
        "value_total": s["value_total"], "value_main": s["value"].get(s["main"], s["coins"]),
        "items": {n: dict(c) for n, c in s["items"].items()},
        "counts": dict(counts), "report": report_base or "",
        "hours": s.get("hours") or [],
        "prices": {k: v for k, v in (s.get("prices") or {}).items()},
        "track": sorted(s.get("track") or []),
    }
