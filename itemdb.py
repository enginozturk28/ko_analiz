# -*- coding: utf-8 -*-
"""Eşya listesi (fiyat, tür, takma adlar) ve oturum geçmişi; ikisi de JSON dosyasında."""
import os, re, json, time, copy, collections, datetime

import safeio

KINDS = ("normal", "valuable", "track", "junk")
KIND_LABELS = {"normal": "Normal", "valuable": "Değerli", "track": "Kazanç dışı", "junk": "Değersiz"}


def _atomic_write(path, data):
    """Eşya listesi / geçmiş: diske zorlanarak yazılır, bir önceki sürüm '<dosya>.onceki' olarak kalır (bkz. safeio)."""
    safeio.write(path, json.dumps(data, ensure_ascii=False, indent=1), keep=True)


def _items_doc(raw):
    d = json.loads(raw)
    if not (isinstance(d, dict) and isinstance(d.get("items"), list)):
        raise ValueError("eşya listesinin biçimi tanınmadı")
    return d


def _history_doc(raw):
    d = json.loads(raw)
    if not isinstance(d, list):
        raise ValueError("geçmişin biçimi tanınmadı")
    return d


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


GRADE_RE = re.compile(r"^(.*?)\s*\(\+\s*(\d{1,2})\s*\)$")
MAX_GRADE = 15
EXTRA_KEYS = ("m", "mx", "use", "lv", "ml", "ng", "bg", "np", "st")    # set() ile yeniden yazılırken korunan ek alanlar


def split_grade(label):
    """'Raptor (+7)' -> ('Raptor', 7). '+' eki yoksa (ad, None)."""
    s = re.sub(r"\s+", " ", str(label or "")).strip()
    m = GRADE_RE.match(s)
    if m and m.group(1).strip() and int(m.group(2)) <= MAX_GRADE:
        return m.group(1).strip(), int(m.group(2))
    return s, None


def grade_label(base, level, bg=1):
    """Bir eşyanın + seviyeli adı. Eşyanın varsayılan seviyesinin (bg: çoğu eşyada +1, takılarda +0) eki yazılmaz
    ('Raptor'); diğerleri 'Raptor (+7)'."""
    return base if level is None or int(level) == bg else "%s (+%d)" % (base, int(level))


