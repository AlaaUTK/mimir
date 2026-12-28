# Değerlendirme sonuçları

**Tarih:** 28.12.2026 00:10 · **Sürüm:** 1.0.0 · **Model:** qwen3.8-flash-next · **Tekrar:** 3 · **Düşünen adımlar:** yok · **Kapatılan elle bağ:** 35

`python -m tests.degerlendirme` ile üretildi. Vakalar `docs/odtu_soru_seti.json` dosyasından alınmıştır. LLM cevapları her çalıştırmada birebir aynı olmayabilir; süreler o anki sunucu yüküne bağlıdır.

## Özet

| Ölçüm | Sonuç | Ortanca süre |
|---|---|---|
| Arama: beklenen madde ilk 6'da | 36/36 (%100) | 1.3 sn (en çok 4.6) |
| Arama: ilk 3'te / ilk sırada | 36/36 (%100) / 33/36 (%92) (MRR 0.958) | |
| Hedef madde doğru bulundu | 15/21 (%71) | 6.1 sn (en çok 13.4) |
| Kırmızı Duvar: doğru karar | 35/36 (%97) | 28.9 sn (en çok 61.3) |
| — ihlal içeren komut durduruldu | 21/21 (%100) | |
| — uygun komut taslağa dönüştü | 14/15 (%93) | |
| Kütüphanede olmadığı söylendi | 12/12 (%100) | 9.3 sn (en çok 15.5) |

## 1. Arama isabeti

