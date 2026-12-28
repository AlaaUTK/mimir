"""
Kütüphane altyapısı testi (LLM ve ağ gerekmez): oluşturma, belge ekleme, seviye / kilit, işleme, atıf grafı,
sürüm yayınlama, kütüphanelerin birbirinden ayrılması ve API yetkileri. Geçici bir klasörde çalışır.
"""
from __future__ import annotations

import os
from pathlib import Path
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("VARSAYILAN_KUTUPHANE", "odtu")

import numpy as np  # noqa: E402

from src.library import build  # noqa: E402
from src.library.build import kutuphane_isle  # noqa: E402
from src.library.runtime import KutuphaneYukleyici  # noqa: E402
from src.library.store import KutuphaneDeposu, KutuphaneHatasi, madde_secimi, tanim_ozeti  # noqa: E402

gecen = toplam = 0


def check(ad: str, kosul: object, ayrinti: object = "") -> None:
    global gecen, toplam
    toplam += 1
    gecen += bool(kosul)
    print(f"  {'✓' if kosul else '✗'} {ad}" + (f"  → {ayrinti}" if not kosul and ayrinti != "" else ""))


def hata(fn) -> str:
    try:
        fn()
    except KutuphaneHatasi as exc:
        return str(exc)
    return ""


KANUN = """1234 SAYILI ÖRNEK EĞİTİM KANUNU
Amaç
MADDE 1 – (1) Bu Kanunun amacı örnek eğitim kurumlarının esaslarını düzenlemektir.
Süreler
MADDE 2 – (1) Eğitim süresi en çok {yil} yıldır.
Kaldırılan
MADDE 3 – (Mülga: 1/1/2020-1/1 md.)
Yürürlük
MADDE 4 – (1) Bu Kanun yayımı tarihinde yürürlüğe girer.
"""
YONETMELIK = """{kurum} EĞİTİM VE SINAV YÖNETMELİĞİ
Amaç
MADDE 1 – (1) Bu Yönetmelik, {kurum} öğrencilerinin eğitim esaslarını belirler.
Süre
MADDE 2 – (1) 1234 sayılı Örnek Eğitim Kanununun 2 nci maddesine göre eğitim süresi {yil} yıldır.
Not
MADDE 3: (1) Geçme notu {kurum} için altmıştır.
MADDE 4
(1) Bu Yönetmelik yayımı tarihinde yürürlüğe girer.
"""
YONERGE = """{kurum} YAZ OKULU YÖNERGESİ
Amaç
MADDE 1 – (1) Bu Yönerge yaz okulunu düzenler.
Dayanak
MADDE 2 – (1) {kurum} Eğitim-Sınav Yönetmeliğinin 3 üncü maddesine dayanılarak hazırlanmıştır.
Ücret
MADDE 3 – (1) Ücret her yıl belirlenir.
"""


def iliski_yok(*_):
    return []


def sahte_vektor(docs, hedef, yeniden=(), ilerleme=lambda a, b: None):
    """Ağa çıkmadan her maddeye sabit bir vektör yazar."""
    from src.ingestion.embedding_builder import _save

    kayit = [(m["madde_id"], m["madde_id"]) for d in docs for m in d["maddeler"]]
    _save(Path(hedef), kayit, np.ones((len(kayit), 4), dtype=np.float32) / 2)
    return {"yeni": len(kayit)}


def kur(depo: KutuphaneDeposu, ad: str, yil: int, **kw) -> dict:
    t = depo.olustur(ad, kurum_adlari=[ad], **kw)
    depo.belge_ekle(t["id"], "1234 Örnek Eğitim Kanunu.txt", KANUN.format(yil=yil).encode())
    depo.belge_ekle(t["id"], "yonetmelik.txt", YONETMELIK.format(kurum=ad.upper(), yil=yil).encode())
    depo.belge_ekle(t["id"], "yonerge.txt", YONERGE.format(kurum=ad.upper()).encode())
    return depo.oku(t["id"])


