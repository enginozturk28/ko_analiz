# -*- coding: utf-8 -*-
"""KO Takip — Telegram bildirimi (resmi Bot API, ek kütüphane yok).

Kurulum (uygulamadaki Ayarlar → Telegram):
  1) Telegram'da @BotFather'a /newbot yaz, bir ad ver → sana bir 'token' verir.
  2) Token'ı Ayarlar'a yapıştır, 'Bağlan'a bas, sonra kendi botuna Telegram'dan /start yaz.
     Uygulama sohbet numaranı (chat id) kendisi bulur ve kaydeder.
Uyarılar (ölüm, DC, parti azaldı, envanter dolu, Genie, değerli drop) mesaj + ekran görüntüsü olarak gelir.

4.10 — komutları ezberlemek gerekmez:
  - Telegram'ın yazı kutusundaki '/' (Menü) düğmesi bütün komutları açıklamalarıyla listeler (setMyCommands).
  - /menu düğmeli bir menü gönderir (Durum, Görüntü, Değerli droplar, Rapor, Başlat / Duraklat / Durdur).
  - Uyarı ve değerli drop bildirimlerinin altında hazır düğmeler gelir (Görüntü, Durum, Gördüm).
  Düğmeler yalnızca kayıtlı sohbetten kabul edilir; 'Durdur' önce onay ister.
Not: Telegram botları arama yapamaz. Telefonu ÇALDIRMAK için ayrı (isteğe bağlı) bir yol vardır: voice_call().
"""
import json, os, re, html, queue, threading, time, uuid, urllib.request, urllib.parse

API = "https://api.telegram.org"
COMMANDS = [("durum", "Anlık durum: bağlantı, karakter, parti, kazanç"), ("menu", "Düğmeli menü"),
            ("goruntu", "Oyunun şu anki ekran görüntüsü"), ("degerli", "Bu oturumun değerli dropları"),
            ("rapor", "Şu ana kadarki rapor (takip sürer)"), ("baslat", "Takibi başlat"),
            ("duraklat", "Duraklat / devam et"), ("durdur", "Takibi durdur, raporu kaydet ve gönder"),
            ("guncelle", "Yeni sürüm varsa indir ve kur"), ("yardim", "Komut listesi")]
HELP = "KO Takip komutları:\n" + "\n".join("/%s – %s" % c for c in COMMANDS) + \
       "\n\nEzberlemen gerekmez: yazı kutusundaki Menü (/) düğmesine ya da /menu'ye bas."
ACTIONS = {"/baslat": "baslat", "/başlat": "baslat", "/start_takip": "baslat", "/durdur": "durdur", "/stop": "durdur",
           "/duraklat": "duraklat", "/devam": "duraklat", "/pause": "duraklat", "/rapor": "rapor", "/report": "rapor",
           "/guncelle": "guncelle", "/güncelle": "guncelle", "/update": "guncelle", "/degerli": "degerli",
           "/değerli": "degerli"}


def _markup(rows):
    return json.dumps({"inline_keyboard": [[{"text": t, "callback_data": d} for t, d in row] for row in rows]},
                      ensure_ascii=False)


ALERT_MARKUP = _markup([[("📷 Görüntü", "goruntu"), ("📊 Durum", "durum"), ("✓ Gördüm", "sustur")]])
CONFIRM_STOP = _markup([[("⏹ Evet, durdur", "durdur"), ("Vazgeç", "iptal")]])


def menu_markup(running, paused):
    rows = [[("📊 Durum", "durum"), ("📷 Görüntü", "goruntu")], [("💎 Değerli droplar", "degerli"), ("📄 Rapor", "rapor")]]
    rows.append([("▶ Devam et" if paused else "⏸ Duraklat", "duraklat"), ("⏹ Durdur", "durdur?")] if running
                else [("▶ Takibi başlat", "baslat")])
    return _markup(rows)


def _req(token, method, data=None, files=None, timeout=20):
    url = "%s/bot%s/%s" % (API, token, method)
    if files:
        boundary = uuid.uuid4().hex
        body = b""
        for k, v in (data or {}).items():
            body += ("--%s\r\nContent-Disposition: form-data; name=\"%s\"\r\n\r\n%s\r\n" % (boundary, k, v)).encode("utf-8")
        for k, (fname, blob) in files.items():
            body += ("--%s\r\nContent-Disposition: form-data; name=\"%s\"; filename=\"%s\"\r\n"
                     "Content-Type: image/jpeg\r\n\r\n" % (boundary, k, fname)).encode("utf-8") + blob + b"\r\n"
        body += ("--%s--\r\n" % boundary).encode("utf-8")
        rq = urllib.request.Request(url, data=body, headers={"Content-Type": "multipart/form-data; boundary=" + boundary})
    else:
        rq = urllib.request.Request(url, data=urllib.parse.urlencode(data or {}).encode("utf-8"))
    with urllib.request.urlopen(rq, timeout=timeout) as r:
        out = json.loads(r.read().decode("utf-8"))
    if not out.get("ok"):
        raise RuntimeError(out.get("description") or "Telegram hatası")
    return out.get("result")