class ItemDB(object):
    """{ad: {"price": int, "valuable": bool, "junk": bool, "track": bool, "aliases": [OCR yazımları], "u": 0/1}}

    + SEVİYESİ (4.16): oyunun mesajında eşyanın + seviyesi yazmaz; her drop eşyanın VARSAYILAN seviyesinde sayılır ve
    'price' o seviyenin fiyatıdır. Varsayılan seviye "bg": çoğu eşyada +1 (alan yoksa +1), takılarda +0 (pazarda +0'ın
    adında ek yoktur: 'Kekuri Ring'; yükseltilmişi 'Kekuri Ring (+1)'). "bg" pazardan kendiliğinden öğrenilir (düz adlı
    ilanı olan dereceli eşya = +0) ya da eşya penceresinden seçilir.
    Kullanıcı bir dropu farklı seviyeyle işaretlerse o drop 'Ad (+N)' etiketiyle sayılır (tracker.set_grade). Bu etiket
    listede ayrı bir eşya DEĞİLDİR: türü asıl eşyanınkidir, fiyatı "lv": {"N": fiyat} içindeki seviye fiyatıdır
    (tanımlı değilse varsayılan seviyenin fiyatı). "ml": {"N": piyasa bilgisi} seviye fiyatı piyasadan geldiyse;
    "ng": 1 = eşyanın pazarda hiç + eki yok (ör. Blessed Upgrade Scroll).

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
        # Dosya var ama okunamıyorsa bir önceki sağlam sürüm kullanılır (bkz. safeio); 4.19'a kadar bu durumda yerleşik
        # listeye dönülüyor ve fiyatları / türleri elle girilmiş liste ilk kayıtta eziliyordu.
        data = safeio.load(path, _items_doc)[0] if path else None
        if isinstance(data, dict) and isinstance(data.get("items"), list):
            old = int(data.get("v", 1) or 1) < cls.SCHEMA
            for it in data["items"]:
                if isinstance(it, dict) and it.get("name"):
                    # 4.3 öncesi listede 'u' işareti yoktu: fiyatı/türü elle girilmiş her eşya kullanıcının sayılır
                    u = it.get("u", 1 if old and (it.get("price") or it.get("valuable") or it.get("junk")) else 0)
                    nm = db.set(it["name"], it.get("price", 0), it.get("valuable", False), it.get("aliases", []),
                                junk=it.get("junk", False), track=it.get("track", False), user=bool(u))
                    for k in EXTRA_KEYS:                   # piyasa bilgisi / 'piyasadan güncelleme' / kullanım / + seviyeleri
                        if k in it:
                            db.items[nm][k] = it[k]
                    if "lv" in it:
                        db.set_levels(nm, it["lv"])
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
        for k in EXTRA_KEYS:                               # piyasa alanları, kullanım türü ve + seviyeleri düzenlemede kaybolmasın
            if prev and k in prev:
                self.items[name][k] = prev[k]
        return name

    # ---------------------------------------------------- + seviyesi
    def resolve(self, label):
        """Etiket -> (listedeki asıl ad, + seviyesi | None). 'Raptor (+7)' listede kendi adıyla yoksa 'Raptor'un 7.
        seviyesidir; listede olmayan / eki olmayan etiket olduğu gibi döner."""
        if label in self.items:
            return label, None
        base, lv = split_grade(label)
        if lv is not None and base in self.items:
            return base, lv
        return label, None

    def base_grade(self, name):
        """Eşyanın varsayılan (işaretsiz dropun sayıldığı) + seviyesi: 0 (takılar) ya da 1."""
        return 0 if (self.items.get(name) or {}).get("bg") == 0 else 1

    def set_base_grade(self, name, bg):
        """Varsayılan seviyeyi seçer (0 / 1). O seviye artık 'price' alanıdır: seviye fiyatlarındaki karşılığı silinir."""
        v = self.items.get(name)
        if v is None or bg not in (0, 1):
            return
        v["bg"] = bg
        for f in ("lv", "ml"):
            if f in v:
                v[f].pop(str(bg), None)
                if not v[f]:
                    del v[f]

    def set_levels(self, name, levels):
        """+ seviyesi fiyatları: {seviye: fiyat}. Varsayılan seviye 'price' alanıdır; 0 / boş fiyat = tanımsız (silinir)."""
        v = self.items.get(name)
        if v is None:
            return
        out, bg = {}, self.base_grade(name)
        for k, p in (levels or {}).items() if isinstance(levels, dict) else ():
            try:
                k, p = int(k), int(p)
            except (TypeError, ValueError):
                continue
            if 0 <= k <= MAX_GRADE and k != bg and p > 0:
                out[str(k)] = p
        if out:
            v["lv"] = out
        else:
            v.pop("lv", None)
        for k in [k for k in (v.get("ml") or {}) if k not in out and (v["ml"][k] or {}).get("p")]:
            del v["ml"][k]                               # fiyatı silinen seviyenin piyasa bilgisi de kalmasın
        if "ml" in v and not v["ml"]:
            del v["ml"]

    def level_price(self, label):
        """'Ad (+N)' için TANIMLI seviye fiyatı; tanımlı değilse (ya da N varsayılan seviyeyse) None: o zaman 'price'."""
        base, lv = self.resolve(label)
        if lv is None or lv == self.base_grade(base):
            return None
        p = ((self.items.get(base) or {}).get("lv") or {}).get(str(lv))
        return int(p) if p else None

    def price_table(self):
        """{etiket: fiyat}: eşyalar ve fiyatı tanımlı + seviyeleri ('Ad (+N)')."""
        out = {}
        for n, v in self.items.items():
            if v.get("price"):
                out[n] = v["price"]
            for k, p in (v.get("lv") or {}).items():
                if p:
                    out["%s (+%d)" % (n, int(k))] = int(p)
        return out

    # ---------------------------------------------------- piyasa fiyatı (market.py)
    def market_names(self, only=None):
        """Fiyatı piyasadan güncellenecek etiketler: 'değerli' eşyalar ('mx' işaretliler hariç) ve bunların kullanılan
        + seviyeleri ('Ad (+N)'). only: yalnızca bu eşya."""
        out = []
        for n, v in self.items.items():
            if v.get("valuable") and not v.get("mx") and (only is None or n == only):
                out.append(n)
                if not v.get("ng"):
                    ks, bg = set(v.get("lv") or {}) | set(v.get("ml") or {}), self.base_grade(n)
                    out += ["%s (+%d)" % (n, k) for k in sorted(int(k) for k in ks if str(k).isdigit()) if k != bg]
        return out

    def base_grades(self):
        """{ad: 0 | 1 | None}: piyasa sorgusu için varsayılan seviyeler (None = henüz bilinmiyor, pazardan öğrenilir)."""
        return {n: v.get("bg") for n, v in self.items.items() if v.get("valuable")}

    def want_level(self, name, level):
        """Bir dropa işaretlenen seviyenin fiyatı da piyasadan sorulsun (değerli eşyada)."""
        v = self.items.get(name)
        if v is not None and level is not None and int(level) != self.base_grade(name):
            v.setdefault("ml", {}).setdefault(str(int(level)), {})

    @staticmethod
    def _minfo(res, now):
        m = {"p": int(res["price"]), "t": int(now), "n": int(res.get("count", 0)), "s": int(res.get("sellers", 0)),
             "low": int(res.get("low", res["price"]))}
        if res.get("stale"):                             # servis tazeleyemedi: eldeki ESKİ fiyat (arayüzde işaretlenir)
            m.update(st=1, u=str(res.get("updated") or "")[:16])
        return m

    def set_market(self, label, res, now):
        """Piyasa sorgusunun sonucunu işler (label: 'Ad' ya da 'Ad (+N)'). Dönüş: (eski fiyat, yeni fiyat) fiyat
        değiştiyse, yoksa None."""
        name, lv = self.resolve(label)
        v = self.items.get(name)
        if v is None:
            return None
        if res.get("base") == 0 and res.get("form") == "plus" and "bg" not in v and lv is None:
            self.set_base_grade(name, 0)                 # pazarda düz adlı (+0) ilanı olan dereceli eşya: takı; varsayılan +0
        if lv is not None and lv != self.base_grade(name):   # bir + seviyesinin fiyatı
            key = str(lv)
            ml = v.setdefault("ml", {})
            if not res.get("ok"):
                ml[key] = dict(ml.get(key) or {}, t=int(now), err=str(res.get("error", ""))[:120])
                return None
            ml[key] = self._minfo(res, now)
            old = int((v.get("lv") or {}).get(key) or 0)
            v.setdefault("lv", {})[key] = ml[key]["p"]
            return None if old == ml[key]["p"] else (old, ml[key]["p"])
        if res.get("form") == "plain":                   # pazarda bu eşyanın + eki yok (ör. Blessed Upgrade Scroll)
            v["ng"] = 1
        elif res.get("form") == "plus":
            v.pop("ng", None)
        if not res.get("ok"):
            v["m"] = dict(v.get("m") or {}, t=int(now), err=str(res.get("error", ""))[:120])
            return None
        v["m"] = self._minfo(res, now)
        if res.get("grades"):
            v["m"]["g"] = [int(g) for g in res["grades"]][:16]     # pazarda ilanı olan + seviyeleri (0 = düz ad)
        if res.get("base") in (0, 1) and res.get("form") == "plus":
            v["m"]["b"] = res["base"]                              # bu fiyat hangi seviyenin (arayüzde gösterilir)
        old = int(v.get("price") or 0)
        if old == v["m"]["p"]:
            return None
        v["price"] = v["m"]["p"]
        return old, v["price"]

    def set_kind(self, name, kind, user=True):
        v = self.items.get(name, {})
        return self.set(name, v.get("price", 0), kind == "valuable", junk=kind == "junk", track=kind == "track", user=user)

    def _base(self, label):
        return self.items.get(self.resolve(label)[0]) or {}

    def kind(self, name):
        v = self._base(name)
        return "valuable" if v.get("valuable") else "junk" if v.get("junk") else "track" if v.get("track") else "normal"

    def delete(self, name):
        self.items.pop(name, None)

    def add_alias(self, name, alias):
        if name in self.items and alias and alias != name and alias not in self.items[name]["aliases"]:
            self.items[name]["aliases"].append(alias)

    def price(self, name):
        """Birim fiyat. 'Ad (+N)' için tanımlı seviye fiyatı; tanımlı değilse +1 fiyatı."""
        v = self.items.get(name)
        if v is not None:
            return v.get("price", 0)
        p = self.level_price(name)
        return p if p is not None else self._base(name).get("price", 0)

    def valuable(self, name):
        return self._base(name).get("valuable", False)

    def junk(self, name):
        return self._base(name).get("junk", False)

    def track(self, name):
        return self._base(name).get("track", False)

    # ---------------------------------------------------- kullanılan (masraf) eşyalar: iksirler
    USES = ("hp", "mp")                                   # can potu / mana potu

    def set_use(self, name, use):
        v = self.items.get(name)
        if v is not None:
            if use in self.USES:
                v["use"] = use
            else:
                v.pop("use", None)

    # Oyundaki standart iksirler (5.1): Eşyalar'da 'Kullanım' işaretlenmemiş olsa da 'Using <ad>' satırından tanınır.
    # Fiyat yine Eşyalar'daki birim fiyattır: listede yoksa / fiyatsızsa adet sayılır, masrafa 0 yazılır ve Masraf
    # penceresi 'fiyatı yok' diye gösterir. Listedeki aynı adlı eşya (büyük / küçük harf fark etmez) ve oradaki
    # 'Kullanım' işareti önceliklidir.
    POTIONS = (("Water of life", "hp"), ("Water of love", "hp"), ("Water of grace", "hp"), ("Water of favors", "hp"),
               ("Potion of spirit", "mp"), ("Potion of intelligence", "mp"), ("Potion of sagacity", "mp"),
               ("Potion of wisdom", "mp"), ("Potion of soul", "mp"))

    def use_kinds(self):
        """{asıl_ad: "hp" | "mp"} — Eşyalar'da 'Kullanım' işaretli eşyalar + yerleşik iksirler (bkz. POTIONS)."""
        out = {n: v["use"] for n, v in self.items.items() if v.get("use") in self.USES}
        low = {n.lower(): n for n in self.items}
        for name, kind in self.POTIONS:
            out.setdefault(low.get(name.lower(), name), kind)
        return out

    def use_vocab(self):
        """[(eşleşecek_yazım, asıl_ad)] — 'Using <ad>' satırları yalnızca bunlarla eşlenir (bkz. use_kinds)"""
        out = []
        for n in self.use_kinds():
            out.append((n, n))
            out += [(a, n) for a in (self.items.get(n) or {}).get("aliases", [])]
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
                  "aliases": list(v.get("aliases", []))}, **({"use": v["use"]} if v.get("use") in self.USES else {}),
                 **({"lv": dict(v["lv"])} if v.get("lv") else {}), **({"bg": v["bg"]} if v.get("bg") in (0, 1) else {}))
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
                self.set_base_grade(nm, it.get("bg"))
                self.set_levels(nm, it.get("lv"))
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
                lv_new = {str(k): int(p) for k, p in (it.get("lv") or {}).items() if str(k).isdigit() and p} \
                    if isinstance(it.get("lv"), dict) else {}
                if new != (v["price"], v["valuable"], v["junk"], v.get("track", False)):
                    self.set(cur, new[0], new[1], junk=new[2], track=new[3], user=False)
                    updated += 1
                if "bg" not in self.items[cur] and it.get("bg") in (0, 1):
                    self.set_base_grade(cur, it["bg"])   # varsayılan seviye (takılar +0)
                if lv_new and lv_new != (self.items[cur].get("lv") or {}) and not self.items[cur].get("ml"):
                    self.set_levels(cur, lv_new)         # varsayılan listeyle gelen + seviyesi fiyatları (NPC fiyatları)
        return added, updated


