"""
Çalışma zamanı: yayımlanmış kütüphaneleri belleğe yükler ve kullanıcılar arasında paylaştırır.

Bir `Kutuphane` nesnesi yalnızca kendi klasörünü okur; belgeleri, atıf grafı ve arama motoru başka
kütüphaneyle paylaşılmaz. Yeni sürüm yayımlanınca yeni nesne yüklenir, eskisini kullanan işlem bozulmaz.
"""

from __future__ import annotations

import threading
from functools import cached_property
from typing import Any, Dict, Optional

from src.ingestion.document_context_loader import DocumentContextLoader
from src.library.store import KutuphaneDeposu, KutuphaneHatasi


class Kutuphane:
    def __init__(self, depo: KutuphaneDeposu, tanim: Dict[str, Any]) -> None:
        if not tanim.get("yayin"):
            raise KutuphaneHatasi(f"“{tanim['ad']}” henüz işlenmedi.")
        self.id: str = tanim["id"]
        self.surum: str = tanim["yayin"]
        self.doc_loader = DocumentContextLoader(depo.surum_klasoru(self.id, self.surum))
        # Çalışan masa bu sürümü sonuna kadar kullanabilsin diye dosyalar baştan okunur (eski sürüm klasörü silinebilir)
        _ = self.doc_loader.graph, self.doc_loader.grade_tables, self.doc_loader.doc_index
        for b in tanim.get("belgeler") or []:
            kayit = self.doc_loader.doc_index.get(f"mevzuat:{b['belge_id']}")
            if kayit is not None:
                kayit["takma_adlar"] = b.get("takma_adlar") or []
        self.tanimi_uygula(tanim)
        self._lock = threading.Lock()
        self._retriever: Any = None

    def tanimi_uygula(self, tanim: Dict[str, Any]) -> None:
        """Yeniden işleme gerektirmeyen alanlar (ad, tanıtım yazısı) kaydedilir kaydedilmez geçerli olur."""
        self.ad, self.kisa_ad = tanim["ad"], tanim["kisa_ad"]
        self.doc_loader.profil = {
            "ad": self.ad, "kisa_ad": self.kisa_ad, "tanitim": tanim.get("tanitim") or "",
            "kurum_adlari": tanim.get("kurum_adlari") or [],
        }

    @property
    def retriever(self) -> Any:
        """Arama motoru (vektör matrisi büyük olduğu için ilk kullanımda yüklenir)."""
        with self._lock:
            if self._retriever is None:
                from src.retrieval.hybrid_retriever import HybridRetriever

                self._retriever = HybridRetriever(corpus=self.doc_loader)
            return self._retriever

    @cached_property
    def full_graph_data(self) -> Dict[str, Any]:
        from app.components.graph_view import build_full_corpus_graph_data

        return build_full_corpus_graph_data(self.doc_loader)

    def ozet(self) -> Dict[str, Any]:
        return {"id": self.id, "ad": self.ad, "kisa_ad": self.kisa_ad, "surum": self.surum}


class KutuphaneYukleyici:
    """Kütüphane kimliği -> yüklü `Kutuphane` (yayındaki sürüm değişince yeniden yüklenir)."""

    def __init__(self, depo: Optional[KutuphaneDeposu] = None) -> None:
        self.depo = depo or KutuphaneDeposu()
        self._lock = threading.Lock()
        self._yuklu: Dict[str, Kutuphane] = {}

    def al(self, kimlik: Optional[str] = None) -> Kutuphane:
        kimlik = kimlik or self.depo.varsayilan_kimlik()
        tanim = self.depo.oku(kimlik)
        with self._lock:
            k = self._yuklu.get(kimlik)
            if k is None or k.surum != tanim.get("yayin"):
                k = self._yuklu[kimlik] = Kutuphane(self.depo, tanim)
            k.tanimi_uygula(tanim)
            return k

    def unut(self, kimlik: str) -> None:
        with self._lock:
            self._yuklu.pop(kimlik, None)


_ortak: Optional[KutuphaneYukleyici] = None
_ortak_lock = threading.Lock()


def yukleyici() -> KutuphaneYukleyici:
    """Süreç genelinde paylaşılan yükleyici."""
    global _ortak
    with _ortak_lock:
        if _ortak is None:
            _ortak = KutuphaneYukleyici()
        return _ortak


def varsayilan_kutuphane() -> Kutuphane:
    return yukleyici().al()
