"""
Şartname modülü testi (tests/test_sartname.py). LLM ve ağ gerekmez; geçici klasörde çalışır.

Maddelere ayırma (PDF, Word, metin), Word otomatik numaraları, yanıltıcı sayılar, alıntı doğrulaması,
arka plan işleme (hata, devam, silme), alt sistemler, uygunluk takibi, teklif
kontrolü, risk taraması, değişiklik karşılaştırma, taranmış PDF, soru sorma, Excel çıktısı, arama ve API uç noktalarının kullanıcı ayrımı.
"""

from __future__ import annotations

import os
import re
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import httpx  # noqa: E402
import numpy as np  # noqa: E402
import pymupdf  # noqa: E402
from docx import Document  # noqa: E402

from src.sartname import isler, store as store_mod  # noqa: E402
from src.sartname.extractor import Gereksinim, GereksinimListesi, dogrulandi_mi, gruplara_bol  # noqa: E402
from src.sartname.grouper import AltSistemListesi, AtamaListesi, OZET_KARAKTER, belge_ozeti  # noqa: E402
from src.sartname.degisiklik import ZeyilKaydi, ZeyilListesi, kelime_farki, tam_karsilastir  # noqa: E402
from src.sartname.excel import excel_yaz  # noqa: E402
from src.sartname.parser import Satir, SartnameOkunamadi, ayrim_uyarisi, maddelere_ayir, satirlari_oku, tur_tahmin  # noqa: E402
from src.sartname.risk import CeliskiListesi, RiskListesi, aday_ciftler  # noqa: E402
from src.sartname.ocr import ocr_satirlari  # noqa: E402
from src.sartname.soru import Cevap  # noqa: E402
from src.sartname.takip import takip_excel  # noqa: E402
from src.sartname.teklif import PARCA_KARAKTER, DegerlendirmeListesi, parcala  # noqa: E402

GECEN = TOPLAM = 0


def check(ad: str, kosul: object, ayrinti: object = "") -> None:
    global GECEN, TOPLAM
    TOPLAM += 1
    GECEN += bool(kosul)
    print(f"  [{'OK' if kosul else 'HATA'}] {ad}" + (f" ({ayrinti})" if ayrinti != "" and not kosul else ""))


TEKNIK = """DİZÜSTÜ BİLGİSAYAR TEKNİK ŞARTNAMESİ
1. KONU
Bu şartname 50 adet dizüstü bilgisayar alımını kapsar.
2. TEKNİK ÖZELLİKLER
2.1. İşlemci en az
2.5 GHz hızında olacaktır.
2.2. Bellek en az 16 GB olacaktır. Teslim tarihi
12.05.2027 olarak belirlenmiştir.
2.3. Aşağıdaki belgeler verilecektir:
1. Garanti belgesi
2. CE belgesi
2.3.1. Belgeler Türkçe olacaktır.
3. TESLİM
3.1. Teslim süresi 30 takvim günüdür.
3.2. Gecikilen her gün için %0,05 ceza kesilir."""

SOZLESME = """Madde 1 - Tarafların bilgileri
1.1. Taraflar aşağıda gösterilmiştir.
Madde 2 - Gecikme cezası
2.1. Gecikme cezası günlük binde beştir.
1. ilk ihtar yazılı yapılır,
2. ikinci ihtarda sözleşme feshedilir.
Madde 3 - Ödeme
3.1. Ödeme 45 gün içinde yapılır."""


def satirlar(metin: str) -> list:
    return [Satir(s, None, True) for s in metin.splitlines()]


class SahteLLM:
    """Her maddeden metnin kendisini alıntılayan bir gereksinim üretir."""

    def __init__(self) -> None:
        self.bozuk = ""
        self.gorulen: list = []
        self.atla = False
        self.zeyil: list = []
        self.cevap = lambda k: {"cevap": ""}

    def _incele(self, user_prompt: str, model: type) -> object:
        if self.bozuk == model.__name__:
            raise RuntimeError("EvrenLLMClient sahte hata")
        if model is RiskListesi:
            return RiskListesi(riskler=[
                {"kaynak": k, "tur": "AGIR_CEZA", "seviye": "ORTA", "aciklama": "Ceza üst sınırı yok", "alinti": "%0,05 ceza kesilir", "soru": "Üst sınır nedir?"}
                for k, m in re.findall(r"\[(K\d+)\][^\n]*\n(.+)", user_prompt) if "ceza" in m
            ] + [{"kaynak": "K1", "tur": "BELIRSIZ", "seviye": "DUSUK", "aciklama": "Piyasada oran %7", "alinti": "Bu şartname 50 adet"},
                 {"kaynak": "K99", "tur": "MALI", "seviye": "YUKSEK", "aciklama": "x", "alinti": "y"}][: 2 if "[K1] Madde 1 " in user_prompt else 0])
        if model is Cevap:
            self.gorulen.append(user_prompt)
            k = {m: e for e, m in re.findall(r"\[(K\d+)\] Madde (\S+)", user_prompt)}
            return Cevap(**{"bulundu": True, "kaynaklar": [], **self.cevap(k)})
        if model is CeliskiListesi:
            self.gorulen.append(user_prompt)
            return CeliskiListesi(celiskiler=[
                {"cift": c, "seviye": "YUKSEK", "aciklama": "Süreler farklı", "alinti_a": a, "alinti_b": b, "soru": "Hangisi?"}
                for c, a, b in re.findall(r"\[(C\d+)\]\nA\) [^:]*: (.+?)\nB\) [^:]*: (.+?)(?=\n\n)", user_prompt, re.S) if "Teslim" in a and "Teslim" in b])
        return ZeyilListesi(degisiklikler=self.zeyil)

    def _teklif(self, user_prompt: str) -> DegerlendirmeListesi:
        if self.bozuk == "TEKLIF":
            raise RuntimeError("EvrenLLMClient sahte hata")
        self.gorulen.append(user_prompt)
        cikti = []
        for k, ifade in re.findall(r'\[(R\d+)\][^\n]*ifade: "([^"\n]*)', user_prompt):
            if "Bellek" in ifade:
                cikti.append({"gereksinim": k, "durum": "KARSILIYOR", "kaynak": "T99", "alinti": "32 GB bellek", "deger": "32 GB", "aciklama": "Yeterli"})
            elif "Teslim süresi" in ifade:
                cikti.append({"gereksinim": k, "durum": "KARSILAMIYOR", "kaynak": "T1", "alinti": "teslimat 60 gün", "deger": "60 gün", "aciklama": "Uzun"})
            elif "ceza" in ifade:
                cikti.append({"gereksinim": k, "durum": "KARSILIYOR", "kaynak": "T1", "alinti": "cezayı kabul ederiz", "aciklama": "Uydurma"})
            elif "Türkçe" in ifade and not self.atla:
                self.atla = True  # ilk seferinde atlanır, ikinci soruşta cevaplanır
            else:
                cikti.append({"gereksinim": k, "durum": "BELIRTILMEMIS", "alinti": "x", "aciklama": "Yok"})
        return DegerlendirmeListesi(degerlendirmeler=cikti)

    def _grupla(self, user_prompt: str, model: type) -> object:
        if self.bozuk == "GRUP":
            raise RuntimeError("EvrenLLMClient sahte hata")
        if model is AltSistemListesi:
            self.gorulen.append(user_prompt)
            return AltSistemListesi(alt_sistemler=[
                {"ad": "Donanım", "aciklama": "Cihazlar"}, {"ad": "Teslimat", "aciklama": "Lojistik"},
                {"ad": "donanım", "aciklama": "tekrar"}, {"ad": "Genel hükümler", "aciklama": "x"}, {"ad": "Boş", "aciklama": "x"}])
        atamalar = []
        for k, metin in re.findall(r"\[(K\d+)\][^\n]*\n(.+)", user_prompt):
            if "Bellek" in metin:
                atamalar.append({"kaynak": k, "grup": "G1", "ilgili": ["G2", "G1", "G77", "GENEL"]})
            elif "ceza" in metin:
                atamalar.append({"kaynak": k, "grup": "GENEL", "ilgili": ["G1"]})
            elif "Türkçe" in metin:
                atamalar.append({"kaynak": k, "grup": "G99"})  # olmayan alt sistem
            elif "Teslim süresi" in metin:
                atamalar.append({"kaynak": k, "grup": "[g2]"})
            else:
                atamalar.append({"kaynak": k, "grup": "G1"})
        return AtamaListesi(atamalar=atamalar + [{"kaynak": "K99", "grup": "G1"}])

    def generate_structured_output(self, user_prompt: str, response_model: type = GereksinimListesi, **_: object) -> object:
        if response_model in (RiskListesi, CeliskiListesi, ZeyilListesi, Cevap):
            return self._incele(user_prompt, response_model)
        if response_model is DegerlendirmeListesi:
            return self._teklif(user_prompt)
        if response_model is not GereksinimListesi:
            return self._grupla(user_prompt, response_model)
        if self.bozuk and self.bozuk in user_prompt:
            raise RuntimeError("EvrenLLMClient sahte hata")
        bloklar = re.findall(r"\[(K\d+)\][^\n]*\n(.+)", user_prompt)
        self.gorulen += [m for _, m in bloklar]
        return GereksinimListesi(gereksinimler=[
            Gereksinim(kaynak=k, tur="TEKNIK", ozet="Özet", alinti=m) for k, m in bloklar
        ] + [Gereksinim(kaynak="K99", tur="TEKNIK", ozet="Uydurma kaynak", alinti="yok")])


