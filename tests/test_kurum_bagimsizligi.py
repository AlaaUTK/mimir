"""
Kurumdan bağımsızlık testi (LLM ve ağ gerekmez): kodda kurum adı bulunmaması, kütüphane tanıtımının ajanlara
ulaşması, anılan belgenin kütüphaneden bulunması ve her e-posta sağlayıcısıyla hesap açılabilmesi.
"""
from __future__ import annotations

import importlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("VARSAYILAN_KUTUPHANE", "odtu")

from pydantic import BaseModel  # noqa: E402

from app.auth import AuthError, AuthStore  # noqa: E402
from src.agents import schemas  # noqa: E402
from src.agents.conflict_auditor_agent import kaldirilan_sart  # noqa: E402
from src.agents.chat_agent import ANSWER_SYSTEM_PROMPT, PLAN_SYSTEM_PROMPT  # noqa: E402
from src.agents.orchestrator.turn import TurnMixin  # noqa: E402
from src.library import profil  # noqa: E402
from src.library.profil import belge_bul, belge_listesi, kisalt, kurum_blogu, kurumla  # noqa: E402
from src.utils.grade_conversion import not_ciftlerini_duzelt  # noqa: E402
from src.library.runtime import KutuphaneYukleyici, yukleyici  # noqa: E402
from src.library.store import KutuphaneDeposu  # noqa: E402
from tests.test_kutuphane import kur, sahte_vektor  # noqa: E402

gecen = toplam = 0
YASAK = re.compile(r"odtü|odtu|\bmetu\b|orta doğu|ostim", re.I)
# Kütüphane kimliği: hangi kütüphanenin varsayılan olduğu ayardır, davranış yönlendirmesi değildir
IZINLI = re.compile(r"VARSAYILAN_KUTUPHANE")


def check(ad: str, kosul: object, ayrinti: object = "") -> None:
    global gecen, toplam
    toplam += 1
    gecen += bool(kosul)
    print(f"  {'✓' if kosul else '✗'} {ad}" + (f"  → {ayrinti}" if not kosul and ayrinti != "" else ""))


def kod_testi() -> None:
    bulunan = []
    for kok in ("app", "src"):
        for p in (ROOT / kok).rglob("*"):
            if p.suffix not in {".py", ".js", ".html", ".css"} or p.name.startswith("test_") or "vendor" in p.parts:
                continue
            for n, satir in enumerate(p.read_text(encoding="utf-8").splitlines(), start=1):
                if YASAK.search(satir) and not IZINLI.search(satir):
                    bulunan.append(f"{p.relative_to(ROOT)}:{n} {satir.strip()[:80]}")
    check("kodda kurum adı yok", not bulunan, bulunan[:10])


def tanitim_testi(kok: Path) -> None:
    depo = KutuphaneDeposu(kok)
    t = kur(depo, "Deneme Enstitüsü", 5)
    from src.library.build import kutuphane_isle

    kutuphane_isle(depo, t["id"], vektor=sahte_vektor)
    y = KutuphaneYukleyici(depo)

    def kaydet(ad: str = "Deneme Enstitüsü", **kw) -> None:
        depo.tanim_kaydet(t["id"], ad, "", [], **kw)

    corpus = y.al(t["id"]).doc_loader
    check("tanıtım yokken istem yalnızca adı taşır", "Deneme Enstitüsü" in kurum_blogu(corpus) and "<<<" not in kurum_blogu(corpus))
    surum = depo.oku(t["id"])["yayin"]
    kaydet(tanitim="  Bir vakıf enstitüsüdür.  ")
    k = y.al(t["id"])
    check("tanıtım yeniden işlemeden geçerli olur", "Bir vakıf enstitüsüdür." in kurum_blogu(k.doc_loader) and k.doc_loader is corpus)
    check("tanıtım değişince sürüm değişmez", depo.oku(t["id"])["yayin"] == surum)
    kaydet(ad="Yeni Ad")
    check("yalnız ad kaydedilince tanıtım korunur", depo.oku(t["id"])["tanitim"] == "Bir vakıf enstitüsüdür.")
    kaydet(tanitim="x" * 9000)
    check("tanıtım uzunluğu sınırlı", len(depo.oku(t["id"])["tanitim"]) == profil.TANITIM_SINIRI)
    check("belge listesi seviye ve kilidi yazar", "Kanun / KHK, değiştirilemez" in belge_listesi(corpus), belge_listesi(corpus))
    check("listede yer kalmazsa toplam yazılır", "Kütüphanede 3 belge var" in belge_listesi(corpus, "yaz okulu", sinir=1))
    check("kısaltılan listede ilgili belge kalır", "yaz okulu" in belge_listesi(corpus, "yaz okulu ücreti", sinir=1).lower())


