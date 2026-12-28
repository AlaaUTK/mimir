"""
Oturum durumu (src/agents/session_state.py).

Bir projenin bütün çalışma durumunu tutar: madde başına sürüm yığını ve geri alma, ana madde ve
kararlar (değişiklik paketi), eş madde ve bağlı madde (domino) kuyruğu, son kontrol notları ve
Word/PDF çıktılarının durumu. Proje dosyasına kayıt ve yükleme de buradadır.

`DraftSessionManager` konu başına ayrılmış parçalardan (`src/agents/session/`) oluşur:
  editing    belge/madde seçimi, sürüm yığını, geri alma
  cascade    eş madde ve domino kuyruğu
  review     etkileşimli son kontrol
  decisions  madde kararları ve geçici madde
  exports    Word/PDF çıktıları
Bu dosyada kurucu, sıfırlama ve proje dosyasına kayıt/yükleme kalır. Modeller ve sabitler
eski yoldan da içe aktarılabilir (`from src.agents.session_state import ES_MADDE`).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional

from src.ingestion.document_context_loader import DocumentContextLoader
from src.utils.export_paths import new_export_tag, tagged_name

from src.agents.session.models import (
    DECIDED_STATUSES,
    ES_MADDE,
    MAX_CASCADE_DEPTH,
    PEER_ACTIVE_PHASES,
    SON_KONTROL,
    CascadeQueueItem,
    DraftVersion,
    max_cascade_depth,
    peer_search_enabled,
)
from src.agents.session.cascade import CascadeMixin
from src.agents.session.decisions import DecisionMixin
from src.agents.session.editing import EditingMixin
from src.library.runtime import varsayilan_kutuphane
from src.agents.session.exports import DEFAULT_EXPORTS_DIR, ExportMixin
from src.agents.session.review import ReviewMixin

__all__ = [
    "DEFAULT_EXPORTS_DIR",
    "DECIDED_STATUSES",
    "ES_MADDE",
    "MAX_CASCADE_DEPTH",
    "PEER_ACTIVE_PHASES",
    "SON_KONTROL",
    "CascadeQueueItem",
    "DraftSessionManager",
    "DraftVersion",
    "max_cascade_depth",
    "peer_search_enabled",
]


class DraftSessionManager(EditingMixin, CascadeMixin, ReviewMixin, DecisionMixin, ExportMixin):
    """
    Çok turlu (multi-turn) mevzuat düzenleme oturumunun tüm hafızasını yönetir:
      1. Aktif madde ve komşu maddeleri (`DocumentContextLoader`)
      2. Madde bazlı versiyon yığını (`v0 -> v1 -> v2...`) ve anlık Geri Al (`undo()`)
      3. Atıf grafı + arama bağlam önbelleği (`cached_contexts`)
      4. Etkilenen maddeler için Domino Düzenleme Kuyruğu (`cascade_queue`)
    """

    def __init__(
        self,
        doc_loader: Optional[DocumentContextLoader] = None,
        exports_dir: Optional[Path] = None,
    ) -> None:
        self.doc_loader = doc_loader or varsayilan_kutuphane().doc_loader
        # Çok kullanıcılı modda Word/PDF çıktıları kullanıcıya özel klasöre yazılır
        # (None ise eski davranış: data/exports/)
        self.exports_dir: Optional[Path] = Path(exports_dir) if exports_dir else None
        self.active_madde_id: Optional[str] = None
        self.primary_madde_id: Optional[str] = None
        self.selected_mevzuat_id: Optional[str] = None
        self.preselected_madde_id: Optional[str] = None
        self.full_check_report: Optional[Dict[str, Any]] = None

        # Her madde_id için versiyon listesi [v0, v1, v2, ...] ve aktif indeks
        self.version_stacks: Dict[str, List[DraftVersion]] = {}
        self.active_version_index: Dict[str, int] = {}

        # Madde bazlı bağlam ve etki önbelleği (ara adımlarda tekrar arama yapmamak için)
        self.cached_contexts: Dict[str, Dict[str, Any]] = {}

        # Onaylanan nihai madde taslakları (madde_id -> DraftVersion)
        self.approved_articles: Dict[str, DraftVersion] = {}

        # Birleşik Word (.docx) paket kararları (madde_id -> karar sözlüğü)
        self.package_decisions: Dict[str, Dict[str, Any]] = {}
        self.consolidated_docx_path: Optional[str] = None
        self.modified_document_exports: List[Dict[str, Any]] = []
        # Onaylanan tüm değişikliklerin karşılaştırma cetveli (Mevcut | Önerilen | Gerekçe)
        self.comparison_pdf_path: Optional[str] = None
        self.primary_approved: bool = False

        # Domino uyumlaştırma kuyruğu (etkilenen alt maddeler)
        self.cascade_queue: List[CascadeQueueItem] = []
        self.cascade_active_pos: int = -1
        # Eş madde aşaması (bkz. PEER_ACTIVE_PHASES)
        self.peer_phase: str = "YOK"

        # Bu çalışmanın Word/PDF dosya adlarına eklenen etiket (çalışmalar birbirini ezmez)
        self.export_tag: str = new_export_tag()
        # Word/PDF çıktıları her kararda değil, ilk indirmede üretilir (ensure_exports).
        # exports_dirty: kararlar değişti, dosyalar henüz güncel değil. export_aliases: dosya Word'de açık
        # olduğu için farklı adla kaydedildiyse beklenen ad -> gerçek ad.
        self.exports_dirty: bool = False
        self.export_aliases: Dict[str, str] = {}
        # Etkileşimli son kontrol.
        # review_notes: "Değişiklik paketine ekle" ile Word çıktısına not olarak düşen bulgular.
        # review_kept: son kontrolde "Kalsın" denen (ya da düzeltme taslağı reddedilen) maddeler.
        # review_edit: açık son kontrol düzeltmesi (reddedilirse geri dönülecek önceki durumla birlikte).
        self.review_notes: List[Dict[str, Any]] = []
        self.review_kept: Dict[str, Dict[str, Any]] = {}
        self.review_edit: Optional[Dict[str, Any]] = None
        self.full_check_stale: bool = False
        # Toplu düzenleme ("Tümünü düzenle"): sırayla yeniden yazılacak maddeler [{madde_id, gerekce, kaynak, etiket}]
        self.review_queue: List[Dict[str, Any]] = []
        # Sıradaki maddeler için arka planda önceden yazılmış taslaklar (madde_id -> önbellek kaydı)
        self.review_prefetch: Dict[str, Dict[str, Any]] = {}

    def invalidate_full_check(self) -> None:
        """Çalışma değişince eski "Bütün Mevzuat Kontrolü" raporu geçersizdir; kullanıcı kontrolü yeniden yapar."""
        # Son kontrol düzeltmesi onaylandıktan sonra eski rapor "güncel değil" işaretiyle ekranda
        # kalır (kullanıcı diğer bulgulara devam eder); "Son kontrolü yenile"ye basana kadar silinmez.
        if self.full_check_stale and self.full_check_report is not None:
            return
        self.full_check_report = None
        self.full_check_stale = False

    def export_filename(self, base: str, suffix: str) -> str:
        return tagged_name(base, self.export_tag, suffix)

    def reset_session(self) -> None:
        """Oturum hafızasını sıfırlar."""
        self.active_madde_id = None
        self.primary_madde_id = None
        self.selected_mevzuat_id = None
        self.preselected_madde_id = None
        self.full_check_report = None
        self.version_stacks.clear()
        self.active_version_index.clear()
        self.cached_contexts.clear()
        self.approved_articles.clear()
        self.package_decisions.clear()
        self.consolidated_docx_path = None
        self.modified_document_exports.clear()
        self.comparison_pdf_path = None
        self.primary_approved = False
        self.cascade_queue.clear()
        self.cascade_active_pos = -1
        self.peer_phase = "YOK"
        self.export_tag = new_export_tag()
        self.review_notes = []
        self.review_kept = {}
        self.review_edit = None
        self.full_check_stale = False
        self.review_queue = []
        self.review_prefetch = {}
        self.exports_dirty = False
        self.export_aliases = {}

    def export_session_snapshot(self) -> Dict[str, Any]:
        """Oturumun tüm versiyon, karar, alt madde ve bağlam önbelleğini JSON uyumlu sözlüğe aktarır."""
        return {
            "active_madde_id": self.active_madde_id,
            "primary_madde_id": self.primary_madde_id,
            "selected_mevzuat_id": self.selected_mevzuat_id,
            "preselected_madde_id": self.preselected_madde_id,
            "primary_approved": self.primary_approved,
            "cascade_active_pos": self.cascade_active_pos,
            "active_version_index": dict(self.active_version_index),
            "version_stacks": {
                k: [v.model_dump(mode="json") for v in stack]
                for k, stack in self.version_stacks.items()
            },
            "approved_articles": {
                k: v.model_dump(mode="json") for k, v in self.approved_articles.items()
            },
            "cached_contexts": dict(self.cached_contexts),
            "package_decisions": dict(self.package_decisions),
            "cascade_queue": [item.model_dump(mode="json") for item in self.cascade_queue],
            "peer_phase": self.peer_phase,
            "full_check_report": self.full_check_report,
            "export_tag": self.export_tag,
            "exports_dirty": self.exports_dirty,
            "review_notes": list(self.review_notes),
            "review_kept": dict(self.review_kept),
            "review_edit": self.review_edit,
            "full_check_stale": self.full_check_stale,
            "review_queue": list(self.review_queue),
            "review_prefetch": dict(self.review_prefetch),
        }

    def load_session_snapshot(self, snapshot: Dict[str, Any]) -> None:
        """Kaydedilmiş bir oturum anlık görüntüsünü (`snapshot`) eksiksiz geri yükler."""
        self.reset_session()
        self.active_madde_id = snapshot.get("active_madde_id")
        self.primary_madde_id = snapshot.get("primary_madde_id")
        self.selected_mevzuat_id = snapshot.get("selected_mevzuat_id")
        self.preselected_madde_id = snapshot.get("preselected_madde_id")
        self.primary_approved = bool(snapshot.get("primary_approved", False))
        self.cascade_active_pos = int(snapshot.get("cascade_active_pos", -1))
        self.active_version_index = {
            str(k): int(v) for k, v in (snapshot.get("active_version_index") or {}).items()
        }
        self.version_stacks = {
            str(k): [DraftVersion(**item) for item in stack]
            for k, stack in (snapshot.get("version_stacks") or {}).items()
        }
        self.approved_articles = {
            str(k): DraftVersion(**val)
            for k, val in (snapshot.get("approved_articles") or {}).items()
        }
        self.cached_contexts = dict(snapshot.get("cached_contexts") or {})
        self.package_decisions = dict(snapshot.get("package_decisions") or {})
        self.cascade_queue = [
            CascadeQueueItem(**item) for item in (snapshot.get("cascade_queue") or [])
        ]
        # Eski kayıtlarda eş madde aşaması yok: ana madde onaylıysa aşama bitmiş sayılır (eski projeler değişmeden açılır)
        self.peer_phase = str(snapshot.get("peer_phase") or ("BITTI" if self.primary_approved else "YOK"))
        self.full_check_report = snapshot.get("full_check_report")
        self.review_notes = list(snapshot.get("review_notes") or [])
        self.review_kept = dict(snapshot.get("review_kept") or {})
        self.review_edit = snapshot.get("review_edit") or None
        self.full_check_stale = bool(snapshot.get("full_check_stale")) and self.full_check_report is not None
        self.review_queue = list(snapshot.get("review_queue") or [])
        self.review_prefetch = dict(snapshot.get("review_prefetch") or {})
        # Devam edilen çalışma kendi dosya adlarını korur (eski kayıtlarda etiket yoksa yeni etiket)
        self.export_tag = str(snapshot.get("export_tag") or self.export_tag)
        # Proje açılırken çıktılar baştan üretilmez. Adlar hesaplanır; dosyalar daha önce
        # üretilmiş ve güncelse yeniden yazılmaz, değilse ilk indirmede üretilir.
        if self.package_decisions:
            was_dirty = bool(snapshot.get("exports_dirty", True))
            self.mark_exports_dirty()
            self.exports_dirty = was_dirty or not self._expected_files_exist()
