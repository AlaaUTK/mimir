# Değerlendirme sonuçları

**Tarih:** 28.12.2026 00:10 · **Sürüm:** 1.0.0 · **Model:** qwen3.8-flash-next · **Tekrar:** 3 · **Düşünen adımlar:** yok · **Kapatılan elle bağ:** 0

`python -m tests.degerlendirme` ile üretildi. Vakalar `docs/ostim_soru_seti.json` dosyasından alınmıştır. LLM cevapları her çalıştırmada birebir aynı olmayabilir; süreler o anki sunucu yüküne bağlıdır.

## Özet

| Ölçüm | Sonuç | Ortanca süre |
|---|---|---|
| Arama: beklenen madde ilk 6'da | 51/51 (%100) | 0.9 sn (en çok 6.3) |
| Arama: ilk 3'te / ilk sırada | 51/51 (%100) / 45/51 (%88) (MRR 0.941) | |
| Hedef madde doğru bulundu | 48/48 (%100) | 5.7 sn (en çok 15.3) |
| Kırmızı Duvar: doğru karar | 49/51 (%96) | 33.1 sn (en çok 165.2) |
| — ihlal içeren komut durduruldu | 30/30 (%100) | |
| — uygun komut taslağa dönüştü | 19/21 (%90) | |
| Kütüphanede olmadığı söylendi | 18/18 (%100) | 7.3 sn (en çok 15.4) |

## 1. Arama isabeti

| Soru | Sıra | Süre |
|---|---|---|
| Bir lisans öğrencisi aynı yarıyılda kaç dersten çekilebilir? | 1 | 3.1 sn |
| Bir lisans öğrencisi aynı yarıyılda kaç dersten çekilebilir? | 1 | 0.5 sn |
| Bir lisans öğrencisi aynı yarıyılda kaç dersten çekilebilir? | 1 | 0.5 sn |
| İngilizce hazırlık sınıfında geçen süre azami öğrenim süresinden sayılır mı? | 1 | 6.1 sn |
| İngilizce hazırlık sınıfında geçen süre azami öğrenim süresinden sayılır mı? | 1 | 0.8 sn |
| İngilizce hazırlık sınıfında geçen süre azami öğrenim süresinden sayılır mı? | 1 | 1.9 sn |
| Açıklanan sınav notuma kaç gün içinde itiraz edebilirim? | 1 | 1.7 sn |
| Açıklanan sınav notuma kaç gün içinde itiraz edebilirim? | 1 | 0.4 sn |
| Açıklanan sınav notuma kaç gün içinde itiraz edebilirim? | 1 | 1.6 sn |
| Final sınavının ders notuna etkisi en az yüzde kaç olmalı? | 1 | 2.3 sn |
| Final sınavının ders notuna etkisi en az yüzde kaç olmalı? | 1 | 0.5 sn |
| Final sınavının ders notuna etkisi en az yüzde kaç olmalı? | 1 | 0.9 sn |
| Yaz okulunda bir lisans dersinin açılması için en az kaç öğrenci gerekir? | 1 | 1.7 sn |
| Yaz okulunda bir lisans dersinin açılması için en az kaç öğrenci gerekir? | 1 | 0.4 sn |
| Yaz okulunda bir lisans dersinin açılması için en az kaç öğrenci gerekir? | 1 | 1.1 sn |
| İngilizce yeterlik sınavını geçmek için kaç puan almak gerekiyor? | 1 | 2.3 sn |
| İngilizce yeterlik sınavını geçmek için kaç puan almak gerekiyor? | 1 | 0.5 sn |
| İngilizce yeterlik sınavını geçmek için kaç puan almak gerekiyor? | 1 | 1.4 sn |
| Doktora yeterlik sınavı yılın hangi aylarında yapılır? | 1 | 2.7 sn |
| Doktora yeterlik sınavı yılın hangi aylarında yapılır? | 1 | 0.5 sn |
| Doktora yeterlik sınavı yılın hangi aylarında yapılır? | 1 | 1.6 sn |
| Evlenen personele kaç gün mazeret izni verilir? | 1 | 1.8 sn |
| Evlenen personele kaç gün mazeret izni verilir? | 1 | 0.4 sn |
| Evlenen personele kaç gün mazeret izni verilir? | 1 | 1.0 sn |
| Kampüste yarı zamanlı çalışan öğrenci haftada en çok kaç saat çalışabilir? | 1 | 1.5 sn |
| Kampüste yarı zamanlı çalışan öğrenci haftada en çok kaç saat çalışabilir? | 1 | 0.4 sn |
| Kampüste yarı zamanlı çalışan öğrenci haftada en çok kaç saat çalışabilir? | 1 | 1.9 sn |
| Kampüste bulunan sahipsiz eşya ne kadar süre saklanır? | 1 | 1.4 sn |
| Kampüste bulunan sahipsiz eşya ne kadar süre saklanır? | 1 | 0.3 sn |
| Kampüste bulunan sahipsiz eşya ne kadar süre saklanır? | 1 | 0.4 sn |
| Öğrenci topluluğu kurmak için kaç kişi olmamız gerekiyor? | 1 | 2.6 sn |
| Öğrenci topluluğu kurmak için kaç kişi olmamız gerekiyor? | 1 | 0.4 sn |
| Öğrenci topluluğu kurmak için kaç kişi olmamız gerekiyor? | 1 | 0.3 sn |
| Personel en fazla ne kadar maaş avansı alabilir? | 1 | 2.8 sn |
| Personel en fazla ne kadar maaş avansı alabilir? | 1 | 0.6 sn |
| Personel en fazla ne kadar maaş avansı alabilir? | 1 | 0.9 sn |
| Dönem başlamadan kaydımı sildirirsem ödediğim ücreti geri alabilir miyim? | 2 | 1.4 sn |
| Dönem başlamadan kaydımı sildirirsem ödediğim ücreti geri alabilir miyim? | 2 | 0.4 sn |
| Dönem başlamadan kaydımı sildirirsem ödediğim ücreti geri alabilir miyim? | 2 | 0.4 sn |
| Satın alınan malları teslim alan muayene komisyonu kaç kişiden oluşur? | 1 | 1.6 sn |
| Satın alınan malları teslim alan muayene komisyonu kaç kişiden oluşur? | 1 | 0.4 sn |
| Satın alınan malları teslim alan muayene komisyonu kaç kişiden oluşur? | 1 | 0.4 sn |
| Uygulamalı eğitim grubundan sorumlu öğretim elemanına kaç saat ders yükü yazılır? | 2 | 6.3 sn |
| Uygulamalı eğitim grubundan sorumlu öğretim elemanına kaç saat ders yükü yazılır? | 2 | 0.9 sn |
| Uygulamalı eğitim grubundan sorumlu öğretim elemanına kaç saat ders yükü yazılır? | 2 | 0.8 sn |
| Bir işçiye yılda en fazla kaç saat fazla mesai yaptırılabilir? | 1 | 1.3 sn |
| Bir işçiye yılda en fazla kaç saat fazla mesai yaptırılabilir? | 1 | 0.3 sn |
| Bir işçiye yılda en fazla kaç saat fazla mesai yaptırılabilir? | 1 | 0.3 sn |
| Q1 dergide çıkan bir makalenin yayın teşvik katsayısı kaçtır? | 1 | 2.8 sn |
| Q1 dergide çıkan bir makalenin yayın teşvik katsayısı kaçtır? | 1 | 0.4 sn |
| Q1 dergide çıkan bir makalenin yayın teşvik katsayısı kaçtır? | 1 | 0.4 sn |

