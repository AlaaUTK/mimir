"""
Madde kararları (src/agents/session/decisions.py).

Bir maddenin onaylanması ya da reddedilmesi ile değişiklik paketine geçici madde
(intibak hükmü) eklenmesi.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from src.agents.session.models import ES_MADDE, CascadeQueueItem, peer_search_enabled


class DecisionMixin:
    """`DraftSessionManager`'ın madde kararı ve geçici madde metotları."""

    def record_article_decision(
        self,
        decision: str,  # "ONAYLANDI" | "ONAYLANMADI"
    ) -> Dict[str, Any]:
        """
        Aktif madde (Ana Madde veya Etkilenen Alt Madde) için kullanıcının
        'Düzenlemeyi Onayla' veya 'Orijinal Halini Koru (Onaylama)' kararını işler
        ve birleşik Word (.docx) paketini günceller.
        """
        if not self.active_madde_id:
            raise RuntimeError("Karar verilecek aktif bir madde bulunmuyor.")

        m_id = self.active_madde_id
        if self.review_edit and self.review_edit.get("madde_id") == m_id:
            raise ValueError(
                "Bu madde için son kontrol düzeltmesi açık; 'Düzeltmeyi onayla' ya da 'Önceki hâli kalsın' seçin."
            )
        is_primary = (m_id == self.primary_madde_id) or (self.primary_madde_id is None)
        self.invalidate_full_check()
        if is_primary and self.primary_madde_id is None:
            self.primary_madde_id = m_id
        active_item = self._queue_item(m_id)
        is_peer = active_item is not None and active_item.iliski_tipi == ES_MADDE
        if is_peer and active_item.status == "ONERI":
            raise ValueError("Önce bu maddenin de değiştirilip değiştirilmeyeceğine karar verin.")

        # Ana madde için "orijinal hâlini koru" kararı yoktur: bu karar oturumu sıfırlar ve projenin içini
        # boşaltırdı. Vazgeçmek için taslak geri alınır (Önceki hâline dön) ya da proje Projeler sayfasından
        # silinir.
        if is_primary and decision == "ONAYLANMADI":
            raise ValueError(
                "Ana madde için 'orijinal hâlini koru' seçeneği yok. Değişikliği geri almak için "
                "'Önceki hâline dön'ü kullanın; projeyi tamamen bırakmak için Projeler sayfasından silebilirsiniz."
            )

        doc_info = self.doc_loader.get_article(m_id) or {}
        orig_ver = self.get_original_version(m_id)
        curr_ver = self.get_current_version(m_id)

        # Üst norm denetiminde Kırmızı Duvar'a takılmış bir metin (örn. aykırı bir bağlı madde uyum
        # taslağı) pakete onaylanarak giremez. Kullanıcı metni düzeltmeli veya orijinali korumalıdır.
        if decision == "ONAYLANDI" and curr_ver.conflict_level == "BLOKLAYICI_KIRMIZI_DUVAR":
            raise ValueError(
                f"{curr_ver.version_label} üst norm denetiminde Kırmızı Duvar'a takıldı"
                + (f" ({curr_ver.ihlal_edilen_ust_norm_id})" if curr_ver.ihlal_edilen_ust_norm_id else "")
                + "; bu metin onaylanamaz. Metni düzeltin, başka bir versiyonu seçin veya orijinal hâlini koruyun."
            )

        # Pakete yazılan metin, kullanıcının ekranda gördüğü ve onayladığı AKTİF sürümdür.
        # Kullanıcı v3'ten v1'e dönüp onaylarsa pakete v1 girer (yığının son elemanı değil).
        # Yalnızca 'ONAYLANMADI' durumunda, bilgi amaçlı olarak en son önerilen metin saklanır;
        # aktif görünüm ise v0 (Orijinal) haline geri çekilir.
        stack = self.version_stacks.get(m_id, [orig_ver])
        if decision == "ONAYLANDI":
            latest_proposed_ver = curr_ver
        else:
            latest_proposed_ver = stack[-1] if len(stack) > 1 else curr_ver

        iliski_tipi = "ANA_MADDE"
        for q_item in self.cascade_queue:
            if q_item.madde_id == m_id:
                q_item.status = decision
                q_item.otomatik_karar = False  # kullanıcının kendi kararı
                iliski_tipi = q_item.iliski_tipi
                break

        # Çok seviyeli domino: bağlı madde değiştirilerek onaylandıysa ona bağlı maddeler de kuyruğa
        # girer; orijinali korunduysa (ya da metin değişmeden onaylandıysa) zincir burada durur.
        added_children: List[CascadeQueueItem] = []
        # Eş maddelerin bağlı maddeleri, bütün eş maddelere karar verildikten sonra (finish_peer_phase) eklenir
        if not is_primary and not is_peer:
            if decision == "ONAYLANDI" and self.article_changed(m_id):
                added_children = self.extend_cascade_with_dependents(m_id)
            else:
                self.prune_undecided_descendants(m_id)

        if decision == "ONAYLANDI":
            self.approved_articles[m_id] = curr_ver
            if is_primary:
                self.primary_approved = True
                if self.peer_phase == "YOK" and peer_search_enabled():
                    # Önce eş maddeler aranır (istemci /api/peer_search çağırır); bağlı maddeler sonra
                    self.peer_phase = "ARANIYOR"
                else:
                    self.peer_phase = "BITTI"
                    self.init_cascade_queue_for_primary()
        else:
            # Alt madde onaylanmadıysa aktif versiyonu v0 (Orijinal) yap
            self.active_version_index[m_id] = 0

        self.package_decisions[m_id] = {
            "madde_id": m_id,
            "mevzuat_adi": doc_info.get("mevzuat_adi", ""),
            "madde_no": doc_info.get("madde_no", ""),
            "madde_basligi": doc_info.get("madde_basligi", ""),
            "is_primary": is_primary,
            "iliski_tipi": iliski_tipi,
            "decision": decision,
            "original_text": orig_ver.draft_text,
            "proposed_text": latest_proposed_ver.draft_text,
            "rationale": latest_proposed_ver.rationale,
            # Pakete giren metnin gerçek denetim sonucu (Bütün Mevzuat Kontrolü bunu kullanır)
            "conflict_level": latest_proposed_ver.conflict_level,
            "audit_gerekce": latest_proposed_ver.audit_gerekce,
            "ihlal_edilen_ust_norm_id": latest_proposed_ver.ihlal_edilen_ust_norm_id,
            "audited": latest_proposed_ver.audited,
        }

        # Word/PDF çıktıları ilk indirmede üretilir (her kararda baştan yazılmaz)
        self.mark_exports_dirty()

        peer_phase_finished = self.maybe_finish_peer_phase() if is_peer else False
        all_done = self.is_all_cascade_completed()
        remaining_count = sum(
            1 for q in self.cascade_queue if q.status not in ("ONAYLANDI", "ONAYLANMADI")
        )

        # Sıradaki bekleyen etkilenen alt madde varsa anında (0 ms) karşılaştırma ekranında aç
        needs_llm_adaptation_for: Optional[str] = None
        next_opened_item: Optional[CascadeQueueItem] = None
        if not all_done and self.cascade_queue:
            for idx, q_item in enumerate(self.cascade_queue):
                if q_item.status == "ONERI":
                    # Sıradaki eş madde önerisi: açılır, "değiştirelim mi?" sorusu sorulur (taslak yazılmaz)
                    self.cascade_active_pos = idx
                    next_opened_item = q_item
                    self.open_article(q_item.madde_id, neighbor_count=2)
                    break
                if q_item.status not in ("ONAYLANDI", "ONAYLANMADI"):
                    q_item.status = "DUZENLENIYOR"
                    self.cascade_active_pos = idx
                    next_opened_item = q_item
                    self.open_article(q_item.madde_id, neighbor_count=2)
                    if len(self.version_stacks.get(q_item.madde_id, [])) <= 1:
                        needs_llm_adaptation_for = q_item.madde_id
                    break

        if is_primary and self.peer_phase == "ARANIYOR":
            msg = (
                f"Ana madde ({m_id}) düzenlemesi onaylandı. Aynı değişikliğin uygulanması gerekebilecek "
                "diğer maddeler aranıyor..."
            )
        elif is_primary:
            if next_opened_item is not None:
                msg = (
                    f"Ana madde ({m_id}) düzenlemesi onaylandı ve birleşik değişiklik belgesine (.docx) kaydedildi. "
                    f"Etkilenen ilk alt madde ({next_opened_item.madde_id} — {next_opened_item.mevzuat_adi} {next_opened_item.madde_no}) "
                    f"ekrana getirildi."
                )
            else:
                msg = (
                    f"Ana madde ({m_id}) düzenlemesi onaylandı ve değişiklik belgesine (.docx) kaydedildi."
                )
        else:
            if decision == "ONAYLANDI":
                msg = (
                    f"Etkilenen alt madde ({m_id}) düzenlemesi ONAYLANDI ve birleşik Word (.docx) belgesine eklendi."
                )
            else:
                msg = (
                    f"Etkilenen alt madde ({m_id}) için değişiklik önerisi ONAYLANMADI (orijinal hali korundu) "
                    f"ve bu durum birleşik Word (.docx) belgesine işlendi."
                )
            if is_peer and peer_phase_finished:
                msg += " Eş maddelerin hepsine karar verildi; onaylanan maddelerin bağlı maddeleri listelendi."
            if added_children:
                msg += (
                    f" Bu maddeye bağlı {len(added_children)} madde daha listeye eklendi: "
                    + ", ".join(f"{c.mevzuat_adi} {c.madde_no}" for c in added_children)
                    + "."
                )
            if next_opened_item is not None:
                msg += (
                    f" Sıradaki etkilenen madde ({next_opened_item.madde_id} — {next_opened_item.madde_no}) ekrana getirildi."
                )

        return {
            "action": "ALL_COMPLETED" if all_done else ("PRIMARY_APPROVED" if is_primary else f"SUB_{decision}"),
            "is_primary": is_primary,
            "decision": decision,
            "all_completed": all_done,
            "remaining_count": remaining_count,
            "needs_llm_adaptation_for": needs_llm_adaptation_for,
            "consolidated_docx_path": self.consolidated_docx_path,
            "message": msg,
        }

    def approve_transitional_article(
        self,
        mevzuat_id: str,
        gecici_madde_no: str,
        gecici_madde_text: str,
        rationale: str = "",
    ) -> Dict[str, Any]:
        """
        Bütün Mevzuat Kontrolü ekranında önerilen (veya düzenlenen) Geçici Madde
        (İntibak Hükmü) taslağını onaylayarak birleşik Word (.docx) paketine ekler.
        """
        full_doc = self.doc_loader.get_full_document(mevzuat_id) or {}
        mev_adi = full_doc.get("mevzuat_adi", "İlgili Mevzuat")
        gm_id = f"madde:{mevzuat_id.split(':')[-1]}_intibak_gm"

        self.package_decisions[gm_id] = {
            "madde_id": gm_id,
            "mevzuat_adi": mev_adi,
            "madde_no": gecici_madde_no.strip() or "Geçici Madde",
            "madde_basligi": "İntibak ve Geçiş Hükmü",
            "is_primary": False,
            "iliski_tipi": "GECICI_MADDE_INTIBAK",
            "decision": "ONAYLANDI",
            "original_text": "(Yeni Eklenen Geçici Madde — Yürürlükteki metinde karşılığı bulunmamaktadır)",
            "proposed_text": gecici_madde_text.strip(),
            "rationale": rationale.strip()
            or "Yapılan mevzuat değişikliğinin mevcut kayıtlı öğrencilerin kazanılmış haklarını koruyarak uygulanması amacıyla eklenmiştir.",
        }
        self.mark_exports_dirty()
        docx_path = self.consolidated_docx_path
        return {
            "madde_id": gm_id,
            "consolidated_docx_path": docx_path,
            "message": f"{mev_adi} için '{gecici_madde_no}' (İntibak Hükmü) onaylandı ve birleşik Word (.docx) belgesine eklendi.",
        }
