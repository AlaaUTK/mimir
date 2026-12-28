"""
Kütüphane işleme: belgeleri maddelere ayırır, atıf grafını çıkarır, vektörleri üretir, atıf yapmadan aynı konuyu
düzenleyen maddeleri bulur ve yeni sürümü yayımlar.

Yeni sürüm ayrı bir klasörde hazırlanır; herhangi bir adım hata verirse yayındaki sürüm olduğu gibi kalır.
Komut satırı:  python -m src.library.build <kütüphane kimliği>
"""

from __future__ import annotations

from collections import Counter
from concurrent.futures import ProcessPoolExecutor, as_completed
import json
import logging
import os
import re
import shutil
import sys
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from src.ingestion.auto_parser import belge_ayristir
from src.ingestion.citation_extractor import run_citation_extraction
from src.ingestion.embedding_builder import build_embeddings, load_embeddings
from src.ingestion.grade_tables import build_grade_table
from src.ingestion.iliski_kurucu import iliskileri_kur
from src.library.store import KutuphaneDeposu, KutuphaneHatasi, tanim_ozeti

logger = logging.getLogger("mevzuat.kutuphane")

SAKLANAN_ESKI_SURUM = 1
Ilerleme = Callable[[str, int, int], None]


AYRISTIRMA_SURECI = min(6, max(1, (os.cpu_count() or 2) - 2))


def _belge_isle(ham: Path, b: Dict[str, Any]) -> Tuple[Optional[Dict[str, Any]], Optional[Dict[str, Any]], Dict[str, Any]]:
    """Bir belgeyi maddelere ayırır: (belge, varsa not tablosu, rapor). Hata raporda döner."""
    kimlik = {"belge_id": b["belge_id"], "ad": b["ad"]}
    try:
        if b.get("ayristirma") == "not_tablosu":
            doc, tablo = build_grade_table(ham / b["dosya"], b)
            n = len(doc["maddeler"])
            return doc, tablo, {**kimlik, "bicim": "not_tablosu", "madde": n, "toplam_madde": n, "uyarilar": []}
        doc, rapor = belge_ayristir(ham / b["dosya"], b)
        return doc, None, {**kimlik, **rapor}
    except Exception as exc:  # noqa: BLE001 - tek bozuk belge bütün kütüphaneyi durdurmasın, raporda görünsün
        logger.exception("Belge işlenemedi: %s", b["dosya"])
        aciklama = str(exc) if isinstance(exc, ValueError) else "Belge işlenemedi."
        return None, None, {**kimlik, "madde": 0, "hata": aciklama, "uyarilar": []}


def _belgeleri_isle(ham: Path, belgeler: List[Dict[str, Any]], ilerleme: Callable[[int], None]) -> List[Any]:
    if len(belgeler) < 12:  # az belgede ayrı süreç açmak daha yavaştır
        sonuc = []
        for n, b in enumerate(belgeler, start=1):
            sonuc.append(_belge_isle(ham, b))
            ilerleme(n)
        return sonuc
    with ProcessPoolExecutor(AYRISTIRMA_SURECI) as havuz:
        isler = [havuz.submit(_belge_isle, ham, b) for b in belgeler]
        for n, _ in enumerate(as_completed(isler), start=1):
            ilerleme(n)
        return [i.result() for i in isler]


def _yaz(yol: Path, veri: Any) -> None:
    yol.write_text(json.dumps(veri, ensure_ascii=False, indent=1), encoding="utf-8")


def _atif_almayanlari_cikar(docs: List[Dict[str, Any]], graf: Dict[str, Any], kapsamli: set) -> int:
    """`atif_alan` kapsamındaki belgelerde ilk iki maddeyi (amaç, kapsam) ve başka belgelerin atıf yaptığı maddeleri bırakır."""
    anilan = {e["hedef_madde_id"] for e in graf["edges"] if e["kaynak_mevzuat_id"] not in kapsamli}
    cikan = 0
    for d in docs:
        if d["mevzuat_id"] in kapsamli:
            kalan = [m for n, m in enumerate(d["maddeler"]) if n < 2 or m["madde_id"] in anilan]
            cikan += len(d["maddeler"]) - len(kalan)
            d["maddeler"] = kalan
    return cikan


