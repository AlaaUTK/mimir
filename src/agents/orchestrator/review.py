"""
Son kontrol düzeltmeleri (src/agents/orchestrator/review.py).

Etkileşimli son kontrolde tek maddenin yeniden yazılması, önceden yazım önbelleği ve sonucun
oturuma işlenmesi.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from src.agents.orchestrator.correction import engelli
from src.agents.schemas import DraftOutput, HierarchyConflictReport


class ReviewEditMixin:
    """`StatefulMevzuatOrchestrator`'ın son kontrol düzeltme metotları."""

    # ---- Etkileşimli son kontrol: tek maddenin yeniden yazılması ----

    REVIEW_CONTEXT_LIMIT = 6

    def prepare_review_edit_inputs(self, user_note: str = "", target: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """
        Açık son kontrol düzeltmesi için taslak girdileri (kilit altında, LLM'siz). Madde, kullanıcının son
        onayladığı metnin üzerine; bulunan sorunu giderecek ve paketteki yeni metinlerle tutarlı olacak
        şekilde yeniden yazılır. Bağlamda paketin onaylanan YENİ metinleri yer alır.
        """
        s = self.session
        if target is not None:
            # Toplu düzenlemede arka planda önceden yazım: madde henüz açılmadı, oturum durumu değişmez.
            # Taslak, start_review_edit'in kullanacağı metnin (onaylı sürüm ya da yürürlükteki metin) üzerine yazılır.
            snap = {"madde_id": target["madde_id"], "gerekce": target.get("gerekce", ""), "draft_ready": False}
        else:
            snap = s.review_edit
        if not snap:
            raise ValueError("Açık bir son kontrol düzeltmesi yok.")
        mid = snap["madde_id"]
        doc_bundle = s.doc_loader.get_article_with_neighbors(madde_id=mid, neighbor_count=2) or {}
        target_art = dict(doc_bundle.get("target_article") or {})
        target_art["mevzuat_adi"] = doc_bundle.get("mevzuat_adi", "")
        stack = s.version_stacks.get(mid) or []
        if target is not None:
            approved = s.approved_articles.get(mid)
            base = approved or (stack[0] if stack else None)
            curr = base or type("V", (), {"draft_text": str(target_art.get("tam_metin") or ""), "version_label": "v0 (Orijinal)"})()
            idx = 1 if approved else 0
            stack = stack or []
            if approved:
                stack = [v for v in stack if v.version_no <= approved.version_no] or [approved]
                idx = len(stack) - 1
        else:
            curr = s.get_current_version(mid)
            idx = s.active_version_index.get(mid, 0)

        ctx: List[Dict[str, Any]] = []
        labels: List[str] = []
        ordered = ([s.primary_madde_id] if s.primary_madde_id else []) + [q.madde_id for q in s.cascade_queue]
        for cid in ordered:
            dec = s.package_decisions.get(cid) or {}
            if cid == mid or dec.get("decision") != "ONAYLANDI" or len(ctx) >= self.REVIEW_CONTEXT_LIMIT:
                continue
            c_doc = s.doc_loader.get_article(cid)
            if not c_doc:
                continue
            c_ctx = dict(c_doc)
            c_ctx["tam_metin"] = dec.get("proposed_text") or c_ctx.get("tam_metin", "")
            ctx.append(c_ctx)
            labels.append(f"{c_doc.get('mevzuat_adi', '')} {c_doc.get('madde_no', '')}".strip())

        direct_deps = []
        for e in s.doc_loader.graph.in_edges(mid):
            dep_art = s.doc_loader.get_article(e["kaynak_madde_id"]) or {}
            direct_deps.append({
                "madde_id": e["kaynak_madde_id"],
                "mevzuat_adi": dep_art.get("mevzuat_adi", ""),
                "madde_no": dep_art.get("madde_no", ""),
                "madde_basligi": dep_art.get("madde_basligi", ""),
                "iliski_tipi": e.get("iliski_tipi", "DAYANAK_ALIR"),
            })
        changed_before = idx > 0
        note = (user_note or "").strip()
        if note and snap.get("draft_ready"):
            # Kullanıcının yorumuyla yeni taslak: mevcut düzeltme taslağının üzerine yalnızca istenen değişiklik
            instruction = (
                "SON KONTROL DÜZELTMESİ — KULLANICI YORUMU. Bu madde son kontrolde şu konu yüzünden yeniden yazıldı:\n"
                f"\"{snap.get('gerekce') or '—'}\"\n"
                f"Kullanıcı mevcut taslak için şunu istiyor:\n\"{note}\"\n"
                + (f"Pakette onaylanan maddeler: {', '.join(labels)}. Yeni metinleri bağlamda verilmiştir.\n" if labels else "")
                + "Mevcut taslağı bu isteğe göre düzenle. Kullanıcının istemediği yerlere dokunma; taslakta daha önce "
                "yapılan düzeltmeleri, kullanıcı aksini istemedikçe koru."
            )
        else:
            instruction = None
        instruction = instruction or (
            "SON KONTROL DÜZELTMESİ. Değişiklik paketinin son kontrolünde bu madde için şu konu bulundu:\n"
            f"\"{snap.get('gerekce') or 'Değişen maddelerle tutarlılık gözden geçirilmeli.'}\"\n"
            + (f"Pakette onaylanan maddeler: {', '.join(labels)}. Yeni metinleri bağlamda verilmiştir.\n" if labels else "")
            + (
                "Bu maddenin mevcut taslağı daha önce onaylandı; onaylanan değişiklikleri koru, yalnızca bulunan "
                "konuyu gidermek için gereken yerleri değiştir."
                if changed_before else
                "Bu madde şimdiye kadar değiştirilmedi. Bulunan konuyu giderecek ve paketteki yeni metinlerle "
                "tutarlı olacak şekilde yalnızca gereken yerleri değiştir; ilgisiz hükümlere dokunma."
            )
            + " Çelişkiyi, var olan bir şartı, imzayı, bilgiyi ya da sorumluluğu silerek giderme; yeni metin paketteki "
            "bütün maddelerle birlikte uyumlu olmalı ve yeni bir farklılık doğurmamalı."
        )
        return {
            "cascade_target_id": mid,
            "parent_id": s.primary_madde_id or mid,
            "chain": [c["madde_id"] for c in ctx],
            "is_peer": False,
            "cascade_instruction": instruction,
            "user_note": note,
            "target_art": target_art,
            "orig_text": stack[0].draft_text if stack else str(target_art.get("tam_metin") or ""),
            "current_text": curr.draft_text,
            "current_label": curr.version_label,
            "history": [v.user_instruction for v in stack[1 : idx + 1]],
            "ihlal": self.surum_ihlali(curr, ctx),
            "ctx_bundle": {
                "context_articles": ctx,
                "impact_analysis": {
                    "target_madde_id": mid,
                    "impact_score": min(100, 25 + 20 * len(direct_deps)),
                    "risk_level": "ORTA" if direct_deps else "DUSUK",
                    "direct_dependents": direct_deps,
                },
            },
        }

    @staticmethod
    def review_cache_entry(prep: Dict[str, Any], draft_out: Any, report: Optional[Any]) -> Dict[str, Any]:
        """Önceden yazılan taslağın saklanacak hâli (JSON uyumlu; proje kaydına girer)."""
        return {
            "madde_id": prep["cascade_target_id"],
            "base_text": prep["current_text"],
            "draft": draft_out.model_dump(mode="json"),
            "report": report.model_dump(mode="json") if report is not None else None,
            "duzeltme": prep.get("duzeltme"),
        }

    @staticmethod
    def review_from_cache(entry: Dict[str, Any]) -> tuple:
        return DraftOutput(**entry["draft"]), (HierarchyConflictReport(**entry["report"]) if entry.get("report") else None)

    def run_review_draft(self, prep: Dict[str, Any]) -> tuple:
        """Düzeltme taslağı + üst norm denetimi (kilit dışında). Taslak yazılamazsa hata fırlatır."""
        return self.run_cascade_draft(prep)

    def finalize_review_draft(self, prep: Dict[str, Any], draft_out: Any, report: Optional[Any]) -> Dict[str, Any]:
        """Düzeltme taslağını yeni sürüm olarak kaydeder; madde karşılaştırma ekranında açık kalır."""
        s = self.session
        mid = prep["cascade_target_id"]
        gerekce = (s.review_edit or {}).get("gerekce", "")
        s.apply_edit_for_article(
            madde_id=mid,
            user_instruction=(
                f"[Son Kontrol - Kullanıcı yorumu] {prep['user_note'][:300]}" if prep.get("user_note")
                else f"[Son Kontrol] {gerekce[:160]}"
            ),
            new_draft_text=draft_out.onerilen_metin,
            rationale=draft_out.degisiklik_gerekcesi,
            conflict_report=report,
        )
        s.mark_review_draft_ready()
        s.open_article(mid, neighbor_count=2)
        t_art = prep.get("target_art") or {}
        t_label = f"{t_art.get('mevzuat_adi', '')} — {t_art.get('madde_no', mid)}".strip(" —")
        unchanged = draft_out.onerilen_metin.strip() == (prep.get("current_text") or "").strip()
        return {
            "turn_action": "REVIEW_DRAFT_READY",
            "status_message": (
                f"Son kontrol düzeltmesi: {t_label} için yeni taslak hazırlandı. "
                + ("Üst norma uygun kalmak için metin öncekiyle aynı bırakıldı. " if unchanged and prep.get("duzeltme")
                   else "Model metinde değişiklik gerekmediğini düşündü; taslak öncekiyle aynı. " if unchanged else "")
                + self._cascade_audit_note(report, prep.get("duzeltme"))
                + ("" if engelli(report) else " Onaylarsanız bu metin pakete yazılır; onaylamazsanız önceki hâli kalır.")
            ),
            "comparison_view": s.get_active_comparison_view(),
            "impact_analysis": prep["ctx_bundle"]["impact_analysis"],
            "conflict_report": report.model_dump(mode="json") if report else None,
            "advisor_response": None,
            "draft_output": draft_out.model_dump(mode="json"),
            "docx_path": s.consolidated_docx_path,
            "metrics": {"total_turn_latency_ms": 0.0},
        }