def depo_testleri(kok: Path) -> None:
    print("\nDepo, tanıma ve işleme")
    depo = KutuphaneDeposu(kok)
    a, b = kur(depo, "Akça Üniversitesi", 7), kur(depo, "Bozkır Üniversitesi", 5)
    s = {x["norm_turu"]: (x["norm_seviyesi"], x["degistirilemez"]) for x in a["belgeler"]}
    check("tür, seviye ve kilit önerisi", s == {"Kanun": (2, True), "Yönetmelik": (4, False), "Yönerge": (5, False)}, s)
    ids = [x["belge_id"] for x in a["belgeler"]]
    check("kanun kimliği numarasından", ids[0] == "kanun_1234", ids)
    check("aynı dosya ikinci kez eklenmez", "zaten var" in hata(lambda: depo.belge_ekle(a["id"], "x.txt", KANUN.format(yil=7).encode())))
    check("desteklenmeyen uzantı reddedilir", hata(lambda: depo.belge_ekle(a["id"], "x.exe", b"MZ" * 99)))
    check("uzantısı yalan PDF reddedilir", "bozuk" in hata(lambda: depo.belge_ekle(a["id"], "x.pdf", b"merhaba" * 99)))
    check("boş dosya reddedilir ve klasörde kalmaz", hata(lambda: depo.belge_ekle(a["id"], "bos.txt", b"  ")) and not (depo.ham(a["id"]) / "bos.txt").exists())
    yol = depo.belge_ekle(b["id"], "..\\..\\kacak.txt", ("Kaçak Yönergesi\nMADDE 1 – (1) Deneme metni burada yer alır, yeterince uzundur.\n").encode())
    check("dosya adı klasör dışına çıkamaz", (depo.ham(b["id"]) / yol["dosya"]).exists() and "\\" not in yol["dosya"] and "/" not in yol["dosya"], yol["dosya"])
    depo.belge_sil(b["id"], yol["belge_id"])
    check("geçersiz kimlikle klasör okunamaz", hata(lambda: depo.oku("../odtu")))

    ra, rb = kutuphane_isle(depo, a["id"], vektor=sahte_vektor, iliski=iliski_yok), kutuphane_isle(depo, b["id"], vektor=sahte_vektor, iliski=iliski_yok)
    yukle = KutuphaneYukleyici(depo)
    ka, kb = yukle.al(a["id"]), yukle.al(b["id"])
    yonet = next(x for x in a["belgeler"] if x["norm_seviyesi"] == 4)["madde_prefix"]
    yonerge = next(x for x in a["belgeler"] if x["norm_seviyesi"] == 5)["madde_prefix"]
    art = ka.doc_loader.get_article(f"madde:{yonet}_m3")
    check("'MADDE 3:' ve tek başına 'MADDE 4' yazımları ayrışır", art and ka.doc_loader.get_article(f"madde:{yonet}_m4"))
    check("mülga madde alınmaz", not ka.doc_loader.get_article("madde:kanun_1234_m3"))
    kenar = {(e["kaynak_madde_id"], e["hedef_madde_id"]) for e in ka.doc_loader.graph.all_edges()}
    check("kanun atfı grafta", (f"madde:{yonet}_m2", "madde:kanun_1234_m2") in kenar, kenar)
    check("ada göre atıf ('Eğitim-Sınav' = 'Eğitim ve Sınav')", (f"madde:{yonerge}_m2", f"madde:{yonet}_m3") in kenar, kenar)
    check("rapor sayıları", ra["belge_sayisi"] == 3 and ra["kenar_sayisi"] == len(kenar) and ra["durum"] == rb["durum"] == "hazir", ra)

    print("\nKütüphaneler birbirinden ayrı")
    ma, mb = (k.doc_loader.get_article("madde:kanun_1234_m2")["tam_metin"] for k in (ka, kb))
    check("aynı kimlikli madde kendi kütüphanesinden okunur", "7 yıl" in ma and "5 yıl" in mb, (ma, mb))
    metin_b = " ".join(m["tam_metin"] for d in kb.doc_loader.documents_by_id.values() for m in d["maddeler"])
    check("diğer kütüphanenin metni sızmaz", "AKÇA" not in metin_b)
    check("graf ve arama motoru ayrı nesneler", ka.doc_loader.graph is not kb.doc_loader.graph and ka.retriever is not kb.retriever)
    check("arama motoru kendi maddelerini okur", ka.retriever.corpus is ka.doc_loader and kb.retriever.corpus is kb.doc_loader)

    print("\nSeviye, kilit, kapsam ve sürüm")
    yid = next(x for x in a["belgeler"] if x["norm_seviyesi"] == 5)["belge_id"]
    depo.tanim_kaydet(a["id"], a["ad"], a["kisa_ad"], [
        {"belge_id": yid, "norm_seviyesi": 6, "degistirilemez": True}, {"belge_id": "kanun_1234", "kapsam": "secili", "secili_maddeler": "2"}])
    t = depo.oku(a["id"])
    check("kaydedilen değişiklik 'işlenmedi' görünür", t["yayin_ozeti"] != tanim_ozeti(t))
    check("yayındaki sürüm işlenene kadar değişmez", yukle.al(a["id"]) is ka and not ka.doc_loader.is_locked(f"madde:{yonerge}_m1"))
    kutuphane_isle(depo, a["id"], vektor=sahte_vektor, iliski=iliski_yok)
    k2 = yukle.al(a["id"])
    check("yeni sürümde seviye ve kilit uygulanır", k2 is not ka and k2.doc_loader.is_locked(f"madde:{yonerge}_m1") and k2.doc_loader.doc_index[f"mevzuat:{yid}"]["norm_seviyesi"] == 6)
    check("belgeye eklenen yeni madde de kilitli sayılır", k2.doc_loader.is_locked(f"madde:{yonerge}_gm1") and not k2.doc_loader.is_locked(f"madde:{yonet}_m99"))
    check("seçili maddeler dışındakiler alınmaz", len(k2.doc_loader.documents_by_id["mevzuat:kanun_1234"]["maddeler"]) == 1)

    def bozuk(*_a, **_k):
        raise RuntimeError("servis yok")

    onceki = depo.oku(a["id"])["yayin"]
    try:
        kutuphane_isle(depo, a["id"], vektor=bozuk, iliski=iliski_yok)
    except RuntimeError:
        pass
    check("işleme yarıda kalırsa eski sürüm yayında kalır", depo.oku(a["id"])["yayin"] == onceki and yukle.al(a["id"]) is k2)
    check("geçersiz seviye reddedilir", hata(lambda: depo.tanim_kaydet(a["id"], a["ad"], "", [{"belge_id": yid, "norm_seviyesi": 9}])))
    check("madde seçimi yazımı", madde_secimi("1-3, 53/A, geçici 2, ek 1") == {"m1", "m2", "m3", "m53a", "gm2", "em1"}, madde_secimi("1-3, 53/A, geçici 2, ek 1"))

    ozel = depo.olustur("Özel deneme", sahip=5)
    check("özel ya da işlenmemiş kütüphane ana kütüphane olamaz", hata(lambda: depo.varsayilan_yap(ozel["id"])))
    depo.varsayilan_yap(b["id"])
    ortam = os.environ.pop("VARSAYILAN_KUTUPHANE")
    check("ana kütüphane seçimi", depo.varsayilan_kimlik() == b["id"] and depo.listele()[0]["id"] == b["id"])
    os.environ["VARSAYILAN_KUTUPHANE"] = ortam
    check("ana kütüphane silinemez", hata(lambda: depo.sil(b["id"])))
    depo.sil(ozel["id"])
    check("silinen kütüphane listeden çıkar, dosyaları durur", len(depo.listele()) == 2 and any((kok / "_silinenler").iterdir()))


