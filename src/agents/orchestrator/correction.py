"""
Kırmızı Duvar'a takılan taslağın düzeltilmesi (src/agents/orchestrator/correction.py).

Üretilen metin üst norma aykırı bulunursa ihlal edilen hüküm ve denetçinin gerekçesi taslağı yazan ajana
verilir; ajan metni bir kez düzeltir ve düzeltilen metin aynı denetimden yeniden geçer. Denetimin ölçütü
değişmez: ikinci metin de aykırıysa ya da denetlenemezse sonuç engellenmiş kalır.
"""

from __future__ import annotations

import logging
from typing import Any, Callable, Dict, List, Optional, Tuple

from src.agents.schemas import ConflictLevel

BLOKLU = ConflictLevel.BLOKLAYICI_KIRMIZI_DUVAR


def engelli(report: Optional[Any]) -> bool:
    return report is not None and report.conflict_level == BLOKLU


class CorrectionMixin:
    """`StatefulMevzuatOrchestrator`'ın taslak düzeltme metotları."""

    def ust_norm_etiketi(self, madde_id: Optional[str]) -> str:
        """İhlal edilen üst normun okunur adı; kütüphanede bulunamazsa kimliğin kendisi."""
        art = self.session.doc_loader.get_article(madde_id) if madde_id else None
        return f"{art.get('mevzuat_adi', '')} {art.get('madde_no', '')}".strip() if art else str(madde_id or "üst norm")

    def _ihlal_bilgisi(self, ust_norm_id: Optional[str], gerekce: str, metin: str, baglam: List[Dict[str, Any]]) -> Dict[str, str]:
        ust = next((c for c in baglam if c.get("madde_id") == ust_norm_id), None) or (
            self.session.doc_loader.get_article(ust_norm_id) if ust_norm_id else None
        ) or {}
        return {
            "metin": metin,
            "ust_norm": self.ust_norm_etiketi(ust_norm_id),
            "ust_norm_metni": str(ust.get("tam_metin") or ""),
            "gerekce": gerekce or "",
        }

    def sinir_bilgisi(self, rapor: Any, talimat: str) -> Dict[str, Any]:
        """Engellenen turda ekranda gösterilen sınır: hangi üst norm, ne diyor ve hangi talimat takıldı."""
        art = self.session.doc_loader.get_article(rapor.ihlal_edilen_ust_norm_id) if rapor.ihlal_edilen_ust_norm_id else None
        return {
            "ust_norm_id": rapor.ihlal_edilen_ust_norm_id,
            "ust_norm": self.ust_norm_etiketi(rapor.ihlal_edilen_ust_norm_id),
            "ust_norm_basligi": (art or {}).get("madde_basligi", ""),
            "ust_norm_metni": (art or {}).get("tam_metin", ""),
            "talimat": talimat,
        }

    def surum_ihlali(self, surum: Any, baglam: List[Dict[str, Any]]) -> Optional[Dict[str, str]]:
        """Üzerine yazılacak sürüm Kırmızı Duvar'a takılmışsa ajana verilecek ihlal bilgisi; değilse None."""
        if getattr(surum, "conflict_level", "YOK") != BLOKLU.value:
            return None
        return self._ihlal_bilgisi(surum.ihlal_edilen_ust_norm_id, surum.audit_gerekce, "", baglam)

    def denetim_tabani(self, madde_id: str, surum: Any) -> str:
        """
        Denetimde "değişiklikten önceki metin": verilen sürüm engelliyse ondan önceki engelsiz sürüm. Böylece
        engelli bir sürümdeki aykırılık, sonraki turda "zaten metinde vardı" diye geçmez.
        """
        for v in reversed([v for v in self.session.version_stacks.get(madde_id, []) if v.version_no <= surum.version_no]):
            if v.conflict_level != BLOKLU.value:
                return v.draft_text
        return surum.draft_text

    def yaz_ve_denetle(
        self,
        taslak_girdisi: Dict[str, Any],
        denetle: Callable[[Any], Optional[Any]],
        baglam: List[Dict[str, Any]],
        talep_denetimi: Optional[Callable[[], Any]] = None,
    ) -> Tuple[Any, Optional[Any], Optional[Dict[str, Any]]]:
        """
        Taslağı yazdırır ve denetletir; engellenirse bir kez düzelttirip yeniden denetletir.

        `talep_denetimi` kullanıcının kendi talimatını denetler. Talimatın kendisi aykırıysa düzeltme denenmez:
        düzeltilen metin istenen değişikliği içermeyeceği için kullanıcıya uygulanmış gibi gösterilemez.

        Dönüş: (taslak, denetim raporu, düzeltme bilgisi ya da None)
        """
        taslak = self.drafter_agent.draft_incremental(**taslak_girdisi)
        rapor = denetle(taslak)
        if not engelli(rapor):
            return taslak, rapor, None

        bilgi = {
            "sonuc": "YINE_ENGELLENDI",
            "ust_norm_id": rapor.ihlal_edilen_ust_norm_id,
            "ust_norm": self.ust_norm_etiketi(rapor.ihlal_edilen_ust_norm_id),
            "gerekce": rapor.gerekce,
        }
        try:
            if talep_denetimi is not None and engelli(talep_denetimi()):
                return taslak, rapor, {**bilgi, "sonuc": "TALEP_AYKIRI"}
            duzeltilen = self.drafter_agent.draft_incremental(
                **{**taslak_girdisi, "ihlal": self._ihlal_bilgisi(
                    rapor.ihlal_edilen_ust_norm_id, rapor.gerekce, taslak.onerilen_metin, baglam
                )}
            )
            ikinci = denetle(duzeltilen)
        except Exception:
            logging.getLogger(__name__).exception("Kırmızı Duvar'a takılan taslak düzeltilemedi")
            return taslak, rapor, {**bilgi, "sonuc": "DUZELTILEMEDI"}
        if ikinci is None:
            return taslak, rapor, {**bilgi, "sonuc": "DUZELTILEMEDI"}  # denetlenemeyen metin engelin yerine geçmez
        if engelli(ikinci):
            return duzeltilen, ikinci, bilgi
        ayni = duzeltilen.onerilen_metin.strip() == str(taslak_girdisi.get("current_draft_text") or "").strip()
        if ayni and talep_denetimi is not None:
            # Düzeltme, istenen değişikliği tümüyle geri almış: talimat uygulanmış sayılmaz
            return taslak, rapor, {**bilgi, "sonuc": "TALEP_AYKIRI"}
        return duzeltilen, ikinci, {**bilgi, "sonuc": "DUZELTILDI"}

    @staticmethod
    def duzeltme_notu(bilgi: Optional[Dict[str, Any]]) -> str:
        """Durum mesajına eklenen açıklama."""
        sonuc = (bilgi or {}).get("sonuc")
        if sonuc == "DUZELTILDI":
            return f"İlk taslak {bilgi['ust_norm']} ile çeliştiği için bir kez düzeltildi ve yeniden denetlendi. "
        if sonuc == "YINE_ENGELLENDI":
            return "Taslak bir kez düzeltildi, yeniden denetimde yine engellendi. "
        return ""
