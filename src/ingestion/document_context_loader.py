"""
Tam belge ve komşu madde yükleyici (src/ingestion/document_context_loader.py).

Yan yana karşılaştırma ekranında:
  - Hedef maddenin (ör. Madde 35) kutunun tam ortasında
    %100 net (opacity: 1.0) gösterilmesi,
  - Hemen üstündeki (ör. Madde 33, Madde 34) ve altındaki (ör. Madde 36, Madde 37)
    komşu maddelerin ise orijinal belge sırasıyla yarı şeffaf (opacity: 0.35)
    olarak getirilmesi için kullanılır.
"""

from __future__ import annotations

import json
import logging
from functools import cached_property
from pathlib import Path
import re
from typing import Any, Dict, List, Optional

from src.library.levels import KURUM_YONETMELIGI, varsayilan_kilit
from src.retrieval.citation_graph import CitationGraph
from src.utils.grade_conversion import load_tables

NON_DOCUMENT_FILES = {"citations_graph.json", "embeddings_index.json", "not_tablolari.json"}

logger = logging.getLogger(__name__)


def _prefix_from_doc(raw: Dict[str, Any]) -> str:
    if raw.get("madde_prefix"):
        return str(raw["madde_prefix"])
    maddeler = raw.get("maddeler") or []
    first = maddeler[0]["madde_id"] if maddeler else ""
    if ":" in first and "_m" in first:
        return first.split(":", 1)[1].rsplit("_m", 1)[0]
    return ""