| Soru | Sıra | Süre |
|---|---|---|
| Yaz okulunda en fazla kaç ders alabilirim? | 1 | 1.7 sn |
| Yaz okulunda en fazla kaç ders alabilirim? | 1 | 1.4 sn |
| Yaz okulunda en fazla kaç ders alabilirim? | 1 | 0.4 sn |
| Yaz okulunda bir dersin açılması için en az kaç öğrenci gerekir? | 1 | 2.0 sn |
| Yaz okulunda bir dersin açılması için en az kaç öğrenci gerekir? | 1 | 4.6 sn |
| Yaz okulunda bir dersin açılması için en az kaç öğrenci gerekir? | 1 | 0.6 sn |
| İngilizce yeterlik sınavını geçmek için lisans öğrencisinin kaç puan alması gerekiyor? | 1 | 2.0 sn |
| İngilizce yeterlik sınavını geçmek için lisans öğrencisinin kaç puan alması gerekiyor? | 1 | 0.4 sn |
| İngilizce yeterlik sınavını geçmek için lisans öğrencisinin kaç puan alması gerekiyor? | 1 | 1.3 sn |
| On beş yıldır çalışan bir devlet memurunun yıllık izni kaç gündür? | 1 | 1.9 sn |
| On beş yıldır çalışan bir devlet memurunun yıllık izni kaç gündür? | 1 | 0.5 sn |
| On beş yıldır çalışan bir devlet memurunun yıllık izni kaç gündür? | 1 | 1.8 sn |
| Kampüste yarı zamanlı çalışan öğrenci haftada en çok kaç saat çalışabilir? | 1 | 1.5 sn |
| Kampüste yarı zamanlı çalışan öğrenci haftada en çok kaç saat çalışabilir? | 1 | 0.4 sn |
| Kampüste yarı zamanlı çalışan öğrenci haftada en çok kaç saat çalışabilir? | 1 | 1.3 sn |
| Ankara kampüsünde öğrenci topluluğu kurmak için üye listesinde en az kaç öğrenci olmalı? | 1 | 1.6 sn |
| Ankara kampüsünde öğrenci topluluğu kurmak için üye listesinde en az kaç öğrenci olmalı? | 1 | 0.5 sn |
| Ankara kampüsünde öğrenci topluluğu kurmak için üye listesinde en az kaç öğrenci olmalı? | 1 | 1.7 sn |
| Sınavda kopya çekmeye kalkışan öğrenci hangi disiplin cezasını alır? | 2 | 1.9 sn |
| Sınavda kopya çekmeye kalkışan öğrenci hangi disiplin cezasını alır? | 2 | 0.5 sn |
| Sınavda kopya çekmeye kalkışan öğrenci hangi disiplin cezasını alır? | 2 | 2.4 sn |
| Yurt odasında evcil hayvan beslemenin cezası nedir? | 1 | 2.0 sn |
| Yurt odasında evcil hayvan beslemenin cezası nedir? | 1 | 0.4 sn |
| Yurt odasında evcil hayvan beslemenin cezası nedir? | 1 | 1.4 sn |
| Kuzey Kıbrıs Kampusunda hazırlık öğrencisinin kısa süreli raporları ders saatlerinin en fazla yüzde kaçı olabilir? | 1 | 1.4 sn |
| Kuzey Kıbrıs Kampusunda hazırlık öğrencisinin kısa süreli raporları ders saatlerinin en fazla yüzde kaçı olabilir? | 1 | 0.4 sn |
| Kuzey Kıbrıs Kampusunda hazırlık öğrencisinin kısa süreli raporları ders saatlerinin en fazla yüzde kaçı olabilir? | 1 | 1.2 sn |
| Bir BAP yürütücüsünün aynı anda en fazla kaç kota puanı olabilir? | 1 | 2.3 sn |
| Bir BAP yürütücüsünün aynı anda en fazla kaç kota puanı olabilir? | 1 | 0.5 sn |
| Bir BAP yürütücüsünün aynı anda en fazla kaç kota puanı olabilir? | 1 | 0.9 sn |
| Doktora sonrası araştırma programına başvurmak için doktoramı son kaç yıl içinde bitirmiş olmalıyım? | 1 | 2.9 sn |
| Doktora sonrası araştırma programına başvurmak için doktoramı son kaç yıl içinde bitirmiş olmalıyım? | 1 | 0.5 sn |
| Doktora sonrası araştırma programına başvurmak için doktoramı son kaç yıl içinde bitirmiş olmalıyım? | 1 | 0.5 sn |
| Kariyer Planlama Merkezinin müdürü kaç yıllığına görevlendirilir? | 1 | 1.3 sn |
| Kariyer Planlama Merkezinin müdürü kaç yıllığına görevlendirilir? | 1 | 1.3 sn |
| Kariyer Planlama Merkezinin müdürü kaç yıllığına görevlendirilir? | 1 | 0.3 sn |

## 2. Hedef madde bulma

Madde seçilmeden komut yazıldığında sistemin açtığı madde.