def _neden_yaz(graf: Dict[str, Any], kapsam_disi: set, yururlukte_olmayan: set) -> Dict[str, int]:
    """
    Maddesi bulunamayan her atfa nedenini yazar ve nedenleri sayar: "kapsam_disi" (madde belgede var, kütüphaneye
    bilerek alınmadı), "yururlukte_degil" (madde kaldırılmış) ya da "belgede_yok" (metindeki numara belgede yok).
    """
    for u in graf["cozumlenemeyen_atiflar"]:
        u["neden"] = ("kapsam_disi" if u["aranan"] in kapsam_disi else
                      "yururlukte_degil" if u["aranan"] in yururlukte_olmayan else "belgede_yok")
    return dict(Counter(u["neden"] for u in graf["cozumlenemeyen_atiflar"]))


def _iliskiler(docs: List[Dict[str, Any]], graf: Dict[str, Any], surum: Path, onbellek: Path,
               ilerleme: Callable[[int, int], None]) -> List[Dict[str, Any]]:
    """Atıf yapmadan aynı konuyu düzenleyen maddeler. Bulunamazsa kütüphane bu bağlar olmadan yayımlanır."""
    from src.agents.llm_client import EvrenLLMClient

    try:
        ids, matris, _ = load_embeddings(surum)
        with EvrenLLMClient(timeout=90.0) as llm:
            return iliskileri_kur(docs, graf, ids, matris, onbellek, llm if llm.api_key else None, ilerleme)
    except Exception:  # noqa: BLE001
        logger.exception("İlişkili maddeler bulunamadı")
        return []


