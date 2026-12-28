"""
Hibrit arama motoru: atıf grafı gezinmesi + 4096 boyutlu vektör araması + Qwen3 yeniden sıralama.

Katmanlar:
  1. _graph_traversal: hedef maddenin dayandığı üst normlar ile ona bağlı 1. ve 2. derece maddeler
     (bellekteki atıf grafı, src/retrieval/citation_graph.py).
  2. _vector_search: sorgu "query: ..." önekiyle qwen3-embedding-8b'den geçirilir; bellekteki
     madde embedding matrisinde kosinüs benzerliğiyle en yakın K madde bulunur.
  3. _fuse_candidates + _rerank: iki kaynağın adayları tekilleştirilir ve Evren API /v1/rerank
     (qwen3-reranker-8b) ile yeniden sıralanır.

Her kütüphanenin arama motoru ayrıdır. Bir kütüphaneninki bütün kullanıcılar arasında paylaşıldığı için ölçümler iş parçacığına özeldir; bir
kullanıcının araması diğerinin `last_metrics` alanını ve sıralama kararını (belgelere yayma) etkilemez.
"""

from __future__ import annotations

from collections import OrderedDict
import logging
import os
import re
import sys
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

import httpx
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(PROJECT_ROOT / ".env")
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.library.profil import adsiz  # noqa: E402
from src.utils.text_excerpt import relevant_excerpt  # noqa: E402

logger = logging.getLogger(__name__)

# Rerank'e madde başına gönderilen azami karakter (≈1.500 token; model sınırı 4096 token)
RERANK_DOC_CHAR_LIMIT = 3500
# Aynı sorgu metni için embedding tekrar istenmez (sohbet, son kontrol ve aday araması sık tekrarlar)
QUERY_EMBED_CACHE_SIZE = 256


