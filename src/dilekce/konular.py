"""
Dilekçe konuları (src/dilekce/konular.py).

Burada her üniversitede bulunan genel konular tanımlıdır; kurum adı, birim adı ya da süre yazılmaz. Kuralı ve süreyi
kütüphanedeki mevzuat, başvurulacak birimi ve gerekli belgeleri okul çalışanlarının ayarı (destek.py) belirler.
"""

from __future__ import annotations

from typing import Any, Dict, List


def _soru(kimlik: str, etiket: str, tur: str = "metin", zorunlu: bool = False, ipucu: str = "") -> Dict[str, Any]:
    return {"id": kimlik, "etiket": etiket, "tur": tur, "zorunlu": zorunlu, "ipucu": ipucu}


_DONEM = _soru("donem", "Hangi dönem?", ipucu="Örn. 2026-2027 Güz")
_DERS = _soru("ders", "Dersin kodu ve adı", zorunlu=True, ipucu="Örn. MAT101 Matematik I")

# arama: mevzuatta ilgili maddeleri bulmak için kullanılan ifade
KONULAR: List[Dict[str, Any]] = [
    {"id": "mazeret", "ad": "Mazeret sınavı", "aciklama": "Haklı bir nedenle giremediğiniz sınav için",
     "arama": "mazeret sınavı hakkı, haklı ve geçerli mazeret, sağlık raporu, başvuru süresi",
     "sorular": [_DERS, _soru("sinav", "Hangi sınav?", zorunlu=True, ipucu="Ara sınav, yarıyıl sonu (final), bütünleme..."), _soru("tarih", "Kaçırdığınız sınavın tarihi", "tarih", True),
                 _soru("mazeret", "Mazeretiniz neydi, elinizde belge var mı?", "uzun", True, "Örn. Hastanedeydim, 3 günlük raporum var")]},
    {"id": "not_itiraz", "ad": "Sınav sonucuna itiraz", "aciklama": "Notunuzun yeniden incelenmesi, maddi hata",
     "arama": "sınav sonucuna itiraz, maddi hata, not düzeltme, itiraz süresi",
     "sorular": [_DERS, _soru("sinav", "Hangi sınav?", ipucu="Örn. Dönem sonu sınavı"), _soru("ilan", "Not ne zaman ilan edildi?", "tarih", True),
                 _soru("neden", "Neden itiraz ediyorsunuz?", "uzun", True)]},
    {"id": "kayit_dondurma", "ad": "Kayıt dondurma / izinli sayılma", "aciklama": "Öğreniminize bir süre ara vermek için",
     "arama": "kayıt dondurma, izinli sayılma, öğrenime ara verme, haklı ve geçerli nedenler, başvuru süresi",
     "sorular": [_DONEM | {"zorunlu": True}, _soru("sure", "Ne kadar süre?", ipucu="Örn. Bir yarıyıl"),
                 _soru("neden", "Nedeniniz nedir, elinizde belge var mı?", "uzun", True)]},
    {"id": "muafiyet", "ad": "Ders muafiyeti ve intibak", "aciklama": "Daha önce aldığınız derslerin sayılması",
     "arama": "ders muafiyeti, intibak, daha önce alınan derslerin sayılması, kredi transferi, başvuru süresi",
     "sorular": [_soru("onceki", "Dersleri nerede aldınız?", zorunlu=True, ipucu="Üniversite ve program"),
                 _soru("dersler", "Muafiyet istediğiniz dersler", "uzun", True, "Her satıra bir ders: aldığınız ders → sayılmasını istediğiniz ders")]},
    {"id": "ders_kaydi", "ad": "Ders ekleme / bırakma", "aciklama": "Süresi dışında ders kaydı, ekleme ya da çekilme",
     "arama": "ders kaydı, ders ekleme bırakma, dersten çekilme, süresi içinde kayıt yaptırmayan öğrenci, mazeretli kayıt",
     "sorular": [_DONEM, _soru("dersler", "Hangi dersler, ne yapılmasını istiyorsunuz?", "uzun", True),
                 _soru("neden", "Neden süresinde yapamadınız?", "uzun", True)]},
    {"id": "tek_ders", "ad": "Tek ders / ek sınav", "aciklama": "Mezuniyet için kalan ders ya da ek sınav hakkı",
     "arama": "tek ders sınavı, ek sınav hakkı, mezuniyet için kalan ders, azami süre sonunda ek sınav",
     "sorular": [_DERS, _soru("durum", "Kalan derslerinizi ve durumunuzu kısaca anlatın", "uzun", True)]},
    {"id": "ucret", "ad": "Öğrenim ücreti / iade", "aciklama": "Ücret iadesi, taksit ya da ödeme düzeltmesi",
     "arama": "öğrenim ücreti iadesi, katkı payı, ödeme, iade koşulları, başvuru",
     "sorular": [_DONEM, _soru("tutar", "Tutar ve ödeme tarihi", ipucu="Biliyorsanız"), _soru("talep", "Ne istiyorsunuz, neden?", "uzun", True)]},
    {"id": "burs", "ad": "Burs ve indirim", "aciklama": "Burs başvurusu, kesilen bursun yeniden değerlendirilmesi",
     "arama": "burs, indirim, bursun kesilmesi, devam koşulları, başvuru, itiraz",
     "sorular": [_soru("burs", "Hangi burs ya da indirim?", zorunlu=True), _soru("talep", "Talebiniz ve nedeni", "uzun", True)]},
    {"id": "gecis", "ad": "Çift ana dal / yan dal / geçiş", "aciklama": "Program değişikliği ve ikinci program başvuruları",
     "arama": "çift ana dal, yan dal, yatay geçiş, başvuru koşulları, not ortalaması, başvuru süresi",
     "sorular": [_soru("program", "Hangi programa başvuruyorsunuz?", zorunlu=True), _soru("ortalama", "Genel not ortalamanız", ipucu="Örn. 3,12"),
                 _soru("aciklama", "Eklemek istedikleriniz", "uzun")]},
    {"id": "staj", "ad": "Staj / uygulama", "aciklama": "Staj yeri, tarih değişikliği ya da stajın sayılması",
     "arama": "staj, zorunlu staj, işyeri uygulaması, stajın kabulü, staj başvurusu",
     "sorular": [_soru("yer", "Staj yeri"), _soru("tarih", "Staj tarihleri"), _soru("talep", "Talebiniz", "uzun", True)]},
    {"id": "kayit_silme", "ad": "Kayıt sildirme", "aciklama": "Okuldan kendi isteğinizle ayrılmak için",
     "arama": "kendi isteğiyle kayıt sildirme, ilişik kesme, kaydın silinmesi, belgelerin iadesi",
     "sorular": [_soru("neden", "Nedeniniz (yazmak zorunda değilsiniz)", "uzun")]},
    {"id": "belge", "ad": "Belge isteme", "aciklama": "Transkript, öğrenci belgesi, diploma, ders içeriği",
     "arama": "öğrenci belgesi, not durum belgesi, transkript, diploma, geçici mezuniyet belgesi, belge talebi",
     "sorular": [_soru("belge", "Hangi belge, kaç adet?", zorunlu=True), _soru("amac", "Nerede kullanacaksınız?")]},
    {"id": "destek_ihtiyaci", "ad": "Engellilik / sağlık desteği", "aciklama": "Sınav ve derslerde uyarlama talebi",
     "arama": "engelli öğrenci, sınavlarda uyarlama, ek süre, erişilebilirlik, engelli öğrenci birimi",
     "sorular": [_soru("ihtiyac", "Hangi düzenlemeye ihtiyacınız var?", "uzun", True, "Sağlık bilgilerinizin ayrıntısını yazmak zorunda değilsiniz")]},
    {"id": "diger", "ad": "Başka bir konu", "aciklama": "Durumunuzu kendi cümlelerinizle anlatın", "arama": "",
     "sorular": [_soru("konu", "Dilekçenin konusu", zorunlu=True), _soru("durum", "Ne oldu, ne istiyorsunuz?", "uzun", True)]},
]
KONU_KIMLIKLERI = {k["id"] for k in KONULAR}


