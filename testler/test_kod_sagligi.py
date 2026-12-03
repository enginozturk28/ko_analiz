# -*- coding: utf-8 -*-
"""Kodun bütünlüğü: derlenme, tanımsız adlar, modül bağımlılıkları, arayüz <-> sunucu <-> ayarlar tutarlılığı.

Yeniden düzenleme (dosya bölme, ad değiştirme) sırasında sessizce kırılan şeyleri yakalar. Örnek: 4.18'de ko_takip.py
ikiye bölünürken klasik arayüzde kullanılan 'ctypes' içe aktarması öbür dosyada kaldı; hata try/except içinde olduğu
için yalnızca 'görev çubuğu yanıp sönmüyor' diye fark edilecekti. Çalışan uygulamaya dokunmaz, pencere açmaz."""
import os, re, io, ast, sys, glob, json, builtins, shutil, subprocess
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ortak import Sayac, KOK

s_ = Sayac()
PY = sorted(glob.glob(os.path.join(KOK, "*.py")))
oku = lambda p: io.open(p, encoding="utf-8").read()

print("1) bütün modüller derlenir; tanımsız ad yok")
B = set(dir(builtins)) | {"__file__", "__name__"}
for p in PY:
    name = os.path.basename(p)
    try:
        tree = ast.parse(oku(p))
    except SyntaxError as e:
        s_("%s derlenir" % name, False, e)
        continue
    defined = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            defined.add(node.name)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            a = node.args
            defined.update(x.arg for x in a.args + a.kwonlyargs + a.posonlyargs)
            defined.update(x.arg for x in (a.vararg, a.kwarg) if x)
        elif isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
            defined.add(node.id)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            defined.update((x.asname or x.name).split(".")[0] for x in node.names)
        elif isinstance(node, ast.ExceptHandler) and node.name:
            defined.add(node.name)
    bad = sorted({(n.id, n.lineno) for n in ast.walk(tree) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)
                  and n.id not in defined and n.id not in B}, key=lambda x: x[1])
    s_("%s: tanımsız ad yok" % name, not bad, bad[:8])

print("2) modül bağımlılıkları")
code = ("import sys; sys.path.insert(0, %r); sys.dont_write_bytecode = True\n"
        "import runtime, engine, webserver, shell\n"
        "print('TK' if 'tkinter' in sys.modules else 'tk-yok')\n" % KOK)
r = subprocess.run([sys.executable, "-c", code], stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=120)
out = r.stdout.decode("utf-8", "replace")
s_("yeni arayüzün modülleri (runtime, engine, webserver, shell) içe aktarılır", r.returncode == 0, r.stderr.decode("utf-8", "replace")[-400:])
s_("arayüzün modülleri tkinter'ı yüklemez (pencere açan kod yalnızca overlay.py'dedir)", "tk-yok" in out, out)
s_("eski tkinter arayüzü kaldırıldı: dosyaları yok, hiçbir modül onu içe aktarmıyor, 'ui' ayarı yok",
   not os.path.exists(os.path.join(KOK, "ko_takip.py")) and not os.path.exists(os.path.join(KOK, "ui.py"))
   and not any(re.search(r"^\s*(import|from)\s+(ko_takip|ui)\b", oku(os.path.join(KOK, f)), re.M) for f in os.listdir(KOK) if f.endswith(".py"))
   and "ui" not in __import__("core").DEFAULT_CONFIG)

print("3) arayüz <-> sunucu <-> ayarlar")
import core
js = oku(os.path.join(KOK, "webui", "app.js"))
srv = oku(os.path.join(KOK, "webserver.py"))
handled = set(re.findall(r'a == "([a-z_]+)"', srv))
for grp in re.findall(r'a in \(([^)]*)\)', srv):
    handled.update(re.findall(r'"([a-z_]+)"', grp))