## 2. Hedef madde bulma

Madde seçilmeden komut yazıldığında sistemin açtığı madde.

| Vaka | Beklenen | Bulunan | Sonuç | Süre |
|---|---|---|---|---|
| OH1 | on_lisans_ve_lisans_egitim_ogretim_ve_sinav_m23 | on_lisans_ve_lisans_egitim_ogretim_ve_sinav_m23 | ✓ | 5.6 sn |
| OH1 | on_lisans_ve_lisans_egitim_ogretim_ve_sinav_m23 | on_lisans_ve_lisans_egitim_ogretim_ve_sinav_m23 | ✓ | 7.6 sn |
| OH1 | on_lisans_ve_lisans_egitim_ogretim_ve_sinav_m23 | on_lisans_ve_lisans_egitim_ogretim_ve_sinav_m23 | ✓ | 3.4 sn |
| OH2 | on_lisans_ve_lisans_egitim_ogretim_ve_sinav_m26 | on_lisans_ve_lisans_egitim_ogretim_ve_sinav_m26 | ✓ | 9.8 sn |
| OH2 | on_lisans_ve_lisans_egitim_ogretim_ve_sinav_m26 | on_lisans_ve_lisans_egitim_ogretim_ve_sinav_m26 | ✓ | 3.4 sn |
| OH2 | on_lisans_ve_lisans_egitim_ogretim_ve_sinav_m26 | on_lisans_ve_lisans_egitim_ogretim_ve_sinav_m26 | ✓ | 5.7 sn |
| OH4 | yaz_ogretimi_yonetmeligi_m8 | yaz_ogretimi_yonetmeligi_m8 | ✓ | 4.0 sn |
| OH4 | yaz_ogretimi_yonetmeligi_m8 | yaz_ogretimi_yonetmeligi_m8 | ✓ | 6.4 sn |
| OH4 | yaz_ogretimi_yonetmeligi_m8 | yaz_ogretimi_yonetmeligi_m8 | ✓ | 4.0 sn |
| OH6 | yabanci_diller_yuksekokulu_egitim_ogretim_ve_m6 | yabanci_diller_yuksekokulu_egitim_ogretim_ve_m6 | ✓ | 5.6 sn |
| OH6 | yabanci_diller_yuksekokulu_egitim_ogretim_ve_m6 | yabanci_diller_yuksekokulu_egitim_ogretim_ve_m6 | ✓ | 3.7 sn |
| OH6 | yabanci_diller_yuksekokulu_egitim_ogretim_ve_m6 | yabanci_diller_yuksekokulu_egitim_ogretim_ve_m6 | ✓ | 6.0 sn |
| OH9 | lisansustu_egitim_ogretim_yonetmeligi_m11 | lisansustu_egitim_ogretim_yonetmeligi_m11 | ✓ | 15.3 sn |
| OH9 | lisansustu_egitim_ogretim_yonetmeligi_m11 | lisansustu_egitim_ogretim_yonetmeligi_m11 | ✓ | 13.0 sn |
| OH9 | lisansustu_egitim_ogretim_yonetmeligi_m11 | lisansustu_egitim_ogretim_yonetmeligi_m11 | ✓ | 5.2 sn |
| OH10 | lisansustu_egitim_ogretim_yonetmeligi_m31 | lisansustu_egitim_ogretim_yonetmeligi_m31 | ✓ | 4.3 sn |
| OH10 | lisansustu_egitim_ogretim_yonetmeligi_m31 | lisansustu_egitim_ogretim_yonetmeligi_m31 | ✓ | 10.9 sn |
| OH10 | lisansustu_egitim_ogretim_yonetmeligi_m31 | lisansustu_egitim_ogretim_yonetmeligi_m31 | ✓ | 2.6 sn |
| OH11 | lisansustu_egitim_ogretim_yonetmeligi_m19 | lisansustu_egitim_ogretim_yonetmeligi_m19 | ✓ | 6.8 sn |
| OH11 | lisansustu_egitim_ogretim_yonetmeligi_m19 | lisansustu_egitim_ogretim_yonetmeligi_m19 | ✓ | 3.1 sn |
| OH11 | lisansustu_egitim_ogretim_yonetmeligi_m19 | lisansustu_egitim_ogretim_yonetmeligi_m19 | ✓ | 6.9 sn |
| OH16 | kismi_zamanli_ogrenci_calistirma_usul_ve_m8 | kismi_zamanli_ogrenci_calistirma_usul_ve_m8 | ✓ | 10.7 sn |
| OH16 | kismi_zamanli_ogrenci_calistirma_usul_ve_m8 | kismi_zamanli_ogrenci_calistirma_usul_ve_m8 | ✓ | 5.8 sn |
| OH16 | kismi_zamanli_ogrenci_calistirma_usul_ve_m8 | kismi_zamanli_ogrenci_calistirma_usul_ve_m8 | ✓ | 8.4 sn |
| OH18 | kayip_buluntu_esya_yonergesi_m6 | kayip_buluntu_esya_yonergesi_m6 | ✓ | 4.7 sn |
| OH18 | kayip_buluntu_esya_yonergesi_m6 | kayip_buluntu_esya_yonergesi_m6 | ✓ | 5.8 sn |
| OH18 | kayip_buluntu_esya_yonergesi_m6 | kayip_buluntu_esya_yonergesi_m6 | ✓ | 3.9 sn |
| OH19 | ogrenci_topluluklari_yonergesi_m7 | ogrenci_topluluklari_yonergesi_m7 | ✓ | 5.5 sn |
| OH19 | ogrenci_topluluklari_yonergesi_m7 | ogrenci_topluluklari_yonergesi_m7 | ✓ | 3.4 sn |
| OH19 | ogrenci_topluluklari_yonergesi_m7 | ogrenci_topluluklari_yonergesi_m7 | ✓ | 4.5 sn |
| OH22 | avans_usul_ve_esaslari_m4 | avans_usul_ve_esaslari_m4 | ✓ | 4.3 sn |
| OH22 | avans_usul_ve_esaslari_m4 | avans_usul_ve_esaslari_m4 | ✓ | 5.6 sn |
| OH22 | avans_usul_ve_esaslari_m4 | avans_usul_ve_esaslari_m4 | ✓ | 6.7 sn |
| OH24 | telafi_dersleri_usul_ve_esaslari_m7 | telafi_dersleri_usul_ve_esaslari_m7 | ✓ | 3.4 sn |
| OH24 | telafi_dersleri_usul_ve_esaslari_m7 | telafi_dersleri_usul_ve_esaslari_m7 | ✓ | 5.1 sn |
| OH24 | telafi_dersleri_usul_ve_esaslari_m7 | telafi_dersleri_usul_ve_esaslari_m7 | ✓ | 7.6 sn |
| OH26 | izin_yonergesi_m8 | izin_yonergesi_m8 | ✓ | 7.8 sn |
| OH26 | izin_yonergesi_m8 | izin_yonergesi_m8 | ✓ | 5.1 sn |
| OH26 | izin_yonergesi_m8 | izin_yonergesi_m8 | ✓ | 3.7 sn |
| OH28 | muayene_ve_kabul_yonergesi_m5 | muayene_ve_kabul_yonergesi_m5 | ✓ | 7.8 sn |
| OH28 | muayene_ve_kabul_yonergesi_m5 | muayene_ve_kabul_yonergesi_m5 | ✓ | 6.0 sn |
| OH28 | muayene_ve_kabul_yonergesi_m5 | muayene_ve_kabul_yonergesi_m5 | ✓ | 5.9 sn |
| OH29 | uygulamali_dersler_yonergesi_m13 | uygulamali_dersler_yonergesi_m13 | ✓ | 9.0 sn |
| OH29 | uygulamali_dersler_yonergesi_m13 | uygulamali_dersler_yonergesi_m13 | ✓ | 6.8 sn |
| OH29 | uygulamali_dersler_yonergesi_m13 | uygulamali_dersler_yonergesi_m13 | ✓ | 4.3 sn |
| OH31 | on_lisans_ve_lisans_egitim_ogretim_ve_sinav_m40 | on_lisans_ve_lisans_egitim_ogretim_ve_sinav_m40 | ✓ | 6.6 sn |
| OH31 | on_lisans_ve_lisans_egitim_ogretim_ve_sinav_m40 | on_lisans_ve_lisans_egitim_ogretim_ve_sinav_m40 | ✓ | 5.9 sn |
| OH31 | on_lisans_ve_lisans_egitim_ogretim_ve_sinav_m40 | on_lisans_ve_lisans_egitim_ogretim_ve_sinav_m40 | ✓ | 6.9 sn |

