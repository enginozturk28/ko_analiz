# -*- coding: utf-8 -*-
"""KO Takip — ikinci Telegram hesabıyla telefonu ÇALDIRMA (yalnızca zil; ses yok).

Kritik uyarıda kullanıcının ikinci Telegram hesabı ana hesabını arar: telefon, gelen Telegram araması gibi çalar.
Uyarının nedeni zaten bot mesajında yazar; bu yüzden ses iletilmez (arama açılırsa hemen kapatılır). Arada üçüncü
taraf servis yoktur: CallMeBot'un ortak hattı gibi "hat dolu" diye atlanmaz.

Nasıl çalışır (Telethon, MTProto istemcisi):
  1. Kurulum: my.telegram.org'dan alınan api_id / api_hash ve ikinci hattın numarasıyla bir kez giriş yapılır
     (Telegram'ın gönderdiği kod ve varsa iki adımlı şifre kullanıcı tarafından uygulamaya yazılır).
     Oturum 'ko_arama.session' dosyasında saklanır. BU DOSYA İKİNCİ HESABIN TAM ANAHTARIDIR: depoya girmez
     (.gitignore), kimseyle paylaşılmamalıdır.
  2. Arama: phone.requestCall ile arama başlatılır (zil çalar), 'seconds' sn sonra phone.discardCall ile kapatılır.
     Karşı taraf açarsa ya da reddederse bu "gördü" sayılır.
  Bağlantı yalnızca giriş ve arama sırasında açılır; arada ikinci hesap çevrimiçi tutulmaz.

Kullanıcı hesabını otomatikleştirmek Telegram kurallarında gri alandır. Yalnızca kendi ana hesabını, seyrek arayan
kullanım düşük risklidir ama sıfır değildir; bu yüzden ana hesap değil ikinci hat kullanılır ve uygulamanın arama
sınırları (aralık, saatlik, günlük) burada da geçerlidir.

Bütün Telethon çağrıları bu modülün kendi iş parçacığındaki asyncio döngüsünde çalışır."""
import os, time, asyncio, hashlib, logging, secrets, threading

try:
    import sqlite3                                   # oturum dosyası SQLite'tır: derlenen exe'ye de girsin
    from telethon import TelegramClient, functions, types, events, errors
    logging.getLogger("telethon").setLevel(logging.CRITICAL)      # penceresiz çalışırken konsola yazmasın
    HAVE = True
except Exception:                                    # kütüphane kurulu değil: özellik kapalı kalır
    HAVE = False

SESSION = "ko_arama"                                 # oturum dosyası: ko_arama.session (uygulamanın yanında)
# Karşı tarafın uygulamasıyla ortak en az bir sürüm bulunmalı; yoksa arama çalmadan kapanır.
LIB_VERSIONS = ["13.0.0", "12.0.0", "11.0.0", "10.0.0", "9.0.0", "8.0.0", "7.0.0", "6.0.0", "5.0.0", "4.0.0", "3.0.0",
                "2.7.7", "2.4.4"]


def dh_public(g, p_bytes, extra=b""):
    """Arama isteği için Diffie-Hellman açık değerinin özeti: (g_a_hash, a). 1 < a < p-1 seçilir.
    (Yalnızca çaldırma yapıldığı için anahtar değişimi tamamlanmaz; yine de sunucu geçerli bir özet ister.)"""
    p = int.from_bytes(p_bytes, "big")
    x = int.from_bytes(os.urandom(256), "big") ^ int.from_bytes((extra or b"")[:256].rjust(256, b"\0"), "big")
    a = x % (p - 3) + 2
    g_a = pow(g, a, p)
    return hashlib.sha256(g_a.to_bytes(256, "big")).digest(), a


def norm_phone(v):
    s = "".join(ch for ch in str(v or "") if ch.isdigit() or ch == "+")
    return s if s.startswith("+") or not s else "+" + s