def kutuphane_isle(depo: KutuphaneDeposu, kimlik: str, ilerleme: Ilerleme = lambda asama, n, toplam: None,
                   vektor: Callable[..., Dict[str, Any]] = build_embeddings,
                   iliski: Callable[..., List[Dict[str, Any]]] = _iliskiler) -> Dict[str, Any]:
    """Kütüphanenin yeni sürümünü üretip yayımlar; işleme raporunu döndürür."""
    t0 = time.time()
    tanim = depo.oku(kimlik)
    kurum = {k: tanim.get(k) or [] for k in ("kurum_adlari", "sayfa_satirlari")}
    belgeler = [{**b, **kurum} for b in tanim["belgeler"] if b.get("durum") != "mulga"]
    if not belgeler:
        raise KutuphaneHatasi("Kütüphanede işlenecek belge yok. Önce belge ekleyin.")
    surumler = depo.klasor(kimlik) / "surumler"
    surumler.mkdir(exist_ok=True)
    nolar = [int(p.name) for p in surumler.iterdir() if p.name.isdigit()]
    yarim = [p for p in surumler.iterdir() if p.name.isdigit() and int(p.name) > int(tanim.get("yayin") or 0)]
    surum = f"{max(nolar, default=0) + 1:04d}"
    hedef = surumler / surum
    hedef.mkdir()

    # 1) Ayrıştırma
    docs: List[Dict[str, Any]] = []
    tablolar: Dict[str, Any] = {}
    rapor_belgeler: List[Dict[str, Any]] = []
    ilerleme("ayristirma", 0, len(belgeler))
    islenen = _belgeleri_isle(depo.ham(kimlik), belgeler, lambda n: ilerleme("ayristirma", n, len(belgeler)))
    for b, (doc, tablo, rapor) in zip(belgeler, islenen):
        rapor_belgeler.append(rapor)
        if doc is not None:
            docs.append(doc)
        if tablo is not None:
            tablolar[(b.get("tablo") or {}).get("anahtar") or b["belge_id"]] = tablo
    docs.sort(key=lambda d: d["mevzuat_id"])

    # 2) Atıf grafı
    ilerleme("graf", 0, 1)
    kapsam_disi = {i for d in docs for i in d.pop("kapsam_disi", [])}
    yururlukte_olmayan = {i for d in docs for i in d.pop("yururlukte_olmayan", [])}
    tum_maddeler = {m["madde_id"] for d in docs for m in d["maddeler"]}
    graf = run_citation_extraction(docs, tanim)
    kapsamli = {f"mevzuat:{b['belge_id']}" for b in belgeler if b.get("kapsam") == "atif_alan"}
    if kapsamli and _atif_almayanlari_cikar(docs, graf, kapsamli):
        graf = run_citation_extraction(docs, tanim)
        kalan = {d["mevzuat_id"]: len(d["maddeler"]) for d in docs}
        for r in rapor_belgeler:
            if f"mevzuat:{r['belge_id']}" in kapsamli and not r.get("hata"):
                r["madde"] = kalan[f"mevzuat:{r['belge_id']}"]
    kapsam_disi |= tum_maddeler - {m["madde_id"] for d in docs for m in d["maddeler"]}
    nedenler = _neden_yaz(graf, kapsam_disi, yururlukte_olmayan)
    docs = [d for d in docs if d["maddeler"]]
    if not docs:
        shutil.rmtree(hedef)
        raise KutuphaneHatasi("Belgelerin hiçbirinden madde çıkarılamadı.")
    for d in docs:
        _yaz(hedef / f"{d['mevzuat_id'].split(':', 1)[1]}.json", d)
    _yaz(hedef / "citations_graph.json", graf)
    if tablolar:
        _yaz(hedef / "not_tablolari.json", {"tablolar": tablolar, "kural": tanim.get("not_donusumu") or {}})

    # 3) Vektörler: önceki sürümdekiler ve yarım kalmış denemelerdekiler yeniden kullanılır
    onceki = [depo.surum_klasoru(kimlik, tanim["yayin"])] if tanim.get("yayin") else []
    ilerleme("vektor", 0, 1)
    vektor_bilgi = vektor(docs, hedef, [*onceki, *yarim], lambda n, toplam: ilerleme("vektor", n, toplam))

    # 4) İlişkili maddeler
    ilerleme("iliski", 0, 1)
    graf["iliskiler"] = iliski(docs, graf, hedef, depo.klasor(kimlik) / "iliski_onbellek.json", lambda n, toplam: ilerleme("iliski", n, toplam))
    _yaz(hedef / "citations_graph.json", graf)

    # 5) Yayın
    ilerleme("yayin", 0, 1)
    rapor = {
        "durum": "hazir", "zaman": datetime.now().isoformat(timespec="seconds"), "sure_sn": round(time.time() - t0, 1),
        "belge_sayisi": len(docs), "madde_sayisi": sum(len(d["maddeler"]) for d in docs),
        "kenar_sayisi": len(graf["edges"]), "belge_atif_sayisi": len(graf["belge_atiflari"]),
        "iliski_sayisi": len(graf["iliskiler"]), "dis_atif_sayisi": len(graf["dis_atiflar"]),
        "alt_madde_atif_sayisi": sum(1 for e in graf["edges"] for y in e["yerler"] if y.get("hedef_fikra") or y.get("hedef_bent")),
        "cozumlenemeyen": len(graf["cozumlenemeyen_atiflar"]), "cozumlenemeyen_nedenleri": nedenler, "yeni_vektor": vektor_bilgi.get("yeni", 0),
        "belgeler": rapor_belgeler,
    }
    depo.guncelle(kimlik, lambda t: t.update(yayin=surum, yayin_ozeti=tanim_ozeti(tanim), son_islem=rapor))
    for p in sorted((p for p in surumler.iterdir() if re.fullmatch(r"\d{4}", p.name) and p.name != surum), reverse=True)[SAKLANAN_ESKI_SURUM:]:
        shutil.rmtree(p, ignore_errors=True)
    return rapor