def sahte_embed(metinler: list, **_: object) -> np.ndarray:
    anahtar = ("ceza", "bellek", "teslim", "ghz")
    v = np.array([[m.lower().count(a) + 0.01 for a in anahtar] for m in metinler], dtype=np.float32)
    return v / np.linalg.norm(v, axis=1, keepdims=True)


def bekle(depo: store_mod.SartnameStore, sid: str) -> dict:
    for _ in range(200):
        d = depo.getir(sid)
        if d["durum"] != "ISLENIYOR":
            return d
        time.sleep(0.02)
    raise AssertionError("işlem bitmedi")


def ayristirma(tmp: Path) -> None:
    print("Maddelere ayırma")
    ms = maddelere_ayir(satirlar(TEKNIK))
    nolar = [m["no"] for m in ms if m["no"]]
    check("teknik şartname madde numaraları", nolar == ["1", "2.1", "2.2", "2.3", "2.3.1", "3.1", "3.2"], nolar)
    m = {x["no"]: x for x in ms}
    check("'2.5 GHz' madde sayılmıyor", "2.5 GHz" in m["2.1"]["metin"])
    check("tarih madde sayılmıyor", "12.05.2027" in m["2.2"]["metin"])
    check("iç liste maddede kalıyor", "2. CE belgesi" in m["2.3"]["metin"])
    check("üst başlık yolu", m["2.3.1"]["baslik"] == "TEKNİK ÖZELLİKLER › Aşağıdaki belgeler verilecektir", m["2.3.1"]["baslik"])
    birlesik = " ".join(f"{x['no']} {x['bolum']} {x['baslik']} {x['metin']}" for x in ms)
    kayip = [k for k in re.findall(r"\w+", TEKNIK) if k not in birlesik]
    check("hiçbir kelime kaybolmuyor", not [k for k in kayip if k not in "DİZÜSTÜ BİLGİSAYAR TEKNİK ŞARTNAMESİ"], kayip)

    ms = maddelere_ayir(satirlar(SOZLESME))
    check("'Madde N' biçimi", [x["no"] for x in ms] == ["1.1", "2.1", "3.1"], [x["no"] for x in ms])
    check("'Madde N' belgesinde iç liste", "ikinci ihtarda" in ms[1]["metin"] and ms[1]["baslik"] == "Gecikme cezası")

    iki = maddelere_ayir(satirlar("A BÖLÜMÜ\n1. Birinci hüküm uygulanır.\n2. İkinci hüküm uygulanır.\nB BÖLÜMÜ\n1. Yeni hüküm uygulanır."))
    check("bölümde numara baştan başlıyor", [(x["bolum"], x["no"]) for x in iki] == [("A BÖLÜMÜ", "1"), ("A BÖLÜMÜ", "2"), ("B BÖLÜMÜ", "1")], iki)
    ic = maddelere_ayir(satirlar("1. KONU\n2. KAPSAM\n1. KONU\nKonu metni burada.\n2. KAPSAM\nKapsam metni burada."))
    check("noktasız içindekiler atlanıyor", [(x["no"], x["metin"]) for x in ic] == [("1", "Konu metni burada."), ("2", "Kapsam metni burada.")], ic)
    # Kısa maddeler başlık sanılıp atılmaz; metni rakamla başlayan madde de ayrılır (gerçek bir DHMİ şartnamesinden)
    kisa = maddelere_ayir(satirlar(
        "1. PANO\n1.1. PLC İşlemci\n1.1.1. 32-bit işlemci, 512 KB program.\n1.1.2. Koruma sınıfı: IP20.\n"
        "1.2. KABLO RENKLERİ\n1.2.1. Nötr: Mavi\n1.2.2. 24 VDC Pozitif: Kırmızı\n2. STANDARTLAR\n2.1. IEC 60204-1 (Makine Güvenliği)\n"
        "2.2. CE işaretleme gereklilikleri\n2.3. Tesis 15.10. 2026 tarihinde teslim edilecektir."))
    check("kısa ve rakamla başlayan maddeler kaybolmuyor",
          [x["no"] for x in kisa] == ["1.1.1", "1.1.2", "1.2.1", "1.2.2", "2.1", "2.2", "2.3"], [x["no"] for x in kisa])
    check("kısa maddenin metni ve üst başlığı doğru",
          (kisa[4]["metin"], kisa[4]["baslik"], kisa[3]["metin"]) == ("IEC 60204-1 (Makine Güvenliği)", "STANDARTLAR", "24 VDC Pozitif: Kırmızı"), kisa[3:5])
    tarih = maddelere_ayir(satirlar("1. SÜRE\n1.1. İşin teslim tarihi aşağıdaki gibidir ve kesindir:\n1.2. 2026 yılı sonuna kadar iş bitirilecektir."))
    check("yılla başlayan satır madde sayılmıyor", [x["no"] for x in tarih] == ["1.1"], tarih)
    duz = maddelere_ayir(satirlar("\n".join(["Numarasız bir paragraf cümlesi. " * 10] * 12)))
    check("numarasız belge parçalara bölünüyor", len(duz) > 1 and all(x["metin"] for x in duz))

    # Word: otomatik numara ve tablo
    d = Document()
    for metin in ("Yüklenici cihazları kuracaktır ve çalışır teslim edecektir.", "Yüklenici personele eğitim verecektir."):
        d.add_paragraph(metin, style="List Number")
    t = d.add_table(rows=1, cols=2)
    t.cell(0, 0).text, t.cell(0, 1).text = "Bellek", "16 GB"
    d.save(tmp / "a.docx")
    ms = maddelere_ayir(satirlari_oku(tmp / "a.docx"))
    check("Word otomatik numaraları okunuyor", [x["no"] for x in ms] == ["1", "2"], ms)
    check("Word tablosu okunuyor", "Bellek | 16 GB" in ms[-1]["metin"], ms[-1]["metin"])

    # PDF: üst bilgi, sayfa numarası, aynı hizada ayrı duran numara
    pdf = pymupdf.open()
    for i in range(1, 5):
        s = pdf.new_page()
        s.insert_text((60, 30), "X Kurumu Teknik Sartnamesi")
        s.insert_text((60, 200), f"{i}.")
        s.insert_text((100, 200), f"Cihaz {i} numarali testten basariyla gecmis olacaktir.")
        s.insert_text((290, 820), f"{i} / 4")
    pdf.save(tmp / "b.pdf")
    ms = maddelere_ayir(satirlari_oku(tmp / "b.pdf"))
    check("PDF maddeleri ve sayfaları", [(x["no"], x["sayfa"]) for x in ms] == [("1", 1), ("2", 2), ("3", 3), ("4", 4)], ms)
    check("PDF üst/alt bilgisi ayıklanıyor", not any("Kurumu" in x["metin"] or "/ 4" in x["metin"] for x in ms))

    # Üst bilgi tablosu sayfa kenarından aşağı taşıyor
    tablo = pymupdf.open()
    for i in (1, 2, 3):
        s = tablo.new_page()
        s.insert_text((60, 150), f"Sayfa No : Sayfa {i} / 3")
        s.insert_text((60, 200), f"{i}. Cihaz {i} numarali testten basariyla gecmis olacaktir.")
    tablo.save(tmp / "tablo.pdf")
    ms = maddelere_ayir(satirlari_oku(tmp / "tablo.pdf"))
    check("sayfa numarası satırı madde metnine karışmıyor", len(ms) == 3 and not any("Sayfa" in x["metin"] for x in ms), ms)

    # İki dilli FIA belgesi (Appendix J): kod | Fransızca | İngilizce. Yalnızca İngilizcesi alınır.
    fia = pymupdf.open()
    kalin = {"fontname": "hebo", "fontsize": 7}
    for sayfa_no in (1, 2):
        s = fia.new_page(width=842, height=595)
        s.insert_text((700, 35), "Appendix J - Article 261", fontsize=7)
        if sayfa_no == 1:
            s.insert_text((55, 80), "603-0", **kalin)
            s.insert_text((400, 80), "TRANSMISSION / GEARBOX SECTION", **kalin)
            s.insert_text((55, 100), "603-b0", **kalin)
            s.insert_text((169, 100), "Boite de vitesses", **kalin)
            s.insert_text((481, 100), "Gearbox", **kalin)
            satirlar_ = [("603-b1", "Doit etre homologuee en VRa2 et ne pas depasser " + "x" * 50, "The gearbox must be homologated."),
                         ("603-b2", "Le nombre de rapports est de 5.", "The number of gears is limited to 5."),
                         ("604-2-bis", "Le carter est libre.", "The housing is free and"), ("", "suite", "may be reinforced.")]
        else:
            satirlar_ = [("", "suite", "Continued on the next page."), ("605-1", "Masse 55 kg.", "Minimum mass is 55 kg."),
                         ("605-2", "Libre.", "Free."), ("605-3", "Interdit.", "Prohibited.")]
        for i, (kod, fr, en) in enumerate(satirlar_):
            for x, m in ((55, kod), (169, fr), (481, en)):
                if m:
                    s.insert_text((x, 130 + 15 * i), m, fontsize=8)
        if sayfa_no == 2:  # iki sütunun tek satırda tutulduğu yer
            s.insert_text((55, 200), "606-1", fontsize=8)
            s.insert_text((169, 200), "Les cales sont libres." + " " * 109 + "Shims are free.", fontsize=8)
    fia.save(tmp / "fia.pdf")
    ms = maddelere_ayir(satirlari_oku(tmp / "fia.pdf"))
    check("iki dilli FIA belgesinin kodları madde oluyor",
          [x["no"] for x in ms] == ["603-b1", "603-b2", "604-2-bis", "605-1", "605-2", "605-3", "606-1"], [x["no"] for x in ms])
    check("yalnızca İngilizce sütun okunuyor, sayfa sonunda madde sürüyor",
          ms[0]["metin"] == "The gearbox must be homologated." and ms[2]["metin"] == "The housing is free and may be reinforced. Continued on the next page.", ms)
    check("tek satırda duran iki dil ayrılıyor", ms[-1]["metin"] == "Shims are free.", ms[-1])
    check("iki dilli belgede bölüm ve alt başlık", (ms[0]["bolum"], ms[0]["baslik"], ms[3]["sayfa"]) == ("GEARBOX SECTION", "Gearbox", 2), ms[0])

    iki_sayfa = pymupdf.open()
    for i in (1, 2):
        s = iki_sayfa.new_page()
        s.insert_text((60, 30), "X Kurumu Teknik Sartnamesi")
        s.insert_text((60, 200), f"{i}. Cihaz {i} numarali testten basariyla gecmis olacaktir.")
    iki_sayfa.save(tmp / "c.pdf")
    ms = maddelere_ayir(satirlari_oku(tmp / "c.pdf"))
    check("iki sayfalık PDF'te üst bilgi ayıklanıyor", len(ms) == 2 and not any("Kurumu" in x["metin"] for x in ms), ms)

    bos = pymupdf.open()
    bos.new_page()
    bos.save(tmp / "bos.pdf")
    (tmp / "bozuk.docx").write_bytes(b"degil")
    for ad, dosya in (("taranmış PDF", "bos.pdf"), ("bozuk Word", "bozuk.docx")):
        try:
            satirlari_oku(tmp / dosya)
            check(f"{ad} anlaşılır hata veriyor", False)
        except SartnameOkunamadi:
            check(f"{ad} anlaşılır hata veriyor", True)
    check("tür tahmini", (tur_tahmin("x.pdf", satirlar(TEKNIK)), tur_tahmin("İdari Şartname.pdf", []), tur_tahmin("sozlesme_tasarisi.docx", []))
          == ("teknik", "idari", "sozlesme"))


