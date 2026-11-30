# -*- coding: utf-8 -*-
"""Telefon araması kuyruğu sınamaları (4.12): ikinci Telegram hesabıyla çaldırma + CallMeBot.
Gerçek arama YAPILMAZ: ikinci hesap (Ringer) ve voice_call taklit edilir."""
import os, sys, time, threading
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import core, engine, ko_telegram as tg


class Ring(object):                                     # ikinci hesap taklidi
    def __init__(self):
        self.replies, self.calls, self.hangups = [], [], 0

    def ring(self, user, sec):
        self.calls.append((user, sec))
        return self.replies.pop(0) if self.replies else ("ok", "telefon çaldı ve aramayı açtın.", "süre 4 sn")

    def hangup(self):
        self.hangups += 1

    def check(self):
        return {"state": "bagli", "label": "Bağlı: Yedek"}


class E(engine.Engine):                                 # motorun yalnızca arama kısmı (pencere, Telegram, tepsi yok)
    def __init__(self, **cfg):
        self.lock = threading.RLock()
        self.cfg = dict(call_enabled=True, call_user="@x", call_events="dead,dc", call_delay=45, call_gap=60, call_per_hour=6,
                        call_per_day=30, call_retries=4, call_lang="tr-TR-Standard-A", call_repeat=2, _calls=[],
                        call_method="userbot", call_ring_sec=35)
        self.cfg.update(cfg)
        self.call = {"t": 0.0, "label": "", "tone": "muted", "detail": "", "pending": None}
        self._call_log, self.ui_touch, self.alarm, self.active, self.events_ = [], 0.0, None, True, []
        self.ringer = Ring()

    def save_cfg(self):
        pass

    def event(self, text, kind="info", shot=None):
        self.events_.append((kind, text))

    def _alarm_condition(self):
        return self.active


class Now(object):                                      # iş parçacığı yerine hemen çalıştır
    def __init__(self, target=None, daemon=None, **kw):
        self.target = target

    def start(self):
        self.target()


engine.threading.Thread = Now
cmb, cmb_calls = [], []


def fake_voice(user, text, lang, rpt):
    cmb_calls.append(user)
    return cmb.pop(0) if cmb else ("ok", "arama yapıldı.", "Call answered.")


tg.voice_call = fake_voice


def alarm(e, kind="dead", text="KARAKTER ÖLDÜ"):
    e.alarm = {"text": text, "kind": "alarm", "acked": False, "t": time.time(), "time": "00:00:00"}
    return e._maybe_call(kind, text)


def due(e, age=0):                                      # bekleme süresi (ve istek aralığı) dolmuş gibi yap
    if age and e._call_log:
        e._call_log[-1] -= age
    e.call["pending"]["due"] = time.time() - 1
    e._call_tick(time.time())


print("İKİNCİ HESAP")
# ---- 1) görülmezse aranır; aramayı açınca / reddedince uyarı "görüldü" sayılır
e = E()
assert alarm(e) == 45
due(e)
assert e.call["pending"] is None and e.ringer.calls == [("@x", 35)] and not cmb_calls, e.call
assert e.alarm["acked"] is True and e.call["tone"] == "good" and e.call["label"].startswith("Arandın"), e.call
print("  açıldı:", e.call["label"])

# ---- 2) açılmazsa aralığı açarak yeniden arar (60, 120 sn), açılınca biter
e = E()
e.ringer.replies = [("missed", "telefon 35 sn çaldı, yanıt verilmedi.", "d")] * 2
alarm(e); due(e)
p = e.call["pending"]
assert p and p["tries"] == 1 and not p["sending"] and p["own"] and 55 <= p["due"] - time.time() <= 61, e.call
assert "Açılmadı" in e.call["label"] and "yeniden aranacaksın" in e.call["label"] and e.call["tone"] == "amber" and not e.alarm["acked"]
print("  açılmadı:", e.call["label"])
e._call_tick(time.time())
assert len(e.ringer.calls) == 1, "yeniden arama zamanı gelmeden aranmamalı"
due(e, 100)
assert e.call["pending"]["tries"] == 2 and 115 <= e.call["pending"]["due"] - time.time() <= 121
due(e, 200)
assert e.call["pending"] is None and len(e.ringer.calls) == 3 and e.alarm["acked"] and e.call["tone"] == "good"

# ---- 3) yeniden arama hakkı bitince vazgeçer (uyarı onaylanmış SAYILMAZ)
e = E(call_retries=1)
e.ringer.replies = [("missed", "telefon 35 sn çaldı, yanıt verilmedi.", "d")] * 3
alarm(e); due(e); due(e, 100)
assert e.call["pending"] is None and len(e.ringer.calls) == 2 and not e.alarm["acked"], e.call
assert e.call["tone"] == "amber" and e.call["label"].startswith("Arandın") and "yanıt verilmedi" in e.call["label"], e.call
print("  hak bitti:", e.call["label"])

