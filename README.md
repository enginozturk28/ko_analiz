# KO Takip

Knight Online için farm takip uygulaması (Windows). Sadece oyun görüntüsüne bakar (OCR + piksel ölçümü);
oyuna dokunmaz, oyun belleğini okumaz.

- Drop ve coin sayımı (kişi bazında), tahmini kazanç; saatlik hız "coin + drop" ve "sadece coin" olarak ayrı ayrı
- Kesilen mob sayacı (saatte kaç mob, mob başına coin); kazancın TL karşılığı (GB fiyatı elle girilir)
- Değerli eşyaların piyasa fiyatı Pazar Fiyat API'sinden (kendi API anahtarınla; *Ayarlar → Fiyatlar*)
- Ben / Parti görünümü (parti kazancında diğer üyeler için coin tahmini)
- Ölüm, bağlantı kopması, oyun donması, parti, envanter, Genie ve can uyarıları (ses, şerit, Telegram)
- Bölgelerin otomatik bulunması; oyunun üstünde saydam mini pencere (kritik sayılar) ve üstte duran küçük pencere
- Oturum hedefi, kazanç eğilimi çizgisi, değerli dropların zaman çizgisi
- Masraf ve net kazanç (Genie, Magic Hammer, iksirler); Telegram'da düğmeli menü; isteğe bağlı telefon araması
  (kritik uyarıda ikinci Telegram hesabın ana hesabını arar; görürsen iptal olur)
- Eşya türleri: normal, değerli, kazanç dışı (sayılır ama kazanca katılmaz), değersiz
- + seviyesi: her drop +1 sayılır; farklı düşen drop elle işaretlenir, eşyaya + seviyesine göre fiyat girilebilir
- Oturum raporları, geçmiş, spot karşılaştırması
- Uygulama içinden güncelleme; fiyat listesi güncellemeyle birlikte gelir

## Kullanım

1. Bu depodan **KO_Takip.exe** dosyasını indir, boş bir klasöre koy ve çalıştır. Python ya da başka kurulum gerekmez.
2. Oyun açıkken **Kurulum → Otomatik bul → Kaydet**, sonra **Canlı → Takibi başlat**.
3. Ayrıntılar: [OKU_BENI.txt](OKU_BENI.txt)

Ayarlar, eşya listesi, geçmiş ve raporlar exe'nin yanındaki dosyalarda tutulur; güncelleme bunlara dokunmaz.

## Güncelleme

Uygulama açılışta ve 6 saatte bir bu depodaki `version.json` dosyasına bakar. Yeni sürüm varsa üstteki sürüm
etiketi altın rengine döner; tıklayınca yeni exe iner, boyutu ve SHA-256 özeti doğrulanır, uygulama yeni sürümle
yeniden açılır. *Ayarlar → Güncelleme* altından otomatik kurulum açılabilir.

## Geliştirme / yayınlama (yazar)

- `Kur_ve_Baslat.bat` — kaynak koddan çalıştırır (Python + Tesseract'ı kurar); `ko_baslat.py` başlatıcıdır
  (`--klasik`: eski tkinter arayüzü).
- Yapı: `engine.py` (arayüzden bağımsız motor) → `webserver.py` (yalnızca 127.0.0.1, anahtarlı yerel sunucu) →
  `webui/` (arayüz) → `shell.py` (Edge uygulama kipi penceresi) · `overlay.py` (oyun üstü saydam mini pencere).
  Okuma: `capture.py`, `detectors.py`, `autodetect.py`, `tracker.py`. Bildirim: `ko_telegram.py` (bot, menü,
  CallMeBot) · `ko_arama.py` (ikinci Telegram hesabıyla çaldırma; Telethon).
- `yayinla.py` — derleme ve yayın tek dosyada: `python yayinla.py --surum 4.9 --not "..." --evet` sürüm numarası →
  `KO_Takip.exe` (PyInstaller + gömülü Tesseract) → `version.json` → `git commit` + `git push`. Yalnızca exe için
  `--sadece-derle`. Yazarın eşya listesinden `esyalar.varsayilan.json` (dağıtılan fiyat listesi) üretilir.

Kişisel dosyalar (`ko_takip.json`, `gecmis.json`, `esyalar.json`, `durum.json`, `Raporlar\`, ikinci hesabın oturumu
`ko_arama.session`) `.gitignore` ile
depo dışında tutulur.
