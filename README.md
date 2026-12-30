# FinTrack AI

## GitHub'dan indirip çalıştırma

Bu depo CüzdanİZİ uygulamasının kaynak kodunu, çalışması için gereken küçük veri dosyalarını ve güncel çıkarım modellerini içerir. Ham veri setleri, büyük eğitim önbellekleri, eski model arşivleri, kişisel kullanıcı kayıtları ve API anahtarları Git'e alınmaz. Kaynak veri bağlantıları `data/SOURCES.md` dosyasındadır; eğitim betiklerini yeniden çalıştırmak için ilgili veri kaynakları ayrıca hazırlanmalıdır. `reports/` altındaki mevcut deney çıktıları da depoya dahil değildir; eğitim ve değerlendirme betikleri bu çıktıları üretir.

1. Docker Desktop'ı çalıştırın.
2. `.env.example` dosyasını `.env` adıyla kopyalayın. OpenAI kullanacaksanız kendi API anahtarınızı ve erişebildiğiniz model adını bu dosyaya girip `OPENAI_ENABLED=true` ayarlayın. Anahtar olmadan yerel asistan kullanılabilir.
3. Proje klasöründe `docker compose up -d --build --wait` komutunu çalıştırın.
4. `http://localhost:8000` adresini açıp kendi hesabınızı oluşturun.

İlk OCR açılışında PaddleOCR'nin temel tespit/yön modelleri internetten indirilebilir. Güncel sınıflandırıcı ve uyarlanmış OCR ağırlıkları depoya dahildir; Docker bunları `models/` klasöründen kullanır. `models/ocr-adaptation-v7` adındaki `v7` proje uyarlama etiketidir; OCR model ailesi **PP-OCRv5**'tir. LoRA adaptörü ayrı bir ön deneydir; kullanılması temel Qwen modeli ve ML ortamını ayrıca gerektirir.

## 29.11.2026 · Kullanıcı hesapları

Uygulama açılışında **Giriş yap / Kaydol** ekranı görünür. Ad soyad, e-posta ve en az 8 karakterlik şifreyle hesap oluşturulur; kayıt sonrası giriş yapılır. **Çıkış yap** düğmesi oturumu veritabanından iptal eder. Sayfa yenilendiğinde oturum devam eder; oturumun süresi 7 gündür. E-posta doğrulama veya e-postayla şifre sıfırlama servisi bu akışa bağlı değildir.

Hesaplar ve oturumlar `runtime/fintrack.db` içindeki `users` ve `sessions` tablolarında saklanır. Docker'da bu dosya **fintrack-state** kalıcı birimindedir; konteyner yeniden oluşturulunca kayıtlar korunur. Şifreler rastgele salt ile scrypt (`N=131072, r=8, p=1`) kullanılarak hash'lenir. Oturum anahtarının yalnız SHA256 özeti veritabanına yazılır; tarayıcı anahtarı HttpOnly/SameSite=Lax çerezinde taşır. JavaScript/localStorage içinde oturum anahtarı tutulmaz. Değişiklik istekleri oturuma bağlı CSRF başlığı ister; hatalı giriş denemeleri veritabanında süreli sınırlandırılır. Oturum tasarımı için [OWASP oturum yönetimi](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html) esas alındı.

Her kullanıcı yalnız kendi fişlerini, harcamalarını, özetlerini ve ürün düzeltmelerini görür. Asistan hesapları, RAG belgeleri ve anomali geçmişi aynı kullanıcıyla sınırlandırılır. Aynı fiş metni farklı hesaplarda ayrı ayrı kaydedilebilir. Model ve eğitim raporları giriş yapmış kullanıcılar için ortaktır.

Eski veritabanı ilk açılışta otomatik taşınır. Değişiklikten önce SQLite çevrimiçi yedeği `runtime/backups/before-accounts.db` olarak alınır. Belge/harcama kimlikleri korunur; mevcut sahipsiz belgeler ve düzeltmeler **oluşturulan ilk hesaba** bağlanır. Sonraki hesaplar boş başlar. Docker yedeği de aynı kalıcı birim içinde tutulur. `docker compose down -v` kalıcı birimleri sileceği için kayıtları korumak istediğinizde `-v` kullanmayın.

```powershell
docker compose up -d --build --wait
```

Adres: http://localhost:8000. HTTPS arkasında yayınlanırsa `.env` içinde `FINTRACK_COOKIE_SECURE=true` seçilir. API akışı: `POST /api/auth/register`, `POST /api/auth/login`, `GET /api/auth/me`, `POST /api/auth/logout`. Korumalı değişiklik çağrılarında dönen `csrf_token`, `X-CSRF-Token` başlığı olarak gönderilir.

Kayıt/giriş arayüzü, gerçek kullanıcı verilerinden ayrı veritabanıyla test edilir:

```powershell
docker compose build app browser-test
docker compose --profile qa up -d --wait auth-qa
docker compose run --rm --no-deps -e BASE_URL=http://auth-qa:8000 browser-test node auth-browser.mjs
docker compose --profile qa restart auth-qa
docker compose --profile qa up -d --wait auth-qa
docker compose run --rm --no-deps -e BASE_URL=http://auth-qa:8000 browser-test node auth-persistence.mjs
docker compose --profile qa stop auth-qa
```

Diğer tarayıcı kontrolleri de `BASE_URL=http://auth-qa:8000` ile test hesabı oluşturabilir. Asıl uygulamada tarayıcı testi için önceden oluşturulmuş hesabın `FINTRACK_TEST_EMAIL` / `FINTRACK_TEST_PASSWORD` ortam değişkenleri gerekir; otomatik olarak gerçek kullanıcı alanında hesap açılmaz.

## 26.11.2026 · Yeni kaynaklarla kategori ve OCR eğitimi (v7)

Kategori modeli yeniden eğitildi. **Mevcut 12 kategori korunur**: ayakkabı Giyim, kozmetik ve saç/cilt bakımı Sağlık; çanta ve takı Aksesuar, kırtasiye ürünleri Kırtasiye olarak etiketlenir. Yeni kaynak kategorileri uygulamaya yeni etiket olarak eklenmez. Kaynak etiketlerinin dönüştürülmesi veri hazırlığında yapılır; çıkarım ürün adından öğrenilmiş kelime/karakter özellikleriyle çalışır.

- `gururaser/turkish-ecommerce-ner-dataset`: 1.700 sentetik Türkçe ürün kaydının tamamı etiketlendi. İncelenebilir CSV: `data/processed/additional-v7/ner-fintrack-labeled.csv`. Tekilleştirmeden sonra birleşik veride 1.404 açıklama vardır.
- `Timokerr/CORU`: Arapça/İngilizce kaynaktır. Bilinen kaynak sınıfları FinTrack'e çevrildi; Latin metin sınıflandırıcısına uygun 2.490 tekil açıklama kabul edildi. Tüm dillerde dönüştürülen etiketler ayrıca saklanır; Arapça metinler Latin modele verilmez.
- `SCU-CENG/Receipt-Dataset`: gerçek Türkçe fiş görüntüleri/transkriptleri OCR eğitimi içindir. Kaynaktaki `item_name`, `item_amount` gibi alan türleri harcama kategorileri değildir; boş ürün kategorileri tahminle doldurulup doğrulanmış etiket gibi kullanılmaz.

Önceki ürün kaynaklarındaki **4.320** kozmetik/bakım etiketi kaynak kategori ağacına göre Sağlık olarak güncellendi. Sabun ve ıslak havlu mevcut Ev ve temizlik politikasında kalır. Yeni birleşik metin verisi **42.019** kayıt: 21.511 train / 9.800 validation / 10.708 test. Aynı ürün ailesi veya gramajı çıkarılmış metin farklı bölümlerde yer alamaz. Train varyantlarıyla iki lojistik regresyon adayı eğitildi; validation seçimi C=8 oldu. Son dağıtım modeli yalnız train+validation'dan türetilen 79.377 metin/varyant kullanır; bu sayı gerçek fiş sayısı değildir. Çok kısa, kanıtsız OCR parçaları otomatik kategori almaz.

Yeni modelin 10.708 metinlik testinde accuracy **0,9572**, macro precision **0,9583**, recall **0,9145**, F1 **0,9342**. Aynı güncel etiketlerle, eski eğitimden de ayrı tutulan 9.497 sabit açıklamada accuracy **0,8410 → 0,9527**, macro F1 **0,8332 → 0,9237**. Kozmetik etiket politikası değiştiğinden tarihsel rapor skorları doğrudan karşılaştırılmaz. NER testi 365 açıklama / 5 kategori, CORU testi 437 açıklama / 2 kategori içerir; bunlar 12 kategorinin tamamının bağımsız gerçek fiş başarısı değildir. Sonuçlar `reports/context-v7/classification.json` içindedir. Eski model `models/archive/before-additional-v7.joblib` altında korunur.

