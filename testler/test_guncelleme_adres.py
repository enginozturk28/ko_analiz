# -*- coding: utf-8 -*-
"""Güncelleme adresleri (4.17: depo GitHub'a taşındı). Ağ kullanmaz (sunucu taklit edilir); --canli verilirse
GitHub'daki gerçek depoya salt okunur bakar (surum.json + Releases'teki exe'nin ilk baytları).
(1 - 3. bölümlerdeki version.json / LFS adresleri güncelleyicinin ESKİ düzen için tuttuğu yoldur: bu depoda o dosyalar
5.0'dan sonra kaldırıldı, başka depolar öyle kurulmuş olabilir.)"""
import os, io, sys, json, hashlib
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import core, updater

fails = []
GH = "https://github.com/enginozturk28/ko_analiz"
OLD = "https://git.uxidee.com/engin/ko_analiz"


def check(name, ok, extra=""):
    print(("  TAMAM  " if ok else "  HATA   ") + name + (" · " + str(extra)[:260] if extra != "" else ""))
    if not ok:
        fails.append(name)


print("1) adresler")
check("varsayılan depo GitHub", updater.DEFAULT_REPO == GH and core.DEFAULT_CONFIG["update_repo"] == GH)
u = updater.file_urls(GH, "main", "version.json")
check("GitHub: version.json önce raw.githubusercontent.com'dan", u[0] == "https://raw.githubusercontent.com/enginozturk28/ko_analiz/main/version.json"
      and u[1] == GH + "/raw/main/version.json", u)
u = updater.file_urls(GH, "main", "KO_Takip.exe", lfs_first=True)
check("GitHub: exe önce media.githubusercontent.com'dan (LFS)", u[0] == "https://media.githubusercontent.com/media/enginozturk28/ko_analiz/main/KO_Takip.exe"
      and u[1] == GH + "/raw/main/KO_Takip.exe", u)
u = updater.file_urls("https://git.ornek.com/kisi/depo", "main", "version.json")
check("Forgejo/Gitea adresleri değişmedi", u == ["https://git.ornek.com/kisi/depo/raw/branch/main/version.json", "https://git.ornek.com/kisi/depo/media/branch/main/version.json"], u)

print("2) eski adres kayıtlı ayarlar yeni depoya çevrilir")
for v, want in ((OLD, GH), (OLD + ".git", GH), (OLD + "/", GH), ("", GH), ("http://guvensiz.ornek/depo", GH), (GH + ".git", GH),
                ("https://git.ornek.com/kisi/depo", "https://git.ornek.com/kisi/depo")):
    check("güncelleyici: %-44r -> %s" % (v, want), updater.repo_base({"update_repo": v}) == want, updater.repo_base({"update_repo": v}))
for v, want in ((OLD, GH), (OLD + ".git", GH), ("https://git.ornek.com/kisi/depo", "https://git.ornek.com/kisi/depo")):
    cfg = dict(core.DEFAULT_CONFIG, update_repo=v)
    check("ayarlar:      %-44r -> %s" % (v, want), core.normalize_config(cfg)["update_repo"] == want, cfg["update_repo"])

print("3) taklit GitHub sunucusuyla denetim ve indirme")
exe = b"MZ" + bytes(range(256)) * 400
info = {"version": "9.9", "exe": "KO_Takip.exe", "size": len(exe), "sha256": hashlib.sha256(exe).hexdigest(), "notes": "sınama"}
seen = []


class Resp(io.BytesIO):
    headers = {}

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


def fake_open(url, timeout=20):
    seen.append(url)
    base = url.split("?")[0]
    if base == "https://raw.githubusercontent.com/enginozturk28/ko_analiz/main/version.json":
        return Resp(json.dumps(info).encode("utf-8"))
    if base == "https://media.githubusercontent.com/media/enginozturk28/ko_analiz/main/KO_Takip.exe":
        return Resp(exe)
    if base == "https://raw.githubusercontent.com/enginozturk28/ko_analiz/main/KO_Takip.exe":
        return Resp(b"version https://git-lfs.github.com/spec/v1\noid sha256:abc\nsize 1\n")
    raise updater.urllib.error.HTTPError(url, 404, "yok", {}, None)


real_open = updater._open
updater._open = fake_open
r = updater.check({"update_repo": OLD}, "4.16")                 # ayarda ESKİ adres yazsa da GitHub'a bakılır
check("eski adresli ayarla denetim GitHub'a gider, yeni sürümü görür", r.get("ok") and r.get("available") and r["version"] == "9.9" and r["base"] == GH
      and all("uxidee" not in s for s in seen), (r, seen[:2]))
import tempfile, os
d = tempfile.mkdtemp(prefix="kt_gunc_")
p = updater.download(r, d)
check("exe LFS adresinden indirildi ve özeti doğrulandı", os.path.basename(p) == "KO_Takip.yeni.exe" and open(p, "rb").read() == exe)
updater._open = real_open

if "--canli" in sys.argv:
    print("4) GitHub'daki gerçek depo (salt okunur)")
    r = updater.check({}, "0.1")
    check("sürüm bilgisi okunuyor (surum.json)", r.get("ok") is True and r.get("manifest") == "surum.json",
          r if not r.get("ok") else "v%s · %s bayt · sha256 %s… · %s" % (r["version"], r["size"], r["sha256"][:12], r.get("manifest")))
    if r.get("ok"):
        ok, why = False, ""
        for url in updater.exe_urls(r):
            try:
                with updater._open(url, 30) as resp:
                    head = resp.read(4096)
                    total = int(resp.headers.get("Content-Length") or 0)
                if head.startswith(b"MZ"):
                    ok, why = True, "%s · Content-Length %d (surum.json: %d)" % (url.split("/")[2], total, r["size"])
                    check("exe adresi gerçek dosyayı veriyor (ilk baytlar 'MZ', boyut tutuyor)", total in (0, r["size"]), why)
                    break
                why = "%s: %r" % (url.split("/")[2], head[:40])
            except Exception as e:
                why = "%s: %s" % (url.split("/")[2], updater._friendly(e))
        if not ok:
            check("exe adresi gerçek dosyayı veriyor", False, why)

print("\nSONUÇ:", "TAMAM" if not fails else "HATA (%d): %s" % (len(fails), "; ".join(fails)))
sys.exit(1 if fails else 0)
