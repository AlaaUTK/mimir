"""
Oturum durumunun veri modelleri ve sabitleri (src/agents/session/models.py).

Madde sürüm kaydı (`DraftVersion`), domino/eş madde kuyruğu kaydı (`CascadeQueueItem`),
kuyruk durum sabitleri ve Model Ayarları'ndan okunan iki ayar.
"""

from __future__ import annotations

import os
from datetime import datetime
from typing import Dict, Optional

from pydantic import BaseModel, Field


class DraftVersion(BaseModel):
    """Bir madde üzerinde yapılan her bir düzenleme adımının versiyon kaydı (v0, v1, v2...)."""

    version_no: int = Field(..., description="0: Orijinal metin, 1..N: Düzenleme adımları.")
    version_label: str = Field(..., description="Örn: 'v0 (Orijinal)', 'v1', 'v2'")
    madde_id: str = Field(..., description="Düzenlenen maddenin kimliği.")
    user_instruction: str = Field(..., description="Bu versiyonu oluşturan kullanıcı komutu.")
    draft_text: str = Field(..., description="Bu versiyondaki tam madde metni.")
    rationale: str = Field(default="", description="Değişikliğin hukuki/idari gerekçesi.")
    conflict_level: str = Field(default="YOK", description="Hiyerarşi denetim durumu.")
    audit_gerekce: str = Field(default="", description="Bu metni denetleyen Kırmızı Duvar gerekçesi.")
    ihlal_edilen_ust_norm_id: Optional[str] = Field(
        default=None, description="Denetim ihlal bulduysa ihlal edilen üst normun madde kimliği."
    )
    audited: bool = Field(
        default=False, description="Bu metin (talimat değil, metnin kendisi) üst norm denetiminden geçti mi?"
    )
    timestamp: str = Field(default_factory=lambda: datetime.now().strftime("%H:%M:%S"))
    diff_stats_from_original: Dict[str, int] = Field(default_factory=dict)


class CascadeQueueItem(BaseModel):
    """Ana madde onaylandıktan sonra sırayla düzenlenecek etkilenen alt madde kaydı."""

    order: int
    madde_id: str
    mevzuat_adi: str
    madde_no: str
    iliski_tipi: str
    parent_madde_id: str
    # BEKLIYOR | DUZENLENIYOR | ONAYLANDI | ONAYLANMADI | ONERI (eş madde: kullanıcının "değiştirelim mi?" cevabı bekleniyor)
    status: str = Field(default="BEKLIYOR")
    # Çok seviyeli domino: 1 = ana maddeye doğrudan bağlı, 2 = bağlı maddenin bağlı maddesi, ...
    # Eş maddeler (iliski_tipi=ES_MADDE) ana maddeyle aynı seviyededir: depth=0.
    depth: int = Field(default=1)
    # Hızlı ön eleme sonucu: None (henüz bakılmadı) | GEREKLI | GEREKSIZ
    triage: Optional[str] = Field(default=None)
    triage_gerekce: str = Field(default="")
    # True: orijinal metin, ön elemede "değişiklik gerekmiyor" denildiği için otomatik korundu
    otomatik_karar: bool = Field(default=False)


# Domino zincirinde inilecek en fazla seviye. Atıf zincirleri genelde 2-3 seviyedir; sınır,
# döngülü ya da çok dallı bir atıf ağında kuyruğun kontrolsüz büyümesini önler.
MAX_CASCADE_DEPTH = 3  # üst sınır; geçerli değer Model Ayarları > cascade_max_depth (1-3)


def max_cascade_depth() -> int:
    from src.agents import model_settings  # döngüsel içe aktarmayı önlemek için geç yükleme

    return max(1, min(MAX_CASCADE_DEPTH, int(model_settings.get("cascade_max_depth"))))
DECIDED_STATUSES = ("ONAYLANDI", "ONAYLANMADI")
ES_MADDE = "ES_MADDE"
# Son kontrolde bulunup kullanıcının "Maddeyi düzenle / Değiştir" dediği, kuyrukta olmayan madde
SON_KONTROL = "SON_KONTROL"
# Eş madde aşaması: YOK (henüz ana madde onaylanmadı) → ARANIYOR (aday taraması sürüyor) →
# SORULUYOR (önerilere karar bekleniyor) → BITTI (bağlı maddeler kuyruğu kuruldu)
PEER_ACTIVE_PHASES = ("ARANIYOR", "SORULUYOR")


def peer_search_enabled() -> bool:
    from src.agents import model_settings  # döngüsel içe aktarmayı önlemek için geç yükleme

    # Domino davranışını sınayan eski testler eş madde aşamasını MEVZUAT_ES_MADDE=0 ile kapatır
    if os.getenv("MEVZUAT_ES_MADDE") == "0":
        return False
    return bool(model_settings.get("es_madde_enabled"))