def bicimler(tmp: Path) -> None:
    print("Farklı numaralama biçimleri")
    nolar = lambda metin: [x["no"] for x in maddelere_ayir(satirlar(metin))]  # noqa: E731
    doldur = lambda n: f"Bu hüküm {n} için geçerlidir ve uygulanır."  # noqa: E731

    f1 = [f"C{a}.{b}.{c}" for a in (1, 2, 3) for b in (1, 2) for c in (1, 2)]
    metin = "\n".join(f"{n} {doldur('araç')}" + ("\nC1.1.2 uyarınca ölçülür.\n1.3 and 1.45 arasında olmalıdır." if n == "C2.1.2" else "") for n in f1)
    check("harfli numara (F1): C3.5.1", nolar(metin) == f1, nolar(metin))
    fs = [("A", "1.1"), ("A", "1.2"), ("T", "1.1.1"), ("T", "1.1.2"), ("T", "2.1.1"), ("EV", "1.1.1"), ("EV", "1.1.2"), ("EV", "4.1.1"), ("EV", "4.1.2")]
    fs_metin = "\n".join(f"{h} {n} {doldur('takım')}" for h, n in fs * 1) + "\n" + "\n".join(f"{h} 9.{i} {doldur('ek')}" for h in ("T", "EV") for i in (1, 2, 3))
    check("harfli numara (Formula Student): EV 4.1.2", nolar(fs_metin)[:9] == [h + n for h, n in fs], nolar(fs_metin))
    req = "\n".join(f"REQ-{i:03d} Sistem {i}. işlevi sağlayacaktır.\nISO-9001 belgesi sunulacaktır." for i in range(1, 11))
    check("kimlikli gereksinim: REQ-001", nolar(req) == [f"REQ-{i:03d}" for i in range(1, 11)], nolar(req))

    atlayan = "\n".join(f"{n} {doldur('iş')}" for n in ("1.1", "1.2", "2.1", "14.3", "14.4", "18.1", "18.1.1", "18.1.2", "18.2", "25.1", "25.2"))
    check("numara atlayan belgede sonraki maddeler kaybolmuyor", len(nolar(atlayan)) == 11 and nolar(atlayan)[-1] == "25.2", nolar(atlayan))
    basliklar = ["GENEL ŞARTLAR", "KAPSAM", "TESLİM SÜRESİ", "CEZA HÜKÜMLERİ", "GARANTİ", "KABUL"]
    ic = "İÇİNDEKİLER\n" + "\n".join(f"{i}. {b} {i + 2}" for i, b in enumerate(basliklar, 1)) + "\n"
    ic += "\n".join(f"{i}. {b}\n{i}.1 {doldur(b)}\n{i}.2 {doldur(b)}" for i, b in enumerate(basliklar, 1))
    ms = maddelere_ayir(satirlar(ic))
    check("noktasız içindekiler atlanıyor", [x["no"] for x in ms] == [f"{i}.{j}" for i in range(1, 7) for j in (1, 2)] and ms[4]["baslik"] == "TESLİM SÜRESİ", ms)
    liste = "\n".join(f"{i}.1. {doldur('a')}\n{i}.2. Aşağıdakiler sunulur:\n" + "\n".join(f"{k}) Belge {k}" for k in range(1, 8)) for i in range(1, 6))
    check("iç liste sırayı bozmuyor", nolar(liste) == [f"{i}.{j}" for i in range(1, 6) for j in (1, 2)], nolar(liste))

    # Gazete gibi iki sütunlu sayfa: önce sol, sonra sağ sütun
    pdf = pymupdf.open()
    for sayfa_no in (1, 2):
        s = pdf.new_page()
        for i in range(12):
            k = i // 2 + 1
            for x, bolum in ((50, 2 * sayfa_no - 1), (310, 2 * sayfa_no)):
                s.insert_text((x, 120 + 40 * i), f"{bolum}.{k} Sutun {bolum} hukmu {k}" if i % 2 == 0 else f"devami {bolum}-{k} burada biter.", fontsize=9)
    pdf.save(tmp / "sutun.pdf")
    ms = maddelere_ayir(satirlari_oku(tmp / "sutun.pdf"))
    check("iki sütunlu sayfa doğru sırayla okunuyor", [x["no"] for x in ms] == [f"{b}.{k}" for b in range(1, 5) for k in range(1, 7)]
          and all(x["metin"].endswith(f"devami {x['no'].replace('.', '-')} burada biter.") for x in ms), ms[:3])

    check("harfli numarayla arama", [isler.kod_uyanlar(q, ["C3.5", "C3.5.1", "C3.50", "C35.1"]) for q in ("c 3.5.1", "C3.5", "madde C3.5")] == [[1], [0, 1], [0, 1]])
    check("cümlede harfli numara ve kimlik", isler.cumledeki_kodlar("C3.5.1 ve REQ-007 ne diyor", ["C3.5", "C3.5.1", "REQ-007"]) == [1, 2])
    uzun = [{"no": "1", "baslik": "", "metin": "x"}, {"no": "19.5", "baslik": "", "metin": "x" * 13000}]
    check("yanlış ayrılma uyarısı", "19.5" in ayrim_uyarisi(uzun) and not ayrim_uyarisi(uzun[:1]) and "numarası bulunamadı" in ayrim_uyarisi(maddelere_ayir(satirlar("\n".join(["Numarasız bir cümle. " * 10] * 12)))))


def dogrulama() -> None:
    print("Alıntı doğrulaması")
    kaynak = "Teslim süresi 30 takvim\ngünüdür."
    g = lambda **k: Gereksinim(**{"kaynak": "K1", "tur": "SURE", "ozet": "Teslim 30 gündür", "alinti": "30 takvim günüdür", "deger": "30 takvim günü", **k})  # noqa: E731
    check("doğru alıntı geçiyor", dogrulandi_mi(g(), kaynak))
    check("metinde olmayan alıntı yakalanıyor", not dogrulandi_mi(g(alinti="60 takvim günüdür"), kaynak))
    check("özetteki yanlış sayı yakalanıyor", not dogrulandi_mi(g(ozet="Teslim 45 gündür"), kaynak))
    gruplar = gruplara_bol([{"metin": "x" * 3000}, {"metin": "x" * 3000}, {"metin": "x" * 9000}, {"metin": "x"}])
    check("gruplama bütün maddeleri içeriyor", sum(map(len, gruplar)) == 4 and len(gruplar) == 4, [len(x) for x in gruplar])


