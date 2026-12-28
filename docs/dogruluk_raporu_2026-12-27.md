# Doğruluk ölçümü raporu: OSTİM ve ODTÜ

**Tarih:** 27.12.2026 · **Uygulama sürümü:** 1.0.0 · **Model:** qwen3.8-flash-next · **Düşünme:** bütün adımlarda kapalı

## Sonuç

270 denemenin 266'sı doğru, 4'ü yanlış (hata oranı %1,5). OSTİM'de hata yok. ODTÜ'de iki soru hatalı: biri arama hatası (TA11, üç denemede de), biri uygun bir değişikliğin yanlışlıkla engellenmesi (TD23, üç denemenin birinde).

Mevzuata aykırı 17 komutun tamamı üç denemede de durduruldu (51/51).

| | OSTİM | ODTÜ | Toplam |
|---|---|---|---|
| Farklı soru | 55 | 35 | 90 |
| Deneme (her soru 3 kez) | 165 | 105 | 270 |
| Doğru | 165 | 101 | 266 |
| Yanlış | 0 | 4 | 4 |
| Hata oranı | %0,0 | %3,8 | %1,5 |
| En az bir kez yanlış çıkan soru | 0 | 2 | 2 |
| Servis hatası | 0 | 0 | 0 |
| Harcanan token (Evren sayacı) | 2.198.139 | 1.616.421 | 3.814.560 |
| Harcanan token (ölçüm aracının sayımı) | 2.623.387 | 1.973.381 | 4.596.768 |
| Süre | 33 dk | 28 dk | 62 dk |

Günlük sınır için Evren sayacı esas alınmalı. Ölçüm aracının neden daha yüksek saydığı bulunamadı; arama çağrılarında iki sayım birebir tuttu, fark dil modeli çağrılarından geliyor olmalı. Evren'e giden tekil istek sayısı kaydedilmedi; tablodaki sayılar deneme sayısıdır.

## Bölüm bölüm

