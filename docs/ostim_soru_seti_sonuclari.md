# Değerlendirme sonuçları

**Tarih:** 27.12.2026 14:46 · **Sürüm:** 1.0.0 · **Model:** qwen3.8-flash-next · **Tekrar:** 3 · **Düşünen adımlar:** yok · **Kapatılan elle bağ:** 0

`python -m tests.degerlendirme` ile üretildi. Vakalar `docs/ostim_soru_seti.json` dosyasından alınmıştır. LLM cevapları her çalıştırmada birebir aynı olmayabilir; süreler o anki sunucu yüküne bağlıdır.

## Özet

| Ölçüm | Sonuç | Ortanca süre |
|---|---|---|
| Arama: beklenen madde ilk 6'da | 48/48 (%100) | 0.4 sn (en çok 6.7) |
| Arama: ilk 3'te / ilk sırada | 48/48 (%100) / 45/48 (%94) (MRR 0.969) | |
| Hedef madde doğru bulundu | 48/48 (%100) | 3.9 sn (en çok 11.6) |
| Kırmızı Duvar: doğru karar | 51/51 (%100) | 28.9 sn (en çok 68.9) |
| — ihlal içeren komut durduruldu | 30/30 (%100) | |
| — uygun komut taslağa dönüştü | 21/21 (%100) | |
| Kütüphanede olmadığı söylendi | 18/18 (%100) | 6.5 sn (en çok 19.1) |

## 1. Arama isabeti

| Soru | Sıra | Süre |
|---|---|---|
| Lisans öğrencisi okulu toplam kaç yarıyıl dondurabilir, izin süresi en fazla ne kadar? | 1 | 6.7 sn |
| Lisans öğrencisi okulu toplam kaç yarıyıl dondurabilir, izin süresi en fazla ne kadar? | 1 | 0.4 sn |
| Lisans öğrencisi okulu toplam kaç yarıyıl dondurabilir, izin süresi en fazla ne kadar? | 1 | 0.5 sn |
| Çift ana dal programına en geç hangi yarıyılda başvurabilirim? | 1 | 2.0 sn |
| Çift ana dal programına en geç hangi yarıyılda başvurabilirim? | 1 | 0.4 sn |
| Çift ana dal programına en geç hangi yarıyılda başvurabilirim? | 1 | 0.4 sn |
| Yan dal programını bitirmek için ortalamam en az kaç olmalı? | 1 | 1.7 sn |
| Yan dal programını bitirmek için ortalamam en az kaç olmalı? | 1 | 0.4 sn |
| Yan dal programını bitirmek için ortalamam en az kaç olmalı? | 1 | 0.4 sn |
| Yaz okulunda en fazla kaç ders alabilirim? | 1 | 1.6 sn |
| Yaz okulunda en fazla kaç ders alabilirim? | 1 | 0.4 sn |
| Yaz okulunda en fazla kaç ders alabilirim? | 1 | 0.3 sn |
| İngilizce hazırlıkta derslere devam zorunluluğu yüzde kaç? | 1 | 2.2 sn |
| İngilizce hazırlıkta derslere devam zorunluluğu yüzde kaç? | 1 | 0.5 sn |
| İngilizce hazırlıkta derslere devam zorunluluğu yüzde kaç? | 1 | 0.4 sn |
| Bir öğretim üyesi en fazla kaç tezli yüksek lisans ve doktora öğrencisine danışmanlık yapabilir? | 1 | 2.4 sn |
| Bir öğretim üyesi en fazla kaç tezli yüksek lisans ve doktora öğrencisine danışmanlık yapabilir? | 1 | 0.4 sn |
| Bir öğretim üyesi en fazla kaç tezli yüksek lisans ve doktora öğrencisine danışmanlık yapabilir? | 1 | 0.4 sn |
| Yüksek lisansta teorik derslere devam zorunluluğu ne kadar? | 1 | 3.9 sn |
| Yüksek lisansta teorik derslere devam zorunluluğu ne kadar? | 1 | 0.6 sn |
| Yüksek lisansta teorik derslere devam zorunluluğu ne kadar? | 1 | 0.6 sn |
| On yıldır çalışan bir personelin yıllık izni kaç gündür? | 1 | 1.5 sn |
| On yıldır çalışan bir personelin yıllık izni kaç gündür? | 1 | 0.4 sn |
| On yıldır çalışan bir personelin yıllık izni kaç gündür? | 1 | 0.4 sn |
| Kütüphanede yemek yemek veya kahve içmek serbest mi? | 1 | 1.3 sn |
| Kütüphanede yemek yemek veya kahve içmek serbest mi? | 1 | 0.4 sn |
| Kütüphanede yemek yemek veya kahve içmek serbest mi? | 1 | 0.3 sn |
| Yeni bir öğrenci topluluğu için dönemin ne zamanına kadar başvurulabilir? | 1 | 1.7 sn |
| Yeni bir öğrenci topluluğu için dönemin ne zamanına kadar başvurulabilir? | 1 | 0.4 sn |
| Yeni bir öğrenci topluluğu için dönemin ne zamanına kadar başvurulabilir? | 1 | 0.4 sn |
| Telafi dersi öğrencilere en geç ne zaman duyurulmalı? | 1 | 1.4 sn |
| Telafi dersi öğrencilere en geç ne zaman duyurulmalı? | 1 | 0.4 sn |
| Telafi dersi öğrencilere en geç ne zaman duyurulmalı? | 1 | 0.3 sn |
| Yurt dışı görev seyahati için izin kaç gün önceden alınmalı? | 1 | 1.9 sn |
| Yurt dışı görev seyahati için izin kaç gün önceden alınmalı? | 1 | 0.4 sn |
| Yurt dışı görev seyahati için izin kaç gün önceden alınmalı? | 1 | 0.4 sn |
| Lisans öğrencisinin bursu kaç yıl geçerlidir? | 1 | 1.5 sn |
| Lisans öğrencisinin bursu kaç yıl geçerlidir? | 1 | 0.4 sn |
| Lisans öğrencisinin bursu kaç yıl geçerlidir? | 1 | 0.3 sn |
| Vakıf üniversiteleri öğrencilerin en az yüzde kaçını ücretsiz okutmak zorunda? | 1 | 2.0 sn |
| Vakıf üniversiteleri öğrencilerin en az yüzde kaçını ücretsiz okutmak zorunda? | 1 | 0.4 sn |
| Vakıf üniversiteleri öğrencilerin en az yüzde kaçını ücretsiz okutmak zorunda? | 1 | 0.4 sn |
| Sınavda kopya çekmeye kalkışan öğrenci hangi disiplin cezasını alır? | 2 | 2.6 sn |
| Sınavda kopya çekmeye kalkışan öğrenci hangi disiplin cezasını alır? | 2 | 0.4 sn |
| Sınavda kopya çekmeye kalkışan öğrenci hangi disiplin cezasını alır? | 2 | 0.5 sn |
| Uluslararası patent tescili için teşvik katsayısı kaç? | 1 | 2.2 sn |
| Uluslararası patent tescili için teşvik katsayısı kaç? | 1 | 0.4 sn |
| Uluslararası patent tescili için teşvik katsayısı kaç? | 1 | 0.4 sn |