def depo(tmp: Path) -> None:
    print("Saklama, işleme, arama")
    llm = SahteLLM()
    d = store_mod.SartnameStore(tmp / "depo", llm=llm)
    d._yeniden_sirala = lambda sorgu, adaylar, kayitlar: adaylar  # type: ignore[method-assign]
    o = d.yukle("..\\..\\Teknik.txt", TEKNIK.encode("utf-8"))
    b = bekle(d, o["id"])
    check("işlem tamamlanıyor", b["durum"] == "HAZIR" and b["islenen_sayisi"] == b["madde_sayisi"], b["durum"])
    check("dosya adındaki yol atılıyor", b["dosya"] == "Teknik.txt")
    check("uydurma kaynaklı kayıt atılıyor", b["gereksinim_sayisi"] == b["madde_sayisi"])
    check("arama ilgili maddeyi ilk sıraya koyuyor", d.ara("gecikme cezası")["sonuclar"][0]["no"] == "3.2")
    check("madde numarasıyla arama", [x["no"] for x in d.ara("madde 2.3")["sonuclar"]] == ["2.3", "2.3.1"])
    kodlu = store_mod.SartnameStore(tmp / "kodlu", llm=SahteLLM())
    kodlu._yeniden_sirala = lambda sorgu, adaylar, kayitlar: adaylar  # type: ignore[method-assign]
    bekle(kodlu, kodlu.yukle("fia.pdf", (tmp / "fia.pdf").read_bytes())["id"])
    bul = lambda q: [x["no"] for x in kodlu.ara(q)["sonuclar"]]  # noqa: E731
    for q in ("603-B1", "603 b1", "603b1", "603.b1", "Madde 603 B1", "article 603–b1", "603 b1?"):
        check(f"FIA koduyla arama: {q}", bul(q) == ["603-b1"], bul(q))
    check("kodun başıyla arama", (bul("madde 603"), bul("603 b"), bul("604 2")) == (["603-b1", "603-b2"], ["603-b1", "603-b2"], ["604-2-bis"]))
    check("cümledeki kod ilk sırada", bul("605-1 maddesindeki housing")[0] == "605-1" and bul("603 b2 ne diyor")[0] == "603-b2", bul("603 b2 ne diyor"))
    check("benzer sayı kod sanılmıyor", isler.kod_uyanlar("55 kg", ["605-1", "603-b1"]) == [] and isler.kod_uyanlar("603-1", ["603-10", "603-1"]) == [1]
          and isler.kod_uyanlar("603", ["603-01", "603-b1", "6030-1"]) == [0, 1]
          and isler.cumledeki_kodlar("605 1 adet", ["605-1"]) == [] and isler.kod_uyanlar("503 ecl1", ["503-écl1"]) == [0])
    kid = kodlu.listele()[0]["id"]
    kodlu._llm.zeyil = [
        ZeyilKaydi(madde_no="Article 603 b2", islem="IBARE", eski_ifade="limited to 5", yeni_metin="limited to 6"),
        ZeyilKaydi(madde_no="604-2-bis", islem="CIKARILDI"),
        ZeyilKaydi(madde_no="603-b3", islem="EKLENDI", yeni_metin="Reverse gear is mandatory."),
    ]
    zy = "Article 603 b2: limited to 5 -> limited to 6\nArticle 604-2-bis is deleted.\nNew 603-b3: Reverse gear is mandatory.\n" * 2
    kz = kodlu.degisiklik_yukle(kid, "z.txt", zy.encode("utf-8"), "zeyilname")
    for _ in range(200):
        kz = kodlu.degisiklik_getir(kid, kz["id"])
        if not kz["ilerleme"]:
            break
        time.sleep(0.05)
    check("FIA kodlu şartnamede zeyilname maddeyi buluyor", len(kz["farklar"]) == 3 and all(f["dogrulandi"] for f in kz["farklar"]), kz["farklar"])
    ks = bekle(kodlu, kodlu.degisiklik_uygula(kid, kz["id"])["id"])
    check("FIA kodlu şartnameden yeni sürüm", [x["no"] for x in ks["maddeler"]] == ["603-b1", "603-b2", "603-b3", "605-1", "605-2", "605-3", "606-1"]
          and "limited to 6" in ks["maddeler"][1]["metin"], ks["maddeler"])
    check("noktalı numaralar karışmıyor", isler.kod_uyanlar("5.2", ["5.2", "52.1"]) == [])

    def servis_yok(*_: object, **__: object) -> None:
        raise RuntimeError("servis yok")

    store_mod.embed_texts = servis_yok
    r = d.ara("bellek")
    check("servis yokken kelime araması sürüyor", not r["anlamsal"] and r["sonuclar"][0]["no"] == "2.2")

    llm.bozuk, llm.gorulen = "İşlemci", []
    eski, store_mod.gruplara_bol = store_mod.gruplara_bol, lambda ms: [[m] for m in ms]
    s = bekle(d, d.yukle("Teknik2.txt", TEKNIK.encode("utf-8"))["id"])
    check("hatalı madde kaydı YARIM bırakıyor", s["durum"] == "YARIM" and s["hata"] and s["islenen_sayisi"] == s["madde_sayisi"] - 1, s["durum"])
    store_mod.embed_texts, llm.bozuk, llm.gorulen = sahte_embed, "", []
    d.islemeyi_baslat(s["id"])
    s = bekle(d, s["id"])
    check("devam yalnızca eksik maddeyi işliyor", s["durum"] == "HAZIR" and len(llm.gorulen) == 1 and not s["hata"], llm.gorulen)
    store_mod.gruplara_bol = eski

    # Hız sınırı: 429 beklenip yeniden denenir, başka hata hemen iletilir
    def hata(kod: int) -> httpx.HTTPStatusError:
        istek = httpx.Request("POST", "http://test")
        return httpx.HTTPStatusError("x", request=istek, response=httpx.Response(kod, request=istek))

    def dene(yanitlar: list) -> object:
        def cagri() -> str:
            y = yanitlar.pop(0)
            if isinstance(y, Exception):
                raise y
            return y
        try:
            return isler.hiz_sinirina_uy(cagri)
        except httpx.HTTPStatusError as exc:
            return exc.response.status_code

    beklemeler, isler.HIZ_SINIRI_BEKLEME = isler.HIZ_SINIRI_BEKLEME, (0.0, 0.0, 0.0)
    kalan = [hata(400), "tamam"]
    check("429 yeniden deneniyor, 400 denenmiyor", dene([hata(429), hata(429), "tamam"]) == "tamam" and dene(kalan) == 400 and len(kalan) == 1)
    check("sürekli 429 sonunda hata veriyor", dene([hata(429)] * 4) == 429)
    isler.HIZ_SINIRI_BEKLEME = beklemeler

    d.sil(s["id"])
    check("silinen kayıt listeden çıkıyor", [x["id"] for x in d.listele()] == [o["id"]] and not (tmp / "depo" / s["id"]).exists())
    try:
        d.getir("../../app")
        check("kimlikle dizin dışına çıkılamıyor", False)
    except store_mod.SartnameBulunamadi:
        check("kimlikle dizin dışına çıkılamıyor", True)
    try:
        d.yukle("bos.txt", b"kisa")
    except SartnameOkunamadi:
        pass
    check("okunamayan yükleme iz bırakmıyor", len(list((tmp / "depo").iterdir())) == 1)


def gruplama(tmp: Path) -> None:
    print("Alt sistemler")
    llm = SahteLLM()
    d = store_mod.SartnameStore(tmp / "grup", llm=llm)
    sid = d.yukle("Teknik.txt", TEKNIK.encode("utf-8"))["id"]
    bekle(d, sid)

    def bol(yonerge: str = "") -> dict:
        d.gruplamayi_baslat(sid, yonerge)
        for _ in range(200):
            g = d.getir(sid)["gruplama"]
            if not g["ilerleme"]:
                return g
            time.sleep(0.02)
        raise AssertionError("gruplama bitmedi")

    def hata(islem: object) -> str:
        try:
            islem()  # type: ignore[operator]
        except store_mod.GruplamaHatasi as exc:
            return str(exc)
        return ""

    check("bölünmemiş şartname düzenlenemiyor", hata(lambda: d.madde_tasi(sid, ["m1"], "genel")))
    llm.gorulen = []
    g = bol("iki gruba ayır")
    b = d.getir(sid)
    mid = {m["no"]: m["id"] for m in b["maddeler"]}
    check("tekrar eden, boş ve genel adlı gruplar ayıklanıyor", [x["ad"] for x in g["gruplar"]] == ["Donanım", "Teslimat", "Genel hükümler"], g["gruplar"])
    check("kullanıcı isteği modele gidiyor", "iki gruba ayır" in llm.gorulen[0])
    check("her madde tam bir gruba atanıyor", set(g["atama"]) == {m["id"] for m in b["maddeler"]})
    check("ortak alt sistem yalnızca geçerli olanlar", g["atama"][mid["2.2"]] == {"grup": "g1", "ilgili": ["g2"], "belirsiz": False}, g["atama"][mid["2.2"]])
    check("genel maddede ortak alt sistem yok", g["atama"][mid["3.2"]] == {"grup": "genel", "ilgili": [], "belirsiz": False})
    check("geçersiz atama kaybolmuyor, işaretleniyor", g["atama"][mid["2.3.1"]] == {"grup": "genel", "ilgili": [], "belirsiz": True})

    from src.sartname.word import grup_word

    (tmp / "grup.docx").write_bytes(grup_word(b, "g2"))
    belge = Document(str(tmp / "grup.docx"))
    metin = "\n".join(p.text for p in belge.paragraphs)
    check("Word paketi: kendi, ortak ve genel maddeler var, diğerleri yok",
          "Teslim süresi" in metin and "Bellek en az" in metin and "%0,05" in metin and "İşlemci" not in metin, metin)
    check("Word paketinde yalnızca ilgili gereksinimler", len(belge.tables[0].rows) == 3, len(belge.tables[0].rows))

    d.madde_tasi(sid, [mid["2.3.1"], mid["2.2"]], "g2")
    g = d.getir(sid)["gruplama"]
    check("madde taşınınca işaret ve kendine bağ kalkıyor", g["atama"][mid["2.3.1"]] == g["atama"][mid["2.2"]] == {"grup": "g2", "ilgili": [], "belirsiz": False})
    check("olmayan madde ya da grup reddediliyor", hata(lambda: d.madde_tasi(sid, ["m999"], "g1")) and hata(lambda: d.madde_tasi(sid, ["m1"], "g9")))
    d.grup_kaydet(sid, "", "Eğitim", "Personel eğitimi", "")
    d.grup_kaydet(sid, "g1", "Bilgisayar donanımı", "Cihazlar", "ABC Ltd.")
    g = d.getir(sid)["gruplama"]
    check("alt sistem ekleme ve düzenleme", [(x["id"], x["ad"], x["yuklenici"]) for x in g["gruplar"]][:3] == [
        ("g1", "Bilgisayar donanımı", "ABC Ltd."), ("g2", "Teslimat", ""), ("g3", "Eğitim", "")] and g["gruplar"][-1]["id"] == "genel")
    check("aynı ad ve boş ad reddediliyor", hata(lambda: d.grup_kaydet(sid, "g3", "TESLİMAT", "", "")) and hata(lambda: d.grup_kaydet(sid, "", " ", "", "")))
    d.grup_birlestir(sid, "g2", "g1")
    g = d.getir(sid)["gruplama"]
    check("kaldırılan grubun maddeleri hedefe geçiyor", g["atama"][mid["3.1"]]["grup"] == "g1" and "g2" not in str(g["atama"]) and len(g["gruplar"]) == 3)
    check("Genel hükümler kaldırılamıyor", hata(lambda: d.grup_birlestir(sid, "genel", "g1")))
    llm.bozuk = "GRUP"
    y = bol()
    check("başarısız bölme eski grupları bozmuyor", y["hata"] and y["gruplar"] == g["gruplar"] and y["atama"] == g["atama"])
    cok = [{"no": f"{i}.{j}", "bolum": "", "baslik": f"Başlık {i}", "metin": "uzun metin " * 60} for i in range(1, 80) for j in range(1, 15)]
    ozet = belge_ozeti(cok)
    check("çok uzun belgenin özeti sınırda, bütün başlıklar duruyor", len(ozet) <= OZET_KARAKTER and all(f"Başlık {i}\n" in ozet + "\n" for i in range(1, 80)), len(ozet))