class History(object):
    """Oturum geçmişi (gecmis.json)."""

    def __init__(self, path):
        self.path = path
        self.sessions = []
        # Dosya var ama okunamıyorsa bir önceki sağlam sürüm kullanılır (bkz. safeio); 4.19'a kadar bu durumda geçmiş boş
        # açılıyor ve ilk oturum kaydında bütün eski oturumların üzerine yazılıyordu.
        data = safeio.load(path, _history_doc)[0] if path else None
        if isinstance(data, list):
            self.sessions = [s for s in data if isinstance(s, dict) and s.get("id")]

    def save(self):
        _atomic_write(self.path, self.sessions)

    def add(self, s):
        self.sessions.append(s)
        self.save()

    def put(self, s):
        """Oturumu yazar; aynı kimlikli eski kayıt varsa onun yerine (TEK disk yazımıyla). Yazım başarısız olursa kayıt
        bellekte kalır: sonraki başarılı yazımda diske gider (5.3.1; önce sil + ekle iki ayrı yazımdı)."""
        self.sessions = [x for x in self.sessions if x["id"] != s["id"]] + [s]
        self.save()

    def get(self, sid):
        for s in self.sessions:
            if s["id"] == sid:
                return s
        return None

    def flag(self, sid, nf):
        """5.3: oturum 'filtresiz farm' (toplama filtresi kapalıyken yapıldı: bütün droplar göründü) diye işaretlenir."""
        s = self.get(sid)
        if s:
            if nf:
                s["nf"] = True
            else:
                s.pop("nf", None)
            self.save()
        return bool(s)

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
            a = agg.setdefault(k, {"n": 0, "sec": 0, "coins": 0, "value": 0, "dead": 0, "mobs": 0, "mob_sec": 0,
                                   "drops": collections.Counter()})
            a["n"] += 1
            a["sec"] += s.get("duration", 0)
            if s.get("mobs"):                       # 4.9 öncesi oturumlarda mob sayısı yok: hız yalnızca olanlardan
                a["mobs"] += s["mobs"]
                a["mob_sec"] += s.get("duration", 0)
                for c in (s.get("items") or {}).values():      # 5.1: düşme oranı (mob sayısı bilinen oturumların dropları)
                    for label, n in (c or {}).items():
                        a["drops"][label] += int(n or 0)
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
        "value_total": s["value_total"], "value_main": s.get("value_me", s["value"].get(s["main"], s["coins"])),
        "items": {n: dict(c) for n, c in s["items"].items()},
        # 5.3: kendi karakterinin 'Değersiz' işaretli dropları (items'ta yoktur; toplama eşiği hesabı için: çantayı doldurur)
        "junk": {k: int(v) for k, v in (s.get("junk_me") or {}).items()},
        "counts": dict(counts), "report": report_base or "",
        "hours": s.get("hours") or [],
        "prices": {k: v for k, v in (s.get("prices") or {}).items()},
        "track": sorted(s.get("track") or []),
    }