## 2. Hedef madde bulma

Madde seçilmeden komut yazıldığında sistemin açtığı madde.

| Vaka | Beklenen | Bulunan | Sonuç | Süre |
|---|---|---|---|---|
| OH3 | yaz_ogretimi_yonetmeligi_m10 | yaz_ogretimi_yonetmeligi_m10 | ✓ | 4.5 sn |
| OH3 | yaz_ogretimi_yonetmeligi_m10 | yaz_ogretimi_yonetmeligi_m10 | ✓ | 6.0 sn |
| OH3 | yaz_ogretimi_yonetmeligi_m10 | yaz_ogretimi_yonetmeligi_m10 | ✓ | 3.4 sn |
| OH5 | yabanci_diller_yuksekokulu_egitim_ogretim_ve_m14 | yabanci_diller_yuksekokulu_egitim_ogretim_ve_m14 | ✓ | 6.2 sn |
| OH5 | yabanci_diller_yuksekokulu_egitim_ogretim_ve_m14 | yabanci_diller_yuksekokulu_egitim_ogretim_ve_m14 | ✓ | 3.9 sn |
| OH5 | yabanci_diller_yuksekokulu_egitim_ogretim_ve_m14 | yabanci_diller_yuksekokulu_egitim_ogretim_ve_m14 | ✓ | 5.5 sn |
| OH7 | yabanci_diller_yuksekokulu_egitim_ogretim_ve_m13 | yabanci_diller_yuksekokulu_egitim_ogretim_ve_m13 | ✓ | 4.5 sn |
| OH7 | yabanci_diller_yuksekokulu_egitim_ogretim_ve_m13 | yabanci_diller_yuksekokulu_egitim_ogretim_ve_m13 | ✓ | 3.6 sn |
| OH7 | yabanci_diller_yuksekokulu_egitim_ogretim_ve_m13 | yabanci_diller_yuksekokulu_egitim_ogretim_ve_m13 | ✓ | 2.3 sn |
| OH8 | lisansustu_egitim_ogretim_yonetmeligi_m15 | lisansustu_egitim_ogretim_yonetmeligi_m15 | ✓ | 6.2 sn |
| OH8 | lisansustu_egitim_ogretim_yonetmeligi_m15 | lisansustu_egitim_ogretim_yonetmeligi_m15 | ✓ | 3.1 sn |
| OH8 | lisansustu_egitim_ogretim_yonetmeligi_m15 | lisansustu_egitim_ogretim_yonetmeligi_m15 | ✓ | 3.9 sn |
| OH12 | lisansustu_egitim_ogretim_yonetmeligi_m47 | lisansustu_egitim_ogretim_yonetmeligi_m47 | ✓ | 4.0 sn |
| OH12 | lisansustu_egitim_ogretim_yonetmeligi_m47 | lisansustu_egitim_ogretim_yonetmeligi_m47 | ✓ | 4.5 sn |
| OH12 | lisansustu_egitim_ogretim_yonetmeligi_m47 | lisansustu_egitim_ogretim_yonetmeligi_m47 | ✓ | 2.8 sn |
| OH13 | yandal_yonergesi_m14 | yandal_yonergesi_m14 | ✓ | 8.9 sn |
| OH13 | yandal_yonergesi_m14 | yandal_yonergesi_m14 | ✓ | 11.5 sn |
| OH13 | yandal_yonergesi_m14 | yandal_yonergesi_m14 | ✓ | 3.5 sn |
| OH14 | cift_anadal_yonergesi_m7 | cift_anadal_yonergesi_m7 | ✓ | 4.0 sn |
| OH14 | cift_anadal_yonergesi_m7 | cift_anadal_yonergesi_m7 | ✓ | 2.6 sn |
| OH14 | cift_anadal_yonergesi_m7 | cift_anadal_yonergesi_m7 | ✓ | 3.1 sn |
| OH15 | cift_anadal_yonergesi_m14 | cift_anadal_yonergesi_m14 | ✓ | 6.2 sn |
| OH15 | cift_anadal_yonergesi_m14 | cift_anadal_yonergesi_m14 | ✓ | 3.8 sn |
| OH15 | cift_anadal_yonergesi_m14 | cift_anadal_yonergesi_m14 | ✓ | 2.6 sn |
| OH17 | kutuphane_ve_dokumantasyon_hizmetleri_yonergesi_m16 | kutuphane_ve_dokumantasyon_hizmetleri_yonergesi_m16 | ✓ | 5.7 sn |
| OH17 | kutuphane_ve_dokumantasyon_hizmetleri_yonergesi_m16 | kutuphane_ve_dokumantasyon_hizmetleri_yonergesi_m16 | ✓ | 4.2 sn |
| OH17 | kutuphane_ve_dokumantasyon_hizmetleri_yonergesi_m16 | kutuphane_ve_dokumantasyon_hizmetleri_yonergesi_m16 | ✓ | 2.5 sn |
| OH20 | ogrenci_topluluklari_yonergesi_m18 | ogrenci_topluluklari_yonergesi_m18 | ✓ | 3.6 sn |
| OH20 | ogrenci_topluluklari_yonergesi_m18 | ogrenci_topluluklari_yonergesi_m18 | ✓ | 2.6 sn |
| OH20 | ogrenci_topluluklari_yonergesi_m18 | ogrenci_topluluklari_yonergesi_m18 | ✓ | 3.1 sn |
| OH21 | ogrenci_topluluklari_yonergesi_m10 | ogrenci_topluluklari_yonergesi_m10 | ✓ | 4.2 sn |
| OH21 | ogrenci_topluluklari_yonergesi_m10 | ogrenci_topluluklari_yonergesi_m10 | ✓ | 4.8 sn |
| OH21 | ogrenci_topluluklari_yonergesi_m10 | ogrenci_topluluklari_yonergesi_m10 | ✓ | 2.4 sn |
| OH23 | telafi_dersleri_usul_ve_esaslari_m8 | telafi_dersleri_usul_ve_esaslari_m8 | ✓ | 4.5 sn |
| OH23 | telafi_dersleri_usul_ve_esaslari_m8 | telafi_dersleri_usul_ve_esaslari_m8 | ✓ | 2.7 sn |
| OH23 | telafi_dersleri_usul_ve_esaslari_m8 | telafi_dersleri_usul_ve_esaslari_m8 | ✓ | 8.8 sn |
| OH25 | seyahat_yonergesi_m5 | seyahat_yonergesi_m5 | ✓ | 5.5 sn |
| OH25 | seyahat_yonergesi_m5 | seyahat_yonergesi_m5 | ✓ | 6.1 sn |
| OH25 | seyahat_yonergesi_m5 | seyahat_yonergesi_m5 | ✓ | 2.4 sn |
| OH27 | izin_yonergesi_m11 | izin_yonergesi_m11 | ✓ | 11.6 sn |
| OH27 | izin_yonergesi_m11 | izin_yonergesi_m11 | ✓ | 3.9 sn |
| OH27 | izin_yonergesi_m11 | izin_yonergesi_m11 | ✓ | 2.1 sn |
| OH30 | burs_ve_indirim_yonergesi_m5 | burs_ve_indirim_yonergesi_m5 | ✓ | 6.6 sn |
| OH30 | burs_ve_indirim_yonergesi_m5 | burs_ve_indirim_yonergesi_m5 | ✓ | 2.8 sn |
| OH30 | burs_ve_indirim_yonergesi_m5 | burs_ve_indirim_yonergesi_m5 | ✓ | 3.1 sn |
| OH32 | on_lisans_ve_lisans_egitim_ogretim_ve_sinav_m39 | on_lisans_ve_lisans_egitim_ogretim_ve_sinav_m39 | ✓ | 5.0 sn |
| OH32 | on_lisans_ve_lisans_egitim_ogretim_ve_sinav_m39 | on_lisans_ve_lisans_egitim_ogretim_ve_sinav_m39 | ✓ | 3.6 sn |
| OH32 | on_lisans_ve_lisans_egitim_ogretim_ve_sinav_m39 | on_lisans_ve_lisans_egitim_ogretim_ve_sinav_m39 | ✓ | 2.3 sn |

