# -*- coding: utf-8 -*-
"""KO Takip — bütün testleri çalıştırır.

    python testler/calistir.py            hepsi
    python testler/calistir.py karakter   adında 'karakter' geçenler
    python testler/calistir.py --hizli    uzun sürenler (gerçek görüntü taramaları) hariç

Her test ayrı süreçte çalışır (biri çökerse diğerleri etkilenmez). Çalışan uygulamaya ve kişisel dosyalara dokunulmaz.
Çıkış kodu: hepsi geçtiyse 0."""
import os, sys, glob, time, subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
UZUN = ("test_gercek_goruntu.py", "test_cozunurluk.py", "test_rakam_gercek.py",
        "test_olcek100_gercek.py")                                                  # --hizli ile atlananlar (gerçek görüntü taramaları)


def main(argv):
    hizli = "--hizli" in argv
    desen = [a for a in argv if not a.startswith("--")]
    files = sorted(glob.glob(os.path.join(HERE, "test_*.py")))
    if desen:
        files = [f for f in files if any(d in os.path.basename(f) for d in desen)]
    if hizli:
        files = [f for f in files if os.path.basename(f) not in UZUN]
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8")
    res, t_all = [], time.time()
    for f in files:
        name = os.path.basename(f)
        t0 = time.time()
        try:
            p = subprocess.run([sys.executable, f], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=900)
            out, rc = p.stdout.decode("utf-8", "replace"), p.returncode
        except subprocess.TimeoutExpired:
            out, rc = "ZAMAN AŞIMI (15 dk)", 124
        lines = out.strip().splitlines()
        bad = [l for l in lines if l.lstrip().startswith("HATA")]
        skip = sum(1 for l in lines if l.lstrip().startswith("ATLANDI"))
        ok = sum(1 for l in lines if l.lstrip().startswith("TAMAM"))
        res.append((name, rc, ok, len(bad), skip, time.time() - t0))
        print("%-34s %s  %3d denetim%s  %5.1f sn" % (name, "TAMAM" if rc == 0 else "HATA ", ok + len(bad),
                                                     "  (%d bölüm atlandı)" % skip if skip else "", time.time() - t0), flush=True)
        if rc != 0:
            for l in (bad or lines[-12:])[:15]:
                print("      " + l[:300])
    fails = [r for r in res if r[1] != 0]
    print("\n%d test dosyası · %d denetim · %s · %.0f sn" % (
        len(res), sum(r[2] + r[3] for r in res), "HEPSİ GEÇTİ" if not fails else "%d DOSYADA HATA: %s" % (
            len(fails), ", ".join(r[0] for r in fails)), time.time() - t_all))
    return 1 if fails or not res else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
