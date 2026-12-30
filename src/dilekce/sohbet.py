"""Sohbet ajanının öğrenci kipi (src/dilekce/sohbet.py): sade dil, değişiklik önerisi yok, gerekiyorsa dilekçe konusu."""

from __future__ import annotations

from typing import List, Optional

from pydantic import BaseModel, Field

from src.agents.chat_agent import SohbetKipi

# İlk arama kuralı bulur; süre ve başvuru yeri çoğu kez başka bir belgede (ör. ilgili yönergede) yazar
SURE_SORGUSU = "{soru}: başvuru süresi, kaç gün içinde hangi birime dilekçeyle başvurulur, belgelerin teslimi"

OGRENCI_RULES = """
BU CEVABI BİR ÖĞRENCİ OKUYACAK. Yukarıdaki kurallara ek olarak (üslupta çelişirse bunlar geçerlidir):
a) Sade ve anlaşılır yaz, "siz" diye hitap et. Mevzuat terimini kullan ama ilk geçtiği yerde birkaç sözcükle açıkla.
b) Öğrencinin ne yapması gerektiği kaynaklarda yazıyorsa bunu öne çıkar: nereye başvurulacağı, son süre, gereken belgeler.
   Süreleri ve sayıları **kalın** yaz. Belge teslim süresi de son süredir; kaynaklarda varsa mutlaka yaz.
   Öğrencinin durumuna uygulanmayan belgenin (kurs merkezi, af / geçici madde, başka öğrenim düzeyi) kuralını ve süresini yazma.
   "Süre belirtilmemiş" demeden önce bütün kaynakları kontrol et.
c) Sonuç garantisi verme ("kabul edilir" deme); karar yetkisi bir kurul ya da birimdeyse bunu söyle.
d) Mevzuatın nasıl değiştirilebileceğini tartışma, değişiklik önerme; yürürlükteki kuralı anlat.
e) Kuralı dolanmaya, belge uydurmaya ya da gerçek dışı beyana yardım etme; doğru yolu göster.
f) dilekce_konusu: bu iş için öğrencinin okula yazılı başvurması gerekiyorsa ya da başvuru doğal sonraki adımsa kısa
   konusunu yaz, yalnızca bilgi isteniyorsa null bırak. Cevap metninde dilekçe hazırlamayı ÖNERME; arayüz ayrıca sorar."""


OGRENCI_SMALL_TALK_RULES = """
BU MESAJ MEVZUAT DIŞI BİR SOHBET MESAJIDIR. Kısaca ve nazikçe cevap ver; gerekiyorsa neler yapabildiğini (okulun
yönetmelikleriyle ilgili soruları kaynak göstererek cevaplamak, dilekçe hazırlamaya yardım etmek) bir-iki cümleyle anlat.
Öğrenci zor bir durumdan söz ediyorsa anlayışlı ol ve okulun ilgili birimiyle ya da danışmanıyla görüşmesini öner.
Kaynak etiketi kullanma, kullanilan_kaynaklar boş liste, dilekce_konusu null olsun."""


class OgrenciCevapOutput(BaseModel):
    """Öğrenciye verilen kaynaklı cevap; değişiklik önerisi alanları yoktur."""

    cevap: str = Field(..., description="Öğrenciye verilecek cevap; her iddiadan sonra [K1] gibi kaynak etiketi.")
    kullanilan_kaynaklar: List[str] = Field(
        default_factory=list, description="Cevapta gerçekten dayanılan kaynak etiketleri, ör. ['K1', 'K3']."
    )
    yeterli_bilgi: bool = Field(default=True, description="Verilen kaynaklar soruyu cevaplamaya yetiyorsa true.")
    dilekce_konusu: Optional[str] = Field(
        default=None,
        description="Öğrencinin bu iş için okula yazılı başvuru yapması gerekiyorsa başvurunun 2-6 sözcüklük konusu "
                    "(ör. 'Mazeret sınavı talebi'); gerekmiyorsa null.",
    )


OGRENCI_KIPI = SohbetKipi(
    cevap_kurallari=OGRENCI_RULES, sohbet_kurallari=OGRENCI_SMALL_TALK_RULES, cevap_modeli=OgrenciCevapOutput, ek_sorgu=SURE_SORGUSU,
    ek_alanlar=lambda c: {"dilekce_konusu": (c.dilekce_konusu or "").strip()[:120] or None},
)
