# -*- coding: utf-8 -*-
"""İkinci hesap modülü sınamaları. Gerçek hesap, kod ya da arama YOK: sahte API bilgisiyle yalnızca Telegram'a bağlanılır
(yetkisiz oturum), kalan her şey yerel."""
import os, sys, time, shutil, tempfile, asyncio
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import ko_arama as ka
from telethon import errors, types

assert ka.HAVE
# ---- yardımcılar
p = (1 << 2047) + 1234567                                   # sınama için büyük bir sayı (asal olması gerekmez)
h, a = ka.dh_public(3, p.to_bytes(256, "big"), os.urandom(256))
assert len(h) == 32 and 1 < a < p - 1
assert ka.norm_phone("0 (555) 123 45 67") == "+05551234567" and ka.norm_phone("+90 555 123 45 67") == "+905551234567" and ka.norm_phone("") == ""
E = ka.Ringer._explain
assert E(errors.UserPrivacyRestrictedError(None))[0] == "fail" and "gizlilik" in E(errors.UserPrivacyRestrictedError(None))[1]
fw = errors.FloodWaitError(None, 37) if True else None
assert E(fw) == ("busy", "Telegram 37 sn beklemeni istiyor (çok sık istek)."), E(fw)
assert E(ConnectionError("x"))[0] == "busy" and E(errors.PhoneCodeInvalidError(None))[1] == "Kod yanlış."
print("yardımcılar tamam")

