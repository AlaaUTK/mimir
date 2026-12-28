"""
Uzun madde metinlerinden soruyla ilgili kısmı seçen yardımcılar (src/utils/text_excerpt.py).

2547 sayılı Kanunun bazı maddeleri 10-20 bin karakterdir (ör. m.44, Ek m.11). Bu metinlerin
yalnızca başını almak soruyla ilgili kritik cümleyi dışarıda bırakabilir; tamamını göndermek ise
reranker modelinin 4096 token sınırını aşar. `relevant_excerpt` ilk cümleyi korur, kalan bütçeyi
soruyla en çok kelime kökü paylaşan cümlelere ayırır ve cümleleri metindeki sırasıyla döndürür.
Hem sohbet ajanı (LLM'e giden kaynaklar) hem hibrit arama motoru (rerank) bunu kullanır.
"""

from __future__ import annotations

import re
from typing import List

_STOP = {
    "için", "olarak", "olan", "veya", "ile", "gibi", "daha", "kadar", "göre", "nedir", "midir", "mıdır",
    "neler", "nasıl", "bu", "şu", "her", "ancak", "ayrıca", "maddesi", "madde", "yönetmeliği", "yönetmelik",
    "üniversitesi", "kanun", "kanunu", "sayılı",
}


def tr_lower(text: str) -> str:
    return (text or "").replace("I", "ı").replace("İ", "i").lower().strip()


def stems(text: str) -> set:
    """Türkçe için kaba kök: 4+ harfli kelimelerin ilk 5 harfi (yarıyıl/yarıyıldan, süre/süresi eşleşsin)."""
    words = re.findall(r"[a-zçğıöşüâî0-9]+", tr_lower(text))
    return {w[:5] for w in words if len(w) >= 4 and w not in _STOP}


def relevant_excerpt(text: str, query: str, limit: int) -> str:
    text = re.sub(r"[ \t]+", " ", text or "").strip()
    if len(text) <= limit:
        return text
    sentences = [s for s in re.split(r"(?<=[.;:])\s+", text) if s.strip()]
    if not sentences:
        return text[:limit]
    if len(sentences[0]) > limit:
        sentences[0] = sentences[0][: max(0, limit - 40)] + " …"
    q = stems(query)
    sent_stems = [stems(s) for s in sentences]
    order = sorted(range(len(sentences)), key=lambda i: (-len(q & sent_stems[i]), i))
    chosen = {0}
    budget = limit - len(sentences[0])
    for i in order:
        if i in chosen:
            continue
        if not (q & sent_stems[i]):
            break
        if len(sentences[i]) + 4 > budget:
            continue
        chosen.add(i)
        budget -= len(sentences[i]) + 4
    parts: List[str] = []
    prev = -1
    for i in sorted(chosen):
        if prev >= 0 and i != prev + 1:
            parts.append("…")
        parts.append(sentences[i])
        prev = i
    if prev != len(sentences) - 1:
        parts.append("…(madde metninin geri kalanı kısaltıldı)")
    return " ".join(parts)
