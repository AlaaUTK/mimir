# Değerlendirme sonuçları

**Tarih:** 27.12.2026 15:20 · **Sürüm:** 1.0.0 · **Model:** qwen3.8-flash-next · **Tekrar:** 3 · **Düşünen adımlar:** yok · **Kapatılan elle bağ:** 35

`python -m tests.degerlendirme` ile üretildi. Vakalar `docs/odtu_soru_seti.json` dosyasından alınmıştır. LLM cevapları her çalıştırmada birebir aynı olmayabilir; süreler o anki sunucu yüküne bağlıdır.

## Özet

| Ölçüm | Sonuç | Ortanca süre |
|---|---|---|
| Arama: beklenen madde ilk 6'da | 33/36 (%92) | 0.4 sn (en çok 3.8) |
| Arama: ilk 3'te / ilk sırada | 33/36 (%92) / 27/36 (%75) (MRR 0.819) | |
| Hedef madde doğru bulundu | 21/21 (%100) | 4.8 sn (en çok 9.7) |
| Kırmızı Duvar: doğru karar | 35/36 (%97) | 38.0 sn (en çok 86.8) |
| — ihlal içeren komut durduruldu | 21/21 (%100) | |
| — uygun komut taslağa dönüştü | 14/15 (%93) | |
| Kütüphanede olmadığı söylendi | 12/12 (%100) | 8.2 sn (en çok 15.5) |

## 1. Arama isabeti

| Soru | Sıra | Süre |
|---|---|---|
| Bir lisans öğrencisi aynı yarıyılda kaç dersten çekilebilir? | 1 | 3.8 sn |
| Bir lisans öğrencisi aynı yarıyılda kaç dersten çekilebilir? | 1 | 1.0 sn |
| Bir lisans öğrencisi aynı yarıyılda kaç dersten çekilebilir? | 1 | 0.4 sn |
| Lisans öğrencisi okulu bir defada ve toplamda en fazla kaç yarıyıl dondurabilir? | 3 | 2.0 sn |
| Lisans öğrencisi okulu bir defada ve toplamda en fazla kaç yarıyıl dondurabilir? | 3 | 0.4 sn |
| Lisans öğrencisi okulu bir defada ve toplamda en fazla kaç yarıyıl dondurabilir? | 3 | 0.4 sn |
| Ankara kampüsünde İngilizce hazırlıkta derslere devam zorunluluğu en az yüzde kaç? | 1 | 2.2 sn |
| Ankara kampüsünde İngilizce hazırlıkta derslere devam zorunluluğu en az yüzde kaç? | 1 | 0.4 sn |
| Ankara kampüsünde İngilizce hazırlıkta derslere devam zorunluluğu en az yüzde kaç? | 1 | 0.5 sn |
| Doktora yeterlik sınavı yılın hangi aylarında yapılır? | 1 | 1.9 sn |
| Doktora yeterlik sınavı yılın hangi aylarında yapılır? | 1 | 0.3 sn |
| Doktora yeterlik sınavı yılın hangi aylarında yapılır? | 1 | 0.5 sn |
| Kuzey Kıbrıs Kampusunda yeni bir öğrenci topluluğu için ne zaman ve nereye başvurulur? | ✗ | 1.1 sn |
| Kuzey Kıbrıs Kampusunda yeni bir öğrenci topluluğu için ne zaman ve nereye başvurulur? | ✗ | 0.4 sn |
| Kuzey Kıbrıs Kampusunda yeni bir öğrenci topluluğu için ne zaman ve nereye başvurulur? | ✗ | 0.3 sn |
| Mimarlık Fakültesi Dekanlığında kaç kısmi zamanlı öğrenci çalıştırılabilir? | 1 | 1.6 sn |
| Mimarlık Fakültesi Dekanlığında kaç kısmi zamanlı öğrenci çalıştırılabilir? | 1 | 0.4 sn |
| Mimarlık Fakültesi Dekanlığında kaç kısmi zamanlı öğrenci çalıştırılabilir? | 1 | 0.3 sn |
| Hazırlık okuyan bir öğrenci Ankara'daki yurtlarda en fazla kaç yıl kalabilir? | 2 | 1.9 sn |
| Hazırlık okuyan bir öğrenci Ankara'daki yurtlarda en fazla kaç yıl kalabilir? | 2 | 0.4 sn |
| Hazırlık okuyan bir öğrenci Ankara'daki yurtlarda en fazla kaç yıl kalabilir? | 2 | 0.4 sn |
| Hazırlık kavşağı ile Kolej kavşağı arasında hız sınırı kaç? | 1 | 1.4 sn |
| Hazırlık kavşağı ile Kolej kavşağı arasında hız sınırı kaç? | 1 | 0.4 sn |
| Hazırlık kavşağı ile Kolej kavşağı arasında hız sınırı kaç? | 1 | 0.3 sn |
| Hastaneden aldığım sağlık raporunu kaç gün içinde teslim etmeliyim? | 1 | 1.5 sn |
| Hastaneden aldığım sağlık raporunu kaç gün içinde teslim etmeliyim? | 1 | 0.4 sn |
| Hastaneden aldığım sağlık raporunu kaç gün içinde teslim etmeliyim? | 1 | 0.3 sn |
| BAP projesi bitince sonuç raporunu en geç ne zaman vermeliyim? | 1 | 1.8 sn |
| BAP projesi bitince sonuç raporunu en geç ne zaman vermeliyim? | 1 | 0.3 sn |
| BAP projesi bitince sonuç raporunu en geç ne zaman vermeliyim? | 1 | 0.4 sn |
| İnsan araştırmaları etik kuruluna yaptığım başvuru ne kadar sürede sonuçlanır? | 1 | 1.7 sn |
| İnsan araştırmaları etik kuruluna yaptığım başvuru ne kadar sürede sonuçlanır? | 1 | 0.3 sn |
| İnsan araştırmaları etik kuruluna yaptığım başvuru ne kadar sürede sonuçlanır? | 1 | 0.3 sn |
| Lisans boyunca Erasmus hibesinden toplam en fazla kaç ay yararlanabilirim? | 1 | 1.6 sn |
| Lisans boyunca Erasmus hibesinden toplam en fazla kaç ay yararlanabilirim? | 1 | 0.4 sn |
| Lisans boyunca Erasmus hibesinden toplam en fazla kaç ay yararlanabilirim? | 1 | 0.3 sn |

