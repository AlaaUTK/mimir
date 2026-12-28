"""
Atıf grafı: bir kütüphanenin `citations_graph.json` dosyası ve "bu maddenin atıf yaptıkları" / "bu maddeye
atıf yapanlar" dizinleri. Atıf olmayan bağlar (`iliskiler`), madde numarasız belge atıfları, kütüphane dışı
mevzuat ve maddenin kendi içindeki atıflar yalnızca gösterim içindir; `out_edges` / `in_edges` bunları içermez. Dizinlerdeki kenar sırası dosyadaki sırayla aynıdır; nesne salt okunurdur.
"""

from __future__ import annotations

import json
import logging
from functools import cached_property
from pathlib import Path
from typing import Any, Dict, Iterable, List

logger = logging.getLogger(__name__)

GRAPH_FILENAME = "citations_graph.json"
Edge = Dict[str, Any]


class CitationGraph:
    def __init__(self, data: Dict[str, Any]) -> None:
        self.data = data
        self._edges: List[Edge] = data.get("edges") or []
        self._out: Dict[str, List[Edge]] = {}
        self._in: Dict[str, List[Edge]] = {}
        for e in self._edges:
            src, dst = e.get("kaynak_madde_id"), e.get("hedef_madde_id")
            if src:
                self._out.setdefault(src, []).append(e)
            if dst:
                self._in.setdefault(dst, []).append(e)

    @classmethod
    def load(cls, processed_dir: Path) -> "CitationGraph":
        try:
            return cls(json.loads((Path(processed_dir) / GRAPH_FILENAME).read_text(encoding="utf-8")))
        except (OSError, ValueError) as exc:
            logger.warning("Atıf grafı okunamadı: %s", exc)
            return cls({})

    def all_edges(self) -> List[Edge]:
        return self._edges

    def out_edges(self, madde_id: str) -> List[Edge]:
        """Maddenin atıf yaptığı (dayandığı) maddelere giden kenarlar."""
        return self._out.get(madde_id, [])

    def in_edges(self, madde_id: str) -> List[Edge]:
        """Maddeye atıf yapan (ona bağlı) maddelerden gelen kenarlar."""
        return self._in.get(madde_id, [])

    def _dizin(self, liste: str, alanlar: Iterable[str]) -> Dict[str, List[Dict[str, Any]]]:
        out: Dict[str, List[Dict[str, Any]]] = {}
        for k in self.data.get(liste) or []:
            for madde_id in {k[a] for a in alanlar}:
                out.setdefault(madde_id, []).append(k)
        return out

    @cached_property
    def iliskiler(self) -> Dict[str, List[Dict[str, Any]]]:
        """Madde -> atıf yapmadan aynı konuyu düzenleyen maddelerle bağları (iki yönlü)."""
        return self._dizin("iliskiler", ("kaynak_madde_id", "hedef_madde_id"))

    @cached_property
    def belge_atiflari(self) -> Dict[str, List[Dict[str, Any]]]:
        """Madde -> madde numarası vermeden andığı belgeler."""
        return self._dizin("belge_atiflari", ("kaynak_madde_id",))

    @cached_property
    def dis_atiflar(self) -> Dict[str, List[Dict[str, Any]]]:
        """Madde -> andığı, kütüphanede bulunmayan mevzuat."""
        return self._dizin("dis_atiflar", ("kaynak_madde_id",))

    @cached_property
    def eksik_atiflar(self) -> Dict[str, List[Dict[str, Any]]]:
        """Madde -> belgesi kütüphanede olduğu hâlde maddesi bulunmayan atıflar."""
        return self._dizin("cozumlenemeyen_atiflar", ("kaynak_madde_id",))

    @cached_property
    def ic_atiflar(self) -> Dict[str, List[Dict[str, Any]]]:
        """Madde -> kendi fıkra ve bentlerine yaptığı atıflar."""
        return self._dizin("ic_atiflar", ("madde_id",))

    @cached_property
    def dependents(self) -> Dict[str, List[Dict[str, str]]]:
        """Hedef madde -> ona atıf yapan maddeler (tekilleştirilmiş)."""
        index: Dict[str, Dict[str, Dict[str, str]]] = {}
        for e in self._edges:
            src, dst = e.get("kaynak_madde_id"), e.get("hedef_madde_id")
            if src and dst and src != dst:
                index.setdefault(dst, {}).setdefault(src, {"madde_id": src, "iliski_tipi": e.get("iliski_tipi", "DAYANAK_ALIR")})
        return {k: list(v.values()) for k, v in index.items()}