OCR için hazırlanan ayrı gerçek görüntü verisi **4.979 SCU + 999 CORU = 5.978 kırpım**: 4.129 train / 900 validation / 949 test. CTC çıktı dizisine sığmayan bir eğitim etiketi çıkarıldı; gerçek eğitim 4.128 kırpımdadır. CORU'nun Latin yazılı fiş kırpımları kullanılır; Arapça ve belge/MRZ örnekleri dışlanır. Aynı CORU ana fişi ve tekrarlanan görüntü/transkript farklı bölümlerde bulunamaz. Eski SCU 156 test kırpımı testte kalır. SCU kırpımlarının ana fiş kimliği yayımlanmadığından market/ana fiş bazında tam bağımsızlık kanıtlanamaz. OCR'nin karakter çıktı katmanı gerçek CTC kaybıyla sekiz tur eğitildi; 101.398 ağırlık değeri güncellendi. Görsel omurga ve sıra kodlayıcısı sabittir. Yeni ağırlıklar `models/ocr-adaptation-v7/` altında ayrı tutulur. Dışa aktarılan model mevcut OCR ağırlığıyla aynı kırpımlarda ve ayrıca altı özgün SCU test fotoğrafında karşılaştırılır. Kırpım CER/WER sonucu, tam fiş satır/fiyat eşleştirme başarısı sayılmaz. Aday ölçütleri geçmeden mevcut OCR değiştirilmez.

Bu sürüm önceki indirim/satır birleştirme geri alımını korur. Kullanıcının harcamalarına kaynak veri eklenmez. Docker geri dönüş görüntüleri `fintrack-ai:before-dataset-v7` ve `fintrack-ocr:before-dataset-v7` olarak saklanır.

Dışa aktarılan v7 OCR ölçümü tamamlandı ve aday seçildi. Aynı 949 gerçek test kırpımında mevcut OCR → yeni OCR: **CER 0,07635 → 0,06091**, **WER 0,3000 → 0,2532**, tam kırpım doğruluğu **0,6417 → 0,6881**. Yalnız Türkçe SCU testindeki 800 kırpımda CER **0,05963 → 0,04920**. Eski 156 örneklik sabit testte CER **0,06819 → 0,05310**. Bunlar gerçek PaddleOCR `TextRecognition` sonuçlarıdır; eğitim içi özellik ölçümleri ayrı saklanır. `reports/ocr-finetuning-v7.json` kaynak bazında tüm ayrıntıları içerir.

Altı gerçek SCU tam fişinde her iki model de aynı sonucu verdi: doğru toplam **5/6**, doğru tarih **6/6**, pozitif ürün tutarları çoklu-küme F1 **0,8333**. Önceden doğru bulunan hiçbir toplam/tarih kaybolmadı. **Karakter tanıma iyileşti; bu örneklemde tam fiş satır eşleştirmesi iyileşmedi.** Sonuçlar `reports/real-receipt-v7.json`, seçim kararı `reports/ocr-v7-promotion.json` içindedir. Compose OCR dizini artık `models/ocr-adaptation-v7` seçer; önceki `models/ocr-adaptation` ağırlığı korunur. `FINTRACK_OCR_MODEL_ROOT` ile dizin açıkça seçilebilir.

Veriler hazırken eğitimi yeniden çalıştırmak için:

```powershell
docker compose build app ocr
docker compose run --rm --no-deps train python -m scripts.normalize_additional_sources
docker compose run --rm --no-deps train python -m scripts.train_additional_sources --deploy
docker compose run --rm --no-deps ocr-finetune python -m scripts.finetune_ocr --source-dir data/raw/receipt-training-v7 --output-dir models/ocr-adaptation-v7 --init-checkpoint models/ocr-adaptation/best.pdparams --epochs 8 --lr 0.0001
docker compose run --rm --no-deps ocr-finetune python -m scripts.verify_receipt_ocr_v7
docker compose run --rm --no-deps ocr-finetune python -m scripts.evaluate_real_receipts_v7
docker compose run --rm --no-deps --volume ./compose.yaml:/app/compose.yaml train python -m scripts.promote_receipt_ocr_v7
docker compose up -d --wait
```

İlk veri indirme/hazırlama betikleri: `scripts.inspect_additional_sources`, `scripts.collect_new_sources`, `scripts.download_coru_ocr`, `scripts.prepare_receipt_training_v7`. Kaynak commit'leri, eşleme sayıları ve SHA256 kayıtları `reports/additional-data-v7.json`, `reports/receipt-training-v7-data.json` ve `data/raw/additional-sources/` içindedir. Aşağıdaki v6 ve önceki bölümler tarihsel deneyleri açıklar.

## 26.11.2026 · Öğrenilen ürün bağlamı (v6)

Sınıflandırıcı, boşluk kaybı ve iç harf eksilmeleriyle üretilen OCR metinlerini de öğrenen **kelime + karakter özellikli lojistik regresyon** ile yeniden eğitilir. Karakter 3–6 gramları bitişik `T.BUĞDYUNLUEKMEK350G` içindeki örüntüleri, kelime 1–2 gramları ürünün bütün açıklamasını temsil eder. Çıkarımda `ekmek geçiyorsa Gıda` kuralı eklenmedi. Etiketli bağlam örneklerinde ekmek/bıçağı/makinesi, pasta/kalıbı, limonlu içecek/deterjan ve meyve desenli defter/gömlek ayrımları birlikte öğretilir.

Mevcut 38.136 kaynak kaydın ürün ailesi ayrımı korunur. Adaylar train bölümünden türetilmiş 49.022 metinle öğrenir; iki C değeri, normal ve bozulmuş validation macro F1 ortalamasıyla seçilir. Son dağıtım aynı seçilmiş mimariyle train+validation üzerinden 71.387 türetilmiş metinle eğitilir. **9.671 test kaydı ve bunların OCR varyantları eğitime girmez.** Boşluk/gramajı değişmiş test kopyaları da eğitimden dışlanır. Bunlar 71 bin gerçek fiş anlamına gelmez: kaynak ürün metinleri, sentetik OCR varyantları ve etiketli bağlam örnekleridir.

Kullanıcının açık düzeltmelerinden sonra önce eğitilmiş model çalışır. Model karar verirse sözlük yalnız kategoriyle uyumlu standart ad bilgisini tamamlar. Model kararsızsa, kendi önerisiyle aynı kategorideki açık ürün eşleşmesi kullanılabilir; çelişen bir anahtar sözcük model kararını değiştirmez. Bilinmeyen ürün boş kalır. Ham model ve otomatik seçim ayrı değerlendirilir; güven değerleri kalibre edilmiş doğruluk garantisi değildir.

```powershell
docker compose build app
docker compose run --rm --no-deps train python -m scripts.train_contextual --deploy
docker compose up -d --no-deps app
```

Eğitim scripti kabul ölçütleri geçmeden dağıtım ağırlığını değiştirmez. Önceki ağırlık `models/archive/before-context-v6.joblib`, yeni ağırlık `models/context-v6.joblib`, sonuçlar `reports/context-v6/classification.json` içindedir. `data/evaluation/context-v6/diagnostics.json` bağımsız ürün ailesi testi olarak değil, kullanıcının örnekleri ve bağlam regresyonları olarak raporlanır. Bu değişiklik bir transformer/LLM fine-tuning'i veya görüntü OCR eğitimi değildir.

## 26.11.2026 · KDV toplamı, tatlı kısaltmaları ve eksik fiyat rakamı

`Üdenecek KDV Dahil Tutar` OCR biçimi, `Ödenecek` ile aynı belge toplamı olarak ayrılır; ürün olarak eklenmez. Bağımsız `KDV` sözcüğü taşıyan diğer mali açıklamalar da ürün listesinden dışlanır. KDV'nin daha uzun bir ürün sözcüğü içindeki harf dizisi olması bu kuralı tetiklemez.