def excel_oku(icerik: bytes) -> list:
    """[(sayfa adı, satırlar)]; dosyanın geçerli XML olduğunu da sınar."""
    import io
    import xml.etree.ElementTree as ET
    import zipfile

    ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    with zipfile.ZipFile(io.BytesIO(icerik)) as z:
        for ad in z.namelist():
            ET.fromstring(z.read(ad))
        adlar = [s.get("name") for s in ET.fromstring(z.read("xl/workbook.xml")).find("m:sheets", ns)]
        sayfalar = []
        for i, ad in enumerate(adlar, 1):
            kok = ET.fromstring(z.read(f"xl/worksheets/sheet{i}.xml"))
            sayfalar.append((ad, [["".join(c.itertext()) for c in s] for s in kok.find("m:sheetData", ns)]))
        return sayfalar


TEKLIF = """1. Kapsam
Şartnameye uygun teklifimizdir.
2. Cihazlar
Cihazlarda 32 GB bellek bulunur ve teslimat 60 gün içinde yapılır."""


def takip_ve_teklif(tmp: Path) -> None:
    print("Uygunluk takibi ve teklif")
    llm = SahteLLM()
    d = store_mod.SartnameStore(tmp / "takip", llm=llm)
    sid = d.yukle("Teknik.txt", TEKNIK.encode("utf-8"))["id"]
    b = bekle(d, sid)
    no = {m["id"]: m["no"] for m in b["maddeler"]}
    rid = {no[g["madde_id"]]: g["id"] for g in b["gereksinimler"]}
    check("gereksinim kimlikleri tekil", len(set(rid.values())) == len(b["gereksinimler"]) == 7, rid)

    def hata(islem: object) -> str:
        try:
            islem()  # type: ignore[operator]
        except (isler.IslemHatasi, SartnameOkunamadi) as exc:
            return str(exc)
        return ""

    d.takip_guncelle(sid, [rid["2.1"], rid["2.2"]], durum="KARSILIYOR", sorumlu=" Ayşe ")
    t = d.takip_guncelle(sid, [rid["2.2"]], aciklama="=2+2 stok var")
    check("toplu işaretleme, verilmeyen alan korunuyor", (t[rid["2.2"]]["durum"], t[rid["2.2"]]["sorumlu"], t[rid["2.2"]]["not"]) == ("KARSILIYOR", "Ayşe", "=2+2 stok var"), t)
    d.takip_guncelle(sid, [rid["2.1"]], durum="", sorumlu="")
    check("boşaltılan kayıt kalkıyor", list(d.getir(sid)["takip"]) == [rid["2.2"]])
    check("geçersiz durum ve kimlik reddediliyor", hata(lambda: d.takip_guncelle(sid, [rid["2.1"]], durum="X")) and hata(lambda: d.takip_guncelle(sid, ["r99"], durum="KISMEN")))
    d.gruplamayi_baslat(sid)
    while d.getir(sid)["gruplama"]["ilerleme"]:
        time.sleep(0.02)
    sayfalar = dict(excel_oku(takip_excel(d.getir(sid))))
    satir = next(s for s in sayfalar["Uygunluk"] if s[0] == "2.2")
    check("Excel: alt sistem, durum ve not", satir[2] == "Donanım" and satir[9:] == ["Karşılıyoruz", "Ayşe", "=2+2 stok var"], satir)
    check("Excel özeti toplamları tutuyor", sayfalar["Özet"][1][:3] == ["Tümü", "7", "1"] and sum(int(s[1]) for s in sayfalar["Özet"][2:]) == 7, sayfalar["Özet"])
    x = excel_oku(excel_yaz([("A/B: <uzun> " + "x" * 40, [("Ad & <b>", 10)], [["\x07a\n<b>&\"", ], [3]]), ("A/B: <uzun> " + "x" * 40, [("y", 5)], [])]))
    check("Excel özel karakter ve aynı sayfa adı", x[0][1][1] == ['a\n<b>&"'] and x[0][0] != x[1][0] and all(len(ad) <= 31 for ad, _ in x), x)

    def teklif_bekle(tid: str) -> dict:
        for _ in range(300):
            t = d.teklif_getir(sid, tid)
            if t["durum"] != "ISLENIYOR":
                return t
            time.sleep(0.02)
        raise AssertionError("teklif bitmedi")

    t = teklif_bekle(d.teklif_yukle(sid, "a.txt", TEKLIF.encode("utf-8"), "  ABC   Ltd ", "", False)["id"])
    s = t["sonuclar"]
    check("bütün gereksinimler değerlendiriliyor (atlanan yeniden soruluyor)", t["durum"] == "HAZIR" and len(s) == 7 and not t["hata"], t["durum"])
    check("firma adı ve kapsam", (t["firma"], t["kapsam"]) == ("ABC Ltd", "Bütün şartname"))
    check("yanlış etiketli ama gerçek alıntı doğrulanıyor", s[rid["2.2"]]["dogrulandi"] and s[rid["2.2"]]["yer"] == "2 Cihazlar", s[rid["2.2"]])
    check("uydurma alıntı yakalanıyor", not s[rid["3.2"]]["dogrulandi"] and t["kontrol"] == 1)
    check("bulunamayan gereksinimde alıntı tutulmuyor", s[rid["2.1"]]["durum"] == "BELIRTILMEMIS" and not s[rid["2.1"]]["alinti"])

    n = d.teklif_takibe_aktar(sid, t["id"])
    takip = d.getir(sid)["takip"]
    check("takibe aktarma elle yapılanı bozmuyor", n == 6 and takip[rid["2.2"]]["not"] == "=2+2 stok var" and takip[rid["3.1"]]["durum"] == "KARSILAMIYOR" and takip[rid["3.1"]]["sorumlu"] == "ABC Ltd")
    check("doğrulanmayan sonuç Sorulacak oluyor", takip[rid["3.2"]]["durum"] == takip[rid["2.1"]]["durum"] == "SORULACAK")

    g = teklif_bekle(d.teklif_yukle(sid, "b.txt", TEKLIF.encode("utf-8"), "", "g2", False)["id"])
    check("alt sistem kapsamı: kendi ve ortak maddeler", set(g["gereksinimler"]) == {rid["3.1"], rid["2.2"]} and (g["firma"], g["kapsam"]) == ("b", "Teslimat"), g["gereksinimler"])
    genel = teklif_bekle(d.teklif_yukle(sid, "c.txt", TEKLIF.encode("utf-8"), "", "g2", True)["id"])
    check("genel hükümler eklenebiliyor", set(genel["gereksinimler"]) == {rid["3.1"], rid["2.2"], rid["3.2"], rid["2.3.1"]})
    tablolar = excel_oku(d.teklif_excel(sid))
    satir = next(x for x in tablolar[0][1] if x[0] == "3.2")
    check("Excel karşılaştırması", [a for a, _ in tablolar][0] == "Karşılaştırma" and len(tablolar) == 4 and "Kapsam dışı" in satir, satir)

    # Uzun teklif: parçalar bölünür, yalnızca ilgili parçalar modele gider
    uzun = "\n".join(f"{i}. Bölüm {i} için " + "ilgisiz açıklama metni " * 90 for i in range(1, 16)) + "\n16. Cihazlarda 32 GB bellek bulunur ve teslimat 60 gün içinde yapılır."
    parcalar = parcala(maddelere_ayir(satirlar(uzun)))
    check("uzun maddeler bölünüyor, metin kaybolmuyor", max(len(p["metin"]) for p in parcalar) <= PARCA_KARAKTER
          and sum(p["metin"].count("ilgisiz") for p in parcalar) == 15 * 90, len(parcalar))
    llm.gorulen = []
    t = teklif_bekle(d.teklif_yukle(sid, "uzun.txt", uzun.encode("utf-8"), "Uzun", "", False)["id"])
    check("uzun teklifte ilgili parça bulunuyor", t["sonuclar"][rid["2.2"]]["dogrulandi"] and max(map(len, llm.gorulen)) < len(uzun), max(map(len, llm.gorulen)))

    llm.bozuk = "TEKLIF"
    t = teklif_bekle(d.teklif_yukle(sid, "d.txt", TEKLIF.encode("utf-8"), "", "", False)["id"])
    check("servis hatasında teklif YARIM kalıyor", t["durum"] == "YARIM" and "7 gereksinim" in t["hata"], t["hata"])
    llm.bozuk = ""
    d.teklif_isle(sid, t["id"])
    t = teklif_bekle(t["id"])
    check("teklif devam ettirilince tamamlanıyor", t["durum"] == "HAZIR" and not t["hata"])
    d.teklif_sil(sid, t["id"])
    try:
        d.teklif_getir(sid, t["id"])
        silindi = False
    except isler.TeklifBulunamadi:
        silindi = True
    check("silinen teklif bulunamıyor", silindi and d.getir(sid)["teklif_sayisi"] == 4)
    check("okunamayan teklif iz bırakmıyor", hata(lambda: d.teklif_yukle(sid, "x.txt", b"a", "", "", False)) and d.getir(sid)["teklif_sayisi"] == 4)


