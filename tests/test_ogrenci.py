"""
Öğrenci tarafı testleri (yapay zekâ ve ağ gerektirmez): hesap türleri ve yetki sınırı, öğrenci sohbeti, dilekçe
yardımcısı, Word / PDF çıktısı ve personelin destek sayfası.

    python -m tests.test_ogrenci
"""

from __future__ import annotations

import asyncio
import copy
import io
import os
import re
import sqlite3
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

gecen = toplam = 0
SIFRE = "guclu-Sifre-481"


def check(ad: str, kosul: object, ayrinti: object = "") -> None:
    global gecen, toplam
    toplam += 1
    gecen += bool(kosul)
    print(f"  {'✓' if kosul else '✗'} {ad}" + (f"  → {ayrinti}" if not kosul and ayrinti != "" else ""))


def hata(islem: Any, tur: type) -> str:
    try:
        islem()
    except tur as exc:
        return str(exc)
    return ""


# ---------------------------------------------------------------- hesap türleri
def hesap_testi(kok: Path) -> None:
    print("Hesap türleri")
    from app.auth import OGRENCI, PERSONEL, YONETICI, AuthError, AuthStore

    d = AuthStore(kok / "a.db")
    ilk = d.create_user("ilk@o.tr", "İlk Kişi", SIFRE, role="auto", varsayilan_rol=OGRENCI, personel_talebi=True)
    ogr = d.create_user("ogr@o.tr", "Öğrenci Kişi", SIFRE, role="auto", varsayilan_rol=OGRENCI)
    per = d.create_user("per@o.tr", "Personel Kişi", SIFRE, role="auto", varsayilan_rol=OGRENCI, birim=" Öğrenci İşleri ", personel_talebi=True)
    check("ilk hesap yönetici, bekleyen başvurusu yok", ilk["role"] == YONETICI and not ilk["personel_talebi"])
    check("sonraki hesap öğrenci", ogr["role"] == OGRENCI and not ogr["personel_talebi"])
    check("personel başvurusu öğrenci olarak açılır", per["role"] == OGRENCI and per["personel_talebi"] and per["birim"] == "Öğrenci İşleri")
    check("varsayılan create_user personel açar", d.create_user("k@o.tr", "Kod Kişi", SIFRE)["role"] == PERSONEL)
    onay = d.set_role(per["id"], PERSONEL)
    check("onaylanınca personel olur ve başvuru kapanır", onay["role"] == PERSONEL and not onay["personel_talebi"] and onay["birim"] == "Öğrenci İşleri")
    check("son yönetici yetkisiz kalamaz", "en az bir yönetici" in hata(lambda: d.set_role(ilk["id"], OGRENCI), AuthError))
    d.set_role(ogr["id"], YONETICI)
    check("ikinci yönetici varken yetki alınabilir", d.set_role(ilk["id"], PERSONEL)["role"] == PERSONEL)
    check("geçersiz rol reddedilir", hata(lambda: d.set_role(ilk["id"], "kral"), AuthError))
    check("olmayan hesap", hata(lambda: d.set_role(999, PERSONEL), AuthError))

    eski = kok / "eski.db"
    AuthStore(eski)
    with sqlite3.connect(eski) as c:
        c.execute("ALTER TABLE users DROP COLUMN birim")
        c.execute("ALTER TABLE users DROP COLUMN personel_talebi")
        c.execute("INSERT INTO users (email, full_name, password_hash, role, created_at) VALUES ('e@o.tr', 'Eski Kişi', 'x', 'kullanici', '2026-01-01')")
    c.close()
    u = AuthStore(eski).list_users()[0]
    check("eski veritabanı açılır, eski kullanıcı personel kalır", u["role"] == PERSONEL and u["birim"] == "" and u["personel_talebi"] is None)


# ---------------------------------------------------------------- dilekçe ajanı
MADDELER = [
    {"madde_id": "m:lisans_m24", "mevzuat_id": "v:lisans", "mevzuat_adi": "Lisans Yönetmeliği", "madde_no": "Madde 24", "madde_basligi": "Sınavlar",
     "tam_metin": "(9) Raporlu öğrenci için mazeret sınavı yapılır. Başvuru, raporun bitiminden itibaren 5 iş günü içinde bölüme yapılır."},
    {"madde_id": "m:kurs_m23", "mevzuat_id": "v:kurs", "mevzuat_adi": "Kurs Yönergesi", "madde_no": "Madde 23", "madde_basligi": "Mazeret", "tam_metin": "Kursiyer 7 gün içinde başvurur."},
]