`SUPANGLE 200G`, `BİSKÜV114G ETİBURÇAK`, `ÇİKOLATABTNBADEM 80G`, `KEKSÜTDİLİMİ28GKİNDR`, pasta, bisküvi ve gofret gıda eşleşmeleri kapsandı. Bitişik gramaj yalnız tanımlı kısaltmaların sonrasında kabul edilir; örneğin `SUPANGLEMODEL` gıda eşleşmesi sayılmaz. Bunlar açık ürün eşleşmeleridir; sınıflandırıcı ağırlıkları yeniden eğitilmedi.

Belge/ürün toplamı farklıysa sınırlı sayıda ürün fiyatı, ilk rakamı kaçırabilecek tespit kutusunun solunu da kapsayan kırpımlarla tekrar okunur. En az iki görüntü varyantı aynı tutarı en az %95 tanıyıcı güveniyle doğrularsa, ilk okumanın güveni yüksek olsa da düzeltme kabul edilebilir. Toplam farkı yeni tutar üretmez. Bu güven değeri kalibre edilmiş doğruluk olasılığı değildir.

```powershell
docker compose up --build -d
docker compose run --rm --no-deps ocr-finetune python -m scripts.verify_price_crop
```

İkinci komut eğitim yapmaz. Kontrollü sentetik `59,00` görüntüsünde, kasıtlı olarak ilk rakamı dışarıda bırakan `9,00` kutusu gerçek PaddleOCR tanıyıcısıyla genişletilerek sınanır. Üç varyant `59,00` okudu; rapor `reports/receipt-layout/clipped_price_59.json` dosyasındadır. Bu, kullanıcının özgün yoğurt fişinde 59 TL'nin yeniden okunduğu iddiası değildir; o fişin yeni inceleme dosyası/görüntüsüyle ayrıca kontrol gerekir.

## 25.11.2026 · Gerçek OCR kutularıyla satır kayması düzeltmesi

Paylaşılan `fintrack-ocr-review.json` koordinatlarında aynı 55 TL fiyatı iki üst üste kutudaydı; KDV kutusunun içindeki düşük güvenli `A06` parçası da ürün adına katılıyordu. Dörtgenlerin fiziksel örtüşmesiyle bu tekrarlar ayrılır; farklı satırlardaki aynı ürün/fiyat korunur. Ürün adı önce fiyatıyla bağlanır, KDV yakın fiyat sütununa göre eklenir. Böylece kısa, eğilmiş bir ad parçasının açısı sonraki satırın KDV/fiyatını çekmez. Geniş ve parçalı satırlarda tekrar okuma yalnız zayıf özgün kutuya uygulanır; okunmuş fiyatın konumu korunur.

Gerçek kutu çıktısının yeniden işlenmesinde önce **12 ürün / 767,00 TL / 5 eşleştirme uyarısı**, sonra **14 ürün / 823,00 TL / 0 eşleştirme uyarısı** elde edildi. Sticker 55 TL ve iki ayrı 1 TL poşet doğru sıralarda. Bu ölçüm özgün fotoğrafta yeni OCR çıkarımı değildir; kullanıcının gerçek OCR çıktısındaki satır bağlantılarını doğrular. Başlık kimlikleri ve kişisel alt bilgiler çıkarılmış koordinat örneği `tests/fixtures/market_folded_ocr.json` içindedir. Kategori ve OCR ağırlıkları bu düzeltmede yeniden eğitilmedi.

```powershell
docker compose up --build -d
docker compose run --rm train python -m scripts.replay_ocr_review
```

Yeniden işleme raporu `reports/ocr-row-alignment.json` dosyasındadır; harcama kaydı oluşturmaz. Farklı bir inceleme dosyası için `--review /app/data/inceleme.json` verilebilir.

## 25.11.2026 · Fiyat üstte / ad altta mağaza fişleri

`TSP / KDV / ADET / FİYAT / MİKTAR` tablosu artık ayrı düzen olarak ayrıştırılır. Üst satırdaki RWC/RCK, vergi oranı, adet ve birim fiyat ürün değildir; satır toplamı, sonraki SKU/ürün adı satırıyla eşleştirilir. `790,00 P / PANTOLON`, `490,00 P / GÖMLEK`, `5,00 P / L Kağıt Poşet` kesiti de desteklenir. Beklenen üç harcama **790 + 490 + 5 = 1.285 TL**, kategoriler **Giyim / Giyim / Diğer**. TVA ve AKBANK INST.ONLINE satırları dışlanır. Eksiği olan tabloda toplam bağımsız vergi/ödeme kanıtıyla özet olarak tutulur; eksik ürün veya tutar üretilmez.

Market fiyatlarının metinde adlardan önce görünmesine karşı yerel eğim, genel eğim ve yatay hizalama karşılaştırılır. En fazla karşılıklı, tek anlamlı eşleşme sağlayan geometri kullanılır. Aynı güçteki yöntemler farklı fiyat öneriyorsa çelişen eşleşme otomatik kabul edilmez. Yatay kanıtla bağlanan eğri satır tek düz şerit gibi yeniden okunup bozulmaz. Finansal özetin altındaki tek başına tutarlar ürün/fiyat uyarılarını doldurmaz.

İnceleme ekranında **OCR inceleme dosyasını indir** bulunur. Dosya özgün yüklemenin SHA256 kimliğini, OCR metni/kutuları, koordinat uzayını, mevcut kalemleri ve tablo bağlantılarını içerir. Görüntü dosyası eklenmez, sunucuya yeni bir eğitim kaydı otomatik yazılmaz. `reviewed=false` ve `human_review_required=true` alanları model önerilerinin altın etiket sayılmasını engeller. Görüntü tabanlı eğitim için özgün fotoğraf ayrıca gerekir. Bu dosya doğru ad/fiyat bağlantılarını insan tarafından işaretlemek ve aynı bozuk OCR çıktısını yeniden üretmek içindir.

```powershell
docker compose run --rm train python -m scripts.verify_receipt_examples --case clothing_two_line_table --case clothing_price_above_crop --case slanted_nacho_crop
```

Bunlar paylaşılan metinlerden üretilen **sentetik** görüntülerdir; özgün ekran fotoğraflarında başarı kanıtı değildir. Ham sonuçlar `reports/receipt-layout/` altındadır. Değişiklik kategori/OCR ağırlıklarını yeniden eğitmez; satır yapısı ve fiyat bağlantılarını düzeltir.

Son kontrol: 222 işlevsel test ve tarayıcı akışı geçti; inceleme JSON indirmesi de doğrulandı. PaddleOCR hattında tam giyim tablosu ve fiyatı üstteki kesit 790/490/5 TL, ters eğimli Nacho kesiti 52/35 TL verdi. Son ek görseldeki 78 TL kek, 50 TL hindi salam ve 85 TL çay da transkripsiyona eklenince market örneği **14 ürün / 823,00 TL** olarak tamamlandı ve sentetik görüntüde tüm tutarlar/kategoriler doğrulandı. Bu, önceki kesilmiş 610 TL'lik örneğin yerini alan tam transkripsiyon kontrolüdür; önceki örnek tarihsel regresyon olarak kalır.

## 25.11.2026 · AD birim fiyatı ve eksik ilk ürün

`2 ad X 1.00`, `2adX1.00`, `2 ad × 1,00` ve ayrı satırdaki adet/birim fiyat parçaları ürün değildir. `ad` / `adet` kısaltmaları, `×` çarpanı ve X işareti kaybolmuş sayı + ad + fiyat biçimi yapısal satır olarak dışlanır. `Ödenecek KDV Dahil Tutar` belge toplamı; TCKN/UKN belge bilgisi olarak ayrılır. Son BİM örneğinin beklentisi **7 ürün / 272,38 TL**; 1 TL birim fiyat fazladan eklenmez.

Kağıt mendil (`KAĞIT MENDİ` OCR kısaltması dahil) **Ev ve temizlik**; `BONCUKMAKARNA500GFLZ` gibi bitişik isim/gramaj **Gıda** olarak tanınır. Sayısal gramaj eki yalnız açıkça tanımlanmış ürün kısaltmalarına izinlidir; rastgele sözcük alt dizgilerine kategori atanmaz. Bu değişiklik çalışma zamanı eşleşmelerini geliştirir; yeni bir model eğitimi veya OCR ağırlık güncellemesi olarak raporlanmaz.

Fiyat eşleştirmesi atamadan önce iki yönlü kontrol edilir: fiyatın en yakın satırı, o satırın da en yakın fiyatı olmalıdır. İlk ürün adı eksikken ilk fiyat sonraki ürünün gerçek fiyatını alamaz. Eşleşmeyen fiyatlar yeniden tespitte önceliklidir; çevre bandı önceki/sonraki ürünleri de kapsar. Toplam uyuşmazlığı taraması ilk görülen ürünün üstünü de içerir ve ayrı bütçe hakkı korunur. Adet satırından sonra zaten fiyatlı ürün varsa gereksiz tekrar tespiti yapılmaz.

