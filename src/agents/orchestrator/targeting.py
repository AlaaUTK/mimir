"""
Hedef maddenin bulunması (src/agents/orchestrator/targeting.py).

Kullanıcı mesajının sınıflandırılması, aday madde araması ve "hangi madde?" yanıtı.
"""

from __future__ import annotations

import logging
import time
from typing import Any, Dict, List, Optional

from src.agents.schemas import SessionTurnIntentType

logger = logging.getLogger(__name__)


class TargetingMixin:
    """`StatefulMevzuatOrchestrator`'ın hedef madde bulma metotları."""

    def _get_recent_instructions(self, madde_id: Optional[str]) -> List[str]:
        if not madde_id or madde_id not in self.session.version_stacks:
            return []
        curr_idx = self.session.active_version_index.get(madde_id, 0)
        stack = self.session.version_stacks[madde_id][: curr_idx + 1]
        return [
            f"{v.version_label}: {v.user_instruction}"
            for v in stack
            if v.version_no > 0
        ]

    def _valid_target(self, madde_id: Optional[str]) -> Optional[str]:
        """Yalnızca külliyatta gerçekten bulunan bir madde kimliğini hedef kabul eder."""
        if madde_id and self.session.doc_loader.get_article(madde_id):
            return madde_id
        return None

    TARGET_CANDIDATE_LIMIT = 8

    def _search_target_candidates(self, user_message: str) -> List[Dict[str, Any]]:
        """
        Aktif madde ve seçili belge yokken hedef bulma ajanına verilecek aday maddeler. Ajan madde
        numarasını ezberden tahmin etmez, yalnızca bu listeden seçer. Arama (embedding + rerank) ~2 sn
        sürer; sonuç "hangi madde?" yanıtında da kullanılır.
        """
        key = user_message.strip()
        if self._target_candidates_cache and self._target_candidates_cache[0] == key:
            return self._target_candidates_cache[1]
        try:
            hits = self.retriever.retrieve(query_text=key, top_n=self.TARGET_CANDIDATE_LIMIT)
        except Exception as exc:  # arama servisi erişilemezse ajan aday listesi olmadan çalışır
            logger.warning("Hedef madde adayları aranamadı; aday listesi olmadan devam ediliyor: %s", exc)
            hits = []
        candidates: List[Dict[str, Any]] = []
        for h in hits:
            m_id = h.get("madde_id")
            art = self.session.doc_loader.get_article(m_id) if m_id else None
            if not art or any(c["madde_id"] == m_id for c in candidates):
                continue
            metin = " ".join((art.get("tam_metin") or "").split())
            candidates.append(
                {
                    "madde_id": m_id,
                    "mevzuat_adi": art.get("mevzuat_adi", ""),
                    "madde_no": art.get("madde_no", ""),
                    "madde_basligi": art.get("madde_basligi", ""),
                    "degistirilemez": self.session.doc_loader.is_locked(m_id),
                    "ozet": metin[:160],
                }
            )
        self._target_candidates_cache = (key, candidates)
        return candidates

    def _classify_user_turn(
        self,
        user_message: str,
        active_id: Optional[str],
        active_ver_label: str,
        selected_doc_id: Optional[str],
    ) -> tuple[Any, float]:
        """prepare_turn_target ve process_turn'ün ortak niyet sınıflandırması."""
        selected_doc_summary = (
            self._build_selected_doc_summary(selected_doc_id)
            if not active_id and selected_doc_id
            else None
        )
        candidate_provider = (
            (lambda: self._search_target_candidates(user_message))
            if not active_id and not selected_doc_id
            else None
        )
        turn_cls = self.intent_agent.classify_turn(
            user_text=user_message,
            active_madde_id=active_id,
            active_version_label=active_ver_label,
            recent_instructions=self._get_recent_instructions(active_id),
            selected_mevzuat_id=selected_doc_id,
            selected_doc_articles_summary=selected_doc_summary,
            candidate_provider=candidate_provider,
        )
        intent_latency_ms = round(
            float(self.intent_agent.last_diagnostics.get("llm_latency_ms", 0.0)), 2
        )
        return turn_cls, intent_latency_ms

    def _target_needed_response(
        self,
        user_message: str,
        turn_cls: Any,
        t_start: float,
        intent_latency_ms: float,
    ) -> Dict[str, Any]:
        """
        Komutun hangi maddeye ait olduğu belirlenemediğinde hiçbir madde açılmaz;
        kullanıcıya hangi maddeyi kastettiği sorulur ve arama ile bulunan aday maddeler önerilir.
        """
        # Hedef bulmada yapılan arama varsa yeniden kullanılır (ikinci embedding+rerank yok).
        # Düzenlenebilir maddeler önce gösterilir; kilitli üst normlar hedef olamaz.
        found = self._search_target_candidates(user_message)
        candidates = [
            {k: c[k] for k in ("madde_id", "mevzuat_adi", "madde_no", "madde_basligi", "degistirilemez")}
            for c in sorted(found, key=lambda c: c["degistirilemez"])
        ][:3]

        msg = (
            "Komutunuzun hangi maddeye uygulanacağını belirleyemedim, bu yüzden hiçbir madde değiştirilmedi. "
            "Lütfen belgeyi ve madde numarasını yazın (örn. \"... Yönetmeliği madde 35\") "
            "ya da Kütüphane'den maddeyi seçip komutu tekrar gönderin."
        )
        if candidates:
            msg += " Kastettiğiniz madde şunlardan biri olabilir: " + "; ".join(
                f"{c['mevzuat_adi']} — {c['madde_no']} ({c['madde_basligi']})" for c in candidates
            ) + "."
        total_ms = round((time.perf_counter() - t_start) * 1000, 2)
        return {
            "turn_action": "TARGET_NEEDED",
            "turn_classification": turn_cls.model_dump(mode="json"),
            "status_message": msg,
            "target_candidates": candidates,
            "comparison_view": (
                self.session.get_active_comparison_view() if self.session.active_madde_id else None
            ),
            "impact_analysis": {},
            "conflict_report": None,
            "advisor_response": None,
            "draft_output": None,
            "docx_path": self.session.consolidated_docx_path,
            "metrics": {
                "intent_llm_latency_ms": intent_latency_ms,
                "total_turn_latency_ms": total_ms,
            },
        }

    def prepare_turn_target(self, user_message: str) -> Dict[str, Any]:
        """
        Kullanıcı bir komut gönderdiğinde LLM düzenlemesine başlamadan ÖNCE:
          1. Eğer kullanıcı tekli belge önizlemesinde bir maddeye tıklamışsa (`preselected_madde_id`)
             veya komutta madde/belge belirtmişse hedef maddeyi tespit eder,
          2. Hedef maddeyi (`v0`) yan yana karşılaştırma ekranında açar,
          3. Böylece ön yüzde sol pencerede orijinal belge (`v0`), sağ pencerede ise
             yarı şeffaf yeşil 'ODAK MADDE — DÜZENLEME YAPILIYOR' kutusu anında görünür.
        """
        active_id = self.session.active_madde_id
        preselected_id = self.session.preselected_madde_id
        selected_doc_id = self.session.selected_mevzuat_id

        # Eğer tekli belge önizlemesinde bir maddeye tıklanmışsa (`preselected_id`) onu aktif kabul et
        effective_active_id = active_id or preselected_id
        active_ver_label = (
            self.session.get_current_version(effective_active_id).version_label
            if (effective_active_id and effective_active_id in self.session.version_stacks)
            else "v0 (Orijinal)"
        )
        turn_cls, intent_latency_ms = self._classify_user_turn(
            user_message, effective_active_id, active_ver_label, selected_doc_id
        )
        self._prepared_turn_cache = (user_message.strip(), turn_cls, intent_latency_ms)

        is_fast_undo = turn_cls.turn_intent == SessionTurnIntentType.GERI_AL_UNDO
        # Hedef bulunamazsa varsayılan bir maddeye düşülmez;
        # process_turn kullanıcıya "hangi madde?" diye sorar ve aday maddeleri önerir.
        target_id = self._valid_target(turn_cls.target_madde_id) or effective_active_id

        if not is_fast_undo and target_id:
            if self.session.active_madde_id != target_id:
                self.session.open_article(target_id, neighbor_count=2)

        return {
            "target_madde_id": self.session.active_madde_id or target_id,
            "turn_intent": turn_cls.turn_intent.value,
            "is_fast_undo": is_fast_undo,
        }