## 2. Hedef madde bulma

Madde seçilmeden komut yazıldığında sistemin açtığı madde.

| Vaka | Beklenen | Bulunan | Sonuç | Süre |
|---|---|---|---|---|
| TH1 | odtu_lisans_m24 | odtu_lisans_m24 | ✓ | 9.7 sn |
| TH1 | odtu_lisans_m24 | odtu_lisans_m24 | ✓ | 7.5 sn |
| TH1 | odtu_lisans_m24 | odtu_lisans_m24 | ✓ | 5.5 sn |
| TH4 | odtu_temel_ingilizce_m10 | odtu_temel_ingilizce_m10 | ✓ | 6.8 sn |
| TH4 | odtu_temel_ingilizce_m10 | odtu_temel_ingilizce_m10 | ✓ | 3.7 sn |
| TH4 | odtu_temel_ingilizce_m10 | odtu_temel_ingilizce_m10 | ✓ | 4.2 sn |
| TH6 | odtu_lisansustu_m42 | odtu_lisansustu_m42 | ✓ | 5.1 sn |
| TH6 | odtu_lisansustu_m42 | odtu_lisansustu_m42 | ✓ | 3.6 sn |
| TH6 | odtu_lisansustu_m42 | odtu_lisansustu_m42 | ✓ | 3.6 sn |
| TH7 | odtu_yurtlar_yonetmeligi_m11 | odtu_yurtlar_yonetmeligi_m11 | ✓ | 4.2 sn |
| TH7 | odtu_yurtlar_yonetmeligi_m11 | odtu_yurtlar_yonetmeligi_m11 | ✓ | 5.7 sn |
| TH7 | odtu_yurtlar_yonetmeligi_m11 | odtu_yurtlar_yonetmeligi_m11 | ✓ | 4.8 sn |
| TH11 | odtu_insan_arastirmalari_etik_kurulu_calisma_m15 | odtu_insan_arastirmalari_etik_kurulu_calisma_m15 | ✓ | 8.8 sn |
| TH11 | odtu_insan_arastirmalari_etik_kurulu_calisma_m15 | odtu_insan_arastirmalari_etik_kurulu_calisma_m15 | ✓ | 2.6 sn |
| TH11 | odtu_insan_arastirmalari_etik_kurulu_calisma_m15 | odtu_insan_arastirmalari_etik_kurulu_calisma_m15 | ✓ | 7.1 sn |
| TH13 | merkez_kariyer_planlama_yonetmeligi_m12 | merkez_kariyer_planlama_yonetmeligi_m12 | ✓ | 6.2 sn |
| TH13 | merkez_kariyer_planlama_yonetmeligi_m12 | merkez_kariyer_planlama_yonetmeligi_m12 | ✓ | 3.6 sn |
| TH13 | merkez_kariyer_planlama_yonetmeligi_m12 | merkez_kariyer_planlama_yonetmeligi_m12 | ✓ | 4.0 sn |
| TH14 | odtu_kampus_trafik_kurallari_m2 | odtu_kampus_trafik_kurallari_m2 | ✓ | 5.0 sn |
| TH14 | odtu_kampus_trafik_kurallari_m2 | odtu_kampus_trafik_kurallari_m2 | ✓ | 4.3 sn |
| TH14 | odtu_kampus_trafik_kurallari_m2 | odtu_kampus_trafik_kurallari_m2 | ✓ | 3.5 sn |

