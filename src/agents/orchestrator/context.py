"""
Madde bağlamı ve hızlı etki analizi (src/agents/orchestrator/context.py).

Seçili belge özeti, hedef maddenin yerel bağlamı (komşu maddeler, atıf grafı, üst norm), domino etki
analizi ve bunların oturum önbelleğine yüklenmesi.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from src.library.levels import YONERGE
from src.retrieval.impact_rules import RELATION_WEIGHTS, classify_impact_level, is_procedural_change


class ContextMixin:
    """`StatefulMevzuatOrchestrator`'ın bağlam ve etki analizi metotları."""

    def _build_selected_doc_summary(self, mevzuat_id: Optional[str]) -> Optional[str]:
        if not mevzuat_id:
            return None
        doc = self.session.doc_loader.get_full_document(mevzuat_id)
        if not doc:
            return None
        lines = []
        for m in doc.get("maddeler", []):
            lines.append(
                f"    * {m['madde_id']} ({m['madde_no']} - {m.get('madde_basligi', '')})"
            )
        return "\n".join(lines)

    def _build_fast_local_context(
        self,
        target_madde_id: str,
        search_query: str = "",
    ) -> List[Dict[str, Any]]:
        """
        Hedef madde kimliği (`target_madde_id`) bilindiğinde uzak Embedding/Reranker API'sini
        beklemeden (<10 ms) bellek içi `DocumentContextLoader` ve `citations_graph.json`
        üzerinden üst normları, hedef maddeyi ve bağımlı alt normları toplar.
        """
        context_list: List[Dict[str, Any]] = []
        seen_ids: set = set()

        def _add_article(m_id: str, src_type: str, rel_type: str = "") -> None:
            if not m_id or m_id in seen_ids:
                return
            art = self.session.doc_loader.get_article(m_id)
            if not art:
                return
            seen_ids.add(m_id)
            art_copy = dict(art)
            art_copy["source_type"] = src_type
            art_copy["iliski_tipi"] = rel_type
            art_copy["rerank_score"] = 1.0 if src_type == "target_self" else 0.92
            context_list.append(art_copy)

        # 1. Hedef maddenin kendisi
        _add_article(target_madde_id, "target_self")

        # 2. Doğrudan ve 2. derece üst normlar (target -> üst norm -> en üst norm)
        for e in self.session.doc_loader.graph.out_edges(target_madde_id):
            up_id = e["hedef_madde_id"]
            _add_article(up_id, "graph_upper_norm", e.get("iliski_tipi", "DAYANAK_ALIR"))
            for e2 in self.session.doc_loader.graph.out_edges(up_id):
                # 2. derecede yalnızca daha üst belgeye giden atıflar izlenir; üst normun kendi
                # içindeki madde atıfları bağlamı gereksiz şişirir.
                if e2.get("yon", "ust_norma") != "belge_ici":
                    _add_article(
                        e2["hedef_madde_id"],
                        "graph_upper_norm",
                        e2.get("iliski_tipi", "DAYANAK_ALIR"),
                    )

        # 3. Doğrudan bağımlı alt normlar (alt norm -> target)
        for e in self.session.doc_loader.graph.in_edges(target_madde_id):
            _add_article(
                e["kaynak_madde_id"],
                "graph_dependent",
                e.get("iliski_tipi", "DAYANAK_ALIR"),
            )

        # 4. Atıf vermese de aynı konuyu düzenleyen üst norm maddeleri (vektör benzerliği, uzak çağrı yok)
        for m_id in self.retriever.similar_upper_norms(target_madde_id):
            _add_article(m_id, "similar_upper_norm", "KONU_BENZERLIGI")

        return context_list

    def _calculate_fast_local_impact(
        self,
        target_madde_id: str,
        change_description: str = "",
    ) -> Dict[str, Any]:
        """
        Hafızadaki yerel `local_graph_edges` ve `doc_loader` üzerinden
        uzak bir servise gitmeden (<0.2 ms) 1. ve 2. derece Domino Etki
        Puanını ve etkilenen alt maddeleri birebir aynı ağırlık kurallarıyla hesaplar.
        """
        weights = RELATION_WEIGHTS
        is_proc = is_procedural_change(change_description)

        deg1_items: List[Dict[str, Any]] = []
        deg1_ids: set[str] = set()
        raw_score = 0.0
        rev_list: List[str] = []

        for e in self.session.doc_loader.graph.in_edges(target_madde_id):
            src_id = e["kaynak_madde_id"]
            if src_id == target_madde_id or src_id in deg1_ids:
                continue
            deg1_ids.add(src_id)
            rel = e.get("iliski_tipi", "DAYANAK_ALIR")
            art = self.session.doc_loader.get_article(src_id) or {}
            w = 10 if (is_proc and rel == "SURE_VEYA_SAYI_BAGLAR") else weights.get(rel, 10)
            raw_score += w * 1.0
            item = {
                "madde_id": src_id,
                "madde_no": art.get("madde_no", ""),
                "madde_basligi": art.get("madde_basligi", ""),
                "mevzuat_adi": art.get("mevzuat_adi", ""),
                "norm_seviyesi": art.get("norm_seviyesi", YONERGE),
                "norm_turu": art.get("norm_turu", ""),
                "iliski_tipi": rel,
                "aciklama": e.get("aciklama", ""),
                "degree": 1,
                "katki_puani": float(w),
            }
            deg1_items.append(item)
            rev_list.append(
                f"[1. Derece - {rel}] {item['mevzuat_adi']} | {item['madde_no']} - {item['madde_basligi']} ({src_id})"
            )

        deg2_items: List[Dict[str, Any]] = []
        deg2_ids: set[str] = set()
        for e in self.local_graph_edges:
            if e.get("hedef_madde_id") in deg1_ids:
                src_id = e["kaynak_madde_id"]
                if src_id == target_madde_id or src_id in deg1_ids or src_id in deg2_ids:
                    continue
                deg2_ids.add(src_id)
                rel = e.get("iliski_tipi", "DAYANAK_ALIR")
                art = self.session.doc_loader.get_article(src_id) or {}
                w = (10 if (is_proc and rel == "SURE_VEYA_SAYI_BAGLAR") else weights.get(rel, 10)) * 0.5
                raw_score += w
                item = {
                    "madde_id": src_id,
                    "madde_no": art.get("madde_no", ""),
                    "madde_basligi": art.get("madde_basligi", ""),
                    "mevzuat_adi": art.get("mevzuat_adi", ""),
                    "norm_seviyesi": art.get("norm_seviyesi", YONERGE),
                    "norm_turu": art.get("norm_turu", ""),
                    "iliski_tipi": rel,
                    "aciklama": e.get("aciklama", ""),
                    "degree": 2,
                    "katki_puani": float(w),
                }
                deg2_items.append(item)
                rev_list.append(
                    f"[2. Derece - {rel}] {item['mevzuat_adi']} | {item['madde_no']} - {item['madde_basligi']} ({src_id})"
                )

        final_score = int(round(min(raw_score, 100.0)))
        lvl = classify_impact_level(final_score).value
        return {
            "target_madde_id": target_madde_id,
            "impact_score": final_score,
            "impact_level": lvl,
            "risk_level": lvl,
            "is_procedural_change": is_proc,
            "direct_dependents": deg1_items,
            "indirect_dependents": deg2_items,
            "total_affected_count": len(deg1_items) + len(deg2_items),
            "revision_required_list": rev_list,
        }

    def _ensure_article_and_context_loaded(
        self,
        target_madde_id: str,
        search_query: str,
        top_n: int = 5,
    ) -> Dict[str, Any]:
        """
        Madde henüz açılmamışsa veya önbellekte bağlamı yoksa yerel graf bağlamını (<1 ms)
        ve yerel atıf grafiği etki hesabını (<0.2 ms) çalıştırıp `self.session` içine kaydeder.
        """
        if self.session.active_madde_id != target_madde_id:
            self.session.open_article(target_madde_id, neighbor_count=2)

        cached = self.session.get_cached_context(target_madde_id)
        if cached is not None:
            # Bağlı maddenin önbelleğinde yalnızca ana maddenin yeni metni bulunabilir; denetçi maddenin üst
            # normlarını da görmelidir. Aynı kimlikte önbellekteki (paketteki yeni) metin geçerlidir.
            eldeki = cached.get("context_articles") or []
            kimlikler = {c.get("madde_id") for c in eldeki}
            eksik = [
                c for c in self._build_fast_local_context(target_madde_id=target_madde_id, search_query=search_query)
                if c["madde_id"] not in kimlikler
            ]
            return {**cached, "context_articles": eksik + list(eldeki)} if eksik else cached

        # Hedef madde biliniyorsa uzak Embedding/Reranker API'sini beklemeden (<1 ms) yerel graf bağlamını kur
        context_articles = self._build_fast_local_context(
            target_madde_id=target_madde_id,
            search_query=search_query,
        )
        if len(context_articles) <= 1:
            context_articles = self.retriever.retrieve(
                query_text=search_query,
                target_madde_id=target_madde_id,
                top_n=top_n,
            )

        impact_data = self._calculate_fast_local_impact(
            target_madde_id=target_madde_id,
            change_description=search_query,
        )
        self.session.cache_retrieval_context(
            madde_id=target_madde_id,
            context_articles=context_articles,
            impact_analysis=impact_data,
        )
        return {
            "context_articles": context_articles,
            "impact_analysis": impact_data,
        }