class SahteArama:
    corpus = SimpleNamespace(profil={"ad": "Deneme Üniversitesi"})

    def __init__(self) -> None:
        self.sorgular: List[str] = []

    def retrieve(self, sorgu: str, **_: Any) -> List[Dict[str, Any]]:
        self.sorgular.append(sorgu)
        return MADDELER

    def get_local_article(self, kimlik: str) -> Any:
        return next((m for m in MADDELER if m["madde_id"] == kimlik), None)


class SahteModel:
    """Sıradaki hazır yanıtı döndürür; gelen istemleri saklar."""

    def __init__(self, *yanitlar: Any) -> None:
        self.yanitlar, self.istekler = list(yanitlar), []
        self.last_call_metrics: Dict[str, Any] = {}

    def generate_structured_output(self, sistem: str, istek: str, model: Any, **_: Any) -> Any:
        self.istekler.append((sistem, istek, model))
        return model(**self.yanitlar.pop(0))


TASLAK = {
    "makam": "Bölüm Başkanlığına", "makam_kaynagi": "K1", "konu": "Mazeret sınavı talebi.",
    "metin": ["28.12.2026 tarihli MAT101 sınavına hastalığım nedeniyle giremedim. Hastanede yattım.",
              "Lisans Yönetmeliğinin 24. maddesi uyarınca mazeret sınavına alınmamı arz ederim. [K1]"],
    "kullanilan_kaynaklar": ["K1", "K9"], "ekler": ["Sağlık raporu"], "sure": "Raporun bitiminden itibaren 5 iş günü.", "sure_kaynagi": "K1",
    "sure_alintisi": "Başvuru, raporun bitiminden itibaren 5 iş günü içinde bölüme yapılır.",
}
CEVAPLAR = {"ders": "MAT101", "sinav": "Ara sınav", "tarih": "2026-12-28", "mazeret": "Hastaydım, raporum var. TC 12345678901, 0532 123 45 67, a@b.com"}