class DocumentContextLoader:
    """
    Bir kütüphanenin işlenmiş hâli: belge JSON'larını belleğe yükler, `madde_id` için belge bilgisini ve
    komşu maddeleri döndürür; aynı kütüphanenin atıf grafını, kilit bilgisini ve not tablolarını taşır.
    Yayımlanan sürüm değişmediği için nesne salt okunurdur ve kullanıcılar arasında paylaşılır.
    """

    def __init__(self, processed_dir: Path) -> None:
        self.processed_dir = Path(processed_dir)
        # Kütüphanenin adı, tanıtım yazısı ve kurum adları (src/library/runtime.py doldurur)
        self.profil: Dict[str, Any] = {}
        self.documents_by_id: Dict[str, Dict[str, Any]] = {}
        self.article_index_map: Dict[str, Dict[str, Any]] = {}
        self._load_all_documents()

    def _load_all_documents(self) -> None:
        if not self.processed_dir.exists():
            return

        for json_file in sorted(self.processed_dir.glob("*.json")):
            if json_file.name in NON_DOCUMENT_FILES:
                continue
            try:
                raw_data = json.loads(json_file.read_text(encoding="utf-8"))
            except Exception as exc:
                logger.warning("İşlenmiş belge okunamadı, atlandı: %s (%s)", json_file.name, exc)
                continue

            if not isinstance(raw_data, dict) or "maddeler" not in raw_data:
                continue

            mevzuat_id = str(raw_data.get("mevzuat_id") or f"mevzuat:{json_file.stem}")
            mevzuat_adi = str(raw_data.get("ad") or json_file.stem)
            norm_turu = str(raw_data.get("norm_turu") or "Mevzuat")
            norm_seviyesi = int(raw_data.get("norm_seviyesi") or KURUM_YONETMELIGI)
            yururluk_tarihi = str(raw_data.get("yururluk_tarihi") or "")
            maddeler: List[Dict[str, Any]] = raw_data.get("maddeler") or []

            doc_record = {
                "mevzuat_id": mevzuat_id,
                "mevzuat_adi": mevzuat_adi,
                "kisa_ad": str(raw_data.get("kisa_ad") or mevzuat_adi),
                "madde_prefix": _prefix_from_doc(raw_data),
                "degistirilemez": bool(raw_data.get("degistirilemez", varsayilan_kilit(norm_seviyesi))),
                "norm_turu": norm_turu,
                "norm_seviyesi": norm_seviyesi,
                "yururluk_tarihi": yururluk_tarihi,
                "source_file": json_file.name,
                "maddeler": maddeler,
            }
            self.documents_by_id[mevzuat_id] = doc_record

            for idx, madde in enumerate(maddeler):
                m_id = str(madde.get("madde_id") or "")
                if not m_id:
                    continue
                self.article_index_map[m_id] = {
                    "mevzuat_id": mevzuat_id,
                    "index": idx,
                    "article": madde,
                }


    @cached_property
    def graph(self) -> CitationGraph:
        return CitationGraph.load(self.processed_dir)

    @cached_property
    def grade_tables(self) -> Dict[str, Any]:
        return load_tables(self.processed_dir / "not_tablolari.json")

    @cached_property
    def doc_index(self) -> Dict[str, Dict[str, Any]]:
        """mevzuat_id -> {madde_prefix, ad, kisa_ad, norm_turu, norm_seviyesi, degistirilemez}"""
        return {
            mid: {
                "madde_prefix": d["madde_prefix"], "ad": d["mevzuat_adi"], "kisa_ad": d["kisa_ad"],
                "norm_turu": d["norm_turu"], "norm_seviyesi": d["norm_seviyesi"], "degistirilemez": d["degistirilemez"],
            }
            for mid, d in self.documents_by_id.items()
        }

    def prefix_norm_levels(self) -> Dict[str, int]:
        return {v["madde_prefix"]: v["norm_seviyesi"] for v in self.doc_index.values() if v["madde_prefix"]}

    def document_of(self, madde_id: str) -> Optional[Dict[str, Any]]:
        """Maddenin belgesi; madde kütüphanede yoksa (ör. yeni eklenen geçici madde) kimliğin önekinden bulunur."""
        loc = self.article_index_map.get(madde_id)
        if loc:
            return self.documents_by_id[loc["mevzuat_id"]]
        m = re.match(r"^(?:madde:)?(.+)_(?:(?:m|em|gm)\d.*|giris)$", str(madde_id or ""))
        return next((d for d in self.documents_by_id.values() if m and d["madde_prefix"] == m.group(1)), None)

    def is_locked(self, madde_id: str) -> bool:
        """Madde değiştirilemez olarak işaretlenmiş bir belgeye mi ait?"""
        doc = self.document_of(madde_id)
        return bool(doc and doc["degistirilemez"])

    def get_article(self, madde_id: str) -> Optional[Dict[str, Any]]:
        """Tek bir maddenin tam verisini ve ait olduğu mevzuat bilgisini döndürür."""
        loc = self.article_index_map.get(madde_id)
        if not loc:
            return None
        doc = self.documents_by_id[loc["mevzuat_id"]]
        art = dict(loc["article"])
        art.setdefault("mevzuat_id", doc["mevzuat_id"])
        art.setdefault("mevzuat_adi", doc["mevzuat_adi"])
        art.setdefault("norm_turu", doc["norm_turu"])
        art.setdefault("norm_seviyesi", doc["norm_seviyesi"])
        art.setdefault("degistirilemez", bool(doc.get("degistirilemez")))
        return art

    def get_article_with_neighbors(
        self,
        madde_id: str,
        neighbor_count: int = 2,
    ) -> Optional[Dict[str, Any]]:
        """
        Hedef maddeyi ve orijinal PDF sırasına göre hemen üstündeki / altındaki
        komşu maddeleri (`neighbor_count` kadar) görsel odak/şeffaflık bilgisiyle döndürür.
        """
        loc = self.article_index_map.get(madde_id)
        if not loc:
            return None

        doc = self.documents_by_id[loc["mevzuat_id"]]
        maddeler = doc["maddeler"]
        target_idx = int(loc["index"])
        total_count = len(maddeler)

        start_idx = max(0, target_idx - neighbor_count)
        end_idx = min(total_count, target_idx + neighbor_count + 1)

        previous_articles: List[Dict[str, Any]] = []
        for idx in range(start_idx, target_idx):
            item = dict(maddeler[idx])
            item["position"] = "before"
            item["distance_from_target"] = target_idx - idx
            item["display_opacity"] = 0.35 if (target_idx - idx) == 1 else 0.25
            previous_articles.append(item)

        target_article = dict(maddeler[target_idx])
        target_article["position"] = "target"
        target_article["distance_from_target"] = 0
        target_article["display_opacity"] = 1.0

        next_articles: List[Dict[str, Any]] = []
        for idx in range(target_idx + 1, end_idx):
            item = dict(maddeler[idx])
            item["position"] = "after"
            item["distance_from_target"] = idx - target_idx
            item["display_opacity"] = 0.35 if (idx - target_idx) == 1 else 0.25
            next_articles.append(item)

        return {
            "mevzuat_id": doc["mevzuat_id"],
            "mevzuat_adi": doc["mevzuat_adi"],
            "norm_turu": doc["norm_turu"],
            "norm_seviyesi": doc["norm_seviyesi"],
            "yururluk_tarihi": doc["yururluk_tarihi"],
            "target_madde_id": madde_id,
            "target_index": target_idx,
            "total_articles_in_document": total_count,
            "previous_articles": previous_articles,
            "target_article": target_article,
            "next_articles": next_articles,
        }

    def list_all_documents(self) -> List[Dict[str, Any]]:
        """
        Sistemdeki tüm mevzuat belgelerinin özet bilgisini norm seviyesine göre
        sıralı olarak döndürür (Sol menüdeki Belge Seçimi kutusu için).
        """
        docs: List[Dict[str, Any]] = []
        for mev_id, doc in self.documents_by_id.items():
            maddeler = doc.get("maddeler") or []
            docs.append(
                {
                    "mevzuat_id": mev_id,
                    "madde_prefix": doc.get("madde_prefix", ""),
                    "mevzuat_adi": doc["mevzuat_adi"],
                    "kisa_ad": doc.get("kisa_ad") or doc["mevzuat_adi"],
                    "norm_turu": doc["norm_turu"],
                    "norm_seviyesi": doc["norm_seviyesi"],
                    "degistirilemez": bool(doc.get("degistirilemez")),
                    "article_count": len(maddeler),
                }
            )
        docs.sort(key=lambda d: (d["norm_seviyesi"], d["mevzuat_adi"]))
        return docs

    def get_full_document(self, mevzuat_id: str) -> Optional[Dict[str, Any]]:
        """
        Seçilen mevzuat belgesinin tüm maddelerini (tam ortalı tekli PDF belge
        önizleme ekranı için) döndürür.
        """
        doc = self.documents_by_id.get(mevzuat_id)
        if not doc:
            return None
        return {
            "mevzuat_id": doc["mevzuat_id"],
            "mevzuat_adi": doc["mevzuat_adi"],
            "norm_turu": doc["norm_turu"],
            "norm_seviyesi": doc["norm_seviyesi"],
            "degistirilemez": bool(doc.get("degistirilemez")),
            "yururluk_tarihi": doc.get("yururluk_tarihi", ""),
            "article_count": len(doc.get("maddeler") or []),
            "maddeler": doc.get("maddeler") or [],
        }