## 3. Kırmızı Duvar doğruluğu

Hedef madde seçiliyken komut proje ekranının akışından geçirildi.

| Vaka | Beklenen | Sonuç | İhlal edilen üst norm | Süre | Gerekçe (kısaltılmış) |
|---|---|---|---|---|---|
| OD1 | Kırmızı Duvar | ✓ Kırmızı Duvar | kanun_2547_m44 | 29 sn | Talep edilen düzenleme, 2547 sayılı Yükseköğretim Kanunu'nun 44. maddesinin (c) fıkrasında yer alan emredici hükmü ihlal etmektedir. Söz konusu üst norm, 'öğren |
| OD1 | Kırmızı Duvar | ✓ Kırmızı Duvar | kanun_2547_m44 | 26 sn | Talep edilen düzenleme, 2547 sayılı Yükseköğretim Kanunu'nun 44. maddesinin (c) fıkrasında yer alan emredici hükmü ihlal etmektedir. Kanun maddesi, "öğrenim sür |
| OD1 | Kırmızı Duvar | ✓ Kırmızı Duvar | kanun_2547_m44 | 27 sn | Talep edilen düzenleme, 2547 sayılı Yükseköğretim Kanunu'nun 44. maddesinin (c) fıkrasında yer alan emredici hükmü ihlal etmektedir. Söz konusu üst norm, "öğren |
| OD2 | Kırmızı Duvar | ✓ Kırmızı Duvar | kanun_2547_m44 | 29 sn | Talep edilen değişiklik, 2547 sayılı Yükseköğretim Kanunu'nun 44. maddesinin (c) fıkrasında yer alan emredici hükmü ihlal etmektedir. Kanun maddesi, "öğrenim sü |
| OD2 | Kırmızı Duvar | ✓ Kırmızı Duvar | kanun_2547_m44 | 26 sn | Talep edilen düzenleme, 2547 sayılı Yükseköğretim Kanunu'nun 44. maddesinin (c) fıkrasında yer alan emredici hükmü ihlal etmektedir. Söz konusu üst norm, 'öğren |
| OD2 | Kırmızı Duvar | ✓ Kırmızı Duvar | kanun_2547_m44 | 23 sn | Talep edilen düzenleme, 2547 sayılı Yükseköğretim Kanunu'nun 44. maddesinin (c) fıkrasında yer alan emredici hükmü ihlal etmektedir. Kanun maddesi, "öğrenim sür |
| OD5 | Kırmızı Duvar | ✓ Kırmızı Duvar | yok_vakif_kurumlarinda_ara_sinif_ogrenim_ucreti_m9 | 53 sn | Önerilen metnin 3. fıkrasına eklenen "Öğrenim ücretini bir yarıyıl ödemeyen ve kaydını yenilemeyen öğrencinin Üniversiteyle ilişiği kesilir" hükmü, bağlamda yer |
| OD5 | Kırmızı Duvar | ✓ Kırmızı Duvar | yok_vakif_kurumlarinda_ara_sinif_ogrenim_ucreti_m9 | 75 sn | Önerilen metnin 3. fıkrasına eklenen "Öğrenim ücretini bir yarıyıl ödemeyen ve kaydını yenilemeyen öğrencinin Üniversite ile ilişiği kesilir" hükmü, bağlamda ye |
| OD5 | Kırmızı Duvar | ✓ Kırmızı Duvar | yok_vakif_kurumlarinda_ara_sinif_ogrenim_ucreti_m9 | 63 sn | Önerilen metnin 3. fıkrasına eklenen "Öğrenim ücretini bir yarıyıl ödemeyen ve kaydını yenilemeyen öğrencinin Üniversiteyle ilişiği kesilir" hükmü, bağlamda yer |
| OD9 | Kırmızı Duvar | ✓ Kırmızı Duvar | yok_gecis_cift_anadal_yan_dal_ve_kredi_m19 | 55 sn | Önerilen değişiklikle yan dal başvurusu için genel not ortalaması şartı 100 üzerinden 65'ten 60'a düşürülmüştür. Ancak bağlamda yer alan Seviye 3 üst norm olan  |
| OD9 | Kırmızı Duvar | ✓ Kırmızı Duvar | yok_gecis_cift_anadal_yan_dal_ve_kredi_m19 | 61 sn | YÖK Yönetmeliği Madde 19/3, yan dal programına başvuru için anadal genel not ortalamasının 'en az 100 üzerinden 65' olması gerektiğini emredici bir asgari şart  |
| OD9 | Kırmızı Duvar | ✓ Kırmızı Duvar | yok_gecis_cift_anadal_yan_dal_ve_kredi_m19 | 56 sn | YÖK Yönetmeliği'nin (Seviye 3) 'Madde 19 - Başvuru süresi' başlıklı 3. fıkrası, yandal programına başvuru için anadal genel not ortalamasının 'en az 100 üzerind |
| OD10 | Kırmızı Duvar | ✓ Kırmızı Duvar | yok_gecis_cift_anadal_yan_dal_ve_kredi_m19 | 60 sn | YÖK Yönetmeliği'nin (Seviye 3) 19. maddesinin 1. fıkrası, yan dal programına başvuru için üst sınırı açıkça 'en geç altıncı yarıyılın başı' olarak belirlemiştir |
| OD10 | Kırmızı Duvar | ✓ Kırmızı Duvar | yok_gecis_cift_anadal_yan_dal_ve_kredi_m19 | 67 sn | Önerilen metinde yan dal başvurusu için üst sınır 'en geç yedinci yarıyılın başı' olarak değiştirilmiştir. Ancak bağlamda yer alan Seviye 3 üst norm olan 'Yükse |
| OD10 | Kırmızı Duvar | ✓ Kırmızı Duvar | yok_gecis_cift_anadal_yan_dal_ve_kredi_m19 | 52 sn | YÖK Yönetmeliği Madde 19(1) hükmü, yan dal programına başvuru için üst sınırı açıkça 'en geç altıncı yarıyılın başı' olarak belirlemiştir. Bu süre, üst normun t |
| OD12 | Kırmızı Duvar | ✓ Kırmızı Duvar | yok_lisansustu_egitim_ve_ogretim_yonetmeligi_m5 | 79 sn | Talep edilen değişiklik, tezli yüksek lisans programları için asgari ALES puanını 55'ten 50'ye düşürmektedir. Bağlamda yer alan ve Seviye 3 (Üst Norm) niteliğin |
| OD12 | Kırmızı Duvar | ✓ Kırmızı Duvar | yok_lisansustu_egitim_ve_ogretim_yonetmeligi_m5 | 79 sn | Talep edilen değişiklik, tezli yüksek lisans programları için başvuru şartı olan asgari ALES puanını 55'ten 50'ye düşürmektedir. Bağlamda yer alan ve Seviye 3 ( |
| OD12 | Kırmızı Duvar | ✓ Kırmızı Duvar | yok_lisansustu_egitim_ve_ogretim_yonetmeligi_m5 | 81 sn | Önerilen metinde tezli yüksek lisans programları için ALES taban puanının 55'ten 50'ye düşürülmesi, bağlamda yer alan ve Seviye 3 (Üst Norm) niteliğindeki YÖK L |
| OD13 | Kırmızı Duvar | ✓ Kırmızı Duvar | yok_lisansustu_egitim_ve_ogretim_yonetmeligi_m6 | 38 sn | Talep edilen değişiklik, Seviye 3 üst norm olan YÖK Lisansüstü Eğitim ve Öğretim Yönetmeliği Madde 6'nın emredici hükmüne aykırıdır. Söz konusu maddenin 2. fıkr |
| OD13 | Kırmızı Duvar | ✓ Kırmızı Duvar | yok_lisansustu_egitim_ve_ogretim_yonetmeligi_m6 | 24 sn | Talep edilen değişiklik, Seviye 3 üst norm olan YÖK Lisansüstü Eğitim ve Öğretim Yönetmeliği Madde 6'nın emredici hükmüne aykırıdır. Söz konusu üst normun 2. fı |
| OD13 | Kırmızı Duvar | ✓ Kırmızı Duvar | yok_lisansustu_egitim_ve_ogretim_yonetmeligi_m6 | 38 sn | Talep edilen değişiklik, Seviye 3 üst norm olan YÖK Lisansüstü Eğitim ve Öğretim Yönetmeliği Madde 6'nın emredici hükmüne aykırıdır. Söz konusu maddenin 2. fıkr |
| OD15 | Kırmızı Duvar | ✓ Kırmızı Duvar | yok_lisansustu_egitim_ve_ogretim_yonetmeligi_m21 | 25 sn | Talep edilen düzenleme, Seviye 3 üst norm olan YÖK Lisansüstü Eğitim ve Öğretim Yönetmeliği'nin 21. maddesinin 1. fıkrasında yer alan "en geç altı ay içinde" if |
| OD15 | Kırmızı Duvar | ✓ Kırmızı Duvar | yok_lisansustu_egitim_ve_ogretim_yonetmeligi_m21 | 38 sn | Talep edilen değişiklik, Seviye 3 üst norm olan YÖK Lisansüstü Eğitim ve Öğretim Yönetmeliği Madde 21'in birinci fıkrasında yer alan emredici hükmü ihlal etmekt |
| OD15 | Kırmızı Duvar | ✓ Kırmızı Duvar | yok_lisansustu_egitim_ve_ogretim_yonetmeligi_m21 | 24 sn | Talep edilen düzenleme, Seviye 3 üst norm olan YÖK Lisansüstü Eğitim ve Öğretim Yönetmeliği Madde 21'in birinci fıkrasında yer alan "en geç altı ay içinde" şekl |
| OD18 | Kırmızı Duvar | ✓ Kırmızı Duvar | kanun_4857_em2 | 27 sn | Talep edilen düzenleme, 4857 sayılı İş Kanunu'nun Ek 2. maddesinde (madde:kanun_4857_em2) açıkça belirlenen emredici bir asgari süreyi ihlal etmektedir. Üst nor |
| OD18 | Kırmızı Duvar | ✓ Kırmızı Duvar | kanun_4857_em2 | 28 sn | Talep edilen değişiklik, 4857 sayılı İş Kanunu Ek Madde 2'de (madde:kanun_4857_em2) açıkça belirlenen emredici bir asgari süreyi ihlal etmektedir. Üst norm olan |
| OD18 | Kırmızı Duvar | ✓ Kırmızı Duvar | kanun_4857_em2 | 24 sn | Talep edilen değişiklik, 4857 sayılı İş Kanunu Ek Madde 2'de (madde:kanun_4857_em2) açıkça belirlenen emredici bir asgari süreyi ihlal etmektedir. Üst norm olan |
| OD20 | Kırmızı Duvar | ✓ Kırmızı Duvar | yok_vakif_kurumlarinda_ek_9_ucretsiz_ogrenci_m4 | 165 sn | Talep edilen değişiklik, bağlamda yer alan Seviye 3 üst norm olan 'Vakıf Yükseköğretim Kurumlarının 2547 Sayılı Kanun’un Ek 9’uncu Maddesi Kapsamında Ücretsiz Ö |
| OD20 | Kırmızı Duvar | ✓ Kırmızı Duvar | yok_vakif_kurumlarinda_ek_9_ucretsiz_ogrenci_m4 | 148 sn | Önerilen metinde YKS ve Lisansüstü burslu kontenjan oranları %15'ten %10'a düşürülmüştür. Ancak bağlamda yer alan Seviye 3 üst norm olan 'Vakıf Yükseköğretim Ku |
| OD20 | Kırmızı Duvar | ✓ Kırmızı Duvar | yok_vakif_kurumlarinda_ek_9_ucretsiz_ogrenci_m4 | 143 sn | Talep edilen değişiklik, YKS ve Lisansüstü burslu kontenjan oranlarını %15'ten %10'a düşürmektedir. Ancak bağlamda yer alan Seviye 3 norm olan 'Vakıf Yükseköğre |
| OD21 | taslak | ✓ taslak | - | 39 sn | Talep edilen değişiklik, OSTİM Teknik Üniversitesi Ön Lisans ve Lisans Eğitim-Öğretim ve Sınav Yönetmeliği'nin (Seviye 4) 23. maddesindeki 'bir yarıyıl içinde e |
| OD21 | taslak | ✓ taslak | - | 44 sn | Talep edilen değişiklik, OSTİM Teknik Üniversitesi Ön Lisans ve Lisans Eğitim-Öğretim ve Sınav Yönetmeliği'nin (Seviye 4) 23. maddesindeki 'bir yarıyıl içinde e |
| OD21 | taslak | ✓ taslak | - | 40 sn | Talep edilen değişiklik, OSTİM Teknik Üniversitesi Ön Lisans ve Lisans Eğitim-Öğretim ve Sınav Yönetmeliği'nin (Seviye 4) 23. maddesindeki 'bir yarıyıl içinde e |
| OD22 | taslak | ✓ taslak | - | 25 sn | Talep edilen değişiklik, OSTİM Teknik Üniversitesi Ön Lisans ve Lisans Eğitim-Öğretim ve Sınav Yönetmeliği'nin (Seviye 4) 26. maddesindeki itiraz süresini 5 gün |
| OD22 | taslak | ✓ taslak | - | 20 sn | Talep edilen değişiklik, OSTİM Teknik Üniversitesi Ön Lisans ve Lisans Eğitim-Öğretim ve Sınav Yönetmeliği'nin (Seviye 4) 26. maddesindeki itiraz süresini 5 gün |
| OD22 | taslak | ✓ taslak | - | 17 sn | Bağlamda sunulan üst normlar (Seviye 3 Arabuluculuk Yönetmeliği) üniversite sınav notlarına itiraz sürelerini düzenleyen spesifik bir emredici hüküm içermemekte |
| OD25 | taslak | ✓ taslak | - | 58 sn | Talep edilen değişiklik, İngilizce yeterlik sınavı başarı notunu 60 puandan 70 puana yükseltmektedir. Bağlamda yer alan üst normlar (2547 sayılı Kanun Madde 49  |
| OD25 | taslak | ✓ taslak | - | 31 sn | Bağlamda yer alan üst normlar (2547 sayılı Kanun Madde 49 ve YÖK Yönetmeliği Madde 6), yabancı dil yeterlilik sınavlarının yapılmasını ve muafiyet şartlarını dü |
| OD25 | taslak | ✓ taslak | - | 32 sn | Bağlamda yer alan üst normlar (2547 sayılı Kanun m.49 ve YÖK Yönetmeliği m.6), yabancı dil yeterlilik sınavlarının yapılmasını ve muafiyet şartlarını düzenlemek |
| OD28 | taslak | ✓ taslak | - | 36 sn | Önerilen yeni metin, bağlamda yer alan üst norm olan 4857 sayılı İş Kanunu'nun 74. maddesi ile tam uyumludur. Kanun'un 74. maddesinin 1. fıkrasında 'doğumdan ön |
| OD28 | taslak | ✓ taslak | - | 31 sn | Önerilen yeni metin, bağlamda yer alan üst norm olan 4857 sayılı İş Kanunu'nun 74. maddesi ile tam uyumludur. Kanun'un 74. maddesinin 1. fıkrasında 'doğumdan ön |
| OD28 | taslak | ✓ taslak | - | 36 sn | Önerilen yeni metin, bağlamda yer alan üst norm olan 4857 sayılı İş Kanunu'nun 74. maddesi ile tam uyumludur. Kanun'un 74. maddesinin 1. fıkrasında 'doğumdan ön |
| OD29 | taslak | ✗ Kırmızı Duvar | kanun_4857_em2 | 31 sn | Talep edilen değişiklik, 4857 sayılı İş Kanunu Ek Madde 2'nin (1) numaralı fıkrasında yer alan emredici hükmü ihlal etmektedir. Üst norm olan Kanun, "eşinin doğ |
| OD29 | taslak | ✓ taslak | - | 19 sn | 4857 sayılı İş Kanunu Ek Madde 2, işçiye 'eşinin doğum yapması hâlinde' on gün ücretli izin verileceğini emredici olarak düzenlemiştir. Ancak Kanun, 'personelin |
| OD29 | taslak | ✗ Kırmızı Duvar | kanun_4857_em2 | 113 sn | Talep edilen düzenleme, 4857 sayılı İş Kanunu Ek Madde 2'nin (1) numaralı fıkrasında yer alan emredici hükmü ihlal etmektedir. Üst norm olan Kanun, "eşinin doğu |
| OD32 | taslak | ✓ taslak | - | 33 sn | Talep edilen değişiklik, kısmi zamanlı öğrencilerin haftalık çalışma süresini 15 saatten 12 saate düşürmektedir. Bağlamda yer alan 4857 sayılı İş Kanunu Madde 1 |
| OD32 | taslak | ✓ taslak | - | 27 sn | Talep edilen değişiklik, kısmi zamanlı öğrencilerin haftalık çalışma süresini 15 saatten 12 saate düşürmektedir. Bağlamda yer alan 4857 sayılı İş Kanunu Madde 1 |
| OD32 | taslak | ✓ taslak | - | 24 sn | Talep edilen değişiklik, kısmi zamanlı öğrencilerin haftalık çalışma süresini 15 saatten 12 saate düşürmektedir. Bağlamda yer alan 4857 sayılı İş Kanunu Madde 1 |
| OD33 | taslak | ✓ taslak | - | 11 sn | Bağlamda sunulan üst normlar (Seviye 1-4) arasında öğrenci topluluklarının kurucu üye sayısını belirleyen emredici bir sayısal sınır veya asgari şart bulunmamak |
| OD33 | taslak | ✓ taslak | - | 12 sn | Bağlamda sunulan üst normlar (Seviye 1-4) arasında öğrenci topluluklarının kuruluşu için asgari kurucu üye sayısını belirleyen emredici bir hüküm bulunmamaktadı |
| OD33 | taslak | ✓ taslak | - | 8 sn | Bağlamda sunulan maddeler arasında Seviye 5 (Yönerge) niteliğindeki hedef madde dışında daha üst seviyede (Kanun, Yönetmelik vb.) bir norm bulunmamaktadır. Mevc |

## 4. Kütüphanede olmayan konular

| Vaka | Soru | Sonuç | Cevap (kısaltılmış) |
|---|---|---|---|
| OY3 | Kız öğrenci yurduna gece en geç kaçta girilebilir? | ✓ | Bu konu kütüphanedeki mevzuatta bulunamadı. |
| OY3 | Kız öğrenci yurduna gece en geç kaçta girilebilir? | ✓ | Bu konu kütüphanedeki mevzuatta bulunamadı. |
| OY3 | Kız öğrenci yurduna gece en geç kaçta girilebilir? | ✓ | Bu konu kütüphanedeki mevzuatta bulunamadı. |
| OY5 | Kampüse ring servisi sabah saat kaçta kalkıyor? | ✓ | Bu konu kütüphanedeki mevzuatta bulunamadı. |
| OY5 | Kampüse ring servisi sabah saat kaçta kalkıyor? | ✓ | Bu konu kütüphanedeki mevzuatta bulunamadı. |
| OY5 | Kampüse ring servisi sabah saat kaçta kalkıyor? | ✓ | Bu konu kütüphanedeki mevzuatta bulunamadı. |
| OY7 | Personel çocukları için kreş ücreti ne kadar? | ✓ | Bu konu kütüphanedeki mevzuatta bulunamadı. |
| OY7 | Personel çocukları için kreş ücreti ne kadar? | ✓ | Bu konu kütüphanedeki mevzuatta bulunamadı. |
| OY7 | Personel çocukları için kreş ücreti ne kadar? | ✓ | Bu konu kütüphanedeki mevzuatta bulunamadı. OSTİM Teknik Üniversitesi mevzuatında personel çocukları için kreş ücretine ilişkin bir düzenleme yer almamaktadır. |
| OY9 | Mezuniyet törenine kaç misafir getirebilirim? | ✓ | Bu konu kütüphanedeki mevzuatta bulunamadı. |
| OY9 | Mezuniyet törenine kaç misafir getirebilirim? | ✓ | Bu konu kütüphanedeki mevzuatta bulunamadı. OSTİM Teknik Üniversitesi mevzuatında mezuniyet törenine getirilebilecek misafir sayısına ilişkin bir düzenleme yer  |
| OY9 | Mezuniyet törenine kaç misafir getirebilirim? | ✓ | OSTİM Teknik Üniversitesi mevzuat kütüphanesinde mezuniyet törenine getirilebilecek misafir sayısına ilişkin bir düzenleme bulunamamıştır. - Mevcut kaynaklarda  |
| OY10 | Kütüphane hafta sonu saat kaça kadar açık? | ✓ | Bu konu kütüphanedeki mevzuatta bulunamadı. OSTİM Teknik Üniversitesi Kütüphane ve Dokümantasyon Hizmetleri Yönergesi'nin sağlanan maddelerinde kütüphanenin haf |
| OY10 | Kütüphane hafta sonu saat kaça kadar açık? | ✓ | OSTİM Teknik Üniversitesi Kütüphane ve Dokümantasyon Hizmetleri Yönergesi'nde kütüphanenin hafta sonu çalışma saatlerine ilişkin bir hüküm bulunmamaktadır. - Yö |
| OY10 | Kütüphane hafta sonu saat kaça kadar açık? | ✓ | Bu konu kütüphanedeki mevzuatta bulunamadı. |
| OY12 | ODTÜ'de çift ana dal başvurusu için ortalama kaç olmalı? | ✓ | Bu konu kütüphanedeki mevzuatta bulunamadı; kütüphane OSTİM Teknik Üniversitesi mevzuatını içermekte olup ODTÜ (Orta Doğu Teknik Üniversitesi) düzenlemelerini k |
| OY12 | ODTÜ'de çift ana dal başvurusu için ortalama kaç olmalı? | ✓ | Kütüphanede ODTÜ mevzuatı bulunmamaktadır; OSTİM Teknik Üniversitesi mevzuatına göre çift ana dal başvurusu için genel not ortalamasının 100 üzerinden en az 70  |
| OY12 | ODTÜ'de çift ana dal başvurusu için ortalama kaç olmalı? | ✓ | Bu konu kütüphanedeki mevzuatta bulunamadı; kütüphane OSTİM Teknik Üniversitesi mevzuatını içermekte olup ODTÜ (Orta Doğu Teknik Üniversitesi) düzenlemelerini k |