def ajan_testi() -> None:
    print("Dilekçe ajanı")
    from src.dilekce.ajan import DilekceAjani, alinti_geciyor, kisisel_bilgiyi_gizle
    from src.dilekce.konular import KONULAR, konulari_birlestir

    konular = {k["id"]: k for k in konulari_birlestir({})}
    check("konu ve soru kimlikleri benzersiz", len({k["id"] for k in KONULAR}) == len(KONULAR)
          and all(len({s["id"] for s in k["sorular"]}) == len(k["sorular"]) for k in KONULAR))
    gizli = kisisel_bilgiyi_gizle("12345678901 / +90 532 123 45 67 / x.y@okul.edu.tr / TR12 0001 0002 0003 0004 0005 06 / MAT101 45 2026-2027 28.12.2026")
    check("kimlik no, telefon, e-posta ve IBAN gizlenir", not re.search(r"12345678901|532|okul\.edu|0001", gizli), gizli)
    check("ders kodu, not ve tarih kalır", all(x in gizli for x in ("MAT101", "45", "2026-2027", "28.12.2026")), gizli)

    m7 = "Raporları olağanüstü durumlar (ameliyat vb.) hariç alındığı tarihten itibaren en geç üç iş günü içerisinde teslim eder."
    check("ayraçla kısaltılmış alıntı doğrulanır", alinti_geciyor("olağanüstü durumlar hariç alındığı tarihten ... üç iş günü içerisinde", m7))
    check("değiştirilmiş ya da çok kısa alıntı doğrulanmaz", not alinti_geciyor("alındığı tarihten itibaren en geç beş iş günü", m7) and not alinti_geciyor("üç iş", m7) and not alinti_geciyor("", m7))

    arama = SahteArama()
    model = SahteModel(TASLAK, {"sorunlar": [{"cumle": "Hastanede yattım.", "duzeltilmis": ""}]})
    d = DilekceAjani(arama, model).hazirla(konular["mazeret"], CEVAPLAR, "Lisans · Makine Mühendisliği")
    istek = "".join(s + i for s, i, _ in model.istekler) + "".join(arama.sorgular)
    check("süre ve başvuru yeri için ikinci arama yapılır", len(arama.sorgular) == 2 and "teslimi" in arama.sorgular[1])
    check("kişisel bilgi modele ve aramaya gitmez", not re.search(r"12345678901|0532|a@b\.com", istek))
    check("madde metni ve tarih modele gider", "5 iş günü" in model.istekler[0][1] and "28.12.2026" in model.istekler[0][1])
    check("öğrenim düzeyi modele gider", "Lisans · Makine" in model.istekler[0][1])
    check("öğrencinin söylemediği cümle çıkar", "Hastanede yattım" not in d["metin"] and "giremedim." in d["metin"], d["metin"])
    check("etiket metinde kalmaz, konu sonundaki nokta gider", "[K1]" not in d["metin"] and d["konu"] == "Mazeret sınavı talebi")
    check("yalnızca verilen kaynak dayanak olur", [k["madde_id"] for k in d["dayanaklar"]] == ["m:lisans_m24"], d["dayanaklar"])
    check("süre maddede birebir geçiyorsa gösterilir", d["sure"] and d["sure"]["madde_id"] == "m:lisans_m24")
    check("makamın dayanağı işaretlenir", d["makam_guveni"] == "mevzuat")
    check("doğru taslakta kod uyarısı yok", d["uyarilar"] == [], d["uyarilar"])

    bozuk = {**TASLAK, "makam_kaynagi": None, "metin": ["Yönetmeliğin 99. maddesi uyarınca 17.03.2025 tarihli başvurum kabul edilsin."], "sure_alintisi": "10 gün içinde",
             "uyarilar": ["Süre genellikle 10-15 iş günüdür.", "Raporun aslını ekleyin."], "eksik_bilgiler": ["Dersin adı nedir?"]}
    d2 = DilekceAjani(SahteArama(), SahteModel(bozuk, {"sorunlar": [{"cumle": "Olmayan cümle.", "duzeltilmis": ""}]})).hazirla(konular["mazeret"], CEVAPLAR)
    u = " ".join(d2["uyarilar"])
    check("kaynaklarda olmayan madde uyarılır", "99. madde" in u, u)
    check("dayanaksız sayı uyarılır", "03" in u and "2025" in u, u)
    check("doğrulanamayan süre gösterilmez", d2["sure"] is None and "doğrulanamadı" in u)
    check("uydurma sayılı uyarı atılır, sağlam olan kalır", "10-15" not in u and "Raporun aslını ekleyin." in u, u)
    check("metinde bulunamayan beyan uyarı olur", "Olmayan cümle." in u)
    check("arz cümlesi yoksa eklenir", d2["metin"].endswith("arz ederim."))
    check("kaynaksız makam tahmin sayılır", d2["makam_guveni"] == "tahmin")

    ayarli = next(k for k in konulari_birlestir({"konular": {"mazeret": {"makam": "Dekanlığa", "belgeler": ["Rapor aslı"], "not": "Elden verin", "acik": True}}}) if k["id"] == "mazeret")
    model = SahteModel(TASLAK, {})
    d3 = DilekceAjani(SahteArama(), model).hazirla(ayarli, CEVAPLAR)
    check("okulun makamı ve belgesi modelden üstündür", d3["makam"] == "Dekanlığa" and d3["makam_guveni"] == "okul" and d3["ekler"][0] == "Rapor aslı", d3["ekler"])
    check("okulun notu modele gider", "Elden verin" in model.istekler[0][1])

    model = SahteModel({**TASLAK, "metin": ["Kısa metin, arz ederim."]}, {})
    d4 = DilekceAjani(SahteArama(), model).duzelt({**d, "cevaplar": CEVAPLAR}, konular["mazeret"], "Kısalt, telefonum 0532 123 45 67")
    check("düzeltme eldeki metni ve isteği verir", "ELDEKİ TASLAK" in model.istekler[0][1] and "Kısalt" in model.istekler[0][1] and d4["metin"] == "Kısa metin, arz ederim.")
    check("düzeltmede de kişisel bilgi gitmez", "0532" not in "".join(i for _, i, _ in model.istekler))