class Telegram(object):
    """Arka planda çalışır: gönderim kuyruğu + komut/düğme dinleme. Ağ hatası oyunu/takibi asla durdurmaz."""

    def __init__(self, cfg, status_fn=None, shot_fn=None, log_fn=None, action_fn=None, state_fn=None):
        self.cfg = cfg
        self.status_fn = status_fn          # () -> metin
        self.shot_fn = shot_fn              # () -> jpg baytları ya da None
        self.action_fn = action_fn          # (eylem) -> yanıt metni ya da None (yanıt sonradan send_text ile gelir)
        self.state_fn = state_fn or (lambda: (False, False))     # () -> (takip sürüyor mu, duraklatıldı mı)
        self.log_fn = log_fn or (lambda t: None)
        self.q = queue.Queue()
        self.stop_ev = threading.Event()
        self.last_error = ""
        self.sent = 0
        self._offset = None
        self._last_send = 0.0
        self._cmd_token = None              # komut listesi (Menü düğmesi) hangi bot için kaydedildi
        threading.Thread(target=self._sender, daemon=True).start()
        threading.Thread(target=self._poller, daemon=True).start()

    # ------------------------------------------------------------ ayarlar
    @property
    def token(self):
        return (self.cfg.get("tg_token") or "").strip()

    @property
    def chat(self):
        return str(self.cfg.get("tg_chat") or "").strip()

    def ready(self):
        return bool(self.cfg.get("tg_enabled") and self.token and self.chat)

    def stop(self):
        self.stop_ev.set()

    # ------------------------------------------------------------ gönderim
    def notify(self, text, level="alarm", photo_fn=None):
        """Uyarı/değerli drop bildirimi. photo_fn: () -> görüntü yolu (birkaç sn içinde hazır olur)."""
        if not self.ready():
            return
        if level == "valuable" and not self.cfg.get("tg_valuable", True):
            return
        if level in ("alarm", "notice") and not self.cfg.get("tg_alarm", True):
            return
        icon = {"alarm": "🚨", "valuable": "💎"}.get(level, "ℹ️")
        photo = photo_fn if self.cfg.get("tg_photo", True) and level != "notice" else None
        markup = ALERT_MARKUP if level in ("alarm", "valuable") and self.cfg.get("tg_buttons", True) else None
        self.q.put(("msg", "%s %s" % (icon, text), photo, False, markup))

    def send_text(self, text, silent=False, markup=None):
        """silent: telefonda ses/titreşim çıkarmadan gelir (ör. saatlik özet). markup: mesajın altındaki düğmeler."""
        self.q.put(("msg", text, None, bool(silent), markup))

    def send_menu(self, text="KO Takip · ne yapmak istersin?"):
        try:
            running, paused = self.state_fn()
        except Exception:
            running, paused = False, False
        self.send_text(text, markup=menu_markup(running, paused))

    def set_commands(self):
        """Komutları bota kaydeder: Telegram'da yazı kutusunun yanındaki Menü (/) düğmesi bunları listeler."""
        _req(self.token, "setMyCommands", {"commands": json.dumps(
            [{"command": c, "description": d[:60]} for c, d in COMMANDS], ensure_ascii=False)})
        self._cmd_token = self.token

    def _sender(self):
        while not self.stop_ev.is_set():
            try:
                kind, text, photo_fn, silent, markup = self.q.get(timeout=1.0)
            except queue.Empty:
                continue
            if not (self.token and self.chat):
                continue
            wait = 1.1 - (time.time() - self._last_send)          # Telegram sınırı: sohbet başına ~1 mesaj/sn
            if wait > 0:
                time.sleep(wait)
            try:
                path = None
                if photo_fn:
                    for _ in range(12):                            # görüntü kaydı birkaç sn sürebilir
                        path = photo_fn()
                        if path and os.path.exists(path):
                            break
                        time.sleep(0.5)
                if path and os.path.exists(path):
                    data = {"chat_id": self.chat, "caption": text[:1000]}
                    if markup:
                        data["reply_markup"] = markup
                    with open(path, "rb") as f:
                        _req(self.token, "sendPhoto", data, files={"photo": (os.path.basename(path), f.read())}, timeout=40)
                else:
                    data = {"chat_id": self.chat, "text": text[:4000]}
                    if silent:
                        data["disable_notification"] = "true"
                    if markup:
                        data["reply_markup"] = markup
                    _req(self.token, "sendMessage", data)
                self.sent += 1
                self.last_error = ""
            except Exception as e:
                self.last_error = str(e)[:200]
                self.log_fn("Telegram gönderilemedi: %s" % self.last_error)
            self._last_send = time.time()

    # ------------------------------------------------------------ komutlar ve düğmeler
    def _poller(self):
        while not self.stop_ev.is_set():
            if not (self.cfg.get("tg_enabled") and self.token and self.chat and self.cfg.get("tg_commands", True)):
                self.stop_ev.wait(5)
                continue
            try:
                if self._cmd_token != self.token:
                    try:
                        self.set_commands()
                    except Exception:
                        self._cmd_token = self.token               # kaydedilemedi: her turda yeniden deneme
                params = {"timeout": 25, "allowed_updates": json.dumps(["message", "callback_query"])}
                if self._offset is not None:
                    params["offset"] = self._offset
                ups = _req(self.token, "getUpdates", params, timeout=35) or []
                for u in ups:
                    self._offset = u["update_id"] + 1
                    cq = u.get("callback_query")
                    if cq:                                         # mesajın altındaki düğmeye basıldı
                        ok = str(((cq.get("message") or {}).get("chat") or {}).get("id")) == self.chat
                        try:
                            _req(self.token, "answerCallbackQuery", {"callback_query_id": cq.get("id"),
                                                                    "text": "" if ok else "Bu bot başka bir sohbete bağlı."})
                        except Exception:
                            pass
                        if ok:
                            self._button(str(cq.get("data") or ""))
                        continue
                    msg = u.get("message") or {}
                    if str((msg.get("chat") or {}).get("id")) != self.chat:
                        continue                                   # başkasından gelen komut: yok say
                    self._command((msg.get("text") or "").strip().split("@")[0].lower())
            except Exception as e:
                self.last_error = str(e)[:200]
                self.stop_ev.wait(15)

    def _status(self):
        self.send_text(self.status_fn() if self.status_fn else "Durum alınamadı.")

    def _shot(self):
        blob = self.shot_fn() if self.shot_fn else None
        if not blob:
            self.send_text("Şu an oyun görüntüsü yok (takip çalışmıyor ya da oyun okunamıyor).")
            return
        try:
            _req(self.token, "sendPhoto", {"chat_id": self.chat, "caption": "Oyun ekranı · %s" % time.strftime("%H:%M:%S")},
                 files={"photo": ("ekran.jpg", blob)}, timeout=40)
        except Exception as e:
            self.last_error = str(e)[:200]

    def _action(self, act):
        if not self.action_fn:
            self.send_text("Bu komut şu an kullanılamıyor.")
            return
        try:
            reply = self.action_fn(act)
        except Exception as e:
            reply = "Komut çalıştırılamadı: %s" % e
        if reply:
            self.send_text(reply)

    def _button(self, data):
        if data == "durum":
            self._status()
        elif data == "goruntu":
            self._shot()
        elif data == "menu":
            self.send_menu()
        elif data == "durdur?":                                    # yanlışlıkla basılmasın: önce onay
            self.send_text("Takip durdurulsun ve rapor kaydedilsin mi?", markup=CONFIRM_STOP)
        elif data == "iptal":
            self.send_text("Vazgeçildi; takip sürüyor.")
        elif data in ("baslat", "duraklat", "durdur", "rapor", "degerli", "sustur", "guncelle"):
            self._action(data)

    def _command(self, cmd):
        if cmd in ("/durum", "/status"):
            self._status()
        elif cmd in ("/goruntu", "/görüntü", "/ss", "/screenshot"):
            self._shot()
        elif cmd in ("/menu", "/menü"):
            self.send_menu()
        elif cmd in ACTIONS:
            self._action(ACTIONS[cmd])
        elif cmd in ("/yardim", "/yardım", "/help", "/start"):
            self.send_menu(HELP)