def konulari_birlestir(ayar: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Genel konular + okulun ayarları (birim, belge, not, kapatma) + okulun eklediği konular."""
    ust = ayar.get("konular") or {}
    sonuc = []
    for k in KONULAR:
        a = ust.get(k["id"]) or {}
        sonuc.append({**k, "makam": a.get("makam", ""), "belgeler": a.get("belgeler", []), "not": a.get("not", ""),
                      "acik": a.get("acik", True), "ozel": False, "guncelleyen": a.get("guncelleyen", "")})
    for o in ayar.get("ozel") or []:
        sorular = [_soru(f"s{i}", s, "uzun" if len(s) > 45 else "metin") for i, s in enumerate(o.get("sorular") or [], 1)]
        sorular.append(_soru("durum", "Durumunuzu ve talebinizi anlatın", "uzun", True))
        sonuc.insert(-1, {"id": o["id"], "ad": o["ad"], "aciklama": o.get("aciklama", ""), "arama": f"{o['ad']} {o.get('aciklama', '')}",
                          "sorular": sorular, "makam": o.get("makam", ""), "belgeler": o.get("belgeler", []), "not": o.get("not", ""),
                          "acik": o.get("acik", True), "ozel": True, "guncelleyen": o.get("guncelleyen", ""), "ek_sorular": o.get("sorular") or []})
    return sonuc