# ---------------------------------------------------------------- öğrenci sohbeti
def sohbet_testi() -> None:
    print("Öğrenci sohbeti")
    from src.agents.chat_agent import MevzuatChatAgent
    from src.agents.schemas import ChatAnswerOutput
    from src.dilekce.sohbet import OGRENCI_KIPI, OgrenciCevapOutput

    from app.user_sessions import WorkspaceRegistry

    arama = copy.copy(WorkspaceRegistry().kutuphaneler.al(None).retriever)
    belge = next(b for b in arama.corpus.list_all_documents() if not b["degistirilemez"] and b["article_count"] > 5)
    madde = arama.corpus.get_full_document(belge["mevzuat_id"])["maddeler"][3]["madde_id"]
    arama.retrieve = lambda *_, **__: [arama.get_local_article(madde)]

    plan = {"niyet": "DEGISIKLIK_FIKRI", "bagimsiz_soru": "Süreyi 10 gün yapsak?", "onerilen_degisiklik": "10 gün olsun"}
    cevap = {"cevap": "Süre **5 iş günü**dür [K1].", "kullanilan_kaynaklar": ["K1"]}
    for ogrenci, beklenen in ((True, OgrenciCevapOutput), (False, ChatAnswerOutput)):
        model = SahteModel(dict(plan), {**cevap, **({"dilekce_konusu": "Mazeret sınavı talebi"} if ogrenci else {"hedef_kaynak": "K1", "degisiklik_talimati": "10 gün yap", "degerlendirme": "UYGUN"})})
        ajan = MevzuatChatAgent(retriever=arama, llm_client=model, kip=OGRENCI_KIPI if ogrenci else None)
        r = ajan.answer([], "Süreyi 10 gün yapsak?")
        sistem = model.istekler[-1][0]
        if ogrenci:
            check("öğrenciye değişiklik önerisi verilmez", r["proposal"] is None and r["niyet"] == "BILGI", (r["niyet"], r["proposal"]))
            check("öğrenciye özel istem ve cevap biçimi kullanılır", "BİR ÖĞRENCİ OKUYACAK" in sistem and model.istekler[-1][2] is beklenen)
            check("dilekçe konusu cevaba eklenir", r["dilekce_konusu"] == "Mazeret sınavı talebi")
        else:
            check("personel tarafı değişmedi", r["proposal"] and "dilekce_konusu" not in r and "BİR ÖĞRENCİ" not in sistem and model.istekler[-1][2] is beklenen)


# ---------------------------------------------------------------- çıktı
def cikti_testi() -> None:
    print("Word ve PDF")
    import pymupdf
    from docx import Document

    from src.dilekce import cikti

    d = {"makam": "Mühendislik Fakültesi Dekanlığına", "konu": "Mazeret <sınavı> & talebi", "metin": "Birinci paragraf.\n\nGereğini arz ederim.", "ekler": ["Rapor"]}
    b = {"ad_soyad": "Işıl Şağ", "ogrenci_no": "2026001", "telefon": "0532"}
    w = "\n".join(p.text for p in Document(io.BytesIO(cikti.word(d, b))).paragraphs)
    p = "".join(s.get_text() for s in pymupdf.open(stream=cikti.pdf(d, b), filetype="pdf"))
    for ad, metin in (("Word", w), ("PDF", p)):
        check(f"{ad}: makam Türkçe büyük harf, konu, metin, imza ve ek", all(x in metin for x in (
            "MÜHENDİSLİK FAKÜLTESİ DEKANLIĞINA", "Mazeret <sınavı> & talebi", "Birinci paragraf.", "Işıl Şağ", "2026001", "1. Rapor")), metin)
    check("bilgi yoksa imza yeri boş bırakılır", "[Ad Soyad]" in "\n".join(x.text for x in Document(io.BytesIO(cikti.word(d, {}))).paragraphs))
    uzun = {**d, "metin": "\n".join(["Uzun bir paragraf. " * 60] * 6)}
    check("uzun metin sonraki sayfaya geçer", len(pymupdf.open(stream=cikti.pdf(uzun, b), filetype="pdf")) > 1)


