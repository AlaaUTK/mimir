"""
Kullanıcı projeleri (app/projects.py).

Kullanıcı işe yeni bir proje açarak başlar; projedeki her şey otomatik ve kalıcı saklanır,
kullanıcı silmedikçe hiçbir şey silinmez.

Disk düzeni (kullanıcı başına):
    data/users/<kullanici_id>/projects/
        _index.json          → sayaç + silinen projelerin kaydı (mezar taşı)
        P-0001/proje.json    → proje bilgileri + çalışma durumu (snapshot)
        P-0002/proje.json

Proje kimliği kullanıcı içinde sıralıdır (P-0001, P-0002, …) ve bir kez verildikten sonra
silinse bile tekrar kullanılmaz. Böylece sohbet geçmişindeki "Projeye git" bağlantısı,
proje silinmişse yanlış bir projeyi açmaz; "Bu deneme silindi" bilgisi verilir.
"""

from __future__ import annotations

import json
import os
import re
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

PROJECT_ID_RE = re.compile(r"^P-\d{4,}$")
PROJECT_FILE = "proje.json"
# Özet biçimi değişirse artırılır; eski projelerin özeti ilk listelemede yeniden hesaplanır
OVERVIEW_VERSION = 1
DECIDED = ("ONAYLANDI", "ONAYLANMADI")


def build_overview(snapshot: Optional[Dict[str, Any]], auto_label: str = "") -> Dict[str, Any]:
    """
    Projeler sayfasındaki kutucuk özeti. Yalnızca kayıtlı çalışma durumundan (snapshot) hesaplanır;
    böylece eski projelerin özeti de oturum açmadan çıkarılabilir.
    """
    snap = snapshot or {}
    primary = snap.get("primary_madde_id") or snap.get("active_madde_id") or snap.get("preselected_madde_id")
    stack = (snap.get("version_stacks") or {}).get(primary or "", []) if primary else []
    idx = int((snap.get("active_version_index") or {}).get(primary or "", 0) or 0) if stack else 0
    idx = max(0, min(idx, len(stack) - 1)) if stack else 0
    changes = [str(v.get("user_instruction") or "").strip() for v in stack[1 : idx + 1]]
    impact = ((snap.get("cached_contexts") or {}).get(primary or "", {}) or {}).get("impact_analysis") or {}
    queue = snap.get("cascade_queue") or []
    first = changes[0] if changes else ""
    return {
        "v": OVERVIEW_VERSION,
        "auto_label": auto_label,
        "has_document": bool(snap.get("selected_mevzuat_id") or primary),
        "has_article": bool(primary),
        "edit_count": len(changes),
        "first_change": first if len(first) <= 180 else first[:177].rstrip() + "…",
        "impact_count": int(impact.get("total_affected_count") or 0),
        "primary_approved": bool(snap.get("primary_approved")),
        "linked_total": len(queue),
        "linked_approved": sum(1 for q in queue if q.get("status") == "ONAYLANDI"),
        "linked_rejected": sum(1 for q in queue if q.get("status") == "ONAYLANMADI"),
        "linked_pending": sum(1 for q in queue if q.get("status") not in DECIDED),
    }


def _now() -> str:
    return datetime.now().strftime("%d.%m.%Y %H:%M")


def _write_json(path: Path, data: Dict[str, Any]) -> None:
    """Yarım yazılmış dosya kalmasın diye önce geçici dosyaya yazar, sonra yerine taşır."""
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, default=str), encoding="utf-8")
    tmp.replace(path)


class ProjectNotFound(Exception):
    """Proje yok. `deleted` doğruysa proje vardı ama kullanıcı tarafından silindi."""

    def __init__(self, project_id: str, deleted: bool = False, deleted_at: str = "") -> None:
        self.project_id = project_id
        self.deleted = deleted
        self.deleted_at = deleted_at
        super().__init__("Bu proje silinmiş." if deleted else "Proje bulunamadı.")