class HybridRetriever:
    """Atıf grafı, anlamsal vektör araması ve cross-encoder yeniden sıralamayı birleştiren arama motoru."""

    def __init__(self, corpus: Any = None, timeout: float = 60.0) -> None:
        if corpus is None:
            from src.library.runtime import varsayilan_kutuphane

            corpus = varsayilan_kutuphane().doc_loader
        self.corpus = corpus
        self.evren_base_url = os.getenv("EVREN_BASE_URL", "https://evren-llmapi.ssyz.org.tr/v1").rstrip("/")
        self.evren_api_key = os.getenv("EVREN_API_KEY", "")
        self.model_reranker = os.getenv("MODEL_RERANKER", "qwen3-reranker-8b")
        self.client = httpx.Client(timeout=timeout)
        self._metrics_local = threading.local()
        self._embed_cache: "OrderedDict[str, Any]" = OrderedDict()
        self._embed_lock = threading.Lock()
        self._load_local_corpus()

    # ------------------------------------------------------------------------
    # Ölçümler (iş parçacığına özel)
    # ------------------------------------------------------------------------
    @property
    def last_metrics(self) -> Dict[str, Any]:
        value = getattr(self._metrics_local, "value", None)
        if value is None:
            value = {}
            self._metrics_local.value = value
        return value

    @last_metrics.setter
    def last_metrics(self, value: Dict[str, Any]) -> None:
        self._metrics_local.value = value

    # ------------------------------------------------------------------------
    # Bellekteki külliyat
    # ------------------------------------------------------------------------
    def _load_local_corpus(self) -> None:
        from src.ingestion.embedding_builder import load_embeddings

        self._articles: Dict[str, Dict[str, Any]] = {}
        for doc in self.corpus.documents_by_id.values():
            for m in doc["maddeler"]:
                self._articles[m["madde_id"]] = {
                    "madde_id": m["madde_id"],
                    "madde_no": m.get("madde_no", ""),
                    "madde_basligi": m.get("madde_basligi", ""),
                    "bolum": m.get("bolum", ""),
                    "tam_metin": m.get("tam_metin", ""),
                    "mevzuat_id": doc["mevzuat_id"],
                    "mevzuat_adi": doc["mevzuat_adi"],
                    "norm_turu": doc["norm_turu"],
                    "norm_seviyesi": doc["norm_seviyesi"],
                }
        try:
            self._emb_ids, self._emb_matrix, _ = load_embeddings(self.corpus.processed_dir)
        except Exception as exc:  # tutarsız dosya: vektör araması devre dışı, graf çalışır
            logger.warning("Embedding dosyaları okunamadı, vektör araması kapalı: %s", exc)
            self._emb_ids, self._emb_matrix = [], None

    def _local_node(self, madde_id: str, **extra: Any) -> Optional[Dict[str, Any]]:
        art = self._articles.get(madde_id)
        if not art:
            return None
        node = dict(art)
        node.update(extra)
        return node

    def get_local_article(self, madde_id: str) -> Optional[Dict[str, Any]]:
        """Külliyattan maddenin kopyasını döndürür."""
        return self._local_node(madde_id)

    def article_relations(self, madde_id: str, limit: int = 6) -> Dict[str, List[Dict[str, Any]]]:
        """
        Bir maddenin dayandığı üst normları ve değişirse etkilenebilecek (ona atıf yapan) maddeleri
        döndürür. Sohbet ajanının fikir danışma modunda kullanılır.
        """
        ust: List[Dict[str, Any]] = []
        for e in self.corpus.graph.out_edges(madde_id):
            n = self._local_node(e["hedef_madde_id"], iliski_tipi=e.get("iliski_tipi", ""), atif_metni=e.get("atif_metni", ""))
            if n and all(x["madde_id"] != n["madde_id"] for x in ust):
                ust.append(n)
        etk: List[Dict[str, Any]] = []
        for e in self.corpus.graph.in_edges(madde_id):
            n = self._local_node(e["kaynak_madde_id"], iliski_tipi=e.get("iliski_tipi", ""), atif_metni=e.get("atif_metni", ""))
            if n and all(x["madde_id"] != n["madde_id"] for x in etk):
                etk.append(n)
        return {"ust_normlar": ust[:limit], "etkilenenler": etk[:limit]}

    def similar_upper_norms(self, madde_id: str, limit: int = 5, min_score: float = 0.70) -> List[str]:
        """
        Maddeyle aynı konuyu düzenleyen, daha üst seviyedeki maddeler (en benzer önce). Kayıtlı madde
        vektörleri kullanılır, uzak çağrı yapılmaz. Geçici maddeler alınmaz: belirli bir dönem için yazılmıştır.
        """
        import numpy as np

        art = self._articles.get(madde_id)
        if self._emb_matrix is None or not art or madde_id not in self._emb_ids:
            return []
        scores = self._emb_matrix @ self._emb_matrix[self._emb_ids.index(madde_id)]
        out: List[str] = []
        for i in np.argsort(-scores):
            if float(scores[int(i)]) < min_score or len(out) >= limit:
                break
            aday = self._articles.get(self._emb_ids[int(i)])
            if aday and aday["norm_seviyesi"] < art["norm_seviyesi"] and not re.search(r"_gm\d", aday["madde_id"]):
                out.append(aday["madde_id"])
        return out

    def close(self) -> None:
        self.client.close()

    def __enter__(self) -> "HybridRetriever":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()

    def _evren_headers(self) -> Dict[str, str]:
        return {"Authorization": f"Bearer {self.evren_api_key}", "Content-Type": "application/json"}

    # ------------------------------------------------------------------------
    # KATMAN 1: VEKTÖR ARAMASI
    # ------------------------------------------------------------------------
    def _embed_query(self, query_text: str) -> Any:
        from src.ingestion.embedding_builder import embed_texts, format_query

        key = query_text.strip()
        with self._embed_lock:
            cached = self._embed_cache.get(key)
            if cached is not None:
                self._embed_cache.move_to_end(key)
                return cached
        vec = embed_texts([format_query(query_text)], client=self.client)[0]
        with self._embed_lock:
            self._embed_cache[key] = vec
            while len(self._embed_cache) > QUERY_EMBED_CACHE_SIZE:
                self._embed_cache.popitem(last=False)
        return vec

    def _vector_search(self, query_text: str, top_k: int = 15) -> List[Dict[str, Any]]:
        import numpy as np

        if self._emb_matrix is None or not self._emb_ids:
            self.last_metrics["vector_backend"] = "yok (embedding dosyası bulunamadı)"
            return []
        t0 = time.perf_counter()
        q = self._embed_query(query_text)
        t_emb = time.perf_counter() - t0
        scores = self._emb_matrix @ q
        order = np.argsort(-scores)[: int(top_k)]
        self.last_metrics["embedding_latency_ms"] = round(t_emb * 1000, 2)
        self.last_metrics["vector_backend"] = "local"
        results: List[Dict[str, Any]] = []
        for i in order:
            node = self._local_node(
                self._emb_ids[int(i)],
                vektor_skoru=round(float(scores[int(i)]), 6),
                taban_skor=round(float(scores[int(i)]), 6),
                iliski_tipi="VEKTOR_BENZERLIGI",
                graf_yonu="VEKTOR",
                kaynak_katman="VEKTOR",
            )
            if node:
                results.append(node)
        return results

    # ------------------------------------------------------------------------
    # KATMAN 2: ATIF GRAFI GEZİNMESİ
    # ------------------------------------------------------------------------
    def _graph_traversal(self, target_madde_id: str) -> List[Dict[str, Any]]:
        center = self._local_node(
            target_madde_id, vektor_skoru=1.0, taban_skor=1.0, iliski_tipi="MERKEZ_HEDEF_MADDE",
            graf_yonu="MERKEZ", kaynak_katman="GRAF",
        )
        if not center:
            return []
        nodes = [center]
        for e in self.corpus.graph.out_edges(target_madde_id):
            n = self._local_node(
                e["hedef_madde_id"], vektor_skoru=0.0, taban_skor=1.0, iliski_tipi=e.get("iliski_tipi", "DAYANAK_ALIR"),
                graf_yonu="CIKAN_OK_UST_NORM", atif_metni=e.get("atif_metni", ""), kaynak_katman="GRAF",
            )
            if n:
                nodes.append(n)
        for e in self.corpus.graph.in_edges(target_madde_id):
            n = self._local_node(
                e["kaynak_madde_id"], vektor_skoru=0.0, taban_skor=1.0, iliski_tipi=e.get("iliski_tipi", "DAYANAK_ALIR"),
                graf_yonu="GELEN_OK_DOMINO_1", atif_metni=e.get("atif_metni", ""), kaynak_katman="GRAF",
            )
            if n:
                nodes.append(n)
            for e2 in self.corpus.graph.in_edges(e["kaynak_madde_id"]):
                n2 = self._local_node(
                    e2["kaynak_madde_id"], vektor_skoru=0.0, taban_skor=0.9, iliski_tipi=e2.get("iliski_tipi", "DAYANAK_ALIR"),
                    graf_yonu="GELEN_OK_DOMINO_2", atif_metni=e2.get("atif_metni", ""), kaynak_katman="GRAF",
                )
                if n2:
                    nodes.append(n2)
        return nodes

    # ------------------------------------------------------------------------
    # KATMAN 3: FÜZYON VE TEKİLLEŞTİRME
    # ------------------------------------------------------------------------
    @staticmethod
    def _fuse_candidates(
        graph_results: List[Dict[str, Any]],
        vector_results: List[Dict[str, Any]],
    ) -> List[Dict[str, Any]]:
        """Graf ve vektör adaylarını madde_id'ye göre tekilleştirir; graf etiketini ve taban skorunu korur."""
        fused_map: Dict[str, Dict[str, Any]] = {}
        for g_item in graph_results:
            m_id = g_item["madde_id"]
            if m_id not in fused_map or g_item.get("iliski_tipi") == "MERKEZ_HEDEF_MADDE":
                fused_map[m_id] = dict(g_item)
        for v_item in vector_results:
            m_id = v_item["madde_id"]
            if m_id in fused_map:
                existing = fused_map[m_id]
                existing["vektor_skoru"] = v_item["vektor_skoru"]
                existing["kaynak_katman"] = "GRAF+VEKTOR"
                existing["taban_skor"] = max(float(existing.get("taban_skor", 1.0)), float(v_item["vektor_skoru"]))
            else:
                fused_map[m_id] = dict(v_item)
        return list(fused_map.values())

    # ------------------------------------------------------------------------
    # KATMAN 4: CROSS-ENCODER YENİDEN SIRALAMA
    # ------------------------------------------------------------------------
    def _rerank(
        self,
        query_text: str,
        candidates: List[Dict[str, Any]],
        top_n: int = 5,
        diversify: bool = False,
    ) -> List[Dict[str, Any]]:
        """
        Aday havuzunu /v1/rerank ile sıralar; graf bağlantılı adaylara küçük bir yapısal bonus verilir.
        diversify=True (serbest metin araması): tek bir mevzuatın bütün Top-N penceresini doldurması
        engellenir.
        """
        if not candidates:
            return []

        excerpt_query = adsiz(query_text, self.corpus)
        # Reranker soru+madde çifti başına en fazla 4096 token kabul eder; uzun maddelerden
        # yalnızca soruyla ilgili cümleler gönderilir.
        doc_texts = [
            f"[{c.get('mevzuat_adi', '')} | {c.get('bolum', '')}] "
            f"{c.get('madde_no', '')} - {c.get('madde_basligi', '')}: "
            f"{relevant_excerpt(c.get('tam_metin', ''), excerpt_query, RERANK_DOC_CHAR_LIMIT)}"
            for c in candidates
        ]

        t0 = time.perf_counter()
        resp = self.client.post(
            f"{self.evren_base_url}/rerank",
            headers=self._evren_headers(),
            json={"model": self.model_reranker, "query": query_text, "documents": doc_texts},
        )
        resp.raise_for_status()
        rerank_json = resp.json()
        self.last_metrics["rerank_latency_ms"] = round((time.perf_counter() - t0) * 1000, 2)

        score_by_index: Dict[int, float] = {}
        for item in rerank_json.get("results") or rerank_json.get("data") or []:
            score = item.get("relevance_score")
            score_by_index[int(item.get("index", 0))] = float(score if score is not None else item.get("score", 0.0))

        enriched: List[Dict[str, Any]] = []
        for idx, cand in enumerate(candidates):
            r_score = score_by_index.get(idx, 0.0)
            item = dict(cand)
            item["rerank_skoru"] = round(r_score, 4)
            if item.get("kaynak_katman", "").startswith("GRAF"):
                graf_bonus = 0.25 if item.get("iliski_tipi") == "MERKEZ_HEDEF_MADDE" else 0.14
                item["hibrit_skor"] = round(r_score + graf_bonus, 4)
            else:
                item["hibrit_skor"] = round(r_score, 4)
            enriched.append(item)

        enriched.sort(key=lambda x: (x["hibrit_skor"], x["rerank_skoru"]), reverse=True)

        if diversify and len(enriched) > top_n:
            first_pass: List[Dict[str, Any]] = []
            second_pass: List[Dict[str, Any]] = []
            overflow: List[Dict[str, Any]] = []
            mevzuat_counts: Dict[str, int] = {}
            for item in enriched:
                mev_id = item.get("mevzuat_id", "")
                cnt = mevzuat_counts.get(mev_id, 0)
                if cnt == 0 and item["rerank_skoru"] >= 0.10:
                    first_pass.append(item)
                    mevzuat_counts[mev_id] = 1
                elif cnt < 2 and item["rerank_skoru"] >= 0.10:
                    second_pass.append(item)
                    mevzuat_counts[mev_id] = cnt + 1
                else:
                    overflow.append(item)
            return (first_pass + second_pass + overflow)[:top_n]
        return enriched[:top_n]

    # ------------------------------------------------------------------------
    # ANA ARAMA FONKSİYONU
    # ------------------------------------------------------------------------
    def retrieve(
        self,
        query_text: str,
        target_madde_id: Optional[str] = None,
        top_n: int = 5,
        vector_top_k: int = 15,
    ) -> List[Dict[str, Any]]:
        """
        - target_madde_id verilmişse: o maddenin graf komşuları + sorgunun vektör araması birleştirilip sıralanır.
        - Yalnızca sorgu verilmişse: vektör araması yapılır, farklı mevzuatlardan en iyi tohum maddelerin
          graf komşuları da havuza katılır ve sonuçlar belgelere yayılarak sıralanır.
        """
        self.last_metrics = {"query_text": query_text, "target_madde_id": target_madde_id}
        t_total_start = time.perf_counter()

        vector_results = self._vector_search(query_text, top_k=vector_top_k)
        graph_results: List[Dict[str, Any]] = []

        if target_madde_id:
            graph_results = self._graph_traversal(target_madde_id)
        elif vector_results:
            seed_ids: List[str] = []
            seen_mevzuat: set[str] = set()
            for v in vector_results:
                mev_id = v.get("mevzuat_id", "")
                if len(seed_ids) < 2 or (mev_id not in seen_mevzuat and len(seed_ids) < 5):
                    seed_ids.append(v["madde_id"])
                    seen_mevzuat.add(mev_id)
            for s_id in seed_ids:
                for n in self._graph_traversal(s_id):
                    if n["iliski_tipi"] == "MERKEZ_HEDEF_MADDE":
                        n["iliski_tipi"] = "TOHUM_MADDE_GRAF_MERKEZI"
                    graph_results.append(n)

        fused_candidates = self._fuse_candidates(graph_results, vector_results)
        self.last_metrics["vector_candidate_count"] = len(vector_results)
        self.last_metrics["graph_candidate_count"] = len(graph_results)
        self.last_metrics["fused_unique_candidate_count"] = len(fused_candidates)

        top_results = self._rerank(query_text, fused_candidates, top_n=top_n, diversify=not target_madde_id)
        self.last_metrics["total_latency_ms"] = round((time.perf_counter() - t_total_start) * 1000, 2)
        return top_results
