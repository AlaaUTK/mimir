"""
Karşılaştırma ekranı verisi (app/components/pdf_diff_viewer.py).

Oturumdaki aktif karşılaştırma görünümünü (yürürlükteki metin, güncel taslak, kelime düzeyinde
fark ve bağlı madde kuyruğu) arayüze gönderilecek JSON biçimine çevirir. Ekranın kendisi
tarayıcıda `app/static/js/editor.js` ve `viewer.js` tarafından çizilir.
"""

from __future__ import annotations

from typing import Any, Dict


def serialize_comparison_view_for_api(comparison_view: Dict[str, Any]) -> Dict[str, Any]:
    """
    FastAPI JSON yanıtı için `DraftSessionManager.get_active_comparison_view()`
    verisini serileştirilebilir sözlüğe dönüştürür.
    """
    if not comparison_view:
        return {}
    orig_v = comparison_view.get("original_version")
    curr_v = comparison_view.get("current_version")
    return {
        "madde_id": comparison_view.get("madde_id"),
        "document_bundle": comparison_view.get("document_bundle"),
        "original_version": orig_v.model_dump(mode="json") if hasattr(orig_v, "model_dump") else orig_v,
        "current_version": curr_v.model_dump(mode="json") if hasattr(curr_v, "model_dump") else curr_v,
        "total_versions": comparison_view.get("total_versions", 1),
        "can_undo": comparison_view.get("can_undo", False),
        "split_diff": comparison_view.get("split_diff"),
        "cascade_queue": comparison_view.get("cascade_queue", []),
        "cascade_active_pos": comparison_view.get("cascade_active_pos", -1),
    }