used = set(re.findall(r"""act\(\s*['"]([a-z_]+)['"]""", js)) | set(re.findall(r"""a:\s*['"]([a-z_]+)['"]""", js))
s_("arayüzün gönderdiği her komutu sunucu tanır", used and used <= handled, sorted(used - handled))
m = re.search(r"const SET = \[(.*?)\n\];", js, re.S)
keys = set(re.findall(r"\[\s*'([a-z_0-9]+)'\s*,\s*'[^']*'\s*,\s*'[^']*'\s*,\s*'(?:bool|int|text|pass|sel|multi)'", m.group(1))) if m else set()
s_("Ayarlar sayfasındaki her alan geçerli bir ayar anahtarıdır (%d alan)" % len(keys), len(keys) > 40 and keys <= set(core.DEFAULT_CONFIG), sorted(keys - set(core.DEFAULT_CONFIG)))
ints = set(re.findall(r"\[\s*'([a-z_0-9]+)'\s*,\s*'[^']*'\s*,\s*'[^']*'\s*,\s*'int'", m.group(1))) if m else set()
s_("sayı alanlarının varsayılanı sayıdır", all(isinstance(core.DEFAULT_CONFIG[k], int) and not isinstance(core.DEFAULT_CONFIG[k], bool) for k in ints if k in core.DEFAULT_CONFIG),
   [k for k in ints if k in core.DEFAULT_CONFIG and not isinstance(core.DEFAULT_CONFIG[k], int)])
s_("her bölgenin adı ve varsayılan kutusu var", set(core.REGION_NAMES) == set(core.DEFAULT_CONFIG["regions"]), set(core.REGION_NAMES) ^ set(core.DEFAULT_CONFIG["regions"]))
c = core.normalize_config(json.loads(json.dumps(core.DEFAULT_CONFIG)))
s_("varsayılan ayarlar doğrulamadan değişmeden geçer", c == core.DEFAULT_CONFIG, [k for k in c if c[k] != core.DEFAULT_CONFIG.get(k)])
for bad, want in (([1920], []), ("1920x1080", []), ([1920, 1080.5], []), ([100, 100], []), ([2560, 1440], [2560, 1440]), ([True, 1080], [])):
    c = core.normalize_config(dict(json.loads(json.dumps(core.DEFAULT_CONFIG)), regions_size=bad))
    s_("regions_size %r -> %r" % (bad, want), c["regions_size"] == want, c["regions_size"])

print("4) arayüz betiği")
node = shutil.which("node")
if node:
    r = subprocess.run([node, "--check", os.path.join(KOK, "webui", "app.js")], stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)
    s_("app.js sözdizimi (node --check)", r.returncode == 0, r.stderr.decode("utf-8", "replace")[-300:])
else:
    s_.atla("node yok: app.js sözdizimi denetlenmedi")
html = oku(os.path.join(KOK, "webui", "index.html"))
s_("index.html betiği ve biçemi yükler", "app.js" in html and "app.css" in html)

print("5) sürüm ve belgeler")
s_("sürüm 'N.N' biçiminde", re.match(r"^\d+\.\d+(\.\d+)?$", core.VERSION) is not None, core.VERSION)
ob = oku(os.path.join(KOK, "OKU_BENI.txt"))
s_("OKU_BENI.txt bu sürümü anlatıyor (başlıkta v%s)" % core.VERSION, ("v%s" % core.VERSION) in ob[:400], ob[:120])
eski = next((x for x in re.finditer(r"^(\d+\.\d+(?:\.\d+)?) ", ob, re.M) if x.group(1) != core.VERSION), None)
top = ob[:eski.start()] if eski else ob                      # yalnızca bu sürümün bölümleri (ilk eski sürüm başlığına kadar)
satir = len(top.splitlines())
s_("bu sürümün bölümü var (%d satır)" % satir, satir > 10 and ("%s " % core.VERSION) in top, top[:80])
longs = [l for l in top.splitlines() if len(l) > 120]
s_("OKU_BENI.txt'nin bu sürüme ait bölümünde satırlar 120 karakteri geçmez ve yalın ASCII'dir", not longs and all(ord(ch) < 128 for ch in top),
   (longs[:2], sorted({ch for ch in top if ord(ch) >= 128})[:10]))
spec = oku(os.path.join(KOK, "KO_Takip.spec"))
s_("derleme tarifi (KO_Takip.spec) runtime modülünü içerir", '"runtime"' in spec)
s_.bitir()