def risk_ve_degisiklik(tmp: Path) -> None:
    print("Risk taraması ve değişiklik karşılaştırma")
    llm = SahteLLM()
    d = store_mod.SartnameStore(tmp / "risk", llm=llm)
    sid = d.yukle("Teknik.txt", TEKNIK.encode("utf-8"))["id"]
    bekle(d, sid)

    def is_bekle(oku: object) -> dict:
        for _ in range(300):
            x = oku()  # type: ignore[operator]
            if not x["ilerleme"]:
                return x
            time.sleep(0.02)
        raise AssertionError("iş bitmedi")

    def hata(islem: object) -> str:
        try:
            islem()  # type: ignore[operator]
        except (isler.IslemHatasi, SartnameOkunamadi) as exc:
            return str(exc)
        return ""

    v = np.array([[1, 0], [0.9, 0.436], [0, 1], [-1, 0]], dtype=np.float32)
    check("çelişki adayları yakın çiftlerden, benzerlik sırasıyla", aday_ciftler(v) == [(0, 1)] or aday_ciftler(v)[0] == (0, 1) and (0, 3) not in aday_ciftler(v), aday_ciftler(v))
    llm.bozuk = "RiskListesi"
    d.risk_tara(sid)
    r = is_bekle(lambda: d.risk_getir(sid))
    check("risk taraması hatada yarım kalıyor, çelişkiler korunuyor", r["hata"] and r["taranan"] == 0 and any(b["tur"] == "CELISKI" for b in r["bulgular"]), r)
    llm.bozuk, llm.gorulen = "", []
    d.risk_tara(sid)
    r = is_bekle(lambda: d.risk_getir(sid))
    check("devam yalnızca eksikleri tarıyor", not r["hata"] and r["taranan"] == 7 and not llm.gorulen)
    b = {x["tur"]: x for x in r["bulgular"]}
    check("risk, çelişki ve doğrulama", b["AGIR_CEZA"]["dogrulandi"] and not b["BELIRSIZ"]["dogrulandi"] and len(b["CELISKI"]["maddeler"]) == 2 and "MALI" not in b, list(b))
    check("önemli bulgu başta", r["bulgular"][0]["seviye"] == "YUKSEK")
    check("bulgu kimlikleri tekil", len({x["id"] for x in r["bulgular"]}) == len(r["bulgular"]))
    d.risk_kapat(sid, b["BELIRSIZ"]["id"], True)
    check("kapatılan bulgu sayılmıyor ve sona iniyor", d.getir(sid)["risk_sayisi"] == len(r["bulgular"]) - 1 and d.risk_getir(sid)["bulgular"][-1]["kapali"])
    (tmp / "risk.docx").write_bytes(d.risk_word(sid))
    metin = "\n".join(p.text for p in Document(str(tmp / "risk.docx")).paragraphs)
    check("risk raporunda sorular var, kapatılan yok", "Üst sınır nedir?" in metin and "Piyasada" not in metin)
    d.risk_tara(sid, bastan=True)
    r = is_bekle(lambda: d.risk_getir(sid))
    check("baştan tarama öncekini siliyor", not any(x["kapali"] for x in r["bulgular"]) and r["taranan"] == 7)

    # Tam sürüm: 2.2 değişti, 2.3 yeni madde (sonrakiler kaydı), 3.2 çıkarıldı
    d.gruplamayi_baslat(sid)
    is_bekle(lambda: d.getir(sid)["gruplama"])
    b = d.getir(sid)
    rid = {m["no"]: g["id"] for m in b["maddeler"] for g in b["gereksinimler"] if g["madde_id"] == m["id"]}
    d.takip_guncelle(sid, list(rid.values()), durum="KARSILIYOR", sorumlu="Ali")
    yeni = (TEKNIK.replace("Bellek en az 16 GB", "Bellek en az 32 GB").replace("2.3.1. Belgeler", "2.4.1. Belgeler")
            .replace("2.3. Aşağıdaki", "2.3. Klavye Türkçe Q düzeninde olacaktır.\n2.4. Aşağıdaki").split("\n3.2.")[0])
    k = d.degisiklik_yukle(sid, "v2.txt", yeni.encode("utf-8"), "tam")
    ozet = {(f["tur"], f["eski_no"], f["yeni_no"]) for f in k["farklar"]}
    check("tam sürüm farkları", ozet == {("DEGISTI", "2.2", "2.2"), ("EKLENDI", "", "2.3"), ("TASINDI", "2.3", "2.4"), ("TASINDI", "2.3.1", "2.4.1"), ("CIKARILDI", "3.2", "")}, ozet)
    f = next(x for x in k["farklar"] if x["tur"] == "DEGISTI")
    check("kelime farkı ve etkilenenler", ["-", "16 "] in [list(x) for x in f["fark"]] and ["+", "32 "] in [list(x) for x in f["fark"]] and (f["alt_sistem"], f["gereksinim"], f["degerlendirilmis"]) == ("Donanım", 1, 1), f)
    check("fark parçaları metni eksiksiz veriyor", "".join(m for t, m in kelime_farki("a b c d", "a x c") if t != "-").split() == ["a", "x", "c"] and "".join(m for t, m in kelime_farki("a b c d", "a x c") if t != "+").split() == ["a", "b", "c", "d"])
    check("aynı belgede fark çıkmıyor", tam_karsilastir(b["maddeler"], maddelere_ayir(satirlar(TEKNIK))) == [])
    llm.gorulen = []
    y = bekle(d, d.degisiklik_uygula(sid, k["id"])["id"])
    no = {m["no"]: m["id"] for m in y["maddeler"]}
    islenen_metinler = " ".join(llm.gorulen)
    check("yeni sürümde yalnızca değişenler yeniden işleniyor", y["durum"] == "HAZIR" and len(llm.gorulen) == 2 and "32 GB" in islenen_metinler and "Klavye" in islenen_metinler, llm.gorulen)
    durum = {m: y["takip"].get(g["id"], {}).get("durum") for g in y["gereksinimler"] for m, i in no.items() if i == g["madde_id"]}
    check("uygunluk yalnızca değişmeyenlerde taşınıyor", durum["2.1"] == durum["2.4.1"] == "KARSILIYOR" and durum["2.2"] is None and durum["2.3"] is None, durum)
    a = y["gruplama"]["atama"]
    check("alt sistemler taşınıyor, yeni madde işaretli", a[no["2.2"]]["grup"] == "g1" and a[no["2.3"]] == {"grup": "genel", "ilgili": [], "belirsiz": True} and set(a) == set(no.values()))
    check("eski sürüm bozulmuyor", d.getir(sid)["madde_sayisi"] == 7 and y["onceki_surum"]["id"] == sid and d.degisiklik_getir(sid, k["id"])["olusan"] == y["id"])
    tablo = excel_oku(d.degisiklik_excel(sid, k["id"]))[0][1]
    check("değişiklik Excel'i", len(tablo) == 6 and any(s[2] == "Çıkarıldı" and s[3].startswith("Gecikilen") for s in tablo))

    # Zeyilname
    zeyil = """ZEYİLNAME
1- Şartnamenin 3.1 maddesi aşağıdaki şekilde değiştirilmiştir: "3.1. Teslim süresi 45 takvim günüdür."
2- 3.2 maddesindeki "%0,05" ibaresi "%0,03" olarak değiştirilmiştir.
3- 2.1 maddesi yürürlükten kaldırılmıştır.
4- "2.4. Cihazlar yeni olacaktır." maddesi eklenmiştir."""
    llm.zeyil = [
        {"madde_no": "3.1", "islem": "DEGISTI", "yeni_metin": "3.1. Teslim süresi 45 takvim günüdür."},
        {"madde_no": "Madde 3.2", "islem": "IBARE", "eski_ifade": "%0,05", "yeni_metin": "%0,03"},
        {"madde_no": "2.1", "islem": "CIKARILDI"}, {"madde_no": "2.4", "islem": "EKLENDI", "yeni_metin": "Cihazlar yeni olacaktır."},
        {"madde_no": "9.9", "islem": "DEGISTI", "yeni_metin": "Teslim süresi 45 takvim günüdür."},
        {"madde_no": "2.2", "islem": "DEGISTI", "yeni_metin": "Bellek en az 64 GB olacaktır."},
        {"madde_no": "2.3.1", "islem": "IBARE", "eski_ifade": "İngilizce", "yeni_metin": "%0,03"},
    ]
    k = d.degisiklik_yukle(sid, "z.txt", zeyil.encode("utf-8"), "zeyilname")
    k = is_bekle(lambda: d.degisiklik_getir(sid, k["id"]))
    f = {x["eski_no"] or x["yeni_no"]: x for x in k["farklar"]}
    check("zeyilname: madde, ibare, ekleme, çıkarma", all(f[n]["dogrulandi"] for n in ("3.1", "3.2", "2.1", "2.4")) and f["3.1"]["yeni_metin"] == "Teslim süresi 45 takvim günüdür." and "%0,03 ceza" in f["3.2"]["yeni_metin"], f)
    check("zeyilname: dayanaksız kayıtlar işaretleniyor", not any(f[n]["dogrulandi"] for n in ("9.9", "2.2", "2.3.1")) and "bulunamadı" in f["9.9"]["uyari"])
    y = bekle(d, d.degisiklik_uygula(sid, k["id"])["id"])
    m = {x["no"]: x["metin"] for x in y["maddeler"]}
    check("zeyilname yalnızca doğrulananları uyguluyor", list(m) == ["1", "2.2", "2.3", "2.3.1", "2.4", "3.1", "3.2"] and "45" in m["3.1"] and "%0,03" in m["3.2"] and "16 GB" in m["2.2"], m)
    check("seçimsiz uygulama reddediliyor", hata(lambda: d.degisiklik_uygula(sid, k["id"], [])))
    llm.bozuk = "ZeyilListesi"
    k = d.degisiklik_yukle(sid, "z2.txt", zeyil.encode("utf-8"), "zeyilname")
    k = is_bekle(lambda: d.degisiklik_getir(sid, k["id"]))
    check("zeyilname okunamazsa hata ve yeniden deneme", k["hata"] and not k["hazir"] and hata(lambda: d.degisiklik_uygula(sid, k["id"])))
    llm.bozuk = ""
    d.degisiklik_isle(sid, k["id"])
    k = is_bekle(lambda: d.degisiklik_getir(sid, k["id"]))
    check("yeniden deneme tamamlıyor", k["hazir"] and not k["hata"])
    d.degisiklik_sil(sid, k["id"])
    check("silinen karşılaştırma listeden çıkıyor", len(d.degisiklik_listele(sid)) == 2)