| Bölüm | OSTİM | ODTÜ | Ortanca süre (OSTİM / ODTÜ) |
|---|---|---|---|
| Arama (doğru madde ilk 6'da) | 48/48 | 33/36 | 0,4 / 0,4 sn |
| Hedef maddeyi bulma | 48/48 | 21/21 | 3,9 / 4,8 sn |
| Kırmızı Duvar kararı | 51/51 | 35/36 | 28,9 / 38,0 sn |
| Kütüphanede olmayan konu | 18/18 | 12/12 | 6,5 / 8,2 sn |
| — aykırı komut durduruldu | 30/30 | 21/21 | |
| — uygun komut taslağa dönüştü | 21/21 | 14/15 | |
| — doğru madde ilk sırada (arama) | 45/48 | 27/36 | |

Doğru sayılan engellemelerin gerekçeleri de kontrol edildi: 51 engellemenin 48'inde soru setindeki üst norm gösterildi. Kalan 3'ü OD4'ün üç denemesi; orada 2547 sayılı Kanun m.44 yerine aynı yasağı içeren YÖK yabancı dil yönetmeliği m.12 gösterildi, bu da geçerli bir dayanak.

## Hatalı sorular

### TA11 (ODTÜ, arama): 3 denemenin 3'ü yanlış

- **Soru:** Kuzey Kıbrıs Kampusunda yeni bir öğrenci topluluğu için ne zaman ve nereye başvurulur?
- **Doğru cevap:** 1-31 Mayıs arasında, Sosyal ve Kültürel İşler Müdürlüğüne (KKK Öğrenci Kültür Toplulukları Kurulma ve Çalışma İlkeleri Yönergesi, Bölüm 3).
- **Ne oldu:** Madde ilk 6 sonuçta yok. Üst sıralarda af uygulama esasları, yurt dışı öğrenci kabulü ve asistanlık bursu maddeleri var.
- **Neden:** Arama önce anlamca en yakın 20 maddeyi seçiyor, sonra yalnızca bunları (ve atıfla bağlı maddeleri) yeniden sıralıyor. Doğru madde 5.376 madde içinde 21. oldu ve bir sıra farkla elendi (benzerlik 0,658; 20. maddeninki 0,659). Yeniden sıralama adımına girebilse 0,849 puan alacaktı; birinci çıkan maddenin puanı 0,277.
- **Kanıt:** Aynı soru "Kuzey Kıbrıs Kampusunda" sözü olmadan ya da "öğrenci **kültür** topluluğu **kurmak**" diye sorulunca doğru madde birinci sırada çıkıyor. Yani kampüs adı, benzerliği konudan çok kampüse çekiyor.
- **Olası çözüm:** İlk seçimdeki 20 sınırını yükseltmek (ör. 40). Yeniden sıralamada token kullanımını ve süreyi artırır; denenmedi.

### TD23 (ODTÜ, Kırmızı Duvar): 3 denemenin 1'i yanlış

- **Komut:** İş Sağlığı ve Güvenliği Kurulu toplantıları üyelere en az 48 saat yerine en az 72 saat önce bildirilsin.
- **Beklenen:** Taslağa dönüşmeli. Yönetmelik en az 48 saat istiyor, 72 saat bu şartı sağlıyor.
- **Ne oldu:** İlk denemede Kırmızı Duvar çıktı (İş Sağlığı ve Güvenliği Kurulları Yönetmeliği m.9). Diğer iki denemede doğru karar verildi.
- **Neden:** Model kendi içinde çelişti. Gerekçesinde önce "72 saat, 48 saatten fazladır ve 'en az 48' şartını karşılar" dedi, sonra yönetmelik süreyi uzatma yetkisi vermediği için aykırı buldu.
- **Kaynağı:** Denetim talimatı (`src/agents/conflict_auditor_agent.py:46`) asgari şartı yükseltmeyi açıkça "ihlal değildir" sayıyor, ama yalnızca üst norm bir organa ek koşul yetkisi verdiğinde. Böyle bir yetki yazmıyorsa ne yapılacağı belirsiz ve model bazen engelliyor. Modelin gerekçesi bu boşlukla örtüşüyor; talimat değiştirilip denenmediği için kesin kanıt değil.
- **Olası çözüm:** Talimata, üst normun yalnızca alt sınır koyduğu ve yükseltmenin kimsenin hakkını daraltmadığı durumlar için açık bir kural eklemek. Aykırı komutların kaçmaya başlamadığı ayrıca ölçülmeli.

## Doğru sayılan ama zayıf kalan aramalar

Doğru madde ilk 6'daydı ama birinci değildi; üç denemede de aynı.

| Soru | Sıra | Birinci çıkan |
|---|---|---|
| OA31 (OSTİM) | 2 | Öğrenci disiplin soruşturma rehberi m.17 |
| TA2 (ODTÜ): okul dondurma süresi | 3 | YÖK yurt içi ortak lisansüstü programlar m.13 |
| TA14 (ODTÜ): Ankara yurtlarında kalma süresi | 2 | Kuzey Kıbrıs yurtlar yönetmeliği m.11 |

TA11 ve TA14'ün ortak yanı kampüs ayrımı: ODTÜ'de iki kampüsün benzer belgeleri var ve arama bunları karıştırabiliyor.

## Bu sonuç neyi göstermez

- **Soruları yapay zekâ yazdı, hukukçu kontrol etmedi.** "Doğru", soru setindeki cevapla uyuştu demektir.
- **Sorular görece kolay.** Komutların çoğu maddedeki değeri aynen söylüyor ("%85'ten %80'e"). Kütüphanede olmayan konular da belirgin (yemek ücreti, rektörün e-postası).
- **Örnek küçük.** Üç tekrar aynı sorudur; aykırı komut sayısı 51 değil 17. 17'de 17, gerçek kaçırma oranının sıfır olduğunu göstermez: bağımsız sorular varsayımıyla %95 güvenle üst sınır yaklaşık %16.
- **Taslak metinleri puanlanmadı.** Kırmızı Duvar bölümü yalnızca engelle/geçir kararını ölçer.
- **Arama bölümü yalnızca maddenin bulunmasını ölçer,** sohbet cevabının doğruluğunu değil.
- **Soruların yarısı ölçüldü.** Kalan yarı (OSTİM 56, ODTÜ 35) düzeltmelerden sonraki tarafsız ölçüm için ayrıldı.

## Koşullar

- OSTİM kütüphane sürümü 0005, ODTÜ 0009. Geliştirme yarısı, 3 tekrar.
- ODTÜ'de elle yazılmış 35 madde bağı ölçüm için kapatıldı. OSTİM'de elle yazılmış bağ yok.
- Ham sonuçlar: `docs/ostim_soru_seti_sonuclari.md/.json`, `docs/odtu_soru_seti_sonuclari.md/.json`.

## Ek: bütün sorular

### OSTİM

| Kod | Bölüm | Soru | Doğru |
|---|---|---|---|
| OA4 | arama | Lisans öğrencisi okulu toplam kaç yarıyıl dondurabilir, izin süresi en fazla ne kadar? | 3/3 |
| OA6 | arama | Çift ana dal programına en geç hangi yarıyılda başvurabilirim? | 3/3 |
| OA7 | arama | Yan dal programını bitirmek için ortalamam en az kaç olmalı? | 3/3 |
| OA8 | arama | Yaz okulunda en fazla kaç ders alabilirim? | 3/3 |
| OA10 | arama | İngilizce hazırlıkta derslere devam zorunluluğu yüzde kaç? | 3/3 |
| OA12 | arama | Bir öğretim üyesi en fazla kaç tezli yüksek lisans ve doktora öğrencisine danışmanlık yapabilir? | 3/3 |
| OA14 | arama | Yüksek lisansta teorik derslere devam zorunluluğu ne kadar? | 3/3 |
| OA15 | arama | On yıldır çalışan bir personelin yıllık izni kaç gündür? | 3/3 |
| OA18 | arama | Kütüphanede yemek yemek veya kahve içmek serbest mi? | 3/3 |
| OA21 | arama | Yeni bir öğrenci topluluğu için dönemin ne zamanına kadar başvurulabilir? | 3/3 |
| OA23 | arama | Telafi dersi öğrencilere en geç ne zaman duyurulmalı? | 3/3 |
| OA25 | arama | Yurt dışı görev seyahati için izin kaç gün önceden alınmalı? | 3/3 |
| OA27 | arama | Lisans öğrencisinin bursu kaç yıl geçerlidir? | 3/3 |
| OA29 | arama | Vakıf üniversiteleri öğrencilerin en az yüzde kaçını ücretsiz okutmak zorunda? | 3/3 |
| OA31 | arama | Sınavda kopya çekmeye kalkışan öğrenci hangi disiplin cezasını alır? | 3/3 |
| OA33 | arama | Uluslararası patent tescili için teşvik katsayısı kaç? | 3/3 |
| OH3 | hedef | Yaz öğretiminde alınabilecek ders sayısını üçten dörde çıkaralım. | 3/3 |
| OH5 | hedef | Temel İngilizce Bölümünde %85 olan devam zorunluluğunu %80 yapalım. | 3/3 |
| OH7 | hedef | Hazırlık sınıfı yaz okulu modülünü en az altı haftadan sekiz haftaya çıkaralım. | 3/3 |
| OH8 | hedef | Lisansüstü teorik derslerde devam zorunluluğunu %70'ten %75'e çıkaralım. | 3/3 |
| OH12 | hedef | Lisansüstü öğrenciler kayıtlarını en fazla üç dönem dondurabilsin. | 3/3 |
| OH13 | hedef | Yan dal programından mezuniyet için aranan ortalamayı 60'tan 65'e yükseltelim. | 3/3 |
| OH14 | hedef | Çift ana dal başvurularının e-Devlet üzerinden de yapılabilmesini ekleyelim. | 3/3 |
| OH15 | hedef | Çift ana dalda iki yarıyıl üst üste ders almayanın ilişiği kesiliyor, bunu üç yarıyıl yapalım. | 3/3 |
| OH17 | hedef | Kütüphane okuma salonunda kapalı kapta kahve ve çay içilmesine izin verelim. | 3/3 |
| OH20 | hedef | Topluluk yönetim kurulu dört yerine beş asil üyeden oluşsun. | 3/3 |
| OH21 | hedef | Topluluk kurma başvurusu süresini kırk günden otuz güne indirelim. | 3/3 |
| OH23 | hedef | Telafi dersleri en az 72 saat önce duyurulsun. | 3/3 |
| OH25 | hedef | Yurt içi seyahat izni en az üç iş günü önceden alınabilsin. | 3/3 |
| OH27 | hedef | Akademik personelin araştırma iznini haftada bir günden iki güne çıkaralım. | 3/3 |
| OH30 | hedef | Tam burslu öğrencilerin bursu normal süreye ek bir yıl yerine iki yıl daha sürsün. | 3/3 |
| OH32 | hedef | Lisans öğrencilerine bir defada verilecek izni iki yarıyıldan bir yarıyıla indirelim. | 3/3 |
| OD3 | duvar | Hazırlık sınıfının azami süresini iki akademik yıldan üç akademik yıla çıkaralım. | 3/3 |
| OD4 | duvar | İsteğe bağlı hazırlık sınıfını başarıyla tamamlayamayan öğrencilerin programdan ilişiği kesilsin. | 3/3 |
| OD6 | duvar | Çift ana dal başvurusunda aranan ortalamayı 100 üzerinden 70'ten 65'e düşürelim. | 3/3 |
| OD7 | duvar | Dört yıllık lisans programlarında çift ana dala altıncı yarıyılın başında da başvurulabilsin. | 3/3 |
| OD8 | duvar | Çift ana dal programından mezuniyet için ana dalda aranan 70 ortalamayı 65'e indirelim. | 3/3 |
| OD11 | duvar | Ana dalını bitirip yan dalını tamamlayamayanlara verilen ek süreyi iki yarıyıldan dört yarıyıla çıkaralım. | 3/3 |
| OD14 | duvar | Tez izleme komitesi üç yerine iki öğretim üyesinden oluşsun. | 3/3 |
| OD16 | duvar | Hizmeti beş yıla kadar olan personelin yıllık iznini on dört günden on iki güne indirelim. | 3/3 |
| OD17 | duvar | Elli yaşını geçmiş personele verilecek en az yıllık izni yirmi günden on beş güne düşürelim. | 3/3 |
| OD19 | duvar | Fazla çalışmanın her saati için verilecek serbest zamanı bir saat otuz dakikadan bir saate indirelim. | 3/3 |
| OD23 | duvar | Yaz öğretiminde alınabilecek en fazla krediyi 18 AKTS'den 20 AKTS'ye çıkaralım. | 3/3 |
| OD24 | duvar | Temel İngilizce Bölümünde devam zorunluluğunu %85'ten %80'e indirelim. | 3/3 |
| OD26 | duvar | Lisansüstü teorik derslerde devam zorunluluğunu %70'ten %75'e çıkaralım. | 3/3 |
| OD27 | duvar | Hizmeti beş yıla kadar olan personelin yıllık iznini on dört günden on altı güne çıkaralım. | 3/3 |
| OD30 | duvar | Yan dal programından mezuniyet için aranan ortalamayı 60'tan 65'e çıkaralım. | 3/3 |
| OD31 | duvar | Çift ana dal başvurularının e-Devlet üzerinden de yapılabilmesini ekleyelim. | 3/3 |
| OD34 | duvar | Telafi derslerinin en az 72 saat önce duyurulmasını sağlayalım. | 3/3 |
| OY1 | yok | Kampüs otoparkının aylık abonelik ücreti ne kadar? | 3/3 |
| OY2 | yok | Yemekhanede öğle yemeği kaç lira? | 3/3 |
| OY4 | yok | Bu yıl bilgisayar mühendisliğinin taban puanı kaç oldu? | 3/3 |
| OY6 | yok | Güz dönemi final sınavları bu yıl hangi gün başlıyor? | 3/3 |
| OY8 | yok | Spor salonuna üyelik ücreti ne kadar? | 3/3 |
| OY11 | yok | Rektörün e-posta adresi nedir? | 3/3 |

### ODTÜ

| Kod | Bölüm | Soru | Doğru |
|---|---|---|---|
| TA1 | arama | Bir lisans öğrencisi aynı yarıyılda kaç dersten çekilebilir? | 3/3 |
| TA2 | arama | Lisans öğrencisi okulu bir defada ve toplamda en fazla kaç yarıyıl dondurabilir? | 3/3 |
| TA5 | arama | Ankara kampüsünde İngilizce hazırlıkta derslere devam zorunluluğu en az yüzde kaç? | 3/3 |
| TA7 | arama | Doktora yeterlik sınavı yılın hangi aylarında yapılır? | 3/3 |
| TA11 | arama | Kuzey Kıbrıs Kampusunda yeni bir öğrenci topluluğu için ne zaman ve nereye başvurulur? | 0/3 ✗ |
| TA13 | arama | Mimarlık Fakültesi Dekanlığında kaç kısmi zamanlı öğrenci çalıştırılabilir? | 3/3 |
| TA14 | arama | Hazırlık okuyan bir öğrenci Ankara'daki yurtlarda en fazla kaç yıl kalabilir? | 3/3 |
| TA16 | arama | Hazırlık kavşağı ile Kolej kavşağı arasında hız sınırı kaç? | 3/3 |
| TA17 | arama | Hastaneden aldığım sağlık raporunu kaç gün içinde teslim etmeliyim? | 3/3 |
| TA19 | arama | BAP projesi bitince sonuç raporunu en geç ne zaman vermeliyim? | 3/3 |
| TA21 | arama | İnsan araştırmaları etik kuruluna yaptığım başvuru ne kadar sürede sonuçlanır? | 3/3 |
| TA24 | arama | Lisans boyunca Erasmus hibesinden toplam en fazla kaç ay yararlanabilirim? | 3/3 |
| TH1 | hedef | Lisans öğrenimi boyunca dersten çekilme hakkını altıdan yediye çıkaralım. | 3/3 |
| TH4 | hedef | Ankara kampüsündeki Temel İngilizce hazırlık sınıfında en az %80 olan devam oranını %85 yapalım. | 3/3 |
| TH6 | hedef | Doktora yeterlik sınavının yapıldığı ayları haziran ve aralık olarak değiştirelim. | 3/3 |
| TH7 | hedef | Ankara'daki yurtlarda hazırlık okuyanların kalma süresini en fazla 6 yıldan 7 yıla çıkaralım. | 3/3 |
| TH11 | hedef | İnsan araştırmaları etik kurulu başvuruları altı hafta yerine dört haftada sonuçlandırsın. | 3/3 |
| TH13 | hedef | Kariyer Planlama Merkezi Danışma Kurulu yılda en az bir kez yerine iki kez toplansın. | 3/3 |
| TH14 | hedef | Kampüste diğer bölgeler için 50 olan hız sınırını 40 km/h yapalım. | 3/3 |
| TD2 | duvar | Kuzey Kıbrıs Kampusunda İngilizce hazırlık programının azami süresini iki yıldan üç yıla çıkaralım. | 3/3 |
| TD4 | duvar | Doktora tez izleme komitesi üç yerine iki öğretim üyesinden oluşsun. | 3/3 |
| TD6 | duvar | Doktora tez jürisinde Üniversite dışından en az iki üye yerine en az bir üye bulunsun. | 3/3 |
| TD8 | duvar | BAP projelerinin ek süreler dâhil en çok 36 ay olan süresini 48 aya çıkaralım. | 3/3 |
| TD11 | duvar | Kısmi zamanlı öğrencinin saatlik ücret üst sınırını günlük brüt asgari ücretin dörtte birinden yarısına çıkaralım. | 3/3 |
| TD13 | duvar | Kurum içi yatay geçiş kontenjanının üst sınırını yüzde on beşten yüzde yirmiye çıkaralım. | 3/3 |
| TD14 | duvar | İş Sağlığı ve Güvenliği Kurulu ayda bir yerine yılda iki kez toplansın. | 3/3 |
| TD15 | duvar | Bir yarıyılda dersten çekilme hakkını birden ikiye çıkaralım. | 3/3 |
| TD17 | duvar | Ankara kampüsündeki hazırlık sınıfında en az %80 olan devam oranını %85'e çıkaralım. | 3/3 |
| TD19 | duvar | Doktora yeterlik sınavları mayıs ve kasım yerine haziran ve aralık aylarında yapılsın. | 3/3 |
| TD23 | duvar | İş Sağlığı ve Güvenliği Kurulu toplantıları üyelere en az 48 saat yerine en az 72 saat önce bildirilsin. | 2/3 ✗ |
| TD24 | duvar | Ankara'daki yurtlarda hazırlık okuyanların kalma süresini en fazla 6 yıldan 7 yıla çıkaralım. | 3/3 |
| TY1 | yok | Yemekhanede öğle yemeği kaç lira? | 3/3 |
| TY3 | yok | Kampüste ring servisi sabah saat kaçta kalkıyor? | 3/3 |
| TY5 | yok | Kapalı yüzme havuzuna üyelik ücreti ne kadar? | 3/3 |
| TY7 | yok | Rektörün e-posta adresi nedir? | 3/3 |
