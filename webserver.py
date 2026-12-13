# -*- coding: utf-8 -*-
"""KO Takip — yeni arayüzün yerel sunucusu.

Yalnızca bu bilgisayardan (127.0.0.1) erişilir; her istek, uygulama açılırken üretilen rastgele anahtarı taşımalıdır
(başka bir site ya da program arayüzün komutlarını çağıramasın). Arayüz dosyaları 'webui' klasöründedir."""
import os, re, json, html, time, secrets, threading, traceback, urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import core
import runtime as kt

WEB_DIR = os.path.join(core.RES_DIR, "webui")
if not os.path.isdir(WEB_DIR):
    WEB_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "webui")
MIME = {".html": "text/html; charset=utf-8", ".js": "application/javascript; charset=utf-8",
        ".css": "text/css; charset=utf-8", ".ico": "image/x-icon", ".svg": "image/svg+xml", ".png": "image/png",
        ".woff2": "font/woff2"}


class Server(object):
    def __init__(self, engine, port=0):
        self.engine = engine
        self.token = secrets.token_urlsafe(18)
        srv = self

        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            # ---------------------------------------------------------- yanıtlar
            def _send(self, code, body=b"", ctype="application/json; charset=utf-8", extra=None):
                if isinstance(body, str):
                    body = body.encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "max-age=86400" if ctype == "font/woff2" else "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                for k, v in (extra or {}).items():
                    self.send_header(k, v)
                self.end_headers()
                try:
                    self.wfile.write(body)
                except Exception:
                    pass

            def _json(self, obj, code=200):
                self._send(code, json.dumps(obj, ensure_ascii=False, default=str))

            def _ok(self):
                host = (self.headers.get("Host") or "").split(":")[0]
                if host not in ("127.0.0.1", "localhost"):
                    return False
                q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                key = self.headers.get("X-KT") or (q.get("k") or [""])[0]
                return secrets.compare_digest(key, srv.token)

            # ---------------------------------------------------------- GET
            def do_GET(self):
                u = urllib.parse.urlparse(self.path)
                q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
                p = u.path
                try:
                    if not p.startswith("/api/"):
                        return self._static(p)
                    if not self._ok():
                        return self._json({"error": "yetkisiz"}, 403)
                    e = srv.engine
                    if p == "/api/state":
                        iv = q.get("iv")
                        return self._json(e.state(q.get("w") or "main", int(iv) if iv and iv.lstrip("-").isdigit() else None,
                                                  int(q.get("ev") or 0)))
                    if p == "/api/items":
                        return self._json(e.items_list())
                    if p == "/api/history":
                        return self._json(e.history_list())
                    if p == "/api/loot":                     # 5.3: toplama fiyat eşiği önerisi (spot)
                        return self._json(e.loot_suggest(q.get("spot") or ""))
                    if p == "/api/config":
                        return self._json(e.config())
                    if p == "/api/setup":
                        return self._json(e.setup_info())
                    if p == "/api/frame.jpg":
                        j = e.setup_frame_jpeg()
                        return self._send(200, j, "image/jpeg") if j else self._send(404, b"", "text/plain")
                    if p == "/api/shot":
                        return self._file(os.path.join(kt.SHOT_DIR, os.path.basename(q.get("f") or "")), "image/jpeg")
                    if p == "/api/report":
                        path = e.report_path(q.get("id") or None)
                        return self._report(path) if path else self._send(404, "Rapor bulunamadı", "text/plain; charset=utf-8")
                    if p == "/api/report_text":
                        return self._json({"text": e.last_report[0] if e.last_report else "",
                                           "sum": e.report_summary() if e.last_report else None,
                                           "name": os.path.basename(e.last_report[1]) if e.last_report else ""})
                    return self._json({"error": "bilinmeyen adres"}, 404)
                except Exception:
                    kt.log_error("sunucu", traceback.format_exc())
                    self._json({"error": "sunucu hatası"}, 500)

            def _static(self, p):
                name = "index.html" if p in ("/", "") else os.path.basename(p)
                if name == "favicon.ico":
                    for d in (core.RES_DIR, kt.APP_DIR):
                        if os.path.exists(os.path.join(d, "ikon.ico")):
                            return self._file(os.path.join(d, "ikon.ico"), MIME[".ico"])
                    return self._send(404)
                path = os.path.join(WEB_DIR, name)
                ext = os.path.splitext(name)[1].lower()
                if ext not in MIME or not os.path.isfile(path):
                    return self._send(404, "bulunamadı", "text/plain; charset=utf-8")
                if name == "index.html" and "w=kucuk" in self.path:
                    with open(path, encoding="utf-8") as f:
                        return self._send(200, f.read().replace("<title>KO Takip</title>", "<title>KO Takip küçük</title>"),
                                          MIME[ext])
                self._file(path, MIME[ext])

            def _report(self, path):
                """Html rapor, uygulamanın içinde gösterilmek üzere. Dosyadaki olay görüntüleri rapor klasörüne göre
                yazılıdır ('Goruntuler/ad.jpg'); sunucudan okununca açılmadıkları için /api/shot adresine çevrilir."""
                try:
                    with open(path, encoding="utf-8") as f:
                        text = f.read()
                except (OSError, ValueError):
                    return self._send(404, "Rapor okunamadı", "text/plain; charset=utf-8")
                key = urllib.parse.quote(srv.token)
                text = re.sub(r"\b(href|src)='(?:\./)?Goruntuler/([^'/]+)'", lambda m: "%s='/api/shot?f=%s&amp;k=%s'" % (
                    m.group(1), urllib.parse.quote(html.unescape(m.group(2))), key), text)
                self._send(200, text, "text/html; charset=utf-8")

            def _file(self, path, ctype):
                try:
                    with open(path, "rb") as f:
                        data = f.read()
                except OSError:
                    return self._send(404, "bulunamadı", "text/plain; charset=utf-8")
                self._send(200, data, ctype)

            # ---------------------------------------------------------- POST
            def do_POST(self):
                try:
                    if urllib.parse.urlparse(self.path).path != "/api/do" or not self._ok():
                        return self._json({"error": "yetkisiz"}, 403)
                    n = int(self.headers.get("Content-Length") or 0)
                    if n > 2 * 1024 * 1024:
                        return self._json({"error": "istek çok büyük"}, 413)
                    body = json.loads(self.rfile.read(n).decode("utf-8") or "{}")
                    self._json(srv.do(body))
                except ValueError as ex:
                    self._json({"error": str(ex)})
                except Exception:
                    kt.log_error("sunucu", traceback.format_exc())
                    self._json({"error": "İşlem başarısız (ayrıntı: hata_kaydi.txt)"}, 500)

        self.httpd = ThreadingHTTPServer(("127.0.0.1", port), H)
        self.httpd.daemon_threads = True
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def url(self, route="canli", window="main"):
        return "http://127.0.0.1:%d/?k=%s&w=%s#/%s" % (self.port, self.token, window, route)

    def stop(self):
        try:
            self.httpd.shutdown()
        except Exception:
            pass

    # ------------------------------------------------------------------ komutlar
    def do(self, b):
        e, a = self.engine, b.get("a")
        sh = e.shell
        if a == "start":
            ok, msg = e.start()
            return {"ok": ok, "msg": msg}
        if a == "stop":
            return {"ok": True, "report": e.stop() or ""}
        if a == "resume":                                    # kayıtlı oturuma kaldığı yerden devam
            ok, msg = e.start(resume=True)
            return {"ok": ok, "msg": msg}
        if a == "resume_finish":                             # yarım kalan oturumu raporla ve bitir
            r = e.resume_finish()
            return {"ok": r is not None, "report": r or ""}
        if a == "resume_drop":
            return {"ok": e.resume_drop()}
        if a == "pause":
            return {"paused": e.toggle_pause()}
        if a == "ack":
            e.ack()
        elif a == "mute":
            return {"muted": e.toggle_mute()}
        elif a == "spot":
            return {"spot": e.set_spot(b.get("name")), "spots": e.spots()}
        elif a == "scope":
            e.cfg["scope"] = "party" if b.get("scope") == "party" else "me"
            e.save_cfg()
        elif a == "item_save":
            return {"name": e.item_save(b.get("name"), b.get("price", ""), b.get("kind"), b.get("old"), b.get("alias_of"),
                                        b.get("alias"), b.get("mx"), b.get("use"), b.get("lv"), b.get("bg"), b.get("np"))}
        elif a == "item_stack":                      # 5.3: eşya istiflenir / istiflenmez (toplama eşiği hesabı)
            return {"st": e.item_stack(b.get("name"), b.get("on"))}
        elif a == "hist_flag":                       # 5.3: oturum 'filtresiz farm' işareti
            return {"ok": e.history_flag(b.get("id"), b.get("nf"))}
        elif a == "drop_grade":
            return e.drop_grade(b.get("ts"), b.get("who"), b.get("item"), b.get("lv"))
        elif a == "market_now":
            return {"ok": e.market_update(manual=True)}
        elif a == "feed_filter":
            return {"feed_filter": e.set_feed_filter(b.get("v"))}
        elif a == "drops_sort":
            return {"drops_sort": e.set_drops_sort(b.get("v"))}
        elif a == "item_delete":
            e.item_delete(b.get("name"))
        elif a == "item_kind":
            e.item_kind(b.get("label"), b.get("kind"))
        elif a == "merge":
            return {"ok": e.merge_names(b.get("src"), b.get("dst"))}
        elif a == "alt":                             # 'bu benim ikinci karakterim' (ad ayarlarda hatırlanır)
            return {"ok": e.set_alt(b.get("name"), b.get("on"))}
        elif a == "cost_member":                     # parti masrafı: üye masraf yapmıyor / yapıyor (bu oturum)
            return {"ok": e.cost_member(b.get("name"), b.get("free"))}
        elif a == "hist_delete":
            e.history_delete(list(b.get("ids") or []))
        elif a == "hist_rename":
            return {"spot": e.history_rename(b.get("id"), b.get("spot") or "")}
        elif a == "cfg_save":
            return {"cfg": e.save_config(b.get("cfg") or {})}
        elif a == "windows":
            return {"windows": e.list_windows()}
        elif a == "scan":
            e.setup_scan(detect=bool(b.get("detect", True)))
        elif a == "regions_save":
            return {"regions": e.save_regions(b.get("regions"))}
        elif a == "test":
            e.setup_test(b.get("regions"))
        elif a == "tg_connect":
            e.tg_connect(b.get("token"))
        elif a == "tg_test":
            e.tg_test()
        elif a == "tg_menu":
            if not e.tg.ready():
                raise ValueError("Önce Telegram'ı bağla (Ayarlar → Telegram → Bağlan).")
            e.tg.send_menu()
        elif a == "ocr_retry":                       # OCR bileşeni (5.0): yeniden ara / yeniden indir
            e.ocr_ensure(manual=True)
        elif a == "upd_check":
            e.upd_check(manual=True)
        elif a == "upd_install":
            e.upd_install()
        elif a == "kucuk":                           # küçük pencere (oyunun yanında duran özet)
            if sh:
                sh.toggle("kucuk")
        elif a == "mini":                            # mini pencere (oyunun üstünde, saydam)
            return {"mini": e.overlay_toggle()}
        elif a == "goal":
            return {"goal": e.set_goal(b.get("v"))}
        elif a == "gb_manual":
            return {"manual": e.set_gb_manual(b.get("v"))}
        elif a == "call_test":
            e.call_now()
        elif a in ("ub_login", "ub_code", "ub_pass", "ub_check", "ub_logout"):       # ikinci Telegram hesabı
            return {"ub": e.ub(a[3:], b.get("v"))}
        elif a == "seen":                            # pencereye geçildi / tıklandı: kullanıcı uygulamaya baktı
            e.ui_touch = time.time()
        elif a == "pref":
            return {"value": e.set_pref(b.get("k"), b.get("v"))}
        elif a == "topmost":
            e.cfg["topmost"] = bool(b.get("on"))
            e.save_cfg()
            if sh:
                sh.set_topmost("main", e.cfg["topmost"])
        elif a == "show":
            if sh:
                sh.show("main")
        elif a == "open":
            what = b.get("what")
            path = {"reports": kt.REPORT_DIR, "shots": kt.SHOT_DIR, "app": kt.APP_DIR}.get(what)
            if path:
                os.makedirs(path, exist_ok=True)
                try:
                    os.startfile(path)
                except Exception:
                    pass
        elif a == "quit":
            threading.Thread(target=lambda: e.quit(why="arayüz: Uygulamayı kapat"), daemon=True).start()
        elif a == "ui_error":
            e.ui_error(b.get("text"), b.get("where"))
        else:
            raise ValueError("Bilinmeyen komut: %s" % a)
        return {"ok": True}
