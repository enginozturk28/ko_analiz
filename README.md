# KO Takip

Knight Online için farm takip uygulaması (Windows). Sadece oyun görüntüsüne bakar (OCR + piksel ölçümü);
oyuna dokunmaz, oyun belleğini okumaz.

- Drop ve coin sayımı (kişi bazında), tahmini kazanç; saatlik hız "coin + drop" ve "sadece coin" olarak ayrı ayrı
- Kesilen mob sayacı (saatte kaç mob, mob başına coin); kazancın TL karşılığı (GB fiyatı elle girilir)
- Değerli eşyaların piyasa fiyatı Pazar Fiyat API'sinden (kendi API anahtarınla; *Ayarlar → Fiyatlar*)
- Ben / Parti görünümü (parti kazancında diğer üyeler için coin tahmini)
- Karakterin ve parti üyeleri kendiliğinden tanınır (sol üstteki ad satırı ve parti paneli); ad yazmak gerekmez
- Ölüm, bağlantı kopması, oyun donması, parti, envanter, Genie ve can uyarıları (ses, şerit, Telegram)
- Bölgelerin otomatik bulunması; oyunun üstünde saydam mini pencere (kritik sayılar) ve üstte duran küçük pencere
- Oturum hedefi, kazanç eğilimi çizgisi, değerli dropların zaman çizgisi
- Masraf ve net kazanç (Genie, Magic Hammer, iksirler); Telegram'da düğmeli menü; isteğe bağlı telefon araması
  (kritik uyarıda ikinci Telegram hesabın ana hesabını arar; görürsen iptal olur)
- Eşya türleri: normal, değerli, kazanç dışı (sayılır ama kazanca katılmaz), değersiz
- + seviyesi: her drop +1 sayılır; farklı düşen drop elle işaretlenir, eşyaya + seviyesine göre fiyat girilebilir
- Oturum raporları, geçmiş, spot karşılaştırması
- Coin sağlaması (gözlem): sayılan coin, envanterdeki altının artışıyla karşılaştırılır; kaçan satır görünür olur
- Uygulama içinden güncelleme; fiyat listesi güncellemeyle birlikte gelir

## Kullanım

1. [Releases](https://github.com/enginozturk28/ko_analiz/releases/latest) sayfasından **KO_Takip.exe** dosyasını
   indir, boş bir klasöre koy ve çalıştır. Python ya da başka kurulum gerekmez.
2. Oyun açıkken **Kurulum → Otomatik bul → Kaydet**, sonra **Canlı → Takibi başlat**.
3. Ayrıntılar: [OKU_BENI.txt](OKU_BENI.txt)

Ayarlar, eşya listesi, geçmiş ve raporlar exe'nin yanındaki dosyalarda tutulur; güncelleme bunlara dokunmaz.

## Güncelleme

Uygulama açılışta ve 6 saatte bir bu depodaki `surum.json` dosyasına bakar. Yeni sürüm varsa üstteki sürüm
etiketi altın rengine döner; tıklayınca yeni exe GitHub Releases'ten iner, boyutu ve SHA-256 özeti doğrulanır,
uygulama yeni sürümle yeniden açılır. *Ayarlar → Güncelleme* altından otomatik kurulum açılabilir.

4.18 ve öncesi `version.json` dosyasına ve depodaki (Git LFS) exe'ye bakar; bu ikisi 4.19'da dondu (köprü sürüm):
eski sürümler oradan 4.19'a güncellenir, 4.19 da sonrakileri `surum.json` üzerinden görür.

## Geliştirme / yayınlama (yazar)

- `Kur_ve_Baslat.bat` — kaynak koddan çalıştırır (Python + Tesseract'ı kurar); `ko_baslat.py` başlatıcıdır
  (`--klasik`: eski tkinter arayüzü).
- Yapı: `engine.py` (arayüzden bağımsız motor) → `webserver.py` (yalnızca 127.0.0.1, anahtarlı yerel sunucu) →
  `webui/` (arayüz) → `shell.py` (Edge uygulama kipi penceresi) · `overlay.py` (oyun üstü saydam mini pencere).
  Okuma: `capture.py`, `detectors.py`, `autodetect.py`, `tracker.py`; `runtime.py` iki arayüzün ortak çalışma
  zamanıdır (dosya yolları, hata kaydı, oyunu okuyan işçi). `ko_takip.py` yalnızca eski tkinter arayüzüdür.
  `digits.py` rakam okuyucudur: rakamları şeklinden tanır, şekilleri kullanıcının kendi ekranında Tesseract'tan
  öğrenir. 4.20'den itibaren altını ve coin tutarını önce o okur; emin olmadığında Tesseract okur.
  5.0: `linemem.py` satır belleğidir (mesaj kutusunda daha önce görülmüş satır Tesseract'a sorulmadan tanınır,
  işe yaramadığı öğrenilmiş satır okunmaz), `hazir_rakam.py` cüzdan rakamlarının hazır şekilleri, `ocrpaket.py`
  Tesseract'ın exe'nin dışında bir paket olarak bulunup indirilmesidir (varsayılan derleme Tesseract'ı yine gömer).
  Bildirim: `ko_telegram.py` (bot, menü, CallMeBot) · `ko_arama.py` (ikinci Telegram hesabıyla çaldırma; Telethon).
- Testler: `python testler/calistir.py` (hepsi, ~12 dk) · `--hizli` (gerçek görüntü taramaları hariç, ~5 dk) ·
  `python testler/calistir.py karakter` (adı uyanlar). Testler çalışan uygulamaya ve kişisel dosyalara dokunmaz.
  Oyundan alınmış gerçek görüntüler depoda yoktur; onları isteyen bölümler `Raporlar/Goruntuler` ve
  `testler/veri/` klasörlerine bakar, yoksa atlanır. `python testler/duzenek.py` arayüzü oyun olmadan, örnek
  verilerle açar (adres çıktıya yazılır).
- `yayinla.py` — derleme ve yayın tek dosyada: `python yayinla.py --surum 4.20 --not "..." --evet` sürüm numarası →
  `KO_Takip.exe` (PyInstaller + gömülü Tesseract) → kaynak `git push` → exe GitHub Releases'e (`gh`) →
  `surum.json` + `git push` (duyuru en son: yarıda kalan yayın kimseyi bozuk güncellemeye götürmez; aynı komut
  kaldığı yerden sürer). Yalnızca exe için `--sadece-derle`. Yazarın eşya listesinden `esyalar.varsayilan.json`
  (dağıtılan fiyat listesi) üretilir. Derlemeden ve yayından önce hızlı testler çalışır; biri geçmezse durur
  (`--test-yok` ile atlanır). Yayın düzeni `testler/test_yayin.py` ile GitHub'a dokunmadan sınanır.

Kişisel dosyalar (`ko_takip.json`, `gecmis.json`, `esyalar.json`, `durum.json`, `oturum_devam.dat`,
`rakam_sablon.dat`, `Raporlar\`, ikinci hesabın oturumu `ko_arama.session`) `.gitignore` ile depo dışında tutulur.
Ayarlar, eşya listesi, geçmiş ve oturum kaydı diske zorlanarak yazılır ve bir önceki sürümleri `<dosya>.onceki`
adıyla saklanır (`safeio.py`; okunamayan dosya `<dosya>.bozuk` olur). Bu kopyalar da kişiseldir ve depo dışındadır.
