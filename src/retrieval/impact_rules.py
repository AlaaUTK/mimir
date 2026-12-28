"""
Domino etki puanı kuralları (src/retrieval/impact_rules.py).

Puanlama bellekteki atıf grafından yapılır; bu modül ilişki ağırlıklarını ve etki seviyesi ile
usul değişikliği sınıflandırma kurallarını içerir.

Etki şiddeti: 0-20 DUSUK, 21-50 ORTA, 51-80 YUKSEK, 81-100 KRITIK.
"""

from __future__ import annotations

from typing import Optional

from src.agents.schemas import ImpactLevel

RELATION_WEIGHTS = {
    "SURE_VEYA_SAYI_BAGLAR": 25,
    "DAYANAK_ALIR": 15,
    "USUL_BELIRLER": 10,
    "ISTISNA_GETIRIR": 10,
}

_PROCEDURAL = ("ilan edil", "duyurul", "başvuru tarih", "takvim", "dönem başlangıcında",
               "usul", "bildirim", "form", "web sayfası")
_SUBSTANTIVE = ("üçe çıkar", "dörde çıkar", "bire indir", "kaldırıl", "iptal",
                "azaltıl", "artırıl", "sınırsız", "yedi yıldan")


def classify_impact_level(score: float) -> ImpactLevel:
    if score <= 20:
        return ImpactLevel.DUSUK
    if score <= 50:
        return ImpactLevel.ORTA
    if score <= 80:
        return ImpactLevel.YUKSEK
    return ImpactLevel.KRITIK


def is_procedural_change(change_description: Optional[str]) -> bool:
    """Talep sayısal bir hak/süre değişikliği değil de yalnızca ilan, takvim gibi usulî bir düzenleme mi?"""
    if not change_description:
        return False
    text = change_description.lower()
    return any(k in text for k in _PROCEDURAL) and not any(k in text for k in _SUBSTANTIVE)
