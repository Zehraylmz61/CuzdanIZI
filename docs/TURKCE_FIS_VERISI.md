# Türkçe fiş ve kısaltma verisi

Farklı marketlerde aynı kısaltma farklı ürünler için kullanılabilir. Okuma, satırın rolü ve harcama kategorisi ayrı etiketlenmelidir. Kaggle işlem tabloları tek başına fiş görüntüsü okumayı öğretmez.

Poşet, kâğıt poşet, bez alışveriş çantası gibi taşıma ürünleri **Diğer** kategorisindedir. Tanınan ürünün kategori eşlemesi yoksa da **Diğer** seçilir. Ürünün kendisi tanınmıyorsa **Kategori seç** boş bırakılır; düşük model güveni otomatik olarak Diğer sayılmaz. Adisyon bağlamı da tanınmayan bir ürünün kategorisini zorla doldurmaz. Çöp/buzdolabı poşeti gibi özel ev ürünleri kendi kategorilerinde kalır.

## Uygulamada veri biriktirme

Fiş önizlemesinde yanlış ürün adını ve kategorisini düzelt. **Düzelttiğim ürün adlarını bu işletme için hatırla** seçeneği açıkken kaydet. Eşleşme işletme ve belge türüne göre saklanır. Örneğin aynı kısa kod başka markette otomatik kullanılmaz. Bu işlem model ağırlıklarını yeniden eğitmez; onaylı bir eşleştirme tablosunu günceller.

**Onayladığım ürün eşleştirmelerini veri seti olarak indir** bağlantısı `/api/training-data/export` üzerinden JSONL verir. Alanlar: `merchant`, `document_type`, `raw_description`, `canonical_description`, `category`, `reviewed`. Buradaki `raw_description` ayrıştırıcının temizlediği ürün açıklamasıdır; birebir ham OCR satırı değildir. Görüntü ve kelime kutusu tutulmadığından `image_path` ve `word_boxes` boş kalır. Bu veri OCR sonrası ürün adı normalleştirme ve kategori eğitimi içindir. Test kayıtlarının veya otomatik tahminlerin tamamı eğitim etiketi sayılmaz.

## Görüntü okumayı eğitmek için gerekenler

Orijinal fiş görüntüsü, birebir insan transkripti, işletme/şube kimliği, satır veya kelime kutuları ve satır rolü gerekir. Rol değerleri: ürün, toplam, ara toplam, indirim, ödeme, vergi ve başlık. Ürün satırlarında ayrıca standart ürün adı, kategori, adet, birim fiyat ve satır toplamı etiketlenir. Ham transkriptte kısaltmayı genişletme: `SENPILIC BAGET` görünüyorsa transkript de böyle olmalı; `piliç baget` standart ürün adı alanına yazılır.

Başlangıç pilotu için farklı zincir ve küçük işletmelerden birkaç yüz fiş hedeflenebilir. Farklı yazıcı, ışık, açı, silik baskı ve adisyon düzenlerini kapsa. Aynı fişin fotoğrafı veya çoğaltılmış biçimi ayrı veri bölümlerine girmemeli. Görüntüler bu sürümde otomatik saklanmaz; bu koleksiyon ayrıca hazırlanır.

Eğitim/doğrulama/test ayrımını fiş ve işletme gruplarıyla yap. Yeni market genellemesini ölçmek için bazı işletmeleri tamamen teste ayır. Kısaltma sözlüğüne test fişlerinden bilgi ekleyip aynı fişlerde başarı raporlama.

Ölçümler: OCR için CER/WER; ürün/toplam/ödeme ayrımı için rol bazında precision/recall/F1; kategori için macro F1 ve sınıf bazında rapor; toplam tutar için tam eşleşme; ürün yakalama için eksik/fazla satır oranı. Elle yazılmış regresyon örnekleri gerçek görüntü OCR başarısı değildir.

25.11.2026 güncellemesi: `BELGE NO` ve `ETTN` belge bilgisi olarak dışlanır. Fiyatla eşleşmeyen isimler veya birden fazla fiyat içeren belirsiz satırlar otomatik ürün listesine eklenmez; uyarılar ve satır eşleştirme ayrıntıları üzerinden kontrol edilir. `Kalem ekle` eksik ürünleri elle tamamlama içindir. Sıfır/boş tutarlı otomatik ürün üretilmez. Kullanıcının yeni kuralı, önceki belirsiz ürünleri boş tutarla listeleme davranışının yerini alır.

Hulusiaa'nın gıda kataloğu ve ürün kategori veri seti yalnız **metin sınıflandırıcısına** eklenmiştir. Görüntü veya OCR altın transkripti içermez; bu kaynaklarla OCR ağırlıkları güncellendiği iddia edilmez. Kaynak kategori eşlemeleri ve kaynaklar arası aile ayrımı `scripts.normalize_hulusiaa` / `scripts.prepare_data`, denetim `reports/hulusiaa-data.json` içindedir. Önce/sonra sınıflandırma testi OCR hatalarını içermez; gerçek fişlerde uçtan uca başarı ayrıca ölçülmelidir.

