"""
Kelime düzeyinde fark motoru (src/utils/diff_engine.py).

  - `generate_split_diff_html(old_text, new_text)` : yan yana karşılaştırma için
     Sol (Orijinal Belge — silinen/değişen kısımlar şeffaf kırmızı arka planlı) ve
     Sağ (Güncellenmiş Belge — eklenen/değişen kısımlar şeffaf yeşil arka planlı)
     olmak üzere iki ayrı HTML metni döndürür.
"""

from __future__ import annotations

import difflib
import html
import re
from typing import Any, Dict, List


# VS Code Split-Diff (Yan Yana PDF Önizleme) için şeffaf yeşil ve şeffaf kırmızı stiller
SPLIT_REMOVED_STYLE = (
    "background-color: rgba(239, 68, 68, 0.22); "
    "border-bottom: 1px solid rgba(220, 38, 38, 0.65); "
    "border-radius: 3px; padding: 1px 3px;"
)
SPLIT_ADDED_STYLE = (
    "background-color: rgba(34, 197, 94, 0.24); "
    "border-bottom: 1px solid rgba(22, 163, 74, 0.70); "
    "border-radius: 3px; padding: 1px 3px;"
)


def _strip_framing_preamble(text: str) -> tuple[str, str]:
    """
    Eğer önerilen metnin başında 'MADDE 1 – Aynı Yönetmeliğin ... aşağıdaki şekilde değiştirilmiştir:'
    gibi bir çerçeve hüküm cümlesi varsa, asıl madde gövdesiyle diff alabilmek için onu ayırır.
    """
    lines = [ln.strip() for ln in text.strip().splitlines() if ln.strip()]
    if len(lines) >= 2 and re.match(
        r"^(MADDE|Madde)\s+\d+\s*[-–—].*değiştirilmiştir\s*:?\s*$",
        lines[0],
        flags=re.IGNORECASE,
    ):
        return lines[0], "\n".join(lines[1:])
    return "", text.strip()


def generate_split_diff_html(old_text: str, new_text: str) -> Dict[str, Any]:
    """
    VS Code yan yana karşılaştırma (Split-Diff) ekranı için:
      - `left_html`  : Orijinal metin (çıkarılan/değiştirilen kelimeler şeffaf kırmızı arka planlı).
      - `right_html` : Güncellenmiş taslak metin (eklenen/değiştirilen kelimeler şeffaf yeşil arka planlı).
      - `preamble`   : Varsa çerçeve hüküm başlığı.
      - `stats`      : Kelime bazlı fark istatistikleri.
    """
    preamble, core_new_text = _strip_framing_preamble(new_text)
    # Metin kelimelere bölünürken aradaki boşluklar da saklanır; fıkra ve satır sonları
    # karşılaştırma görünümünde <br> olarak korunur.
    old_words, old_seps = _tokenize_keep_breaks(old_text)
    new_words, new_seps = _tokenize_keep_breaks(core_new_text)

    matcher = difflib.SequenceMatcher(None, old_words, new_words, autojunk=False)
    left_parts: List[str] = []
    right_parts: List[str] = []

    def _segment(words: List[str], seps: List[str], i1: int, i2: int, style: str = "", cls: str = "") -> str:
        inner = "".join(
            html.escape(words[k]) + (_sep_html(seps[k]) if k < i2 - 1 else "") for k in range(i1, i2)
        )
        trailing = _sep_html(seps[i2 - 1])
        if cls:
            return f'<span class="{cls}" style="{style}">{inner}</span>{trailing}'
        return inner + trailing

    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            left_parts.append(_segment(old_words, old_seps, i1, i2))
            right_parts.append(_segment(new_words, new_seps, j1, j2))
            continue
        if tag in ("delete", "replace") and i2 > i1:
            left_parts.append(_segment(old_words, old_seps, i1, i2, SPLIT_REMOVED_STYLE, "diff-removed"))
        if tag in ("insert", "replace") and j2 > j1:
            right_parts.append(_segment(new_words, new_seps, j1, j2, SPLIT_ADDED_STYLE, "diff-added"))

    return {
        "left_html": "".join(left_parts).strip(),
        "right_html": "".join(right_parts).strip(),
        "preamble": preamble,
        "stats": get_diff_statistics(old_text, new_text),
    }


def _tokenize_keep_breaks(text: str) -> tuple[List[str], List[str]]:
    """Metni kelimelere ve her kelimeden SONRA gelen boşluk dizisine ayırır."""
    cleaned = (text or "").replace(chr(13) + chr(10), chr(10)).replace(chr(13), chr(10)).strip()
    if not cleaned:
        return [], []
    parts = re.split(r"(\s+)", cleaned)
    words = parts[0::2]
    seps = parts[1::2] + [""]
    return words, seps


def _sep_html(sep: str) -> str:
    """Boşluk dizisini HTML'e çevirir: satır sonları <br> (en fazla 2), diğerleri tek boşluk."""
    if not sep:
        return ""
    breaks = sep.count("\n")
    return "<br>" * min(breaks, 2) if breaks else " "


def get_diff_statistics(old_text: str, new_text: str) -> Dict[str, int]:
    """Eklenen, çıkarılan ve korunan kelime sayılarını özet istatistik olarak döndürür."""
    _, core_new_text = _strip_framing_preamble(new_text)
    old_words = old_text.strip().split()
    new_words = core_new_text.strip().split()

    added = 0
    removed = 0
    unchanged = 0
    for token in difflib.ndiff(old_words, new_words):
        if token.startswith("+ "):
            added += 1
        elif token.startswith("- "):
            removed += 1
        elif token.startswith("  "):
            unchanged += 1

    return {
        "added_words": added,
        "removed_words": removed,
        "unchanged_words": unchanged,
    }
