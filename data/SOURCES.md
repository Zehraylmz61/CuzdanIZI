# Veri kaynakları ve seçim kararları

v7 ek kaynaklar (26.11.2026):

| Kaynak | Sabit commit | Kullanım |
|---|---|---|
| [Türkçe e-ticaret NER](https://huggingface.co/datasets/gururaser/turkish-ecommerce-ner-dataset) | `35242643b95cfcd826e411193a7eb07d52fb8ceb` | 1.700 sentetik ürünün tamamı 12 mevcut harcama kategorisine çevrildi; birleşik veride 1.404 tekil açıklama |
| [CORU](https://huggingface.co/datasets/Timokerr/CORU) | `a0df82da0efbc50f79054fc4407fb79d73956af0` | Arapça/İngilizce kaynak; metin modeli için Latin harfli 2.490 açıklama, OCR için kaynak transkriptli 999 gerçek Latin kırpımı |
| [SCU Receipt-Dataset](https://github.com/SCU-CENG/Receipt-Dataset) | `f88a3cbf8c04be5e86460b7f19c5e11fa14df305` | Gerçek Türkçe fişlerden kaynak transkriptli 4.979 tekil OCR kırpımı; alan etiketleri harcama kategorisi yerine geçirilmez |

Üç yeni kaynak kartındaki lisans **MIT**. Ham dosyalar, kartlar, API metadata ve hashler `data/raw/additional-sources/` altında saklanır; önceki kaynakların lisansları ayrıca geçerlidir. NER'de ürün adı tek girdidir; kategori alanı/NER etiketleri yalnız hedef eşlemesi içindir. Kaynak ürün tipleri ayakkabı→Giyim, kozmetik→Sağlık, çanta/saat→Aksesuar biçiminde mevcut şemaya çevrilir. Mutfak/mobilya Ev ve temizlik, ayrı sınıfı olmayan bilinen elektronik Diğer olur. 4.320 önceki kozmetik/bakım ürünü özgün kaynak hiyerarşilerinden Sağlık'a taşınır. Sabun/ıslak havlu Ev ve temizlik olarak korunur. Kullanıcının kayıtlı harcamaları yeniden etiketlenmez.

`data/processed/additional-v7/ner-fintrack-labeled.csv` tüm NER kayıtlarının açıklama, FinTrack etiketi, kaynak etiketi, aile/split ve birleşik veriye kabul durumunu içerir. `quarantine.jsonl` çelişkili/belirsiz kaynakları, `labels-migrated.jsonl` önce/sonra etiketlerini açıklar. Yeni birleşik veri 42.019 kayıt (21.511/9.800/10.708); eşleşen aileler en sıkı mevcut holdout bölümüne taşınır. Eski v6 eğitimindeki açıklamalar yeni kaynak önce/sonra karşılaştırmasından ayrıca çıkarılır. CORU'da Latin sınıflandırıcıya alınmayan Arapça eşlemeler `coru-labeled-all-languages.jsonl` içinde korunur.

OCR kaynağı ayrı tutulur. CORU arşivlerinde fiş dışı MRZ/pasaport örnekleri ve bölümler arasında aynı ana fişten kırpımlar saptandı: UUID ana fiş kimliği olmayanlar çıkarılır; kalan ana fişler tek bölüme kapatılır; ortak transkript/görüntüler bölümler arasında paylaşılmaz. SCU'nun eski 680/164/156 ayrımı korunur, ek kırpımlar transkript gruplarıyla ayrılır. Birleşik 5.978 kırpım 4.129/900/949 olarak bölünür. SCU kırpımlarının ana fiş eşlemesi yayımlanmadığı için fiş/market bağımsızlığı garanti edilmez. Eğitim yalnız train; seçim validation CER/accuracy ile, test sonuçları sonradan raporlanır. Görsel omurga ve sıra kodlayıcısı sabit, CTC karakter başlığı eğitilir. Altı tam fiş fotoğrafı yalnız keşifsel regresyondur; OCR kırpım aileleriyle bağımsızlığı doğrulanamaz. Kaynak ürün kategorileri boş olduğundan bu fotoğraflarda kategori accuracy ölçülmez.

v5 kategori ayrımı (25.11.2026): Kullanıcının isteğiyle Kırtasiye, Eğitim'den ayrıldı. Hulusiaa ürün ağacındaki `Kitap, Kırtasiye, Oyuncak > Kırtasiye` yolu artık **Kırtasiye**, kitap yolu **Eğitim** olur; 915 kabul edilmiş kaynak ürünü yeni kategoriye taşındı. İki kaynak toplam 32.456 tekil yeni açıklama verir (9.912 + 22.544). `Çift taraflı bant` kaynağındaki ev ürünü etiketi yeni açık kırtasiye etiketimizle çeliştiği için önceki `Sinema` çakışmasıyla birlikte karantinaya alınır. Ham kaynaklar/sabit revizyonlar aynıdır; değişen eşleme ve hash güncel `hulusiaa-data.json` içindedir. Yeni test 12 etiketlidir; v4'ün 11 etiketli skorları tarihsel rapor olarak kalır. Bu etiket değişikliği OCR ağırlığı güncellemesi değildir.

v4 Türkçe ürün aktarımı (25.11.2026):

| Kaynak | Sabit sürüm | Ham kayıt | Tekil yeni açıklama |
|---|---|---:|---:|
| [Hulusiaa/tr_food_product_catalog_with_ingredients](https://huggingface.co/datasets/Hulusiaa/tr_food_product_catalog_with_ingredients) | `ff9a4e1fd6ce3c9aa7733495996226d7b5bd3867` | 9.981 | 9.912 |
| [Hulusiaa/turkish-product-category-finetune-openai](https://huggingface.co/datasets/Hulusiaa/turkish-product-category-finetune-openai) | `cc456a0190f2b88aff1731cf0bbd2369db385cf2` | 28.474 train + 3.164 eval | 22.545 |

İki kaynak **CC BY-NC 4.0** lisanslıdır: Hulusiaa'ya atıfla eğitim/araştırma ve ticari olmayan kullanım. Kartlar web scraping ile toplanan ürün metinleri olduğunu bildirir; bağımsız insan etiket kontrolü kanıtlanmış değildir. `synthetic=false` kaynakta bildirilen ürün metni kökenini ifade eder, gerçek fiş fotoğrafı veya doğrulanmış harcama işlemi anlamına gelmez. Kaynak README'leri, SHA256 hashleri ve commit'ler `data/raw/hulusiaa/*/metadata.json` altında saklanır. Bu veriler tutar/anomali eğitimine veya OCR görüntü eğitimine katılmaz.

Katalog içindeki kategori listesi yapraktan köke; ikinci kaynaktaki cevap ağacı kökten yaprağa ilerler. Bu yönler açıkça düzeltilir. `scripts.normalize_hulusiaa` sadece ürün adı ve kategori yolunu çıkarır; prompt/cevap şablonu veya etiket metni özellik olamaz. `Sinema` adlı, önceki proje etiketiyle çelişen kayıt karantinaya alınır; iki eski açıklama tekrar eklenmez. Katalogdaki 69 tekrar ve ikinci kaynaktaki 9.090 kaynak içi/kaynaklar arası tekrar çıkarılır. Kalan 32.457 açıklama `hulusiaa.normalized.csv` olur. Kategori eşleme kuralları aynı betiktedir. Pet/elektronik gibi bilinen ama özel kategorisi olmayan ürünler **Diğer**; tanınmayan gerçek OCR girdileri çalışma zamanında kategorisiz kalır.

Miktar, paket, sayısal SKU ve giyim boyut/renk varyantları aile gruplarıyla tutulur. Kaynak eval ailelerinin katalog/train kopyaları validation/test'e taşınır. Projedeki eski sabit test açıklamaları ve birbiriyle eşleşen ürün grupları eğitime sızamaz. Bu denetim anlamsal eşdeğer her kısaltmayı yakaladığını veya görülmemiş market başarısını kanıtlamaz. Aynı sabit eski test ve yeni ürün ailesi testi hem önceki arşivli modelle hem yeni dağıtım modeliyle, sözlük/feedback kapalı ölçülür. Raporlar `reports/hulusiaa-v4/` altındadır.

v3 referans aktarımı:

| Kullanıcının gönderdiği kaynak | Tekil metin kabulü | Hazırlanan tutar | Karar |
|---|---:|---:|---|
| ramyapintchy/personal-finance-data | 0 | 1.076 | Rastgele cümleler metin eğitiminden çıkarılır; gider tutarları anomali için |
| bukolafatunde/personal-finance | 56 | 617 | Açıklama-kategori eşlemesi uygun giderler; kaynaklar arası tekrar sonrası net 53 yeni metin |
| tharunprabu/my-expenses-data | 0 | 231 | 277 satırın notları tamamen boş; yalnız gider tutarları |
| ismetsemedov/personal-budget-transactions-dataset | 0 | 4.597 | Açıklama yok; üç CSV'deki 8.044 tekrar kaldırılır; tutar/kategori geçmişi için |

Kaynak dosyaları `data/raw/references/`, SHA256 ve API lisans metadata'sı her klasörde `audit.json`/`metadata.json` içindedir. Bukola kaynağının lisansı API'de `Unknown` dönmüştür; veriler yeniden dağıtılmaz. Kaynağın kişisel/gerçek olduğu bağımsız olarak doğrulanmadığından bu açıklamalar `synthetic=unknown` olarak saklanır. Ham toplamlar tekilleştirme ve gider/gelir/transfer filtrelerinden geçer. Kategori etiketi, eksik açıklama yerine doldurulmaz. Tutarlar TRY'ye çevrilmez; her kaynak/kategori/para biriminin kendi medyan ve MAD ölçeği kullanılır.

Yeni encoder adayları [çok dilli E5 small](https://huggingface.co/intfloat/multilingual-e5-small) ve [çok dilli MiniLM](https://huggingface.co/sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2). Model sürümü ve indirilen her dosyanın hash'i `models/embedding*/manifest.json` içinde tutulur. Sınıflandırma başarısı hazır encoder'ın cosine puanı olarak raporlanmaz; proje etiketleriyle eğitilen sınıflandırıcı ayrıca değerlendirilir.

v2: `product_aliases.json`, Türkçe market ürünleri, temizlik ürünleri, restoran bağlamı ve diğer kategoriler için açıkça denetlenebilir ürün adları içerir. Bunlardan kısa fiş açıklamaları ve miktar varyasyonları üretilerek sentetik eğitim verisi genişletilir. Farklı kaynaklarda birebir aynı açıklamaları paylaşan gruplar birleştirilir. Ürün sözlüğü çalışma zamanında da kullanılır; bu eşleştirme ML öğrenimi olarak gösterilmez. Yeni klasik model raporu yalnız ML bileşenini ölçer. Kişisel düzeltmeler ayrı yerel feedback tablosunda tutulur.

| Kaynak | Kullanım | Kaynak durumu |
|---|---|---|
| `data/catalog.json` | Türkçe ürün kalemi/işlem sınıflandırma, LoRA eğitim örnekleri | Özgün, elle tanımlanmış temel ifadelerden şablonla üretilmiş **sentetik** veri |
| [bipin2/transaction-categorization](https://www.kaggle.com/datasets/bipin2/transaction-categorization) | Yardımcı İngilizce işlem sınıflandırma | Kaggle metadata: Apache 2.0; 5.000 satır; bu projede gerçek kullanıcı verisi olarak kabul edilmez, `synthetic=true` |
| [SCU-CENG/Receipt-Dataset](https://github.com/SCU-CENG/Receipt-Dataset) | Gerçek Türkçe fişlerde OCR/alan çıkarımı değerlendirmesi | Kaynak MIT lisansı içerir; kaynak ve LICENSE indirme klasöründe saklanır |
| `data/knowledge/budget.md` | Bütçe/kategori açıklamaları için başlangıç RAG koleksiyonu | Proje için yazılmış 5 kısa bilgi bölümü; banka/fon yatırım belgesi değildir |
| Kaydedilen kullanıcı belgeleri | Kullanıcının kendi belgelerinden retrieval | Eğitim setine otomatik eklenmez; SQLite'ta yerel tutulur |

Kaggle kaynağı 24 Kasım 2026 tarihinde API üzerinden indirildi. `transactions_raw.csv`: `transaction_id,date,merchant_name,amount,description,category`. Rastgele işlem numaraları kaldırıldı; aynı açıklamalar tekilleştirildi; 359 farklı açıklama kabul edildi. Kategoriler:

- `FOOD_DINING` → Restoran
- `TRANSPORT` → Ulaşım
- `UTILITIES` → Fatura
- `HEALTHCARE` → Sağlık
- `ENTERTAINMENT` → Eğlence

`SHOPPING` gıda/giyim/ev ürünlerini ayırmadığı için, `TRAVEL` ulaşım/konaklama karışabildiği için; `OTHER`, `TRANSFER`, `SALARY_INCOME` kapsam dışı olduğu için çıkarıldı. Tutarlar farklı para biriminde olabileceğinden uygulamanın TRY harcama kayıtlarına aktarılmaz. Açıklama sınıflandırma eğitiminde tutar özelliği kullanılmaz. Her işletmenin tüm açıklamaları aynı grupta tutulur. Özgün arşiv SHA256 ve dönüşüm sayıları `data/raw/kaggle/provenance.json` dosyasındadır. Dış veri kod deposuyla yeniden dağıtılmak üzere izlenmez; betikle yeniden indirilir.

İlk incelenen [ramyapintchy/personal-finance-data](https://www.kaggle.com/datasets/ramyapintchy/personal-finance-data) kaynağında açıklamalar `Score each.` gibi anlamsız rastgele cümlelerdi. Açıklama–harcama etiketi ilişkisi olmadığı için sınıflandırmaya **katılmadı**.

SCU-CENG kaynağında 1.068 fiş ve ayrı OCR kırpıntıları bulunur. `Infromation Extraction Json` dizinindeki etiketler işletme, tarih, toplam, ürün adı ve tutarı içerir; ürünlerin harcama kategorileri boş olabilir. Bunlara kendi model tahminimizi yapıştırıp gerçek etiket gibi değerlendirmiyoruz. `collect_receipts` sabit seed=42 ile deterministik görüntü örneklemi indirir ve Git commit'ini kaydeder. `evaluate_receipts` yalnızca etiketli toplam ve tarih eşleşmesini ölçer. Bu örneklem geliştirme/inceleme verisidir; nihai bağımsız benchmark değildir.

Gerçek Türkçe ürün sınıflandırma başarısını ölçmek için farklı market ve tarihlerden gelen, kişisel bilgileri çıkarılmış fiş kalemlerini insan tarafından etiketleyin. Aynı fiş/işletme/ürün varyantları eğitim ile test arasında paylaşılmamalıdır. Etiketleme öncesinde kategori yönergesi belirleyin: paketli meyve suyu **Gıda**, restoranda tüketilen öğün **Restoran**, deterjan **Ev ve temizlik**. Belirsiz kalemleri bağımsız gözden geçirin; tahmini etiketi altın standart kabul etmeyin.

Modeller: varsayılan fine-tuning modeli [Qwen3-0.6B](https://huggingface.co/Qwen/Qwen3-0.6B), ilk karşılaştırma denemesinde [Qwen2.5-0.5B-Instruct](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct); semantik aramada [paraphrase-multilingual-MiniLM-L12-v2](https://huggingface.co/sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2). Küçük Qwen'in Türkçe performansı veriyle ölçülmelidir; parametre güncellemesi tek başına yeterlilik kanıtı değildir. LoRA uygulaması [PEFT resmî belgelerine](https://huggingface.co/docs/peft/en/quicktour) dayanır.

OCR uyarlaması için ayrıca SCU-CENG kaynağının `OCR Dataset/` dizinindeki TIFF/`.gt.txt` çiftleri kullanıldı. Kaynak commit'i `f88a3cbf8c04be5e86460b7f19c5e11fa14df305`; programatik denetimde 21.314 eşleşen çift bulundu. Deterministik alt kümede 1.000 görüntü/transkript vardır: 680 eğitim, 164 doğrulama, 156 test. Bunlar kaynak tarafından sağlanan transkriptlerdir; modelin kendi tahminleri eğitim etiketi yapılmadı. Aynı normalize metin ve görüntü hashı bölümler arasında paylaşılmaz. Ana fiş ve market eşlemesi kaynak kırpımlarında bulunmadığı için market bazında bağımsızlık iddia edilmez. Bu kırpımlar kategori eğitimine veya ürün sözlüğüne otomatik eklenmedi.

PaddleOCR eğitim kodu `v3.3.2`, commit `95dc316a8490a350c1d1fcf3bc80bf83d4e52450`; kod Apache-2.0 lisanslıdır. Latin başlangıç ağırlıkları resmî Paddle kaynağından indirildi. Kaynak arşiv/model hashleri `models/ocr-adaptation/source.json` ve dağıtım raporlarında, veri kaynağı/lisans/hashler `data/raw/ocr-adaptation/` altında saklanır. Karakter çıktı katmanı CTC kaybıyla uyarlandı; görsel omurga sabit kaldı. Dışa aktarılmış modelin gerçek PaddleX hattındaki CER/WER ve tam kırpım metni doğruluğu `reports/ocr-finetuning.json` içinde ölçülür.