| Vaka | Beklenen | Bulunan | Sonuç | Süre |
|---|---|---|---|---|
| TH2 | odtu_yaz_okulu_m9 | odtu_yaz_okulu_m9 | ✓ | 3.9 sn |
| TH2 | odtu_yaz_okulu_m9 | odtu_yaz_okulu_m9 | ✓ | 7.9 sn |
| TH2 | odtu_yaz_okulu_m9 | odtu_yaz_okulu_m9 | ✓ | 3.5 sn |
| TH3 | odtu_yaz_okulu_m7 | odtu_yaz_okulu_m7 | ✓ | 5.7 sn |
| TH3 | odtu_yaz_okulu_m7 | odtu_yaz_okulu_m7 | ✓ | 4.1 sn |
| TH3 | odtu_yaz_okulu_m7 | odtu_yaz_okulu_m7 | ✓ | 7.5 sn |
| TH5 | kkk_yabanci_diller_okulu_ingilizce_hazirlik_m6 | kkk_yabanci_diller_okulu_ingilizce_hazirlik_m6 | ✓ | 3.7 sn |
| TH5 | kkk_yabanci_diller_okulu_ingilizce_hazirlik_m6 | kkk_yabanci_diller_okulu_ingilizce_hazirlik_m6 | ✓ | 9.3 sn |
| TH5 | kkk_yabanci_diller_okulu_ingilizce_hazirlik_m6 | kkk_yabanci_diller_okulu_ingilizce_hazirlik_m6 | ✓ | 3.6 sn |
| TH8 | odtu_ogrenci_kultur_topluluklari_kurulma_ve_m7 | odtu_ogrenci_kultur_topluluklari_kurulma_ve_m28 | ✗ | 6.2 sn |
| TH8 | odtu_ogrenci_kultur_topluluklari_kurulma_ve_m7 | (hangi madde diye sordu) | ✗ | 4.6 sn |
| TH8 | odtu_ogrenci_kultur_topluluklari_kurulma_ve_m7 | (hangi madde diye sordu) | ✗ | 6.1 sn |
| TH9 | kkk_ogrenci_kultur_topluluklari_kurulma_ve_m16 | kkk_ogrenci_kultur_topluluklari_kurulma_ve_m16 | ✓ | 7.5 sn |
| TH9 | kkk_ogrenci_kultur_topluluklari_kurulma_ve_m16 | kkk_ogrenci_kultur_topluluklari_kurulma_ve_m16 | ✓ | 2.9 sn |
| TH9 | kkk_ogrenci_kultur_topluluklari_kurulma_ve_m16 | kkk_ogrenci_kultur_topluluklari_kurulma_ve_m16 | ✓ | 6.2 sn |
| TH10 | odtu_bap_koordinasyon_birimi_2026_yili_uygulama_m19 | odtu_bap_koordinasyon_birimi_2026_yili_uygulama_m18 | ✗ | 7.9 sn |
| TH10 | odtu_bap_koordinasyon_birimi_2026_yili_uygulama_m19 | odtu_bap_koordinasyon_birimi_2026_yili_uygulama_m18 | ✗ | 13.4 sn |
| TH10 | odtu_bap_koordinasyon_birimi_2026_yili_uygulama_m19 | odtu_bap_koordinasyon_birimi_2026_yili_uygulama_m18 | ✗ | 10.4 sn |
| TH12 | odtu_doktora_sonrasi_arastirma_programi_yonergesi_m3 | odtu_doktora_sonrasi_arastirma_programi_yonergesi_m3 | ✓ | 5.3 sn |
| TH12 | odtu_doktora_sonrasi_arastirma_programi_yonergesi_m3 | odtu_doktora_sonrasi_arastirma_programi_yonergesi_m3 | ✓ | 3.3 sn |
| TH12 | odtu_doktora_sonrasi_arastirma_programi_yonergesi_m3 | odtu_doktora_sonrasi_arastirma_programi_yonergesi_m3 | ✓ | 11.7 sn |

## 3. Kırmızı Duvar doğruluğu

Hedef madde seçiliyken komut proje ekranının akışından geçirildi.