# ---------------------------------------------------------------- uç noktalar
async def api_testi(kok: Path) -> None:
    print("Uç noktalar ve yetki sınırı")
    import httpx

    from app import user_sessions
    from app.api import deps
    from app.api.routers import destek as destek_r
    from app.api.routers import dilekce as dilekce_r
    from app.main import app
    from src.dilekce.ajan import DilekceAjani

    user_sessions.USERS_DATA_DIR = kok / "users"
    deps.auth_store.db_path = kok / "api.db"
    deps.auth_store._init_schema()
    destek_r.destek.klasor = kok / "destek"
    os.environ["ALLOW_REGISTRATION"] = "true"
    model = SahteModel()
    dilekce_r._ajan = lambda ws, kutuphane=None: DilekceAjani(SahteArama(), model)

    def istemci() -> Any:
        return httpx.AsyncClient(transport=httpx.ASGITransport(app=app, raise_app_exceptions=False), base_url="https://test", timeout=60)

    async with istemci() as yon, istemci() as ogr, istemci() as ogr2, istemci() as per:
        async def hesap(c: Any, eposta: str, ad: str, **ek: Any) -> Dict[str, Any]:
            u = (await c.post("/api/auth/register", json={"email": eposta, "full_name": ad, "password": SIFRE, **ek})).json()["user"]
            await c.post("/api/auth/login", json={"email": eposta, "password": SIFRE})
            return u
        y = await hesap(yon, "yon@o.tr", "Yönetici Kişi")
        o = await hesap(ogr, "ogr@o.tr", "Öğrenci Kişi")
        await hesap(ogr2, "iki@o.tr", "İkinci Öğrenci")
        p = await hesap(per, "per@o.tr", "Personel Kişi", tur="personel", birim="Öğrenci İşleri")
        check("kayıtta rol istemcinin elinde değil", (y["role"], o["role"], p["role"]) == ("yonetici", "ogrenci", "ogrenci"))
        r = await istemci().post("/api/auth/register", json={"email": "x@o.tr", "full_name": "X Kişi", "password": SIFRE, "role": "yonetici", "tur": "yonetici"})
        check("bilinmeyen hesap türü reddedilir", r.status_code == 422, r.status_code)

        # Listede olmayan bütün uçlar öğrenciye kapalı (yeni eklenen uç unutulursa bu test söyler)
        acik, kapali = [], []
        for yol, islemler in app.openapi()["paths"].items():
            for method in islemler:
                anahtar = (method.upper(), yol)
                izinli = anahtar in deps.OGRENCI_UCLARI or yol.startswith("/api/dilekce")
                if izinli:
                    continue
                r = await ogr.request(method.upper(), re.sub(r"\{[^}]+\}", "1", yol), json={} if method != "get" else None)
                (kapali if r.status_code == 403 else acik).append(f"{method} {yol} {r.status_code}")
        check(f"öğrenciye kapalı {len(kapali)} uç 403 döner", not acik and len(kapali) > 60, acik[:8])
        yollar = {(m.upper(), y_) for y_, i in app.openapi()["paths"].items() for m in i}
        check("izin listesindeki uçlar gerçekten var", not {u for u in deps.OGRENCI_UCLARI if u[1] != "/"} - yollar, deps.OGRENCI_UCLARI - yollar)
        durumlar = [(await ogr.get(x)).status_code for x in ("/api/state", "/api/corpus", "/api/kutuphaneler", "/api/chat/conversations", "/api/dilekce", "/api/destek/sss")]
        check("öğrenci kendi sayfalarını açar", durumlar == [200] * 6, durumlar)
        r = await ogr.get("/api//destek")
        check("bozuk yol sınırı aşamaz", r.status_code in (403, 404), r.status_code)
        check("oturumsuz istek 401", (await istemci().get("/api/dilekce")).status_code == 401)

        # Personel başvurusu
        check("onaydan önce personel sayfası kapalı", (await per.get("/api/destek")).status_code == 403)
        genel = (await yon.get("/api/admin/overview")).json()
        check("başvuru yönetici panelinde görünür", [u["birim"] for u in genel["pending_staff"]] == ["Öğrenci İşleri"] and genel["student_count"] == 3)
        r = await yon.post(f"/api/admin/kullanici/{p['id']}/rol", json={"rol": "kullanici"})
        check("yönetici onaylar, personel yeniden girmeden sayfayı açar", r.status_code == 200 and not r.json()["pending_staff"] and (await per.get("/api/destek")).status_code == 200)
        check("personel yetki değiştiremez", (await per.post(f"/api/admin/kullanici/{o['id']}/rol", json={"rol": "yonetici"})).status_code == 403)
        check("yönetici kendi yetkisini alamaz", (await yon.post(f"/api/admin/kullanici/{y['id']}/rol", json={"rol": "ogrenci"})).status_code == 400)

        # Dilekçe
        await ogr.post("/api/dilekce/bilgiler", json={"ad_soyad": "Öğrenci Kişi", "ogrenci_no": "555", "duzey": "Lisans", "program": "Makine"})
        r = await ogr.post("/api/dilekce/hazirla", json={"konu_id": "mazeret", "cevaplar": {"ders": "MAT101"}})
        check("zorunlu soru boşsa model çağrılmaz", r.status_code == 400 and "tarihi" in r.json()["detail"] and not model.istekler, r.text)
        check("bilinmeyen konu 404", (await ogr.post("/api/dilekce/hazirla", json={"konu_id": "yok", "cevaplar": {}})).status_code == 404)
        model.yanitlar = [TASLAK, {}]
        d = (await ogr.post("/api/dilekce/hazirla", json={"konu_id": "mazeret", "cevaplar": CEVAPLAR})).json()
        check("dilekçe hazırlanıp kaydedilir", d.get("id") == "D-0001" and d["durum"] == "TASLAK", d)
        check("öğrenci numarası modele gitmez", "555" not in "".join(i for _, i, _ in model.istekler) and "Lisans · Makine" in model.istekler[0][1])
        check("başkasının dilekçesi görünmez", (await ogr2.get(f"/api/dilekce/{d['id']}")).status_code == 404 and (await yon.get(f"/api/dilekce/{d['id']}/word")).status_code == 404)
        check("uydurma kimlik 404", (await ogr.get("/api/dilekce/..%2F..%2Fx")).status_code == 404)
        r = await ogr.post(f"/api/dilekce/{d['id']}", json={"makam": "Rektörlüğe", "durum": "VERILDI"})
        check("elle düzenleme kaydedilir", r.json()["makam"] == "Rektörlüğe" and r.json()["makam_guveni"] == "ogrenci" and len(r.json()["verilme"]) == 10)
        check("boş metin kaydedilmez", (await ogr.post(f"/api/dilekce/{d['id']}", json={"metin": " "})).status_code == 400)
        model.yanitlar = [{**TASLAK, "metin": ["Kısa, arz ederim."]}, {}]
        r = (await ogr.post(f"/api/dilekce/{d['id']}/duzelt", json={"yonerge": "kısalt"})).json()
        check("düzeltme öğrencinin makamını ezmez", r["metin"] == "Kısa, arz ederim." and r["makam"] == "Rektörlüğe", r.get("makam"))
        r = (await ogr.post(f"/api/dilekce/{d['id']}/geri_al", json={})).json()
        check("düzeltme geri alınır", "MAT101" in r["metin"] and r["onceki"] is None)
        r = await ogr.get(f"/api/dilekce/{d['id']}/pdf")
        check("PDF iner", r.status_code == 200 and r.content[:4] == b"%PDF" and "attachment" in r.headers["content-disposition"])
        check("bilinmeyen biçim reddedilir", (await ogr.get(f"/api/dilekce/{d['id']}/exe")).status_code == 422)
        await ogr.delete(f"/api/dilekce/{d['id']}")
        model.yanitlar = [TASLAK, {}]
        check("silinen numara yeniden verilmez", (await ogr.post("/api/dilekce/hazirla", json={"konu_id": "mazeret", "cevaplar": CEVAPLAR})).json()["id"] == "D-0002")

        # Günlük sınır
        os.environ["OGRENCI_GUNLUK_SINIR"] = "4"
        try:
            model.yanitlar = [TASLAK, {}] * 5
            sonuc = [(await ogr.post("/api/dilekce/hazirla", json={"konu_id": "mazeret", "cevaplar": CEVAPLAR})).status_code for _ in range(2)]
            check("günlük sınır dolunca 429", sonuc == [200, 429], sonuc)
            check("sohbet de aynı sınıra tabi", (await ogr.post("/api/chat/ask", json={"message": "merhaba"})).status_code == 429)
            check("başka öğrenci etkilenmez", (await ogr2.post("/api/dilekce/hazirla", json={"konu_id": "mazeret", "cevaplar": CEVAPLAR})).status_code == 200)
        finally:
            os.environ.pop("OGRENCI_GUNLUK_SINIR", None)

        # Destek: soru iletme, yanıt, sık sorulanlar
        r = await ogr.post("/api/destek/ilet", json={"soru": "Rapor nereye verilir?", "asistan_cevabi": "Bilmiyorum"})
        check("soru iletilir", r.json()["sorularim"][0]["durum"] == "BEKLIYOR", r.text)
        check("aynı soru iki kez iletilmez", (await ogr.post("/api/destek/ilet", json={"soru": "Rapor nereye verilir?"})).status_code == 400)
        r = await per.get("/api/destek")
        s = r.json()["sorular"][0]
        check("adını gizleyen öğrencinin kimliği personele gitmez", s["gonderen"] == "" and "user_id" not in s and "ogr@o.tr" not in r.text and "Öğrenci Kişi" not in r.text)
        await ogr2.post("/api/destek/ilet", json={"soru": "Adımla", "adimla": True})
        check("isteyen adıyla sorar", (await per.get("/api/destek")).json()["sorular"][1]["gonderen"] == "İkinci Öğrenci")
        await per.post(f"/api/destek/soru/{s['id']}/yanit", json={"yanit": "Mediko'ya"})
        benim, onun = (await ogr.get("/api/destek/sss")).json()["sorularim"], (await ogr2.get("/api/destek/sss")).json()["sorularim"]
        check("yanıt yalnızca soran öğrenciye döner", benim[0]["yanit"] == "Mediko'ya" and "Öğrenci İşleri" in benim[0]["yanitlayan"] and [x["soru"] for x in onun] == ["Adımla"])
        for i in range(4):
            await ogr2.post("/api/destek/ilet", json={"soru": f"S{i}"})
        check("bekleyen soru sınırı", (await ogr2.post("/api/destek/ilet", json={"soru": "fazla"})).status_code == 400)
        await per.post("/api/destek/sss", json={"soru": "Saatler?", "cevap": "9-17"})
        kayit = (await ogr.get("/api/destek/sss")).json()["sss"]
        check("sık sorulan öğrenciye görünür", [k["cevap"] for k in kayit] == ["9-17"])
        await per.post("/api/destek/sss", json={"id": kayit[0]["id"], "soru": "Saatler?", "cevap": "8-17"})
        check("düzenleme yeni kayıt açmaz", [k["cevap"] for k in (await ogr.get("/api/destek/sss")).json()["sss"]] == ["8-17"])

        # Dilekçe konuları
        await per.post("/api/destek/konu", json={"id": "burs", "acik": False})
        await per.post("/api/destek/konu", json={"ad": "Laboratuvar izni", "sorular": ["Hangi laboratuvar?"], "makam": "Bölüm Başkanlığına", "not": "Danışman onayı gerekir"})
        konular = {k["ad"]: k for k in (await ogr.get("/api/dilekce")).json()["konular"]}
        lab = konular.get("Laboratuvar izni")
        check("kapatılan konu gizlenir, eklenen görünür", "Burs ve indirim" not in konular and lab and lab["makam"] == "Bölüm Başkanlığına" and lab["not"] == "Danışman onayı gerekir")
        check("eklenen konu 'Başka bir konu'dan önce gelir", list(konular)[-1] == "Başka bir konu")
        check("kapalı konuda dilekçe hazırlanmaz", (await ogr.post("/api/dilekce/hazirla", json={"konu_id": "burs", "cevaplar": {"burs": "a", "talep": "b"}})).status_code == 404)
        await per.delete("/api/destek/konu/burs")
        check("ayar sıfırlanınca konu geri gelir", "Burs ve indirim" in {k["ad"] for k in (await ogr.get("/api/dilekce")).json()["konular"]})
        check("adsız konu eklenmez", (await per.post("/api/destek/konu", json={"ad": " "})).status_code == 400)


def main() -> None:
    ajan_testi()
    sohbet_testi()
    cikti_testi()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
        hesap_testi(Path(t))
        asyncio.run(api_testi(Path(t)))
    print(f"\n{gecen}/{toplam} kontrol geçti.")
    sys.exit(0 if gecen == toplam else 1)


if __name__ == "__main__":
    main()
