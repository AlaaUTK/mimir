"""
Madde düzenleme (src/agents/session/editing.py).

Belge ve madde seçimi, madde başına sürüm yığını, elle/LLM düzenlemesi, geri alma,
karşılaştırma görünümü ve arama bağlamı önbelleği.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from src.utils.diff_engine import generate_split_diff_html, get_diff_statistics

from src.agents.session.models import DraftVersion


class EditingMixin:
    """`DraftSessionManager`'ın belge seçimi, sürüm yığını ve geri alma metotları."""

    def select_document(self, mevzuat_id: Optional[str]) -> Optional[Dict[str, Any]]:
        """
        Sol menüden bir mevzuat belgesi seçildiğinde çağrılır:
        - `selected_mevzuat_id` güncellenir,
        - Henüz bir madde karşılaştırması başlatılmadığı için `active_madde_id` temizlenir
          ve tam ortalı tekli PDF belge önizlemesi döndürülür.
        """
        if not mevzuat_id or not mevzuat_id.strip():
            self.selected_mevzuat_id = None
            self.preselected_madde_id = None
            self.active_madde_id = None
            return None
        clean_id = mevzuat_id.strip()
        full_doc = self.doc_loader.get_full_document(clean_id)
        if not full_doc:
            raise ValueError(f"Mevzuat belgesi bulunamadı: {clean_id}")
        self.selected_mevzuat_id = clean_id
        self.preselected_madde_id = None
        self.active_madde_id = None
        return full_doc

    def preselect_article(self, madde_id: str) -> Optional[Dict[str, Any]]:
        """
        Tam ortalı tekli belge görünümünde kullanıcı bir maddeye tıkladığında
        karşılaştırma ekranına geçmeden sadece ilgili maddeyi seçili (`preselected_madde_id`)
        olarak işaretler. Zaten seçili olan maddeye tekrar tıklanırsa madde seçimini
        kaldırır (`preselected_madde_id = None`) ve belge genelinde seçim moduna döner.
        """
        clean_id = madde_id.strip()
        if self.preselected_madde_id == clean_id:
            self.preselected_madde_id = None
            return None
        art = self.doc_loader.get_article(clean_id)
        if not art:
            raise ValueError(f"Madde bulunamadı: {clean_id}")
        self.preselected_madde_id = clean_id
        self.selected_mevzuat_id = str(art.get("mevzuat_id") or self.selected_mevzuat_id or "") or None
        self.active_madde_id = None
        return art

    def open_article(self, madde_id: str, neighbor_count: int = 2) -> Dict[str, Any]:
        """
        Hedef maddeyi aktif çalışma alanına yükler; eğer daha önce açılmamışsa
        orijinal metni `v0 (Orijinal)` olarak versiyon yığınına kaydeder.
        """
        doc_bundle = self.doc_loader.get_article_with_neighbors(
            madde_id=madde_id, neighbor_count=neighbor_count
        )
        if not doc_bundle:
            raise ValueError(f"Madde bulunamadı: {madde_id}")

        self.active_madde_id = madde_id
        self.preselected_madde_id = None
        self.selected_mevzuat_id = str(doc_bundle.get("mevzuat_id") or self.selected_mevzuat_id or "") or None
        # Bir maddeye yalnızca göz atmak onu "ana madde" yapmaz; ana madde ilk gerçek
        # düzenlemede belirlenir (bkz. apply_edit_for_article).

        target_article = doc_bundle["target_article"]
        original_text = str(target_article.get("tam_metin") or "")

        if madde_id not in self.version_stacks:
            v0 = DraftVersion(
                version_no=0,
                version_label="v0 (Orijinal)",
                madde_id=madde_id,
                user_instruction="Yürürlükteki orijinal mevzuat metni yüklendi.",
                draft_text=original_text,
                rationale="Orijinal yürürlükteki metin.",
                conflict_level="YOK",
                diff_stats_from_original=get_diff_statistics(original_text, original_text),
            )
            self.version_stacks[madde_id] = [v0]
            self.active_version_index[madde_id] = 0

        return self.get_active_comparison_view(neighbor_count=neighbor_count)

    def ensure_article_stack_initialized(self, madde_id: str) -> None:
        """Aktif maddeyi değiştirmeden bir maddenin v0 (orijinal) versiyon yığınını hazırlar."""
        if madde_id in self.version_stacks:
            return
        doc_info = self.doc_loader.get_article(madde_id)
        if not doc_info:
            return
        original_text = str(doc_info.get("tam_metin") or "")
        v0 = DraftVersion(
            version_no=0,
            version_label="v0 (Orijinal)",
            madde_id=madde_id,
            user_instruction="Yürürlükteki orijinal mevzuat metni yüklendi.",
            draft_text=original_text,
            rationale="Orijinal yürürlükteki metin.",
            conflict_level="YOK",
            diff_stats_from_original=get_diff_statistics(original_text, original_text),
        )
        self.version_stacks[madde_id] = [v0]
        self.active_version_index[madde_id] = 0

    def apply_edit_for_article(
        self,
        madde_id: str,
        user_instruction: str,
        new_draft_text: str,
        rationale: str = "",
        conflict_level: str = "YOK",
        conflict_report: Optional[Any] = None,
    ) -> DraftVersion:
        """
        Belirtilen `madde_id` için (aktif ekrandaki maddeyi değiştirmeden arka planda da)
        yeni düzenlemeyi versiyon yığınına (`v1, v2, ...`) ekler.
        """
        self.ensure_article_stack_initialized(madde_id)
        self._claim_primary_on_edit(madde_id)
        self.invalidate_full_check()
        stack = self.version_stacks[madde_id]
        curr_idx = self.active_version_index.get(madde_id, len(stack) - 1)

        if curr_idx < len(stack) - 1:
            stack = stack[: curr_idx + 1]
            self.version_stacks[madde_id] = stack

        original_text = stack[0].draft_text
        next_ver_no = len(stack)
        new_version = DraftVersion(
            version_no=next_ver_no,
            version_label=f"v{next_ver_no}",
            madde_id=madde_id,
            user_instruction=user_instruction,
            draft_text=new_draft_text,
            rationale=rationale,
            conflict_level=(
                conflict_report.conflict_level.value if conflict_report is not None else conflict_level
            ),
            audit_gerekce=str(getattr(conflict_report, "gerekce", "") or ""),
            ihlal_edilen_ust_norm_id=getattr(conflict_report, "ihlal_edilen_ust_norm_id", None),
            audited=conflict_report is not None,
            diff_stats_from_original=get_diff_statistics(original_text, new_draft_text),
        )
        stack.append(new_version)
        self.active_version_index[madde_id] = len(stack) - 1
        if madde_id in self.package_decisions:
            self.package_decisions.pop(madde_id, None)
            for q_item in self.cascade_queue:
                if q_item.madde_id == madde_id:
                    q_item.status = "DUZENLENIYOR"
                    break
        return new_version

    def _claim_primary_on_edit(self, madde_id: str) -> None:
        """
        Ana madde, üzerinde ilk düzenleme yapılan maddedir. Ana madde henüz onaylanmadıysa ve
        üzerinde etkin bir değişiklik kalmadıysa (hiç düzenlenmedi ya da v0'a geri dönüldü), başka bir
        maddede yapılan düzenleme o maddeyi ana madde yapar. Domino kuyruğu başladıktan sonra değişmez.
        """
        if self.primary_approved or self.cascade_queue:
            return
        current = self.primary_madde_id
        if current is None or (
            current != madde_id and self.active_version_index.get(current, 0) == 0
        ):
            self.primary_madde_id = madde_id

    def apply_edit(
        self,
        user_instruction: str,
        new_draft_text: str,
        rationale: str = "",
        conflict_level: str = "YOK",
        conflict_report: Optional[Any] = None,
    ) -> DraftVersion:
        """
        Aktif madde üzerinde yapılan yeni düzenlemeyi versiyon yığınına (`v1, v2, ...`) ekler.
        """
        if not self.active_madde_id:
            raise RuntimeError("Aktif bir madde seçilmeden düzenleme uygulanamaz.")
        return self.apply_edit_for_article(
            madde_id=self.active_madde_id,
            user_instruction=user_instruction,
            new_draft_text=new_draft_text,
            rationale=rationale,
            conflict_level=conflict_level,
            conflict_report=conflict_report,
        )

    def undo(self, steps: int = 1) -> Dict[str, Any]:
        """
        Kullanıcı 'Beğenmedim, bir önceki haline getir' veya '2 düzenleme öncesine git'
        dediğinde aktif versiyonu `steps` adım (`v_{n-steps}`) geri alır.
        """
        if not self.active_madde_id:
            return {"success": False, "message": "Henüz üzerinde çalışılan aktif bir madde yok."}

        m_id = self.active_madde_id
        curr_idx = self.active_version_index.get(m_id, 0)
        if curr_idx <= 0:
            return {
                "success": False,
                "message": "Zaten orijinal metindesiniz (v0), daha geriye gidilemez.",
                "active_version": self.get_current_version(),
            }

        self.invalidate_full_check()
        step_count = max(1, int(steps))
        target_idx = max(0, curr_idx - step_count)
        actual_jumped = curr_idx - target_idx
        self.active_version_index[m_id] = target_idx
        restored = self.get_current_version()

        if actual_jumped > 1:
            msg = f"{actual_jumped} düzenleme adımı geriye gidilerek '{restored.version_label}' versiyonuna dönüldü."
        else:
            msg = f"Bir önceki versiyona ({restored.version_label}) geri dönüldü."

        return {
            "success": True,
            "message": msg,
            "active_version": restored,
            "steps_reverted": actual_jumped,
        }

    def get_current_version(self, madde_id: Optional[str] = None) -> DraftVersion:
        m_id = madde_id or self.active_madde_id
        if not m_id or m_id not in self.version_stacks:
            raise ValueError("İstenen madde için versiyon geçmişi bulunamadı.")
        idx = self.active_version_index[m_id]
        return self.version_stacks[m_id][idx]

    def get_original_version(self, madde_id: Optional[str] = None) -> DraftVersion:
        m_id = madde_id or self.active_madde_id
        if not m_id or m_id not in self.version_stacks:
            raise ValueError("İstenen madde için orijinal versiyon bulunamadı.")
        return self.version_stacks[m_id][0]

    def get_active_comparison_view(self, neighbor_count: int = 2) -> Dict[str, Any]:
        """
        Yan yana (VS Code Split-Diff) PDF önizleme ekranının ihtiyaç duyduğu tüm paketi döndürür:
          - Belge üst bilgisi + Üst/Alt yarı şeffaf komşu maddeler
          - Sol pencere: Orijinal metin (`v0`) + şeffaf kırmızı farklar
          - Sağ pencere: Aktif versiyon (`v_n`) + şeffaf yeşil farklar
          - Versiyon geçmişi özeti
        """
        if not self.active_madde_id:
            raise RuntimeError("Aktif bir madde seçilmedi.")

        m_id = self.active_madde_id
        doc_bundle = self.doc_loader.get_article_with_neighbors(
            madde_id=m_id, neighbor_count=neighbor_count
        )
        orig_ver = self.get_original_version(m_id)
        curr_ver = self.get_current_version(m_id)

        split_diff = generate_split_diff_html(
            old_text=orig_ver.draft_text,
            new_text=curr_ver.draft_text,
        )

        return {
            "document_bundle": doc_bundle,
            "madde_id": m_id,
            "original_version": orig_ver,
            "current_version": curr_ver,
            "total_versions": len(self.version_stacks[m_id]),
            "version_history": [
                {
                    "version_no": v.version_no,
                    "version_label": v.version_label,
                    "instruction": v.user_instruction,
                    "timestamp": v.timestamp,
                    "is_active": (v.version_no == curr_ver.version_no),
                }
                for v in self.version_stacks[m_id]
            ],
            "split_diff": split_diff,
        }

    def cache_retrieval_context(
        self,
        madde_id: str,
        context_articles: List[Dict[str, Any]],
        impact_analysis: Dict[str, Any],
    ) -> None:
        """İlk sorguda kurulan bağlam ve domino etki verisini önbelleğe alır."""
        self.cached_contexts[madde_id] = {
            "context_articles": context_articles,
            "impact_analysis": impact_analysis,
        }

    def get_cached_context(self, madde_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
        m_id = madde_id or self.active_madde_id
        if not m_id:
            return None
        return self.cached_contexts.get(m_id)