class IslemYoneticisi:
    """Kütüphaneleri arka planda sırayla işler ve ilerleme bilgisini tutar."""

    ASAMALAR = {"sirada": "Sırada", "ayristirma": "Belgeler maddelere ayrılıyor", "graf": "Atıf grafı çıkarılıyor",
                "vektor": "Arama vektörleri hazırlanıyor",
                "iliski": "İlişkili maddeler bulunuyor", "yayin": "Yayımlanıyor"}

    def __init__(self, depo: KutuphaneDeposu, bitince: Callable[[str], None] = lambda kimlik: None) -> None:
        self.depo = depo
        self.bitince = bitince
        self._lock = threading.Lock()
        self._sira = threading.Lock()  # aynı anda tek kütüphane işlenir
        self._durum: Dict[str, Dict[str, Any]] = {}

    def durum(self, kimlik: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            d = self._durum.get(kimlik)
            return dict(d) if d else None

    def suruyor(self, kimlik: str) -> bool:
        return self.durum(kimlik) is not None

    def baslat(self, kimlik: str) -> None:
        self.depo.oku(kimlik)
        with self._lock:
            if kimlik in self._durum:
                raise KutuphaneHatasi("Bu kütüphane zaten işleniyor.")
            self._durum[kimlik] = {"asama": "sirada", "asama_adi": self.ASAMALAR["sirada"], "n": 0, "toplam": 0}
        threading.Thread(target=self._calistir, args=(kimlik,), name=f"kutuphane-{kimlik}", daemon=True).start()

    def _ilerle(self, kimlik: str) -> Ilerleme:
        def _yaz_durum(asama: str, n: int, toplam: int) -> None:
            with self._lock:
                self._durum[kimlik] = {"asama": asama, "asama_adi": self.ASAMALAR[asama], "n": n, "toplam": toplam}
        return _yaz_durum

    def _calistir(self, kimlik: str) -> None:
        try:
            with self._sira:
                kutuphane_isle(self.depo, kimlik, self._ilerle(kimlik))
            self.bitince(kimlik)
        except Exception as exc:  # noqa: BLE001
            logger.exception("Kütüphane işlenemedi: %s", kimlik)
            mesaj = str(exc) if isinstance(exc, KutuphaneHatasi) else (
                "Arama vektörleri üretilemedi; yapay zekâ servisi yanıt vermiyor olabilir. Yeniden denendiğinde kaldığı yerden devam eder."
                if (self.durum(kimlik) or {}).get("asama") == "vektor" else "İşleme tamamlanamadı. Ayrıntı sunucu günlüğünde."
            )
            hata = {"durum": "hata", "zaman": datetime.now().isoformat(timespec="seconds"), "mesaj": mesaj}
            try:
                self.depo.guncelle(kimlik, lambda t: t.update(son_islem={**(t.get("son_islem") or {}), **hata}))
            except KutuphaneHatasi:
                pass  # işlenirken silinmiş
        finally:
            with self._lock:
                self._durum.pop(kimlik, None)


def main(argv: List[str]) -> int:
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    if len(argv) != 1:
        print("Kullanım: python -m src.library.build <kütüphane kimliği>")
        return 2
    son: Tuple[str, int] = ("", -1)

    def goster(asama: str, n: int, toplam: int) -> None:
        nonlocal son
        dilim = n * 10 // max(toplam, 1)
        if (asama, dilim) != son:
            son = (asama, dilim)
            print(f"{IslemYoneticisi.ASAMALAR[asama]}: {n}/{toplam}")

    r = kutuphane_isle(KutuphaneDeposu(), argv[0], goster)
    print(f"{r['belge_sayisi']} belge, {r['madde_sayisi']} madde, {r['kenar_sayisi']} atıf, {r['iliski_sayisi']} ilişkili çift, {r['yeni_vektor']} yeni vektör ({r['sure_sn']} sn)")
    for b in r["belgeler"]:
        for u in ([b["hata"]] if b.get("hata") else []) + b["uyarilar"]:
            print(f"  - {b['ad'][:70]}: {u}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