## Uygulanan OCR uyarlaması

26.11.2026: `Üdenecek KDV Dahil Tutar` gibi başlangıç harfi karışmış toplam ifadeleri ve satırın ortasındaki bağımsız KDV sözcüğü yapısal bilgi olarak ayrılır. Tatlı/bisküvi/çikolata/süt dilimi fiş kısaltmaları gıda sözlüğüne eklendi; ağırlık eğitimi yapılmadı. Toplam farkı varsa en küçük fiyatlardan başlayarak sınırlı sayıda, yüksek güvenli okunmuş fiyat da ilk rakamı kapsayan geniş sol kırpımla kontrol edilir. Fiyat değişikliği en az iki varyantın %95 üzeri tanıyıcı güveniyle aynı metni okumasına bağlıdır; tutar toplam farkından hesaplanmaz. `scripts.verify_price_crop` gerçek Paddle tanıyıcısını kontrollü sentetik 59,00 görüntüsünde sınar; özgün kullanıcı fişindeki başarıyı ölçmez. Bu kontrol sırasında eğitim veya kayıtlı harcama güncellemesi yapılmaz.

Gerçek inceleme dosyasıyla satır düzeltmesi: `tests/fixtures/market_folded_ocr.json`, kullanıcı OCR çıktısının başlık/kişisel bilgilerden arındırılmış ürün ve özet kutularıdır; sentetik koordinat değildir. Dörtgen örtüşmesi aynı fiziksel fiyatın `*55,00` / `55,00` tekrarını ve güçlü KDV kutusu içindeki zayıf, küçük algılama parçasını ayırır. Farklı konumdaki aynı ürünler korunur. Fiyatlar KDV'den önce ürün adıyla eşleştirilir; KDV yakınındaki fiyat kutusunun eğimiyle bağlanır. Geniş satırda düşük güvenli ad, yüksek güvenli fiyatı tekrar okumaya zorlamaz; gerekli tekrar okuma zayıf özgün kutuyla sınırlanır. Çıkarımın her tekrar aşamasından sonra örtüşen kutular denetlenir; servis `ocr.box_cleanup` içinde aşama ve sayıyı bildirir.

Bu örnekte 12 ürün / 767,00 TL ve 5 eşleştirme uyarısı, aynı gerçek kutularla 14 ürün / 823,00 TL ve 0 uyarı oldu. Kontrol `python -m scripts.replay_ocr_review` ile tekrarlanır. Bu bir koordinat regresyonudur; özgün fotoğrafın yeniden okunması veya yeni marketlerde doğruluk ölçümü değildir. Ağırlık eğitimi yapılmadı.

Son fiyat-üstte/ad-altta düzen desteği: RWC/RCK vergi sınıfı, adet ve birim fiyat sütunları ürün olarak alınmaz; basılı satır toplamı altındaki SKU/ad satırıyla bağlanır. Genel market hizalamasında yerel/genel eğim ve yatay konum yöntemleri karşılaştırılır; eşit kanıtlı çelişkiler reddedilir. Bu, sınıflandırıcı eğitimi veya OCR ağırlığı güncellemesi değildir.

**Veri ihtiyacı:** Ürün katalogları kategori adlarını, OCR kırpımları karakter tanımayı destekler. Yerleşim modeli için aynı fişteki `product_name`, `quantity`, `unit_price`, `line_total`, `tax`, `payment`, `document_total` kutuları ve `product_name → line_total` bağlantıları insan tarafından işaretlenmelidir. Market/fiş grupları eğitim ve test arasında paylaşılmamalıdır. Mevcut tahminler doğrulanmadan etiket yapılmaz.

İnceleme ekranındaki **OCR inceleme dosyasını indir**, `kind=receipt_layout_review` JSON üretir: özgün dosya SHA256, okunan sözcük/dörtgenler, `ocr_processed_image` koordinat bilgisi, ham/düzeltilmiş metin ve ekrandaki öneri kalemleri. `reviewed=false`; görüntü içermez ve otomatik eğitim başlatmaz. İnceleyen kişinin doğru ad ve tutar sözcüklerini kaynak kutularıyla bağlaması, yanlış/fazla satırları ayırması ve etiketleri ayrıca onaylaması gerekir. OCR yönü/değişen koordinatlar görüntüyle birlikte doğrulanmalıdır. Bu çıktı hazır bir doğrulanmış eğitim seti değildir.

