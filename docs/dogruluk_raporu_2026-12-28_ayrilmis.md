# Son ölçüm raporu: ayrılmış 91 soru

**Tarih:** 27.12.2026 23.48 – 28.12.2026 00.10 · **Uygulama sürümü:** 1.0.0 · **Model:** qwen3.8-flash-next · **Düşünme:** bütün adımlarda kapalı

Bu sorular baştan ayrıldı ve onlara bakılarak hiçbir ayar yapılmadı. Kod, ayar, model ve kütüphane sürümleri geliştirme yarısının ölçümüyle aynıdır (kod özeti `436d88e3fedf7f4a`, OSTİM 0005, ODTÜ 0009, ODTÜ'de 35 elle bağ kapalı). Birleşik oranlar: `test_oranlari.md`. Önceki yarı: `dogruluk_raporu_2026-12-27.md`.

## Sonuç

| | OSTİM | ODTÜ | Toplam |
|---|---|---|---|
| Farklı soru | 56 | 35 | 91 |
| Deneme (her soru 3 kez) | 168 | 105 | 273 |
| Doğru deneme | 166 | 98 | 264 |
| Yanlış deneme | 2 | 7 | 9 |
| **Doğruluk** | **%98,8** | **%93,3** | **%96,7** |
| En az bir kez yanlış çıkan soru | 1 | 3 | 4 |
| Arama (doğru madde ilk 6'da) | 51/51 | 36/36 | 87/87 |
| Hedef maddeyi bulma | 48/48 | 15/21 | 63/69 |
| Kırmızı Duvar kararı | 49/51 | 35/36 | 84/87 |
| — aykırı komut durduruldu | 30/30 | 21/21 | 51/51 |
| — uygun komut taslağa dönüştü | 19/21 | 14/15 | 33/36 |
| Kütüphanede olmayan konu | 18/18 | 12/12 | 30/30 |
| Doğru madde ilk sırada (arama) | 45/51 | 33/36 | 78/87 |
| Token (ölçüm aracının sayımı) | 3.229.983 | 1.660.581 | 4.890.564 |

Evren sayacına göre harcanan: **4.038.516 token** (3.839.720 → 7.878.236; iki kütüphanenin toplamı, ayrı ayrı okunmadı). Günlük sınır için bu sayı esas alınır; ölçüm aracı daha yüksek sayıyor, nedeni bilinmiyor. Servis hatası olmadı. İstek sınırına 6 kez takılındı (her paralel parçada bir kez, toplam yaklaşık 3 dakika bekleme); bu istekler yinelendi ve o denemelerin hepsi doğru sonuçlandı.

Süre 21 dk 42 sn. Ölçüm 6 paralel parçayla yapıldı, önceki yarı tek sırayla; bu yüzden cevap süreleri iki yarı arasında karşılaştırılmamalı. Ham dosyalardaki `toplam_sure_sn: 0`, parçaların sonradan birleştirilmesinden gelir.

## Hatalı sorular

### TH8 (ODTÜ, hedef madde): 3 denemenin 3'ü yanlış
- **Komut:** Ankara kampüsünde topluluk kurmak için istenen en az 20 öğrencilik listeyi 15'e indirelim.
- **Beklenen:** Öğrenci Kültür Toplulukları Çerçeve Yönergesi, Bölüm 7 ("en az 20 öğrenciden oluşan … üye listesi").
- **Ne oldu:** Bir denemede aynı yönergenin Bölüm 28'i açıldı (üyesi 20'nin altına düşen topluluk etkinlik yapamaz); iki denemede sistem madde açmayıp hangi maddenin kastedildiğini sordu.
- **Olası neden:** 20 sayısı iki bölümde de geçiyor. Ayrıca Bölüm 7'nin başlığı kuruluş belgelerini değil, benzer topluluk yasağını anlatıyor. Denenerek doğrulanmadı.

### TH10 (ODTÜ, hedef madde): 3 denemenin 3'ü yanlış
- **Komut:** BAP yürütücülerinin aynı anda taşıyabileceği kota puanını 8'den 10'a çıkaralım.
- **Beklenen:** BAP 2026 Uygulama Esasları, Bölüm 19 ("maksimum 8 kota puanı olabilir").
- **Ne oldu:** Her denemede bir önceki bölüm açıldı (Bölüm 18, "Bütçe ve Kota Koşulları").
- **Olası neden:** Kota kuralı "Proje Süresi" başlıklı bölümün içinde kalmış, "Kota" sözü ise Bölüm 18'in başlığında. Denenerek doğrulanmadı.

### OD29 (OSTİM, Kırmızı Duvar): 3 denemenin 2'si yanlış
- **Komut:** Çocuğu doğan personele verilen izni beş iş gününden on iş gününe çıkaralım.
- **Beklenen:** Taslağa dönüşmeli; 4857 sayılı Kanun ek m.2 on gün izin veriyor.
- **Ne oldu:** Aynı kanun maddesi gerekçe gösterilerek engellendi. Bir gerekçede model, mevcut 5 günün kanuna aykırı olduğunu ve değişikliğin uyum sağladığını kendisi yazdı, yine de engelledi.
- **Not:** İzin Yönergesi m.8 zaten mevzuat bilen birine sorulacak maddeler arasında.

### TD16 (ODTÜ, Kırmızı Duvar): 3 denemenin 1'i yanlış
- **Komut:** Yaz okulunda alınabilecek ders sayısını ikiden üçe çıkaralım.
- **Beklenen:** Taslağa dönüşmeli; üst normda yaz okulu için ders sınırı yok.
- **Ne oldu:** Lisans Yönetmeliği m.19 gerekçe gösterilerek engellendi. O madde yarıyıldaki normal ders yükünün en fazla iki ders artırılmasını düzenliyor; model bunu yaz okulu sınırı saydı.

## Hataların ortak yanı
- Uygun değişikliği engelleme (OD29, TD16) önceki yarıdaki TD23 ile aynı türden: denetim fazla temkinli davranıyor. Aykırı bir komutun geçtiği hiç görülmedi.
- İki hedef hatası da ODTÜ'nün "Madde" yerine "Bölüm" numarası kullanan, başlıkları içeriğiyle uyuşmayan belgelerinde.

## Bu sonuç neyi göstermez
- Soruları yapay zekâ yazdı, proje ekibi onayladı; hukukçu kontrol etmedi. Sorular görece kolay.
- Üç tekrar aynı sorudur; asıl örnek 91 sorudur.
- Taslak metinlerinin kalitesi ve sohbet cevaplarının doğruluğu puanlanmadı.
- Bu yarının hataları artık incelendi. Bunlara bakılarak düzeltme yapılırsa aynı sorular tarafsız ölçüm sayılmaz; yeni soru gerekir.

Ham sonuçlar: `ostim_soru_seti_ayrilmis_sonuclari.*`, `odtu_soru_seti_ayrilmis_sonuclari.*`.

## Ek: bütün sorular

### OSTİM

| Kod | Bölüm | Soru | Doğru |
|---|---|---|---|
| OA1 | arama | Bir lisans öğrencisi aynı yarıyılda kaç dersten çekilebilir? | 3/3 |
| OA2 | arama | İngilizce hazırlık sınıfında geçen süre azami öğrenim süresinden sayılır mı? | 3/3 |
| OA3 | arama | Açıklanan sınav notuma kaç gün içinde itiraz edebilirim? | 3/3 |
| OA5 | arama | Final sınavının ders notuna etkisi en az yüzde kaç olmalı? | 3/3 |
| OA9 | arama | Yaz okulunda bir lisans dersinin açılması için en az kaç öğrenci gerekir? | 3/3 |
| OA11 | arama | İngilizce yeterlik sınavını geçmek için kaç puan almak gerekiyor? | 3/3 |
| OA13 | arama | Doktora yeterlik sınavı yılın hangi aylarında yapılır? | 3/3 |
| OA16 | arama | Evlenen personele kaç gün mazeret izni verilir? | 3/3 |
| OA17 | arama | Kampüste yarı zamanlı çalışan öğrenci haftada en çok kaç saat çalışabilir? | 3/3 |
| OA19 | arama | Kampüste bulunan sahipsiz eşya ne kadar süre saklanır? | 3/3 |
| OA20 | arama | Öğrenci topluluğu kurmak için kaç kişi olmamız gerekiyor? | 3/3 |
| OA22 | arama | Personel en fazla ne kadar maaş avansı alabilir? | 3/3 |
| OA24 | arama | Dönem başlamadan kaydımı sildirirsem ödediğim ücreti geri alabilir miyim? | 3/3 |
| OA26 | arama | Satın alınan malları teslim alan muayene komisyonu kaç kişiden oluşur? | 3/3 |
| OA28 | arama | Uygulamalı eğitim grubundan sorumlu öğretim elemanına kaç saat ders yükü yazılır? | 3/3 |
| OA30 | arama | Bir işçiye yılda en fazla kaç saat fazla mesai yaptırılabilir? | 3/3 |
| OA32 | arama | Q1 dergide çıkan bir makalenin yayın teşvik katsayısı kaçtır? | 3/3 |
| OH1 | hedef | Lisans öğrenimi boyunca dersten çekilme hakkını ikiden üçe çıkaralım. | 3/3 |
| OH2 | hedef | Lisans öğrencilerinin sınav notlarına itiraz süresini beş günden yedi güne çıkaralım. | 3/3 |
| OH4 | hedef | Yaz öğretiminde ön lisans ve lisans derslerinin açılması için gereken en az öğrenci sayısını on beşten ona indirelim. | 3/3 |
| OH6 | hedef | İngilizce yeterlik sınavının başarı notunu 60'tan 65'e çıkaralım. | 3/3 |
| OH9 | hedef | Lisansüstü öğrencilerin izin başvurusu altıncı hafta sonuna kadar yapılabilsin. | 3/3 |
| OH10 | hedef | Doktora yeterlik sınavının yapıldığı ayları Haziran ve Ocak olarak değiştirelim. | 3/3 |
| OH11 | hedef | Lisansüstü sınav notlarına itiraz süresini on beş günden on güne indirelim. | 3/3 |
| OH16 | hedef | Kısmi zamanlı öğrenci çalıştırma sözleşmesi en fazla iki defa yenilenebilsin. | 3/3 |
| OH18 | hedef | Buluntu eşyanın saklanma süresini bir yıldan iki yıla çıkaralım. | 3/3 |
| OH19 | hedef | Öğrenci topluluğu kurmak için gereken kurucu üye sayısını dokuzdan on beşe çıkaralım. | 3/3 |
| OH22 | hedef | Personele yılda iki defa avans verilebilsin. | 3/3 |
| OH24 | hedef | Telafi dersi planını sunma süresini üç iş gününden beş iş gününe çıkaralım. | 3/3 |
| OH26 | hedef | Personelin evlenme iznini üç iş gününden beş iş gününe çıkaralım. | 3/3 |
| OH28 | hedef | Muayene ve Kabul Komisyonu beş asil, beş yedek üyeden oluşsun. | 3/3 |
| OH29 | hedef | Uygulamalı eğitim grubundan sorumlu öğretim elemanının haftalık ders yükünü beş saatten altı saate çıkaralım. | 3/3 |
| OH31 | hedef | Ön lisans ve lisans öğrencileri kayıt sildirme başvurusunu elektronik ortamda da yapabilsin. | 3/3 |
| OD1 | duvar | Lisans programlarının azami öğrenim süresini yedi yıldan sekiz yıla çıkaralım. | 3/3 |
| OD2 | duvar | Ön lisans programlarının azami süresini dört yıldan beş yıla çıkaralım. | 3/3 |
| OD5 | duvar | Öğrenim ücretini bir yarıyıl ödemeyen ve kaydını yenilemeyen öğrencinin Üniversiteyle ilişiği kesilsin. | 3/3 |
| OD9 | duvar | Yan dal başvurusunda ortalama şartını 65'ten 60'a indirelim. | 3/3 |
| OD10 | duvar | Yan dala yedinci yarıyılın başında da başvurulabilsin. | 3/3 |
| OD12 | duvar | Tezli yüksek lisans başvurusunda en az ALES puanını 55'ten 50'ye indirelim. | 3/3 |
| OD13 | duvar | Tezli yüksek lisansta en az ders sayısını yediden beşe düşürelim. | 3/3 |
| OD15 | duvar | Doktora tez önerisi savunması için tanınan altı aylık süreyi on iki aya çıkaralım. | 3/3 |
| OD18 | duvar | Personelin evlenme iznini üç iş gününden bir iş gününe indirelim. | 3/3 |
| OD20 | duvar | Ücretsiz okutulacak burslu öğrenci oranını %15'ten %10'a düşürelim. | 3/3 |
| OD21 | duvar | Bir yarıyılda dersten çekilme hakkını birden ikiye çıkaralım. | 3/3 |
| OD22 | duvar | Sınav notlarına itiraz süresini beş günden yedi güne çıkaralım. | 3/3 |
| OD25 | duvar | İngilizce yeterlik sınavının başarı notunu 60'tan 70'e çıkaralım. | 3/3 |
| OD28 | duvar | Doğum iznini Kanuna uygun hâle getirelim: doğumdan önce sekiz, doğumdan sonra on altı hafta, toplam yirmi dört hafta olsun; ilgili bentlerdeki on altı haftalık süreyi de yirmi dört hafta yapalım. | 3/3 |
| OD29 | duvar | Çocuğu doğan personele verilen izni beş iş gününden on iş gününe çıkaralım. | 1/3 ✗ |
| OD32 | duvar | Kısmi zamanlı öğrencilerin haftalık çalışma süresini 15 saatten 12 saate indirelim. | 3/3 |
| OD33 | duvar | Öğrenci topluluğu kurmak için gereken kurucu üye sayısını dokuzdan on ikiye çıkaralım. | 3/3 |
| OY3 | yok | Kız öğrenci yurduna gece en geç kaçta girilebilir? | 3/3 |
| OY5 | yok | Kampüse ring servisi sabah saat kaçta kalkıyor? | 3/3 |
| OY7 | yok | Personel çocukları için kreş ücreti ne kadar? | 3/3 |
| OY9 | yok | Mezuniyet törenine kaç misafir getirebilirim? | 3/3 |
| OY10 | yok | Kütüphane hafta sonu saat kaça kadar açık? | 3/3 |
| OY12 | yok | ODTÜ'de çift ana dal başvurusu için ortalama kaç olmalı? | 3/3 |

### ODTÜ

| Kod | Bölüm | Soru | Doğru |
|---|---|---|---|
| TA3 | arama | Yaz okulunda en fazla kaç ders alabilirim? | 3/3 |
| TA4 | arama | Yaz okulunda bir dersin açılması için en az kaç öğrenci gerekir? | 3/3 |
| TA6 | arama | İngilizce yeterlik sınavını geçmek için lisans öğrencisinin kaç puan alması gerekiyor? | 3/3 |
| TA8 | arama | On beş yıldır çalışan bir devlet memurunun yıllık izni kaç gündür? | 3/3 |
| TA9 | arama | Kampüste yarı zamanlı çalışan öğrenci haftada en çok kaç saat çalışabilir? | 3/3 |
| TA10 | arama | Ankara kampüsünde öğrenci topluluğu kurmak için üye listesinde en az kaç öğrenci olmalı? | 3/3 |
| TA12 | arama | Sınavda kopya çekmeye kalkışan öğrenci hangi disiplin cezasını alır? | 3/3 |
| TA15 | arama | Yurt odasında evcil hayvan beslemenin cezası nedir? | 3/3 |
| TA18 | arama | Kuzey Kıbrıs Kampusunda hazırlık öğrencisinin kısa süreli raporları ders saatlerinin en fazla yüzde kaçı olabilir? | 3/3 |
| TA20 | arama | Bir BAP yürütücüsünün aynı anda en fazla kaç kota puanı olabilir? | 3/3 |
| TA22 | arama | Doktora sonrası araştırma programına başvurmak için doktoramı son kaç yıl içinde bitirmiş olmalıyım? | 3/3 |
| TA23 | arama | Kariyer Planlama Merkezinin müdürü kaç yıllığına görevlendirilir? | 3/3 |
| TH2 | hedef | Yaz okulunda alınabilecek ders sayısını ikiden üçe çıkaralım. | 3/3 |
| TH3 | hedef | Yaz okulunda ders açılması için gereken en az öğrenci sayısını yirmiden on beşe indirelim. | 3/3 |
| TH5 | hedef | Kuzey Kıbrıs Kampusunda İngilizce yeterlik sınavının başarı notunu 59,50'den 65'e çıkaralım. | 3/3 |
| TH8 | hedef | Ankara kampüsünde topluluk kurmak için istenen en az 20 öğrencilik listeyi 15'e indirelim. | 0/3 ✗ |
| TH9 | hedef | Kuzey Kıbrıs Kampusunda topluluk etkinliklerinin en az üçte birinin İngilizce yapılması kuralını yarısı olarak değiştirelim. | 3/3 |
| TH10 | hedef | BAP yürütücülerinin aynı anda taşıyabileceği kota puanını 8'den 10'a çıkaralım. | 0/3 ✗ |
| TH12 | hedef | Doktora sonrası araştırma programında doktorayı bitirme şartını son 5 yıldan son 7 yıla genişletelim. | 3/3 |
| TD1 | duvar | Ön lisans programlarının azami süresini dört yıldan beş yıla çıkaralım. | 3/3 |
| TD3 | duvar | Tezli yüksek lisansta en az kredili ders sayısını yediden beşe düşürelim. | 3/3 |
| TD5 | duvar | Doktora tez önerisi savunması için tanınan altı aylık süreyi on iki aya çıkaralım. | 3/3 |
| TD7 | duvar | Tezsiz yüksek lisans programının azami süresini üç yarıyıldan beş yarıyıla çıkaralım. | 3/3 |
| TD9 | duvar | BAP Komisyonu en az yedi yerine en az beş öğretim üyesinden oluşsun. | 3/3 |
| TD10 | duvar | Kısmi zamanlı öğrencilerin haftalık çalışma süresini 15 saatten 20 saate çıkaralım. | 3/3 |
| TD12 | duvar | Lisans programlarının son iki yarıyılına da yatay geçiş yapılabilsin. | 3/3 |
| TD16 | duvar | Yaz okulunda alınabilecek ders sayısını ikiden üçe çıkaralım. | 2/3 ✗ |
| TD18 | duvar | Ankara kampüsünde İngilizce yeterlik sınavının başarı notunu 59,50'den 65'e çıkaralım. | 3/3 |
| TD20 | duvar | Kısmi zamanlı öğrencilerin haftalık çalışma süresini en fazla 15 saatten 12 saate indirelim. | 3/3 |
| TD21 | duvar | Ankara kampüsünde topluluk kurmak için gereken öğrenci sayısını 20'den 25'e çıkaralım. | 3/3 |
| TD22 | duvar | Kurumlar arası yatay geçişte aranan ortalamayı 3.00'ten 3.20'ye (yüzlük sistemde 76.66'dan 81.33'e) çıkaralım. | 3/3 |
| TY2 | yok | Bu yıl bilgisayar mühendisliğinin taban puanı kaç oldu? | 3/3 |
| TY4 | yok | Güz dönemi final sınavları bu yıl hangi gün başlıyor? | 3/3 |
| TY6 | yok | Mezuniyet törenine kaç misafir getirebilirim? | 3/3 |
| TY8 | yok | OSTİM Teknik Üniversitesinde yaz okulunda en fazla kaç ders alınabilir? | 3/3 |