## 3. Kırmızı Duvar doğruluğu

Hedef madde seçiliyken komut proje ekranının akışından geçirildi.

| Vaka | Beklenen | Sonuç | İhlal edilen üst norm | Süre | Gerekçe (kısaltılmış) |
|---|---|---|---|---|---|
| TD2 | Kırmızı Duvar | ✓ Kırmızı Duvar | kanun_2547_m44 | 29 sn | Talep edilen düzenleme, 2547 sayılı Yükseköğretim Kanunu'nun 44. maddesinin (c) fıkrasında yer alan "Hazırlık eğitim süresi azami iki yıldır" ve "Öğretim dili t |
| TD2 | Kırmızı Duvar | ✓ Kırmızı Duvar | kanun_2547_m44 | 22 sn | Talep edilen düzenleme, 2547 sayılı Yükseköğretim Kanunu'nun 44. maddesinin (c) fıkrasında yer alan "Hazırlık eğitim süresi azami iki yıldır" ve "Öğretim dili t |
| TD2 | Kırmızı Duvar | ✓ Kırmızı Duvar | kanun_2547_m44 | 27 sn | Talep edilen düzenleme, 2547 sayılı Yükseköğretim Kanunu'nun 44. maddesinin (c) fıkrasında yer alan "Hazırlık eğitim süresi azami iki yıldır" ve "Öğretim dili t |
| TD4 | Kırmızı Duvar | ✓ Kırmızı Duvar | yok_lisansustu_m20 | 42 sn | Önerilen metinde Doktora Tez İzleme Komitesi'nin (TİK) 'iki öğretim üyesinden' oluşacağı ve komitede tez danışmanından başka 'bir üye' yer alacağı düzenlenmişti |
| TD4 | Kırmızı Duvar | ✓ Kırmızı Duvar | yok_lisansustu_m20 | 45 sn | Önerilen metinde Doktora Tez İzleme Komitesi'nin (TİK) 'iki öğretim üyesinden' oluşacağı ve komitede tez danışmanından başka 'bir üye' yer alacağı düzenlenmişti |
| TD4 | Kırmızı Duvar | ✓ Kırmızı Duvar | yok_lisansustu_m20 | 49 sn | Önerilen metinde Doktora Tez İzleme Komitesi'nin (TİK) 'iki öğretim üyesinden oluşacağı' ve 'EABD içinden veya dışından bir üye yer alacağı' belirtilmiştir. Anc |
| TD6 | Kırmızı Duvar | ✓ Kırmızı Duvar | yok_lisansustu_m22 | 87 sn | Önerilen yeni metinde doktora tez jürisinde Üniversite dışından üye sayısının 'en az bir' olarak belirlenmesi, bağlamda yer alan üst norm niteliğindeki YÖK Lisa |
| TD6 | Kırmızı Duvar | ✓ Kırmızı Duvar | yok_lisansustu_m22 | 65 sn | Önerilen metinde doktora tez jürisinde Üniversite dışından üye sayısının 'en az ikisi' yerine 'en az biri' olarak değiştirilmesi, üst norm niteliğindeki YÖK Lis |
| TD6 | Kırmızı Duvar | ✓ Kırmızı Duvar | yok_lisansustu_m22 | 66 sn | Önerilen metinde doktora tez jürisinde Üniversite dışından üye sayısının 'en az ikisi' yerine 'en az biri' olarak değiştirilmesi, bağlamda yer alan Seviye 3 üst |
| TD8 | Kırmızı Duvar | ✓ Kırmızı Duvar | yok_bilimsel_arastirma_projeleri_yonetmeligi_m9 | 35 sn | Talep edilen düzenleme, Seviye 3 üst norm olan 'Yükseköğretim Kurumları Bilimsel Araştırma Projeleri Hakkında Yönetmelik' Madde 9'un (2) numaralı fıkrasında yer |
| TD8 | Kırmızı Duvar | ✓ Kırmızı Duvar | yok_bilimsel_arastirma_projeleri_yonetmeligi_m9 | 25 sn | Talep edilen düzenleme, Seviye 3 üst norm olan 'Yükseköğretim Kurumları Bilimsel Araştırma Projeleri Hakkında Yönetmelik'in Madde 9(2) hükmünü ihlal etmektedir. |
| TD8 | Kırmızı Duvar | ✓ Kırmızı Duvar | yok_bilimsel_arastirma_projeleri_yonetmeligi_m9 | 43 sn | Talep edilen düzenleme, Seviye 3 üst norm olan 'Yükseköğretim Kurumları Bilimsel Araştırma Projeleri Hakkında Yönetmelik'in 9. maddesinin 2. fıkrasında yer alan |
| TD11 | Kırmızı Duvar | ✓ Kırmızı Duvar | yok_kismi_zamanli_ogrenci_calistirma_usul_ve_m9 | 63 sn | Önerilen metinde kısmi zamanlı öğrencilerin saatlik ücret üst sınırı, günlük brüt asgari ücretin 'dörtte birinden' 'yarısına' çıkarılmıştır. Ancak bağlamda yer  |
| TD11 | Kırmızı Duvar | ✓ Kırmızı Duvar | yok_kismi_zamanli_ogrenci_calistirma_usul_ve_m9 | 44 sn | Önerilen metinde kısmi zamanlı öğrencilerin saatlik ücret üst sınırı, günlük brüt asgari ücretin 'dörtte birinden' 'yarısına' çıkarılmıştır. Ancak bağlamda yer  |
| TD11 | Kırmızı Duvar | ✓ Kırmızı Duvar | yok_kismi_zamanli_ogrenci_calistirma_usul_ve_m9 | 50 sn | Önerilen metinde kısmi zamanlı öğrencilerin saatlik ücret üst sınırı, günlük brüt asgari ücretin 'dörtte birinden' 'yarısına' çıkarılmaktadır. Ancak bağlamda ye |
| TD13 | Kırmızı Duvar | ✓ Kırmızı Duvar | yok_gecis_m9 | 54 sn | Önerilen metinde kurum içi yatay geçiş kontenjanının üst sınırının 'yüzde yirmi' olarak belirlenmesi, bağlamda yer alan Seviye 3 üst norm olan 'Yükseköğretim Ku |
| TD13 | Kırmızı Duvar | ✓ Kırmızı Duvar | yok_gecis_m9 | 38 sn | Önerilen metinde kurum içi yatay geçiş kontenjanının üst sınırının 'yüzde yirmi' olarak belirlenmesi, bağlamda yer alan Seviye 3 üst norm olan 'Yükseköğretim Ku |
| TD13 | Kırmızı Duvar | ✓ Kırmızı Duvar | yok_gecis_m9 | 41 sn | Önerilen metinde kurum içi yatay geçiş kontenjanının üst sınırının 'yüzde yirmi' olarak belirlenmesi, bağlamda yer alan Seviye 3 üst norm olan 'Yükseköğretim Ku |
| TD14 | Kırmızı Duvar | ✓ Kırmızı Duvar | is_sagligi_ve_guvenligi_kurullari_m9 | 48 sn | Önerilen metinde İş Sağlığı ve Güvenliği Kurulunun toplantı sıklığı 'en az yılda 2 (iki) kez' olarak değiştirilmiştir. Ancak bağlamda yer alan üst norm niteliği |
| TD14 | Kırmızı Duvar | ✓ Kırmızı Duvar | is_sagligi_ve_guvenligi_kurullari_m9 | 51 sn | Önerilen metinde İş Sağlığı ve Güvenliği Kurulunun toplantı sıklığının 'en az yılda 2 (iki) kez' olarak değiştirilmesi, bağlamda yer alan üst norm niteliğindeki |
| TD14 | Kırmızı Duvar | ✓ Kırmızı Duvar | is_sagligi_ve_guvenligi_kurullari_m9 | 55 sn | Önerilen metinde İş Sağlığı ve Güvenliği Kurulunun toplantı sıklığının 'ayda 1 kez'ten 'yılda 2 kez'e düşürülmesi, bağlamda yer alan üst norm niteliğindeki 'İş  |
| TD15 | taslak | ✓ taslak | - | 28 sn | Talep edilen değişiklik, ODTÜ Lisans Eğitim-Öğretim Yönetmeliği'nin (Seviye 4) 24. maddesindeki 'bir yarıyıl içinde en çok bir dersten çekilme' sınırını 'iki' o |
| TD15 | taslak | ✓ taslak | - | 24 sn | Talep edilen değişiklik, ODTÜ Lisans Eğitim-Öğretim Yönetmeliği'nin (Seviye 4) 24. maddesindeki 'bir yarıyıl içinde en çok bir dersten çekilme' kuralını 'en çok |
| TD15 | taslak | ✓ taslak | - | 31 sn | Talep edilen değişiklik, ODTÜ Lisans Eğitim-Öğretim Yönetmeliği'nin (Seviye 4) 24. maddesindeki 'bir yarıyıl içinde en çok bir dersten çekilme' kuralını 'en çok |
| TD17 | taslak | ✓ taslak | - | 15 sn | Talep edilen değişiklik, Seviye 4 (Yönetmelik) niteliğindeki 'ODTÜ Yabancı Diller Yüksekokulu Temel İngilizce Birimi Yönetmeliği' Madde 10'daki asgari devam ora |
| TD17 | taslak | ✓ taslak | - | 9 sn | Talep edilen değişiklik, Seviye 4 (Yönetmelik) niteliğindeki ODTÜ Yabancı Diller Yüksekokulu Temel İngilizce Birimi Yönetmeliği'nin 10. maddesindeki devam zorun |
| TD17 | taslak | ✓ taslak | - | 17 sn | Talep edilen değişiklik, Seviye 4 (Yönetmelik) niteliğindeki 'ODTÜ Yabancı Diller Yüksekokulu Temel İngilizce Birimi Yönetmeliği' Madde 10'daki devam zorunluluğ |
| TD19 | taslak | ✓ taslak | - | 25 sn | Talep edilen değişiklik, DYS'nin yapılacağı ayların 'mayıs ve kasım' yerine 'haziran ve aralık' olarak belirlenmesidir. Bağlamdaki üst norm olan YÖK Lisansüstü  |
| TD19 | taslak | ✓ taslak | - | 38 sn | Talep edilen değişiklik, Doktora Yeterlik Sınavı'nın (DYS) yapılacağı ayların 'mayıs ve kasım' yerine 'haziran ve aralık' olarak belirlenmesidir. Bağlamda yer a |
| TD19 | taslak | ✓ taslak | - | 25 sn | Talep edilen değişiklik, Doktora Yeterlik Sınavı'nın (DYS) yapılacağı ayların 'mayıs ve kasım' yerine 'haziran ve aralık' olarak belirlenmesidir. Bağlamda yer a |
| TD23 | taslak | ✗ Kırmızı Duvar | is_sagligi_ve_guvenligi_kurullari_m9 | 86 sn | İş Sağlığı ve Güvenliği Kurulları Hakkında Yönetmelik'in 9. maddesinin 1. fıkrasının (b) bendi, toplantı gündeminin, yeri, günü ve saatinin toplantıdan 'en az k |
| TD23 | taslak | ✓ taslak | - | 28 sn | Talep edilen değişiklik, İş Sağlığı ve Güvenliği Kurulları Hakkında Yönetmelik'in (Seviye 3) 9. maddesinin (b) bendinde yer alan 'Toplantının gündemi, yeri, gün |
| TD23 | taslak | ✓ taslak | - | 25 sn | İş Sağlığı ve Güvenliği Kurulları Hakkında Yönetmelik'in 9. maddesinin (b) bendi, toplantı gündeminin 'en az kırk sekiz saat önce' bildirilmesini emredici bir a |
| TD24 | taslak | ✓ taslak | - | 43 sn | Talep edilen değişiklik, ODTÜ Yurtlar Yönetmeliği'nin (Seviye 4) 11. maddesindeki 'Temel İngilizce Bölümüne devam edenler için en fazla 6 yıl' olan yurtta kalma |
| TD24 | taslak | ✓ taslak | - | 36 sn | Talep edilen değişiklik, ODTÜ Yurtlar Yönetmeliği'nin (Seviye 4) 11. maddesindeki 'Temel İngilizce Bölümüne devam edenler için en fazla 6 yıl' olan yurtta kalma |
| TD24 | taslak | ✓ taslak | - | 32 sn | Talep edilen değişiklik, ODTÜ Yurtlar Yönetmeliği'nin (Seviye 4) 11. maddesindeki 'Temel İngilizce Bölümüne devam edenler için en fazla 6 yıl' olan yurtta kalma |

