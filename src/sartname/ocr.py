"""
Taranmış PDF okuma (src/sartname/ocr.py).

Metin katmanı olmayan sayfalar resme çevrilip Evren API'nin OCR ucuna gönderilir; metni olan sayfalar
her zamanki gibi okunur. Okunan sayfalar kaynağın yanındaki ocr.json dosyasında saklanır, yarıda kalan
işlem kaldığı sayfadan sürer.
"""

from __future__ import annotations

import base64
import html
import json
import os
import re
from pathlib import Path
from typing import Callable, Dict, List

import httpx

from src.sartname.isler import IslemHatasi, SartnameBulunamadi
from src.sartname.parser import Satir, metinsiz_sayfalar, sayfa_goruntusu, satirlari_oku

MAX_OCR_SAYFA = 300


def goruntu_oku(http: httpx.Client, jpeg: bytes) -> str:
    """Tek sayfa görüntüsünün metni (Evren /v1/ocr)."""
    taban = os.getenv("EVREN_BASE_URL", "https://evren-llmapi.ssyz.org.tr/v1").rstrip("/")
    yanit = http.post(
        f"{taban}/ocr", headers={"Authorization": f"Bearer {os.getenv('EVREN_API_KEY', '')}"}, timeout=120.0,
        json={"model": os.getenv("MODEL_OCR", "dots-ocr"), "image": "data:image/jpeg;base64," + base64.b64encode(jpeg).decode()},
    )
    yanit.raise_for_status()
    metin = yanit.json().get("text")
    if not isinstance(metin, str):
        raise RuntimeError("OCR yanıtında metin yok")
    return metin


def ocr_satirlari(metin: str) -> List[str]:
    """OCR'ın markdown / HTML tablo biçimini düz satırlara çevirir."""
    metin = re.sub(r"</t[dh]>\s*(?=<t[dh])", " | ", metin, flags=re.IGNORECASE)
    metin = re.sub(r"</tr>|<br\s*/?>|</table>|</p>", "\n", metin, flags=re.IGNORECASE)
    metin = html.unescape(re.sub(r"</?[a-zA-Z][^<>]*>", "", metin))
    satirlar = []
    for s in metin.splitlines():
        s = re.sub(r"^#{1,6}\s+", "", s.strip()).replace("**", "").replace("__", "")
        if s.startswith("|"):  # markdown tablo satırı
            s = " | ".join(h.strip() for h in s.strip("|").split("|") if h.strip())
        s = re.sub(r"\s+", " ", re.sub(r"^!\[[^\]]*\]\([^)]*\)$", "", s)).strip()
        if s and not re.fullmatch(r"[-|:\s]+", s):
            satirlar.append(s)
    return satirlar


class OcrMixin:
    @staticmethod
    def _ocr_sayfalari(kaynak: Path) -> List[int]:
        """OCR gereken sayfa numaraları; yalnızca PDF'te olabilir."""
        if kaynak.suffix.lower() != ".pdf":
            return []
        sayfalar = metinsiz_sayfalar(kaynak)
        if len(sayfalar) > MAX_OCR_SAYFA:
            raise IslemHatasi(f"Taranmış belge çok uzun (en fazla {MAX_OCR_SAYFA} sayfa). Belgeyi bölerek yükleyin.")
        return sayfalar

    def _satirlari_coz(self, kaynak: Path, ilerle: Callable[[str], None]) -> List[Satir]:
        """Belgenin satırları; gerekiyorsa taranmış sayfalar OCR ile okunur (arka plan işinden çağrılır)."""
        sayfalar = self._ocr_sayfalari(kaynak)
        if not sayfalar:
            return satirlari_oku(kaynak)
        kayit = kaynak.with_name("ocr.json")
        okunan: Dict[str, str] = json.loads(kayit.read_text(encoding="utf-8")) if kayit.exists() else {}
        ilerle(f"Taranmış sayfalar okunuyor · {len(okunan)}/{len(sayfalar)}")

        def kaydet(sayfa: int, metin: str) -> None:
            if not kaynak.exists():
                raise SartnameBulunamadi()  # bu arada silindi: kalan sayfalar okunmaz
            okunan[str(sayfa)] = metin
            kayit.write_text(json.dumps(okunan, ensure_ascii=False), encoding="utf-8")
            ilerle(f"Taranmış sayfalar okunuyor · {len(okunan)}/{len(sayfalar)}")

        hatali = self._paralel([s for s in sayfalar if str(s) not in okunan],
                               lambda s: self._goruntu_oku(sayfa_goruntusu(kaynak, s)), kaydet)
        if hatali:
            raise IslemHatasi(f"Taranmış {hatali} sayfa okunamadı. \"Devam et\" ile tamamlayabilirsiniz.")
        return satirlari_oku(kaynak, {s: ocr_satirlari(okunan[str(s)]) for s in sayfalar})

    def _goruntu_oku(self, jpeg: bytes) -> str:
        return goruntu_oku(self._http, jpeg)
