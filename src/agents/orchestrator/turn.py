"""
Taslak turu (src/agents/orchestrator/turn.py).

Komutla taslak yazımı ve revizyon (`process_turn`), elle düzenleme, geri alma ve
"etkilenen maddeleri de düzelt" komutu.
"""

from __future__ import annotations

import re
import time
from typing import Any, Dict, List, Optional

from src.agents.cascade_triage_agent import quantities
from src.agents.schemas import ConflictLevel, SessionTurnIntentType
from src.utils.text_excerpt import tr_lower


# "üçe çıkar", "3'e indir", "on beş güne uzat"
_SAYI_DEGISIKLIGI_RE = re.compile(
    r"(?<!\w)(?:\d+|bir|iki|üç|dör[td]|beş|altı|yedi|sekiz|dokuz|on|yirmi|otuz)(?:['’]?\w{1,3})?(?:\s+\w+){0,2}\s+"
    r"(?:çıkar|indir|düşür|yükselt|uzat|kısalt|azalt|art[ıt]?ır|olsun)"
)


def _birim(sayi_ifadesi: str) -> str:
    """"iki ek sınav" → "ek sınav", "on beş gün" → "gün"."""
    return re.sub(r"^(?:\d+|on beş|\S+)\s*", "", sayi_ifadesi)