class ProjectStore:
    """Bir kullanıcının projelerini diskte tutar. İş parçacığı güvenlidir."""

    def __init__(self, base_dir: Path) -> None:
        self.root = Path(base_dir) / "projects"
        self.root.mkdir(parents=True, exist_ok=True)
        self.index_path = self.root / "_index.json"
        self._lock = threading.Lock()
        # Liste önbelleği (proje kimliği -> (dosya zamanı, özet, çıktı etiketi)). Durum paketi her istekte
        # proje listesini içerdiği için yalnızca değişen proje dosyası yeniden okunur.
        self._list_cache: Dict[str, tuple] = {}

    # ------------------------------------------------------------------
    # İç yardımcılar
    # ------------------------------------------------------------------
    def _index(self) -> Dict[str, Any]:
        try:
            data = json.loads(self.index_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        data.setdefault("next_number", 1)
        data.setdefault("deleted", {})
        return data

    def _dir(self, project_id: str) -> Path:
        if not PROJECT_ID_RE.fullmatch(str(project_id or "")):
            raise ProjectNotFound(str(project_id))
        return self.root / project_id

    def _read(self, project_id: str) -> Dict[str, Any]:
        path = self._dir(project_id) / PROJECT_FILE
        if not path.exists():
            tomb = self._index()["deleted"].get(project_id)
            raise ProjectNotFound(project_id, deleted=bool(tomb), deleted_at=(tomb or {}).get("deleted_at", ""))
        return json.loads(path.read_text(encoding="utf-8"))

    @staticmethod
    def _summary(raw: Dict[str, Any]) -> Dict[str, Any]:
        return {k: v for k, v in raw.items() if k not in ("state",)}

    def _write_keep_mtime(self, path: Path, raw: Dict[str, Any]) -> None:
        """Yazar ama dosya zamanını korur: liste sırası (son çalışılan en üstte) değişmesin."""
        st = path.stat()
        _write_json(path, raw)
        os.utime(path, (st.st_atime, st.st_mtime))

    @staticmethod
    def _needs_backfill(raw: Dict[str, Any]) -> bool:
        return (raw.get("overview") or {}).get("v") != OVERVIEW_VERSION

    def _backfill(self, path: Path, raw: Dict[str, Any]) -> Dict[str, Any]:
        """Özeti olmayan (eski) projelere özet ekler. Veri kaybı yoktur."""
        if not self._needs_backfill(raw):
            return raw
        try:
            with self._lock:
                # Kilit altında yeniden oku: bu arada yapılmış bir kaydın üzerine yazılmasın
                raw = json.loads(path.read_text(encoding="utf-8"))
                if not self._needs_backfill(raw):
                    return raw
                auto = raw.get("auto_name", True)
                label = (raw.get("overview") or {}).get("auto_label") or (
                    raw["name"] if auto and not raw["name"].startswith("Proje P-") else ""
                )
                raw["overview"] = build_overview((raw.get("state") or {}).get("snapshot"), label)
                self._write_keep_mtime(path, raw)
        except (OSError, ValueError):
            pass  # özet yazılamazsa da liste gösterilir
        return raw

    # ------------------------------------------------------------------
    # Dış arayüz
    # ------------------------------------------------------------------
    def create(
        self,
        name: str = "",
        origin: str = "Yeni proje",
        conversation_id: Optional[str] = None,
        state: Optional[Dict[str, Any]] = None,
        kutuphane: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Yeni proje açar ve bilgilerini döndürür (çalışma durumu hariç)."""
        with self._lock:
            index = self._index()
            number = int(index["next_number"])
            project_id = f"P-{number:04d}"
            while (self.root / project_id).exists():  # elle kopyalanmış klasöre çarpmasın
                number += 1
                project_id = f"P-{number:04d}"
            index["next_number"] = number + 1
            now = _now()
            raw = {
                "project_id": project_id,
                "name": (name or "").strip()[:120] or f"Proje {project_id}",
                # Ad kullanıcı tarafından verilmediyse ana maddeye göre otomatik güncellenir
                "auto_name": not (name or "").strip(),
                "origin": origin,
                "conversation_id": conversation_id,
                "kutuphane": kutuphane or {},  # projenin çalıştığı mevzuat kütüphanesi {id, ad, kisa_ad, surum}
                "created_at": now,
                "updated_at": now,
                "summary": "",
                "stage": 0,
                "overview": build_overview((state or {}).get("snapshot")),
                "state": state or {},
            }
            (self.root / project_id).mkdir(parents=True, exist_ok=False)
            _write_json(self.root / project_id / PROJECT_FILE, raw)
            _write_json(self.index_path, index)
        return self._summary(raw)

    def _cached_entry(self, path: Path) -> Optional[tuple]:
        """(dosya zamanı, özet, çıktı etiketi); dosya değişmediyse önbellekten, değiştiyse okuyarak."""
        try:
            mtime = path.stat().st_mtime
        except OSError:
            return None
        pid = path.parent.name
        hit = self._list_cache.get(pid)
        if hit is not None and hit[0] == mtime:
            return hit
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        raw = self._backfill(path, raw)
        tag = str((((raw.get("state") or {}).get("snapshot") or {}).get("export_tag")) or "")
        entry = (mtime, self._summary(raw), tag)
        self._list_cache[pid] = entry
        return entry

    def _forget(self, project_id: str) -> None:
        self._list_cache.pop(project_id, None)

    def list(self) -> List[Dict[str, Any]]:
        """Projeler, en son güncellenen en üstte."""
        items: List[tuple[float, Dict[str, Any]]] = []
        live = set()
        for path in self.root.glob(f"P-*/{PROJECT_FILE}"):
            entry = self._cached_entry(path)
            if entry is None:
                continue
            live.add(path.parent.name)
            items.append((entry[0], dict(entry[1])))
        for pid in list(self._list_cache):
            if pid not in live:
                self._forget(pid)
        items.sort(key=lambda t: t[0], reverse=True)
        return [summary for _, summary in items]

    def export_tags(self) -> set:
        """Kayıtlı projelerin Word/PDF çıktı etiketleri (çıktı klasörü temizliği için)."""
        tags = set()
        for path in self.root.glob(f"P-*/{PROJECT_FILE}"):
            entry = self._cached_entry(path)
            if entry and entry[2]:
                tags.add(entry[2])
        return tags

    def export_tag_of(self, project_id: str) -> Optional[str]:
        try:
            path = self._dir(project_id) / PROJECT_FILE
        except ProjectNotFound:
            return None
        entry = self._cached_entry(path)
        return (entry[2] or None) if entry else None

    def get(self, project_id: str) -> Dict[str, Any]:
        """Projenin tamamı (çalışma durumu dahil). Yoksa / silindiyse ProjectNotFound."""
        return self._read(project_id)

    def save_state(self, project_id: str, state: Dict[str, Any], **meta: Any) -> Dict[str, Any]:
        """
        Çalışma durumunu yazar; `name`, `summary`, `stage` gibi bilgiler de güncellenebilir.
        `auto_label` verilirse otomatik ad olarak özete yazılır (ad kullanıcıya bırakılmışsa bile
        "otomatik ada dön" için saklanır). Kutucuk özeti her kayıtta yeniden hesaplanır.
        """
        with self._lock:
            raw = self._read(project_id)
            raw["state"] = state
            for key in ("name", "summary", "stage"):
                if key in meta and meta[key] is not None:
                    raw[key] = meta[key]
            label = meta.get("auto_label")
            if label is None:
                label = (raw.get("overview") or {}).get("auto_label", "")
            raw["overview"] = build_overview((state or {}).get("snapshot"), label or "")
            raw["updated_at"] = _now()
            _write_json(self._dir(project_id) / PROJECT_FILE, raw)
            self._forget(project_id)
        return self._summary(raw)

    def rename(self, project_id: str, name: str) -> Dict[str, Any]:
        """
        Projeye kullanıcının verdiği adı yazar; bundan sonra ad otomatik güncellenmez.
        Boş ad verilirse otomatik ada (belge — madde) geri dönülür.
        """
        clean = " ".join((name or "").split())[:120]
        with self._lock:
            raw = self._read(project_id)
            if clean:
                raw["name"] = clean
                raw["auto_name"] = False
            else:
                raw["name"] = (raw.get("overview") or {}).get("auto_label") or f"Proje {project_id}"
                raw["auto_name"] = True
            self._write_keep_mtime(self._dir(project_id) / PROJECT_FILE, raw)
            self._forget(project_id)  # dosya zamanı korunduğu için önbellek elle düşürülür
        return self._summary(raw)

    def delete(self, project_id: str) -> None:
        """Projeyi siler; kimliği mezar taşı olarak kalır (tekrar verilmez, 'silindi' gösterilir)."""
        with self._lock:
            raw = self._read(project_id)
            folder = self._dir(project_id)
            for f in sorted(folder.rglob("*"), reverse=True):
                f.unlink() if f.is_file() else f.rmdir()
            folder.rmdir()
            index = self._index()
            index["deleted"][project_id] = {"name": raw.get("name", ""), "deleted_at": _now()}
            _write_json(self.index_path, index)
            self._forget(project_id)

    def discard(self, project_id: str) -> None:
        """
        Hiç kullanılamadan başarısız olan yeni projeyi iz bırakmadan kaldırır (ör. sohbetten proje
        açılırken taslak adımı hata verdi). Mezar taşı yazılmaz: sohbet bu projeye hiç bağlanmadığı için
        "Bu deneme silindi" gösterilecek bir yer yoktur. Sayaç geri alınmaz; kimlik tekrar verilmez.
        """
        with self._lock:
            folder = self._dir(project_id)
            if not folder.exists():
                return
            for f in sorted(folder.rglob("*"), reverse=True):
                f.unlink() if f.is_file() else f.rmdir()
            folder.rmdir()
            self._forget(project_id)

    def status(self, project_id: str) -> Dict[str, Any]:
        """Sohbet geçmişindeki bağlantı için: proje var mı, silindi mi?"""
        try:
            raw = self._read(project_id)
            return {"project_id": project_id, "exists": True, "name": raw.get("name", "")}
        except ProjectNotFound as e:
            tomb = self._index()["deleted"].get(project_id) or {}
            return {
                "project_id": project_id,
                "exists": False,
                "deleted": e.deleted,
                "name": tomb.get("name", ""),
                "deleted_at": e.deleted_at,
            }
