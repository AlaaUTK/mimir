"""
Tam mevzuat kontrolü (src/agents/orchestrator/full_check.py).

Kabul edilen değişikliklerin bütün mevzuat ağıyla karşılaştırılması: üst norm uyumu, değişiklikler
arası tutarlılık, LLM son incelemesi, geçici madde önerisi, belge önizlemesi ve Senato özeti.
"""

from __future__ import annotations

import logging
import re
from pathlib import Path
import time
from typing import Any, Dict, List, Optional

from src.agents.cascade_triage_agent import quantities
from src.agents.final_check import run_final_review
from src.library.profil import kisalt, profil
from src.utils.diff_engine import generate_split_diff_html, get_diff_statistics
from src.utils.docx_exporter import export_full_modified_document_docx
from src.utils.pdf_exporter import export_comparison_pdf, export_document_pdf

logger = logging.getLogger(__name__)


def _quantities(text: str) -> set:
    """Metindeki "15 gün", "iki yarıyıl" gibi süre/sayı ifadelerini normalize küme olarak döndürür."""
    return quantities(text)


def _changed_quantities(old_text: str, new_text: str) -> tuple:
    old_q, new_q = _quantities(old_text), _quantities(new_text)
    return old_q - new_q, new_q - old_q


class FullCheckMixin:
    """`StatefulMevzuatOrchestrator`'ın tam mevzuat kontrolü metotları."""

    @staticmethod
    def _uyum_durumu(dec: Dict[str, Any], ust_madde_id: Optional[str] = None) -> Dict[str, str]:
        """
        Bir değişikliğin üst norm uyum durumu, o metnin gerçekten geçtiği Kırmızı Duvar denetiminin
        sonucudur. Orijinal metni korunan maddeler değişmediği
        için uyumlu kabul edilir; hiç denetlenmemiş metinler açıkça "denetlenmedi" diye gösterilir.
        """
        if dec.get("decision") not in ("ONAYLANDI", "TASLAK_ACIK"):
            return {"kod": "UYUMLU", "etiket": "Değişiklik yok (yürürlükteki metin korundu)"}
        level = dec.get("conflict_level") or "YOK"
        violated = dec.get("ihlal_edilen_ust_norm_id")
        if level == "BLOKLAYICI_KIRMIZI_DUVAR":
            if ust_madde_id and violated and violated != ust_madde_id:
                return {"kod": "IHLAL_BASKA_NORM", "etiket": f"Bu üst normla ilgili ihlal yok; ihlal: {violated}"}
            return {"kod": "IHLAL", "etiket": "İHLAL (Kırmızı Duvar denetimi aykırılık buldu)"}
        if not dec.get("audited"):
            return {"kod": "DENETLENMEDI", "etiket": "DENETLENMEDİ (bu metin üst norm denetiminden geçmedi)"}
        if level == "UYARI_DUZENLEME_GEREKLI":
            return {"kod": "UYARI", "etiket": "UYARI (denetim düzenleme önerdi)"}
        return {"kod": "UYUMLU", "etiket": "UYUMLU (üst norm denetiminden geçti)"}

    def _run_final_review(
        self, approved_items: List[Dict[str, Any]], upper_norm_relations: List[Dict[str, Any]]
    ) -> Dict[str, Any]:
        """Son kontrolün yeni denetimleri (src/agents/final_check.py). Hata olursa kontrolü durdurmaz."""
        changed = []
        for it in approved_items:
            if it["madde_id"].endswith("_intibak_gm") or (it["final_text"] or "").strip() == (it["original_text"] or "").strip():
                continue
            art = self.session.doc_loader.get_article(it["madde_id"]) or {}
            changed.append({
                "madde_id": it["madde_id"],
                "mevzuat_id": art.get("mevzuat_id", ""),
                "etiket": f"{kisalt(it['mevzuat_adi'], self.session.doc_loader)} {it['madde_no']}".strip(),
                "madde_no": it["madde_no"],
                "karar": it["decision"],
                "original_text": it["original_text"],
                "final_text": it["final_text"],
            })
        uppers: Dict[str, List[Dict[str, Any]]] = {}
        for u in upper_norm_relations:
            uppers.setdefault(u["kaynak_madde_id"], []).append({
                "etiket": f"{kisalt(u.get('ust_mevzuat_adi', ''), self.session.doc_loader)} {u.get('ust_madde_no', '')}".strip(),
                "metin": u.get("ust_tam_metin", ""),
            })
        if not changed:
            return {"bozuk_atiflar": [], "ilgili_maddeler": [], "madde_degerlendirmeleri": [], "tutarlilik_bulgulari": [],
                    "genel_degerlendirme": "", "llm_durumu": "YAPILMADI", "aday_sayisi": 0, "sorun_sayisi": 0, "sure_sn": 0.0}
        try:
            return run_final_review(
                changed, uppers, self.session.doc_loader, self.local_graph_edges,
                retriever=self.retriever, llm_client=self.llm_client,
                # Eş madde olarak önerilip kararı verilen ve kuyruktaki maddeler "ilgili madde" uyarısı olarak tekrar çıkmaz
                # Son kontrolde "Kalsın" denen maddeler de tekrar önerilmez
                exclude_ids={q.madde_id for q in self.session.cascade_queue} | set(self.session.review_kept),
            )
        except Exception as exc:  # noqa: BLE001 - yeni denetim eski raporu bozmasın
            logger.exception("Son kontrol denetimleri çalıştırılamadı: %s", exc)
            return {"bozuk_atiflar": [], "ilgili_maddeler": [], "madde_degerlendirmeleri": [], "tutarlilik_bulgulari": [],
                    "genel_degerlendirme": "", "llm_durumu": "HATA", "aday_sayisi": 0, "sorun_sayisi": 0, "sure_sn": 0.0}

    def run_full_legislation_check(self, reuse_final_review: bool = False) -> Dict[str, Any]:
        """
        Kabul edilen tüm değişiklikleri (`package_decisions` + varsa açık taslak) bütün mevzuat ağıyla
        karşılaştırır ve genel mevzuat uyumluluk raporu üretir.

        reuse_final_review=True: önceki raporun LLM son incelemesi (final_review) yeniden kullanılır.
        Geçici madde onayında kullanılır: geçici madde son incelemeye girmediği için sonuç değişmez;
        bu yüzden LLM çağrısı tekrarlanmaz.
        """
        t_start = time.perf_counter()
        decisions_map: Dict[str, Dict[str, Any]] = dict(self.session.package_decisions)

        # Henüz onaylanmamış ama üzerinde değişiklik yapılmış aktif madde varsa onu da rapora dahil et
        active_id = self.session.active_madde_id
        if active_id and active_id not in decisions_map and active_id in self.session.version_stacks:
            stack = self.session.version_stacks[active_id]
            curr_idx = self.session.active_version_index.get(active_id, 0)
            if curr_idx > 0 and len(stack) > 1:
                doc_info = self.session.doc_loader.get_article(active_id) or {}
                decisions_map[active_id] = {
                    "madde_id": active_id,
                    "mevzuat_adi": doc_info.get("mevzuat_adi", ""),
                    "madde_no": doc_info.get("madde_no", ""),
                    "madde_basligi": doc_info.get("madde_basligi", ""),
                    "is_primary": active_id == self.session.primary_madde_id,
                    "iliski_tipi": "ANA_HEDEF_MADDE",
                    "decision": "TASLAK_ACIK",
                    "original_text": stack[0].draft_text,
                    "proposed_text": stack[curr_idx].draft_text,
                    "rationale": stack[curr_idx].rationale,
                    "conflict_level": stack[curr_idx].conflict_level,
                    "audit_gerekce": stack[curr_idx].audit_gerekce,
                    "ihlal_edilen_ust_norm_id": stack[curr_idx].ihlal_edilen_ust_norm_id,
                    "audited": stack[curr_idx].audited,
                }

        comparison_items: List[Dict[str, Any]] = []
        upper_norm_relations: List[Dict[str, Any]] = []
        cross_check_warnings: List[Dict[str, Any]] = []

        # Onaylanmamış açık taslak "kabul edilen değişiklik" sayılmaz; ayrı sayılır.
        approved_count = 0
        open_draft_count = 0
        rejected_count = 0
        audit_problem_items: List[str] = []  # ihlal/uyarı/denetlenmemiş değişiklikler

        for m_id, dec in decisions_map.items():
            decision_status = dec.get("decision", "ONAYLANDI")
            if decision_status == "ONAYLANDI":
                approved_count += 1
            elif decision_status == "TASLAK_ACIK":
                open_draft_count += 1
            else:
                rejected_count += 1
            item_uyum = self._uyum_durumu(dec)
            if decision_status in ("ONAYLANDI", "TASLAK_ACIK") and item_uyum["kod"] != "UYUMLU":
                audit_problem_items.append(
                    f"{dec.get('mevzuat_adi', '')} {dec.get('madde_no', '')}: {item_uyum['etiket']}"
                )

            orig_txt = dec.get("original_text", "")
            final_txt = (
                dec.get("proposed_text", "")
                if decision_status in ("ONAYLANDI", "TASLAK_ACIK")
                else orig_txt
            )
            split_diff = generate_split_diff_html(orig_txt, final_txt)
            diff_stats = get_diff_statistics(orig_txt, final_txt)
            doc_info = self.session.doc_loader.get_article(m_id) or {}

            # Bu maddenin dayandığı üst normları bul
            uppers_for_item: List[Dict[str, Any]] = []
            for e in self.session.doc_loader.graph.out_edges(m_id):
                up_id = e["hedef_madde_id"]
                up_art = self.session.doc_loader.get_article(up_id) or {}
                uyum = self._uyum_durumu(dec, up_id)
                up_entry = {
                    "ust_madde_id": up_id,
                    "ust_mevzuat_adi": up_art.get("mevzuat_adi", ""),
                    "ust_madde_no": up_art.get("madde_no", ""),
                    "ust_madde_basligi": up_art.get("madde_basligi", ""),
                    "ust_tam_metin": up_art.get("tam_metin", ""),
                    "ust_norm_seviyesi": up_art.get("norm_seviyesi", 1),
                    "iliski_tipi": e.get("iliski_tipi", "DAYANAK_ALIR"),
                    "uyum_durumu": uyum["etiket"],
                    "uyum_kodu": uyum["kod"],
                }
                uppers_for_item.append(up_entry)
                upper_norm_relations.append(
                    {
                        "kaynak_madde_id": m_id,
                        "kaynak_etiket": f"{dec.get('mevzuat_adi', '')} — {dec.get('madde_no', '')}",
                        **up_entry,
                    }
                )

            # Bu maddeye bağlı alt maddelerin durumunu kontrol et
            dependents_for_item: List[Dict[str, Any]] = []
            for e in self.session.doc_loader.graph.in_edges(m_id):
                dep_id = e["kaynak_madde_id"]
                dep_art = self.session.doc_loader.get_article(dep_id) or {}
                dep_orig_txt = dep_art.get("tam_metin", "")
                dep_dec = decisions_map.get(dep_id)
                if dep_dec and dep_dec.get("decision") == "ONAYLANDI":
                    dep_status = "UYUMLAŞTIRILDI VE ONAYLANDI"
                    dep_ok = True
                    dep_curr_txt = dep_dec.get("proposed_text", dep_orig_txt)
                elif dep_dec and dep_dec.get("decision") == "ONAYLANMADI":
                    dep_status = "ORİJİNAL METİN KORUNDU (ONAYLANMADI)"
                    dep_ok = False
                    dep_curr_txt = dep_orig_txt
                    if decision_status in ("ONAYLANDI", "TASLAK_ACIK"):
                        cross_check_warnings.append(
                            {
                                "ust_madde_id": m_id,
                                "ust_etiket": f"{dec.get('mevzuat_adi', '')} — {dec.get('madde_no', '')}",
                                "ust_right_diff_html": split_diff["right_html"],
                                "alt_madde_id": dep_id,
                                "alt_mevzuat_adi": dep_art.get("mevzuat_adi", ""),
                                "alt_madde_no": dep_art.get("madde_no", ""),
                                "alt_madde_basligi": dep_art.get("madde_basligi", ""),
                                "alt_mevcut_metin": dep_orig_txt,
                                "uyari_tipi": "ONAYLANMAYAN_ALT_MADDE",
                                # Ön elemede "değişiklik gerekmiyor" denip otomatik korunduysa gerekçesiyle gösterilir
                                "otomatik": bool(dep_dec.get("otomatik")),
                                "gerekce": dep_dec.get("rationale", "") if dep_dec.get("otomatik") else "",
                                "aciklama": (
                                    f"Üst norm konumundaki '{dec.get('mevzuat_adi', '')} {dec.get('madde_no', '')}' maddesinde "
                                    f"değişiklik kabul edildi ancak ona bağlı '{dep_art.get('mevzuat_adi', '')} {dep_art.get('madde_no', '')}' "
                                    f"maddesinde orijinal metin korundu. İki metin arasında uygulama farkı oluşmaması için kontrol edilmesi önerilir."
                                ),
                            }
                        )
                else:
                    dep_status = "HENÜZ İNCELENMEDİ (BEKLİYOR)"
                    dep_ok = False
                    dep_curr_txt = dep_orig_txt
                    if decision_status in ("ONAYLANDI", "TASLAK_ACIK"):
                        cross_check_warnings.append(
                            {
                                "ust_madde_id": m_id,
                                "ust_etiket": f"{dec.get('mevzuat_adi', '')} — {dec.get('madde_no', '')}",
                                "ust_right_diff_html": split_diff["right_html"],
                                "alt_madde_id": dep_id,
                                "alt_mevzuat_adi": dep_art.get("mevzuat_adi", ""),
                                "alt_madde_no": dep_art.get("madde_no", ""),
                                "alt_madde_basligi": dep_art.get("madde_basligi", ""),
                                "alt_mevcut_metin": dep_orig_txt,
                                "uyari_tipi": "BEKLEYEN_ALT_MADDE",
                                "aciklama": (
                                    f"'{dec.get('mevzuat_adi', '')} {dec.get('madde_no', '')}' maddesine bağlı olan "
                                    f"'{dep_art.get('mevzuat_adi', '')} {dep_art.get('madde_no', '')}' maddesi henüz bu değişikliğe göre uyarlanmadı."
                                ),
                            }
                        )
                dependents_for_item.append(
                    {
                        "alt_madde_id": dep_id,
                        "alt_mevzuat_adi": dep_art.get("mevzuat_adi", ""),
                        "alt_madde_no": dep_art.get("madde_no", ""),
                        "alt_madde_basligi": dep_art.get("madde_basligi", ""),
                        "alt_mevcut_metin": dep_curr_txt,
                        "iliski_tipi": e.get("iliski_tipi", "DAYANAK_ALIR"),
                        "durum": dep_status,
                        "is_harmonized": dep_ok,
                    }
                )

            comparison_items.append(
                {
                    "madde_id": m_id,
                    "mevzuat_adi": dec.get("mevzuat_adi") or doc_info.get("mevzuat_adi", ""),
                    "norm_turu": doc_info.get("norm_turu", "Mevzuat"),
                    "norm_seviyesi": doc_info.get("norm_seviyesi", 4),
                    "madde_no": dec.get("madde_no") or doc_info.get("madde_no", ""),
                    "madde_basligi": dec.get("madde_basligi") or doc_info.get("madde_basligi", ""),
                    "is_primary": bool(dec.get("is_primary")),
                    "decision": decision_status,
                    "rationale": dec.get("rationale", ""),
                    "original_text": orig_txt,
                    "final_text": final_txt,
                    "left_diff_html": split_diff["left_html"],
                    "right_diff_html": split_diff["right_html"],
                    "added_words": diff_stats["added_words"],
                    "removed_words": diff_stats["removed_words"],
                    "upper_norms": uppers_for_item,
                    "dependents": dependents_for_item,
                    "uyum_durumu": self._uyum_durumu(dec)["etiket"],
                    "uyum_kodu": self._uyum_durumu(dec)["kod"],
                    "denetim_gerekcesi": dec.get("audit_gerekce", ""),
                }
            )

        # 2. Kabul Edilen Değişikliklerin Kendi Arasındaki Tutarlılık Analizi
        approved_items = [
            it for it in comparison_items if it["decision"] in ("ONAYLANDI", "TASLAK_ACIK")
        ]
        consistency_notes: List[str] = []
        consistency_status = "TUTARLI"
        if len(approved_items) >= 2:
            primary_item = next((it for it in approved_items if it["is_primary"]), approved_items[0])
            p_low = primary_item["final_text"].lower()
            sub_items = [it for it in approved_items if it["madde_id"] != primary_item["madde_id"]]

            # Elektronik ortam vs yazılı dilekçe kontrolü
            if "elektronik ortam" in p_low:
                for s_it in sub_items:
                    if "yazılı dilekçe" in s_it["final_text"].lower() and "elektronik" not in s_it["final_text"].lower():
                        consistency_status = "TERIM_FARKLILIGI_UYARISI"
                        consistency_notes.append(
                            f"Ana maddede ({primary_item['mevzuat_adi']} {primary_item['madde_no']}) 'elektronik ortam' usulü kabul edilmişken, "
                            f"alt maddede ({s_it['mevzuat_adi']} {s_it['madde_no']}) yalnızca 'yazılı dilekçe' ifadesi yer almaktadır."
                        )
            elif "yazılı dilekçe" in p_low:
                for s_it in sub_items:
                    if "elektronik ortam" in s_it["final_text"].lower() and "yazılı" not in s_it["final_text"].lower():
                        consistency_status = "TERIM_FARKLILIGI_UYARISI"
                        consistency_notes.append(
                            f"Ana maddede ({primary_item['mevzuat_adi']} {primary_item['madde_no']}) 'yazılı dilekçe' usulü kabul edilmişken, "
                            f"alt maddede ({s_it['mevzuat_adi']} {s_it['madde_no']}) 'elektronik ortam' ifadesi yer almaktadır."
                        )

            # Ana maddede değiştirilen süre/sayı ifadeleri (örn. "15 gün" -> "30 gün") alt maddelerde
            # eski değeriyle kalmışsa uyar.
            removed_vals, added_vals = _changed_quantities(
                primary_item["original_text"], primary_item["final_text"]
            )
            if removed_vals and added_vals:
                for s_it in sub_items:
                    stale = sorted(v for v in removed_vals if v in _quantities(s_it["final_text"]))
                    if stale:
                        consistency_status = "TERIM_FARKLILIGI_UYARISI"
                        consistency_notes.append(
                            f"Ana maddede ({primary_item['mevzuat_adi']} {primary_item['madde_no']}) "
                            f"{', '.join(sorted(removed_vals))} ifadesi {', '.join(sorted(added_vals))} olarak değiştirildi; "
                            f"alt maddede ({s_it['mevzuat_adi']} {s_it['madde_no']}) hâlâ {', '.join(stale)} geçiyor."
                        )

        if not consistency_notes:
            if len(approved_items) >= 2:
                consistency_notes.append(
                    f"Kabul edilen {len(approved_items)} madde değişikliği arasında otomatik kontrollerde "
                    "(süre/sayı ifadeleri ve başvuru usulü terimleri) bir farklılık bulunmadı. "
                    "Bu kontrol hukuki incelemenin yerini tutmaz."
                )
            elif len(approved_items) == 1:
                one = approved_items[0]
                consistency_notes.append(
                    f"'{one['mevzuat_adi']} — {one['madde_no']}' değişikliği için üst norm denetimi sonucu: "
                    f"{one['uyum_durumu']}."
                )

        # 2b. Son kontrol: bozuk fıkra/bent atıfları (kural), atıfı olmayan ilgili maddeler
        # (anlamsal arama) ve değişen maddelerin SON metinlerinin LLM ile birlikte denetimi.
        # Güncel olmayan (son kontrol düzeltmesinden önceki) raporun LLM incelemesi yeniden kullanılmaz
        reuse_final_review = reuse_final_review and not self.session.full_check_stale
        previous_review = (self.session.full_check_report or {}).get("final_review") if reuse_final_review else None
        final_review = previous_review or self._run_final_review(approved_items, upper_norm_relations)
        for v in final_review.get("madde_degerlendirmeleri", []):
            if v["kod"] != "UYUMLU":
                label = "üst norma aykırılık şüphesi" if v["kod"] == "IHLAL" else "son kontrol uyarısı"
                audit_problem_items.append(f"{v['etiket']}: {label} ({v['gerekce']})")

        # 3. Otomatik Geçici Madde (İntibak Hükmü) Önerisi Hazırla
        primary_id = self.session.primary_madde_id or (
            comparison_items[0]["madde_id"] if comparison_items else None
        )
        if not primary_id:
            raise ValueError("Kontrol edilecek bir değişiklik yok. Önce masada bir madde düzenleyin.")
        primary_art_info = self.session.doc_loader.get_article(primary_id) or {}
        primary_mev_id = primary_art_info.get("mevzuat_id") or ""
        primary_full_doc = self.session.doc_loader.get_full_document(primary_mev_id) or {}
        primary_mev_adi = primary_full_doc.get("mevzuat_adi") or primary_art_info.get("mevzuat_adi") or "İlgili Yönetmelik"
        primary_madde_no = primary_art_info.get("madde_no") or "İlgili Madde"

        existing_gm_count = sum(
            1
            for m in (primary_full_doc.get("maddeler") or [])
            if "geçici madde" in str(m.get("madde_no", "")).lower()
        )
        next_gm_no = f"Geçici Madde {existing_gm_count + 1}"
        gm_decision_key = f"madde:{primary_mev_id.split(':')[-1]}_intibak_gm"
        existing_gm_dec = self.session.package_decisions.get(gm_decision_key)

        default_gm_text = (
            f"(1) Bu {primary_art_info.get('norm_turu', 'Mevzuat')}in {primary_madde_no} hükmünde yapılan "
            f"değişikliklerin yürürlüğe girdiği tarihten önce ilgili programa kayıtlı olan öğrenciler hakkında, "
            f"öğrencinin lehine olan hükümler saklı kalmak kaydıyla bu değişiklik hükümleri uygulanır.\n"
            f"(2) Değişikliğin yürürlüğe girdiği eğitim-öğretim yarıyılında başlatılmış olan başvuru, sınav ve "
            f"değerlendirme süreçleri, öğrencilerin kazanılmış hakları korunacak şekilde ilgili yönetim kurulu "
            f"kararıyla sonuçlandırılır."
        )
        default_gm_rationale = (
            f"{primary_mev_adi} — {primary_madde_no} kapsamında yapılan düzenlemenin mevcut kayıtlı "
            f"öğrencilerde hak kaybına yol açmaması ve geçiş sürecinin hukuki güvenlik ilkesine uygun "
            f"yürütülmesi amacıyla intibak hükmü olarak hazırlanmıştır."
        )
        transitional_proposal = {
            "madde_id": gm_decision_key,
            "mevzuat_id": primary_mev_id,
            "mevzuat_adi": primary_mev_adi,
            "gecici_madde_no": existing_gm_dec["madde_no"] if existing_gm_dec else next_gm_no,
            "proposed_text": existing_gm_dec["proposed_text"] if existing_gm_dec else default_gm_text,
            "rationale": existing_gm_dec["rationale"] if existing_gm_dec else default_gm_rationale,
            "is_approved": bool(existing_gm_dec and existing_gm_dec.get("decision") == "ONAYLANDI"),
        }

        # 4. Değişikliklerin İşlendiği Tam Belge Son Hali Önizlemesi (Belge Bazlı)
        modified_mevzuat_ids: List[str] = []
        for m_id in decisions_map:
            if m_id.endswith("_intibak_gm"):
                continue
            art_info = self.session.doc_loader.get_article(m_id)
            mev_id = art_info.get("mevzuat_id") if art_info else None
            if mev_id and mev_id not in modified_mevzuat_ids:
                modified_mevzuat_ids.append(mev_id)

        modified_documents_preview: List[Dict[str, Any]] = []
        export_bundles: List[Dict[str, Any]] = []  # tam madde listeli kopyalar (karşılaştırma cetveli için)
        for mev_id in modified_mevzuat_ids:
            full_doc = self.session.doc_loader.get_full_document(mev_id)
            if not full_doc:
                continue
            merged_articles: List[Dict[str, Any]] = []
            modified_count_in_doc = 0
            for orig_art in full_doc.get("maddeler", []):
                art_id = orig_art["madde_id"]
                dec = decisions_map.get(art_id)
                if dec and dec.get("decision") in ("ONAYLANDI", "TASLAK_ACIK"):
                    modified_count_in_doc += 1
                    s_diff = generate_split_diff_html(dec["original_text"], dec["proposed_text"])
                    d_stats = get_diff_statistics(dec["original_text"], dec["proposed_text"])
                    merged_articles.append(
                        {
                            "madde_id": art_id,
                            "bolum": orig_art.get("bolum", ""),
                            "madde_no": orig_art.get("madde_no", ""),
                            "madde_basligi": orig_art.get("madde_basligi", ""),
                            "original_text": orig_art.get("tam_metin", ""),
                            "tam_metin": dec["proposed_text"],
                            "rendered_html": s_diff["right_html"],
                            "is_modified": True,
                            "rationale": dec.get("rationale", ""),
                            "decision": dec.get("decision"),
                            "is_new_transitional": False,
                            "added_words": d_stats["added_words"],
                            "removed_words": d_stats["removed_words"],
                        }
                    )
                else:
                    merged_articles.append(
                        {
                            "madde_id": art_id,
                            "bolum": orig_art.get("bolum", ""),
                            "madde_no": orig_art.get("madde_no", ""),
                            "madde_basligi": orig_art.get("madde_basligi", ""),
                            "original_text": orig_art.get("tam_metin", ""),
                            "tam_metin": orig_art.get("tam_metin", ""),
                            "rendered_html": "",
                            "is_modified": False,
                            "is_new_transitional": False,
                            "added_words": 0,
                            "removed_words": 0,
                        }
                    )

            # Eğer bu belge için onaylanmış bir Geçici Madde (İntibak Hükmü) varsa belgenin sonuna ekle
            doc_gm_key = f"madde:{mev_id.split(':')[-1]}_intibak_gm"
            if doc_gm_key in decisions_map and decisions_map[doc_gm_key].get("decision") == "ONAYLANDI":
                gm_dec = decisions_map[doc_gm_key]
                modified_count_in_doc += 1
                merged_articles.append(
                    {
                        "madde_id": doc_gm_key,
                        "bolum": "GEÇİŞ VE İNTİBAK HÜKÜMLERİ",
                        "madde_no": gm_dec.get("madde_no", "Geçici Madde"),
                        "madde_basligi": gm_dec.get("madde_basligi", "İntibak ve Geçiş Hükmü"),
                        "original_text": "",
                        "tam_metin": gm_dec.get("proposed_text", ""),
                        "rendered_html": "",
                        "is_modified": True,
                        "is_new_transitional": True,
                        "is_transitional": True,
                        "added_words": len((gm_dec.get("proposed_text") or "").split()),
                        "removed_words": 0,
                        "rationale": gm_dec.get("rationale", ""),
                        "decision": gm_dec.get("decision"),
                    }
                )

            doc_preview_entry = {
                "mevzuat_id": mev_id,
                "mevzuat_adi": full_doc["mevzuat_adi"],
                "norm_turu": full_doc["norm_turu"],
                "norm_seviyesi": full_doc["norm_seviyesi"],
                "total_articles": len(merged_articles),
                "modified_articles_count": modified_count_in_doc,
                "modified_count": modified_count_in_doc,
                "maddeler": merged_articles,
                "articles": merged_articles,
            }
            export_bundles.append(dict(doc_preview_entry))
            doc_slug = mev_id.split(":")[-1]
            full_docx_path = export_full_modified_document_docx(
                doc_preview_entry,
                output_filename=self.session.export_filename(
                    f"kontrol_tam_belge_{doc_slug}", ".docx"
                ),
                output_dir=self.session.exports_dir,
            )
            updated_pdf_path = self.session._safe_pdf(
                export_document_pdf,
                doc_preview_entry,
                output_filename=self.session.export_filename(f"kontrol_guncel_metin_{doc_slug}", ".pdf"),
                output_dir=self.session.exports_dir,
            )
            doc_preview_entry["full_docx_filename"] = (
                Path(full_docx_path).name if full_docx_path else None
            )
            doc_preview_entry["updated_pdf_filename"] = (
                Path(updated_pdf_path).name if updated_pdf_path else None
            )
            # Word/PDF tam belgeden üretildi; raporda (proje dosyasına ve her ekran yenilemesine giden)
            # yalnızca değişen maddeler tutulur. Böylece proje dosyası küçük kalır.
            doc_preview_entry["maddeler"] = [m for m in merged_articles if m.get("is_modified")]
            doc_preview_entry.pop("articles", None)
            modified_documents_preview.append(doc_preview_entry)

        total_docs_in_db = len(self.session.doc_loader.documents_by_id)
        total_articles_in_db = len(self.session.doc_loader.article_index_map)
        overall_status = (
            "TAM_UYUMLU"
            if (
                not cross_check_warnings and consistency_status == "TUTARLI" and not audit_problem_items
                and not final_review.get("sorun_sayisi")
            )
            else "INCELEME_ONERILEN_MADDELER_VAR"
        )

        # 5. Resmi Senato Sunum Özeti ve Genel Gerekçe (Sekme 4)
        unique_uppers: List[str] = []
        for u in upper_norm_relations:
            u_label = f"{u.get('ust_mevzuat_adi', '')} — {u.get('ust_madde_no', '')}".strip(" —")
            if u_label and u_label not in unique_uppers:
                unique_uppers.append(u_label)
        if not unique_uppers:
            unique_uppers.append("Atıf grafında kayıtlı üst norm bağlantısı yok")

        senate_articles_summary = []
        for item in comparison_items:
            senate_articles_summary.append(
                {
                    "mevzuat_adi": item["mevzuat_adi"],
                    "madde_no": item["madde_no"],
                    "madde_basligi": item["madde_basligi"],
                    "decision": item["decision"],
                    "rationale": item.get("rationale") or "Hizmet ve mevzuat uyumu gereği düzenlenmiştir.",
                }
            )

        mod_doc_names = [d["mevzuat_adi"] for d in modified_documents_preview]
        gm_approved = bool(transitional_proposal and transitional_proposal.get("is_approved"))
        gm_note = (
            f"Ayrıca mevcut kayıtlı öğrencilerin kazanılmış haklarının korunması amacıyla "
            f"{transitional_proposal['mevzuat_adi']} bünyesine '{transitional_proposal['gecici_madde_no']}' "
            f"(İntibak Hükmü) eklenmiştir."
            if gm_approved
            else "Geçiş dönemine ilişkin intibak hükmü komisyon değerlendirmesine sunulmuştur."
        )

        kurum_adi = profil(self.session.doc_loader).get("ad") or ""
        senate_summary = {
            "baslik": (f"{kurum_adi.replace('i', 'İ').upper()} " if kurum_adi else "") + "MEVZUAT DEĞİŞİKLİK TASLAĞI VE GENEL GEREKÇE",
            "tarih": time.strftime("%d.%m.%Y"),
            "konu": (
                f"{', '.join(mod_doc_names) if mod_doc_names else 'İlgili mevzuat'} "
                f"kapsamında hazırlanan {approved_count} maddelik değişiklik ve alt norm intibak paketi"
                + (f" (ayrıca {open_draft_count} madde onaylanmamış taslak hâlindedir)" if open_draft_count else "")
                + "."
            ),
            "dayanak_ust_normlar": unique_uppers,
            "degisen_belgeler": [
                {
                    "mevzuat_adi": d["mevzuat_adi"],
                    "norm_turu": d["norm_turu"],
                    "modified_count": d["modified_count"],
                }
                for d in modified_documents_preview
            ],
            "genel_gerekce": (
                f"Kurum mevzuatının güncellenmesi ihtiyacı doğrultusunda; "
                f"{', '.join(mod_doc_names) if mod_doc_names else 'ilgili mevzuat'} üzerinde toplam "
                f"{approved_count} madde değişikliği kabul edilmiş, {rejected_count} alt maddede ise mevcut "
                f"yürürlükteki metnin korunması kararlaştırılmıştır. "
                + (
                    f"{open_draft_count} madde üzerindeki taslak henüz onaylanmamış olup bu pakete dahil değildir. "
                    if open_draft_count
                    else ""
                )
                + (
                    # "Aşan husus bulunmamaktadır" beyanı yalnızca her metin gerçekten denetlenip
                    # uyumlu bulunduysa yazılır; aksi hâlde sorunlu maddeler açıkça belirtilir.
                    f"Değişiklik metinleri {'; '.join(unique_uppers)} hükümlerine uygunluk açısından "
                    f"otomatik üst norm denetiminden geçirilmiş ve emredici sınırları aşan bir husus tespit edilmemiştir. "
                    if not audit_problem_items
                    else "Otomatik üst norm denetiminde şu maddeler için inceleme gerekmektedir: "
                    + "; ".join(audit_problem_items)
                    + ". "
                )
                + gm_note
            ),
            "madde_kararlari": senate_articles_summary,
            "uyumluluk_durumu": overall_status,
            "gecici_madde_eklendi": gm_approved,
        }

        total_ms = round((time.perf_counter() - t_start) * 1000, 2)

        report = {
            "overall_status": overall_status,
            "total_documents_scanned": total_docs_in_db,
            "total_articles_scanned": total_articles_in_db,
            "total_graph_edges_scanned": len(self.local_graph_edges),
            "total_processed_articles": len(comparison_items),
            "approved_changes_count": approved_count,
            "open_draft_count": open_draft_count,
            "rejected_changes_count": rejected_count,
            "audit_problem_items": audit_problem_items,
            "internal_consistency_status": consistency_status,
            "internal_consistency_notes": consistency_notes,
            "comparison_items": comparison_items,
            "upper_norm_relations": upper_norm_relations,
            "cross_check_warnings": cross_check_warnings,
            "final_review": final_review,
            "transitional_article_proposal": transitional_proposal,
            "modified_documents_preview": modified_documents_preview,
            "senate_summary": senate_summary,
            "latency_ms": total_ms,
        }
        cetvel_path = (
            self.session._safe_pdf(
                export_comparison_pdf,
                export_bundles,
                output_filename=self.session.export_filename("kontrol_karsilastirma_cetveli", ".pdf"),
                output_dir=self.session.exports_dir,
            )
            if modified_documents_preview
            else None
        )
        report["comparison_pdf_filename"] = Path(cetvel_path).name if cetvel_path else None
        self.session.full_check_report = report
        self.session.full_check_stale = False
        return report