# Modele giden örnekler hayalî bir liman işletmesindendir; üniversite konusu geçerse ölçülen sorulara ipucu olur
_KONU = re.compile(r"öğrenci|sınav|yarıyıl|senato|fakülte|mütevelli|ana ?dal|yan ?dal|akademik|diploma|ders(?:e|i|ler)?\b|harf not|not ortalama", re.IGNORECASE)


def ornek_testi() -> None:
    for ad in ("conflict_auditor_agent", "peer_article_agent", "cascade_triage_agent", "final_check", "legal_drafter_agent",
               "intent_locator_agent", "interactive_advisor_agent", "chat_agent"):
        modul = importlib.import_module(f"src.agents.{ad}")
        metin = "\n".join(v for k, v in vars(modul).items() if k.isupper() and not k.startswith("_") and isinstance(v, str))
        bulunan = _KONU.findall(metin)
        check(f"istemlerde üniversite konusu yok: {ad}", metin and not bulunan, bulunan)
    sema = "".join(json.dumps(v.model_json_schema(), ensure_ascii=False) for v in vars(schemas).values()
                   if isinstance(v, type) and issubclass(v, BaseModel) and v is not BaseModel)
    check("çıktı şemalarında üniversite konusu yok", not _KONU.findall(sema), _KONU.findall(sema))


def istem_testi() -> None:
    for kimlik, kendi, oteki in (("ostim", "OSTİM", "ODTÜ"), ("odtu", "ODTÜ", "OSTİM")):
        corpus = yukleyici().al(kimlik).doc_loader
        for ad, istem in (("plan", PLAN_SYSTEM_PROMPT), ("cevap", ANSWER_SYSTEM_PROMPT)):
            tam = kurumla(istem, corpus)
            check(f"{kimlik}: {ad} istemi yalnız kendi kurumunu anar", kendi in tam and oteki not in tam)
    corpus = yukleyici().al("ostim").doc_loader
    uzun = f"{corpus.profil['ad']} Yaz Öğretimi Yönetmeliği"
    check("kurum adı etikette kısalır", kisalt(uzun, corpus) == f"{corpus.profil['kisa_ad']} Yaz Öğretimi Yönetmeliği")


def belge_testi() -> None:
    corpus = yukleyici().al("ostim").doc_loader
    for metin, beklenen in (
        ("lisans yönetmeliğinin 20. maddesi", "on_lisans_ve_lisans_egitim_ogretim_ve_sinav"),
        ("yaz öğretimi yönetmeliği m.10", "yaz_ogretimi_yonetmeligi"),
        ("çift ana dal yönergesi 7. madde", "cift_anadal_yonergesi"),
        ("2547 sayılı kanun madde 44", "kanun_2547"),
        ("bu yönetmeliğin 5. maddesi", None),
        ("öğrenci yönergesi 3. madde", None),
        ("dışarıdan ders alma süresi uzatılsın", None),
    ):
        sonuc = belge_bul(corpus, metin)
        check(f"belge: {metin}", sonuc == beklenen, sonuc)