Son AD/Nacho düzeltmesi: Fiyatlar atamadan önce karşılıklı en yakınlık kontrolünden geçer; ilk isim eksikken o fiyatın sonraki ismi kapması engellenir. Eşleşmeyen fiyatlar yeniden tespit sırasının başına alınır ve daha geniş komşu satır bağlamı kullanılır. Toplam farkı taraması ilk görünen ürünün üstünü de kapsar; daha düşük öncelikli adet/gürültü satırları tarama bütçesini tüketemez. `ad`, `adet`, `×`, ayrı satıra taşan birim fiyat ve sayı + ad + fiyat biçimleri miktar/birim fiyat olarak ayrılır. BİM test metni 7 ürün ve 272,38 TL içerir; 1 TL birim fiyat ürün değildir. Yeni kağıt mendil/bitişik makarna eşleşmeleri sözlüktür; OCR veya ML ağırlığı eğitimi sayılmaz.

Son satır eşleştirme güncellemesinde fiyat ve KDV kutuları uzun ürün adı kutusunun kendi dörtgen eğimine göre yerleştirilir. Eşleşmeyen tek bir fiyat için bile metin sırasına dayalı fiyat taşıma kapalıdır. Yüksek güvenli metin sözcüklerini kaybeden veya uzun bir ürünü `SBI` / `FT` gibi parçaya indiren bölgesel okuma kabul edilmez. Eksik isim/fiyat ve adet satırı altı, tekrar metin **tespiti** için hedef olur; toplam farkı ürün bandını yeniden inceletir, eksik tutarı tahmin ettirmez. Kırpılmış ekran görsellerinde görünmeyen ürünler altın etiket sayılmaz.

`SCU-CENG/Receipt-Dataset` kaynağının `f88a3cbf8c04be5e86460b7f19c5e11fa14df305` commit'inde 21.314 eşleşen TIFF/transkript çifti bulundu. Deterministik seçilen 1.000 çift 680 eğitim, 164 doğrulama ve 156 test kaydına ayrıldı. Aynı görüntü hashı ve normalize transkript farklı bölümlere giremez. Kaynakta ana fiş/market eşlemesi olmadığı için bu ayrımın marketten bağımsız olduğu iddia edilmez. Kaynak lisansı MIT; lisans ve kayıt SHA256'ları ham veri klasöründe saklanır.

PaddleOCR'nin `latin_PP-OCRv5_mobile_rec` modeli kullanıldı. Görsel omurga ve dizi kodlayıcı sabit tutuldu; 101.398 parametreli karakter çıktı katmanı gerçek görüntüler ve kaynak transkriptleriyle CTC kaybı üzerinden eğitildi. Bu, ürün kategorisi sınıflandırıcısı veya sözlük güncellemesi değildir. Sekiz epoch arasından doğrulama CER ile yedinci epoch seçildi. Test kayıtları ağırlık güncellemesinde ve model seçiminde kullanılmadı.

Sonuçlar `reports/ocr-finetuning.json` içindedir. Rapordaki ana metrikler dışa aktarılan modelin gerçek `TextRecognition` hattında tekrar ölçülmüştür; eğitim sırasında önbelleğe alınmış özelliklerle ölçülen sonuçlar `feature_evaluation` altında ayrıca korunur. Ön işleme/toplu okuma farkı nedeniyle bu iki rapor aynı sayılar olmak zorunda değildir. CER/WER kırpım metinleri içindir; tam sayfa OCR başarısı değildir. Yeni model ancak dışa aktarma doğrulaması ve validation ölçütünü geçerse otomatik kullanılır.

## CORD-v2 incelemesi

[CORD-v2](https://huggingface.co/datasets/naver-clova-ix/cord-v2) Endonezya fişlerinden oluşur. Kamuya açık bölüm 800 eğitim, 100 doğrulama, 100 test belgesidir; lisans CC-BY-4.0. Görüntü, kelime koordinatları ve `menu`, `subtotal`, `total` alanları fiş yapısını öğrenmek için değerlidir. `total.cashprice`, `total.creditcardprice`, `total.emoneyprice` ve `total.changeprice` ürün fiyatından farklı alanlardır. Kamuya açık sürümde bazı `store_info` / `payment_info` etiketleri çıkarılmıştır. [Resmî kaynak ve etiket tanımları](https://github.com/clovaai/cord).

Türkçe ürün kısaltmaları ve FinTrack harcama kategorileri bu veride etiketli değildir. CORD belge yapısı eğitimi için başlangıç olabilir; Türkçe görüntü ve etiketlerle uyarlama ayrıca gerekir. Bu değişiklikte CORD ile model eğitilmedi.

```powershell
docker compose run --rm train python -m scripts.inspect_cord
```

Komut küçük etiket örneklemini `data/raw/cord-v2/` altına, inceleme özetini `reports/cord-inspection.json` dosyasına yazar. Görüntüleri indirmez ve eğitim çalıştırmaz.
