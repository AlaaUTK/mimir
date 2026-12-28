"""
Madde embedding'lerini üretir ve saklar.

Her madde için Evren API üzerindeki embedding modeliyle (varsayılan: qwen3-embedding-8b, 4096 boyut) bir
vektör üretilir. Vektörler kütüphane sürümünün klasöründe madde kimliğine bağlı saklanır:

    embeddings_index.json   -> model, boyut, [madde_id, metin özeti (sha1)]
    embeddings.npy          -> float32 matris, satırlar index sırasıyla, L2 normlu

Artımlı çalışır: metni değişmeyen maddelerin vektörü yeniden hesaplanmaz.

Belge metni olarak "[Belge kısa adı] Madde no - Başlık" + madde metni kullanılır. Qwen3 embedding
modelleri belgeler için önek istemez; sorgular için "Instruct: ...\nQuery: ..." biçimi kullanılır
(bkz. `format_query`).
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

import httpx
import numpy as np
from dotenv import load_dotenv

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(PROJECT_ROOT / ".env")

INDEX_FILENAME = "embeddings_index.json"
MATRIX_FILENAME = "embeddings.npy"
PARALLEL_REQUESTS = 4
CHECKPOINT_PASSAGES = 256  # bu kadar vektörde bir ara kayıt yazılır

EVREN_BASE_URL = os.getenv("EVREN_BASE_URL", "https://evren-llmapi.ssyz.org.tr/v1").rstrip("/")
EVREN_API_KEY = os.getenv("EVREN_API_KEY", "")
MODEL_EMBEDDING = os.getenv("MODEL_EMBEDDING", "qwen3-embedding-8b")

# Çok uzun maddelerde (2547 m.53 ~26 bin karakter) embedding'in konuya odaklı kalması için
MAX_PASSAGE_CHARS = 6000
QUERY_INSTRUCTION = (
    "Verilen değişiklik talebi veya soruyla ilgili Türk yükseköğretim mevzuatı maddelerini bul"
)


def build_passage(doc: Dict[str, Any], madde: Dict[str, Any]) -> str:
    kisa = doc.get("kisa_ad") or doc.get("ad", "")
    head = f"[{kisa}] {madde.get('madde_no', '')} - {madde.get('madde_basligi', '')}".strip()
    body = (madde.get("tam_metin") or "")[:MAX_PASSAGE_CHARS]
    return f"{head}\n{body}"


def format_query(query_text: str) -> str:
    return f"Instruct: {QUERY_INSTRUCTION}\nQuery: {query_text}"


def _sha1(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()


def embed_texts(
    texts: List[str],
    batch_size: int = 16,
    client: Optional[httpx.Client] = None,
    max_retries: int = 3,
) -> np.ndarray:
    """Metinleri embedding'e çevirir; L2 normlu float32 matris döndürür."""
    if not EVREN_API_KEY:
        raise RuntimeError("EVREN_API_KEY tanımlı değil; embedding üretilemez.")
    own = client is None
    client = client or httpx.Client(timeout=120.0)
    headers = {"Authorization": f"Bearer {EVREN_API_KEY}", "Content-Type": "application/json"}
    vectors: List[List[float]] = []
    try:
        for i in range(0, len(texts), batch_size):
            batch = texts[i : i + batch_size]
            for attempt in range(1, max_retries + 1):
                try:
                    resp = client.post(
                        f"{EVREN_BASE_URL}/embeddings",
                        headers=headers,
                        json={"model": MODEL_EMBEDDING, "input": batch},
                    )
                    resp.raise_for_status()
                    data = sorted(resp.json()["data"], key=lambda x: x["index"])
                    if len(data) != len(batch):
                        raise RuntimeError(f"Beklenen {len(batch)} vektör, gelen {len(data)}")
                    vectors.extend(item["embedding"] for item in data)
                    break
                except (httpx.HTTPError, RuntimeError, KeyError) as exc:
                    if attempt == max_retries:
                        raise
                    print(f"  [UYARI] Embedding isteği başarısız ({exc}); {attempt}. yeniden deneme...")
                    time.sleep(2 * attempt)
    finally:
        if own:
            client.close()
    mat = np.asarray(vectors, dtype=np.float32)
    norms = np.linalg.norm(mat, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return mat / norms


def load_embeddings(processed_dir: Path) -> Tuple[List[str], Optional[np.ndarray], Dict[str, Any]]:
    """(madde_id listesi, matris, index üst verisi) döndürür; dosya yoksa ([], None, {})."""
    idx_path = processed_dir / INDEX_FILENAME
    mat_path = processed_dir / MATRIX_FILENAME
    if not idx_path.exists() or not mat_path.exists():
        return [], None, {}
    meta = json.loads(idx_path.read_text(encoding="utf-8"))
    matrix = np.load(mat_path)
    ids = [item["madde_id"] for item in meta.get("items", [])]
    if matrix.shape[0] != len(ids):
        raise RuntimeError(
            f"Embedding dosyaları tutarsız: index {len(ids)} madde, matris {matrix.shape[0]} satır."
        )
    return ids, matrix, meta


def _save(target: Path, records: List[Tuple[str, str]], matrix: np.ndarray) -> Dict[str, Any]:
    meta = {
        "model": MODEL_EMBEDDING,
        "boyut": int(matrix.shape[1]) if matrix.size else 0,
        "normalize": "l2",
        "pasaj_bicimi": "[kisa_ad] madde_no - madde_basligi\\ntam_metin[:6000]",
        "sorgu_bicimi": "Instruct: <talimat>\\nQuery: <sorgu>",
        "olusturma_zamani": datetime.now().isoformat(timespec="seconds"),
        "madde_sayisi": len(records),
        "items": [{"madde_id": mid, "sha1": sha} for mid, sha in records],
    }
    np.save(target / MATRIX_FILENAME, matrix)
    (target / INDEX_FILENAME).write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    return meta


def build_embeddings(
    documents: List[Dict[str, Any]],
    target: Path,
    reuse_from: Iterable[Path] = (),
    progress: Callable[[int, int], None] = lambda done, total: None,
) -> Dict[str, Any]:
    """
    Belgelerin madde vektörlerini `target` klasörüne yazar. `reuse_from` klasörlerindeki vektörler metni
    değişmeyen maddeler için yeniden kullanılır. Üretilenler ara ara kaydedilir; işlem yarıda kesilirse
    aynı klasör sonraki denemede `reuse_from` ile verilebilir.
    """
    records: List[Tuple[str, str, str]] = []  # (madde_id, sha1, passage)
    for doc in documents:
        for m in doc["maddeler"]:
            passage = build_passage(doc, m)
            records.append((m["madde_id"], _sha1(f"{MODEL_EMBEDDING}|{passage}"), passage))

    ready: Dict[str, np.ndarray] = {}  # metin özeti -> vektör
    for folder in reuse_from:
        try:
            _, matrix, meta = load_embeddings(Path(folder))
        except (OSError, ValueError, RuntimeError):
            continue
        if matrix is not None and meta.get("model") == MODEL_EMBEDDING:
            for row, item in enumerate(meta["items"]):
                ready.setdefault(item["sha1"], matrix[row])

    todo: Dict[str, str] = {sha: passage for _, sha, passage in records if sha not in ready}
    total, done = len(todo), 0
    progress(0, total)
    pending = list(todo.items())
    with httpx.Client(timeout=120.0) as client, ThreadPoolExecutor(PARALLEL_REQUESTS) as pool:
        for start in range(0, total, CHECKPOINT_PASSAGES):
            group = pending[start : start + CHECKPOINT_PASSAGES]
            batches = [group[i : i + 16] for i in range(0, len(group), 16)]
            for batch, vectors in zip(batches, pool.map(lambda b: embed_texts([p for _, p in b], client=client), batches)):
                ready.update({sha: vec for (sha, _), vec in zip(batch, vectors)})
                done += len(batch)
                progress(done, total)
            if start + CHECKPOINT_PASSAGES < total:
                partial = [(mid, sha) for mid, sha, _ in records if sha in ready]
                _save(target, partial, np.vstack([ready[sha] for _, sha in partial]).astype(np.float32))

    matrix = np.vstack([ready[sha] for _, sha, _ in records]).astype(np.float32) if records else np.zeros((0, 0), dtype=np.float32)
    meta = _save(target, [(mid, sha) for mid, sha, _ in records], matrix)
    return {"madde": len(records), "yeni": total, "model": meta["model"], "boyut": meta["boyut"]}