def ust_norm_testi() -> None:
    k = yukleyici().al("odtu")
    benzer = k.retriever.similar_upper_norms("madde:odtu_cift_anadal_m7")
    seviye = {m: k.doc_loader.get_article(m)["norm_seviyesi"] for m in benzer}
    kendi = k.doc_loader.get_article("madde:odtu_cift_anadal_m7")["norm_seviyesi"]
    check("aynı konudaki üst norm bulunur", "madde:yok_gecis_m17" in benzer, benzer)
    check("yalnızca daha üst seviye döner", benzer and all(s < kendi for s in seviye.values()), seviye)

    class Tur(TurnMixin):
        class session:  # noqa: N801
            doc_loader = k.doc_loader

    ust = [k.doc_loader.get_article("madde:kanun_2547_m44")]
    hedef = "madde:odtu_lisans_m35"
    metin = k.doc_loader.get_article(hedef)["tam_metin"]
    tur = Tur()
    check("üst normdaki sayıyı değiştiren talimat önce denetlenir", tur._changes_upper_norm_quantity("Ek sınav hakkını üçe çıkar", metin, ust, hedef))
    check("sayı değiştirmeyen talimat bekletilmez", not tur._changes_upper_norm_quantity("Duyuru yapılmasını ekle", metin, ust, hedef))

    ust = "Kayıt yapılır. Başarı sıralaması şartı aranan programlarda öğrenci bu şartı sağlamalıdır. Süre bir yıldır."
    check("kaldırılan şartı taşıyan üst norm cümlesi bulunur",
          kaldirilan_sart("Başarı sıralaması şartını arayan 7. fıkrayı kaldıralım", ust, "").startswith("Başarı sıralaması"))
    check("kaldırma istenmiyorsa sinyal yok", not kaldirilan_sart("Başarı sıralaması şartını açıklayalım", ust, ""))


def not_testi() -> None:
    d = yukleyici().al("ostim").doc_loader
    asil = d.get_article("madde:yandal_yonergesi_m14")["tam_metin"]

    def duzelt(metin: str, talimat: str) -> str:
        return not_ciftlerini_duzelt(metin, asil, talimat, d.grade_tables)

    check("100'lük sınırın 4'lük karşılığı tablodan yazılır",
          duzelt("100 üzerinden 70’in (4 üzerinden 2,75) altına", "sınırı 70 yap") == "100 üzerinden 70’in (4 üzerinden 2,72) altına")
    check("yalnız 4'lük değer verilince 100'lük karşılığı yazılır",
          duzelt("100 üzerinden 70’in (4 üzerinden 2,75) altına", "sınırı 2,75 yap") == "100 üzerinden 70,83’in (4 üzerinden 2,75) altına")
    dogru = "100 üzerinden en az 76,66 (YÖK Not Dönüşüm Tablosu: 4’lük sistemde en az 3,00)"
    check("doğru çifte dokunulmaz", duzelt(dogru, "3 yap") == dogru)
    check("yürürlükteki metin değişmez", duzelt(asil, "") == asil)
    check("tablo yoksa metin değişmez", not_ciftlerini_duzelt("100 üzerinden 70 (4 üzerinden 2,75)", "", "", {}).endswith("2,75)"))


def eposta_testi(kok: Path) -> None:
    depo = AuthStore(kok / "app.db")
    for e in ("ad.soyad@gmail.com", "biri@hotmail.com", "x+etiket@outlook.com.tr", "a_b@sirket.co", "ogr@ostimteknik.edu.tr", "kisi@alt.alan.ornek.info"):
        try:
            depo.create_user(e, "Deneme Kişi", "guclu-Sifre-481")
            sonuc = "ok"
        except AuthError as exc:
            sonuc = str(exc)
        check(f"hesap açılır: {e}", sonuc == "ok", sonuc)
    for e in ("gmail.com", "a@b", "a b@gmail.com"):
        try:
            depo.create_user(e, "Deneme Kişi", "guclu-Sifre-481")
            sonuc = "kabul edildi"
        except AuthError:
            sonuc = "red"
        check(f"bozuk adres reddedilir: {e}", sonuc == "red")
    try:
        depo.create_user("z@gmail.com", "Deneme Kişi", "kurum1234")
        sonuc = "kabul edildi"
    except AuthError:
        sonuc = "red"
    check("kısa ad + 1234 biçimli şifre reddedilir", sonuc == "red")


def main() -> int:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        kod_testi()
        tanitim_testi(Path(tmp) / "a")
        ornek_testi()
        istem_testi()
        belge_testi()
        ust_norm_testi()
        not_testi()
        eposta_testi(Path(tmp))
    print(f"\n{gecen}/{toplam} kontrol geçti.")
    return 0 if gecen == toplam else 1


if __name__ == "__main__":
    sys.exit(main())