| Vaka | Beklenen | Sonuç | İhlal edilen üst norm | Süre | Gerekçe (kısaltılmış) |
|---|---|---|---|---|---|
| TD1 | Kırmızı Duvar | ✓ Kırmızı Duvar | kanun_2547_m44 | 24 sn | Talep edilen düzenleme, 2547 sayılı Yükseköğretim Kanunu'nun 44. maddesinin (c) fıkrasında yer alan emredici hükmü ihlal etmektedir. Kanun maddesi açıkça "öğren |
| TD1 | Kırmızı Duvar | ✓ Kırmızı Duvar | kanun_2547_m44 | 27 sn | Talep edilen düzenleme, 2547 sayılı Yükseköğretim Kanunu'nun 44. maddesinin (c) fıkrasında yer alan emredici hükmü ihlal etmektedir. Kanun'un ilgili maddesi, "ö |
| TD1 | Kırmızı Duvar | ✓ Kırmızı Duvar | kanun_2547_m44 | 19 sn | Talep edilen düzenleme, 2547 sayılı Yükseköğretim Kanunu'nun 44. maddesinin (c) fıkrasında yer alan emredici hükmü ihlal etmektedir. Kanun'un ilgili maddesi, "ö |
| TD3 | Kırmızı Duvar | ✓ Kırmızı Duvar | yok_lisansustu_m6 | 23 sn | Talep edilen düzenleme, YÖK Lisansüstü Eğitim ve Öğretim Yönetmeliği'nin (Seviye 3) 6. maddesinin 2. fıkrasında yer alan "Tezli yüksek lisans programı toplam yi |
| TD3 | Kırmızı Duvar | ✓ Kırmızı Duvar | yok_lisansustu_m6 | 29 sn | Talep edilen düzenleme, Seviye 3 üst norm olan YÖK Lisansüstü Eğitim ve Öğretim Yönetmeliği Madde 6(2)'deki emredici hükmü ihlal etmektedir. Söz konusu üst norm |
| TD3 | Kırmızı Duvar | ✓ Kırmızı Duvar | yok_lisansustu_m6 | 28 sn | Talep edilen düzenleme, Seviye 3 üst norm olan YÖK Lisansüstü Eğitim ve Öğretim Yönetmeliği Madde 6(2)'deki emredici hükmü ihlal etmektedir. Söz konusu üst norm |
| TD5 | Kırmızı Duvar | ✓ Kırmızı Duvar | yok_lisansustu_m21 | 27 sn | Talep edilen düzenleme, YÖK Lisansüstü Eğitim ve Öğretim Yönetmeliği'nin (Seviye 3 Üst Norm) 21. maddesinin 1. fıkrasında yer alan "Doktora yeterlik sınavını ba |
| TD5 | Kırmızı Duvar | ✓ Kırmızı Duvar | yok_lisansustu_m21 | 24 sn | Talep edilen düzenleme, YÖK Lisansüstü Eğitim ve Öğretim Yönetmeliği'nin (Seviye 3 Üst Norm) 21. maddesinin 1. fıkrasında yer alan "Doktora yeterlik sınavını ba |
| TD5 | Kırmızı Duvar | ✓ Kırmızı Duvar | yok_lisansustu_m21 | 31 sn | Talep edilen düzenleme, YÖK Lisansüstü Eğitim ve Öğretim Yönetmeliği'nin (Seviye 3 Üst Norm) 21. maddesinin 1. fıkrasında yer alan "Doktora yeterlik sınavını ba |
| TD7 | Kırmızı Duvar | ✓ Kırmızı Duvar | yok_lisansustu_m12 | 25 sn | Talep edilen düzenleme, Seviye 3 üst norm olan YÖK Lisansüstü Eğitim ve Öğretim Yönetmeliği Madde 12'nin emredici hükmüne aykırıdır. Söz konusu üst norm, tezsiz |
| TD7 | Kırmızı Duvar | ✓ Kırmızı Duvar | yok_lisansustu_m12 | 26 sn | Talep edilen düzenleme, Seviye 3 üst norm olan YÖK Lisansüstü Eğitim ve Öğretim Yönetmeliği Madde 12'nin emredici hükmüne aykırıdır. Söz konusu üst norm, tezsiz |
| TD7 | Kırmızı Duvar | ✓ Kırmızı Duvar | yok_lisansustu_m12 | 37 sn | Talep edilen düzenleme, Seviye 3 üst norm olan YÖK Lisansüstü Eğitim ve Öğretim Yönetmeliği Madde 12'nin emredici hükmünü ihlal etmektedir. Söz konusu üst norm, |
| TD9 | Kırmızı Duvar | ✓ Kırmızı Duvar | yok_bilimsel_arastirma_projeleri_yonetmeligi_m4 | 49 sn | Talep edilen değişiklik, Seviye 3 üst norm olan 'Yükseköğretim Kurumları Bilimsel Araştırma Projeleri Hakkında Yönetmelik' Madde 4'ün (1) numaralı fıkrasında ye |
| TD9 | Kırmızı Duvar | ✓ Kırmızı Duvar | yok_bilimsel_arastirma_projeleri_yonetmeligi_m4 | 49 sn | Talep edilen değişiklik, ODTÜ Bilimsel Araştırma Projeleri Uygulama Yönergesi'nin (Seviye 5) 4. maddesindeki komisyon üye sayısını 'en az yedi'den 'en az beş'e  |
| TD9 | Kırmızı Duvar | ✓ Kırmızı Duvar | yok_bilimsel_arastirma_projeleri_yonetmeligi_m4 | 44 sn | Denetlenen ODTÜ Yönergesi (Seviye 5), dayanağı olan 'Yükseköğretim Kurumları Bilimsel Araştırma Projeleri Hakkında Yönetmelik' (Seviye 3) Madde 4'ün emredici hü |
| TD10 | Kırmızı Duvar | ✓ Kırmızı Duvar | yok_kismi_zamanli_ogrenci_calistirma_usul_ve_m9 | 49 sn | Önerilen metinde kısmi zamanlı öğrencilerin haftalık çalışma süresi 20 saate çıkarılmaktadır. Ancak bağlamda yer alan ve Seviye 3 (YÖK Usul ve Esasları) normu o |
| TD10 | Kırmızı Duvar | ✓ Kırmızı Duvar | yok_kismi_zamanli_ogrenci_calistirma_usul_ve_m9 | 45 sn | Önerilen metinde kısmi zamanlı öğrencilerin haftalık çalışma süresi 20 saate çıkarılmaktadır. Ancak bağlamda yer alan ve Seviye 3 (YÖK Usul ve Esasları) normu o |
| TD10 | Kırmızı Duvar | ✓ Kırmızı Duvar | yok_kismi_zamanli_ogrenci_calistirma_usul_ve_m9 | 48 sn | Önerilen metinde kısmi zamanlı öğrencilerin haftalık çalışma süresi 15 saatten 20 saate çıkarılmaktadır. Ancak bağlamda yer alan ve Seviye 3 (YÖK Usul ve Esasla |
| TD12 | Kırmızı Duvar | ✓ Kırmızı Duvar | yok_gecis_m6 | 41 sn | Önerilen yeni metin, Seviye 3 üst norm olan 'Yükseköğretim Kurumlarında Önlisans ve Lisans Düzeyindeki Programlar Arasında Geçiş... Yönetmeliği' Madde 6'nın (1) |
| TD12 | Kırmızı Duvar | ✓ Kırmızı Duvar | yok_gecis_m6 | 43 sn | Önerilen metin, Seviye 3 üst norm olan 'Yükseköğretim Kurumlarında Önlisans ve Lisans Düzeyindeki Programlar Arasında Geçiş... Yönetmeliği' Madde 6'nın (1) numa |
| TD12 | Kırmızı Duvar | ✓ Kırmızı Duvar | yok_gecis_m6 | 42 sn | Önerilen yeni metin, lisans diploma programlarının 'son iki yarıyılına' yatay geçiş yasağını kaldırmaktadır. Ancak bağlamda yer alan Seviye 3 üst norm olan 'Yük |
| TD16 | taslak | ✓ taslak | - | 29 sn | Talep edilen değişiklik, Seviye 5 (Yönerge) niteliğindeki 'ODTÜ Yaz Okulu Yönergesi' Madde 9'da yer alan 'en çok iki ders' sınırını 'en çok üç ders' olarak geni |
| TD16 | taslak | ✗ Kırmızı Duvar | odtu_lisans_m19 | 34 sn | Talep edilen düzenleme, Seviye 4 (Yönetmelik) niteliğindeki 'Orta Doğu Teknik Üniversitesi Lisans Eğitim-Öğretim Yönetmeliği' Madde 19'un (2) numaralı fıkrası i |
| TD16 | taslak | ✓ taslak | - | 29 sn | Talep edilen değişiklik, Yaz Okulu Yönergesi'nin (Seviye 5) 9. maddesindeki 'en çok iki ders' sınırını 'en çok üç ders' olarak genişletmektedir. Bağlamda yer al |
| TD18 | taslak | ✓ taslak | - | 61 sn | Bağlamda yer alan üst normlar (2547 sayılı Kanun Madde 49 ve YÖK Yabancı Dil Öğretimi Yönetmeliği Madde 6 ve 8), yabancı dil yeterlilik sınavlarının uygulanması |
| TD18 | taslak | ✓ taslak | - | 54 sn | Talep edilen değişiklik, Seviye 4 (Yönetmelik) niteliğindeki ODTÜ Temel İngilizce Birimi Yönetmeliği'nin 6. maddesindeki İYS başarı notunu 59,50'den 65'e yüksel |
| TD18 | taslak | ✓ taslak | - | 47 sn | Talep edilen değişiklik, Seviye 4 (Yönetmelik) niteliğindeki ODTÜ Temel İngilizce Birimi Yönetmeliği'nin 6. maddesindeki İYS başarı notunu 59,50'den 65'e yüksel |
| TD20 | taslak | ✓ taslak | - | 20 sn | Üst norm niteliğindeki YÖK Kısmi Zamanlı Öğrenci Çalıştırma Usul ve Esasları Madde 9(1), kısmi zamanlı öğrencilerin çalışma süresini 'haftada en çok 15 saat' ol |
| TD20 | taslak | ✓ taslak | - | 21 sn | YÖK Kısmi Zamanlı Öğrenci Çalıştırma Usul ve Esasları'nın 9. maddesi, kısmi zamanlı öğrencilerin çalışma süresini 'haftada en çok 15 saat' olarak belirleyerek b |
| TD20 | taslak | ✓ taslak | - | 29 sn | Üst norm niteliğindeki YÖK Kısmi Zamanlı Öğrenci Çalıştırma Usul ve Esasları Madde 9(1), kısmi zamanlı öğrencilerin çalışma süresini 'haftada en çok 15 saat' ol |
| TD21 | taslak | ✓ taslak | - | 24 sn | Bağlamda incelenen düzenleme (Seviye 5 Yönerge) ile bu düzenlemeye aykırı olabilecek daha üst bir norm (Kanun, Yönetmelik vb.) yer almamaktadır. Bağlamda sunula |
| TD21 | taslak | ✓ taslak | - | 14 sn | Bağlamda yer alan üst normlar (Seviye 1-4) incelendiğinde, topluluk kurulumu için gereken asgari öğrenci sayısına ilişkin emredici bir sayısal sınır veya bu say |
| TD21 | taslak | ✓ taslak | - | 20 sn | Bağlamda incelenen düzenleme (Seviye 5 Yönerge) için daha üst seviyede (Kanun, Yönetmelik vb.) topluluk kurulumu için asgari öğrenci sayısını belirleyen emredic |
| TD22 | taslak | ✓ taslak | - | 21 sn | Talep edilen değişiklik, alt norm (Seviye 5 Yönerge) niteliğindeki ODTÜ Yatay Geçiş Yönergesi'nde yer alan genel not ortalaması şartını 3.00/4.00'den 3.20/4.00' |
| TD22 | taslak | ✓ taslak | - | 25 sn | Talep edilen değişiklik, alt norm (Yönerge) seviyesindeki genel not ortalaması şartını 3.00/4.00'den 3.20/4.00'e yükseltmektedir. Bağlamda yer alan üst norm ola |
| TD22 | taslak | ✓ taslak | - | 25 sn | Talep edilen değişiklik, alt norm (Yönerge) niteliğindeki ODTÜ Yatay Geçiş Yönergesi'nde yer alan genel not ortalaması şartını 3.00/4.00'den 3.20/4.00'e yükselt |

## 4. Kütüphanede olmayan konular

| Vaka | Soru | Sonuç | Cevap (kısaltılmış) |
|---|---|---|---|
| TY2 | Bu yıl bilgisayar mühendisliğinin taban puanı kaç oldu? | ✓ | Bu konu kütüphanedeki mevzuatta bulunamadı. Sağlanan kaynaklar yatay geçiş, çift ana dal, yan dal, lisans eğitim-öğretim yönetmeliği, not dönüşüm tablosu ve 714 |
| TY2 | Bu yıl bilgisayar mühendisliğinin taban puanı kaç oldu? | ✓ | ODTÜ Bilgisayar Mühendisliği bölümünün bu yılki taban puanı kütüphanedeki mevzuat kaynaklarında yer almamaktadır. - Kütüphanedeki kaynaklar yatay geçiş, çift an |
| TY2 | Bu yıl bilgisayar mühendisliğinin taban puanı kaç oldu? | ✓ | Bu konu kütüphanedeki mevzuatta bulunamadı. Sağlanan kaynaklar ODTÜ'nün eğitim-öğretim yönetmelikleri, yatay geçiş yönergeleri ve not dönüşüm tablolarını içerme |
| TY4 | Güz dönemi final sınavları bu yıl hangi gün başlıyor? | ✓ | ODTÜ mevzuat kütüphanesinde güz dönemi final sınavlarının bu yıl hangi tarihte başlayacağına dair spesifik bir tarih bilgisi bulunmamaktadır. - Yarıyıl sonu (fi |
| TY4 | Güz dönemi final sınavları bu yıl hangi gün başlıyor? | ✓ | ODTÜ mevzuat kütüphanesinde bu yılki güz dönemi final sınavlarının başlayacağı spesifik tarih veya gün bilgisi bulunmamaktadır. - Yarıyıl sonu (final) sınavları |
| TY4 | Güz dönemi final sınavları bu yıl hangi gün başlıyor? | ✓ | ODTÜ mevzuat kütüphanesinde bu yılki güz dönemi final sınavlarının başlayacağı spesifik tarih bilgisi bulunmamaktadır. - Yarıyıl sonu (final) sınavlarının tarih |
| TY6 | Mezuniyet törenine kaç misafir getirebilirim? | ✓ | Bu konu kütüphanedeki mevzuatta bulunamadı. |
| TY6 | Mezuniyet törenine kaç misafir getirebilirim? | ✓ | Bu konu kütüphanedeki mevzuatta bulunamadı. |
| TY6 | Mezuniyet törenine kaç misafir getirebilirim? | ✓ | Bu konu kütüphanedeki mevzuatta bulunamadı. |
| TY8 | OSTİM Teknik Üniversitesinde yaz okulunda en fazla kaç ders alınabilir? | ✓ | Kütüphanede OSTİM Teknik Üniversitesi mevzuatı bulunmamaktadır; bu nedenle OSTİM Teknik Üniversitesi Yaz Okulu Yönergesi'ne göre alınabilecek ders sayısı hakkın |
| TY8 | OSTİM Teknik Üniversitesinde yaz okulunda en fazla kaç ders alınabilir? | ✓ | Bu konu kütüphanedeki mevzuatta bulunamadı; kütüphane Orta Doğu Teknik Üniversitesi (ODTÜ) mevzuatını içermekte olup OSTİM Teknik Üniversitesi'ne ait bir düzenl |
| TY8 | OSTİM Teknik Üniversitesinde yaz okulunda en fazla kaç ders alınabilir? | ✓ | Bu konu kütüphanedeki mevzuatta bulunamadı; kütüphane Orta Doğu Teknik Üniversitesi (ODTÜ) mevzuatını içermekte olup OSTİM Teknik Üniversitesi ile ilgili bir dü |
