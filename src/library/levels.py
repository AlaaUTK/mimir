"""Norm seviyeleri (küçük sayı daha üst normdur) ve kilit varsayılanı."""

from __future__ import annotations

from typing import Dict

ANAYASA, KANUN, UST_KURUM, KURUM_YONETMELIGI, YONERGE, POLITIKA = 1, 2, 3, 4, 5, 6

SEVIYELER: Dict[int, str] = {
    ANAYASA: "Anayasa",
    KANUN: "Kanun / KHK",
    UST_KURUM: "Üst kurum düzenlemesi",
    KURUM_YONETMELIGI: "Kurum yönetmeliği",
    YONERGE: "Yönerge / usul ve esaslar",
    POLITIKA: "Politika / rehber",
}

# Kilit belgenin kendi özelliğidir (`degistirilemez`). Belgede yazmıyorsa bu seviye ve üstü kilitli sayılır.
VARSAYILAN_KILIT_SINIRI = UST_KURUM


def varsayilan_kilit(seviye: int) -> bool:
    return int(seviye) <= VARSAYILAN_KILIT_SINIRI
