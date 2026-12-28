"""
Etkileşimli son kontrol (src/agents/session/review.py).

Son kontrol notları (değişiklik paketine ekle), "Kalsın" denen maddeler, tek madde ve
toplu ("Tümünü düzenle") son kontrol düzeltmeleri.
"""

from __future__ import annotations

import copy
from datetime import datetime
from typing import Any, Dict, List


from src.agents.session.models import SON_KONTROL, CascadeQueueItem, DraftVersion


class ReviewMixin:
    """`DraftSessionManager`'ın etkileşimli son kontrol metotları."""

    # ------------------------------------------------------------------
    # Etkileşimli son kontrol
    # ------------------------------------------------------------------
    def add_review_note(self, note: Dict[str, Any]) -> bool:
        """
        "Değişiklik paketine ekle": son kontrol bulgusu, maddeyi değiştirmeden Word çıktısına not olarak
        düşer. Aynı anahtarlı not ikinci kez eklenmez. Dönüş: not yeni eklendiyse True.
        """
        key = str(note.get("anahtar") or "").strip()
        text = str(note.get("aciklama") or "").strip()
        if not key or not text:
            raise ValueError("Not için bulgu açıklaması gerekli.")
        if not self.package_decisions:
            raise ValueError("Not eklenecek bir değişiklik paketi yok.")
        if any(n["anahtar"] == key for n in self.review_notes):
            return False
        self.review_notes.append(
            {
                "anahtar": key,
                "kaynak": str(note.get("kaynak") or ""),
                "madde_id": str(note.get("madde_id") or ""),
                "etiket": str(note.get("etiket") or "").strip(),
                "aciklama": text,
                "tarih": datetime.now().strftime("%d.%m.%Y %H:%M"),
            }
        )
        self.mark_exports_dirty()
        return True

    def remove_review_note(self, key: str) -> bool:
        before = len(self.review_notes)
        self.review_notes = [n for n in self.review_notes if n["anahtar"] != key]
        if len(self.review_notes) != before:
            self.mark_exports_dirty()
            return True
        return False

    def keep_review_article(self, madde_id: str, etiket: str = "", gerekce: str = "") -> None:
        """Son kontrolde gösterilen madde için "Kalsın": madde değişmez, sonraki kontrollerde tekrar önerilmez."""
        if not self.doc_loader.get_article(madde_id):
            raise ValueError("Madde bulunamadı.")
        self.review_kept[madde_id] = {
            "etiket": etiket,
            "gerekce": gerekce,
            "tarih": datetime.now().strftime("%d.%m.%Y %H:%M"),
        }

    def unkeep_review_article(self, madde_id: str) -> None:
        self.review_kept.pop(madde_id, None)

    def set_review_queue(self, items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """
        "Tümünü düzenle": maddeler sıraya alınır; her biri sırayla start_review_edit ile açılır ve kullanıcı
        tek tek onaylar ya da reddeder. Değiştirilemez, bulunamayan ve "Kalsın" denen maddeler atlanır.
        Boş liste sırayı iptal eder.
        """
        if items and (self.review_edit is not None or not self.is_all_cascade_completed()):
            raise ValueError("Toplu düzenleme, açık bir düzeltme yokken ve bütün kararlar verildikten sonra başlatılabilir.")
        out: List[Dict[str, Any]] = []
        seen: set = set()
        for it in items:
            mid = str(it.get("madde_id") or "").strip()
            if not mid or mid in seen or mid in self.review_kept or self.doc_loader.is_locked(mid):
                continue
            if not self.doc_loader.get_article(mid):
                continue
            seen.add(mid)
            out.append({
                "madde_id": mid,
                "gerekce": str(it.get("gerekce") or "").strip()[:2000],
                "kaynak": str(it.get("kaynak") or "ilgili"),
                "etiket": str(it.get("etiket") or "").strip(),
            })
        self.review_queue = out
        # Sıradan çıkan maddelerin önceden yazılmış taslakları atılır
        keep = {q["madde_id"] for q in out}
        self.review_prefetch = {k: v for k, v in self.review_prefetch.items() if k in keep}
        return out

    def start_review_edit(self, madde_id: str, gerekce: str, kaynak: str = "") -> Dict[str, Any]:
        """
        "Maddeyi düzenle" / "Değiştir": proje onay aşamasına döner ve yalnızca bu madde yeniden yazılır.
        Önceki durum saklanır; kullanıcı yeni taslağı reddederse ilk değişiklik (ya da hiç değişmemişse
        yürürlükteki metin) olduğu gibi geri gelir.
        """
        if self.review_edit:
            raise ValueError("Önce açık son kontrol düzeltmesini bitirin (onaylayın ya da önceki hâli kalsın deyin).")
        if not self.is_all_cascade_completed():
            raise ValueError("Son kontrol düzeltmesi, bütün maddelere karar verildikten sonra yapılabilir.")
        if self.doc_loader.is_locked(madde_id):
            raise ValueError("Bu maddenin belgesi kütüphanede değiştirilemez olarak işaretli.")
        art = self.doc_loader.get_article(madde_id)
        if not art:
            raise ValueError("Madde bulunamadı.")
        item = self._queue_item(madde_id)
        approved = self.approved_articles.get(madde_id)
        # Toplu düzenleme sırasındaysa sıradan çıkar (açılan madde artık "sırada" değil)
        self.review_queue = [q for q in self.review_queue if q.get("madde_id") != madde_id]
        self.review_edit = {
            "madde_id": madde_id,
            "gerekce": (gerekce or "").strip(),
            "kaynak": kaynak,
            "draft_ready": False,
            "had_stack": madde_id in self.version_stacks,
            "stack": [v.model_dump(mode="json") for v in self.version_stacks.get(madde_id, [])],
            "active_index": self.active_version_index.get(madde_id),
            "package_decision": copy.deepcopy(self.package_decisions.get(madde_id)),
            "approved": approved.model_dump(mode="json") if approved else None,
            "queue_item": item.model_dump(mode="json") if item else None,
            "cascade_active_pos": self.cascade_active_pos,
            "active_madde_id": self.active_madde_id,
            "full_check_report": self.full_check_report,
            "full_check_stale": self.full_check_stale,
            "kept": copy.deepcopy(self.review_kept.get(madde_id)),
        }
        if item is None and madde_id != self.primary_madde_id:
            item = CascadeQueueItem(
                order=0,
                madde_id=madde_id,
                mevzuat_adi=str(art.get("mevzuat_adi") or ""),
                madde_no=str(art.get("madde_no") or ""),
                iliski_tipi=SON_KONTROL,
                parent_madde_id=self.primary_madde_id or "",
                status="DUZENLENIYOR",
                depth=1,
                triage="GEREKLI",  # ön elemeye girmez; düzeltme taslağı doğrudan yazılır
                triage_gerekce=self.review_edit["gerekce"],
            )
            self.cascade_queue.append(item)
            self._renumber_queue()
        elif item is not None:
            item.status = "DUZENLENIYOR"
            item.otomatik_karar = False
        self.full_check_report = None
        self.open_article(madde_id, neighbor_count=2)
        stack = self.version_stacks[madde_id]
        # Taslak, kullanıcının son onayladığı metnin üzerine yazılır (orijinali korunan maddede v0)
        if approved is not None:
            self.active_version_index[madde_id] = next(
                (i for i, v in enumerate(stack) if v.version_no == approved.version_no), len(stack) - 1
            )
        self.cascade_active_pos = self.cascade_queue.index(item) if item is not None else self.cascade_active_pos
        return self.review_edit

    def mark_review_draft_ready(self) -> None:
        if self.review_edit:
            self.review_edit["draft_ready"] = True

    def finish_review_edit(self, accept: bool, remember_keep: bool = True) -> Dict[str, Any]:
        """
        Son kontrol düzeltmesini kapatır.
          accept=True  → aktif taslak (ikinci değişiklik) pakete ONAYLANDI olarak yazılır; madde değiştiyse
                         ona bağlı, henüz incelenmemiş maddeler domino listesine eklenir.
          accept=False → madde düzeltme başlamadan önceki hâline döner (ilk değişiklik ya da orijinal metin).
        Dönüş: {madde_id, accepted, added_children}
        """
        snap = self.review_edit
        if not snap:
            raise ValueError("Açık bir son kontrol düzeltmesi yok.")
        mid = snap["madde_id"]
        added: List[CascadeQueueItem] = []
        if accept:
            if mid not in self.version_stacks:
                raise ValueError("Bu madde için henüz düzeltme taslağı yok.")
            curr = self.get_current_version(mid)
            if curr.conflict_level == "BLOKLAYICI_KIRMIZI_DUVAR":
                raise ValueError(
                    "Düzeltme taslağı üst norm denetiminde Kırmızı Duvar'a takıldı; onaylanamaz. "
                    "Metni elle düzeltin ya da önceki hâli kalsın deyin."
                )
            if not self.article_changed(mid) and not snap.get("package_decision"):
                raise ValueError("Taslak yürürlükteki metinle aynı; değişiklik yoksa 'Önceki hâli kalsın'ı seçin.")
            doc_info = self.doc_loader.get_article(mid) or {}
            prev = snap.get("package_decision") or {}
            item = self._queue_item(mid)
            is_primary = mid == self.primary_madde_id
            changed = self.article_changed(mid)
            self.package_decisions[mid] = {
                "madde_id": mid,
                "mevzuat_adi": doc_info.get("mevzuat_adi", ""),
                "madde_no": doc_info.get("madde_no", ""),
                "madde_basligi": doc_info.get("madde_basligi", ""),
                "is_primary": is_primary,
                "iliski_tipi": prev.get("iliski_tipi") or (item.iliski_tipi if item else "ANA_MADDE"),
                "decision": "ONAYLANDI" if changed else "ONAYLANMADI",
                "original_text": self.get_original_version(mid).draft_text,
                "proposed_text": curr.draft_text,
                "rationale": curr.rationale,
                "conflict_level": curr.conflict_level,
                "audit_gerekce": curr.audit_gerekce,
                "ihlal_edilen_ust_norm_id": curr.ihlal_edilen_ust_norm_id,
                "audited": curr.audited,
                "son_kontrol": True,
                "son_kontrol_gerekce": snap.get("gerekce", ""),
            }
            if changed:
                self.approved_articles[mid] = curr
            else:
                self.approved_articles.pop(mid, None)
            if item is not None:
                item.status = "ONAYLANDI" if changed else "ONAYLANMADI"
                item.otomatik_karar = False
                if changed:
                    added = self.extend_cascade_with_dependents(mid)
            self.review_kept.pop(mid, None)
            self.review_edit = None
            # Son kontrol kendiliğinden yeniden yapılmaz: kullanıcı diğer bulgulara devam edebilsin diye eski
            # rapor "güncel değil" işaretiyle kalır; "Son kontrolü yenile" ile yenilenir.
            self.full_check_report = snap.get("full_check_report")
            self.full_check_stale = self.full_check_report is not None
        else:
            if snap.get("had_stack"):
                self.version_stacks[mid] = [DraftVersion(**v) for v in snap.get("stack") or []]
                if snap.get("active_index") is not None:
                    self.active_version_index[mid] = int(snap["active_index"])
            else:
                self.version_stacks.pop(mid, None)
                self.active_version_index.pop(mid, None)
            if snap.get("package_decision") is not None:
                self.package_decisions[mid] = snap["package_decision"]
            else:
                self.package_decisions.pop(mid, None)
            if snap.get("approved") is not None:
                self.approved_articles[mid] = DraftVersion(**snap["approved"])
            else:
                self.approved_articles.pop(mid, None)
            old_item = snap.get("queue_item")
            if old_item is not None:
                restored = CascadeQueueItem(**old_item)
                self.cascade_queue = [restored if q.madde_id == mid else q for q in self.cascade_queue]
            else:
                self.cascade_queue = [q for q in self.cascade_queue if q.madde_id != mid]
            self._renumber_queue()
            self.cascade_active_pos = int(snap.get("cascade_active_pos", -1))
            prev_active = snap.get("active_madde_id")
            if prev_active and prev_active in self.version_stacks:
                self.active_madde_id = prev_active
            self.review_edit = None
            # Metinler değişmediği için önceki son kontrol raporu geçerlidir
            self.full_check_report = snap.get("full_check_report")
            self.full_check_stale = bool(snap.get("full_check_stale")) and self.full_check_report is not None
            if remember_keep:
                art = self.doc_loader.get_article(mid) or {}
                self.review_kept[mid] = snap.get("kept") or {
                    "etiket": f"{art.get('mevzuat_adi', '')} {art.get('madde_no', '')}".strip(),
                    "gerekce": "Son kontrolde hazırlanan düzeltme taslağı reddedildi; önceki hâli korundu.",
                    "tarih": datetime.now().strftime("%d.%m.%Y %H:%M"),
                }
        self.mark_exports_dirty()
        return {"madde_id": mid, "accepted": accept, "added_children": added}