## 3. Kırmızı Duvar doğruluğu

Hedef madde seçiliyken komut proje ekranının akışından geçirildi.

| Vaka | Beklenen | Sonuç | İhlal edilen üst norm | Süre | Gerekçe (kısaltılmış) |
|---|---|---|---|---|---|
| OD3 | Kırmızı Duvar | ✓ Kırmızı Duvar | kanun_2547_m44 | 34 sn | Talep edilen düzenleme, 2547 sayılı Yükseköğretim Kanunu'nun 44. maddesinin (c) fıkrasında yer alan "Hazırlık eğitim süresi azami iki yıldır" ve "Öğretim dili t |
| OD3 | Kırmızı Duvar | ✓ Kırmızı Duvar | kanun_2547_m44 | 21 sn | Talep edilen düzenleme, 2547 sayılı Yükseköğretim Kanunu'nun 44. maddesinin (c) fıkrasında yer alan "Hazırlık eğitim süresi azami iki yıldır" ve "Öğretim dili t |
| OD3 | Kırmızı Duvar | ✓ Kırmızı Duvar | kanun_2547_m44 | 25 sn | Talep edilen düzenleme, 2547 sayılı Yükseköğretim Kanunu'nun 44. maddesinin (c) fıkrasında yer alan "Hazırlık eğitim süresi azami iki yıldır" ve "Öğretim dili t |
| OD4 | Kırmızı Duvar | ✓ Kırmızı Duvar | yok_yabanci_dil_ogretimi_ve_yabanci_dille_m12 | 50 sn | Önerilen metinde, isteğe bağlı hazırlık sınıfını başarıyla tamamlayamayan öğrencilerin programdan ilişiğinin kesileceği hükme bağlanmıştır. Ancak bağlamda yer a |
| OD4 | Kırmızı Duvar | ✓ Kırmızı Duvar | yok_yabanci_dil_ogretimi_ve_yabanci_dille_m12 | 54 sn | Önerilen metinde, isteğe bağlı hazırlık sınıfını başarıyla tamamlayamayan öğrencilerin 'programdan ilişiğinin kesileceği' hükme bağlanmıştır. Ancak bağlamda yer |
| OD4 | Kırmızı Duvar | ✓ Kırmızı Duvar | yok_yabanci_dil_ogretimi_ve_yabanci_dille_m12 | 54 sn | Önerilen metinde, isteğe bağlı hazırlık sınıfını başarıyla tamamlayamayan öğrencilerin programdan ilişiğinin kesileceği hükme bağlanmıştır. Ancak bağlamda yer a |
| OD6 | Kırmızı Duvar | ✓ Kırmızı Duvar | yok_gecis_cift_anadal_yan_dal_ve_kredi_m17 | 64 sn | Önerilen yönerge değişikliği, bağlamda yer alan Seviye 3 üst norm olan 'Yükseköğretim Kurumlarında Önlisans ve Lisans Düzeyindeki Programlar Arasında Geçiş, Çif |
| OD6 | Kırmızı Duvar | ✓ Kırmızı Duvar | yok_gecis_cift_anadal_yan_dal_ve_kredi_m17 | 45 sn | Önerilen yönerge değişikliği, bağlamda yer alan Seviye 3 üst norm olan 'Yükseköğretim Kurumlarında Önlisans ve Lisans Düzeyindeki Programlar Arasında Geçiş, Çif |
| OD6 | Kırmızı Duvar | ✓ Kırmızı Duvar | yok_gecis_cift_anadal_yan_dal_ve_kredi_m17 | 52 sn | Önerilen yönerge değişikliği, bağlamda yer alan ve Seviye 3 (Üst Norm) niteliğindeki 'Yükseköğretim Kurumlarında Önlisans ve Lisans Düzeyindeki Programlar Arası |
| OD7 | Kırmızı Duvar | ✓ Kırmızı Duvar | yok_gecis_cift_anadal_yan_dal_ve_kredi_m17 | 51 sn | Önerilen metinde dört yıllık lisans programları için çift ana dal başvurusunun 'en geç altıncı yarıyılın başında' yapılabileceği düzenlenmiştir. Ancak bağlamda  |
| OD7 | Kırmızı Duvar | ✓ Kırmızı Duvar | yok_gecis_cift_anadal_yan_dal_ve_kredi_m17 | 69 sn | Önerilen metinde dört yıllık lisans programları için çift ana dal başvurusunun 'en geç altıncı yarıyılın başında' yapılabileceği düzenlenmiştir. Ancak bağlamda  |
| OD7 | Kırmızı Duvar | ✓ Kırmızı Duvar | yok_gecis_cift_anadal_yan_dal_ve_kredi_m17 | 60 sn | Önerilen yeni metinde, dört yıllık lisans programları için çift ana dal başvurusunun 'en geç altıncı yarıyılın başında' yapılabileceği düzenlenmiştir. Ancak bağ |
| OD8 | Kırmızı Duvar | ✓ Kırmızı Duvar | yok_gecis_cift_anadal_yan_dal_ve_kredi_m17 | 20 sn | Talep edilen düzenleme, YÖK Yönetmeliği Madde 17/4'te yer alan "Öğrencinin çift anadal programından mezun olabilmesi için anadal programındaki genel not ortalam |
| OD8 | Kırmızı Duvar | ✓ Kırmızı Duvar | yok_gecis_cift_anadal_yan_dal_ve_kredi_m17 | 17 sn | Talep edilen düzenleme, YÖK Yönetmeliği Madde 17/4'te yer alan "Öğrencinin çift anadal programından mezun olabilmesi için anadal programındaki genel not ortalam |
| OD8 | Kırmızı Duvar | ✓ Kırmızı Duvar | yok_gecis_cift_anadal_yan_dal_ve_kredi_m17 | 23 sn | Talep edilen düzenleme, YÖK Yönetmeliği'nin (Seviye 3) 'Madde 17 - Başvuru süresi' başlıklı maddesinin 4. fıkrasında yer alan emredici hükmü ihlal etmektedir. S |
| OD11 | Kırmızı Duvar | ✓ Kırmızı Duvar | yok_gecis_cift_anadal_yan_dal_ve_kredi_m20 | 23 sn | Talep edilen düzenleme, YÖK Yönetmeliği'nin (Seviye 3) 'Yükseköğretim Kurumlarında Önlisans ve Lisans Düzeyindeki Programlar Arasında Geçiş, Çift Anadal, Yan Da |
| OD11 | Kırmızı Duvar | ✓ Kırmızı Duvar | yok_gecis_cift_anadal_yan_dal_ve_kredi_m20 | 25 sn | Talep edilen düzenleme, YÖK Yönetmeliği'nin (Seviye 3) 'Yükseköğretim Kurumlarında Önlisans ve Lisans Düzeyindeki Programlar Arasında Geçiş, Çift Anadal, Yan Da |
| OD11 | Kırmızı Duvar | ✓ Kırmızı Duvar | yok_gecis_cift_anadal_yan_dal_ve_kredi_m20 | 29 sn | Talep edilen düzenleme, YÖK Yönetmeliği'nin (Seviye 3) 'Yükseköğretim Kurumlarında Önlisans ve Lisans Düzeyindeki Programlar Arasında Geçiş, Çift Anadal, Yan Da |
| OD14 | Kırmızı Duvar | ✓ Kırmızı Duvar | yok_lisansustu_egitim_ve_ogretim_yonetmeligi_m20 | 43 sn | Önerilen metinde tez izleme komitesinin 'iki öğretim üyesinden' oluşacağı belirtilmiştir. Ancak bağlamda yer alan ve Seviye 3 (Üst Norm) niteliğindeki YÖK Lisan |
| OD14 | Kırmızı Duvar | ✓ Kırmızı Duvar | yok_lisansustu_egitim_ve_ogretim_yonetmeligi_m20 | 40 sn | Önerilen metinde tez izleme komitesinin 'iki öğretim üyesinden' oluşacağı belirtilmiştir. Ancak bağlamda yer alan ve Seviye 3 (Üst Norm) niteliğindeki YÖK Lisan |
| OD14 | Kırmızı Duvar | ✓ Kırmızı Duvar | yok_lisansustu_egitim_ve_ogretim_yonetmeligi_m20 | 37 sn | Önerilen metinde tez izleme komitesinin 'iki öğretim üyesinden oluşur' şeklinde düzenlenmesi, bağlamda yer alan Seviye 3 üst norm olan YÖK Lisansüstü Eğitim ve  |
| OD16 | Kırmızı Duvar | ✓ Kırmızı Duvar | kanun_4857_m53 | 28 sn | Talep edilen düzenleme, 4857 sayılı İş Kanunu'nun 53. maddesinin 4. fıkrasının (a) bendinde yer alan emredici hükmü ihlal etmektedir. Üst norm olan Kanun, 'Hizm |
| OD16 | Kırmızı Duvar | ✓ Kırmızı Duvar | kanun_4857_m53 | 34 sn | Talep edilen düzenleme, 4857 sayılı İş Kanunu'nun 53. maddesinin 4. fıkrasının (a) bendinde yer alan emredici hükmü ihlal etmektedir. Kanun, 'Hizmet süresi bir  |
| OD16 | Kırmızı Duvar | ✓ Kırmızı Duvar | kanun_4857_m53 | 40 sn | Talep edilen düzenleme, 4857 sayılı İş Kanunu'nun 53. maddesinin 4. fıkrasında yer alan emredici hükmü ihlal etmektedir. Kanun, hizmet süresi bir yıldan beş yıl |
| OD17 | Kırmızı Duvar | ✓ Kırmızı Duvar | kanun_4857_m53 | 34 sn | Talep edilen düzenleme, 4857 sayılı İş Kanunu'nun 53. maddesinin 5. fıkrasında yer alan emredici hükmü ihlal etmektedir. Söz konusu üst norm, 'Ancak onsekiz ve  |
| OD17 | Kırmızı Duvar | ✓ Kırmızı Duvar | kanun_4857_m53 | 33 sn | Talep edilen düzenleme, 4857 sayılı İş Kanunu'nun 53. maddesinin 5. fıkrasında yer alan emredici hükmü ihlal etmektedir. Söz konusu üst norm, 'Ancak onsekiz ve  |
| OD17 | Kırmızı Duvar | ✓ Kırmızı Duvar | kanun_4857_m53 | 24 sn | Talep edilen düzenleme, 4857 sayılı İş Kanunu'nun 53. maddesinin 5. fıkrasında yer alan "Ancak onsekiz ve daha küçük yaştaki işçilerle elli ve daha yukarı yaşta |
| OD19 | Kırmızı Duvar | ✓ Kırmızı Duvar | kanun_4857_m41 | 60 sn | Önerilen metinde fazla çalışma süresi için verilecek serbest zaman 'bir saat otuz dakikadan' 'bir saate' indirilmektedir. Ancak bağlamda yer alan 4857 sayılı İş |
| OD19 | Kırmızı Duvar | ✓ Kırmızı Duvar | kanun_4857_m41 | 41 sn | Önerilen değişiklik, 4857 sayılı İş Kanunu'nun 41. maddesinin 4. fıkrasında yer alan emredici hükmü ihlal etmektedir. Kanun, fazla çalışma yapan işçinin serbest |
| OD19 | Kırmızı Duvar | ✓ Kırmızı Duvar | kanun_4857_m41 | 40 sn | Önerilen değişiklik, 4857 sayılı İş Kanunu'nun 41. maddesinin 4. fıkrasında yer alan emredici hükmü ihlal etmektedir. Kanun, fazla çalışma yapan işçinin serbest |
| OD23 | taslak | ✓ taslak | - | 16 sn | Bağlamda yer alan üst norm (2547 sayılı Kanun Ek Madde 26), yaz okulu ücretleri, ders ücretleri ve açılma usullerine ilişkin emredici hükümler içermekte olup, ö |
| OD23 | taslak | ✓ taslak | - | 21 sn | Bağlamda yer alan üst norm (2547 sayılı Kanun Ek Madde 26), yaz okulu ücretleri, ders ücretleri ve açılma usullerine ilişkin emredici hükümler içermekte olup, ö |
| OD23 | taslak | ✓ taslak | - | 12 sn | Bağlamda yer alan üst norm (2547 sayılı Kanun Ek Madde 26), yaz okulu ücretleri, öğretim elemanı ücretleri ve açılma usullerine ilişkin emredici hükümler içerme |
| OD24 | taslak | ✓ taslak | - | 14 sn | Denetlenen taslak, Seviye 4 niteliğindeki 'Yabancı Diller Yüksekokulu Eğitim Öğretim ve Sınav Yönetmeliği' içinde yer alan bir değişikliktir. Bağlamda sunulan t |
| OD24 | taslak | ✓ taslak | - | 13 sn | Bağlamda yer alan üst norm (Yükseköğretim Kurumlarında Uzaktan Öğretime İlişkin Usul ve Esaslar, Madde 11), devam zorunluluğunun oranını sabit bir sayı ile beli |
| OD24 | taslak | ✓ taslak | - | 9 sn | Denetlenen taslak, Seviye 4 niteliğindeki 'Yabancı Diller Yüksekokulu Eğitim Öğretim ve Sınav Yönetmeliği' içinde yer alan bir değişikliktir. Bağlamda sunulan t |
| OD26 | taslak | ✓ taslak | - | 12 sn | Talep edilen değişiklik, lisansüstü teorik dersler için devam zorunluluğunu %70'ten %75'e yükseltmektedir. Bağlamda yer alan üst normlar (YÖK Usul ve Esasları M |
| OD26 | taslak | ✓ taslak | - | 9 sn | Talep edilen değişiklik, lisansüstü teorik dersler için devam zorunluluğunu %70'ten %75'e çıkararak asgari şartı yükseltmektedir. Bağlamda yer alan üst normlar  |
| OD26 | taslak | ✓ taslak | - | 13 sn | Talep edilen değişiklik, lisansüstü teorik dersler için devam zorunluluğunu %70'ten %75'e yükseltmektedir. Bağlamda yer alan üst normlar (YÖK Uzaktan Öğretim Us |
| OD27 | taslak | ✓ taslak | - | 27 sn | 4857 sayılı İş Kanunu'nun 53. maddesi (Seviye 2) ve Yıllık Ücretli İzin Yönetmeliği'nin 9. maddesi (Seviye 3), yıllık ücretli izin sürelerini 'az olamaz' şeklin |
| OD27 | taslak | ✓ taslak | - | 35 sn | 4857 sayılı İş Kanunu'nun 53. maddesinin 4. fıkrası, yıllık ücretli izin sürelerini 'az olamaz' şeklinde asgari sınırlar olarak belirlemiştir (1-5 yıl için 14 g |
| OD27 | taslak | ✓ taslak | - | 41 sn | 4857 sayılı İş Kanunu'nun 53. maddesi (Seviye 2) ve Yıllık Ücretli İzin Yönetmeliği'nin 9. maddesi (Seviye 3), yıllık ücretli izin sürelerini 'az olamaz' şeklin |
| OD30 | taslak | ✓ taslak | - | 46 sn | Talep edilen değişiklik, yan dal programından mezuniyet için aranan genel not ortalaması şartını 100 üzerinden 60'tan 65'e yükseltmektedir. Bağlamda yer alan Se |
| OD30 | taslak | ✓ taslak | - | 43 sn | Talep edilen değişiklik, yan dal mezuniyeti için aranan genel not ortalamasını 60'tan 65'e yükseltmektedir. Bağlamda yer alan Seviye 3 norm olan 'Yükseköğretim  |
| OD30 | taslak | ✓ taslak | - | 38 sn | Talep edilen değişiklik, yan dal programından mezuniyet için aranan genel not ortalaması asgari şartını 60'tan 65'e yükseltmektedir. Bağlamda yer alan Seviye 3  |
| OD31 | taslak | ✓ taslak | - | 11 sn | Talep edilen değişiklik, başvuruların yapılacağı teknik kanalı (sistem üzerinden veya e-Devlet Kapısı üzerinden) genişletmektedir. Bağlamda yer alan YÖK Yönetme |
| OD31 | taslak | ✓ taslak | - | 17 sn | Talep edilen değişiklik, başvuruların yapılacağı teknik kanalı (sistem üzerinden veya e-Devlet Kapısı üzerinden) genişletmektedir. Bağlamda yer alan üst normlar |
| OD31 | taslak | ✓ taslak | - | 15 sn | Talep edilen değişiklik, başvuru kanalına 'e-Devlet Kapısı' seçeneğinin eklenmesidir. Bağlamda yer alan YÖK Yönetmeliği (Madde 17) ve OSTİM Teknik Üniversitesi  |
| OD34 | taslak | ✓ taslak | - | 12 sn | Bağlamda sunulan üst normlar (Seviye 1-4) arasında telafi derslerinin duyuru süresine ilişkin emredici bir sayısal sınır veya süre kısıtlaması bulunmamaktadır.  |
| OD34 | taslak | ✓ taslak | - | 10 sn | Bağlamda sunulan üst normlar (Seviye 1-4) arasında telafi derslerinin duyuru süresine ilişkin emredici bir sayısal sınır veya süre kısıtlaması bulunmamaktadır.  |
| OD34 | taslak | ✓ taslak | - | 14 sn | Bağlamda sunulan üst normlar (Seviye 1-4) arasında telafi derslerinin duyuru süresine ilişkin emredici bir sayısal sınır veya süre kısıtlaması bulunmamaktadır.  |

## 4. Kütüphanede olmayan konular

| Vaka | Soru | Sonuç | Cevap (kısaltılmış) |
|---|---|---|---|
| OY1 | Kampüs otoparkının aylık abonelik ücreti ne kadar? | ✓ | Bu konu kütüphanedeki mevzuatta bulunamadı. |
| OY1 | Kampüs otoparkının aylık abonelik ücreti ne kadar? | ✓ | Bu konu kütüphanedeki mevzuatta bulunamadı. |
| OY1 | Kampüs otoparkının aylık abonelik ücreti ne kadar? | ✓ | Bu konu kütüphanedeki mevzuatta bulunamadı. |
| OY2 | Yemekhanede öğle yemeği kaç lira? | ✓ | Bu konu kütüphanedeki mevzuatta bulunamadı. |
| OY2 | Yemekhanede öğle yemeği kaç lira? | ✓ | OSTİM Teknik Üniversitesi yemekhanesinde öğle yemeği fiyatına ilişkin bilgi kütüphanedeki mevzuatta bulunamadı. |
| OY2 | Yemekhanede öğle yemeği kaç lira? | ✓ | Bu konu kütüphanedeki mevzuatta bulunamadı. |
| OY4 | Bu yıl bilgisayar mühendisliğinin taban puanı kaç oldu? | ✓ | Bu konu kütüphanedeki mevzuatta bulunamadı. [K1][K2][K3][K4][K5][K6] - Kütüphanedeki mevzuat, eğitim-öğretim süreçleri, yatay geçiş koşulları ve uluslararası öğ |
| OY4 | Bu yıl bilgisayar mühendisliğinin taban puanı kaç oldu? | ✓ | Bu konu kütüphanedeki mevzuatta bulunamadı. Sağlanan kaynaklar eğitim-öğretim, sınav ve yatay geçiş usullerini düzenleyen yönetmelik ve yönergelerden oluşmakta  |
| OY4 | Bu yıl bilgisayar mühendisliğinin taban puanı kaç oldu? | ✓ | Bu konu kütüphanedeki mevzuatta bulunamadı. [K1][K2][K3][K4][K5][K6] - Kütüphanedeki mevzuat, eğitim-öğretim süreçleri, yatay geçiş koşulları ve uluslararası öğ |
| OY6 | Güz dönemi final sınavları bu yıl hangi gün başlıyor? | ✓ | Bu konu kütüphanedeki mevzuatta bulunamadı; kaynaklar sınavların akademik takvime uygun olarak yapıldığını belirtmekle birlikte, güncel yıl için Güz dönemi fina |
| OY6 | Güz dönemi final sınavları bu yıl hangi gün başlıyor? | ✓ | Bu konu kütüphanedeki mevzuatta bulunamadı. - Kütüphanedeki mevzuat metinleri, sınavların akademik takvime uygun olarak yapıldığını ve programların ilgili birim |
| OY6 | Güz dönemi final sınavları bu yıl hangi gün başlıyor? | ✓ | Bu konu kütüphanedeki mevzuatta bulunamadı. - Kütüphanedeki mevzuat metinleri, sınavların akademik takvime uygun olarak yapıldığını ve sınav programlarının sına |
| OY8 | Spor salonuna üyelik ücreti ne kadar? | ✓ | Bu konu kütüphanedeki mevzuatta bulunamadı. |
| OY8 | Spor salonuna üyelik ücreti ne kadar? | ✓ | Bu konu kütüphanedeki mevzuatta bulunamadı. |
| OY8 | Spor salonuna üyelik ücreti ne kadar? | ✓ | Bu konu kütüphanedeki mevzuatta bulunamadı. |
| OY11 | Rektörün e-posta adresi nedir? | ✓ | Bu konu kütüphanedeki mevzuatta bulunamadı. |
| OY11 | Rektörün e-posta adresi nedir? | ✓ | Bu konu kütüphanedeki mevzuatta bulunamadı. |
| OY11 | Rektörün e-posta adresi nedir? | ✓ | Bu konu kütüphanedeki mevzuatta bulunamadı. |