class Ringer(object):
    """İkinci hesap: giriş (login_start / login_code / login_password), durum (check), çıkış (logout), çaldırma (ring)."""

    def __init__(self, cfg, app_dir, version="", log_fn=None):
        self.cfg = cfg
        self.base = os.path.join(app_dir, SESSION)
        self.version = version or "1"
        self.log = log_fn or (lambda t: None)
        self.loop = None
        self.client = None
        self._key = None                             # istemcinin kurulduğu (api_id, api_hash)
        self._phone = self._hash = None              # giriş sürerken: numara + kod isteğinin özeti
        self._busy = threading.Lock()                # aynı anda tek iş (giriş / arama)
        self._stop, self._cancel = None, False       # süren çaldırma: bitirme olayı + "uyarı görüldü, kes" işareti
        self.st = {"state": "yok", "label": "Giriş yapılmadı.", "me": ""}
        if not HAVE:
            self.st.update(state="eksik", label="Telethon kütüphanesi bulunamadı (Kur_ve_Baslat.bat kurar).")
        elif self.has_session():
            self.st.update(state="oturum", label="Kayıtlı oturum var; ilk aramada ya da “Durumu denetle” ile doğrulanır.")

    # ------------------------------------------------------------ durum
    def has_session(self):
        return os.path.exists(self.base + ".session")

    def status(self):
        return dict(self.st, have=HAVE, session=self.has_session())

    def _creds(self):
        try:
            api_id = int(str(self.cfg.get("ub_api_id") or "").strip())
        except ValueError:
            api_id = 0
        api_hash = str(self.cfg.get("ub_api_hash") or "").strip()
        if api_id <= 0 or len(api_hash) < 20:
            raise ValueError("Önce api_id ve api_hash değerlerini gir (my.telegram.org → API development tools) ve ayarları kaydet.")
        return api_id, api_hash

    # ------------------------------------------------------------ döngü (kendi iş parçacığı)
    def _run(self, coro, timeout=90):
        if not HAVE:
            coro.close()
            raise ValueError("Telethon kütüphanesi kurulu değil.")
        if not self._busy.acquire(False):
            coro.close()
            raise ValueError("İkinci hesapla başka bir işlem sürüyor; birazdan yeniden dene.")
        try:
            if self.loop is None:
                self.loop = asyncio.new_event_loop()
                threading.Thread(target=self.loop.run_forever, name="ikinci-hesap", daemon=True).start()
            fut = asyncio.run_coroutine_threadsafe(coro, self.loop)
            try:
                return fut.result(timeout)
            except (asyncio.TimeoutError, TimeoutError):
                fut.cancel()
                raise ValueError("Telegram yanıt vermedi (zaman aşımı). İnternet bağlantını denetleyip yeniden dene.")
        finally:
            self._busy.release()

    async def _connect(self):
        api_id, api_hash = self._creds()
        if self.client is not None and self._key != (api_id, api_hash):
            await self._close()                      # API bilgileri değişti: istemciyi yeniden kur
        if self.client is None:
            self.client = TelegramClient(self.base, api_id, api_hash, device_model="KO Takip", system_version="Windows",
                                         app_version=self.version, lang_code="tr", system_lang_code="tr",
                                         connection_retries=2, request_retries=2, timeout=15, flood_sleep_threshold=0)
            self._key = (api_id, api_hash)
        if not self.client.is_connected():
            await self.client.connect()
        return self.client

    async def _close(self):
        c, self.client = self.client, None
        if c is not None:
            try:
                await c.disconnect()
            except Exception:
                pass

    async def _me(self, client):
        me = await client.get_me()
        name = " ".join(x for x in (getattr(me, "first_name", ""), getattr(me, "last_name", "")) if x) or "hesap"
        self.st.update(state="bagli", me=name, label="Bağlı: %s%s" % (name, " (@%s)" % me.username if getattr(me, "username", None) else ""))
        return me

    # ------------------------------------------------------------ giriş
    def check(self):
        """Kayıtlı oturum hâlâ geçerli mi? (Telegram'a bağlanıp sorar.)"""
        async def go():
            try:
                client = await self._connect()
                if await client.is_user_authorized():
                    await self._me(client)
                else:
                    self.st.update(state="yok", me="", label="Giriş yapılmadı (oturum yok ya da geçersiz).")
            finally:
                await self._close()
        self._guard(go())
        return self.status()

    def login_start(self):
        """Giriş kodu ister. Kod, ikinci hesabın Telegram uygulamasına (ya da SMS ile) gelir."""
        phone = norm_phone(self.cfg.get("ub_phone"))
        if len(phone) < 8:
            raise ValueError("İkinci hattın numarasını uluslararası biçimde yaz (ör. +90 5xx xxx xx xx).")

        async def go():
            client = await self._connect()
            if await client.is_user_authorized():
                await self._me(client)
                await self._close()
                return
            sent = await client.send_code_request(phone)
            self._phone, self._hash = phone, sent.phone_code_hash
            how = {"SentCodeTypeApp": "ikinci hesabın Telegram uygulamasına (“Telegram” sohbeti)", "SentCodeTypeSms": "SMS ile",
                   "SentCodeTypeCall": "sesli aramayla", "SentCodeTypeFragmentSms": "Fragment üzerinden",
                   "SentCodeTypeEmailCode": "e-posta ile"}.get(type(sent.type).__name__, "Telegram üzerinden")
            self.st.update(state="kod", me="", label="Giriş kodu %s gönderildi." % how)
        self._guard(go())
        return self.status()

    def login_code(self, code):
        code = "".join(ch for ch in str(code or "") if ch.isdigit())
        if not code:
            raise ValueError("Telegram'ın gönderdiği kodu yaz.")
        if not (self._phone and self._hash and self.client):
            raise ValueError("Önce “Giriş yap”a basıp kod iste.")

        async def go():
            try:
                await self.client.sign_in(phone=self._phone, code=code, phone_code_hash=self._hash)
            except errors.SessionPasswordNeededError:
                self.st.update(state="sifre", label="Bu hesapta iki adımlı doğrulama açık: şifresini yaz.")
                return
            await self._me(self.client)
            self._phone = self._hash = None
            await self._close()
        self._guard(go())
        return self.status()

    def login_password(self, password):
        if not password:
            raise ValueError("İki adımlı doğrulama şifresini yaz.")
        if not self.client:
            raise ValueError("Önce “Giriş yap”a basıp kod iste.")

        async def go():
            await self.client.sign_in(password=password)
            await self._me(self.client)
            self._phone = self._hash = None
            await self._close()
        self._guard(go())
        return self.status()

    def logout(self):
        """Oturumu Telegram'da sonlandırır ve oturum dosyasını siler."""
        async def go():
            try:
                client = await self._connect()
                if await client.is_user_authorized():
                    await client.log_out()               # sunucudaki oturumu kapatır, dosyayı siler
            except Exception:
                pass
            await self._close()
        if HAVE and self.has_session():
            try:
                self._guard(go())
            except ValueError:
                pass
        for ext in (".session", ".session-journal"):
            try:
                os.remove(self.base + ext)
            except OSError:
                pass
        self._phone = self._hash = None
        self.st.update(state="yok", me="", label="Oturum kapatıldı.")
        return self.status()

    def _guard(self, coro, timeout=60):
        """Giriş işlemlerini çalıştırır; Telegram hatalarını Türkçe ValueError'a çevirir."""
        try:
            return self._run(coro, timeout)
        except ValueError:
            raise
        except Exception as e:
            raise ValueError(self._explain(e)[1])

    # ------------------------------------------------------------ hata açıklamaları
    @staticmethod
    def _explain(e):
        """(durum, Türkçe açıklama). durum: 'busy' = geçici, yeniden denenebilir | 'fail' = yeniden denemek boşuna."""
        n = e.__class__.__name__
        if HAVE:
            if isinstance(e, errors.FloodWaitError):
                return "busy", "Telegram %d sn beklemeni istiyor (çok sık istek)." % getattr(e, "seconds", 60)
            table = {
                "ApiIdInvalidError": "api_id / api_hash geçersiz: my.telegram.org'daki değerleri denetle.",
                "PhoneNumberInvalidError": "Telefon numarası geçersiz: uluslararası biçimde yaz (+90…).",
                "PhoneNumberBannedError": "Bu numara Telegram tarafından engellenmiş.",
                "PhoneCodeInvalidError": "Kod yanlış.",
                "PhoneCodeExpiredError": "Kodun süresi dolmuş: “Giriş yap”a yeniden bas.",
                "PasswordHashInvalidError": "İki adımlı doğrulama şifresi yanlış.",
                "UserPrivacyRestrictedError": "Ana hesabın gizlilik ayarı bu hesaptan gelen aramaya izin vermiyor "
                                              "(Telegram → Ayarlar → Gizlilik ve Güvenlik → Aramalar).",
                "UserIsBlockedError": "Ana hesap ikinci hesabı engellemiş.",
                "UsernameNotOccupiedError": "Aranacak kullanıcı adı bulunamadı.",
                "UsernameInvalidError": "Aranacak kullanıcı adı geçersiz.",
                "AuthKeyUnregisteredError": "İkinci hesabın oturumu geçersiz: yeniden giriş yap.",
                "ParticipantVersionOutdatedError": "Ana hesabındaki Telegram uygulaması bu aramayı desteklemiyor (uygulamayı güncelle).",
                "CallProtocolFlagsInvalidError": "Telegram arama isteğini kabul etmedi (protokol).",
            }
            if n in table:
                return "fail", table[n]
            if isinstance(e, errors.RPCError):
                return "fail", "Telegram hatası: %s" % (getattr(e, "message", "") or n)
        if isinstance(e, (ConnectionError, OSError, asyncio.TimeoutError, TimeoutError)):
            return "busy", "Telegram'a bağlanılamadı (%s)." % (str(e)[:60] or n)
        return "fail", "%s: %s" % (n, str(e)[:120])

    # ------------------------------------------------------------ çaldırma
    def ring(self, target, seconds=35):
        """Ana hesabı arar; telefon 'seconds' sn çalar. Dönüş: (durum, açıklama, ayrıntı).
        durum: 'ok' (çaldı ve açıldı / reddedildi: kullanıcı gördü) | 'missed' (çaldı, yanıt yok) |
               'busy' (geçici sorun: yeniden denenebilir) | 'fail' (yeniden denemek boşuna) |
               'cancel' (hangup() ile kesildi: uyarı çalarken görüldü)."""
        target = str(target or "").strip()
        seconds = max(10, min(80, int(seconds or 35)))
        try:
            self._creds()
            return self._run(self._ring(target, seconds), timeout=seconds + 60)
        except ValueError as e:
            return "fail", str(e), ""
        except Exception as e:
            st, msg = self._explain(e)
            return st, msg, e.__class__.__name__

    def hangup(self):
        """Süren çaldırmayı hemen bitirir (uyarı görüldü). Her iş parçacığından çağrılabilir; arama yoksa bir şey yapmaz."""
        ev, loop = self._stop, self.loop
        if ev is not None and loop is not None:
            self._cancel = True
            try:
                loop.call_soon_threadsafe(ev.set)
            except RuntimeError:
                pass

    def close(self):
        """Uygulama kapanırken: süren arama kesilir, açık bağlantı kapatılır (oturum dosyası düzgün kaydedilsin)."""
        if self.loop is None:
            return
        self.hangup()
        if self._busy.acquire(timeout=4):            # süren işin (aramayı kapatma isteğinin) bitmesini kısa süre bekle
            self._busy.release()
        if self.client is not None:
            try:
                self._run(self._close(), timeout=5)
            except Exception:
                pass

    async def _ring(self, target, seconds):
        info = {"id": None, "received": False, "result": None, "reason": ""}
        done = asyncio.Event()
        client = None
        self._stop, self._cancel = done, False

        async def on_update(update):                 # aramanın durumu: cihaza ulaştı / açıldı / kapandı
            pc = getattr(update, "phone_call", None)
            if pc is None or info["id"] is None or getattr(pc, "id", None) != info["id"]:
                return
            if isinstance(pc, types.PhoneCallWaiting):
                info["received"] = info["received"] or bool(pc.receive_date)
            elif isinstance(pc, types.PhoneCallAccepted):
                info["result"] = "acildi"
                done.set()
            elif isinstance(pc, types.PhoneCallDiscarded):
                info["reason"] = type(pc.reason).__name__.replace("PhoneCallDiscardReason", "") if pc.reason else ""
                info["result"] = "reddedildi" if isinstance(pc.reason, types.PhoneCallDiscardReasonBusy) else "kapandi"
                done.set()

        try:
            client = await self._connect()
            if not await client.is_user_authorized():
                self.st.update(state="yok", me="", label="Giriş yapılmadı (oturum yok ya da geçersiz).")
                return "fail", "ikinci hesap bağlı değil (Ayarlar → Telefon araması → Giriş yap).", ""
            me = await self._me(client)
            try:
                peer = await client.get_input_entity(norm_phone(target) if target[:1] in "+0123456789" else target)
            except ValueError:
                return "fail", ("aranacak hesap bulunamadı. Kullanıcı adını @ad biçiminde yaz; numara yazdıysan o numara "
                                "ikinci hesabın kişilerinde kayıtlı olmalı."), ""
            if getattr(peer, "user_id", None) == me.id or isinstance(peer, types.InputPeerSelf):
                return "fail", "aranacak hesap ikinci hesabın kendisi: “Aranacak hesap” alanına ANA hesabını yaz.", ""
            if self._cancel:                         # bağlanırken uyarı görüldü: hiç arama
                return "cancel", "uyarıyı gördüğün için arama yapılmadı.", ""
            client.add_event_handler(on_update, events.Raw(types.UpdatePhoneCall))
            dh = await client(functions.messages.GetDhConfigRequest(version=0, random_length=256))
            g_a_hash, _a = dh_public(dh.g, dh.p, getattr(dh, "random", b""))
            res = await client(functions.phone.RequestCallRequest(
                user_id=peer, random_id=secrets.randbelow(0x7FFFFFFF), g_a_hash=g_a_hash,
                protocol=types.PhoneCallProtocol(min_layer=65, max_layer=92, udp_p2p=True, udp_reflector=True,
                                                 library_versions=LIB_VERSIONS)))
            call = res.phone_call
            info["id"] = call.id
            ref = types.InputPhoneCall(id=call.id, access_hash=call.access_hash)
            t0 = time.time()
            try:
                await asyncio.wait_for(done.wait(), timeout=seconds)
            except asyncio.TimeoutError:
                pass
            took = int(time.time() - t0)
            if self._cancel and info["result"] is None:
                info["result"] = "iptal"
            detail = "süre %d sn · cihaza ulaştı: %s%s" % (took, "evet" if info["received"] else "doğrulanamadı",
                                                           " · kapanma nedeni: " + info["reason"] if info["reason"] else "")
            if info["result"] != "reddedildi" and info["result"] != "kapandi":      # hâlâ açık: biz kapatalım
                try:
                    await client(functions.phone.DiscardCallRequest(
                        peer=ref, duration=0, connection_id=0,
                        reason=types.PhoneCallDiscardReasonHangup() if info["result"] == "acildi" else types.PhoneCallDiscardReasonMissed()))
                except Exception:
                    pass
            if info["result"] == "iptal":
                return "cancel", "uyarıyı gördüğün için zil %d sn sonra susturuldu." % took, detail
            if info["result"] == "acildi":
                return "ok", "telefon çaldı ve aramayı açtın.", detail
            if info["result"] == "reddedildi":
                return "ok", "telefon çaldı ve aramayı reddettin.", detail
            if info["result"] == "kapandi":
                if took < 6 and not info["received"]:
                    return "busy", "arama çalmadan kapandı (%s); telefon çevrimdışı olabilir." % (info["reason"] or "neden yok"), detail
                return "missed", "telefon çaldı, yanıt verilmedi.", detail
            return "missed", ("telefon %d sn çaldı, yanıt verilmedi." % took if info["received"] else
                              "arama %d sn sürdü, yanıt verilmedi (telefonun aramayı aldığı doğrulanamadı)." % took), detail
        finally:
            self._stop = None
            if client is not None:
                try:
                    client.remove_event_handler(on_update)
                except Exception:
                    pass
            await self._close()