def taranmis_pdf(metinler: list) -> bytes:
    """Her öğe bir sayfa: None taranmış (yalnızca resim), metin ise normal sayfa."""
    pdf = pymupdf.open()
    for metin in metinler:
        s = pdf.new_page()
        if metin is None:
            resim = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 60, 80))
            resim.clear_with(200)
            s.insert_image(s.rect, pixmap=resim)
        else:
            for i, satir in enumerate(metin.splitlines()):
                s.insert_text((60, 150 + 20 * i), satir)
    return pdf.tobytes()


def ocr_ve_soru(tmp: Path) -> None:
    print("Taranmış PDF ve soru sorma")
    check("OCR biçimi düz metne çevriliyor", ocr_satirlari(
        "## 1. KONU\n\n**1.1.** Metin &amp; ek\n<table><tr><td>Bellek</td><td>16 GB</td></tr><tr><td>Disk</td><td>1 TB</td></tr></table>\n| A | B |\n|---|---|\n![](x.png)")
        == ["1. KONU", "1.1. Metin & ek", "Bellek | 16 GB", "Disk | 1 TB", "A | B"])
    llm = SahteLLM()
    d = store_mod.SartnameStore(tmp / "ocr", llm=llm)
    okunan: list = []
    metinler = iter([])

    def sahte_ocr(jpeg: bytes) -> str:
        okunan.append(jpeg[:2])
        m = next(metinler)
        if m is None:
            raise RuntimeError("ocr hatası")
        return m

    d._goruntu_oku = sahte_ocr  # type: ignore[method-assign]
    bir = "## 2. TEKNİK ÖZELLİKLER\n\n2.1. Bellek en az 16 GB olacaktır.\n\n2.2. Ağırlık en çok 1,8 kg olacaktır."
    pdf = taranmis_pdf(["1. KONU\n1.1. Bu sartname bilgisayar alimini ve kurulumunu kapsar, ekleriyle bir butundur.", None])
    metinler = iter([None])
    sid = d.yukle("Taranmış.pdf", pdf)["id"]
    b = bekle(d, sid)
    check("OCR hatasında kayıt YARIM ve anlaşılır mesaj", b["durum"] == "YARIM" and not b["maddeler"] and "okunamadı" in b["hata"], b["hata"])
    try:
        d.soru_sor(sid, "x")
        engellendi = False
    except isler.IslemHatasi:
        engellendi = True
    check("okunmamış belgede soru engelleniyor", engellendi)
    metinler, okunan[:] = iter([bir]), []
    d.islemeyi_baslat(sid)
    b = bekle(d, sid)
    check("devam edince tamamlanıyor; metinli ve taranmış sayfa birleşiyor", b["durum"] == "HAZIR" and b["ocr"] and [(m["no"], m["sayfa"]) for m in b["maddeler"]] == [("1.1", 1), ("2.1", 2), ("2.2", 2)], b["maddeler"])
    check("yalnızca taranmış sayfa JPEG olarak gönderiliyor", okunan == [b"\xff\xd8"], okunan)
    check("ilerleme yazısı kalkıyor", b["ilerleme"] == "")
    yol, ad = d.kaynak_dosya(sid)
    check("aslı indirilebiliyor", yol.read_bytes() == pdf and ad == "Taranmış.pdf")

    metinler = iter(["Teklifimizde 32 GB bellek bulunur ve teslimat 60 gün içinde yapılır. Ağırlık 1,5 kg olacaktır."])
    t = d.teklif_yukle(sid, "t.pdf", taranmis_pdf([None]), "", "", False)
    for _ in range(300):
        t = d.teklif_getir(sid, t["id"])
        if t["durum"] != "ISLENIYOR":
            break
        time.sleep(0.02)
    check("taranmış teklif okunuyor", t["durum"] == "HAZIR" and any(s["durum"] == "KARSILIYOR" and s["dogrulandi"] for s in t["sonuclar"].values()), t["hata"])
    metinler = iter(["1. KONU\n1.1. Bu sartname bilgisayar alimini ve kurulumunu kapsar, ekleriyle bir butundur.\n" + bir.replace("16 GB", "64 GB")])
    k = d.degisiklik_yukle(sid, "v2.pdf", taranmis_pdf([None]), "tam")
    for _ in range(300):
        k = d.degisiklik_getir(sid, k["id"])
        if not k["ilerleme"]:
            break
        time.sleep(0.02)
    check("taranmış yeni sürüm karşılaştırılıyor", k["hazir"] and k["sayac"]["DEGISTI"] == 1 and sum(k["sayac"].values()) == 1, (k["hata"], k["sayac"]))

    # Soru sorma
    def sor(soru: str, kimlik: str = sid) -> dict:
        d.soru_sor(kimlik, soru)
        for _ in range(300):
            r = d.sorular(kimlik)
            if not r["ilerleme"]:
                return r["sorular"][0]
            time.sleep(0.02)
        raise AssertionError("cevap gelmedi")

    no = {m["no"]: m["id"] for m in b["maddeler"]}
    llm.cevap = lambda k: {"cevap": f"En çok 1,8 kg [{k['2.2']}]. [K77]", "kaynaklar": [{"etiket": k["2.2"], "alinti": "en çok 1,8 kg"}]}
    c = sor("Ağırlık sınırı nedir?")
    check("cevap maddeye bağlanıyor, uydurma etiket siliniyor", c["cevap"] == f"En çok 1,8 kg [{no['2.2']}]." and c["dogrulandi"] and c["kaynaklar"] == [{"madde_id": no["2.2"], "alinti": "en çok 1,8 kg"}], c)
    llm.cevap = lambda k: {"cevap": f"En çok 2,5 kg [{k['2.2']}]", "kaynaklar": [{"etiket": k["2.2"], "alinti": "en çok 1,8 kg"}]}
    check("cevaptaki yanlış sayı yakalanıyor", not sor("Peki ağırlık?")["dogrulandi"])
    check("önceki konuşma bağlam olarak gidiyor", "Ağırlık sınırı nedir?" in llm.gorulen[-1] and "[m" not in llm.gorulen[-1])
    llm.cevap = lambda k: {"cevap": "Şartnamede yazmıyor.", "bulundu": False}
    check("bulunamayan cevap uyarı almıyor", sor("Renk ne olacak?")["dogrulandi"])
    llm.bozuk = "Cevap"
    check("hata geçmişe yazılıyor", sor("Hata?")["hata"])
    llm.bozuk = ""
    d.sorulari_sil(sid)
    check("geçmiş temizleniyor", d.sorular(sid)["sorular"] == [])
    uzun = "\n".join(f"{i}. Bölüm {i} hakkında " + f"konu{i} ayrıntılı açıklama " * 60 + "." for i in range(1, 31))
    uid = d.yukle("uzun.txt", uzun.encode("utf-8"))["id"]
    bekle(d, uid)
    d._yeniden_sirala = lambda sorgu, adaylar, kayitlar: adaylar  # type: ignore[method-assign]
    llm.cevap = lambda k: {"cevap": " ".join(k), "bulundu": False}
    c = sor("Madde 27 ile konu3 arasındaki fark nedir?", uid)
    check("uzun belgede yalnızca ilgili maddeler gidiyor, adı geçen madde hep var", "27" in c["cevap"].split() and len(c["cevap"].split()) <= 11, c["cevap"])