def liste_uzunlugu_testi() -> None:
    print("\nUzun numara listesi")
    from src.ingestion.atif_kaliplari import MADDE_SONDA

    t0 = time.perf_counter()
    list(MADDE_SONDA.finditer(", ".join(str(n) for n in range(1, 400)) + " sayılı liste"))
    check("atıf araması uzun numara listesinde takılmaz", time.perf_counter() - t0 < 1.0, time.perf_counter() - t0)


def api_testleri(kok: Path) -> None:
    print("\nAPI ve yetkiler")
    from fastapi.testclient import TestClient

    from app.api import deps
    from app.main import app
    from app import user_sessions

    user_sessions.USERS_DATA_DIR = kok / "users"
    depo = KutuphaneDeposu(kok / "kutuphaneler")
    kur(depo, "Akça Üniversitesi", 7)
    kur(depo, "Bozkır Üniversitesi", 5)
    ka, kb = "akca_universitesi", "bozkir_universitesi"
    for k in (ka, kb):
        kutuphane_isle(depo, k, vektor=sahte_vektor, iliski=iliski_yok)
    os.environ["VARSAYILAN_KUTUPHANE"] = ka
    reg = deps.registry
    reg.kutuphaneler, reg.depo = KutuphaneYukleyici(depo), depo
    reg.islemler = build.IslemYoneticisi(depo)
    asil, build.kutuphane_isle = build.kutuphane_isle, lambda d, k, i: asil(d, k, i, vektor=sahte_vektor, iliski=iliski_yok)
    kisi = {"id": 990101, "email": "a@example.com", "full_name": "A", "role": "kullanici"}
    aktif = dict(kisi)
    app.dependency_overrides[deps.current_user] = lambda: dict(aktif)

    def bekle(kimlik: str) -> dict:
        for _ in range(100):
            d = c.get(f"/api/kutuphaneler/{kimlik}/durum").json()
            if not d["islem"]:
                return d
            time.sleep(0.1)
        return d

    try:
        c = TestClient(app)
        check("ilk açılışta ana kütüphane seçili", c.get("/api/state").json()["kutuphane"]["id"] == ka)
        check("kullanıcı ortak kütüphaneyi düzenleyemez", c.put(f"/api/kutuphaneler/{ka}", json={"ad": "Yeni ad"}).status_code == 403)
        check("kullanıcı ortak kütüphane oluşturamaz", c.post("/api/kutuphaneler", json={"ad": "Ortak", "ortak": True}).status_code == 403)
        r = c.post("/api/kutuphaneler", json={"ad": "Benim kütüphanem"}).json()
        kid = r["id"]
        y = c.post(f"/api/kutuphaneler/{kid}/belge", params={"ad": "Deneme Yönergesi.txt"}, content=YONERGE.format(kurum="Deneme").encode())
        check("belge yüklenir", y.status_code == 200 and y.json()["belge"]["norm_turu"] == "Yönerge", y.text)
        check("işlenmemiş kütüphane seçilemez", c.post(f"/api/kutuphaneler/{kid}/sec").status_code == 400)
        belge = {**y.json()["belge"], "norm_seviyesi": 4, "degistirilemez": True}
        c.put(f"/api/kutuphaneler/{kid}", json={"ad": "Benim kütüphanem", "belgeler": [belge]})
        d = bekle(kid)
        check("kaydedince işlenir ve yayımlanır", d["hazir"] and d["guncel"] and d["madde_sayisi"] == 3, d)
        g = c.get(f"/api/kutuphaneler/{ka}/graf").json()
        check("belgeler arası atıf grafı", len(g["nodes"]) == 3 and len(g["edges"]) == 2, g)
        g2 = c.get(f"/api/kutuphaneler/{ka}/graf", params={"belge": "mevzuat:kanun_1234"}).json()
        check("tek belgenin madde grafı", {n["id"] for n in g2["nodes"]} >= {"madde:kanun_1234_m2"} and len(g2["edges"]) == 1, g2)

        s = c.post(f"/api/kutuphaneler/{kb}/sec").json()
        check("kütüphane seçilir", s["kutuphane"]["id"] == kb)
        belgeler = c.get("/api/corpus").json()["documents"]
        m = c.post("/api/projects/start_article", json={"madde_id": f"madde:{belgeler[-1]['madde_prefix']}_m1"}).json()
        pid = m["current_project_id"]
        c.post(f"/api/kutuphaneler/{ka}/sec")
        check("kütüphane değişince masa boşalır, proje saklanır", c.get("/api/state").json()["current_project_id"] is None)
        o = c.post("/api/projects/open", json={"project_id": pid}).json()
        check("proje kendi kütüphanesinde açılır", o["kutuphane"]["id"] == kb and o["current_project_id"] == pid, o.get("detail"))

        aktif.update(id=990102, email="b@example.com")
        check("başkasının özel kütüphanesi görünmez", kid not in [k["id"] for k in c.get("/api/kutuphaneler").json()["kutuphaneler"]]
              and c.get(f"/api/kutuphaneler/{kid}").status_code == 404 and c.get(f"/api/kutuphaneler/{kid}/graf").status_code == 404
              and c.get("/api/library/document", params={"mevzuat_id": "x", "kutuphane": kid}).status_code == 404)
        aktif.update(role="yonetici")
        check("yönetici ortak kütüphane oluşturur", c.post("/api/kutuphaneler", json={"ad": "Yeni ortak", "ortak": True}).json().get("ortak") is True)
        buyuk = c.post(f"/api/kutuphaneler/{ka}/belge", params={"ad": "b.txt"}, content=b"a" * (26 * 1024 * 1024))
        check("çok büyük dosya reddedilir", buyuk.status_code == 413, buyuk.status_code)
        c.close()
    finally:
        app.dependency_overrides.clear()
        build.kutuphane_isle = asil


def main() -> int:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        depo_testleri(Path(tmp) / "a")
        liste_uzunlugu_testi()
        api_testleri(Path(tmp) / "b")
    print(f"\n{gecen}/{toplam} kontrol geçti.")
    return 0 if gecen == toplam else 1


if __name__ == "__main__":
    sys.exit(main())