```powershell
docker compose run --rm train python -m scripts.verify_receipt_examples --case bim_ad_unit_rows --case slanted_nacho_crop
```

Bu kontroller metinlerden **sentetik görüntü** üretir. Nacho kontrolü ayrıca başlıksız, geniş ve yukarı eğimli kesit kullanır; beklenen fiyatlar 52,00 ve 35,00 TL'dir. Özgün kullanıcı fotoğrafları yerel dosya olarak mevcut olmadığından aynı fotoğraf üzerinde OCR başarı iddiası yapılmaz. Çıktılar `reports/receipt-layout/` altındadır.

## 25.11.2026 · Kırtasiye ve eksik ürün satırları (v5)

**Kırtasiye** ayrı kategoridir: sticker/etiket, sıvı yapıştırıcı, defter ve kalem bu sınıfta; ders kitabı, kurs ve okul harcı Eğitim'de kalır. Kaynak hiyerarşilerindeki 915 kırtasiye ürünü yeniden eşlendi. Mevcut ComplementNB (alpha=0.3) mimarisi 12 sınıfla yeniden eğitildi; bu değişiklikte tekrar 20 aday aranmadı. 38.136 açıklama, 19.312 train / 9.153 validation / 9.671 test olarak ayrıldı; dağıtım modeli test dışındaki 28.465 açıklamayı kullandı. Kırtasiye testinde 292 örnek için precision=0,8517, recall=0,9247, F1=0,8867 ölçüldü. Bunlar yalnız train ile eğitilmiş adayın metin sınıflandırma skorlarıdır. v4 modeli/raporu `models/archive/before-stationery-v5.joblib` ve `reports/stationery-v5/` altında korunur; etiket şeması değiştiği için eski metriklerle doğrudan kıyaslanmaz.

Mentos Clean Disp ve Cheetos/Doritos gıda eşleşmeleri eklendi. `SBI`, `FT` gibi belirsiz OCR parçaları gıda olarak varsayılmaz; okunabilir ürün adını kaybeden yeniden okumalar reddedilir. Fiyat ve KDV kutuları ürün adının **kendi satır eğimiyle** eşleştirilir; reddedilen tek bir fiyat bile sonraki ürüne taşınmaz. Eksik isim/fiyat, kısalmış ürün adı ve adet satırı çevresi yüksek çözünürlüklü bölge tespitiyle yeniden incelenir. Toplam farkı varsa ürün bandı da sınırlı bir kez yeniden tespit edilebilir; toplam farkından tutar veya ürün üretilmez. Önceden güvenle okunan adlar/fiyatlar korunur, tekrar ürünler silinmez.

Belge yönü modeli bazen tekrarlayan barkodlu sayfayı 180° çevirirken satır modeli sözcükleri ayrı ayrı düz okuyabilir. Bu durumda fiyatlar solda/adlardan önce kalır ve ürün çıkmaz. Sistem, para kutuları varken ürün bulunmayan böyle bir döndürmeyi özgün yönde tekrar okur; yalnız gerçek fiyatlı ürün sayısı artarsa alternatif kabul edilir. Kısa ürün kodu + KDV işaretinde fiyatın alt satıra basıldığı LPG düzeni de ayrı geometrik kanıtla desteklenir. Yeniden tespitin başarısı, miktar/birim fiyat içindeki sayı sayısı yerine gerçekten ayrıştırılabilen ürünlerle ölçülür.

Regresyonlar: dört Cheetos satırı; Mentos tekrarları; Nacho **52,00 TL**, sonraki mısır cipsi **35,00 TL**; Globox etiket **55,00 TL**, sıvı yapıştırıcı **99,50 TL**; gofret **94,00 TL**. Paylaşılan son fişin kesilmiş görsellerinde yalnız 610,00 TL'lik ürünler görünürken belgenin toplamı 823,00 TL'dir; görünmeyen 213,00 TL otomatik doldurulmaz. Test metinleri ve sentetik görüntüler özgün fotoğraftan OCR başarı ölçümü olarak sunulmaz.

```powershell
docker compose up --build -d app
docker compose run --rm train python -m scripts.verify_receipt_examples
```

Yeni kategoriyle yeniden eğitim: `docker compose run --rm train python -m scripts.normalize_hulusiaa`, ardından `docker compose run --rm train python -m scripts.retrain_stationery` ve `docker compose restart app`. Önceki finans kayıtları değiştirilmez.

## 25.11.2026 · Türkçe ürün kaynakları (v4)