def find_chat(token, wait=60, stop_ev=None):
    """Kullanıcı botuna /start yazınca sohbet numarasını döndürür (yoksa None). Bağlan düğmesi kullanır."""
    end = time.time() + wait
    offset = None
    while time.time() < end and not (stop_ev and stop_ev.is_set()):
        params = {"timeout": 10}
        if offset is not None:
            params["offset"] = offset
        ups = _req(token, "getUpdates", params, timeout=20) or []
        for u in ups:
            offset = u["update_id"] + 1
            msg = u.get("message") or {}
            chat = msg.get("chat") or {}
            if chat.get("id") is not None:
                _req(token, "getUpdates", {"offset": offset, "timeout": 0})     # okundu say
                name = chat.get("first_name") or chat.get("username") or ""
                return str(chat["id"]), name
    return None


def bot_name(token):
    return (_req(token, "getMe") or {}).get("username", "")


# ---------------------------------------------------------------------- telefonu çaldırma (isteğe bağlı)
CALL_URL = "https://api.callmebot.com/start.php"
CALL_AUTH = "api2.callmebot.com/txt/auth.php"        # servisin 'izin ver' sayfası (yanıtında kendisi bu adresi verir)


def _plain(body):
    """Servisin HTML yanıtından okunur metin. Sayfanın başında istatistik betiği (gtag) vardır: betik ve stil
    blokları İÇERİKLERİYLE birlikte atılır. (4.10 yalnızca etiketleri atıyordu: mesaj yerine betik metni görünüyordu.)"""
    t = re.sub(r"(?is)<(script|style)\b[^>]*>.*?</\1\s*>", " ", body or "")
    t = re.sub(r"(?s)<!--.*?-->", " ", t)
    t = html.unescape(re.sub(r"<[^>]+>", " ", t)).replace(chr(160), " ")
    return re.sub(r"\s+", " ", t).strip()


