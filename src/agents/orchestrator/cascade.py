"""
Bağlı madde (domino) uyum taslakları (src/agents/orchestrator/cascade.py).

Uyum taslağı girdilerinin hazırlanması, taslağın Kırmızı Duvar denetimi, hızlı ön eleme (triage)
ve uyum taslağının oturuma işlenmesi.
"""

from __future__ import annotations

import logging
import time
from typing import Any, Dict, List, Optional

from src.agents.peer_article_agent import peer_instruction
from src.agents.schemas import ConflictLevel
from src.agents.session_state import ES_MADDE


class CascadeMixin:
    """`StatefulMevzuatOrchestrator`'ın bağlı madde (domino) metotları."""

    def audit_cascade_draft(self, prep: Dict[str, Any], draft_out: Optional[Any]) -> Optional[Any]:
        """
        Bağlı madde (domino) uyum taslağını kaydetmeden önce üst norm denetiminden geçirir.
        Bağlam: alt maddenin kendi üst normları (graf) + onaylanan üst maddenin YENİ metni.
        Denetim servisi hata verirse None döner; taslak "denetlenmedi" olarak işaretlenir.
        """
        if draft_out is None:
            return None
        cascade_target_id = prep["cascade_target_id"]
        # Zincirdeki değişmiş maddelerin ESKİ metinleri denetim bağlamından çıkarılır (yenileri ctx_bundle'da)
        replaced = set(prep.get("chain") or [prep["parent_id"]])
        context = [
            c
            for c in self._build_fast_local_context(target_madde_id=cascade_target_id)
            if c.get("madde_id") not in replaced
        ] + list(prep["ctx_bundle"].get("context_articles") or [])
        try:
            return self.conflict_auditor.audit_proposed_text(
                target_madde_id=cascade_target_id,
                target_mevzuat=None,
                previous_text=prep["orig_text"],
                proposed_text=draft_out.onerilen_metin,
                context_maddeler=context,
                user_instruction=prep["cascade_instruction"],
            )
        except Exception:
            logging.getLogger(__name__).exception("Uyum taslağının üst norm denetimi yapılamadı: %s", cascade_target_id)
            return None

    def run_cascade_draft(self, prep: Dict[str, Any]) -> tuple:
        """
        Uyum taslağı + üst norm denetimi (kilit dışında). Engellenen taslak bir kez düzeltilip yeniden denetlenir;
        düzeltmenin sonucu `prep["duzeltme"]` içindedir.
        """
        taslak, rapor, prep["duzeltme"] = self.yaz_ve_denetle(
            taslak_girdisi=dict(
                user_instruction=prep["cascade_instruction"],
                target_madde=prep["target_art"],
                current_draft_text=prep.get("current_text", prep["orig_text"]),
                current_version_label=prep.get("current_label", "v0 (Orijinal)"),
                previous_edit_history=prep.get("history", []),
                context_maddeler=prep["ctx_bundle"]["context_articles"],
                impact_analysis=prep["ctx_bundle"]["impact_analysis"],
                ihlal=prep.get("ihlal"),
            ),
            denetle=lambda t: self.audit_cascade_draft(prep, t),
            baglam=prep["ctx_bundle"]["context_articles"],
            talep_denetimi=(lambda: self._yorumu_denetle(prep)) if prep.get("user_note") else None,
        )
        return taslak, rapor

    def _yorumu_denetle(self, prep: Dict[str, Any]) -> Any:
        """Son kontrolde kullanıcının yazdığı yorumun kendisi üst norma aykırı mı?"""
        mid = prep["cascade_target_id"]
        baglam = self._build_fast_local_context(target_madde_id=mid)
        eldeki = {c.get("madde_id") for c in baglam}
        return self.conflict_auditor.audit_turn(
            user_instruction=prep["user_note"],
            target_madde_id=mid,
            target_mevzuat=None,
            current_draft_text=prep["orig_text"],
            context_maddeler=baglam + [c for c in prep["ctx_bundle"]["context_articles"] if c.get("madde_id") not in eldeki],
        )

    def _cascade_audit_note(self, report: Optional[Any], duzeltme: Optional[Dict[str, Any]] = None) -> str:
        if report is None:
            return "Uyarı: taslak üst norm denetiminden geçirilemedi; onaylamadan önce elle kontrol edin."
        level = report.conflict_level.value
        if level == ConflictLevel.BLOKLAYICI_KIRMIZI_DUVAR.value:
            return (
                f"DİKKAT: {self.duzeltme_notu(duzeltme)}Üretilen taslak üst norm ({self.ust_norm_etiketi(report.ihlal_edilen_ust_norm_id)}) "
                "ile çelişiyor (Kırmızı Duvar); bu hâliyle onaylanamaz. Önceki hâlini koruyabilir ya da talimatı değiştirebilirsiniz."
            )
        if level == ConflictLevel.UYARI_DUZENLEME_GEREKLI.value:
            return f"{self.duzeltme_notu(duzeltme)}Üst norm denetimi uyarı verdi: {report.gerekce}"
        return self.duzeltme_notu(duzeltme) + "Taslak üst norm denetiminden geçti."

    def prepare_cascade_adaptation_inputs(
        self,
        cascade_target_id: str,
        switch_active: bool = False,
    ) -> Dict[str, Any]:
        """
        Alt madde intibak taslağı için gerekli bağlamı (<5 ms) hazırlar.
        `switch_active=False` olduğunda kullanıcının o an baktığı ekranı (`active_madde_id`) değiştirmez.
        """
        # Varsayılan madde yok; ana madde bilinmeden intibak taslağı üretilemez
        primary_id = self.session.primary_madde_id
        if not primary_id:
            raise ValueError("Uyum taslağı için önce bir ana madde düzenlenip onaylanmalıdır.")
        # Çok seviyeli domino: madde, kuyrukta bağlı olduğu (zincirdeki bir üst) maddeye uyumlanır.
        # 2. seviyedeki bir madde için bu, ana madde değil onaylanmış 1. seviye maddedir.
        chain = [
            c for c in self.session.chain_to_primary(cascade_target_id)
            if c in self.session.approved_articles
        ] or [primary_id]
        parent_id = chain[0]
        parent_ver = self._approved_or_current(parent_id)
        parent_doc = self.session.doc_loader.get_article(parent_id) or {}

        for idx, q_item in enumerate(self.session.cascade_queue):
            if q_item.madde_id == cascade_target_id:
                if switch_active:
                    self.session.cascade_active_pos = idx
                if q_item.status == "BEKLIYOR":
                    q_item.status = "DUZENLENIYOR"
                break

        self.session.ensure_article_stack_initialized(cascade_target_id)
        if switch_active:
            self.session.open_article(cascade_target_id, neighbor_count=2)

        q_target = self.session._queue_item(cascade_target_id)  # noqa: SLF001
        is_peer = q_target is not None and q_target.iliski_tipi == ES_MADDE
        if is_peer:
            # Eş madde: üst maddeye uyum değil, ana maddeye verilen talimatın AYNISI bu maddeye uygulanır
            chain = [primary_id]
            parent_id = primary_id
            parent_ver = self._approved_or_current(primary_id)
            parent_doc = self.session.doc_loader.get_article(primary_id) or {}
            cascade_instruction = peer_instruction(
                f"{parent_doc.get('mevzuat_adi', '')} {parent_doc.get('madde_no', '')}".strip(),
                self.primary_instruction_text(),
                parent_ver.draft_text if parent_ver else "",
            )
        else:
            cascade_instruction = (
                f"Üst norm konumundaki {parent_doc.get('mevzuat_adi', '')} {parent_doc.get('madde_no', '')} "
                f"hükmünde yapılan şu değişikliğe uyum (intibak) sağlayacak şekilde bu maddeyi güncelle:\n"
                f"Onaylanan Üst Madde Yeni Metni: \"{parent_ver.draft_text if parent_ver else ''}\"\n"
                "Yalnızca bu değişikliğin zorunlu kıldığı ifadeleri değiştir. Üst maddedeki yeni hükmü bu maddede tekrar "
                "etme; bu maddedeki diğer şartları, süreleri, bilgileri ve imzaları olduğu gibi bırak."
            )
        if len(chain) > 1:
            labels = []
            for c in reversed(chain):
                c_doc = self.session.doc_loader.get_article(c) or {}
                labels.append(f"{c_doc.get('mevzuat_adi', '')} {c_doc.get('madde_no', '')}".strip())
            cascade_instruction += (
                "\nDeğişiklik zinciri: " + " → ".join(labels) + " → bu madde. "
                "Zincirdeki maddelerin onaylanan yeni metinleri bağlamda verilmiştir; bu maddeyi "
                "doğrudan bağlı olduğu üst maddenin yeni metniyle tutarlı hâle getir."
            )

        # Zincirdeki her değişmiş maddenin (ana madde dahil) YENİ metni bağlama girer
        parent_context_list = []
        for c in chain:
            c_doc = self.session.doc_loader.get_article(c) or {}
            if not c_doc:
                continue
            c_ctx = dict(c_doc)
            c_ver = self._approved_or_current(c)
            if c_ver:
                c_ctx["tam_metin"] = c_ver.draft_text
            parent_context_list.append(c_ctx)

        cached_cascade = self.session.get_cached_context(cascade_target_id)
        if cached_cascade is None:
            direct_deps = []
            for e in self.session.doc_loader.graph.in_edges(cascade_target_id):
                dep_art = self.session.doc_loader.get_article(e["kaynak_madde_id"]) or {}
                direct_deps.append(
                    {
                        "madde_id": e["kaynak_madde_id"],
                        "mevzuat_adi": dep_art.get("mevzuat_adi", ""),
                        "madde_no": dep_art.get("madde_no", ""),
                        "iliski_tipi": e.get("iliski_tipi", "DAYANAK_ALIR"),
                    }
                )
            impact_data = {
                "target_madde_id": cascade_target_id,
                "impact_score": min(100, 25 + 20 * len(direct_deps)),
                "risk_level": "ORTA" if direct_deps else "DUSUK",
                "direct_dependents": direct_deps,
            }
            self.session.cache_retrieval_context(
                madde_id=cascade_target_id,
                context_articles=parent_context_list,
                impact_analysis=impact_data,
            )
            ctx_bundle = {
                "context_articles": parent_context_list,
                "impact_analysis": impact_data,
            }
        else:
            ctx_bundle = cached_cascade

        stack = self.session.version_stacks.get(cascade_target_id, [])
        doc_bundle = self.session.doc_loader.get_article_with_neighbors(
            madde_id=cascade_target_id, neighbor_count=2
        ) or {}
        target_art = dict(doc_bundle.get("target_article") or {})
        target_art["mevzuat_adi"] = doc_bundle.get("mevzuat_adi", "")
        orig_text = stack[0].draft_text if stack else str(target_art.get("tam_metin") or "")

        # Önbellekteki bağlam eski olabilir: zincirdeki maddelerin eski metinleri yerine yenileri konur
        chain_ids = {c.get("madde_id") for c in parent_context_list}
        ctx_bundle = dict(ctx_bundle)
        ctx_bundle["context_articles"] = parent_context_list + [
            c for c in (ctx_bundle.get("context_articles") or []) if c.get("madde_id") not in chain_ids
        ]

        return {
            "cascade_target_id": cascade_target_id,
            "parent_id": parent_id,
            "is_peer": is_peer,
            "chain": chain,
            "already_has_draft": len(stack) > 1,
            "cascade_instruction": cascade_instruction,
            "target_art": target_art,
            "orig_text": orig_text,
            "ctx_bundle": ctx_bundle,
        }

    def _approved_or_current(self, madde_id: str) -> Optional[Any]:
        return self.session.approved_articles.get(madde_id) or (
            self.session.get_current_version(madde_id) if madde_id in self.session.version_stacks else None
        )

    # ---- Hızlı ön eleme (triage) ----

    def prepare_triage_inputs(self) -> Dict[str, Any]:
        """
        Kuyrukta henüz ön elemeden geçmemiş, taslağı ve kararı olmayan bağlı maddeleri ve
        bağlı oldukları değişen maddelerin eski/yeni metinlerini toplar (kilit altında, LLM'siz).
        """
        s = self.session
        items: List[Dict[str, Any]] = []
        parents: Dict[str, Dict[str, str]] = {}
        for q in s.cascade_queue:
            if q.triage is not None or q.status in ("ONAYLANDI", "ONAYLANMADI"):
                continue
            if len(s.version_stacks.get(q.madde_id, [])) > 1 or q.madde_id in s.package_decisions:
                continue
            art = s.doc_loader.get_article(q.madde_id) or {}
            parent_id = q.parent_madde_id if q.parent_madde_id in s.approved_articles else s.primary_madde_id
            if not parent_id:
                continue
            if parent_id not in parents:
                p_doc = s.doc_loader.get_article(parent_id) or {}
                p_ver = self._approved_or_current(parent_id)
                old = (
                    s.get_original_version(parent_id).draft_text
                    if parent_id in s.version_stacks
                    else str(p_doc.get("tam_metin") or "")
                )
                parents[parent_id] = {
                    "etiket": f"{p_doc.get('mevzuat_adi', '')} {p_doc.get('madde_no', '')}".strip(),
                    "eski": old,
                    "yeni": p_ver.draft_text if p_ver else old,
                }
            items.append(
                {
                    "madde_id": q.madde_id,
                    "parent_id": parent_id,
                    "etiket": f"{art.get('mevzuat_adi', q.mevzuat_adi)} {art.get('madde_no', q.madde_no)}".strip(),
                    "iliski_tipi": q.iliski_tipi,
                    "metin": str(art.get("tam_metin") or ""),
                    "atiflar": [
                        {"atif_metni": e.get("atif_metni", ""), "yerler": e.get("yerler") or []}
                        for e in s.doc_loader.graph.out_edges(q.madde_id)
                        if e.get("hedef_madde_id") == parent_id
                    ],
                }
            )
        return {"items": items, "parents": parents}

    def run_triage(self, prep: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
        """Ön eleme LLM çağrısı (kilit dışında). Hata olursa bütün maddeler "gerekli" sayılır."""
        items = prep.get("items") or []
        if not items:
            return {}
        try:
            return self.triage_agent.triage(prep["parents"], items)
        except Exception:
            logging.getLogger(__name__).exception("Domino ön elemesi yapılamadı; tüm maddeler taslağa gidiyor")
            return {
                it["madde_id"]: {
                    "gerekli": True,
                    "gerekce": "Ön değerlendirme yapılamadı; uyum taslağı hazırlanıyor.",
                    "kaynak": "hata",
                }
                for it in items
            }

    def finalize_cascade_adaptation(
        self,
        prep: Dict[str, Any],
        draft_out: Optional[Any],
        t_start: float,
        conflict_report: Optional[Any] = None,
    ) -> Dict[str, Any]:
        """
        Üretilen alt madde intibak taslağını (`v1`) kaydeder; kullanıcının o an baktığı
        aktif maddeyi (`active_madde_id`) bozmaz.
        """
        cascade_target_id = prep["cascade_target_id"]
        parent_id = prep["parent_id"]
        ctx_bundle = prep["ctx_bundle"]
        draft_out_dict = None

        if draft_out is not None and len(self.session.version_stacks.get(cascade_target_id, [])) <= 1:
            self.session.apply_edit_for_article(
                madde_id=cascade_target_id,
                user_instruction=(
                    f"[Eş Madde - {parent_id}] Ana maddeyle aynı değişiklik uygulandı."
                    if prep.get("is_peer")
                    else f"[Domino İntibak - {parent_id}] Üst madde değişikliğine uyumlaştırıldı."
                ),
                new_draft_text=draft_out.onerilen_metin,
                rationale=draft_out.degisiklik_gerekcesi,
                conflict_report=conflict_report,
            )
            draft_out_dict = draft_out.model_dump(mode="json")

        for q_item in self.session.cascade_queue:
            if q_item.madde_id == cascade_target_id and q_item.status == "BEKLIYOR":
                q_item.status = "DUZENLENIYOR"

        updated_comp = (
            self.session.get_active_comparison_view()
            if self.session.active_madde_id
            else {}
        )
        t_art = prep.get("target_art") or {}
        t_label = f"{t_art.get('mevzuat_adi', '')} — {t_art.get('madde_no', cascade_target_id)}".strip(" —")
        total_ms = round((time.perf_counter() - t_start) * 1000, 2)
        return {
            "turn_action": "CASCADE_TRANSITIONED",
            "status_message": (
                (
                    f"Eş madde ({t_label}) için ana maddeyle aynı değişikliği uygulayan taslak hazırlandı. "
                    if prep.get("is_peer")
                    else f"Etkilenen alt madde ({t_label}) için onaylanan üst maddeye göre intibak taslağı hazırlandı. "
                )
                + (self._cascade_audit_note(conflict_report, prep.get("duzeltme")) if draft_out is not None else "")
            ).strip(),
            "comparison_view": updated_comp,
            "impact_analysis": ctx_bundle["impact_analysis"],
            "conflict_report": conflict_report.model_dump(mode="json") if conflict_report else None,
            "advisor_response": None,
            "draft_output": draft_out_dict,
            "docx_path": self.session.consolidated_docx_path,
            "metrics": {"total_turn_latency_ms": total_ms},
        }
