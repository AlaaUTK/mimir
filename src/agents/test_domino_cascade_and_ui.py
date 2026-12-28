"""
Domino komutu, hızlı geri alma ve yan yana fark verisi için canlı LLM ile test
(src/agents/test_domino_cascade_and_ui.py).
"""

from __future__ import annotations

import os as _ortam

_ortam.environ.setdefault("VARSAYILAN_KUTUPHANE", "odtu")  # sorular ve beklenen maddeler bu kütüphaneye göre yazılmıştır

import os as _os

# Bu test domino davranışını sınar; eş madde aşaması ayrı testte (test_es_madde).
_os.environ.setdefault("MEVZUAT_ES_MADDE", "0")

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.agents.stateful_orchestrator import StatefulMevzuatOrchestrator


def main() -> None:
    print("=" * 96)
    print("DOMİNO ZİNCİRLEME GEÇİŞ VE YAN YANA FARK TESTİ")
    print("=" * 96)

    with StatefulMevzuatOrchestrator() as orchestrator:
        # 1. Ana Maddeyi (`madde:odtu_lisans_m35`) aç, bağlamı yükle ve v1, v2 taslaklarını hazırla
        orchestrator._ensure_article_and_context_loaded(
            target_madde_id="madde:odtu_lisans_m35",
            search_query="ek sınav başvuru tarihleri dönem başında ilan edilir",
            top_n=5,
        )
        orchestrator.session.apply_edit(
            user_instruction="Başvuru tarihleri dönem başında ilan edilir cümlesini ekle.",
            new_draft_text=(
                "(1) Azami öğrenim süreleri sonunda mezun olamayan öğrencilere "
                "2547 sayılı Kanunun 44 üncü maddesi uyarınca iki ek sınav hakkı verilir. "
                "Ek sınav başvuru tarihleri her akademik yarıyılın başında Öğrenci İşleri "
                "Daire Başkanlığı tarafından ilan edilir."
            ),
            rationale="Ek sınav takvimi belirsizliği giderilmiştir.",
        )
        orchestrator.session.apply_edit(
            user_instruction="Elektronik ortamda başvuru şartı ekle.",
            new_draft_text=(
                "(1) Azami öğrenim süreleri sonunda mezun olamayan öğrencilere "
                "2547 sayılı Kanunun 44 üncü maddesi uyarınca iki ek sınav hakkı verilir. "
                "Ek sınav başvuru tarihleri her akademik yarıyılın başında ilan edilir ve "
                "başvurular öğrenci bilgi sistemi üzerinden elektronik ortamda yapılır."
            ),
            rationale="Dijital başvuru usulü eklenmiştir.",
        )

        # 2. 0ms Hızlı Geri Alma (Undo) Testi
        undo_msg = "Bu elektronik ortam kısmını beğenmedim, bir önceki haline getir."
        print(f"\n[ADIM 1 - HIZLI UNDO TESTİ] Kullanıcı: \"{undo_msg}\"")
        undo_res = orchestrator.process_turn(undo_msg)
        cv_undo = undo_res["comparison_view"]
        print(f"  -> Aksiyon (`turn_action`) : {undo_res['turn_action']}")
        print(f"  -> Süre (`total_ms`)       : {undo_res['metrics']['total_turn_latency_ms']} ms (0ms LLM Beklemesiz!)")
        print(f"  -> Aktif Madde & Versiyon  : {cv_undo['madde_id']} | {cv_undo['current_version'].version_label}")
        assert undo_res["turn_action"] == "UNDO_RESTORED"
        assert cv_undo["current_version"].version_label == "v1"

        # 3. Domino Etkilenen Maddelere Geçiş Testi
        domino_msg = "Tamam bu düzenlemeyi beğendim, etkilenen maddeleri de bu düzenlemeye göre düzelt."
        print("\n" + "-" * 96)
        print(f"[ADIM 2 - DOMİNO GEÇİŞ TESTİ] Kullanıcı: \"{domino_msg}\"")
        domino_res = orchestrator.process_turn(domino_msg)
        # Komut "Düzenlemeyi onayla" ile aynı işi yapar: ana madde onaylanır, ilk bağlı
        # madde açılır; uyum taslağı (v1) her zamanki gibi ayrıca (/api/adapt_cascade_article) hazırlanır.
        print(f"  -> Aksiyon (`turn_action`) : {domino_res['turn_action']}")
        print(f"  -> Sistem Durum Mesajı     : {domino_res['status_message']}")
        cv_first = orchestrator.session.get_active_comparison_view()
        prep = orchestrator.prepare_cascade_adaptation_inputs(cascade_target_id=cv_first["madde_id"])
        draft_out = orchestrator.drafter_agent.draft_incremental(
            user_instruction=prep["cascade_instruction"],
            target_madde=prep["target_art"],
            current_draft_text=prep["orig_text"],
            current_version_label="v0 (Orijinal)",
            previous_edit_history=[],
            context_maddeler=prep["ctx_bundle"]["context_articles"],
            impact_analysis=prep["ctx_bundle"]["impact_analysis"],
        )
        orchestrator.finalize_cascade_adaptation(prep, draft_out, 0.0, orchestrator.audit_cascade_draft(prep, draft_out))
        cv_domino = orchestrator.session.get_active_comparison_view()
        ver_domino = cv_domino["current_version"]
        print(f"  -> Açılan Bağlı Madde      : {cv_domino['madde_id']}")
        print(f"  -> Üretilen İntibak Taslağı ({ver_domino.version_label}): \"{ver_domino.draft_text}\"")

        # 4. Yan yana fark verisi
        split = cv_domino.get("split_diff") or {}
        print(f"  -> Yan yana fark verisi    : {sorted(split.keys())}")

        assert domino_res["turn_action"] in ("PRIMARY_APPROVED", "ALL_COMPLETED")
        assert cv_domino["madde_id"] != "madde:odtu_lisans_m35"
        assert ver_domino.version_label == "v1"
        assert split, "bağlı madde için yan yana fark verisi üretilmeli"

    print("\n" + "=" * 96)
    print("DOMİNO ZİNCİRLEME GEÇİŞ, HIZLI GERİ ALMA VE YAN YANA FARK TESTİ BAŞARIYLA TAMAMLANDI.")
    print("=" * 96)


if __name__ == "__main__":
    main()
