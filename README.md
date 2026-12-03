# KO Takip

Knight Online için farm takip uygulaması (Windows). Farm sırasında topladığın coin'i ve düşen eşyaları kendiliğinden
sayar, saatlik kazancını ve masrafını hesaplar; karakterin ölünce, bağlantı kopunca ya da envanter dolunca haber verir.

Yalnızca oyun penceresinin görüntüsüne bakar: oyuna tuş göndermez, oyunun belleğini okumaz, dosyalarına dokunmaz.

**[KO_Takip.exe'yi indir](https://github.com/enginozturk28/ko_analiz/releases/latest/download/KO_Takip.exe)** ·
[sürüm notları](https://github.com/enginozturk28/ko_analiz/releases/latest)

## Neler yapar

- **Sayım:** drop ve coin (kişi bazında), kesilen mob, saatlik hız, tahmini kazanç ve TL karşılığı
- **Parti:** karakterini ve parti üyelerini kendiliğinden tanır; "Ben" ve "Parti" görünümü, üyelerin can barları
- **Uyarılar:** ölüm, bağlantı kopması, oyunun donması, partinin azalması, envanterin dolması, Genie'nin durması ve
  düşük can; sesle, ekrandaki şeritle ve Telegram'la haber verir, istersen telefonunu da arar
- **Masraf ve net kazanç:** Genie, Magic Hammer ve iksir giderleri
- **Eşyalar:** fiyat listesi, değerli eşya işareti, + seviyesine göre fiyat; değerli eşyaların piyasa fiyatı
  (Pazar Fiyat API, kendi anahtarınla)
- **Raporlar:** oturum raporu, geçmiş, spot karşılaştırması, oturum hedefi
- **Pencereler:** oyunun üstünde duran saydam mini pencere ve küçük özet penceresi
- **Sağlama:** sayılan coin cüzdandaki artışla karşılaştırılır; satırı kaçan coin cüzdandan tamamlanır

## Kurulum

1. [KO_Takip.exe](https://github.com/enginozturk28/ko_analiz/releases/latest/download/KO_Takip.exe) dosyasını indir,
   boş bir klasöre koy ve çalıştır. Kurulum gerekmez (Windows 10 / 11, 64 bit).
2. Oyun açıkken **Kurulum → Otomatik bul → Kaydet**.
3. **Canlı → Takibi başlat**.

### Windows "güvenli değil" diyorsa

Exe imzasız olduğu için Windows, tarayıcıyla indirilen dosyayı ilk açılışta sorar. Bu bir virüs uyarısı değildir.

- Mavi pencerede (**Windows kişisel bilgisayarınızı korudu**) önce **Ek bilgi**'ye, sonra **Yine de çalıştır**'a bas.
- Ya da dosyaya sağ tıkla → **Özellikler** → **Engellemeyi kaldır** → Tamam.
- Tarayıcı indirmeyi tutuyorsa indirilenler listesinde **Sakla**'yı seç.

Bu yalnızca ilk indirmede olur; sonraki güncellemeler uygulamanın içinden gelir. Dosyanın SHA-256 özeti
[surum.json](surum.json) içinde yazar; `Get-FileHash KO_Takip.exe` çıktısıyla karşılaştırabilirsin.

### Kendin derlemek istersen

Kendi bilgisayarında derlenen exe için Windows bu uyarıyı vermez.

1. Depoyu indir: `git clone https://github.com/enginozturk28/ko_analiz.git` (ya da **Code → Download ZIP**).
2. `Kur_ve_Baslat.bat` dosyasını bir kez çalıştır: Python, Tesseract ve gerekli paketleri kurar, uygulamayı kaynaktan
   açar. İstersen hep böyle de kullanabilirsin; exe gerekmez.
3. Exe için aynı klasörde `python yayinla.py --sadece-derle --test-yok` komutunu çalıştır; `KO_Takip.exe` birkaç
   dakikada oluşur.

## Bilmen gerekenler

- Mesaj kutusu oyunda görünür olmalı; partideysen parti paneli de.
- Envanter açıkken altın ve envanterin doluluğu da izlenir. Kapanırsa sayım mesaj kutusundan sürer.
- Oyunu simge durumuna küçültme; önüne başka pencere açabilirsin.
- Oyunun mesajları İngilizce olmalı (uygulama "Picked up … Coins." gibi satırları okur).
- İlk dakikalarda rakamları ve sık gelen satırları o bilgisayarda öğrenir; sonrasında çok az işlemci kullanır.
- Mini pencere için oyun "pencere" ya da "kenarlıksız pencere" kipinde olmalı.

Ayrıntılar ve bütün sürüm notları: [OKU_BENI.txt](OKU_BENI.txt)

## Güncelleme

Uygulama açılışta ve 6 saatte bir yeni sürüm var mı diye bakar. Varsa üstteki sürüm etiketi altın rengine döner;
tıklayınca yeni exe iner, boyutu ve SHA-256 özeti doğrulanır, uygulama yeni sürümle yeniden açılır. Ayarların, eşya
listen ve geçmişin yerinde kalır.

## Verilerin

Her şey kendi bilgisayarında, exe'nin yanındaki dosyalarda durur: ayarlar, eşya listesi, geçmiş, raporlar ve ekran
görüntüleri. Uygulama internete yalnızca güncelleme denetimi için ve senin açtığın özellikler (Telegram, piyasa
fiyatı) için bağlanır.

## Geliştirenler için

Kaynaktan çalıştırmak için `Kur_ve_Baslat.bat` (Python, Tesseract ve paketleri kurar) ya da `python ko_baslat.py`.

| Bölüm | Dosyalar |
|---|---|
| Okuma | `capture.py`, `autodetect.py`, `detectors.py`, `digits.py`, `linemem.py`, `tracker.py`, `core.py` |
| Uygulama | `engine.py`, `runtime.py`, `webserver.py`, `webui/`, `shell.py`, `overlay.py`, `tray.py` |
| Bildirim, fiyat, güncelleme | `ko_telegram.py`, `ko_arama.py`, `market.py`, `itemdb.py`, `updater.py` |
| Testler | `python testler/calistir.py` (~13 dk) · `--hizli` (~6 dk) · `python testler/duzenek.py` arayüzü oyun olmadan açar |
| Derleme ve yayın | `python yayinla.py --sadece-derle`; ayrıntılar dosyanın başında |

Exe depoda durmaz: her sürümün exe'si [Releases](https://github.com/enginozturk28/ko_analiz/releases) sayfasına
yüklenir, sürüm bilgisi `surum.json` dosyasındadır. Derlenen exe ve kişisel dosyalar (ayarlar, geçmiş, raporlar)
`.gitignore` ile depo dışında tutulur.