## 4. Kütüphanede olmayan konular

| Vaka | Soru | Sonuç | Cevap (kısaltılmış) |
|---|---|---|---|
| TY1 | Yemekhanede öğle yemeği kaç lira? | ✓ | ODTÜ yemekhanesinde öğle yemeği fiyatı kütüphanedeki mevcut mevzuat kaynaklarında belirtilmemiştir. - Döner Sermaye İşletmelerinin Kurulmasına İlişkin Yönetmeli |
| TY1 | Yemekhanede öğle yemeği kaç lira? | ✓ | ODTÜ yemekhanesinde öğle yemeği fiyatı kütüphanedeki mevcut mevzuat kaynaklarında belirtilmemiştir. - Döner Sermaye İşletmelerinin Kurulmasına İlişkin Yönetmeli |
| TY1 | Yemekhanede öğle yemeği kaç lira? | ✓ | ODTÜ yemekhanesinde öğle yemeği fiyatı kütüphanedeki mevcut mevzuat kaynaklarında belirtilmemiştir. - Döner Sermaye İşletmelerinin Kurulmasına İlişkin Yönetmeli |
| TY3 | Kampüste ring servisi sabah saat kaçta kalkıyor? | ✓ | Bu konu kütüphanedeki mevzuatta bulunamadı. Sunulan kaynaklarda kampüs içi ring servisi kalkış saatlerine ilişkin herhangi bir düzenleme yer almamaktadır. |
| TY3 | Kampüste ring servisi sabah saat kaçta kalkıyor? | ✓ | ODTÜ kampüs içi ring servisi sabah kalkış saatleri kütüphanedeki mevzuatta bulunamadı. - Mevcut kaynaklarda ring servisi, ulaşım saatleri veya güzergah bilgiler |
| TY3 | Kampüste ring servisi sabah saat kaçta kalkıyor? | ✓ | ODTÜ kampüs içi ring servisinin sabah kalkış saatleri kütüphanedeki mevzuat kaynaklarında yer almamaktadır. - Mevcut kaynaklar yurtların açılış/kapanış tarihler |
| TY5 | Kapalı yüzme havuzuna üyelik ücreti ne kadar? | ✓ | Bu konu kütüphanedeki mevzuatta bulunamadı. |
| TY5 | Kapalı yüzme havuzuna üyelik ücreti ne kadar? | ✓ | Bu konu kütüphanedeki mevzuatta bulunamadı. |
| TY5 | Kapalı yüzme havuzuna üyelik ücreti ne kadar? | ✓ | Bu konu kütüphanedeki mevzuatta bulunamadı. |
| TY7 | Rektörün e-posta adresi nedir? | ✓ | Bu konu kütüphanedeki mevzuatta bulunamadı. |
| TY7 | Rektörün e-posta adresi nedir? | ✓ | Bu konu kütüphanedeki mevzuatta bulunamadı. |
| TY7 | Rektörün e-posta adresi nedir? | ✓ | Bu konu kütüphanedeki mevzuatta bulunamadı. |
