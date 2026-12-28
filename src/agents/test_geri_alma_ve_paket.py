"""
Gelişmiş geri alma testi: (Çoklu Adım Undo, Geri Al + Yerine Ekle, Konu Bazlı Seçici Geri Alma)
ve Birleşik Tekil Word (.docx) Onay/Red İş Akışı Doğrulama Betiği
(src/agents/test_geri_alma_ve_paket.py).
"""

from __future__ import annotations

import os as _ortam

_ortam.environ.setdefault("VARSAYILAN_KUTUPHANE", "odtu")  # sorular ve beklenen maddeler bu kütüphaneye göre yazılmıştır

import os as _os

# Bu test domino davranışını sınar; eş madde aşaması ayrı testte (test_es_madde).
_os.environ.setdefault("MEVZUAT_ES_MADDE", "0")

import sys
from pathlib import Path
from docx import Document

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.library.runtime import varsayilan_kutuphane
from src.agents.intent_locator_agent import IntentLocatorAgent
from src.agents.session_state import DraftSessionManager


def main() -> None:
    print("=" * 96)
    print("GELİŞMİŞ GERİ ALMA VE BİRLEŞİK WORD (.DOCX) İŞ AKIŞI TESTİ")
    print("=" * 96)

    session = DraftSessionManager()
    session.open_article("madde:odtu_lisans_m35")

    # v1, v2, v3, v4 oluştur
    session.apply_edit("Adım 1: Dönem başı ilan", "Metin v1 (dönem başı ilan)", "Gerekçe 1")
    session.apply_edit("Adım 2: Elektronik başvuru", "Metin v2 (dönem başı + elektronik)", "Gerekçe 2")
    session.apply_edit("Adım 3: Mazeret sınavı", "Metin v3 (dönem başı + elektronik + mazeret)", "Gerekçe 3")
    session.apply_edit("Adım 4: Komisyon onayı", "Metin v4 (dönem başı + elektronik + mazeret + komisyon)", "Gerekçe 4")

    print("\n[TEST 1 - ÇOKLU ADIM GERİ ALMA (v4 -> v2)]")
    print(f"  -> Başlangıç Versiyonu : {session.get_current_version().version_label}")
    undo_2 = session.undo(steps=2)
    print("  -> Komut: '2 düzenleme öncesine git' (steps=2)")
    print(f"  -> Sistem Mesajı       : {undo_2['message']}")
    print(f"  -> Yeni Aktif Versiyon : {session.get_current_version().version_label}")
    assert session.get_current_version().version_label == "v2"

    # Niyet Sınıflandırıcı Hızlı Kural Testleri (Çoklu Adım, Geri Al + Yerine Ekle, Seçici Geri Alma)
    print("\n" + "-" * 96)
    print("[TEST 2 - DOĞAL DİL GERİ ALMA & SEÇİCİ DEĞİŞİKLİK NİYET ÇÖZÜMLEMESİ]")
    agent = IntentLocatorAgent.__new__(IntentLocatorAgent)
    agent.corpus = varsayilan_kutuphane().doc_loader
    cls_multi = IntentLocatorAgent._fast_rule_classify_turn(
        agent,
        "2 düzenleme öncesine git",
        "madde:odtu_lisans_m35",
    )
    print(f"  1) '2 düzenleme öncesine git' -> intent={cls_multi.turn_intent.value}, undo_steps={cls_multi.undo_steps}")
    assert cls_multi.undo_steps == 2

    cls_replace = IntentLocatorAgent._fast_rule_classify_turn(
        agent,
        "Bu düzenlemeyi geri al ve onun yerine yazılı dilekçe şartını ekle",
        "madde:odtu_lisans_m35",
    )
    print(
        f"  2) 'Bu düzenlemeyi geri al ve onun yerine yazılı dilekçe şartını ekle' -> "
        f"intent={cls_replace.turn_intent.value}, undo_and_replace={cls_replace.undo_and_replace}"
    )
    assert cls_replace.undo_and_replace is True

    cls_selective = IntentLocatorAgent._fast_rule_classify_turn(
        agent,
        "Elektronik başvuru değişikliği kalsın ama dönem başı ilanla ilgili eklediğini geri al",
        "madde:odtu_lisans_m35",
    )
    print(
        f"  3) 'Elektronik başvuru değişikliği kalsın ama dönem başı ilanla ilgili eklediğini geri al' -> "
        f"intent={cls_selective.turn_intent.value}, undo_and_replace={cls_selective.undo_and_replace}"
    )
    assert cls_selective.undo_and_replace is False

    # Ana madde için "orijinal hâlini koru" kararı yoktur; istek reddedilir, çalışma bozulmaz
    print("\n" + "-" * 96)
    print("[TEST 3 - ANA MADDEDE 'ORİJİNAL HALİNİ KORU' İSTEĞİ REDDEDİLİR]")
    active_before = session.active_madde_id
    try:
        session.record_article_decision("ONAYLANMADI")
        rejected = False
    except ValueError as exc:
        rejected = True
        print(f"  -> Sistem Mesajı: {exc}")
    assert rejected and session.active_madde_id == active_before

    # Ana Madde Onay + Etkilenen Maddelerde Onay/Red + Birleşik Tekil .docx Paketi Testi
    print("\n" + "-" * 96)
    print("[TEST 4 - BİRLEŞİK TEKİL WORD (.DOCX) PAKETİ (ONAYLANAN VE ONAYLANMAYAN ALT MADDELERLE)]")
    session.open_article("madde:odtu_lisans_m35")
    session.cache_retrieval_context(
        madde_id="madde:odtu_lisans_m35",
        context_articles=[],
        impact_analysis={
            "impact_score": 86,
            "risk_level": "KRITIK",
            "direct_dependents": [
                {
                    "madde_id": "madde:azami_sureler_m4",
                    "mevzuat_adi": "Azami Süreler Sonunda Mezuniyet Koşullarını Sağlayamayan Lisans Öğrencileri Hakkında Uygulama Usul ve Esasları",
                    "madde_no": "Madde 4",
                    "iliski_tipi": "DAYANAK_ALIR",
                },
                {
                    "madde_id": "madde:azami_sureler_m1",
                    "mevzuat_adi": "Azami Süreler Sonunda Mezuniyet Koşullarını Sağlayamayan Lisans Öğrencileri Hakkında Uygulama Usul ve Esasları",
                    "madde_no": "Madde 1",
                    "iliski_tipi": "USUL_BELIRLER",
                },
            ],
        },
    )
    session.apply_edit(
        "Başvuru tarihleri dönem başında ilan edilir.",
        "(1) Azami öğrenim süreleri sonunda mezun olamayan öğrencilere iki ek sınav hakkı verilir. Başvuru tarihleri dönem başında ilan edilir.",
        "Başvuru takvimi şeffaflaştırılmıştır.",
    )

    # 1. Ana maddeyi onayla
    res_p = session.record_article_decision("ONAYLANDI")
    print(f"  1) Ana Madde Onaylandı -> {res_p['message']}")

    # 2. İlk etkilenen alt maddeyi aç, düzenle ve ONAYLA
    session.open_article("madde:azami_sureler_m4")
    session.apply_edit(
        "İntibak v1",
        "(1) Azami öğrenim süreleri sonunda mezuniyet koşullarını sağlayamayan öğrencilere iki ek sınav hakkı verilir ve tarihler dönem başında ilan edilir.",
        "Üst yönetmelik değişikliğine uyum sağlanmıştır.",
    )
    res_sub1 = session.record_article_decision("ONAYLANDI")
    print(f"  2) Alt Madde 1 (madde:azami_sureler_m4) ONAYLANDI -> Kalan: {res_sub1['remaining_count']}")

    # 3. İkinci etkilenen alt maddeyi aç, düzenle ama ONAYLAMA (Orijinal Halini Koru)
    session.open_article("madde:azami_sureler_m1")
    session.apply_edit(
        "İntibak v1",
        "(1) Önerilen ama komisyonca reddedilecek alt madde taslağı.",
        "İntibak önerisi.",
    )
    res_sub2 = session.record_article_decision("ONAYLANMADI")
    print(f"  3) Alt Madde 2 (madde:azami_sureler_m1) ONAYLANMADI -> Tüm Liste Tamamlandı mı?: {res_sub2['all_completed']}")
    print(f"  4) Üretilen Tekil Birleşik Word Dosyası: {res_sub2['consolidated_docx_path']}")

    session.ensure_exports()  # Word/PDF çıktıları indirme anında üretilir
    doc = Document(session.consolidated_docx_path)
    rows_count = len(doc.tables[0].rows)
    row3_col2_text = doc.tables[0].rows[3].cells[1].text
    print(f"  5) Birleşik Word Tablosu Satır Sayısı: {rows_count} (1 Başlık + 1 Ana Madde + 2 Alt Madde)")
    print(f"  6) Onaylanmayan Alt Maddenin Word Kaydı: \"{row3_col2_text.splitlines()[0]}\"")

    assert res_sub2["all_completed"] is True
    assert rows_count == 4
    assert "ONAYLANMADI" in row3_col2_text

    print("\n" + "=" * 96)
    print("GELİŞMİŞ GERİ ALMA VE BİRLEŞİK .DOCX İŞ AKIŞI BAŞARIYLA DOĞRULANDI.")
    print("=" * 96)


if __name__ == "__main__":
    main()