# ---- 4) kalıcı hata: yeniden denemez | geçici hata: yeniden dener
e = E()
e.ringer.replies = [("fail", "ikinci hesap bağlı değil (Ayarlar → Telefon araması → Giriş yap).", "")]
alarm(e); due(e)
assert e.call["pending"] is None and len(e.ringer.calls) == 1 and e.call["tone"] == "warn" and "Aranamadı" in e.call["label"], e.call
assert e.events_[-1][0] == "warn" and not e.alarm["acked"]
print("  bağlı değil:", e.call["label"])
e = E()
e.ringer.replies = [("busy", "Telegram'a bağlanılamadı (x).", "OSError")]
alarm(e); due(e)
assert e.call["pending"] and "Aranamadı" in e.call["label"] and "yeniden aranacaksın" in e.call["label"]
due(e, 100)
assert e.call["pending"] is None and len(e.ringer.calls) == 2 and e.alarm["acked"]

# ---- 5) çalarken uyarı görülürse zil susturulur
e = E()
e.ringer.replies = [("cancel", "uyarıyı gördüğün için zil 6 sn sonra susturuldu.", "süre 6 sn")]
alarm(e); due(e)
assert e.call["pending"] is None and len(e.ringer.calls) == 1 and "Arama durduruldu" in e.call["label"] and e.call["tone"] == "muted", e.call
print("  susturuldu:", e.call["label"])
for how, want in (("ack", 1), ("bakti", 1), ("kalkti", 1), ("gorulmedi", 0), ("callmebot", 0)):
    e = E()
    alarm(e)
    p = e.call["pending"]
    p.update(sending=True, own=how != "callmebot")
    if how in ("ack", "callmebot"):
        e.alarm["acked"] = True
    elif how == "bakti":
        e.ui_touch = time.time() + 1
    elif how == "kalkti":
        e.alarm = None
    e._call_tick(time.time())
    assert e.ringer.hangups == want and e.call["pending"] is p, (how, e.ringer.hangups)
print("  çalarken görülünce hangup: onay / pencere / uyarı kalktı")

# ---- 6) deneme araması: sıraya girmez, uyarıya dokunmaz; süre ayarı
e = E(call_ring_sec=20)
e.ringer.replies = [("missed", "telefon 20 sn çaldı, yanıt verilmedi.", "d")]
e.call_now()
assert e.ringer.calls == [("@x", 20)] and e.call["tone"] == "good" and e.call["label"].startswith("Arandın") and e.call["pending"] is None
e = E(call_ring_sec="abc")
e.call_now()
assert e.ringer.calls == [("@x", 35)] and e.alarm is None and e.call["tone"] == "good"
try:
    E(call_user="").call_now()
    raise SystemExit("aranacak hesap yokken deneme araması olmamalı")
except ValueError as ex:
    print("  hesap yok:", ex)

# ---- 7) istek sınırları ikinci hesapta da geçerli
now = time.time()
e = E(call_per_hour=2)
e._call_log = [now - 1800, now - 900]
alarm(e); due(e)
assert e.call["pending"] and not e.ringer.calls and "istek sınırı" in e.call["label"], e.call
print("  sınır dolu:", e.call["label"])

# ---- 8) bekleme süresinde görülürse hiç aranmaz
for how in ("ack", "bakti", "bitti", "kalkti"):
    e = E()
    alarm(e)
    if how == "ack":
        e.alarm["acked"] = True
    elif how == "bakti":
        e.ui_touch = time.time() + 1
    elif how == "bitti":
        e.active = False
    else:
        e.alarm = None
    due(e)
    assert e.call["pending"] is None and not e.ringer.calls and "iptal" in e.call["label"], (how, e.call)

# ---- 9) ayar doğrulama + ub() yönlendirmesi
c = dict(core.DEFAULT_CONFIG)
assert c["call_method"] == "userbot" and c["call_ring_sec"] == 35 and c["ub_api_id"] == "" and c["ub_api_hash"] == ""
c.update(call_method="baska", call_ring_sec=999)
core.normalize_config(c)
assert c["call_method"] == "userbot" and c["call_ring_sec"] == 80, (c["call_method"], c["call_ring_sec"])
c.update(call_method="callmebot", call_ring_sec=3)
core.normalize_config(c)
assert c["call_method"] == "callmebot" and c["call_ring_sec"] == 10
e = E()
assert e.ub("check")["state"] == "bagli"
try:
    e.ub("baska")
    raise SystemExit("bilinmeyen işlem kabul edilmemeliydi")
except ValueError:
    pass

print("CALLMEBOT")
e = E(call_method="callmebot")
alarm(e); due(e)
assert e.call["pending"] is None and cmb_calls == ["@x"] and not e.ringer.calls and e.call["tone"] == "good", e.call
assert not e.alarm["acked"] and e.call["label"].startswith("Arama yapıldı")
e = E(call_method="callmebot")
cmb[:] = [("busy", "hat dolu;", "Error: FLOOD"), ("busy", "hat dolu;", "Error: FLOOD")]
alarm(e); due(e)
p = e.call["pending"]
assert p and p["tries"] == 1 and not p["own"] and 55 <= p["due"] - time.time() <= 61 and "Aranamadı" in e.call["label"], e.call
due(e, 100); due(e, 200)
assert e.call["pending"] is None and len(e._call_log) == 3 and e.call["tone"] == "good"
e = E(call_method="callmebot", call_retries=1)
cmb[:] = [("busy", "hat dolu;", "x")] * 3
alarm(e); due(e); due(e, 100)
assert e.call["pending"] is None and len(e._call_log) == 2 and e.call["tone"] == "warn" and "Aranamadı" in e.call["label"], e.call
cmb[:] = []
print("  hat doluyken yeniden deneme ve vazgeçme: tamam")
print("telefon araması sınamaları: TAMAM")
