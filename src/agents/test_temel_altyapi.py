"""
Temel altyapı testi: madde bağlamı, sürüm geçmişi ve yan yana fark (src/agents/test_temel_altyapi.py).

Test edilen modüller:
  1. DocumentContextLoader (`src/ingestion/document_context_loader.py`):
     - Hedef maddenin (`madde:odtu_lisans_m35`) tam ortada (`opacity: 1.0`),
     - Üstündeki (`Madde 33, Madde 34`) ve altındaki (`Madde 36, Madde 37`) komşu maddelerin
       yarı şeffaf (`opacity: 0.25 / 0.35`) olarak belge sırasıyla getirilmesi.
  2. DraftSessionManager (`src/agents/session_state.py`):
     - `v0 (Orijinal) -> v1 -> v2` çok adımlı düzenleme hafızası,
     - `"Beğenmedim, bir önceki haline getir"` (`undo()`) ile `v2`'den `v1`'e anlık dönüş,
     - `"Bu düzenlemeyi onayla"` (`record_article_decision("ONAYLANDI")`)
       ile karşılaştırma ekranının `madde:azami_sureler_m4` (Senato Esasları Madde 4) belgesine geçişi.
  3. VS Code Yan Yana Diff Motoru (`generate_split_diff_html` - `src/utils/diff_engine.py`):
     - Sol pencerede şeffaf kırmızı (`diff-removed`), sağ pencerede şeffaf yeşil (`diff-added`)
       HTML çıktılarının üretilmesi.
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

from src.agents.session_state import DraftSessionManager
from src.library.runtime import varsayilan_kutuphane


def main() -> None:
    print("=" * 88)
    print("TEMEL ALTYAPI TESTİ: MADDE BAĞLAMI, SÜRÜM GEÇMİŞİ, YAN YANA FARK")
    print("=" * 88)

    # -------------------------------------------------------------------------
    # TEST 1: Belge ve Yarı Şeffaf Komşu Madde Yükleyici (DocumentContextLoader)
    # -------------------------------------------------------------------------
    loader = varsayilan_kutuphane().doc_loader
    session = DraftSessionManager(doc_loader=loader)

    view_v0 = session.open_article("madde:odtu_lisans_m35", neighbor_count=2)
    bundle = view_v0["document_bundle"]

    print("\n[TEST 1] PDF Önizleme İçin Odak Madde ve Komşu Maddelerin Yüklenmesi:")
    print(f"  -> Belge Adı         : {bundle['mevzuat_adi']} (Norm Seviyesi: {bundle['norm_seviyesi']})")
    print(f"  -> Toplam Madde      : {bundle['total_articles_in_document']}")
    print("  -> Üst Komşu Maddeler (Yarı Şeffaf):")
    for prev_art in bundle["previous_articles"]:
        print(
            f"     * {prev_art['madde_no']} - {prev_art['madde_basligi']} "
            f"(id={prev_art['madde_id']}, opacity={prev_art['display_opacity']})"
        )
    target_art = bundle["target_article"]
    print(
        f"  -> ODAK MADDE (Tam Ortada Net):\n"
        f"     * {target_art['madde_no']} - {target_art['madde_basligi']} "
        f"(id={target_art['madde_id']}, opacity={target_art['display_opacity']})"
    )
    print("  -> Alt Komşu Maddeler (Yarı Şeffaf):")
    for next_art in bundle["next_articles"]:
        print(
            f"     * {next_art['madde_no']} - {next_art['madde_basligi']} "
            f"(id={next_art['madde_id']}, opacity={next_art['display_opacity']})"
        )

    # -------------------------------------------------------------------------
    # TEST 2: Çok Adımlı Versiyon Hafızası (v0 -> v1 -> v2) ve Yan Yana Split-Diff
    # -------------------------------------------------------------------------
    print("\n" + "-" * 88)
    print("[TEST 2] Çok Adımlı Düzenleme Hafızası (v0 -> v1 -> v2) ve VS Code Split-Diff:")
    orig_text = view_v0["original_version"].draft_text

    # 1. Düzenleme (v1): Başvuru tarihlerinin dönem başında ilan edilmesi cümlesi eklendi
    v1_text = (
        orig_text
        + " Ek sınav başvuru tarihleri akademik takvimle birlikte dönem başında Senato tarafından ilan edilir."
    )
    v1 = session.apply_edit(
        user_instruction="Ek sınav başvuru tarihlerinin dönem başında ilan edileceğini ekle.",
        new_draft_text=v1_text,
        rationale="Öğrencilerin başvuru takvimini önceden bilmesi sağlandı.",
    )
    print(f"  -> 1. Düzenleme Kaydedildi: {v1.version_label} | Eklenen Kelime: {v1.diff_stats_from_original['added_words']}")

    # 2. Düzenleme (v2): Başvuruların elektronik ortamda yapılacağı eklendi (v1 üzerine!)
    v2_text = (
        orig_text
        + " Ek sınav başvuru tarihleri akademik takvimle birlikte dönem başında Senato tarafındanResmi internet sayfasında ilan edilir ve başvurular öğrenci bilgi sistemi üzerinden elektronik ortamda alınır."
    )
    v2 = session.apply_edit(
        user_instruction="Başvuruların öğrenci bilgi sistemi üzerinden elektronik ortamda alınacağını da ekle.",
        new_draft_text=v2_text,
        rationale="Dijital başvuru usulü eklendi.",
    )
    print(f"  -> 2. Düzenleme Kaydedildi: {v2.version_label} | Eklenen Kelime: {v2.diff_stats_from_original['added_words']}")

    # -------------------------------------------------------------------------
    # TEST 3: "Beğenmedim, Bir Önceki Haline Getir" (Anlık Undo)
    # -------------------------------------------------------------------------
    print("\n" + "-" * 88)
    print("[TEST 3] 'Bu Kısmı Beğenmedim, Bir Önceki Haline Getir' (Undo Testi):")
    undo_res = session.undo()
    curr_after_undo = session.get_current_version()
    print(f"  -> Undo Durumu       : {undo_res['message']}")
    print(f"  -> Aktif Versiyon    : {curr_after_undo.version_label} ({curr_after_undo.user_instruction})")

    active_view = session.get_active_comparison_view()
    split_diff = active_view["split_diff"]
    print(f"  -> Split-Diff İstatistikleri (v0 vs {curr_after_undo.version_label}): {split_diff['stats']}")
    print(f"  -> Sağ Pencere (Şeffaf Yeşil Vurgulu HTML Özeti):\n     {split_diff['right_html'][-220:]}")

    # -------------------------------------------------------------------------
    # TEST 4: "Bu Düzenlemeyi Beğendim, Etkilenen Maddeleri de Buna Göre Düzelt"
    # -------------------------------------------------------------------------
    print("\n" + "-" * 88)
    print("[TEST 4] Domino Kuyruğu — 'Etkilenen Maddeleri de Düzelt' Ekran Geçişi:")
    sample_dependents = [
        {
            "madde_id": "madde:azami_sureler_m4",
            "mevzuat_adi": "Azami Süreler Sonunda Mezuniyet Koşullarını Sağlayamayan Lisans Öğrencileri Hakkında Uygulama Usul ve Esasları",
            "madde_no": "Madde 4",
            "iliski_tipi": "SURE_VEYA_SAYI_BAGLAR",
        },
        {
            "madde_id": "madde:azami_sureler_m6",
            "mevzuat_adi": "Azami Süreler Sonunda Mezuniyet Koşullarını Sağlayamayan Lisans Öğrencileri Hakkında Uygulama Usul ve Esasları",
            "madde_no": "Madde 6",
            "iliski_tipi": "USUL_BELIRLER",
        },
    ]
    # Bağlı madde kuyruğu, onay düğmesinin kullandığı yolla kurulur.
    session.cache_retrieval_context(
        madde_id="madde:odtu_lisans_m35",
        context_articles=[],
        impact_analysis={"direct_dependents": sample_dependents},
    )
    session.record_article_decision("ONAYLANDI")
    first_cascade_item = session.cascade_queue[session.cascade_active_pos]
    new_screen_view = session.get_active_comparison_view(neighbor_count=1)
    new_bundle = new_screen_view["document_bundle"]

    print(f"  -> Onaylanan Ana Madde : madde:odtu_lisans_m35 ({session.approved_articles['madde:odtu_lisans_m35'].version_label})")
    print(f"  -> Kuyruktaki 1. Hedef : {first_cascade_item.madde_id} ({first_cascade_item.status})")
    print(f"  -> Yeni Açılan Belge   : {new_bundle['mevzuat_adi']}")
    print(f"  -> Yeni Odak Madde     : {new_bundle['target_article']['madde_no']} ({new_bundle['target_madde_id']})")
    print(
        f"  -> Komşular            : Üst={[a['madde_no'] for a in new_bundle['previous_articles']]} | "
        f"Alt={[a['madde_no'] for a in new_bundle['next_articles']]}"
    )

    print("\n" + "=" * 88)
    print("TEMEL ALTYAPI TESTİ BAŞARIYLA TAMAMLANDI.")
    print("=" * 88)


if __name__ == "__main__":
    main()