def api(tmp: Path) -> None:
    print("API")
    import httpx

    from app.api.deps import current_ws
    from app.main import MAX_BODY_BYTES, app

    depolar = {k: store_mod.SartnameStore(tmp / f"kullanici{k}", llm=SahteLLM()) for k in "AB"}
    kim = {"k": "A"}

    async def calis() -> None:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
            check("girişsiz istek 401", (await c.get("/api/sartname")).status_code == 401)
            app.dependency_overrides[current_ws] = lambda: SimpleNamespace(sartname=depolar[kim["k"]])
            r = await c.post("/api/sartname/yukle", content=TEKNIK.encode("utf-8"), headers={"X-Dosya-Adi": "%C5%9Eartname.txt"})
            check("yükleme", r.status_code == 200 and r.json()["ad"] == "Şartname", r.text[:200])
            sid = r.json()["id"]
            bekle(depolar["A"], sid)
            check("arama ucu", (await c.post("/api/sartname/ara", json={"sorgu": "madde 3.1"})).json()["sonuclar"][0]["no"] == "3.1")
            w = await c.get(f"/api/sartname/{sid}/word")
            (tmp / "cikti.docx").write_bytes(w.content)
            t = Document(str(tmp / "cikti.docx")).tables[0]
            check("Word çıktısı bütün gereksinimleri içeriyor", len(t.rows) == 1 + depolar["A"].getir(sid)["gereksinim_sayisi"])
            r = await c.post("/api/sartname/yukle", content=b"x", headers={"X-Dosya-Adi": "a.exe"})
            check("desteklenmeyen dosya anlaşılır hata", r.status_code == 400 and "PDF" in r.json()["detail"], r.text[:200])
            r = await c.post("/api/sartname/yukle", content=b"x" * (MAX_BODY_BYTES + 1), headers={"X-Dosya-Adi": "a.exe"})
            check("yükleme 2 MB sınırına takılmıyor", r.status_code == 400, r.status_code)
            r = await c.post("/api/sartname/ara", content=b"x" * (MAX_BODY_BYTES + 1))
            check("diğer uçlarda 2 MB sınırı sürüyor", r.status_code == 413, r.status_code)
            r = await c.post(f"/api/sartname/{sid}/grup", json={"ad": "X"})
            check("bölünmeden düzenleme anlaşılır hata", r.status_code == 400 and "bölünmedi" in r.json()["detail"], r.text[:200])
            await c.post(f"/api/sartname/{sid}/grupla", json={})
            for _ in range(200):
                b = (await c.get(f"/api/sartname/{sid}")).json()
                if not b["gruplama"]["ilerleme"]:
                    break
                time.sleep(0.02)
            r = await c.post(f"/api/sartname/{sid}/madde-tasi", json={"maddeler": [b["maddeler"][0]["id"]], "hedef": "g2"})
            check("madde taşıma ucu", r.status_code == 200 and r.json()["gruplama"]["atama"][b["maddeler"][0]["id"]]["grup"] == "g2", r.text[:200])
            r = await c.post(f"/api/sartname/{sid}/grup-birlestir", json={"id": "g2", "hedef": "g1"})
            check("birleştirme ucu", r.status_code == 200 and "g2" not in [x["id"] for x in r.json()["gruplama"]["gruplar"]], r.text[:200])
            kodlar = [(await c.get(f"/api/sartname/{sid}/grup/{x}/word")).status_code for x in ("g1", "g2")]
            check("alt sistem Word ucu, olmayan grupta 404", kodlar == [200, 404], kodlar)
            r = await c.post(f"/api/sartname/{sid}/takip", json={"idler": ["r1"], "durum": "KISMEN"})
            check("takip ucu", r.status_code == 200 and r.json()["takip"]["r1"]["durum"] == "KISMEN", r.text[:200])
            r = await c.post(f"/api/sartname/{sid}/teklif/yukle", content=TEKLIF.encode("utf-8"), headers={"X-Dosya-Adi": "t.txt", "X-Firma": "%C5%9Eahin", "X-Grup": "g1"})
            check("teklif yükleme ucu", r.status_code == 200 and r.json()["firma"] == "Şahin", r.text[:200])
            tid = r.json()["id"]
            for _ in range(200):
                if (await c.get(f"/api/sartname/{sid}/teklif/{tid}")).json()["durum"] != "ISLENIYOR":
                    break
                time.sleep(0.02)
            kodlar = [(await c.get(f"/api/sartname/{sid}/{u}")).status_code for u in ("teklif", "takip/excel", "teklif/excel", f"teklif/{tid}/excel", "teklif/00000000", "teklif/..%2f..")]
            check("teklif uçları, olmayan teklifte 404", kodlar == [200, 200, 200, 200, 404, 404], kodlar)
            r = await c.post(f"/api/sartname/{sid}/teklif/yukle", content=b"x" * (MAX_BODY_BYTES + 1), headers={"X-Dosya-Adi": "a.exe"})
            check("teklif yükleme 2 MB sınırına takılmıyor", r.status_code == 400, r.status_code)
            r = await c.post(f"/api/sartname/{sid}/degisiklik/yukle", content=TEKNIK.replace("16 GB", "8 GB").encode("utf-8"), headers={"X-Dosya-Adi": "v2.txt", "X-Bicim": "tam"})
            check("değişiklik yükleme ucu", r.status_code == 200 and r.json()["sayac"]["DEGISTI"] == 1, r.text[:200])
            did = r.json()["id"]
            kodlar = [(await c.get(f"/api/sartname/{sid}/{u}")).status_code for u in ("degisiklik", f"degisiklik/{did}/excel", "degisiklik/00000000", "risk", "risk/word")]
            kodlar.append((await c.post(f"/api/sartname/{sid}/risk/tara", json={})).status_code)
            check("risk ve değişiklik uçları", kodlar == [200, 200, 404, 200, 200, 200], kodlar)
            kim["k"] = "B"
            kodlar = [(await c.get(f"/api/sartname/{sid}/{u}")).status_code for u in ("risk", "risk/word", "degisiklik", f"degisiklik/{did}", f"degisiklik/{did}/excel")]
            kodlar += [(await c.post(f"/api/sartname/{sid}/{u}", json=j)).status_code for u, j in (("risk/tara", {}), ("risk/b1/kapat", {"kapali": True}), (f"degisiklik/{did}/uygula", {}), (f"degisiklik/{did}/devam", {}))]
            r = await c.post(f"/api/sartname/{sid}/degisiklik/yukle", content=b"x", headers={"X-Dosya-Adi": "v.txt", "X-Bicim": "tam"})
            kodlar += [r.status_code, (await c.delete(f"/api/sartname/{sid}/degisiklik/{did}")).status_code]
            check("başka kullanıcı risk ve değişikliklere erişemiyor", kodlar == [404] * 11, kodlar)
            kodlar = [(await c.get(f"/api/sartname/{sid}/{u}")).status_code for u in ("soru", "kaynak")]
            kodlar += [(await c.post(f"/api/sartname/{sid}/soru", json={"soru": "x"})).status_code, (await c.delete(f"/api/sartname/{sid}/soru")).status_code]
            check("başka kullanıcı sorulara ve asıl dosyaya erişemiyor", kodlar == [404] * 4, kodlar)
            kim["k"] = "A"
            r = await c.get(f"/api/sartname/{sid}/kaynak")
            check("aslını indirme ucu tarayıcıda açtırmıyor", r.content == TEKNIK.encode("utf-8") and r.headers["content-disposition"].startswith("attachment") and (await c.get(f"/api/sartname/{sid}/soru")).json()["sorular"] == [])
            kim["k"] = "B"
            kodlar = [(await c.get(f"/api/sartname/{sid}/{u}")).status_code for u in ("teklif", "takip/excel", "teklif/excel", f"teklif/{tid}", f"teklif/{tid}/excel")]
            kodlar += [(await c.post(f"/api/sartname/{sid}/{u}", json={"idler": ["r1"], "durum": "KISMEN"})).status_code for u in ("takip", f"teklif/{tid}/devam", f"teklif/{tid}/aktar", "teklif/yukle")]
            kodlar.append((await c.delete(f"/api/sartname/{sid}/teklif/{tid}")).status_code)
            check("başka kullanıcı takip ve tekliflere erişemiyor", kodlar == [404] * 10, kodlar)
            kodlar = [(await c.post(f"/api/sartname/{sid}/{u}", json=j)).status_code for u, j in (
                ("grupla", {}), ("grup", {"ad": "x"}), ("grup-birlestir", {"id": "g1", "hedef": "genel"}), ("madde-tasi", {"maddeler": ["m1"], "hedef": "g1"}))]
            kodlar.append((await c.get(f"/api/sartname/{sid}/grup/g1/word")).status_code)
            check("başka kullanıcı alt sistemlere erişemiyor", kodlar == [404] * 5, kodlar)
            kodlar = [(await c.get(f"/api/sartname/{sid}")).status_code, (await c.get(f"/api/sartname/{sid}/word")).status_code,
                      (await c.delete(f"/api/sartname/{sid}")).status_code, (await c.post(f"/api/sartname/{sid}/devam")).status_code]
            check("başka kullanıcı erişemiyor", kodlar == [404] * 4, kodlar)

    import asyncio

    try:
        asyncio.run(calis())
    finally:
        app.dependency_overrides.clear()


def main() -> None:
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")
    store_mod.embed_texts = sahte_embed
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
        tmp = Path(t)
        ayristirma(tmp)
        bicimler(tmp)
        dogrulama()
        depo(tmp)
        store_mod.embed_texts = sahte_embed
        gruplama(tmp)
        takip_ve_teklif(tmp)
        risk_ve_degisiklik(tmp)
        ocr_ve_soru(tmp)
        # API testinde yeniden sıralama servisi çağrılmaz (madde numarasıyla aranır)
        api(tmp)
    print("-" * 72)
    print(f"{GECEN}/{TOPLAM} kontrol geçti.")
    if GECEN != TOPLAM:
        sys.exit(1)


if __name__ == "__main__":
    main()