tmp = tempfile.mkdtemp(prefix="kt_arama_")
try:
    # ---- API bilgisi yokken
    r = ka.Ringer({}, tmp, "t")
    assert r.status()["state"] == "yok" and not r.has_session()
    st = r.ring("@ornek", 10)
    print("API bilgisi yok ->", st[:2])
    assert st[0] == "fail" and "api_id" in st[1]
    for fn, arg in ((r.login_start, ()), (r.login_code, ("12345",)), (r.login_password, ("x",))):
        try:
            fn(*arg)
            raise SystemExit("hata bekleniyordu")
        except ValueError as e:
            pass
    # ---- sahte API bilgisiyle gerçek bağlantı: Python 3.14 + ayrı iş parçacığı döngüsü çalışıyor mu?
    cfg = {"ub_api_id": "12345", "ub_api_hash": "0123456789abcdef0123456789abcdef", "ub_phone": ""}
    r = ka.Ringer(cfg, tmp, "t")
    t0 = time.time()
    s = r.check()
    print("bağlantı + yetki denetimi: %.1f sn ->" % (time.time() - t0), s["state"], "|", s["label"])
    assert s["state"] == "yok" and r.client is None
    st = r.ring("@ornek", 10)
    print("yetkisiz oturumla arama ->", st[:2])
    assert st[0] == "fail" and "bağlı değil" in st[1]
    try:
        r.login_start()
        raise SystemExit("numara olmadan kod istenmemeliydi")
    except ValueError as e:
        print("numara yok ->", e)
    # aynı anda ikinci iş kabul edilmez
    r._busy.acquire()
    try:
        r.check()
        raise SystemExit("meşgulken iş kabul edilmemeliydi")
    except ValueError as e:
        print("meşgul ->", e)
    r._busy.release()
    out = r.logout()
    assert out["state"] == "yok" and not r.has_session()
    print("oturum dosyası silindi:", not os.path.exists(os.path.join(tmp, "ko_arama.session")))

    # ---- arama akışı: Telegram istemcisi taklit edilir (çaldı-açılmadı, açıldı, reddedildi, çalmadan kapandı, gizlilik)
    class FakeClient(object):
        def __init__(self, script):
            self.script, self.handler, self.calls = script, None, []
        def is_connected(self): return True
        async def connect(self): pass
        async def disconnect(self): pass
        async def is_user_authorized(self): return True
        async def get_me(self): return types.User(id=1, first_name="Yedek", username="yedek")
        async def get_input_entity(self, t):
            if t == "@yok": raise ValueError("Cannot find any entity")
            return types.InputPeerSelf() if t == "@ben" else types.InputPeerUser(user_id=2, access_hash=5)
        def add_event_handler(self, h, ev): self.handler = h
        def remove_event_handler(self, h): self.handler = None
        async def __call__(self, req):
            n = type(req).__name__
            self.calls.append(n)
            if n == "GetDhConfigRequest":
                return types.messages.DhConfig(g=3, p=p.to_bytes(256, "big"), version=1, random=os.urandom(256))
            if n == "RequestCallRequest":
                if self.script == "gizlilik":
                    raise errors.UserPrivacyRestrictedError(req)
                assert len(req.g_a_hash) == 32 and req.protocol.library_versions
                call = types.PhoneCallWaiting(id=77, access_hash=9, date=None, admin_id=1, participant_id=2, protocol=req.protocol)
                loop = asyncio.get_running_loop()
                def send(pc, delay): loop.call_later(delay, lambda: asyncio.ensure_future(self.handler(types.UpdatePhoneCall(phone_call=pc))))
                import datetime
                if self.script != "cevrimdisi":
                    send(types.PhoneCallWaiting(id=77, access_hash=9, date=None, admin_id=1, participant_id=2, protocol=req.protocol, receive_date=datetime.datetime.now()), 0.2)
                if self.script == "acildi":
                    send(types.PhoneCallAccepted(id=77, access_hash=9, date=None, admin_id=1, participant_id=2, g_b=b"x", protocol=req.protocol), 0.6)
                elif self.script == "reddedildi":
                    send(types.PhoneCallDiscarded(id=77, reason=types.PhoneCallDiscardReasonBusy()), 0.6)
                elif self.script == "cevrimdisi":
                    send(types.PhoneCallDiscarded(id=77, reason=types.PhoneCallDiscardReasonDisconnect()), 0.4)
                send(types.PhoneCallDiscarded(id=999, reason=types.PhoneCallDiscardReasonBusy()), 0.1)      # başka bir arama: yok sayılmalı
                return types.phone.PhoneCall(phone_call=call, users=[])
            return True

    def run(script, target="@ana", seconds=10):
        r = ka.Ringer(cfg, tmp, "t")
        fc = FakeClient(script)
        async def fake_connect(): r.client = fc; return fc
        r._connect = fake_connect
        old = ka.asyncio.wait_for
        if script == "missed":                                  # 10 sn beklemek yerine süreyi kısalt
            async def quick(aw, timeout): return await old(aw, 1.0)
            ka.asyncio.wait_for = quick
        try:
            return r.ring(target, seconds) + (fc.calls, r.status()["label"])
        finally:
            ka.asyncio.wait_for = old

    for script, want in (("missed", "missed"), ("acildi", "ok"), ("reddedildi", "ok"), ("cevrimdisi", "busy"), ("gizlilik", "fail")):
        state, msg, detail, calls, label = run(script)
        print("  %-11s -> %-6s %s | %s" % (script, state, msg, detail))
        assert state == want, (script, state, msg)
        assert ("DiscardCallRequest" in calls) == (script in ("missed", "acildi")), (script, calls)
        assert label.startswith("Bağlı: Yedek")
    assert run("missed", "@yok")[0] == "fail" and "bulunamadı" in run("missed", "@yok")[1]
    assert run("missed", "@ben")[0] == "fail" and "kendisi" in run("missed", "@ben")[1]

    # ---- çalarken uyarı görüldü: hangup() zili hemen keser
    import threading
    r = ka.Ringer(cfg, tmp, "t")
    fc = FakeClient("missed")
    async def fake_connect2(): r.client = fc; return fc
    r._connect = fake_connect2
    threading.Timer(0.8, r.hangup).start()
    t0 = time.time()
    st = r.ring("@ana", 30)
    print("  hangup      -> %-6s %s | %s | %.1f sn" % (st[0], st[1], st[2], time.time() - t0))
    assert st[0] == "cancel" and time.time() - t0 < 5 and "DiscardCallRequest" in fc.calls and r._stop is None
    r.hangup()                                              # arama yokken bir şey yapmaz
    r.close()
    assert ka.Ringer({}, tmp, "t").close() is None
    # bağlanırken görüldüyse hiç aranmaz
    r = ka.Ringer(cfg, tmp, "t")
    fc = FakeClient("missed")
    async def fake_connect3():
        r.client = fc
        r._cancel = True
        return fc
    r._connect = fake_connect3
    st = r.ring("@ana", 30)
    print("  erken iptal ->", st[0], st[1])
    assert st[0] == "cancel" and "RequestCallRequest" not in fc.calls
    print("ikinci hesap sınamaları: TAMAM")
finally:
    shutil.rmtree(tmp, ignore_errors=True)
