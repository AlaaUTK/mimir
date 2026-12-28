"""
Word / PDF çıktıları (src/agents/session/exports.py).

Birleşik değişiklik paketi (Word), değişen belgelerin tam metni ve karşılaştırma cetveli
(PDF). Çıktılar her kararda değil, ilk indirmede üretilir.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Dict, List, Optional

from src.utils.docx_exporter import export_consolidated_package_docx, export_full_modified_document_docx
from src.utils.pdf_exporter import export_comparison_pdf, export_document_pdf


DEFAULT_EXPORTS_DIR = Path(__file__).resolve().parents[3] / "data" / "exports"


class ExportMixin:
    """`DraftSessionManager`'ın Word/PDF çıktı metotları."""

    # ------------------------------------------------------------------
    # Word / PDF çıktıları (ilk indirmede üretilir)
    # ------------------------------------------------------------------
    def _output_dir(self) -> Path:
        return self.exports_dir or DEFAULT_EXPORTS_DIR

    def _modified_doc_counts(self) -> List[tuple]:
        """Üzerinde ONAYLANAN değişiklik bulunan belgeler: [(mevzuat_id, değişen madde sayısı)], belge sırasıyla."""
        counts: Dict[str, int] = {}
        for m_id, dec in self.package_decisions.items():
            if m_id.endswith("_intibak_gm") or dec.get("decision") != "ONAYLANDI":
                continue
            art_info = self.doc_loader.get_article(m_id)
            mev_id = art_info.get("mevzuat_id") if art_info else None
            if mev_id:
                counts[mev_id] = counts.get(mev_id, 0) + 1
        for mev_id in counts:
            gm = self.package_decisions.get(f"madde:{mev_id.split(':')[-1]}_intibak_gm")
            if gm and gm.get("decision") == "ONAYLANDI":
                counts[mev_id] += 1
        return list(counts.items())

    def _expected_exports(self) -> Dict[str, Any]:
        """Dosyaları yazmadan, kararların üreteceği çıktıların adlarını hesaplar."""
        out = self._output_dir()
        docs = []
        for mev_id, count in self._modified_doc_counts():
            full_doc = self.doc_loader.get_full_document(mev_id)
            if not full_doc:
                continue
            slug = mev_id.split(":")[-1]
            docs.append(
                {
                    "mevzuat_id": mev_id,
                    "mevzuat_adi": full_doc["mevzuat_adi"],
                    "modified_count": count,
                    "full_docx_filename": self.export_filename(f"guncellenmis_tam_belge_{slug}", ".docx"),
                    "updated_pdf_filename": self.export_filename(f"guncel_metin_{slug}", ".pdf"),
                }
            )
        return {
            "docx": str(out / self.export_filename("degisiklik_paketi", ".docx")) if self.package_decisions else None,
            "docs": docs,
            "cetvel": str(out / self.export_filename("karsilastirma_cetveli", ".pdf")) if docs else None,
        }

    def mark_exports_dirty(self) -> None:
        """Kararlar değişti: çıktı adları hemen güncellenir, dosyalar ilk indirmede (ensure_exports) yazılır."""
        exp = self._expected_exports()
        self.consolidated_docx_path = exp["docx"]
        self.modified_document_exports = exp["docs"]
        self.comparison_pdf_path = exp["cetvel"]
        self.export_aliases = {}
        self.exports_dirty = bool(self.package_decisions)

    def _expected_files_exist(self) -> bool:
        out = self._output_dir()
        names = [Path(p).name for p in (self.consolidated_docx_path, self.comparison_pdf_path) if p]
        for d in self.modified_document_exports:
            names += [n for n in (d.get("full_docx_filename"), d.get("updated_pdf_filename")) if n]
        return all((out / n).exists() for n in names)

    def ensure_exports(self) -> None:
        """Çıktılar güncel değilse şimdi üretir (indirme anında çağrılır)."""
        if self.exports_dirty:
            self._rebuild_consolidated_docx()

    def resolve_export_name(self, filename: str) -> str:
        """Beklenen dosya adı, kilitli dosya yüzünden farklı adla kaydedildiyse gerçek adı döndürür."""
        return self.export_aliases.get(filename, filename)

    def _note_alias(self, expected_name: Optional[str], actual_path: Optional[str]) -> None:
        if expected_name and actual_path and Path(actual_path).name != expected_name:
            self.export_aliases[expected_name] = Path(actual_path).name

    def _rebuild_consolidated_docx(self) -> Optional[str]:
        expected = self._expected_exports()
        self.export_aliases = {}
        ordered_items: List[Dict[str, Any]] = []
        seen_keys: set = set()
        if self.primary_madde_id and self.primary_madde_id in self.package_decisions:
            ordered_items.append(self.package_decisions[self.primary_madde_id])
            seen_keys.add(self.primary_madde_id)
        for q_item in self.cascade_queue:
            if q_item.madde_id in self.package_decisions and q_item.madde_id not in seen_keys:
                ordered_items.append(self.package_decisions[q_item.madde_id])
                seen_keys.add(q_item.madde_id)
        for k, v in self.package_decisions.items():
            if k not in seen_keys:
                ordered_items.append(v)
                seen_keys.add(k)
        if ordered_items:
            self.consolidated_docx_path = export_consolidated_package_docx(
                ordered_items,
                notes=self.review_notes,
                output_filename=self.export_filename("degisiklik_paketi", ".docx"),
                output_dir=self.exports_dir,
            )
            self._note_alias(Path(expected["docx"]).name if expected["docx"] else None, self.consolidated_docx_path)
        else:
            self.consolidated_docx_path = None

        # Üzerinde değişiklik ONAYLANAN her mevzuat belgesi için hem Tam Belge Word (.docx)
        # hem de Orijinal Tasarımı Korunmuş Güncellenmiş PDF (.pdf) üret
        modified_mevzuat_ids: List[str] = []
        for m_id, dec in self.package_decisions.items():
            if m_id.endswith("_intibak_gm"):
                continue
            if dec.get("decision") != "ONAYLANDI":
                continue
            art_info = self.doc_loader.get_article(m_id)
            mev_id = art_info.get("mevzuat_id") if art_info else None
            if mev_id and mev_id not in modified_mevzuat_ids:
                modified_mevzuat_ids.append(mev_id)

        exports_list: List[Dict[str, Any]] = []
        bundles: List[Dict[str, Any]] = []
        for mev_id in modified_mevzuat_ids:
            full_doc = self.doc_loader.get_full_document(mev_id)
            if not full_doc:
                continue
            merged_articles: List[Dict[str, Any]] = []
            mod_count = 0
            for orig_art in full_doc.get("maddeler", []):
                art_id = orig_art["madde_id"]
                dec = self.package_decisions.get(art_id)
                if dec and dec.get("decision") == "ONAYLANDI":
                    mod_count += 1
                    merged_articles.append(
                        {
                            "madde_id": art_id,
                            "bolum": orig_art.get("bolum", ""),
                            "madde_no": orig_art.get("madde_no", ""),
                            "madde_basligi": orig_art.get("madde_basligi", ""),
                            "original_text": orig_art.get("tam_metin", ""),
                            "tam_metin": dec["proposed_text"],
                            "is_modified": True,
                            "is_transitional": False,
                            "rationale": dec.get("rationale", ""),
                            "decision": dec.get("decision"),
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
                            "is_modified": False,
                            "is_transitional": False,
                        }
                    )

            doc_gm_key = f"madde:{mev_id.split(':')[-1]}_intibak_gm"
            if doc_gm_key in self.package_decisions and self.package_decisions[doc_gm_key].get("decision") == "ONAYLANDI":
                gm_dec = self.package_decisions[doc_gm_key]
                mod_count += 1
                merged_articles.append(
                    {
                        "madde_id": doc_gm_key,
                        "bolum": "GEÇİŞ VE İNTİBAK HÜKÜMLERİ",
                        "madde_no": gm_dec.get("madde_no", "Geçici Madde"),
                        "madde_basligi": gm_dec.get("madde_basligi", "İntibak ve Geçiş Hükmü"),
                        "original_text": "",
                        "tam_metin": gm_dec.get("proposed_text", ""),
                        "is_modified": True,
                        "is_transitional": True,
                        "is_new_transitional": True,
                        "rationale": gm_dec.get("rationale", ""),
                        "decision": gm_dec.get("decision"),
                    }
                )

            doc_preview_bundle = {
                "mevzuat_id": mev_id,
                "mevzuat_adi": full_doc["mevzuat_adi"],
                "norm_turu": full_doc["norm_turu"],
                "norm_seviyesi": full_doc["norm_seviyesi"],
                "modified_count": mod_count,
                "articles": merged_articles,
            }
            doc_slug = mev_id.split(":")[-1]
            full_docx_path = export_full_modified_document_docx(
                doc_preview_bundle,
                output_filename=self.export_filename(f"guncellenmis_tam_belge_{doc_slug}", ".docx"),
                output_dir=self.exports_dir,
            )
            bundles.append(doc_preview_bundle)
            updated_pdf_path = self._safe_pdf(
                export_document_pdf,
                doc_preview_bundle,
                output_filename=self.export_filename(f"guncel_metin_{doc_slug}", ".pdf"),
                output_dir=self.exports_dir,
            )
            exp_doc = next((d for d in expected["docs"] if d["mevzuat_id"] == mev_id), {})
            self._note_alias(exp_doc.get("full_docx_filename"), full_docx_path)
            self._note_alias(exp_doc.get("updated_pdf_filename"), updated_pdf_path)
            exports_list.append(
                {
                    "mevzuat_id": mev_id,
                    "mevzuat_adi": full_doc["mevzuat_adi"],
                    "modified_count": mod_count,
                    # Ekranda hep beklenen ad gösterilir; farklı adla kaydedildiyse indirmede çevrilir
                    "full_docx_filename": exp_doc.get("full_docx_filename") or (Path(full_docx_path).name if full_docx_path else None),
                    "updated_pdf_filename": (exp_doc.get("updated_pdf_filename") if updated_pdf_path else None),
                }
            )
        self.modified_document_exports = exports_list
        self.comparison_pdf_path = (
            self._safe_pdf(
                export_comparison_pdf,
                bundles,
                output_filename=self.export_filename("karsilastirma_cetveli", ".pdf"),
                output_dir=self.exports_dir,
            )
            if bundles
            else None
        )
        self._note_alias(Path(expected["cetvel"]).name if expected["cetvel"] else None, self.comparison_pdf_path)
        if self.consolidated_docx_path and Path(self.consolidated_docx_path).name in self.export_aliases.values():
            self.consolidated_docx_path = expected["docx"]
        if self.comparison_pdf_path and expected["cetvel"]:
            self.comparison_pdf_path = expected["cetvel"]
        self.exports_dirty = False
        return self.consolidated_docx_path

    @staticmethod
    def _safe_pdf(fn: Any, *args: Any, **kwargs: Any) -> Optional[str]:
        """PDF üretimi başarısız olsa da onay işlemi düşmesin; hata günlüğe yazılır, Word çıktısı yine üretilir."""
        try:
            return fn(*args, **kwargs)
        except Exception:
            logging.getLogger(__name__).exception("PDF çıktısı üretilemedi (%s)", getattr(fn, "__name__", fn))
            return None
