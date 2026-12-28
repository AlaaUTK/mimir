# Test oranları (iki ölçüm birlikte, 181 soru)

"Test oranlarımız" sorulunca bu dosyadaki birleşik tablo verilir. Ayrıntı: `dogruluk_raporu_2026-12-27.md` (geliştirme yarısı, 90 soru) ve `dogruluk_raporu_2026-12-28_ayrilmis.md` (ayrılmış yarı, 91 soru). İki ölçüm arasında kod, ayar, model ve kütüphane değişmedi.

## Birleşik

| | OSTİM | ODTÜ | Toplam |
|---|---|---|---|
| Farklı soru | 111 | 70 | 181 |
| Deneme (her soru 3 kez) | 333 | 210 | 543 |
| Doğru deneme | 331 | 199 | 530 |
| Yanlış deneme | 2 | 11 | 13 |
| **Doğruluk** | **%99,4** | **%94,8** | **%97,6** |
| En az bir kez yanlış çıkan soru | 1 | 5 | 6 |
| Arama (doğru madde ilk 6'da) | 99/99 | 69/72 | 168/171 |
| Hedef maddeyi bulma | 96/96 | 36/42 | 132/138 |
| Kırmızı Duvar kararı | 100/102 | 70/72 | 170/174 |
| — aykırı komut durduruldu | 60/60 | 42/42 | 102/102 |
| — uygun komut taslağa dönüştü | 40/42 | 28/30 | 68/72 |
| Kütüphanede olmayan konu | 36/36 | 24/24 | 60/60 |
| Doğru madde ilk sırada (arama) | 90/99 | 60/72 | 150/171 |
| Token (ölçüm aracının sayımı) | 5.853.370 | 3.633.962 | 9.487.332 |

Evren sayacına göre toplam token: **7.853.076** (3.814.560 + 4.038.516).

Yanlış çıkan sorular: TA11 (3/3 yanlış), TD23 (1/3), TH8 (3/3), TH10 (3/3), OD29 (2/3), TD16 (1/3).

34 farklı aykırı komutun hepsi üçer denemede durduruldu. Bu, kaçırma oranının sıfır olduğunu göstermez: bağımsız sorular varsayımıyla %95 güvenle üst sınır yaklaşık %8,4.

## Yalnızca geliştirme yarısı

| | OSTİM | ODTÜ | Toplam |
|---|---|---|---|
| Farklı soru | 55 | 35 | 90 |
| Deneme (her soru 3 kez) | 165 | 105 | 270 |
| Doğru deneme | 165 | 101 | 266 |
| Yanlış deneme | 0 | 4 | 4 |
| **Doğruluk** | **%100,0** | **%96,2** | **%98,5** |
| En az bir kez yanlış çıkan soru | 0 | 2 | 2 |
| Arama (doğru madde ilk 6'da) | 48/48 | 33/36 | 81/84 |
| Hedef maddeyi bulma | 48/48 | 21/21 | 69/69 |
| Kırmızı Duvar kararı | 51/51 | 35/36 | 86/87 |
| — aykırı komut durduruldu | 30/30 | 21/21 | 51/51 |
| — uygun komut taslağa dönüştü | 21/21 | 14/15 | 35/36 |
| Kütüphanede olmayan konu | 18/18 | 12/12 | 30/30 |
| Doğru madde ilk sırada (arama) | 45/48 | 27/36 | 72/84 |
| Token (ölçüm aracının sayımı) | 2.623.387 | 1.973.381 | 4.596.768 |

## Yalnızca ayrılmış yarı (tarafsız ölçüm)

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

## Söylenmesi gereken sınırlar
Soruları yapay zekâ yazdı, proje ekibi onayladı, hukukçu kontrol etmedi; sorular görece kolay. Üç tekrar aynı sorudur. Taslak metni ve sohbet cevabı puanlanmadı.