def call_result(body, user=""):
    """Servis yanıtını yorumlar: (durum, Türkçe açıklama, servisin yanıtının tamamı).
    durum: "ok" (arama yapıldı) | "busy" (hat dolu / geçici: sonra yeniden denenebilir) | "fail" (yeniden denemek boşuna).

    Ücretsiz hat bütün kullanıcılarla ortaktır; doluyken servis isteği kabul eder ama aramayı YAPMAZ ve yanıtın sonunda
    'Error: FLOOD - Too many users making calls at this time. This call was skipped.' yazar (4.10.1 bunu 'gönderildi'
    sanıyordu). Bu durum "busy" sayılır."""
    plain = _plain(body)
    low = plain.lower()
    full = re.sub(r"(?i)checking authorization for \S+\s*|using bot: \S+\s*", "", plain).strip()[:900]
    if "not authorized" in low or "is not received" in low:
        return "fail", ("CallMeBot'a izin verilmemiş (%s). Tarayıcıda %s sayfasını açıp Telegram hesabınla izin ver "
                        "(ya da Telegram'da @CallMeBot_txtbot'a /start yaz), sonra yeniden dene." % (user or "kullanıcı", CALL_AUTH)), full
    if "wrong format" in low:
        return "fail", "Kullanıcı adı biçimi yanlış. Telegram kullanıcı adını @ad biçiminde ya da numaranı +90… biçiminde yaz.", full
    if "flood" in low or "too many users" in low or "call was skipped" in low or re.search(r"line is busy(?!\.\.\.)", low):
        return "busy", "servisin ortak hattı şu an dolu (çok fazla kullanıcı arıyor); arama atlandı.", full
    m = re.search(r"(?i)error\s*:?\s*(.{0,160})", plain)
    if m:
        return "fail", "servis hata verdi: %s" % (m.group(1).strip() or plain[:160]), full
    return "ok", "arama yapıldı.", full


def voice_call(user, text, lang="tr-TR-Standard-A", rpt=2, timeout=75):
    """Telegram üzerinden SESLİ ARAMA başlatır (telefon, gelen arama gibi çalar) ve metni okur.

    Telegram botları arama yapamaz; bu iş için CallMeBot adlı üçüncü taraf servis kullanılır (callmebot.com,
    'Telegram Call API'). Kullanıcı önce bir kez CallMeBot'a izin vermelidir: api2.callmebot.com/txt/auth.php
    sayfasından (ya da Telegram'da @CallMeBot_txtbot'a /start yazarak).
    user: Telegram kullanıcı adı (@ad) ya da uluslararası biçimde numara (+90...). Metin en çok 256 karakterdir.
    Servise yalnızca kullanıcı adı/numara ve okunacak uyarı metni gider. Dönüş: call_result() üçlüsü."""
    user = (user or "").strip()
    if user and user[0] not in "@+":
        user = ("+" if user.isdigit() else "@") + user              # '@' ya da '+' unutulmuşsa tamamla
    q = urllib.parse.urlencode({"user": user, "text": (text or "")[:250], "lang": lang or "tr-TR-Standard-A",
                                "rpt": max(1, min(5, int(rpt or 2))), "cc": "missed"})
    try:
        rq = urllib.request.Request(CALL_URL + "?" + q, headers={"User-Agent": "KO-Takip"})
        with urllib.request.urlopen(rq, timeout=timeout) as r:      # servis yanıtı arama bitince döner
            body = r.read(6000).decode("utf-8", "replace")
    except Exception as e:                                           # ağ sorunu geçici olabilir: yeniden denenir
        return "busy", "servise ulaşılamadı (%s)." % str(getattr(e, "reason", e))[:60], ""
    return call_result(body, user)