Kullanıcının gönderdiği [gıda kataloğu](https://huggingface.co/datasets/Hulusiaa/tr_food_product_catalog_with_ingredients) ve [ürün kategori verisi](https://huggingface.co/datasets/Hulusiaa/turkish-product-category-finetune-openai) sabit commit'lerden indirilir. Ham 9.981 + 31.638 kayıt denetlenerek 32.457 yeni, tekil ürün adı kabul edildi: katalogdan 9.912, ikinci kaynaktan net 22.545. Yinelenen ve çelişkili etiketli kayıtlar eğitimde çoğaltılmaz. Her iki kaynak CC BY-NC 4.0 lisanslıdır; eğitim/araştırma ve ticari olmayan kullanım içindir. Kaynak atıfları, sürümler ve hashler `data/raw/hulusiaa/` altındadır.

Kategori ağaçları FinTrack'in 11 kategorisine açık kurallarla dönüştürülür. Örneğin hijyenik ped/ağda **Sağlık**, tavuk/meyve suyu **Gıda**, pet ürünleri **Diğer** olur. Ürün adı tek girdidir; cevap metni, kategori yolu, içerik ve fiyat özellik olarak verilmez. Aynı ürünün miktar/paket/boyut varyantları gruplandırılır. Kaynağın eval bölümündeki aileler, katalog/train kopyaları dahil, yalnız validation/test içinde tutulur. Önceki 1.035 kayıtlık sabit test de eğitimden dışlanır. Kaynaklar web ürün metinleridir; etiketlerin insan doğrulaması ve market bazında bağımsızlık doğrulanmış değildir. Bunlar OCR görüntüsü veya fiş transkripti değildir.

```powershell
docker compose build app
docker compose run --rm train python -m scripts.inspect_hulusiaa
docker compose run --rm train python -m scripts.normalize_hulusiaa
docker compose run --rm train python -m scripts.retrain_hulusiaa
docker compose restart app
```

Eğitimden önceki dağıtım modeli `models/archive/before-hulusiaa-v4.joblib`, aynı testlerdeki önce/sonra ölçümü `reports/hulusiaa-v4/comparison.json`, kabul/ret denetimi `reports/hulusiaa-data.json` içinde tutulur. Düşük güvende kategori atamama davranışı olasılık gerektirdiğinden, dağıtım modeli `predict_proba` destekleyen adaylar arasından validation macro F1 ile seçilir. Ham SVM de karşılaştırma tablosunda kalır. Encoder sabittir; sınıflandırıcı ağırlıkları yeniden öğrenilir. LoRA ve OCR ağırlıkları bu ürün verileriyle eğitilmiş gibi gösterilmez.

`BELGE NO`, `ETTN`, ödeme/vergi/toplam bilgileri ürün değildir. Otomatik ürün listesine yalnız **pozitif ve tek bir fiyatla eşleşen** ürünler eklenir. Fiyatsız veya birden fazla fiyatla belirsiz kalan satırlar uyarılarda kalır; kullanıcı fişi kontrol ederek **Kalem ekle** ile tamamlayabilir. Manuel kalem ekleme korunur; kaydetmeden önce tutar zorunludur.

Son v4 çalıştırmasında 20 model/ayar karşılaştırıldı; dağıtım için **Complement Naive Bayes** seçildi (validation macro F1 **0,8578**). Ham Linear SVM'nin validation F1'i 0,8626 idi; `predict_proba` desteklemediği için mevcut otomatik atama/çekimserlik politikasında dağıtıma uygun değildir. Nihai veri 37.978 açıklama: 19.147 train, 9.123 validation, 9.708 test. Dağıtım sınıflandırıcısı test dışındaki **28.270** açıklamayla yeniden eğitildi.

| Aynı metin testi | Kayıt | Önce accuracy | Sonra accuracy | Önce macro F1 | Sonra macro F1 |
|---|---:|---:|---:|---:|---:|
| Eski sabit test | 1.035 | 0,7826 | 0,8599 | 0,7655 | 0,8474 |
| Yeni ürün ailesi testi | 7.781 | 0,5900 | 0,9733 | 0,3697 | 0,8864 |

Tablo gerçek dağıtım çıkarımıyla, sözlük ve kişisel düzeltmeler kapalıyken ölçüldü. Macro metriklerin etiket listesi her testte altın etiketlerde bulunan kategorilerden sabitlenir ve iki model için aynıdır. Bunlar OCR'den bağımsız ürün metni sınıflandırma metrikleridir. Genel deney tablosundaki test metrikleri yalnız train ile eğitilen adaylara; bu önce/sonra tablosu train+validation ile eğitilmiş dağıtım modellerine aittir. **Model laboratuvarı** iki karşılaştırmayı ve yeni kaynakların kabul sayılarını gösterir.

## 25.11.2026 · Satır eşleştirme ve kategori düzeltmeleri

**Aksesuar** kategorisi eklendi: küpe/kolye/bileklik/yüzük gibi ürünler ve paylaşılan takı fişindeki Pandora/Nomination açıklamaları bu kategoriye bağlanır. Hijyenik ped (`HİJ. PED` dahil) ve ağda bandı **Sağlık**; çay bardak poşet **Gıda**, alışveriş poşeti **Diğer** olarak ayrılır. Tanınmayan ürünün kategorisi boş kalır.

OCR, eğik metin dörtgenlerinin açısıyla satırları aynı koordinat düzleminde hizalar. Aynı fiyat sütunundaki iki kutu tek satıra birleştirilmez. Birden fazla fiziksel satırı kaplayan büyük OCR kutuları, görüntünün ilgili bandında daha yüksek çözünürlüklü yerel metin tespitiyle yeniden ayrılır. Kabul edilen kurtarma mevcut yüksek güvenli fiyatları korur; tekrar eden gerçek ürünler/fiyatlar silinmez. Bölgesel yeniden okuma kırpımları da fiş açısına göre düzeltilir.

`MAL/HİZMET TOPLAM TUTARI` vergi öncesi ara toplamdır; ürün olarak alınmaz. Son ödeme tutarı önceliklidir. Ürün satırında iki fiyat kalırsa sistem birini seçmez ve otomatik ürün eklemez. **Satır eşleştirme kontrolü** bölümünde çözülemeyen kutular gösterilir; eksik ürünler kullanıcı tarafından eklenebilir.

```powershell
docker compose up --build -d app
docker compose run --rm train python -m scripts.verify_receipt_examples
```

Bu komut kullanıcı görsellerindeki metinlerden **sentetik eğik test görüntüleri** üretip gerçek PaddleOCR/API hattından geçirir; özgün kullanıcı fotoğraflarını test ettiği iddia edilmez. Beklentiler: takı fişinde 5 ürün / 620,00 TL; ikinci fişte 8 ürün / 719,00 TL. Çıktılar `reports/receipt-layout/` altındadır.

Türkçe fiş/fatura kalemlerinden harcama kaydı oluşturan, kendi eğitilmiş sınıflandırıcısını kullanan kişisel finans uygulaması. FastAPI, SQLite ve responsive Türkçe arayüze, Docker ağında çalışan Türkçe PaddleOCR servisi eşlik eder. Tesseract karşılaştırma için seçilebilir.

## Gönderilen Kaggle kaynaklarıyla yeniden eğitim (v3)

Dört referans veri seti indirildi ve denetlendi. Bukola kaynağından 56 kaynak içi tekil açıklama kabul edildi; önceki veride zaten bulunanlar çıkarılınca sınıflandırma verisine net 53 açıklama eklendi. Ramya kaynağı rastgele cümleler içeriyor; Tharun'un notları tamamen boş; Ismet kaynağında açıklama sütunu yok. Bu üçünün kategori etiketini açıklama olarak kullanıp yapay başarı üretilmez. Dört kaynaktan hazırlanan 6.521 tutar, kaynak/kategori/para birimi içinde normalize edilerek anomali eğitiminde kullanılır. Model eğitimi için yeterli geçmişi olan kohortların 3.831 tutarı ayrıldı; validation ve test tarih sırasıyla ayrıca tutulur. `data/raw/references/` arşivleri, hashleri, lisans metadata'sını ve şema denetimini saklar; dağıtıma dahil edilmez.

Klasik modeller, grup bazında kalibre SVM, çok dilli MiniLM/E5 + Logistic Regression ve E5 ile kelime/karakter TF-IDF'yi birlikte kullanan sınıflandırıcılar karşılaştırılır. En iyi validation macro F1 ile seçim yapılır. ONNX ağırlıkları sabit Hugging Face commit'lerinden indirilir; API'de PyTorch ve GPU gerekmez. Encoder özellikleri hazır modelden gelir; kategori sınıflandırıcısının ağırlıkları proje verisiyle eğitilir. Bu işlem encoder/LLM fine-tuning olarak gösterilmez.

```powershell
docker compose build app
docker compose run --rm train python -m scripts.retrain_references
docker compose restart app
```

İlk çalıştırma internetten veri ve iki encoder ağırlığını indirir. Model seçimi validation ile yapılır; eski 1.035 örneklik testin aynı açıklamaları yeni eğitimden dışarıda tutulur. Önce/sonra tablosu ürün sözlüğü ve kullanıcı düzeltmeleri kapalıyken ölçülür. Bu test geliştirme boyunca kullanılan, çoğunluğu sentetik bir karşılaştırma setidir; bağımsız gerçek Türkçe fiş başarısı değildir. Sonuçlar `reports/reference-v3/`, kaynak kabul/ret sayıları `reports/reference-data.json` ve **Model laboratuvarı** ekranında görünür.

v3 çalıştırmasında `hybrid_e5_w2_c30` seçildi: semantic weight=2, Logistic Regression C=30; validation macro F1=0,8244. Aynı sabit testte eski/yeni dağıtım modeli accuracy=0,7275/0,7826; macro F1=0,7108/0,7655. v3 veri toplamı 5.114 açıklamaydı (3.115 train, 952 validation, 1.047 test); dağıtım modeli test dışındaki 4.067 örnekle yeniden eğitildi. 1.035 örneklik sabit karşılaştırma tablosu ile 1.047 örneklik v3 deney tablosu ayrı tutulur. Bu sürümde 64 işlevsel test geçmişti; sonuçlar yeni gerçek fiş başarısının garantisi değildir. Güncel v4 sonuçları üsttedir.

Anomali modelinin gösterilen P/R/F1/AUC değerleri kontrollü uç z-puanı enjeksiyonuna aittir. Açık veri kaynaklarında gerçek anomali etiketleri olmadığı için gerçek anomali doğruluğu iddia edilmez. Uygulamada model, kullanıcının aynı kategoride en az 15 kaydı olduğunda kendi geçmişine göre normalize edilmiş tutarı değerlendirir. Ham döviz tutarları kullanıcının TRY kayıtlarına aktarılmaz.

## Türkçe fiş iyileştirmesi (v2)

Tavuk/piliç gibi temel ürünlerin yanlış sınıflandırılması giderildi. Türkçe ürün adları, marka/kısaltma ve miktar biçimleri içeren veri genişletildi; dört ML modeli yeniden karşılaştırıldı. Yeni dağıtım modeli kelime + karakter TF-IDF kullanan Logistic Regression. Tahmin sırası: kullanıcının aynı ürün için kaydettiği düzeltme, bağlamı içeren Türkçe ürün sözlüğü, yeterli güven ve eğitim verisine benzerlik varsa ML tahmini. Kanıt yetersizse API `category:null` döndürür; arayüz kullanıcı kategori seçene kadar kaydetmez. Sözlük eşleşmesi model olasılığı gibi sunulmaz. `data/product_aliases.json` ürün bilgisini içerir.

OCR artık OpenCV ile kâğıt/perspektif/eğim düzeltme, dört yönde okuma, farklı kontrast/eşikleme ve sütun/seyrek metin okuma yöntemlerini karşılaştırır. Ürün ve fiyatlar fiziksel satır konumlarıyla birleştirilir; özgün görüntü de aday olarak korunur. Banka slipi, sıfır tutarlı satırlar ve toplamdan sonraki KDV dökümleri ürün sayılmaz. Önizlemedeki **Okunan metni gör ve düzelt** bölümünden metni düzeltip tekrar analiz edebilirsin. OCR güveni, tanıyıcının puanıdır; tutar doğruluğu garantisi değildir.

Kaydedilmiş yanlış bir kategoriyi **Harcamalar** tablosundaki kategori listesinden değiştirebilirsin. Bu açık düzeltme aynı ürünün sonraki tahminlerinde kullanılır. API: `PATCH /api/expenses/{id}/category`, gövde: `{"category":"Gıda"}`. Kişisel düzeltmeler SQLite içinde kalır; akademik benchmarka veya LoRA eğitimine otomatik katılmaz.

ML karşılaştırma tablosu yalnız train ile eğitilen modellerin test sonuçlarını gösterir. Seçimden sonra dağıtım modeli train+validation ile yeniden eğitilir; test eğitim dışında kalır. Ürün sözlüğü, kullanıcı düzeltmeleri ve belirsiz tahminden kaçınma bu tablodaki ML skorlarına dahil değildir. Eski raporlar `reports/before-v2/`, gerçek fişlerden okunan metinler `reports/ocr-text/` altındadır. Altı gerçek fiş geliştirme örneklemidir; bağımsız nihai benchmark değildir.

## Çalıştırma

Docker Desktop açıkken proje klasöründe:

```powershell
docker compose up --build -d app
```

Uygulama: **http://localhost:8000** · API: **http://localhost:8000/docs**

İlk açılışta model yoksa Türkçe sentetik veriden dört model eğitilir. Ana uygulama GPU veya API anahtarı gerektirmez. Başlangıçta harcama veritabanı boştur; örnek fiş otomatik kaydedilmez. Model dosyaları varsa aynı scikit-learn sürümüyle yüklenir.

1. **Fiş / fatura ekle** ile PNG/JPEG/WEBP/PDF/TXT seç veya metin yapıştır.
2. Önizlemede tarihi, ürün açıklamalarını, kategorileri ve **satır toplamlarını** kontrol et.
3. Kaydet. Kategori dağılımı, aylık toplam ve anomali durumu güncellenir.
4. Finans asistanından kayıtların hakkında soru sor. Kaynak metinleri ve SQL/Python hesapları yanıtın altında açılabilir.

Örnek: `MEYVE SUYU %1 *39,90` → **Gıda**; `BULAŞIK DETERJANI %20 *89,90` → **Ev ve temizlik**. Aynı fiş birden fazla kategori içerir. Kalem ve belge toplamı farklıysa açık onay gerekir. KDV/ödeme satırları ikinci harcama olarak kaydedilmez. Fiş düzeni veya görüntü kalitesi tanımayı bozabilir; önizleme bu nedenle zorunludur.

## Yapay zekâ bileşenleri

| Bileşen | Uygulama |
|---|---|
| Veri toplama | Gerçekten indirilen Kaggle yardımcı işlem verisi + özgün Türkçe sentetik ürün açıklamaları; gerçek Türkçe fişler ayrı OCR değerlendirmesinde |
| Ön işleme | Türkçe karakter normalizasyonu, boş/çelişkili kayıt kontrolü, tekrar temizliği, işlem numarası kaldırma, kaynak ve sentetik işareti |
| Sınıflandırma | Karakter TF-IDF + Logistic Regression, Linear SVM, Random Forest, Complement Naive Bayes; validation macro F1 ile seçim |
| Anomali | Kategori geçmişindeki log-tutarlarla Isolation Forest; en az 15 geçmiş kalem; gelecek kayıtlar ve mevcut fiş eğitimden hariç |
| Gerçek fine-tuning | Qwen3-0.6B üzerinde PEFT LoRA; yalnızca JSON cevabı için loss; temel model/adaptör karşılaştırması |
| RAG | Belge chunking + kaynak kimliği + vektör benzerliği; varsayılan TF-IDF, isteğe bağlı çok dilli Sentence Transformer |
| Asistan | Dönem/kategori yönlendirmesi, parametreli SQL, Python ile kesin kuruş hesapları; yerel açıklama, OpenAI veya Gemini |
| Değerlendirme | Accuracy, macro Precision/Recall/F1, confusion matrix, anomali ROC-AUC, Recall@3/Precision@3/MRR, JSON geçerliliği, loss grafiği, OCR alan eşleşmesi/CER/WER |

RAG ağırlıkları değiştirmez. OpenAI/Gemini sınıflandırıcı eğitimi veya LoRA eğitimi yerine kullanılmaz. LLM tarafından yazılan açıklamaların yanında doğrulanmış hesaplamalar ayrıca sunulur. Yüksek tutar tek başına dolandırıcılık olarak etiketlenmez.

## Veriyi toplama ve modelleri yeniden eğitme

```powershell
# Küçük, açık erişimli Kaggle kaynağını indir ve temizle.
docker compose run --rm train python -m scripts.collect_data
# Türkçe sentetik veriyle birleştir, gruplara ayır, dört modeli karşılaştır.
docker compose run --rm train
# Çalışan API yeni ağırlıkları açılışta alır.
docker compose restart app
```

2.280 Türkçe sentetik açıklama ve temizlenen 359 Kaggle açıklamasıyla başlangıç deneyi yapıldı. Şablon varyasyonları aynı temel ürün grubunda, Kaggle satırları aynı işletme grubunda tutulur. Rastgele satır bölme yapılmaz. Semantik olarak benzer farklı ürünler aynı grupta garanti edilmez; ayrımın kapsamı budur. Eğitim/validation/test yaklaşık %60/%20/%20; seçim yalnızca validation ile yapılır, test eğitime katılmaz. Veri parmak izi raporlara yazılır. Kaynaklar ve veri seçim gerekçesi: [data/SOURCES.md](data/SOURCES.md).

Kendi CSV verin için:

```powershell
docker compose run --rm train python -m scripts.collect_data --csv data/raw/etiketli.csv --description-column description --category-column category --source kendi-verim --real
docker compose run --rm train
```

`--real` yalnızca gerçekten insan/gerçek işlem kaynaklı veri için kullanılır. Şema ve içeriği önceden doğrula. Doğrudan `data/raw/*.normalized.csv` eklemek de mümkündür: `description,category,group,source,synthetic`. Bilinen kategorileri kullan; aynı ürünün OCR/şablon varyantlarına aynı `group` değerini ver. Bir grubun birden fazla kategoriye dağıldığı veya etiketlerin çeliştiği veri önce gözden geçirilmelidir. Uygulamadaki düzeltmeler otomatik olarak eğitim verisine karıştırılmaz.

## LoRA fine-tuning

Ana imaj küçük kalır; PyTorch ve transformers ayrı CPU imajındadır. İlk indirme birkaç GB disk alanı ve internet, eğitim yeterli RAM gerektirir. Bu ortamda 16 GB Docker belleğiyle kısa deney çalıştırıldı.

```powershell
docker compose build app
docker compose --profile ml build finetune
# Hattı doğrulayan kısa gerçek eğitim:
docker compose run --rm finetune python -m scripts.finetune --max-steps 20 --limit-train 180 --max-eval 9
# Tam eğitim; CPU'da uzun sürebilir:
docker compose run --rm finetune python -m scripts.finetune --epochs 3 --max-eval 90
```

Parametreler: `--learning-rate`, `--epochs`, `--batch-size`, `--rank`, `--alpha`, `--dropout`, `--threads`. Adaptör `models/lora/`, temel/adapte model karşılaştırması `reports/finetuning.json`, loss grafiği `reports/finetuning-loss.png` içine yazılır. Deney raporları ayrıca `reports/experiments/` altında saklanır. `--max-eval` deterministik, dengeli test alt kümesinin boyutudur; tüm test için `--max-eval 0` kullan. Sınırlı adım/örnekli denemeler `smoke_test` olarak işaretlenir. İlk Qwen2.5 denemesinde artış görülmedi. Qwen3 ile 360 eğitim örneği ve 40 adım kullanıldığında, 18 örneklik aynı test alt kümesinde temel model macro F1=0,293; adaptör macro F1=0,622 ve JSON geçerliliği=1,0 ölçüldü. Bu küçük ön deney, klasik modelin 542 örneklik test sonucu ile doğrudan karşılaştırılamaz. Adaptör varsayılan sınıflandırıcıya geçirilmez.

ML imajıyla uygulama çalışıyorsa `/api/classify` isteğinde `"engine":"lora"` seçilebilir. Geçersiz JSON çıktısı tahmin gibi sunulmaz. Örnek:

```json
{"description":"meyve suyu", "engine":"lora"}
```

Varsayılan `classical` motoru değerlendirme ile seçilen klasik modeli kullanır. Eğitim yapmak, modelin Türkçede yeterli performansa ulaştığı anlamına gelmez; gerçek fiş kalemleri ayrıca etiketlenmelidir.

## Semantik RAG

Varsayılan `tfidf` internet ve model indirmesi olmadan çalışır. Çok dilli MiniLM embedding ile gerçek semantik arama için:

```powershell
docker compose build app
docker compose -f compose.yaml -f compose.semantic.yaml up -d --build app
docker compose run --rm finetune python -m scripts.evaluate --rag-backend semantic
```

İlk sorguda embedding ağırlıkları indirilir. Küçük yerel belge koleksiyonunda normalize embedding vektörleri üzerinde tam cosine araması yapılır; FAISS/Chroma zorunlu değildir. `data/knowledge/*.md` bilgi belgeleri ve kaydedilmiş fiş metinleri aranır. Yüklenen görseller diske kaydedilmez; onaylanan metin SQLite içinde saklanır. Belge silinince yeni sorgularda aramadan çıkar. Her cevap arama motorunu ve kaynak parçalarını belirtir. Başlangıç retrieval testi yalnızca beş yazılmış bilgi sorusunu kapsar; cevap doğruluğu/faithfulness ölçümü olarak sunulmaz.

## ChatGPT / OpenAI API ile finans asistanı

1. [OpenAI Platform](https://platform.openai.com/api-keys) üzerinden proje API anahtarı oluştur. API kullanımı ChatGPT aboneliğinden ayrı faturalandırılır; API hesabının faturalandırmasını ve kullanım limitlerini kontrol et.
2. Proje kökünde `.env` yoksa `.env.example` dosyasını `.env` olarak kopyala. Mevcut dosyanın üzerine yazmadan şu alanları düzenle:

```dotenv
OPENAI_ENABLED=true
OPENAI_API_KEY=kendi-proje-api-anahtarin
OPENAI_MODEL=gpt-6-luna
GEMINI_ENABLED=false
```

Örnekteki model kimliği hesabında erişilebilir olmalıdır; başka bir Responses API metin modeli de seçilebilir. Entegrasyon ek paket gerektirmeden sunucudaki `httpx` ile `POST /v1/responses` kullanır. İlk kurulumda kodu Docker'a almak için:

```powershell
docker compose up -d --build app
```

Yalnızca `.env` değiştirildiğinde, çalışan uygulamaya ayarları yüklemek için:

```powershell
docker compose up -d --no-deps --force-recreate --wait app
```

Normal `restart`, `.env` değişikliklerini konteynere aktarmaz. Arayüzden **Finans asistanın** bölümüne girip bir soru sor. Başlıktaki sağlayıcı etiketi yapılandırmayı gösterir; başarılı yanıtın üzerinde **ChatGPT / OpenAI** görünür. `/api/health` içindeki `openai_enabled` yalnızca ayarların dolu olduğunu gösterir, anahtarın geçerliliğini doğrulamaz.

Harcama hesapları SQL/Python ile, belge arama mevcut RAG sistemiyle yapılır; yalnızca oturum açan kullanıcının hesapları ve erişebildiği kaynaklar modele iletilir. API açıldığında soru, ilgili belge metinleri ve hesaplanan özet OpenAI'ye gönderilir. Görsel gönderilmez. Anahtar sunucuda kalır; `.env` Git'e ve Docker imajına dahil edilmez. Yanıt için `store=false` gönderilir; bu ayar tüm sağlayıcı veri saklama politikalarının yerine geçmez. Soru başına bağımsız istek yapılır; önceki sohbet mesajları modele gönderilmez.

Anahtar/model eksikse, kota biterse, zaman aşımı olursa veya geçerli bir yanıt alınamazsa kullanıcıya açıklama gösterilir ve yerel yanıt korunur. İki sağlayıcı da etkinse OpenAI seçilir; hatada Gemini'ye otomatik geçilmez. `OPENAI_ENABLED=false` ve `GEMINI_ENABLED=false` ile tamamen yerel çalışır. Canlı API çağrısı geçerli anahtar olmadan test edilemez; otomatik testler sahte API yanıtlarıyla çalışır.

[Resmî başlangıç rehberi](https://developers.openai.com/api/docs/quickstart), [model kataloğu](https://developers.openai.com/api/docs/models), [Responses API](https://developers.openai.com/api/reference/resources/responses/methods/create). Daha ayrıntılı OpenAI geliştirme yardımı için isteğe bağlı OpenAI Developers eklentisi de kullanılabilir.

## Gemini (isteğe bağlı eski bağlantı)

`.env.example` dosyasını `.env` olarak kopyalayıp yalnızca kullanacaksan ayarla:

```dotenv
GEMINI_ENABLED=true
GEMINI_API_KEY=anahtarin
GEMINI_MODEL=hesabinda-erisilebilir-model-kimligi
```

```powershell
docker compose up -d --force-recreate app
```

Model kimliği bilerek sabitlenmedi; hesabında desteklenen kimliği kullan. REST `generateContent` entegrasyonu var. Anahtar yoksa veya API hatası olursa yerel açıklama çalışır. Etkinleştirildiğinde soru, ilgili belge parçaları ve hesaplanan özet Gemini'ye gönderilir. Anahtar frontend'e verilmez. [Resmî Gemini belgeleri](https://ai.google.dev/gemini-api/docs).

## Test ve değerlendirme

Fiş yüklerken **Görüntü okuma motoru** alanından PaddleOCR veya Tesseract seçilir. Varsayılan PaddleOCR'dir. PP-OCRv5 sunucu metin tespit modeli ve Türkçe destekleyen Latin tanıma modeli CPU üzerinde çalışır. İlk açılışta model ağırlıkları indirilir; sonraki açılışlarda `paddle-ocr-cache` volume'ü kullanılır. API anahtarı ve GPU gerekmez. OCR servisi yalnız Docker ağına açıktır; yüklenen fişler harici OCR API'sine gönderilmez. OCR hatasında başka motorun sonucu sessizce sunulmaz.

```powershell
docker compose up --build -d
# Aynı mevcut altı görüntüde, aynı ayrıştırıcıyla ölçüm:
docker compose run --rm train python -m scripts.compare_ocr
```

İlk aşamanın sonuçları `reports/ocr-comparison.json`, ham motor çıktıları `reports/ocr-comparison/` altında ve **Model laboratuvarı** ekranında bulunur. Toplam/tarih tam eşleşmesi, satır tutarı precision/recall/F1 ve uçtan uca süre ölçülür. Satır tutarı eşleşmesi ürün adının doğru okunduğunu kanıtlamaz. Tam sayfa transkripti olmadığından bu altı fişte CER/WER boş kalır. İlk karşılaştırma yeniden çalıştırılırsa başlangıç modeli ve bölgesel okuma kapalı durumu açıkça seçilir.

24.11.2026 tarihli, mevcut aynı altı fişte CPU karşılaştırması:

| Ölçüm | Tesseract | PaddleOCR |
| --- | --- | --- |
| Doğru toplam | 5/6 | 5/6 |
| Doğru tarih | 4/6 | 5/6 |
| Eşleşen ürün tutarı | 11/12 | 12/12 |
| Çıkarılan satır | 12 | 13 |
| Satır tutarı F1 | 0,917 | 0,960 |
| Ortalama uçtan uca süre | 17,05 sn | 23,45 sn |

PaddleOCR bir fişte `TOP` toplam kısaltmasını fazladan ürün satırı olarak bıraktı ve bir tarihte yıl hatası yaptı. Bu kalan hatalar raporda korunur; kullanıcı denemesinden önce sonuçlar kusursuzmuş gibi sunulmaz. Kesilen bir ölçüm `python -m scripts.compare_ocr --resume` ile aynı görüntü/model kaydı doğrulanarak tamamlanabilir.

Sabit sürümler: PaddleOCR 3.3.2, PaddlePaddle 3.2.2, PaddleX 3.3.13. Modeller: `PP-OCRv5_server_det`, `latin_PP-OCRv5_mobile_rec`; sayfa ve satır yönü modelleri etkindir. [Resmî model ve Türkçe destek açıklaması](https://www.paddleocr.ai/v3.6.0/en/version3.x/algorithm/PP-OCRv5/PP-OCRv5_multi_languages.html).

### Bölgesel yeniden okuma ve Türkçe OCR fine-tuning

PaddleOCR, düşük güvenli satırları, eksik toplam başlığını ve çelişen tarihleri en fazla altı fiziksel satırda tekrar okur. Döndürülmüş görüntüdeki gerçek koordinatlar kullanılır. Kırpım, kontrast ve eşikleme varyantlarından elde edilen yeni tutar/tarih yalnız en az iki okumada uzlaşma ve yeterli güven varsa kabul edilir. Belirsiz sonuç korunur ve kullanıcıya gösterilir. Yeni okuma eski satırı değiştirir; ürün veya fiyat satırı çoğaltılmaz. Önizlemedeki **Yeniden okunan satırlar** bölümünde sonuçlar görülebilir.

Kaynak transkriptli 1.000 Türkçe fiş kırpımında OCR karakter çıktı katmanı gerçek CTC kaybıyla uyarlandı. Görsel omurga sabit kaldı. Eğitim/doğrulama/test: 680/164/156; sekiz epoch, seçim validation CER ile. Kaynak otomatik OCR tahmini değildir; kaynak tarafından verilen görüntü/transkript çiftidir. Kırpımların ana fiş/market eşlemesi olmadığından market bazında bağımsızlık kanıtlanamaz.

```powershell
docker compose run --rm train python -m scripts.prepare_ocr_adaptation --limit 1000
docker compose run --rm train python -m scripts.prepare_paddle_training
docker compose run --rm --no-deps ocr-finetune python -m scripts.finetune_ocr --epochs 8
docker compose run --rm --no-deps ocr-finetune python -m scripts.verify_ocr_export
docker compose up --build -d app
docker compose run --rm train python -m scripts.evaluate_ocr_upgrade
```

`models/ocr-adaptation/` eğitilmiş ağırlık, statik çıkarım modeli, kaynak kod commit'i, veri özelliği önbelleği ve dağıtım kararını içerir. `reports/ocr-finetuning.json` dışa aktarılmış modelin gerçek OCR hattındaki önce/sonra CER/WER/doğruluk ölçümünü içerir; bunlar tam fiş metrikleri değildir. `reports/ocr-upgrade.json` mevcut altı tam fişte bölgesel okuma ve bölgesel okuma + uyarlamayı ayrı gösterir. Aynı kaynaktan gelen bu tam fişler yeni marketler için bağımsız test sayılmaz. Fine-tuning tamamlandıktan sonra kaynak etiketler veya test metinleri ürün sözlüğüne otomatik eklenmez.

Uyarlanmış ağırlıklar ancak `deployment.json` içinde `accepted` ve `export_verified` doğruysa otomatik kullanılır. Örneğin servis içi `/recognize?profile=base&retry_regions=false` başlangıç kontrolünü; `/recognize?profile=adapted&retry_regions=true` uyarlanmış okumayı seçer. Ana API aynı seçenekleri `ocr_profile` ve `retry_regions` sorgu parametreleriyle destekler.

Güncel dışa aktarılmış modelin 156 test kırpımında tam metin doğruluğu %54,49 → %66,67; CER %8,16 → %6,82; WER %31,73 → %23,72 oldu. Bu sonuçlar kaynak kırpımlarında ölçüldü; kişisel fişlerde aynı başarı garanti edilmez. Ürün kategorileri bu metriklere dahil değildir.

Tam fiş entegrasyonunda `kg` → `k9` OCR bozulmasının birim fiyatı fazladan ürün yapması engellendi. `TOP` satırı yalnız diğer kalemlerin toplamı, vergi satırı ve açık ödeme tutarı doğruluyorsa toplam kabul edilir; gerçek `TOP` ürünü korunur. Bu korumalar tüm yöntemlere eşit uygulanır. Kaydedilmiş OCR metinleriyle yeniden ayrıştırma için `python -m scripts.evaluate_ocr_upgrade --reparse` kullanılır; korumalar öncesi sonuçlar `reports/ocr-upgrade-before-parser-guards.json` içinde saklanır.

```powershell
docker compose run --rm test
docker compose --profile qa run --build --rm browser-test
docker compose run --rm train python -m scripts.evaluate
# Gerçek Türkçe fişlerden deterministik örneklem:
docker compose run --rm train python -m scripts.collect_receipts --limit 12
docker compose run --rm train python -m scripts.evaluate_receipts
```

Tam transkriptli bağımsız OCR verisi için `data/raw/ocr/manifest.csv`:

```csv
image,transcript,total_cents
fis1.jpg,fis1.txt,12980
```

```powershell
docker compose run --rm train python -m scripts.evaluate --ocr-manifest data/raw/ocr/manifest.csv
```

Görsel ve transkript dosyaları manifestin bulunduğu klasörün altında olmalıdır. CER/WER tam transkript ister; yapılandırılmış toplam/tarih etiketleriyle bunlar uydurulmaz. Gerçek fiş alan değerlendirmesi ve tam transkript değerlendirmesi aynı `reports/ocr.json` yolunu kullanır; son çalıştırılan sonuç arayüzde gösterilir. Deney sonuçlarını ayrı kopyalarla saklayın.

Raporlar `reports/` içinde ve arayüzün **Model laboratuvarı** bölümünde. Sentetik başlangıç başarısı, gerçek fiş başarısı ve kısa LoRA deneyi birbirinden açıkça ayrılır. Mevcut klasik modelin macro F1'i düşük; bu bir ilk deney, güvenilir bir son model iddiası değildir. Türkçe fiş testleri için ürün adları, tutarlar ve insan tarafından doğrulanmış kategoriler içeren ayrı bir veri kümesi oluşturulmalıdır.

## Kalıcılık ve sınırlar

Türkçe kısaltmalar, işletmeye göre onaylı ürün eşleştirmeleri ve CORD-v2 değerlendirmesi için [Türkçe fiş veri rehberine](docs/TURKCE_FIS_VERISI.md) bakın. Önizleme ödeme, toplam, indirim ve vergi satırlarını ürünlerden ayırır; elenen satırlar arayüzde görülebilir. Adisyon indirimi yalnızca ürün toplamı, ara toplam, indirim ve net toplam tam uyuştuğunda kuruş bazında ürünlere dağıtılır. Belirsiz durumlarda tutarlar otomatik değiştirilmez.

- SQLite verileri `fintrack-state` Docker volume'ünde; model/veri/rapor dosyaları proje altındaki bind mount'larda kalır. `docker compose down` kayıtları korur.
- Tek kullanıcılı yerel araştırma uygulaması; port yalnızca `127.0.0.1` üzerinde açılır. Kullanıcı girişi/çok kiracılı veri ayrımı içermez.
- Dosya sınırı 12 MB; PDF en fazla 10 sayfa, görsel en fazla 25 MP. Türkçe ve İngilizce Tesseract dil paketleri imajda bulunur.
- Ödemeler, indirimler, adet/birim fiyat düzenleri ve belirsiz OCR çıktısı elle kontrol edilir. İadeler/negatif tutarlar ve çoklu para birimi desteklenmez; tutarlar TRY ve pozitif giderdir.
- Sayısal asistan belirli Türkçe dönem/kategori/sorgu kalıplarını destekler. Önceki ay karşılaştırması, bu ay bugüne kadar ile önceki ayın tamamını karşılaştırır; metinde belirtilir. Serbest metinden keyfî SQL üretilmez.
- Anomali kararı kayıt anında hesaplanır; geçmiş tarihli kayıt ekleme/silme önceki kararları geriye dönük yenilemez.
- OpenAI/Gemini gerçek çağrısı API anahtarı olmadan doğrulanamaz. İşlevsel testler ve masaüstü/mobil Chromium akışı geçti. Tarayıcı testi kendi eklediği belgeyi sonunda siler; ekran görüntüleri `reports/screenshots/` içindedir.

## Dosyalar

```text
api/                  FastAPI ve doğrulanan kayıt akışı
frontend/             Türkçe responsive arayüz (harici CDN yok)
src/                  OCR, sınıflandırma, anomali, RAG, SQL ve asistan
scripts/              Veri toplama, eğitim, fine-tuning, değerlendirme
data/catalog.json     Türkçe sentetik temel ürün açıklamaları
data/knowledge/       RAG bilgi belgeleri
data/evaluation/      Sabit değerlendirme sorguları
data/raw/             Kaynak veriler ve provenance
data/processed/       CSV, train/validation/test JSONL ve SHA256 manifesti
models/               Eğitilmiş klasik model ve LoRA adaptörü
reports/              Ölçülen metrikler ve loss grafiği
tests/                OCR, Türkçe tahmin, API ve hesaplama testleri
```
