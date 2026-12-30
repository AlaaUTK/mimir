# Mimir: Mevzuat Etki Analizi ve Düzenleme Asistanı

> *Değiştirmeden önce Mimir'e danış.*

**Sürüm:** 1.0.0 (tek kaynak: `app/version.py`)

Kurumların kendi mevzuatında soru sormak ve değişiklik hazırlamak için yapay zekâ destekli bir çalışma alanı. Kullanıcı bir maddede yapmak istediği değişikliği günlük dille yazar. Sistem:

- resmi mevzuat diliyle taslağı hazırlar,
- taslağı kütüphanedeki üst normlarla karşılaştırır, üst norma aykırıysa engeller,
- değişiklikten etkilenen bağlı maddeleri bulur ve onlar için uyum taslağı önerir,
- sonucu Word ve PDF olarak verir.

Ayrıca mevzuat hakkında kaynak gösterimli soru-cevap yapılabilen bir **Sohbet Asistanı** vardır.

Sistem çok kullanıcılıdır. Her kullanıcı kendi hesabıyla girer. Projeleri, sohbetleri ve çıktıları yalnızca kendisine aittir.

---

## İçindekiler

1. [Kurulum ve çalıştırma](#kurulum-ve-çalıştırma)
2. [Arayüz](#arayüz)
3. [Değişiklik akışı](#değişiklik-akışı)
4. [Sohbet Asistanı](#sohbet-asistanı)
5. [Öğrenci tarafı](#öğrenci-tarafı)
6. [Şartnameler](#şartnameler)
7. [Mevzuat külliyatı](#mevzuat-külliyatı)
8. [Kütüphaneler](#kütüphaneler)
9. [Mimari](#mimari)
10. [Hesaplar ve güvenlik](#hesaplar-ve-güvenlik)
11. [Verilerin tutulduğu yerler](#verilerin-tutulduğu-yerler)
12. [Testler](#testler)
13. [Bilinen sınırlamalar](#bilinen-sınırlamalar)
14. [Dizin yapısı](#dizin-yapısı)

---

## Kurulum ve çalıştırma

**Gereksinimler**
- Python 3.14 (sistem bu sürümle test edilmiştir)
- İnternet erişimi: Yapay zekâ modelleri Evren API üzerinden uzakta çalışır. Bilgisayara model indirmek ya da GPU gerekmez. Arayüzün kendisi dışarıdan dosya yüklemez; bağlantı grafı kütüphanesi (vis-network 9.1.9) `app/static/vendor/` altında gelir.

Veritabanı sunucusu ya da Docker gerekmez. Arama, atıf grafı ve kullanıcı verileri yerel dosyalarda tutulur.

### Windows (tek tık)

**`run.bat`** dosyasına çift tıklayın.

- İlk çalıştırmada `venv` sanal ortamı oluşturulur. Kütüphaneler `requirements.lock` içindeki test edilmiş sürümleriyle kurulur.
- `.env` yoksa `.env.example`'dan oluşturulur.
- 8501 portunda kalmış eski bir sunucu varsa kapatılır.
- Sunucu başlar ve tarayıcıda `http://127.0.0.1:8501` açılır.

Kapatmak için terminal penceresinde `Ctrl+C` tuşlarına basın ya da pencereyi kapatın.

### Manuel kurulum (Linux / macOS / terminal)

```bash
python -m venv venv
source venv/bin/activate            # Windows: venv\Scripts\activate
pip install -r requirements.txt -c requirements.lock
cp .env.example .env                # EVREN_API_KEY değerini girin
python -m uvicorn app.main:app --host 127.0.0.1 --port 8501
```

> Sunucu **tek süreçle** çalışmalıdır; `--workers` vermeyin. Kullanıcı çalışma alanları, kilitler ve giriş sayaçları bellekte tutulur.
>
> `--reload` yalnızca geliştirme içindir. Her yeniden başlatma, süren işlemleri ve sayaçları sıfırlar.

### İlk çalıştırma

1. **`.env` dosyasını doldurun.** En az `EVREN_API_KEY` girilmelidir.
2. **İlk hesabı açın.** Sistemde açılan ilk hesap otomatik olarak **yönetici** olur. İki yol var:
   - giriş ekranındaki **Hesap oluştur** sekmesi (`ALLOW_REGISTRATION=true` iken),
   - komut satırı: `python -m app.manage_users olustur --email ad@gmail.com --ad "Ad Soyad" --yonetici`
3. **Personel hesaplarını onaylayın.** Kayıt ekranından açılan hesaplar öğrencidir. "Okulda çalışıyorum" diyenler de öğrenci olarak açılır; Yönetici Paneli'nde onaylayınca personel araçları açılır. Hesapları yalnızca yönetici açsın istiyorsanız `.env` içinde `ALLOW_REGISTRATION=false` yapıp `manage_users olustur` kullanın.
4. **Çalıştığını doğrulayın.** `http://127.0.0.1:8501/health` adresi `{"durum": "ok", ...}` döndürmelidir.

### `.env` ayarları

| Ayar | Varsayılan | Açıklama |
|---|---|---|
| `EVREN_API_KEY` | — | Evren API anahtarı (zorunlu) |
| `EVREN_BASE_URL` | `https://evren-llmapi.ssyz.org.tr/v1` | API adresi |
| `MODEL_LLM` | `qwen3.8-flash-next` | Taslak, denetim ve sohbet modeli |
| `LLM_THINKING_STEPS` | `denetim` | Modelin düşündüğü adımlar (virgülle): `hedef`, `niyet`, `taslak`, `denetim`, `danisman`, `son_kontrol`, `triyaj`, `sohbet_plan`, `sohbet_bilgi`, `sohbet_sohbet`, `sohbet_fikir`. Listede olmayan adımlar düşünmesiz çalışır |
| `LLM_THINKING_BUDGET_SEC` | `60` | Düşünme, cevap başlamadan bu süreyi (sn) aşarsa istek kesilir ve aynı adım düşünmesiz tekrarlanır. Evren API düşünme bütçesi parametrelerini uygulamadığı için sınır istemcide tutulur |
| `MODEL_EMBEDDING` | `qwen3-embedding-8b` | Madde vektörleri (4096 boyut) |
| `MODEL_RERANKER` | `qwen3-reranker-8b` | Arama sonuçlarını yeniden sıralama |
| `MODEL_OCR` | `dots-ocr` | Taranmış şartname, teklif ve zeyilname sayfalarını okuma |
| `ALLOW_REGISTRATION` | `true` | Giriş ekranından kendi kendine kayıt. `false` iken hesaplar yalnızca `manage_users` ile açılır |
| `OGRENCI_GUNLUK_SINIR` | `60` | Bir öğrencinin günde yapabileceği yapay zekâ isteği (soru, dilekçe, düzeltme). `0` = sınırsız. Sayaç sunucu yeniden başlayınca sıfırlanır |
| `SESSION_TTL_HOURS` | `12` | Girişten sonra oturumun açık kalacağı süre (saat) |
| `AUTH_EVENTS_KEEP_DAYS` | `180` | Oturum olay kayıtlarının saklanacağı gün sayısı; daha eskileri sunucu açılışında silinir (`0` = hiç silme) |
| `COOKIE_SECURE` | `false` | Sunucu HTTPS arkasındaysa `true` yapın: çerez yalnızca şifreli bağlantıda gider, HSTS başlığı eklenir |
| `ENABLE_API_DOCS` | `false` | `/docs`, `/redoc` ve `/openapi.json` sayfalarını açar; yalnızca geliştirmede kullanın |

Ayar değişikliği, sunucu yeniden başlatılınca geçerli olur. `MODEL_LLM`, `LLM_THINKING_STEPS` (denetim, taslak, eş madde, son kontrol ve sohbet fikri adımları) ve `LLM_THINKING_BUDGET_SEC` yalnızca varsayılandır: yönetici **Model Ayarları** sayfasından değiştirirse oradaki seçim geçerli olur ve yeniden başlatma gerekmez.

### Sağlık kontrolü

`GET /health` giriş gerektirmez.
- Veritabanı okunabiliyor ve külliyat yüklüyse `200` döner, değilse `503` döner.
- LLM'i çağırmaz ve kullanıcı bilgisi döndürmez.

---

## Arayüz

Arayüz hesap türüne göre değişir. **Öğrenci** yalnızca Soru Sor ve Dilekçe Yardımcısı sayfalarını görür ([ayrıntı](#öğrenci-tarafı)). **Personel** aşağıdaki ilk beş sayfayı kullanır; **yönetici** hesaplarında bunlara Yönetici Paneli ve Model Ayarları eklenir. Girişte sohbet sayfası açılır.

| Sayfa | İçerik |
|---|---|
| **Sohbet Asistanı** | Mevzuat hakkında kaynak gösterimli soru-cevap ve değişiklik fikri danışma |
| **Projeler** | Kimlikli projeler (P-0001, P-0002, …) kutucuklar hâlinde; "＋ Yeni proje" ile yeni proje. Bir projeye girince 6 adımlı proje ekranı açılır (aşağıda) |
| **Mevzuat Kütüphanesi** | Seçili kütüphanedeki belgelerin tam metni, madde madde; renkli noktalar norm seviyesini gösterir |
| **Şartnameler** | Şartname yükleme, gereksinimler ve uygunluk takibi, alt sistemler, teklif kontrolü, risk taraması, değişiklik karşılaştırma, soru sorma ([ayrıntı](#şartnameler)) |
| **Öğrenci Desteği** | Öğrencilerin okula ilettiği sorular ve yanıtları, sık sorulanlar, dilekçe konularının başvuru yeri / belge / not ayarı |
| **Yönetici Paneli** (yalnızca yönetici) | Belge/madde/atıf sayıları, kullanıcılar (ad, e-posta, yetki, son giriş, proje ve sohbet sayıları, açık oturum), projelerin aşamalara göre dağılımı (pasta grafiği), son çalışılan projeler, son oturum olayları ve teknik bilgiler (modeller, veri boyutu, çalışma süresi). Hesap türü buradan değiştirilir ve personel başvuruları onaylanır; `GET /api/admin/overview` yalnızca yönetici rolüne açıktır |
| **Model Ayarları** (yalnızca yönetici) | Çalışırken değiştirilebilen ayarlar; her birinin altında neyi etkilediği yazar. Gruplar: LLM modeli; düşünme (Kırmızı Duvar denetimi, taslak, eş madde, son kontrol, sohbet fikri, düşünme süre sınırı); değişiklik akışı (eş madde araması, eş madde öneri sınırı 1–10, domino derinliği 1–3); sohbet kaynak sayısı; LLM zaman aşımı. Seçimler `data/app/model_ayarlari.json` dosyasına yazılır, `.env`'in önüne geçer ve bir sonraki LLM çağrısından itibaren tüm kullanıcılar için geçerlidir. Ayarlar tek tek ya da topluca varsayılana döndürülebilir (`GET/POST /api/admin/model_settings`, `POST /api/admin/model_settings/reset`) |

---

## Değişiklik akışı

Proje ekranı altı adımdan oluşur. Etkilenen maddeler, son kontrol ve indirme de bu ekrandadır:

1. **Mevzuat seç**
   - Değişikliği doğrudan yazabilirsiniz ("Lisans yönetmeliğinin 35. maddesine ... ekle"). Belge ve madde metinden çözülür.
   - Ya da belgeyi elle seçebilirsiniz.
2. **Madde seç**
   - Hedef belirsizse sistem madde açmaz. "Hangi maddeyi kastettiniz?" diye sorar ve aramayla bulunan 3 aday önerir.
3. **Değişikliği yaz**
   - Talimat günlük dille yazılır; LLM resmi mevzuat diliyle taslak üretir.
   - Taslak kaydedilmeden önce **üretilen metnin kendisi** üst normlarla karşılaştırılır.
   - Her düzenleme yeni bir sürüm oluşturur. "Önceki hâline dön" ile son değişiklik geri alınır.
   - Taslak doğrudan klavyeyle de düzenlenebilir. Elle yapılan düzenleme de denetimden geçer.
   - Metinden bir parça seçilerek yalnızca o kısım için talimat verilebilir.
   - Solda yürürlükteki metin, sağda taslak durur; farklar kelime düzeyinde vurgulanır.
4. **Onay**
   - Onaydan önce "Bu değişiklik N maddeyi etkileyebilir" kutusu etkilenen maddeleri ilişki türüyle listeler; "İlişki haritası" grafı açılır pencerede gösterir.
   - Ana madde **Düzenlemeyi onayla** ile onaylanır (ana madde için ayrı bir "vazgeç" düğmesi yoktur; değişiklik istenmiyorsa sürüm geri alınır ya da talimat değiştirilir). Sohbete "etkilenen maddeleri de düzelt" yazmak onay düğmesiyle aynı işi yapar.
5. **Eş maddeler ve bağlı maddeler**
   - **Eş maddeler (bağlı maddelerden önce):**
     - Ana madde onaylanınca, ana maddeye atıf yapmayan ama aynı değişikliği gerektiren maddeler aranır. Örneğin m.31'deki başarısızlık sınırı 2,00 → 2,50 yapılırsa m.30 (başarılı öğrenci) ve m.32 (sınamalı statü) bulunur.
     - Değişen değeri aynen içeren maddeler ve anlamsal olarak benzeyenler aday olur. Aynı belgedekiler önce gelir; değiştirilemez (Kanun / YÖK) maddeler önerilmez. Tek bir LLM çağrısı adayları eler; çağrı başarısız olursa yalnızca aynı belgede aynı değeri içeren maddeler önerilir.
     - Önerilen her madde için "Bu madde de konuyla ilgili, değiştirmek ister misiniz?" diye sorulur. **Evet** denirse ana maddenin talimatıyla uyum taslağı hazırlanır ve onaya sunulur. **Hayır** denirse orijinal metin korunur.
     - Bütün öneriler cevaplanınca ana madde ve onaylanan eş maddelerin bağlı maddeleri birlikte listelenir.
     - Eş madde araması yalnızca ana madde için yapılır. Öneri sayısı ve aramanın açık olup olmadığı Model Ayarları'ndan değiştirilir.
   - Onaylanan maddeye atıf yapan maddeler listelenir. Değiştirilemez (Kanun / YÖK) maddeler listeye girmez.
   - **Ön değerlendirme:** Bekleyen bütün bağlı maddeler için tek, kısa bir LLM çağrısıyla "bu değişiklik yüzünden metin değişmeli mi?" diye sorulur (genellikle birkaç saniye).
     - Değişiklik gerekmeyen maddenin orijinal metni gerekçesiyle otomatik korunur; listede "Değişiklik gerekmedi" yazar. Madde açılıp **Yine de uyum taslağı hazırla** denebilir.
     - Ana maddede çıkarılan bir süre/sayı ifadesi ("iki yarıyıl") bağlı maddede de geçiyorsa, model ne derse desin madde taslağa gönderilir. Ön değerlendirme yapılamazsa bütün maddeler için taslak hazırlanır.
   - Değişiklik gereken maddeler için arka planda uyum taslağı hazırlanır (aynı anda en fazla 2 madde). Bu taslaklar da denetimden geçer.
   - **Çok seviyeli domino:** Bir bağlı madde değiştirilerek onaylanırsa onun bağlı maddeleri de girintili olarak listeye eklenir (ör. Lisans m.10 → ÇAP m.7 → ÇAP Geçici 1, Geçici 2, m.19). Uyum taslağı, maddenin doğrudan bağlı olduğu üst maddenin yeni metnine göre hazırlanır; zincir ekranda gösterilir. Orijinali korunan maddede zincir durur. En fazla 3 seviyeye inilir (Model Ayarları'ndan 1–3), aynı madde iki kez listelenmez.
   - Kullanıcı her öneriyi onaylar ya da reddeder.
6. **Bitir ve indir**
   - **Son kontrol** onaylanan her metni taslak aşamasındaki denetim sonucuna göre işaretler: *Uyumlu / Uyarı / İhlal / Denetlenmedi*.
   - Ana maddede değişen süre ve sayıların alt maddelerde eski değeriyle kalıp kalmadığına da bakar.
   - **Bozuk fıkra/bent atıfları (kural ile):** Değişen maddeden bir fıkra ya da bent çıkarıldıysa veya numarası kaydıysa, ona atıf yapan maddeler bulunur. Örnek: ÇAP m.7'den 3. fıkra çıkarılırsa eski 4. fıkra 3. olur ve "7. maddesinin 4-b bendi" diyen Geçici Madde 1 yanlış yeri gösterir. Atıf yapan madde de değiştirildiyse son metni yeni numaralara göre denetlenir.
   - **Atıfı olmayan ama ilgili maddeler (anlamsal arama):** Atıf grafında bağlı görünmeyen ama içerik olarak benzeyen maddeler vektör aramasıyla bulunur (değişen madde başına en fazla 3). Eş madde olarak önerilip kararı verilen maddeler burada tekrar listelenmez.
   - **Son metinlerin LLM ile denetimi (tek çağrı):** Değişen bütün maddelerin son metinleri birlikte okunur: üst normlara uygunluk, maddelerin birbiriyle tutarlılığı ve anlamsal aramada bulunan maddelerin gözden geçirilmesi gerekip gerekmediği. Düşünme varsayılan olarak kapalıdır; Model Ayarları'ndaki "Son kontrolde düşünme" ile açılır. LLM yanıt vermezse kural denetimleri yine yapılır, raporda not düşülür ve "Kontrolü yenile" ile tekrar denenebilir.
   - **Bulgular üzerinde işlem:** Her bulgu için şunlar yapılabilir:
     - **Değişiklik paketine ekle:** Madde değişmez; bulgu Word değişiklik paketine "Son kontrol notları" olarak eklenir (geri alınabilir).
     - **Maddeyi düzenle / Değiştir:** Proje onay aşamasına döner; yalnızca o madde, bulunan konuyla birlikte yeniden yazdırılır ve Kırmızı Duvar denetiminden geçer. Onaylanırsa ikinci değişiklik kaydedilir, reddedilirse önceki hâli kalır. Onaylanan madde değiştiyse bağlı maddeleri domino listesine eklenir; liste boşsa son kontrol kendiliğinden yeniden çalışır.
     - **Tümünü düzenle:** Birden fazla madde sıraya alınır; kullanıcı ekrandaki maddeye karar verirken sıradakinin taslağı arka planda hazırlanır.
     - **Kalsın:** Madde değişmez ve sonraki kontrollerde tekrar önerilmez (geri alınabilir).
   - LLM bir son metin için uyarı ya da aykırılık şüphesi bildirirse Senato özetindeki "emredici sınırları aşan husus tespit edilmemiştir" cümlesi yazılmaz; ilgili madde belirtilir.
   - Gerekirse kazanılmış hakları koruyan bir **geçici madde** önerilir.
   - Senato'ya sunulacak özet ve gerekçe hazırlanır.

### Kırmızı Duvar

Talimat ya da üretilen metin, Kanun veya YÖK düzenlemesindeki emredici bir sınırı aşıyorsa işlem durdurulur (örnek: ek sınav hakkını üçe çıkarmak, 2547 m.44). Mevcut taslak bozulmaz ve kullanıcıya üst norma uygun alternatifler önerilir. Açık bir sınır ihlali içeren talimatlarda taslak hiç yazdırılmaz.

Kütüphanede "değiştirilemez" işaretlenen belgeler (kanunlar, üst kurum düzenlemeleri) kilitlidir; bu kural hem sunucuda hem arayüzde uygulanır.

### Projeler

- Her proje açılışta kalıcı bir kimlik alır: P-0001, P-0002, … Kimlik kullanıcı içinde sıralıdır ve proje silinse bile tekrar verilmez.
- "＋ Yeni proje" her zaman yeni kimlikli bir proje açar. Sohbette "projede dene" denince de yeni kimlikli bir proje açılır ve sohbette "P-000x · Projeye git" düğmesi görünür.
- Proje her işlemden sonra otomatik kaydedilir; "kaydet" düğmesi yoktur. Kullanıcı silmedikçe hiçbir proje kaybolmaz.
- Proje adı ana maddeye göre otomatik verilir (ör. "ODTÜ Lisans Eğitim-Öğretim Yönetmeliği — Madde 35"). Ad, kutucuktaki ✎ ya da proje başlığının yanındaki ✎ ile değiştirilebilir. Kullanıcının verdiği ad bir daha otomatik değişmez; ad boş bırakılırsa otomatik ada dönülür.
- Kutucuk sade tutulur: kimlik, ad, kısa durum yazısı (ör. "Düzenleniyor", "Bağlı maddeler 1/3", "Tamamlandı") ve son güncelleme. Kutucuğun altındaki şerit aşamayı renkle gösterir: **yeşil** tamamlandı, **mavi** bağlı maddeler, **turuncu** düzenleniyor, gri henüz düzenleme yok.
- Fareyle kutucuğun üzerine gelince ayrıntılar açılır: ilk değişiklik isteği, düzenleme sayısı, ilerleme, kaç maddeyi etkileyebileceği, projenin nereden açıldığı ve tarihler.
- Proje silinirse sohbetteki "Projeye git" düğmesinin yerinde "P-000x · Bu deneme silindi" notu görünür.
- Sohbetten proje açılırken ilk taslak yazılamazsa (ör. model geçersiz yanıt verdi) yeni proje iz bırakmadan kaldırılır, önceden açık olan proje geri gelir ve sohbetteki öneri tekrar denenebilir durumda kalır.
- Her girişte proje ekranı boş açılır. Kullanıcı Projeler sayfasından istediği projeye kaldığı yerden devam eder.
- İşlem geçmişi kullanıcıya özeldir ve kalıcıdır.

### Çıktılar

| Dosya | Ne zaman | İçerik |
|---|---|---|
| `degisiklik_paketi_*.docx` | İlk indirmede üretilir | Onaylanan bütün maddelerin 3 sütunlu karşılaştırma cetveli (mevcut metin, önerilen metin, gerekçe) |
| `guncellenmis_tam_belge_<belge>_*.docx` | İlk indirmede üretilir | Değişikliklerin işlendiği tam belge |
| `guncel_metin_<belge>_*.pdf` | İlk indirmede üretilir | Değişikliklerin işlendiği tam metin; yapılandırılmış madde verisinden reportlab ile dizilir, değişen maddeler kenar çizgisi ve "(Değişik: Taslak, tarih)" notuyla işaretlenir |
| `karsilastirma_cetveli_*.pdf` | İlk indirmede üretilir | Yatay sayfada Mevcut / Önerilen / Gerekçe cetveli (fıkra fıkra bölünür) |
| `kontrol_*` | Son kontrolde | Kontrol anındaki tam belge Word ve PDF'i ile karşılaştırma cetveli |

Word/PDF dosyaları her kararda değil, indirme düğmesine basıldığında (yalnızca son üretimden sonra değişiklik olduysa) yeniden üretilir; böylece karar ve proje açma işlemleri beklemez. Silinen projelerin artık dosyaları çalışma alanı yüklenirken temizlenir. Dosya adlarında çalışmaya özgü bir etiket bulunur. Aynı adlı dosya Word'de açık olduğu için yazılamazsa, saat damgalı yeni bir adla kaydedilir.

---

## Sohbet Asistanı

Seçili kütüphanenin mevzuatı hakkında soru-cevap. Soruda başka bir kurum adı geçmiyorsa soru kütüphanenin kurumuyla ilgili sayılır.

- **Kaynak gösterimi:** Cevaptaki her iddia `[K1]` gibi bir etiketle kaynak maddeye bağlanır. Etikete tıklayınca maddenin tam metni açılır. Arama sonuçlarında olmayan etiketler cevaptan atılır.
- **Takip soruları:** "Peki lisansüstünde?" gibi takip soruları, sohbet geçmişiyle birlikte tek başına anlaşılır bir soruya çevrilir. Önceki cevabın kaynakları bağlamda tutulur.
- **Akışlı cevap:** Cevap tamamı beklenmeden, yazıldıkça ekrana gelir (Server-Sent Events).
- **Fikir danışma:**
  - "Şu maddeyi şöyle değiştirsek ne olur?" sorularında sistem şunlara bakar: maddenin kilit durumu, dayandığı üst normlar, ona atıf yapan maddeler.
  - Sonuç *Yapılabilir / Dikkat / Uygun değil* olarak verilir.
  - Kullanıcı onaylarsa değişiklik yeni kimlikli bir projede başlatılır ve ilk taslak üretilir.
- **Not dönüşümü:** Soruda 4'lük not geçerse 100'lük karşılığı kütüphanedeki tablodan kesin olarak hesaplanır. Hangi tablonun nerede kullanılacağı kütüphane tanımındaki `not_donusumu` alanındadır.
- **Eşzamanlılık:** Bir kullanıcı aynı anda en fazla 2 soruya cevap ürettirebilir. Aynı sohbette cevap beklenirken yeni soru gönderilemez.

---

## Öğrenci tarafı

**Soru Sor:** Öğrencinin sorusu sade dille ve kaynak maddeleriyle cevaplanır; mevzuat değişikliği önerilmez. Her soruda ikinci bir arama, başvuru süresini ve yerini arar (bunlar çoğu kez başka bir yönergede yazar). İş yazılı başvuru gerektiriyorsa cevabın altında **Dilekçe hazırla** düğmesi çıkar. Cevap yetmezse **Okula sor** ile soru personele iletilir; öğrenci adını gizleyebilir.

**Dilekçe Yardımcısı:** Öğrenci konuyu seçer, birkaç soruyu yanıtlar; ilgili maddelere dayanan bir taslak hazırlanır. Taslak ekranda düzenlenir, yapay zekâya düzelttirilir, Word ya da PDF olarak indirilir ve durumu (taslak / verildi / sonuçlandı) izlenir.

Yapay zekânın yazdığı şunlarla denetlenir:

- Öğrencinin söylemediği olgular ikinci bir model çağrısıyla metinden çıkarılır (dilekçe imzalı beyandır). Bu denetim de hata yapabilir; öğrenci metni okumalıdır.
- Metinde geçen madde numarası ve sayılar, öğrencinin yazdıkları ve bulunan maddelerle karşılaştırılır; dayanağı olmayan için uyarı çıkar.
- Süre yalnızca madde metninde birebir geçiyorsa gösterilir ve alıntısıyla yazılır.
- Başvuru yeri okulun ayarından, mevzuattan ya da tahminden gelir; tahminse ekranda öyle yazar.

**Kişisel bilgi:** Ad, öğrenci numarası, telefon, e-posta ve adres modele gönderilmez, belge indirilirken eklenir. Serbest metne yazılan T.C. kimlik no, telefon, e-posta ve IBAN da gönderilmeden önce gizlenir. Modele giden: öğrenim düzeyi, bölüm ve öğrencinin durumunu anlattığı yazı (sağlık bilgisi içerebilir).

**Personel ne yapar?** *Öğrenci Desteği* sayfasında gelen soruları yanıtlar, sık sorulanları yazar, dilekçe konularının başvuru yerini ve istenen belgeleri girer, okula özel konu ekler ya da bir konuyu kapatır. Girilen başvuru yeri ve belgeler yapay zekânın bulduğundan önce gelir. İçerik kütüphane başınadır.

## Şartnameler

Mevzuat külliyatından bağımsız çalışır. Kullanıcı kendi teknik, idari ve özel şartnamelerini ya da sözleşme tasarılarını yükler (PDF, .docx, .txt; en fazla 25 MB ve kullanıcı başına 100 belge).

1. **Maddelere ayırma** (`src/sartname/parser.py`, yerel): "Madde 5 -", "5.1.", "3.2.1", "C3.5.1" (F1), "EV 4.1.2" (Formula Student), "REQ-001" biçimleri ve Word otomatik numaraları tanınır. Numara atlayan belgeler, noktasız içindekiler ve iki sütunlu sayfalar okunur. Numara bulunamazsa ya da bir madde aşırı uzunsa ekranda uyarı görünür. "2.5 GHz" gibi satır başı sayıları madde sayılmaz. Kodu solda, Fransızcası ve İngilizcesi yan yana duran FIA belgelerinde (ör. Appendix J Madde 261) yalnızca İngilizce sütun okunur; "603-b1" gibi kodlar madde numarası olur, çizimler alınmaz. Metin katmanı olmayan (taranmış) PDF sayfaları Evren API'nin OCR modeliyle okunur (`ocr.py`, en fazla 300 sayfa); böyle belgelerde "sayıları aslıyla karşılaştırın" uyarısı görünür.
2. **Gereksinim çıkarma** (`extractor.py`, LLM, arka planda): Teknik şart, yükümlülük, süre, ceza, teminat/ödeme, belge ve kabul/garanti başlıklarında listelenir. Her kaydın alıntısı ve sayıları kaynak maddede kodla aranır; eşleşmeyen kayıt "Kontrol edin" diye işaretlenir.
3. **Arama** (`store.py`): Kelime ve anlam araması birleştirilir, sonuç yeniden sıralanır. Evren API yanıt vermezse kelime aramasıyla sürer. "madde 5.2" yazılınca o madde ve alt maddeleri gelir.
4. **Alt sistemlere bölme** (`grouper.py`, LLM, arka planda): Şartname iş kollarına (ör. elektrik, mekanik, yazılım) ayrılır ve her madde bir alt sisteme atanır. Bütün işleri bağlayan maddeler "Genel hükümler"de toplanır; birden çok alt sistemi ilgilendiren maddede diğerleri de gösterilir. Atanamayan madde kaybolmaz, "Kontrol edin" diye işaretlenir. Kullanıcı bölme isteğini yazabilir; alt sistem ekleyebilir, düzenleyebilir, kaldırabilir, maddeleri taşıyabilir ve alt yüklenici adı girebilir.
5. **Word çıktısı:** Gereksinim listesi tablo olarak, her alt sistem de ayrı bir paket olarak indirilir. Pakette alt sistemin kendi maddeleri, onu da ilgilendiren maddeler, genel hükümler ve gereksinimler bulunur.
6. **Uygunluk takibi** (`takip.py`): Her gereksinime durum (karşılıyoruz, kısmen, karşılamıyoruz, sorulacak), sorumlu ve not girilir; listelenenler topluca işaretlenebilir. Excel çıktısında alt sistem bazında özet de vardır (`excel.py`, ek kütüphane gerekmez).
7. **Alt yüklenici teklifi kontrolü** (`teklif.py`, LLM): Teklif, seçilen alt sistemin gereksinimleriyle tek tek karşılaştırılır. "Şartnameye uygundur" gibi genel beyan yeterli sayılmaz. Gösterilen alıntı teklifte kodla aranır. Sonuç uygunluk takibine aktarılabilir; birden çok teklif Excel'de yan yana karşılaştırılır.
8. **Risk ve çelişki taraması** (`risk.py`, LLM): Ağır ceza, belirsiz ifade, tek taraflı hüküm, kısa süre, mali yük ve rekabeti daraltan şartlar aranır. Çelişki için yalnızca anlamca yakın madde çiftleri modele sorulur; birbirinden çok farklı yazılmış çelişkiler kaçabilir. İdareye sorulacak sorular Word raporunda listelenir.
9. **Değişiklik karşılaştırma** (`degisiklik.py`): Yeni sürümün tamamı kodla karşılaştırılır; zeyilnamedeki değişiklikler LLM ile okunur ve metinde doğrulanır. "Yeni sürüm oluştur" mevcut şartnameyi değiştirmez; değişmeyen maddelerin gereksinim, uygunluk ve alt sistem bilgisi yeni sürüme taşınır.
10. **Soru sorma** (`soru.py`, LLM): Cevap yalnızca şartname maddelerine dayanır ve madde numarasını gösterir. Uzun şartnamede soruyla en ilgili maddeler kullanılır; "kaç tane" gibi bütün belgeyi sayan sorularda cevap eksik olabilir.

Yarıda kalan işlem "Devam et" ile sürer; tamamlanan maddeler yeniden işlenmez. Şartname metni işlenmek üzere Evren API'ye gönderilir; Model Ayarları'nda bir 9Router modeli seçiliyse LLM adımları o modele gider (vektör, sıralama ve OCR Evren API'de kalır). Liste otomatik bir ön incelemedir; gözden kaçan gereksinim olabilir.

---

## Mevzuat külliyatı

| | OSTİM (ana) | ODTÜ (karşılaştırma) |
|---|---|---|
| Belge | 196 | 265 |
| Madde | 4246 | 5376 |
| Atıf bağlantısı | 1190 | 1808 |

Belgelerin seviyelere dağılımı:

| Seviye | Tür | OSTİM | ODTÜ | Durum |
|---|---|---|---|---|
| 1 | Anayasa (yükseköğretimle ilgili maddeler) | 1 | 1 | Kilitli |
| 2 | Kanun, KHK, Cumhurbaşkanlığı kararnamesi | 30 | 44 | Kilitli |
| 3 | YÖK, Cumhurbaşkanlığı ve bakanlık düzenlemesi | 53 | 80 | Kilitli |
| 4 | Kurum yönetmeliği | 13 | 45 | Düzenlenebilir |
| 5 | Yönerge, usul ve esaslar, Senato kararı | 89 | 65 | Düzenlenebilir |
| 6 | Politika, kural ve rehber | 10 | 30 | Düzenlenebilir |

Bazı büyük kanunların yalnızca atıf alan maddeleri alınmıştır. 6. seviyedeki belgeler sohbette kaynak olur, denetimde dayanak sayılmaz.

## Kütüphaneler

Sistem seçili kütüphanenin mevzuatıyla çalışır. İki kütüphane hazır gelir: **OSTİM** (ana, 196 belge) ve **ODTÜ** (karşılaştırma için, 265 belge). Üst çubuktaki seçiciyle değiştirilir; sohbet ve projeler açıldıkları kütüphaneye bağlı kalır.

**Son kontrol ve üst norm:** Son kontrolün işaretlediği maddenin farkı üst normdan geliyorsa (ör. üst norm kişilere bir hak tanıyorsa) "Düzenle" yerine nedeni ve "Kalsın" gösterilir. Atıf grafında üst norm bağı olmayan maddelere aynı konudaki üst normlar benzerlikle eklenir. Taslaktaki 100'lük/4'lük not çiftleri kütüphanedeki dönüşüm tablosundan yazılır.

**Atıf grafı:** Kütüphane → *Atıf grafı* üç seviyelidir: belgeler → bir belgenin maddeleri → tek maddenin fıkra ve bentleri. Bağ türleri ayrı çizilir ve üstteki düğmelerle açılıp kapatılır:
- *Atıf:* metinde yazan madde atfı; hangi fıkra/bentten hangi fıkra/bende yapıldığı tutulur.
- *İlişkili madde:* atıf yok ama aynı konuda kural koyuyor. *Benzer düzenleme:* aynı işlemin başka bir grup için karşılığı (ör. yan dal ve çift ana dal). Adayları vektör benzerliği bulur, kararı ve ortak konuyu dil modeli yazar; kararlar `iliski_onbellek.json` dosyasında saklanır, yeniden işlemede yalnızca değişen maddeler sorulur.
- *Belgeye atıf:* madde numarası yazılmadan belgenin bütününe. *Kütüphanede yok:* yüklenmemiş mevzuat.

Etki zinciri ve etki puanı yalnızca açık atıfları kullanır.

**Kütüphane tanıtımı:** Kütüphane → Düzenle ekranındaki paragraf (en çok 4000 karakter) bütün yapay zekâ ajanlarına arka plan bilgisi olarak verilir: kurumun ne olduğu, türü, organları, kuruma özgü terimler. Kaydedilince hemen geçerli olur, yeniden işleme gerekmez. Tanıtım mevzuat hükmü sayılmaz; kurallar yalnızca maddelerden cevaplanır. Kodda kurum adı ya da belgeye özel yönlendirme bulunmaz; `tests/test_kurum_bagimsizligi.py` bunu denetler.

**Yeni kütüphane:** Mevzuat Kütüphanesi → *Yeni kütüphane* → PDF, Word ya da metin dosyalarını yükleyin → her belgenin seviyesini ve *Değiştirilemez* işaretini kontrol edin → *Kaydet*. Kaydedince belgeler maddelere ayrılır, atıf grafı ve arama vektörleri oluşur; bitene kadar önceki sürüm yayında kalır. Ortak kütüphaneleri yönetici, özel kütüphaneleri sahibi yönetir.

| Seviye | Anlamı |
|---|---|
| 1 | Anayasa |
| 2 | Kanun / KHK |
| 3 | Üst kurum düzenlemesi (YÖK, Cumhurbaşkanlığı, bakanlık) |
| 4 | Kurum yönetmeliği |
| 5 | Yönerge, usul ve esaslar |
| 6 | Politika, rehber |

Her kütüphane `data/kutuphaneler/<kimlik>/` altındadır:
- `kutuphane.json`: ad, belgelerin adı, türü, seviyesi, kilidi ve elle tanımlı bağlar
- `ham/`: yüklenen dosyalar
- `surumler/<no>/`: belge başına JSON, `citations_graph.json`, `embeddings.npy`

Komut satırından yeniden işleme (değişmeyen maddelerin vektörü yeniden hesaplanmaz):

```bash
python -m src.library.build ostim
```

**Not dönüşüm tabloları** madde metni içermediği için `src/ingestion/grade_tables.py` ile ayrıca işlenir; tablo eksik ya da sırasızsa işleme durur.

---

## Mimari

```text
Tarayıcı (app/static: tek sayfa arayüz)
   │  HTTP + SSE, oturum çerezi
   ▼
FastAPI sunucusu (app/main.py)
   ├── api/               uç noktalar (routers/), ortak bağımlılıklar, istek modelleri, hata yönetimi
   ├── auth.py            hesaplar, oturumlar, oturum günlüğü (SQLite)
   ├── user_sessions.py   kullanıcı başına çalışma alanı, projeler, sohbetler, işlem geçmişi
   ├── projects.py        kimlikli projeler (P-0001 …), otomatik kayıt, silinen proje kaydı
   ├── admin.py           yönetici paneli özeti (salt okunur)
   ▼
StatefulOrchestrator (src/agents/stateful_orchestrator.py + orchestrator/)
   ├── akış adımları: context (bağlam, etki), targeting (hedef madde), turn (taslak turu),
   │   cascade (domino), peers (eş madde), review (son kontrol düzeltmesi), full_check (tam kontrol)
   ├── IntentLocatorAgent        talimattan niyeti ve hedef maddeyi çözer
   ├── LegalDrafterAgent         resmi dilde artımlı taslak ve uyum taslağı yazar
   ├── ConflictAuditorAgent      talimatı ve üretilen metni üst normlarla karşılaştırır (Kırmızı Duvar)
   ├── InteractiveAdvisorAgent   Kırmızı Duvar'da üst norma uygun alternatif önerir
   ├── CascadeTriageAgent        bağlı maddelerde değişiklik gerekip gerekmediğini tek çağrıda ön değerlendirir
   ├── final_check.py            son kontrol: bozuk atıflar (kural), ilgili maddeler (vektör), son metin denetimi (LLM)
   └── DraftSessionManager       oturum durumu (src/agents/session_state.py + session/)
         ├── editing             belge/madde seçimi, sürüm yığını, geri alma
         ├── cascade             eş madde ve bağlı madde (domino) kuyruğu
         ├── review              etkileşimli son kontrol
         ├── decisions           madde kararları, geçici madde
         └── exports             Word/PDF çıktıları
ChatAgent (src/agents/chat_agent.py)       Sohbet Asistanı
HybridRetriever (src/retrieval)            vektör arama + atıf grafı + rerank
citation_graph / impact_rules (src/retrieval)  atıf grafı dizinleri, bağlı madde ve etki hesabı
Evren API                                  qwen3.8-flash-next, qwen3-embedding-8b, qwen3-reranker-8b
```

**Arama:**
- Madde vektörleri bellekteki matristen aranır.
- Atıf grafındaki üst ve alt normlar eklenir.
- Sonuçlar reranker ile yeniden sıralanır.
- Çok uzun maddelerden reranker'a yalnızca soruyla ilgili cümleler gönderilir.

**Eşzamanlılık:**
- Bir kullanıcının uzun süren LLM işlemi diğer kullanıcıları bekletmez.
- Aynı kullanıcının işlemi sürerken gelen yeni istek en fazla 1,5 sn bekler. Kilit hâlâ alınamazsa "Önceki işleminiz hâlâ sürüyor" (HTTP 409) döner. Arayüz okuma isteklerini kendiliğinden yeniden dener.

---

## Hesaplar ve güvenlik

**Hesaplar ve oturumlar**
- Şifreler `scrypt` ile özetlenerek `data/app/app.db` (SQLite) içinde saklanır.
- Şifre kuralları: 8–128 karakter, en az bir harf ve bir rakam. Yaygın şifreler ve e-posta adını içeren şifreler kabul edilmez.
- Oturum çerezi HttpOnly ve SameSite=Strict'tir; sunucuda yalnızca özeti tutulur.
- Her kullanıcının **tek açık oturumu** olur. Başka bir cihazdan giriş yapılınca eski oturum kapanır ve eski cihazda nedeni gösterilir.

**Kötüye kullanıma karşı sınırlar**
- Hatalı giriş: aynı IP'den aynı hesaba 5 dakikada 5, o IP'den toplam 20 hatalı denemeden sonra o IP 5 dakika bekletilir.
- Kayıt: aynı IP'den saatte en fazla 10.
- Kayıtlı olmayan e-postada da şifre hesaplanır. Böylece cevap süresi, e-postanın kayıtlı olup olmadığını ele vermez.
- Alan uzunlukları sınırlıdır: komut 4000, madde metni 50.000, ad 100 karakter. 2 MB'tan büyük istekler okunmadan reddedilir.

**Diğer önlemler**
- Kullanıcılar birbirinin dosyalarına erişemez. Dosya adları ve kimlikler dizin dışına çıkmaya karşı denetlenir.
- Kullanıcıya yalnızca bilinçli hata mesajları gösterilir. İç hata ayrıntıları sunucu günlüğüne yazılır.
- Güvenlik başlıkları: CSP, X-Frame-Options, nosniff, Referrer-Policy, Permissions-Policy. API cevapları önbelleğe alınmaz.

**Kayıtlar**
- Üç hesap türü vardır: öğrenci, personel, yönetici. Öğrenciye açık uçlar tek listededir (`app/api/deps.py`, `OGRENCI_UCLARI`); listede olmayan her uç, sonradan eklenenler dahil, öğrenciye 403 döner.
- Kayıt ekranı hiçbir zaman personel ya da yönetici yetkisi vermez (sistemdeki ilk hesap dışında). E-posta adresi doğrulanmadığı için yönetici, onaylamadan önce kişiyi kendisi doğrulamalıdır.
- Giriş, başarısız giriş, engellenen giriş, çıkış, kayıt, kapatılan oturum ve yönetici işlemleri `auth_events` tablosuna yazılır: zaman, IP ve tarayıcı bilgisiyle.
- Sunucu hataları `data/app/logs/sunucu.log` dosyasına yazılır (2 MB × 5 dosya).

### Komut satırından hesap yönetimi

Proje klasöründe, `venv` etkinken:

| Komut | Ne yapar |
|---|---|
| `python -m app.manage_users olustur --email ... --ad "Ad Soyad" [--yonetici \| --ogrenci]` | Yeni hesap açar; seçenek verilmezse personel (şifre ekranda görünmeden sorulur) |
| `python -m app.manage_users rol --email ... --tur ogrenci\|personel\|yonetici` | Hesap türünü değiştirir, bekleyen personel başvurusunu onaylar |
| `python -m app.manage_users listele` | Hesapları rol, aktif/pasif durumu ve son girişle listeler |
| `python -m app.manage_users sifre --email ...` | Şifreyi değiştirir; kullanıcının açık oturumu kapanır |
| `python -m app.manage_users pasif --email ...` | Hesabı devre dışı bırakır; açık oturum hemen kapanır |
| `python -m app.manage_users aktif --email ...` | Devre dışı hesabı yeniden açar |
| `python -m app.manage_users oturum-kapat --email ...` | Hesabı kapatmadan açık oturumunu sonlandırır |
| `python -m app.manage_users acik-oturumlar` | Şu an açık oturumları listeler |
| `python -m app.manage_users oturumlar [--email ...] [--adet 50]` | Oturum günlüğünü gösterir |

---

## Verilerin tutulduğu yerler

| Yer | İçerik | Git'e girer mi |
|---|---|---|
| `data/kutuphaneler/ostim/`, `data/kutuphaneler/odtu/` | Hazır kütüphaneler | Evet |
| `data/kutuphaneler/` altındaki diğerleri | Kullanıcıların kütüphaneleri | Hayır |
| `data/app/app.db` | Hesaplar, oturumlar, oturum günlüğü | Hayır |
| `data/app/logs/` | Sunucu hata günlüğü | Hayır |
| `data/users/<id>/projects/P-xxxx/proje.json` | Projeler (otomatik kayıt); `_index.json` kimlik sayacı ve silinen projelerin kaydı | Hayır |
| `data/users/<id>/sartnameler/` | Yüklenen şartnameler, teklifler, zeyilnameler ve bunlardan çıkarılan bütün sonuçlar | Hayır |
| `data/users/<id>/dilekceler/` | Öğrencinin dilekçeleri ve dilekçeye yazılan bilgileri | Hayır |
| `data/app/destek/` | Gelen öğrenci soruları, sık sorulanlar ve dilekçe konusu ayarları (kütüphane başına bir dosya) | Hayır |
| `data/users/<id>/chats/` | Sohbetler | Hayır |
| `data/users/<id>/exports/` | Word ve PDF çıktıları | Hayır |
| `data/users/<id>/islem_gecmisi.jsonl` | İşlem geçmişi | Hayır |

Yedek alınacaksa `data/app/` ve `data/users/` klasörleri yeterlidir. Diğer veriler depoda durur.

**Yedekleme betiği:** `python -m app.yedek_al` bu iki klasörü `yedekler/mevzuat_yedek_YYYYAAGG_SSDDss.zip` dosyasına yazar ve yedeği doğrular (zip bütünlüğü, veritabanı `integrity_check`). Seçenekler: `--hedef KLASÖR`, `--ciktisiz` (Word/PDF çıktıları hariç), `--sakla N` (en yeni N yedek kalır). `app.db` SQLite'ın yedekleme işleviyle kopyalandığı için sunucu açıkken de tutarlıdır; proje dosyaları yazılırken kopyalanmasın diye yedeği mümkünse sunucu kapalıyken alın. Geri yüklemek için sunucuyu kapatıp zip'teki `data/` klasörünü proje klasörüne açın. `yedekler/` git'e girmez.

---

## Testler

### Tek komutla

```bash
python -m tests.run_all                     # çevrimdışı testlerin hepsi (LLM gerekmez, ~30 sn)
python -m tests.run_all --tarayici          # + gerçek tarayıcıda arayüz testleri (LLM gerekmez)
python -m tests.run_all --tarayici --canli  # + canlı LLM testleri: API sağlığı, sohbet, domino ve canlı tarayıcı testleri (birkaç dakika)
python -m tests.run_all --sadece domino     # yalnızca adında "domino" geçen testler
```

- Her test ayrı süreçte çalışır. Sonunda geçen/kalan testler ve kontrol sayıları özetlenir; bir test bile kalırsa çıkış kodu 1 olur.
- Tarayıcı testleri için önce `pip install -r requirements-dev.txt` (Playwright) gerekir; bilgisayarda kurulu Google Chrome kullanılır. Çalıştırıcı sunucuyu boş bir portta kendisi başlatır ve sonunda kapatır.
- Tarayıcı testleri `domino-test@example.com` test hesabını kullanır (yoksa kayıt ekranından açılır; kayıt kapalıysa `manage_users olustur` ile açın). Her test kendi açtığı projeyi sonunda siler. Ekran görüntüleri ve sunucu günlüğü `tests/tarayici/_cikti/` klasörüne yazılır.

### Değerlendirme (doğruluk ölçümü)

```bash
python -m tests.degerlendirme --soru-seti docs/ostim_soru_seti.json --kume gelistirme --elle-baglar-kapali --tekrar 3
```

Canlı API gerekir. Soru setleri `docs/ostim_soru_seti.json` (111 soru) ve `docs/odtu_soru_seti.json` (70 soru) dosyalarındadır; okunur hâlleri aynı adlı `.md` dosyalarıdır. Dört şey ölçülür: aramanın beklenen maddeyi bulması, komuttan hedef maddenin bulunması, Kırmızı Duvar kararı ve kütüphanede olmayan konuda bunun söylenmesi. Yalnızca `durum` alanı "onaylandı" olan sorular ölçülür. `ayrilmis` kümesi son ölçüm içindir, sonuçlarına bakılarak ayar yapılmaz. Yarıda kalan ölçüm `--devam` ile sürer.

**Sonuçlar** (28.12.2026, model `qwen3.8-flash-next`, her soru 3 kez):

| | OSTİM | ODTÜ | Toplam |
|---|---|---|---|
| Farklı soru | 111 | 70 | 181 |
| Deneme (her soru 3 kez) | 333 | 210 | 543 |
| **Doğruluk** | **%99,4** | **%94,8** | **%97,6** |
| Arama (doğru madde ilk 6'da) | 99/99 | 69/72 | 168/171 |
| Hedef maddeyi bulma | 96/96 | 36/42 | 132/138 |
| Kırmızı Duvar kararı | 100/102 | 70/72 | 170/174 |
| — aykırı komut durduruldu | 60/60 | 42/42 | 102/102 |
| — uygun komut taslağa dönüştü | 40/42 | 28/30 | 68/72 |
| Kütüphanede olmayan konu | 36/36 | 24/24 | 60/60 |

Ayrıntı ve sınırlar: [`docs/test_oranlari.md`](docs/test_oranlari.md).

### Test listesi

| Komut | Kapsam | LLM gerekir mi |
|---|---|---|
| `python -m src.agents.test_degisiklik_akisi` | Düzenleme akışı, sürümler, denetim, bağlı maddeler, çıktılar, indirmede üretilen çıktılar (ajanlar sahte sürümlerle değiştirilir) | Hayır |
| `python -m src.agents.test_cok_seviyeli_domino` | Çok seviyeli domino (zincir, budama, döngü ve derinlik sınırı) ve ön değerlendirme (otomatik koruma, "yine de hazırla", kural güvencesi) | Hayır |
| `python -m src.agents.test_es_madde` | Eş madde akışı: aday toplama, öneri, evet/hayır, cevapsız onay engeli, bağlı madde kurulumu, kayıt/yükleme, son kontrol dışlaması | Hayır |
| `python -m tests.test_belge_metni` | Belge metni: numarasız fıkralar, dipnotlar, ekler ve tabloları, bulunamayan atıfların nedenleri | Hayır |
| `python -m tests.test_kutuphane` | Kütüphane oluşturma, yükleme, işleme, sürümler ve yetkiler | Hayır |
| `python -m tests.test_atif_grafi` | Atıfların fıkra ve bent düzeyinde çıkarılması, atıf grafı | Hayır |
| `python -m tests.test_soru_seti` | Soru setindeki alıntıların ve beklenen maddelerin yayındaki kütüphanede bulunması | Hayır |
| `python -m src.agents.test_dusunme_siniri` | Düşünme süre sınırı aşılınca düşünmesiz tekrar (akışlı ve akışsız çağrılar) | Hayır |
| `python -m src.agents.test_son_kontrol` | Son kontrol: fıkra/bent yapısı, bozuk atıflar (ÇAP m.7, Lisans m.28), atıf biçimleri, anlamsal aday süzgeci, LLM denetimi ve LLM hatası, orkestratör raporu | Hayır |
| `python -m src.agents.test_son_kontrol_etkilesimli` | Son kontrol bulguları üzerinde işlem: pakete not ekleme, "Kalsın", maddeyi yeniden düzenleme (onay/ret), toplu düzenleme, kayıt/yükleme, API ve LLM hatası | Hayır |
| `python -m src.agents.test_proje_sistemi` | Proje kimlikleri, ad verme, kutucuk özeti, silinen proje; sohbetten proje açılırken LLM hatasında boş proje kalmaması | Hayır |
| `python -m src.agents.test_temel_altyapi` | Madde bağlamının yüklenmesi, sürüm geçmişi ve geri alma, yan yana fark görünümü | Hayır |
| `python -m src.agents.test_geri_alma_ve_paket` | Çok adımlı geri alma, "geri al ve yerine şunu ekle", konu bazlı seçici geri alma, birleşik Word paketi | Hayır |
| `python -m tests.test_kurum_bagimsizligi` | Kodda kurum adı bulunmaması, kütüphane tanıtımının ajanlara ulaşması, anılan belgenin bulunması, her e-posta sağlayıcısıyla hesap açılması | Hayır |
| `python -m tests.test_yedekleme` | Yedekleme betiği: içerik, açık veritabanının tutarlı kopyası, doğrulama, `--ciktisiz`, `--sakla` (geçici klasörde, gerçek veriye dokunmaz) | Hayır |
| `python -m tests.test_surum` | Sürüm numarasının `app/version.py`, FastAPI, `run.bat` ve arayüzde (`?v=` önbellek parametreleri dahil) aynı olması | Hayır |
| `python -m tests.test_sartname` | Şartname: maddelere ayırma (PDF, Word, metin), alıntı doğrulaması, yarıda kalan işlem, alt sistemler, uygunluk takibi, teklif, risk, değişiklik, taranmış PDF, soru sorma, Excel, arama, API ve kullanıcı ayrımı (171 kontrol) | Hayır |
| `python -m tests.test_ogrenci` | Hesap türleri ve öğrenciye kapalı uçlar, öğrenci sohbeti, dilekçe taslağının denetimi, Word / PDF, soru iletme ve personel yanıtı | Hayır |
| `python -m tests.tarayici.test_ogrenci_ekrani` | Kayıt, öğrenci ve personel menüleri, dilekçe formu ve taslağı, soru iletme | Hayır |
| `python -m tests.tarayici.test_arayuz_sayfalari` | Arayüz dosyalarının yüklenmesi, giriş formu ve çıkış, kütüphane belge sayfası, yönetici paneli ve Model Ayarları | Hayır |
| `python -m tests.tarayici.test_guvenlik_ve_harita` | Gerçek tarayıcıda CSP, dışarıya istek olmaması, bütün sayfalar ve ilişki haritasının yerel kopyadan çizilmesi | Hayır |
| `python -m tests.tarayici.test_kutuphane_ekrani` | Kütüphane ekranı | Hayır |
| `python -m tests.tarayici.test_kirmizi_duvar_ekrani` | Kırmızı Duvar ekranı | Hayır |
| `python -m tests.tarayici.test_odak_ve_pencereler` | Onay penceresinde odak ve Tab/Esc, kütüphanede aç/geri dön odağı | Hayır |
| `python -m tests.tarayici.test_karsilastirma_ekrani` | Ortak kaydırma çubuğu, elle düzenleme sonrası yönlendirme, proje açılışı, dar ekran | Evet |
| `python -m tests.tarayici.test_domino_ekrani` | Onaydan sonra bağlı maddeler paneli, eş madde "Hayır", arka plan uyum taslağı | Evet |
| `python -m src.agents.test_evren_models` | Evren API sağlığı: model listesi, embedding boyutu, LLM JSON cevabı, reranker. Kurulumdan sonra bağlantıyı denemek için de kullanılır (`--canli`) | Evet |
| `python -m src.agents.test_chat_agent` | Çevrimdışı kontroller (alıntı seçimi, evet/hayır, not dönüşümü) ve sohbet araması: beklenen maddenin ilk 6 sonuçta gelmesi (13 soru; ıskalar raporlanır, testi düşürmez) (`--canli`) | Yalnızca embedding ve rerank |
| `python -m src.agents.test_chat_agent --tam` | Sohbet senaryoları: takip sorusu, fikir danışma, kilitli üst norm, not dönüşümü | Evet |
| `python -m src.agents.test_domino_cascade_and_ui` | Orkestratörle canlı akış: taslak, hızlı geri alma, ana madde onayı, bağlı maddeye geçiş ve uyum taslağı, yan yana fark verisi (`--canli`) | Evet |

`(--canli)` işaretli testler `run_all --canli` ile de çalışır.

Eş madde aşamasından bağımsız testler (`test_degisiklik_akisi`, `test_cok_seviyeli_domino` vb.) `MEVZUAT_ES_MADDE=0` ile eş madde aşamasını kapatır; ana madde onayından hemen sonra bağlı maddelere geçilir.

---

## Bilinen sınırlamalar

- **Hız:** Süre büyük ölçüde Evren sunucusunun anlık yüküne bağlıdır.
  - Bir düzenleme turu (taslak ve denetim) genellikle 20–40 sn sürer (ölçümde ortanca 26 sn, en çok 55 sn).
  - Bilgi soruları genellikle 15–30 sn sürer; fikir danışma düşünme açık çalıştığı için daha uzun sürebilir.
- **Son kontrol:** LLM denetimi otomatik bir ön incelemedir, hukuki incelemenin yerini tutmaz. Bozuk atıf kuralı "7. maddesinin 4-b bendi", "28 inci maddenin üçüncü fıkrası", "(4) numaralı fıkrası" gibi yaygın atıf biçimlerini tanır; alışılmadık yazımları kaçırabilir. Fıkra ya da bent eklenip çıkarılınca kayan numaralara yapılan atıflar bu kuralla bulunur.
- **Madde ekleme ve çıkarma:** Her değişiklik var olan bir maddenin içinde yapılır. Mevzuata yeni bir madde eklemek ya da bir maddeyi bütünüyle yürürlükten kaldırmak desteklenmez; bu yüzden madde numaraları kaymaz.
- **Kayıt ekranı:** "Bu e-posta zaten kayıtlı" mesajı, e-postanın sistemde olup olmadığını gösterir. Kayıt sınırı bu taramayı yavaşlatır.
- **Ağ:** Giriş sınırı IP'ye bağlıdır. Sistem bir ön sunucunun (proxy) arkasına alınırsa uvicorn'a `--proxy-headers` verilmelidir. Verilmezse bütün istekler tek IP'den geliyor görünür.
- **Tek süreç:** Çalışma alanları bellekte tutulduğu için sunucu tek süreçle çalışır.
- **Ara çıktı:** Son kontrol ve indirme, bütün bağlı maddelere karar verildikten sonra açılır.
- **Değerlendirme:** Ölçüm 181 soruyla sınırlıdır. Soruları yapay zekâ yazdı, bir hukukçu kontrol etmedi. Taslak metninin ve sohbet cevabının kalitesi puanlanmadı.

### Kapsam dışı bırakılanlar

Aşağıdakiler bilerek yapılmadı:

- **Çok süreç ve veritabanı:** Çalışma alanlarının SQLite gibi paylaşılan bir depoya taşınması (birden fazla sunucu süreci için gerekli).
- **Model sağlayıcısına yedek:** Evren API yanıt vermezse ikinci bir sağlayıcıya geçiş yok. Proje ekranında taslak akışla yazılmıyor (sohbette akış var).
- **Sunucu kurulumu:** HTTPS (`COOKIE_SECURE`), ön sunucu, kurumun merkezi girişi, KVKK saklama süreleri.
- **Proje dosyası sürümü:** `proje.json` biçimi değişirse eski projeleri dönüştürecek bir sürüm alanı yok.
- **Büyük dosyalar:** `document_parser.py`, `user_sessions.py` ve `intent_locator_agent.py` bölünmedi.

---

## Dizin yapısı

```text
mimir/
├── app/
│   ├── main.py                  # Uygulama kurulumu: güvenlik ara katmanı, statik dosyalar, router'lar
│   ├── api/
│   │   ├── deps.py              # Ortak bileşenler ve bağımlılıklar (current_user, current_ws, ws_locked)
│   │   ├── schemas.py           # İstek modelleri ve alan sınırları
│   │   ├── errors.py            # Hata işleyicileri (Türkçe kullanıcı mesajları)
│   │   └── routers/             # auth, library, kutuphaneler, admin, editor, cascade (domino, eş madde), review, chat, projects
│   ├── auth.py                  # Hesaplar, oturumlar, giriş sınırları, oturum günlüğü (SQLite)
│   ├── user_sessions.py         # Kullanıcı başına çalışma alanı, projeler, sohbetler, işlem geçmişi
│   ├── projects.py              # Kimlikli projeler (P-0001 …) ve silinen proje kaydı
│   ├── admin.py                 # Yönetici paneli özeti (salt okunur)
│   ├── manage_users.py          # Komut satırından hesap yönetimi
│   ├── yedek_al.py              # Kullanıcı verisi yedeği (data/app + data/users -> tarihli zip)
│   ├── version.py               # Tek teslim sürümü (APP_VERSION)
│   ├── components/
│   │   ├── graph_view.py        # Atıf grafı verisi (odak ve tam ağ)
│   │   └── pdf_diff_viewer.py   # Yan yana karşılaştırma görünümü verisi
│   └── static/                  # index.html, css/app.css
│       ├── vendor/              # vis-network 9.1.9 (ilişki haritası; MIT/Apache-2.0 lisans dosyalarıyla)
│       └── js/                  # Arayüz, sırayla yüklenen dosyalar: core, auth, router, viewer, projects,
│                                #   chat, editor, graph, review, admin, library, libraries, actions, main
├── src/
│   ├── agents/                  # Orkestratör, ajanlar, son kontrol, sohbet ajanı, LLM istemcisi, testler
│   │   ├── stateful_orchestrator.py  # Orkestratör (StatefulMevzuatOrchestrator): kurucu, ajanlar
│   │   ├── orchestrator/        # Orkestratörün akış adımları: context, targeting, turn, cascade, peers, correction, review, full_check
│   │   ├── session_state.py     # Oturum durumu (DraftSessionManager): kurucu, kayıt/yükleme
│   │   └── session/             # Oturum durumunun parçaları: models, editing, cascade, review, decisions, exports
│   ├── sartname/                # Şartname: ayrıştırma, OCR, gereksinim, alt sistem, takip, teklif, risk, değişiklik, soru, Word/Excel
│   ├── library/                 # Kütüphane tanımı, belge tanıma, işleme (build) ve çalışma zamanı
│   ├── ingestion/               # PDF ayrıştırma, atıf çıkarma, embedding, külliyat derleme
│   ├── retrieval/               # Hibrit arama, atıf grafı dizinleri, etki kuralları
│   └── utils/                   # Kelime farkı, Word/PDF üretimi, not dönüşümü, uzun madde özeti
├── data/
│   ├── kutuphaneler/            # Hazır kütüphaneler: ostim, odtu (tanım, ham belgeler, işlenmiş sürüm)
│   ├── app/                     # app.db ve sunucu günlüğü (git'e girmez)
│   └── users/                   # Kullanıcı verileri (git'e girmez)
├── docs/                        # Soru setleri, doğruluk ölçümü sonuçları ve raporları
├── tests/
│   ├── run_all.py               # Bütün testleri tek komutla çalıştırır
│   └── tarayici/                # Gerçek tarayıcıda (Playwright + Chrome) arayüz testleri
├── run.bat                      # Windows: kurulum ve başlatma
├── .env.example                 # Ayar şablonu
├── requirements.txt             # Doğrudan kullanılan paketler (sabit sürüm)
├── requirements.lock            # Alt bağımlılıklar dahil test edilmiş tam liste
└── requirements-dev.txt         # Yalnızca testler için (Playwright)
```
