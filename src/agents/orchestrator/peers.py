"""
Eş madde taraması (src/agents/orchestrator/peers.py).

Atıfı olmayan ama ana maddeyle aynı değişikliği isteyen maddelerin aranması.
"""

from __future__ import annotations

import logging
import re
import time
from typing import Any, Dict, Optional

from src.agents import model_settings
from src.agents.peer_article_agent import collect_candidates


class PeerMixin:
    """`StatefulMevzuatOrchestrator`'ın eş madde metotları."""

    # ---- Eş madde taraması ----

    def primary_instruction_text(self) -> str:
        """Ana maddeye verilen kullanıcı talimatları (onaylanan sürüme kadar), birleştirilmiş."""
        s = self.session
        pid = s.primary_madde_id
        if not pid or pid not in s.version_stacks:
            return ""
        stack = s.version_stacks[pid]
        upto = s.active_version_index.get(pid, len(stack) - 1)
        texts = []
        for v in stack[1 : upto + 1]:
            t = re.sub(r"^\[[^\]]*\]\s*", "", (v.user_instruction or "").strip())
            if t and t not in texts:
                texts.append(t)
        return " / ".join(texts)

    def prepare_peer_search(self) -> Optional[Dict[str, Any]]:
        """Eş madde taraması için girdiler (kilit altında, LLM'siz). Aşama ARANIYOR değilse None."""
        s = self.session
        pid = s.primary_madde_id
        if s.peer_phase != "ARANIYOR" or not pid:
            return None
        p_doc = s.doc_loader.get_article(pid) or {}
        old = s.get_original_version(pid).draft_text if pid in s.version_stacks else str(p_doc.get("tam_metin") or "")
        p_ver = self._approved_or_current(pid)
        exclude = {q.madde_id for q in s.cascade_queue}
        exclude |= {e["kaynak_madde_id"] for e in s.doc_loader.graph.in_edges(pid)}  # domino ile zaten gelecek
        return {
            "primary_id": pid,
            "etiket": f"{p_doc.get('mevzuat_adi', '')} {p_doc.get('madde_no', '')}".strip(),
            "eski": old,
            "yeni": p_ver.draft_text if p_ver else old,
            "talimat": self.primary_instruction_text(),
            "exclude": exclude,
            "limit": int(model_settings.get("es_madde_limit")),
        }

    def run_peer_search(self, prep: Dict[str, Any]) -> Dict[str, Any]:
        """Aday toplama + LLM elemesi (kilit dışında). Hata olursa öneri yok sayılır (akış durmaz)."""
        t0 = time.perf_counter()
        try:
            candidates = collect_candidates(
                prep["primary_id"], prep["eski"], prep["yeni"], prep["talimat"],
                self.session.doc_loader, self.retriever, prep["exclude"], self.session.doc_loader.is_locked,
            )
            suggestions = self.peer_agent.suggest(
                {"etiket": prep["etiket"], "eski": prep["eski"], "yeni": prep["yeni"], "talimat": prep["talimat"]},
                candidates,
                prep["limit"],
            )
        except Exception:
            logging.getLogger(__name__).exception("Eş madde taraması yapılamadı")
            candidates, suggestions = [], []
        return {
            "candidates": candidates,
            "suggestions": suggestions,
            "elapsed_ms": round((time.perf_counter() - t0) * 1000),
        }