class TurnMixin:
    """`StatefulMevzuatOrchestrator`'ın taslak turu metotları."""

    def _changes_upper_norm_quantity(
        self, message: str, current_text: str, context_articles: List[Dict[str, Any]], target_id: str
    ) -> bool:
        """
        Talimat bir sayıyı artırıp azaltıyor ve üst norm aynı şeyi sayıyla sınırlıyor mu? Ya maddedeki süre/sayı üst
        normda aynen geçer ya da madde sayıyı yazmadan üst norma gönderme yapar ve talimat onun birimini anar ("ek sınav").
        """
        talimat = tr_lower(message)
        if not _SAYI_DEGISIKLIGI_RE.search(talimat):
            return False
        seviye = int((self.session.doc_loader.get_article(target_id) or {}).get("norm_seviyesi") or 0)
        mevcut = quantities(current_text)
        for c in context_articles:
            if int(c.get("norm_seviyesi") or 99) >= seviye:
                continue
            ust = quantities(str(c.get("tam_metin") or ""))
            if mevcut & ust or any(re.search(rf"(?<!\w){re.escape(_birim(q))}", talimat) for q in ust):
                return True
        return False

    def undo_step(self) -> Dict[str, Any]:
        """Toolbar veya sohbet üzerinden doğrudan bir önceki versiyona (Undo) döner."""
        t_start = time.perf_counter()
        undo_res = self.session.undo()
        comp_view = self.session.get_active_comparison_view()
        cached = self.session.get_cached_context() or {}
        total_ms = round((time.perf_counter() - t_start) * 1000, 2)
        return {
            "turn_action": "UNDO_RESTORED",
            "turn_classification": {
                "turn_intent": SessionTurnIntentType.GERI_AL_UNDO.value,
                "target_madde_id": self.session.active_madde_id,
                "kullanici_talimati_ozeti": "Bir önceki versiyona geri dönüldü (Undo).",
                "requires_db_retrieval": False,
                "confidence": 1.0,
            },
            "status_message": undo_res["message"],
            "comparison_view": comp_view,
            "impact_analysis": cached.get("impact_analysis") or {},
            "conflict_report": None,
            "advisor_response": None,
            "draft_output": None,
            "docx_path": None,
            "metrics": {
                "intent_llm_latency_ms": 0.0,
                "draft_or_undo_latency_ms": 0.0,
                "total_turn_latency_ms": total_ms,
            },
        }

    def _domino_command_response(self, turn_cls: Any, t_start: float, intent_latency_ms: float) -> Dict[str, Any]:
        """Sohbet benzeri "etkilenen maddeleri de düzelt" komutu: ana maddeyi onaylar ya da durumu bildirir."""
        s = self.session
        active_id = s.active_madde_id
        needs_adaptation: Optional[str] = None
        if s.primary_approved:
            pending = sum(1 for q in s.cascade_queue if q.status not in ("ONAYLANDI", "ONAYLANMADI"))
            action = "INFO_RESPONSE"
            msg = (
                "Ana madde zaten onaylandı. Bağlı maddeler listede; "
                + (f"{pending} madde kararınızı bekliyor." if pending else "hepsi için karar verildi.")
            )
        elif active_id and active_id == (s.primary_madde_id or active_id) and s.article_changed(active_id):
            dec = s.record_article_decision("ONAYLANDI")  # Kırmızı Duvar'daki metin için ValueError fırlatır
            needs_adaptation = dec.get("needs_llm_adaptation_for")
            action = dec["action"]
            msg = dec["message"] + (
                " Bağlı maddeler için uyum taslakları otomatik hazırlanıyor." if s.cascade_queue else ""
            )
        else:
            action = "INFO_RESPONSE"
            msg = (
                "Bağlı maddelere geçmek için önce ana maddede bir değişiklik yapıp onaylamanız gerekir. "
                "Onaydan sonra etkilenen maddeler otomatik listelenir."
            )
        cached = (s.get_cached_context(s.primary_madde_id) if s.primary_madde_id else None) or {}
        return {
            "turn_action": action,
            "turn_classification": turn_cls.model_dump(mode="json"),
            "status_message": msg,
            "needs_llm_adaptation_for": needs_adaptation,
            "comparison_view": s.get_active_comparison_view() if s.active_madde_id else None,
            "impact_analysis": cached.get("impact_analysis") or {},
            "conflict_report": None,
            "advisor_response": None,
            "draft_output": None,
            "docx_path": s.consolidated_docx_path,
            "metrics": {
                "intent_llm_latency_ms": intent_latency_ms,
                "total_turn_latency_ms": round((time.perf_counter() - t_start) * 1000, 2),
            },
        }

    def process_turn(
        self,
        user_message: str,
        top_n: int = 5,
        selected_quote: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Kullanıcının gönderdiği yeni mesajı mevcut oturum hafızasıyla birlikte işler ve
        hem yan yana PDF karşılaştırma ekranının verisini (`comparison_view`) hem de
        alt bilgi/uyarı konsolunun verisini (`console_info`) döndürür.
        """
        t_start = time.perf_counter()

        active_id = self.session.active_madde_id or self.session.preselected_madde_id
        selected_doc_id = self.session.selected_mevzuat_id
        active_ver_label = (
            self.session.get_current_version(active_id).version_label
            if (active_id and active_id in self.session.version_stacks)
            else "v0 (Orijinal)"
        )
        # Eğer `prepare_turn_target` az önce bu mesaj için çalıştıysa tekrar sınıflandırma yapma
        if self._prepared_turn_cache and self._prepared_turn_cache[0] == user_message.strip():
            _, turn_cls, intent_latency_ms = self._prepared_turn_cache
            self._prepared_turn_cache = None
        else:
            turn_cls, intent_latency_ms = self._classify_user_turn(
                user_message, active_id, active_ver_label, selected_doc_id
            )
        recent_history = self._get_recent_instructions(active_id)

        # ---------------------------------------------------------------------
        # DURUM 1: GERİ ALMA (UNDO) — "Beğenmedim, bir önceki haline getir" veya "2 düzenleme öncesine git"
        # ---------------------------------------------------------------------
        if turn_cls.turn_intent == SessionTurnIntentType.GERI_AL_UNDO:
            undo_steps = getattr(turn_cls, "undo_steps", 1) or 1
            undo_res = self.session.undo(steps=undo_steps)
            comp_view = self.session.get_active_comparison_view()
            cached = self.session.get_cached_context() or {}
            total_ms = round((time.perf_counter() - t_start) * 1000, 2)
            return {
                "turn_action": "UNDO_RESTORED",
                "turn_classification": turn_cls.model_dump(mode="json"),
                "status_message": undo_res["message"],
                "comparison_view": comp_view,
                "impact_analysis": cached.get("impact_analysis") or {},
                "conflict_report": None,
                "advisor_response": None,
                "draft_output": None,
                "docx_path": self.session.consolidated_docx_path,
                "metrics": {
                    "intent_llm_latency_ms": intent_latency_ms,
                    "draft_or_undo_latency_ms": 0.0,
                    "total_turn_latency_ms": total_ms,
                },
            }

        # ---------------------------------------------------------------------
        # DURUM 2: DOMİNO KOMUTU — "Bu düzenlemeyi beğendim, etkilenen maddeleri de düzelt"
        # Komut, "Düzenlemeyi onayla" düğmesiyle aynı işi yapar (kuyruk ikinci kez kurulmaz); uyum taslakları her zamanki gibi arka planda
        # (ön eleme + /api/adapt_cascade_article) hazırlanır.
        # ---------------------------------------------------------------------
        if turn_cls.turn_intent == SessionTurnIntentType.DOMINO_ETKILENENLERE_GEC:
            return self._domino_command_response(turn_cls, t_start, intent_latency_ms)

        # ---------------------------------------------------------------------
        # DURUM 3: YENİ MADDE AÇMA VEYA AKTİF TASLAĞI REVİZE ETME
        # ---------------------------------------------------------------------
        target_id = self._valid_target(turn_cls.target_madde_id) or active_id
        if not target_id:
            return self._target_needed_response(
                user_message=user_message,
                turn_cls=turn_cls,
                t_start=t_start,
                intent_latency_ms=intent_latency_ms,
            )
        ctx_bundle = self._ensure_article_and_context_loaded(
            target_madde_id=target_id,
            search_query=turn_cls.kullanici_talimati_ozeti or user_message,
            top_n=top_n,
        )
        context_articles = ctx_bundle["context_articles"]
        impact_data = ctx_bundle["impact_analysis"]

        # "Bu düzenlemeyi geri al ve onun yerine şunu ekle": yeni talimat v_{n-1} üzerine uygulanır.
        # Geri alma denetimden ÖNCE yapılmaz. Taban sürüm (v_{n-1}) yalnızca okunur;
        # yeni metin denetimden geçerse geri alma + yeni sürüm birlikte uygulanır. Kırmızı Duvar
        # durumunda kullanıcının son düzenlemesi (v_n) ekranda olduğu gibi kalır.
        replace_base_idx: Optional[int] = None
        active_idx = self.session.active_version_index.get(target_id, 0)
        if getattr(turn_cls, "undo_and_replace", False) and active_idx > 0:
            replace_base_idx = active_idx - 1
            stack_now = self.session.version_stacks[target_id]
            recent_history = [
                f"{v.version_label}: {v.user_instruction}"
                for v in stack_now[: replace_base_idx + 1]
                if v.version_no > 0
            ]
        reverted_before_replace = replace_base_idx is not None
        shown_ver = self.session.get_current_version(target_id)
        curr_ver = (
            self.session.version_stacks[target_id][replace_base_idx]
            if reverted_before_replace
            else shown_ver
        )
        comp_before = self.session.get_active_comparison_view()
        target_art_dict = dict(comp_before["document_bundle"]["target_article"])
        target_art_dict["mevzuat_adi"] = comp_before["document_bundle"]["mevzuat_adi"]

        # Bilgi sorusu ise taslağı değiştirmeden mevcut görünüm ve etki bilgisini döndür
        if turn_cls.turn_intent == SessionTurnIntentType.BILGI_VE_ETKI_SORUSU:
            total_ms = round((time.perf_counter() - t_start) * 1000, 2)
            return {
                "turn_action": "INFO_RESPONSE",
                "turn_classification": turn_cls.model_dump(mode="json"),
                "status_message": "Mevzuat etki ve bağlam bilgisi aşağıda sunulmuştur.",
                "comparison_view": comp_before,
                "impact_analysis": impact_data,
                "conflict_report": None,
                "advisor_response": None,
                "draft_output": None,
                "docx_path": None,
                "metrics": {"total_turn_latency_ms": total_ms},
            }

        # Kütüphanede "değiştirilemez" işaretlenmiş belgenin maddeleri düzenlenmez
        if self.session.doc_loader.is_locked(target_id):
            total_ms = round((time.perf_counter() - t_start) * 1000, 2)
            belge = target_art_dict.get("mevzuat_adi", target_id)
            bagli = [
                f"{a['mevzuat_adi']} {a['madde_no']}"
                for e in self.session.doc_loader.graph.in_edges(target_id)
                if not self.session.doc_loader.is_locked(e["kaynak_madde_id"])
                and (a := self.session.doc_loader.get_article(e["kaynak_madde_id"]))
            ]
            oneri = "Bu maddeye dayanan, değiştirilebilir bir madde üzerinde uyumlu bir düzenleme yapabilirsiniz"
            return {
                "turn_action": "RED_WALL_BLOCKED",
                "turn_classification": turn_cls.model_dump(mode="json"),
                "status_message": (
                    f"UYARI (DEĞİŞTİRİLEMEZ ÜST NORM): '{belge}' kütüphanede değiştirilemez olarak işaretli olduğu için "
                    "maddeleri düzenlenemez!"
                ),
                "comparison_view": comp_before,
                "impact_analysis": impact_data,
                "conflict_report": {
                    "is_conflict": True,
                    "conflict_level": ConflictLevel.BLOKLAYICI_KIRMIZI_DUVAR.value,
                    "ihlal_edilen_ust_norm_id": target_id,
                    "gerekce": f"'{belge}' kurumun düzenleme yetkisinin üstünde bağlayıcı bir metindir; doğrudan değiştirilemez.",
                },
                "advisor_response": {
                    "onerilen_alternatifler": [
                        oneri + (f": {', '.join(dict.fromkeys(bagli[:5]))}." if bagli else ".")
                    ]
                },
                "draft_output": None,
                "docx_path": None,
                "metrics": {"total_turn_latency_ms": total_ms},
            }

        # Hiyerarşi ve Kırmızı Duvar Denetimi (Ajan 2) + Taslak Yazımı (Ajan 4)
        # Denetim yalnızca kullanıcının talimatını değil, LLM'in ÜRETTİĞİ METNİ de denetler.
        #     Masum bir talimattan aykırı bir metin çıkarsa (halüsinasyon) metin kaydedilmez.
        # Talimat, üst normda da geçen bir süre/sayıyı değiştiriyorsa (örn. "ek sınavı üçe çıkar") önce yalnızca
        #     talimat denetlenir ve taslak hiç yazdırılmaz; diğer durumlarda taslak -> metin denetimi.
        audit_instruction = (
            f"[Seçili Referans Metin: \"{selected_quote.strip()}\"] {user_message}"
            if (selected_quote and selected_quote.strip())
            else user_message
        )
        likely_redwall_signal = self._changes_upper_norm_quantity(user_message, curr_ver.draft_text, context_articles, target_id)

        draft_out = None
        conflict_report = None
        duzeltme = None
        blocked_stage = None  # "TALIMAT" | "URETILEN_METIN"
        denetim_tabani = self.denetim_tabani(target_id, curr_ver)

        def talimati_denetle() -> Any:
            return self.conflict_auditor.audit_turn(
                user_instruction=audit_instruction,
                target_madde_id=target_id,
                target_mevzuat=turn_cls.target_mevzuat,
                current_draft_text=denetim_tabani,
                context_maddeler=context_articles,
                degisiklik_ozeti=turn_cls.kullanici_talimati_ozeti,
            )

        if likely_redwall_signal:
            pre_report = talimati_denetle()
            if pre_report.conflict_level == ConflictLevel.BLOKLAYICI_KIRMIZI_DUVAR:
                conflict_report = pre_report
                blocked_stage = "TALIMAT"

        if blocked_stage is None:
            draft_out, conflict_report, duzeltme = self.yaz_ve_denetle(
                taslak_girdisi=dict(
                    user_instruction=user_message,
                    target_madde=target_art_dict,
                    current_draft_text=curr_ver.draft_text,
                    current_version_label=curr_ver.version_label,
                    previous_edit_history=recent_history,
                    context_maddeler=context_articles,
                    impact_analysis=impact_data,
                    selected_quote=selected_quote,
                    ihlal=self.surum_ihlali(curr_ver, context_articles),
                ),
                denetle=lambda taslak: self.conflict_auditor.audit_proposed_text(
                    target_madde_id=target_id,
                    target_mevzuat=turn_cls.target_mevzuat,
                    previous_text=denetim_tabani,
                    proposed_text=taslak.onerilen_metin,
                    context_maddeler=context_articles,
                    user_instruction=audit_instruction,
                ),
                baglam=context_articles,
                # Talimat yukarıda denetlenip geçtiyse ikinci kez denetlenmez
                talep_denetimi=(lambda: pre_report) if likely_redwall_signal else talimati_denetle,
            )
            if conflict_report.conflict_level == ConflictLevel.BLOKLAYICI_KIRMIZI_DUVAR:
                blocked_stage = "URETILEN_METIN"

        # Kırmızı Duvar İhlali Varsa: Sağdaki aktif taslağı BOZMA, uyarı ve tavsiye döndür!
        if blocked_stage is not None:
            advisor_resp = self.advisor_agent.advise(
                user_text=audit_instruction,
                conflict_report=conflict_report,
                context_maddeler=context_articles,
            )
            total_ms = round((time.perf_counter() - t_start) * 1000, 2)
            if blocked_stage == "TALIMAT":
                red_msg = (
                    f"UYARI (KIRMIZI DUVAR): İstediğiniz değişiklik üst norm olan "
                    f"`{conflict_report.ihlal_edilen_ust_norm_id}` ile çeliştiği için uygulanamaz! "
                    f"Mevcut geçerli taslağınız ({shown_ver.version_label}) bozulmadan korundu."
                )
            else:
                red_msg = (
                    f"UYARI (KIRMIZI DUVAR): {self.duzeltme_notu(duzeltme)}Talimatınıza göre üretilen metin üst norm olan "
                    f"`{conflict_report.ihlal_edilen_ust_norm_id}` ile çeliştiği için kaydedilmedi. "
                    f"Mevcut geçerli taslağınız ({shown_ver.version_label}) bozulmadan korundu."
                )
            return {
                "turn_action": "RED_WALL_BLOCKED",
                "turn_classification": turn_cls.model_dump(mode="json"),
                "status_message": red_msg,
                "blocked_stage": blocked_stage,
                "self_correction": duzeltme,
                "limit": self.sinir_bilgisi(conflict_report, user_message),
                "rejected_proposed_text": draft_out.onerilen_metin if draft_out is not None else None,
                "comparison_view": comp_before,
                "impact_analysis": impact_data,
                "conflict_report": conflict_report.model_dump(mode="json"),
                "advisor_response": advisor_resp.model_dump(mode="json"),
                "draft_output": None,
                "docx_path": None,
                "metrics": {
                    "intent_llm_latency_ms": intent_latency_ms,
                    "auditor_llm_latency_ms": self.conflict_auditor.last_audit_metrics.get(
                        "llm_audit_latency_ms", 0.0
                    ),
                    "total_turn_latency_ms": total_ms,
                },
            }

        recorded_instruction = (
            f"[Seçili Alıntı: \"{selected_quote.strip()[:90]}\"] {user_message}"
            if (selected_quote and selected_quote.strip())
            else user_message
        )
        if reverted_before_replace:
            # Geri alma yalnızca yeni metin denetimden geçtikten sonra uygulanır
            self.session.active_version_index[target_id] = replace_base_idx
        new_ver = self.session.apply_edit(
            user_instruction=recorded_instruction,
            new_draft_text=draft_out.onerilen_metin,
            rationale=draft_out.degisiklik_gerekcesi,
            conflict_report=conflict_report,
        )
        comp_after = self.session.get_active_comparison_view()
        total_ms = round((time.perf_counter() - t_start) * 1000, 2)

        if reverted_before_replace:
            status_msg = (
                f"Önceki düzenleme ({shown_ver.version_label}) geri alındı ve yerine yeni talimatınız "
                f"{curr_ver.version_label} üzerine uygulandı ({new_ver.version_label})."
            )
        else:
            status_msg = (
                f"Düzenleme başarıyla uygulandı ({curr_ver.version_label} -> {new_ver.version_label})."
            )
        status_msg = self.duzeltme_notu(duzeltme) + status_msg

        return {
            "turn_action": "DRAFT_UPDATED",
            "turn_classification": turn_cls.model_dump(mode="json"),
            "status_message": status_msg,
            "self_correction": duzeltme,
            "comparison_view": comp_after,
            "impact_analysis": impact_data,
            "conflict_report": conflict_report.model_dump(mode="json"),
            "advisor_response": None,
            "draft_output": draft_out.model_dump(mode="json"),
            "docx_path": self.session.consolidated_docx_path,
            "metrics": {
                "intent_llm_latency_ms": intent_latency_ms,
                "auditor_llm_latency_ms": self.conflict_auditor.last_audit_metrics.get(
                    "llm_audit_latency_ms", 0.0
                ),
                "drafter_llm_latency_ms": self.drafter_agent.last_drafter_metrics.get(
                    "llm_latency_ms", 0.0
                ),
                "total_turn_latency_ms": total_ms,
            },
        }

    def apply_manual_edit(self, new_draft_text: str, user_note: str = "") -> Dict[str, Any]:
        """
        Sağ panel üzerinde klavyeyle doğrudan (manuel) yapılan metin düzenlemesini:
          1. Önce Ajan 2 (`ConflictAuditorAgent`) ile üst normlara
             uygunluk açısından denetler,
          2. Kırmızı Duvar ihlali varsa mevcut taslağı koruyup uyarı ve Ajan 3 alternatiflerini döndürür,
          3. Uygunsa doğrudan yeni bir versiyon (`v_{n+1}`) olarak kaydeder ve fark görünümünü günceller.
        """
        t_start = time.perf_counter()
        target_id = self.session.active_madde_id
        if not target_id:
            raise ValueError("Manuel düzenleme yapılacak açık bir madde bulunmuyor.")

        cleaned_new = (new_draft_text or "").strip()
        if not cleaned_new:
            raise ValueError("Madde metni boş bırakılamaz.")

        # Kilitli belgelerin maddeleri elle de değiştirilemez (arayüzdeki kısıtın sunucu tarafındaki karşılığı)
        if self.session.doc_loader.is_locked(target_id):
            raise ValueError("Bu maddenin belgesi kütüphanede değiştirilemez olarak işaretli.")

        curr_ver = self.session.get_current_version(target_id)
        comp_before = self.session.get_active_comparison_view()

        if cleaned_new == curr_ver.draft_text.strip():
            total_ms = round((time.perf_counter() - t_start) * 1000, 2)
            return {
                "turn_action": "MANUAL_EDIT_NO_CHANGE",
                "status_message": "Metinde herhangi bir değişiklik yapılmadı.",
                "comparison_view": comp_before,
                "impact_analysis": (self.session.get_cached_context(target_id) or {}).get("impact_analysis") or {},
                "conflict_report": None,
                "advisor_response": None,
                "draft_output": None,
                "docx_path": self.session.consolidated_docx_path,
                "metrics": {"total_turn_latency_ms": total_ms},
            }

        ctx_bundle = self._ensure_article_and_context_loaded(
            target_madde_id=target_id,
            search_query=cleaned_new[:300],
            top_n=5,
        )
        context_articles = ctx_bundle["context_articles"]
        impact_data = ctx_bundle["impact_analysis"]

        mev_code = None
        if ":" in target_id and "_m" in target_id:
            mev_code = target_id.split(":", 1)[1].rsplit("_m", 1)[0]

        manual_instruction_desc = (
            f"Kullanıcı madde metnini manuel olarak şu şekilde düzenledi:\n\"{cleaned_new}\""
        )
        conflict_report = self.conflict_auditor.audit_turn(
            user_instruction=manual_instruction_desc,
            target_madde_id=target_id,
            target_mevzuat=mev_code,
            current_draft_text=self.denetim_tabani(target_id, curr_ver),
            context_maddeler=context_articles,
            degisiklik_ozeti=user_note or "Manuel satır içi metin düzenlemesi.",
        )

        if conflict_report.conflict_level == ConflictLevel.BLOKLAYICI_KIRMIZI_DUVAR:
            advisor_resp = self.advisor_agent.advise(
                user_text=manual_instruction_desc,
                conflict_report=conflict_report,
                context_maddeler=context_articles,
            )
            total_ms = round((time.perf_counter() - t_start) * 1000, 2)
            return {
                "turn_action": "RED_WALL_BLOCKED",
                "status_message": (
                    f"UYARI (KIRMIZI DUVAR): Manuel olarak yaptığınız değişiklik üst norm olan "
                    f"`{conflict_report.ihlal_edilen_ust_norm_id}` ile çeliştiği için kaydedilmedi! "
                    f"Mevcut geçerli taslağınız ({curr_ver.version_label}) korundu."
                ),
                "blocked_stage": "ELLE_DUZENLEME",
                "limit": self.sinir_bilgisi(conflict_report, ""),
                "comparison_view": comp_before,
                "impact_analysis": impact_data,
                "conflict_report": conflict_report.model_dump(mode="json"),
                "advisor_response": advisor_resp.model_dump(mode="json"),
                "draft_output": None,
                "docx_path": self.session.consolidated_docx_path,
                "metrics": {"total_turn_latency_ms": total_ms},
            }

        note_label = f"[Manuel Düzenleme] {user_note.strip()}" if user_note.strip() else "[Manuel Düzenleme] Sağ panel üzerinden metin elle düzenlendi."
        new_ver = self.session.apply_edit(
            user_instruction=note_label,
            new_draft_text=cleaned_new,
            rationale="Kullanıcı tarafından sağ panel üzerinde manuel olarak düzenlendi ve üst norm denetiminden geçti.",
            conflict_report=conflict_report,
        )
        comp_after = self.session.get_active_comparison_view()
        total_ms = round((time.perf_counter() - t_start) * 1000, 2)
        return {
            "turn_action": "DRAFT_UPDATED",
            "status_message": (
                f"Manuel düzenlemeniz üst norm denetiminden geçti ve yeni versiyon olarak kaydedildi "
                f"({curr_ver.version_label} -> {new_ver.version_label})."
            ),
            "comparison_view": comp_after,
            "impact_analysis": impact_data,
            "conflict_report": conflict_report.model_dump(mode="json"),
            "advisor_response": None,
            "draft_output": {
                "orijinal_metin": comp_after["original_version"].draft_text,
                "onerilen_metin": cleaned_new,
                "degisiklik_gerekcesi": "Manuel satır içi düzenleme.",
                "etkilenen_alt_maddeler": [],
            },
            "docx_path": self.session.consolidated_docx_path,
            "metrics": {"total_turn_latency_ms": total_ms},
        }
