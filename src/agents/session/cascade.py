"""
Eş madde ve bağlı madde (domino) kuyruğu (src/agents/session/cascade.py).

Ana madde onaylandıktan sonra kurulan kuyruk: eş madde önerileri, çok seviyeli bağlı
maddeler, hızlı ön eleme sonuçları ve otomatik korunan maddeler.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional


from src.agents.session.models import (
    DECIDED_STATUSES,
    ES_MADDE,
    PEER_ACTIVE_PHASES,
    SON_KONTROL,
    CascadeQueueItem,
    max_cascade_depth,
)


class CascadeMixin:
    """`DraftSessionManager`'ın eş madde ve domino kuyruğu metotları."""

    def init_cascade_queue_for_primary(self) -> List[CascadeQueueItem]:
        """
        Ana madde onaylandığında, bu maddeden etkilenen 1. derece alt maddeleri
        sol panelde seçilebilir liste (`cascade_queue`) olarak hazırlar.
        """
        parent_id = self.primary_madde_id or self.active_madde_id
        if not parent_id:
            return []

        cached = self.get_cached_context(parent_id) or {}
        impact = cached.get("impact_analysis") or {}
        affected_dependents = impact.get("direct_dependents") or []

        # Yeniden kurulumda var olan kayıtlar (karar, ön eleme sonucu, alt seviyeler) korunur
        existing = {item.madde_id: item for item in self.cascade_queue}
        first_level: List[CascadeQueueItem] = []
        for dep in affected_dependents:
            dep_id = str(dep.get("madde_id") or "")
            if not dep_id or dep_id == parent_id or any(i.madde_id == dep_id for i in first_level):
                continue
            if self.doc_loader.is_locked(dep_id):
                continue  # kilitli belgenin maddeleri değiştirilemez; uyum kuyruğuna girmez
            first_level.append(
                existing.get(dep_id)
                or CascadeQueueItem(
                    order=0,
                    madde_id=dep_id,
                    mevzuat_adi=str(dep.get("mevzuat_adi") or ""),
                    madde_no=str(dep.get("madde_no") or ""),
                    iliski_tipi=str(dep.get("iliski_tipi") or "DAYANAK_ALIR"),
                    parent_madde_id=parent_id,
                )
            )
        peers = [i for i in self.cascade_queue if i.iliski_tipi == ES_MADDE]
        peer_ids = {i.madde_id for i in peers}
        first_level = [i for i in first_level if i.madde_id not in peer_ids]
        first_ids = {i.madde_id for i in first_level} | peer_ids
        # Eş maddelere ve onların bağlı maddelerine ait kayıtlar korunur
        deeper = [
            i for i in self.cascade_queue
            if i.madde_id not in first_ids and (i.depth > 1 or i.parent_madde_id in peer_ids)
        ]
        # Son kontrolde eklenen maddeler (ve onların bağlı maddeleri) yeniden kurulumda kaybolmaz
        review_items = [i for i in self.cascade_queue if i.iliski_tipi == SON_KONTROL and i.madde_id not in first_ids]
        self.cascade_queue = peers + first_level + review_items
        # Alt seviyeler, ebeveynlerinin hemen arkasına (ağaç sırasıyla) yeniden yerleştirilir
        for item in deeper:
            if any(q.madde_id == item.parent_madde_id for q in self.cascade_queue):
                self._insert_under_parent(item)
        self._renumber_queue()
        return self.cascade_queue

    # ---- Eş maddeler (atıfı olmayan ama aynı değişikliği alması gereken maddeler) ----

    def peer_items(self) -> List[CascadeQueueItem]:
        return [q for q in self.cascade_queue if q.iliski_tipi == ES_MADDE]

    def add_peer_suggestions(self, suggestions: List[Dict[str, Any]]) -> List[CascadeQueueItem]:
        """
        Eş madde önerilerini kuyruğun başına "ONERI" durumunda ekler (taslak yazılmaz; kullanıcı
        "evet" derse yazılır). Öneri yoksa aşama hemen biter ve bağlı maddeler kuyruğu kurulur.
        """
        if self.peer_phase != "ARANIYOR":
            return []
        existing = {q.madde_id for q in self.cascade_queue}
        added: List[CascadeQueueItem] = []
        for sug in suggestions:
            mid = str(sug.get("madde_id") or "")
            if not mid or mid in existing or mid == self.primary_madde_id or self.doc_loader.is_locked(mid):
                continue
            art = self.doc_loader.get_article(mid) or {}
            item = CascadeQueueItem(
                order=0,
                madde_id=mid,
                mevzuat_adi=str(art.get("mevzuat_adi") or sug.get("mevzuat_adi") or ""),
                madde_no=str(art.get("madde_no") or sug.get("madde_no") or ""),
                iliski_tipi=ES_MADDE,
                parent_madde_id=self.primary_madde_id or "",
                status="ONERI",
                depth=0,
                triage="GEREKLI",  # ön elemeye girmez; kararı kullanıcı verir
                triage_gerekce=str(sug.get("gerekce") or ""),
            )
            existing.add(mid)
            added.append(item)
        others = [q for q in self.cascade_queue if q.iliski_tipi != ES_MADDE]
        self.cascade_queue = self.peer_items() + added + others
        self._renumber_queue()
        if added:
            self.peer_phase = "SORULUYOR"
            first = added[0]
            self.cascade_active_pos = self.cascade_queue.index(first)
            self.open_article(first.madde_id, neighbor_count=2)
        else:
            self.finish_peer_phase()
        return added

    def decide_peer(self, madde_id: str, accept: bool) -> Dict[str, Any]:
        """
        Eş madde önerisine kullanıcının cevabı: evet → madde açılır, taslağı yazılacak;
        hayır → madde değişmeden kalır ve sıradaki karar bekleyen madde açılır.
        Dönüş: {item, needs_adaptation_for, phase_finished}
        """
        item = self._queue_item(madde_id)
        if item is None or item.iliski_tipi != ES_MADDE:
            raise ValueError("Bu madde eş madde önerileri arasında yok.")
        if item.status != "ONERI":
            raise ValueError("Bu öneri için zaten karar verildi.")
        self.invalidate_full_check()
        if accept:
            item.status = "DUZENLENIYOR"
            self.cascade_active_pos = self.cascade_queue.index(item)
            self.open_article(madde_id, neighbor_count=2)
            has_draft = len(self.version_stacks.get(madde_id, [])) > 1
            return {"item": item, "needs_adaptation_for": None if has_draft else madde_id, "phase_finished": False}

        self._record_peer_decline(item)
        self.mark_exports_dirty()
        finished = self.maybe_finish_peer_phase()
        needs: Optional[str] = None
        nxt = next((q for q in self.cascade_queue if q.status not in DECIDED_STATUSES), None)
        if nxt is not None:
            if nxt.status != "ONERI":
                nxt.status = "DUZENLENIYOR"
                if len(self.version_stacks.get(nxt.madde_id, [])) <= 1:
                    needs = nxt.madde_id
            self.cascade_active_pos = self.cascade_queue.index(nxt)
            self.open_article(nxt.madde_id, neighbor_count=2)
        return {"item": item, "needs_adaptation_for": needs, "phase_finished": finished}

    def _record_peer_decline(self, item: CascadeQueueItem) -> None:
        doc_info = self.doc_loader.get_article(item.madde_id) or {}
        original = str(doc_info.get("tam_metin") or "")
        if item.madde_id in self.version_stacks:
            original = self.get_original_version(item.madde_id).draft_text
        item.status = "ONAYLANMADI"
        item.otomatik_karar = False
        self.package_decisions[item.madde_id] = {
            "madde_id": item.madde_id,
            "mevzuat_adi": doc_info.get("mevzuat_adi", item.mevzuat_adi),
            "madde_no": doc_info.get("madde_no", item.madde_no),
            "madde_basligi": doc_info.get("madde_basligi", ""),
            "is_primary": False,
            "iliski_tipi": ES_MADDE,
            "decision": "ONAYLANMADI",
            "original_text": original,
            "proposed_text": original,
            "rationale": "Eş madde önerildi; kullanıcı bu maddenin değiştirilmesini istemedi.",
            "conflict_level": "YOK",
            "audit_gerekce": "",
            "ihlal_edilen_ust_norm_id": None,
            "audited": False,
        }

    def maybe_finish_peer_phase(self) -> bool:
        """Bütün eş maddeler karara bağlandıysa aşamayı bitirir (bağlı maddeler kuyruğu kurulur)."""
        if self.peer_phase != "SORULUYOR":
            return False
        if any(q.status not in DECIDED_STATUSES for q in self.peer_items()):
            return False
        self.finish_peer_phase()
        return True

    def finish_peer_phase(self) -> List[CascadeQueueItem]:
        """
        Eş madde aşamasını kapatır ve onaylanan bütün maddelerin (ana madde + değiştirilerek onaylanan
        eş maddeler) bağlı maddelerini tek kuyrukta toplar.
        """
        self.peer_phase = "BITTI"
        self.init_cascade_queue_for_primary()
        added: List[CascadeQueueItem] = []
        for peer in self.peer_items():
            if peer.status == "ONAYLANDI" and self.article_changed(peer.madde_id):
                added.extend(self.extend_cascade_with_dependents(peer.madde_id))
        return self.cascade_queue

    # ---- Çok seviyeli domino yardımcıları ----

    def _renumber_queue(self) -> None:
        for idx, item in enumerate(self.cascade_queue, start=1):
            item.order = idx

    def _queue_item(self, madde_id: str) -> Optional[CascadeQueueItem]:
        return next((q for q in self.cascade_queue if q.madde_id == madde_id), None)

    def _descendant_ids(self, madde_id: str) -> List[str]:
        """Kuyrukta, verilen maddenin altındaki (çocuk, torun...) tüm kayıtların kimlikleri."""
        found: List[str] = []
        frontier = [madde_id]
        while frontier:
            pid = frontier.pop()
            for q in self.cascade_queue:
                if q.parent_madde_id == pid and q.madde_id not in found and q.madde_id != madde_id:
                    found.append(q.madde_id)
                    frontier.append(q.madde_id)
        return found

    def _insert_under_parent(self, item: CascadeQueueItem) -> None:
        """Kaydı, ebeveyninin ve ebeveyninin mevcut alt kayıtlarının hemen arkasına ekler."""
        parent_pos = next(
            (i for i, q in enumerate(self.cascade_queue) if q.madde_id == item.parent_madde_id), None
        )
        if parent_pos is None:
            self.cascade_queue.append(item)
            return
        subtree = set(self._descendant_ids(item.parent_madde_id))
        pos = parent_pos + 1
        while pos < len(self.cascade_queue) and self.cascade_queue[pos].madde_id in subtree:
            pos += 1
        self.cascade_queue.insert(pos, item)

    def extend_cascade_with_dependents(self, madde_id: str) -> List[CascadeQueueItem]:
        """
        Bağlı bir madde DEĞİŞTİRİLEREK onaylandığında, ona bağlı maddeler de (bir alt seviye
        olarak) kuyruğa eklenir. Ziyaret edilmiş maddeler (ana madde, kuyrukta zaten olanlar)
        tekrar eklenmez; değiştirilemez maddeler ve derinlik sınırını aşan seviyeler atlanır.
        """
        parent = self._queue_item(madde_id)
        if parent is None or parent.depth >= max_cascade_depth():
            return []
        visited = {q.madde_id for q in self.cascade_queue}
        if self.primary_madde_id:
            visited.add(self.primary_madde_id)
        added: List[CascadeQueueItem] = []
        for dep in self.doc_loader.graph.dependents.get(madde_id, []):
            dep_id = dep["madde_id"]
            if dep_id in visited or self.doc_loader.is_locked(dep_id):
                continue
            art = self.doc_loader.get_article(dep_id)
            if not art:
                continue
            visited.add(dep_id)
            item = CascadeQueueItem(
                order=0,
                madde_id=dep_id,
                mevzuat_adi=str(art.get("mevzuat_adi") or ""),
                madde_no=str(art.get("madde_no") or ""),
                iliski_tipi=dep["iliski_tipi"],
                parent_madde_id=madde_id,
                depth=parent.depth + 1,
            )
            self._insert_under_parent(item)
            added.append(item)
        self._renumber_queue()
        return added

    def prune_undecided_descendants(self, madde_id: str) -> List[str]:
        """
        Bir bağlı maddenin orijinal metni korunursa onun üzerinden gelen zincir kopar: altındaki
        henüz karar verilmemiş kayıtlar kuyruktan çıkarılır. Karar verilmiş kayıtlar (kullanıcının
        bilinçli kararı) korunur.
        """
        removed: List[str] = []
        for d_id in self._descendant_ids(madde_id):
            item = self._queue_item(d_id)
            if item is not None and item.status not in DECIDED_STATUSES and d_id not in self.package_decisions:
                removed.append(d_id)
        if removed:
            active_id = (
                self.cascade_queue[self.cascade_active_pos].madde_id
                if 0 <= self.cascade_active_pos < len(self.cascade_queue)
                else None
            )
            self.cascade_queue = [q for q in self.cascade_queue if q.madde_id not in removed]
            self._renumber_queue()
            self.cascade_active_pos = next(
                (i for i, q in enumerate(self.cascade_queue) if q.madde_id == active_id), -1
            )
        return removed

    def article_changed(self, madde_id: str) -> bool:
        """Maddenin aktif sürümü yürürlükteki metinden farklı mı?"""
        if madde_id not in self.version_stacks:
            return False
        return (
            self.get_current_version(madde_id).draft_text.strip()
            != self.get_original_version(madde_id).draft_text.strip()
        )

    def chain_to_primary(self, madde_id: str) -> List[str]:
        """Bağlı maddeden ana maddeye kadar olan ebeveyn zinciri: [ebeveyn, ebeveynin ebeveyni, ..., ana madde]."""
        chain: List[str] = []
        current = self._queue_item(madde_id)
        while current is not None and current.parent_madde_id not in chain:
            chain.append(current.parent_madde_id)
            current = self._queue_item(current.parent_madde_id)
        return chain

    def apply_triage_results(self, results: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
        """
        Hızlı ön elemenin sonuçlarını kuyruğa işler. "Değişiklik gerekmiyor" denen ve henüz
        taslağı/kararı olmayan maddelerin orijinal metni otomatik korunur (kullanıcı isterse
        "Yine de uyum taslağı hazırla" ile geri açabilir). Aktif ekrandaki madde otomatik
        karara bağlandıysa sıradaki karar bekleyen madde açılır.
        """
        auto_kept: List[str] = []
        needed: List[str] = []
        for madde_id, res in results.items():
            item = self._queue_item(madde_id)
            if item is None or item.status in DECIDED_STATUSES or item.triage is not None:
                continue
            karar = "GEREKLI" if res.get("gerekli", True) else "GEREKSIZ"
            item.triage = karar
            item.triage_gerekce = str(res.get("gerekce") or "").strip()
            has_draft = len(self.version_stacks.get(madde_id, [])) > 1
            if karar == "GEREKSIZ" and not has_draft and madde_id not in self.package_decisions:
                self._record_auto_keep(item)
                auto_kept.append(madde_id)
            else:
                needed.append(madde_id)

        if auto_kept:
            self.invalidate_full_check()
            for madde_id in auto_kept:
                self.prune_undecided_descendants(madde_id)
            self.mark_exports_dirty()
            # Kullanıcı az önce otomatik korunan maddeye bakıyorsa sıradaki maddeye geçilir
            if self.active_madde_id in auto_kept:
                nxt = next((q for q in self.cascade_queue if q.status not in DECIDED_STATUSES), None)
                if nxt is not None:
                    nxt.status = "DUZENLENIYOR"
                    self.cascade_active_pos = self.cascade_queue.index(nxt)
                    self.open_article(nxt.madde_id, neighbor_count=2)
        return {"auto_kept": auto_kept, "needed": needed}

    def _record_auto_keep(self, item: CascadeQueueItem) -> None:
        doc_info = self.doc_loader.get_article(item.madde_id) or {}
        original = str(doc_info.get("tam_metin") or "")
        if item.madde_id in self.version_stacks:
            original = self.get_original_version(item.madde_id).draft_text
        item.status = "ONAYLANMADI"
        item.otomatik_karar = True
        self.package_decisions[item.madde_id] = {
            "madde_id": item.madde_id,
            "mevzuat_adi": doc_info.get("mevzuat_adi", item.mevzuat_adi),
            "madde_no": doc_info.get("madde_no", item.madde_no),
            "madde_basligi": doc_info.get("madde_basligi", ""),
            "is_primary": False,
            "iliski_tipi": item.iliski_tipi,
            "decision": "ONAYLANMADI",
            "otomatik": True,
            "original_text": original,
            "proposed_text": original,
            "rationale": item.triage_gerekce or "Ön değerlendirmeye göre bu maddede değişiklik gerekmiyor.",
            "conflict_level": "YOK",
            "audit_gerekce": "",
            "ihlal_edilen_ust_norm_id": None,
            "audited": False,
        }

    def reopen_auto_kept(self, madde_id: str) -> Optional[CascadeQueueItem]:
        """"Yine de uyum taslağı hazırla": otomatik korunan maddenin kararı kaldırılır, madde açılır."""
        item = self._queue_item(madde_id)
        if item is None:
            return None
        self.package_decisions.pop(madde_id, None)
        item.status = "DUZENLENIYOR"
        item.otomatik_karar = False
        item.triage = "GEREKLI"
        item.triage_gerekce = "Kullanıcı uyum taslağı istedi."
        self.invalidate_full_check()
        self.cascade_active_pos = self.cascade_queue.index(item)
        self.open_article(madde_id, neighbor_count=2)
        self.mark_exports_dirty()
        return item

    def is_all_cascade_completed(self) -> bool:
        if not self.primary_approved:
            return False
        if self.peer_phase in PEER_ACTIVE_PHASES:
            return False
        if self.review_edit:
            return False  # son kontrol düzeltmesi açık: proje onay aşamasına dönmüştür
        if not self.cascade_queue:
            return True
        return all(
            item.status in ("ONAYLANDI", "ONAYLANMADI") for item in self.cascade_queue
        )
