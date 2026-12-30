"""
Yönetici paneli (app/admin.py).

Yalnızca `yonetici` rolündeki kullanıcıya açık, salt okunur sistem özeti:
külliyat (belge / madde / atıf sayıları), kullanıcılar (ad, e-posta, yetki, son giriş,
proje ve sohbet sayıları), projelerin aşamalara göre dağılımı, açık oturumlar, son oturum
olayları ve teknik bilgiler (model adları, veri klasörü boyutu, Python sürümü).

Projeler diskten okunur (`data/users/<id>/projects/P-xxxx/proje.json`); çalışma alanı
açılmadığı için hiçbir kullanıcının açık işine dokunulmaz.
"""

from __future__ import annotations

import json
import os
import platform
import sys
import time
from pathlib import Path
from typing import Any, Dict, List

from app.auth import AuthStore
from app.user_sessions import USERS_DATA_DIR
from src.agents import model_settings

PROJECT_ROOT = Path(__file__).resolve().parents[1]
STARTED_AT = time.time()

# Proje aşaması (stage) → paneldeki grup. Projeler sayfasındaki şerit renkleriyle aynı.
STAGE_GROUPS = (
    ("tamamlandi", "Tamamlandı"),
    ("bagli", "Bağlı maddeler"),
    ("duzenleme", "Düzenleniyor"),
    ("baslandi", "Başlandı"),
)


def _stage_group(stage: int) -> str:
    if stage >= 6:
        return "tamamlandi"
    if stage == 5:
        return "bagli"
    if stage == 4:
        return "duzenleme"
    return "baslandi"


def _dir_size(path: Path) -> int:
    total = 0
    for f in path.rglob("*"):
        try:
            if f.is_file():
                total += f.stat().st_size
        except OSError:
            continue
    return total


def _user_projects(user_id: int) -> List[Dict[str, Any]]:
    out = []
    root = USERS_DATA_DIR / str(user_id) / "projects"
    for path in root.glob("P-*/proje.json"):
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        out.append(
            {
                "project_id": raw.get("project_id", path.parent.name),
                "name": raw.get("name", ""),
                "stage": int(raw.get("stage") or 0),
                "updated_at": raw.get("updated_at", ""),
                "mtime": path.stat().st_mtime,
            }
        )
    return out


def _chat_count(user_id: int) -> int:
    return len(list((USERS_DATA_DIR / str(user_id) / "chats").glob("*.json")))


def build_admin_overview(auth_store: AuthStore, corpus_info: Dict[str, Any]) -> Dict[str, Any]:
    users = auth_store.list_users()
    open_sessions = auth_store.active_sessions()
    open_by_email: Dict[str, int] = {}
    for s in open_sessions:
        open_by_email[s["email"]] = open_by_email.get(s["email"], 0) + 1

    stage_counts = {key: 0 for key, _ in STAGE_GROUPS}
    recent_projects: List[Dict[str, Any]] = []
    user_rows = []
    total_chats = 0
    for u in users:
        projects = _user_projects(int(u["id"]))
        chats = _chat_count(int(u["id"]))
        total_chats += chats
        per_user = {key: 0 for key, _ in STAGE_GROUPS}
        for p in projects:
            g = _stage_group(p["stage"])
            stage_counts[g] += 1
            per_user[g] += 1
            recent_projects.append({**p, "owner": u["full_name"], "group": g})
        user_rows.append(
            {
                **u,
                "project_count": len(projects),
                "projects_by_stage": per_user,
                "chat_count": chats,
                "online": open_by_email.get(u["email"], 0) > 0,
            }
        )
    recent_projects.sort(key=lambda p: p["mtime"], reverse=True)
    for p in recent_projects:
        p.pop("mtime", None)

    docs = corpus_info.get("documents") or []
    by_level: Dict[str, int] = {}
    for d in docs:
        key = str(d.get("norm_seviyesi"))
        by_level[key] = by_level.get(key, 0) + 1

    events = auth_store.list_events(limit=12)
    return {
        "corpus": {
            "document_count": corpus_info.get("document_count", len(docs)),
            "article_count": corpus_info.get("article_count", 0),
            "edge_count": corpus_info.get("edge_count", 0),
            "locked_count": sum(1 for d in docs if d.get("degistirilemez")),
            "raw_file_count": len({d.get("kaynak_dosya") for d in docs if d.get("kaynak_dosya")}),
            "by_level": by_level,
        },
        "users": user_rows,
        "user_count": len(users),
        "admin_count": sum(1 for u in users if u.get("role") == "yonetici"),
        "student_count": sum(1 for u in users if u.get("role") == "ogrenci"),
        "pending_staff": [
            {k: u[k] for k in ("id", "full_name", "email", "birim", "personel_talebi")} for u in users if u.get("personel_talebi")
        ],
        "active_user_count": sum(1 for u in users if u.get("is_active", True)),
        "open_session_count": len(open_sessions),
        "projects": {
            "total": sum(stage_counts.values()),
            "by_stage": [{"key": k, "label": label, "count": stage_counts[k]} for k, label in STAGE_GROUPS],
            "recent": recent_projects[:8],
        },
        "chat_count": total_chats,
        "events": [
            {"ts": e["ts"], "event": e["event"], "email": e["email"], "ip": e["ip"], "detail": e["detail"]}
            for e in events
        ],
        "system": {
            "model_llm": model_settings.get("model_llm"),
            "model_embedding": os.getenv("MODEL_EMBEDDING", "qwen3-embedding-8b"),
            "model_reranker": os.getenv("MODEL_RERANKER", "qwen3-reranker-8b"),
            "python": sys.version.split()[0],
            "platform": platform.system() + " " + platform.release(),
            "user_data_mb": round(_dir_size(USERS_DATA_DIR) / (1024 * 1024), 1) if USERS_DATA_DIR.exists() else 0,
            "uptime_min": int((time.time() - STARTED_AT) / 60),
        },
    }
