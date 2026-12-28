"""
Domino Ön Eleme Ajanı (src/agents/cascade_triage_agent.py).

Ana madde (veya zincirdeki bir üst bağlı madde) onaylandıktan sonra, ona bağlı her madde için tam
uyum taslağı (yazıcı + üst norm denetimi) madde başına ~2 dk sürer. Bu ajan önce TEK, kısa ve düşünmesiz bir LLM çağrısıyla bütün bekleyen bağlı maddeler için
"bu değişiklik yüzünden bu maddenin metni değişmeli mi?" sorusunu cevaplar. Yalnızca "gerekli"
çıkan maddeler tam taslağa gider.

Güvenlik kuralları (LLM'in yanlış "gereksiz" kararına karşı):
  - Şüphede model "gerekli" demeye yönlendirilir.
  - Ebeveyn metinden çıkarılan bir süre/sayı ifadesi ("15 gün", "iki yarıyıl") bağlı maddede de
    geçiyorsa karar kural ile "gerekli"ye çevrilir.
  - Modelin cevap vermediği madde "gerekli" sayılır.
"""

from __future__ import annotations

import logging
import re
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field

from src.agents.llm_client import EvrenLLMClient, thinking_for
from src.library.profil import kurumla
from src.utils.text_excerpt import relevant_excerpt, tr_lower

logger = logging.getLogger(__name__)

PARENT_TEXT_LIMIT = 3000
CHILD_TEXT_LIMIT = 2500

_QUANTITY_RE = re.compile(
    r"(?<![a-zçğıöşü0-9])(\d+|on beş|bir|iki|üç|dört|beş|altı|yedi|sekiz|dokuz|on|otuz)\s*"
    r"(iş günü|gün|hafta|ay|yıl|yarıyıl|dönem|kredi|akts|ders|sınav|ek sınav)(?![a-zçğıöşü])",
    re.IGNORECASE,
)


def quantities(text: str) -> set:
    """Metindeki "15 gün", "iki yarıyıl" gibi süre/sayı ifadeleri (Türkçe küçük harfe çevrilerek;
    str.lower() cümle başındaki "İki"yi "iki" yapmaz)."""
    return {f"{m.group(1)} {m.group(2)}" for m in _QUANTITY_RE.finditer(tr_lower(text))}


class TriageDecision(BaseModel):
    madde_id: str = Field(..., description="Değerlendirilen bağlı maddenin kimliği (listede verildiği gibi).")
    degisiklik_gerekli: bool = Field(
        ..., description="Üst maddedeki değişiklik yüzünden bu maddenin metni değiştirilmeli mi?"
    )
    gerekce: str = Field(..., description="Tek cümlelik, somut gerekçe (hangi ifade etkileniyor / neden etkilenmiyor).")


class TriageOutput(BaseModel):
    kararlar: List[TriageDecision]


TRIAGE_SYSTEM_PROMPT = """Sen kurum mevzuatında değişiklik etki analizi yapan bir uzmansın.

Bir maddede değişiklik yapıldı (eski ve yeni metni verilecek). Bu maddeye atıf yapan / ona dayanan
bağlı maddelerin her biri için tek soruyu cevapla: Bu değişiklik yüzünden bağlı maddenin METNİ
değiştirilmeli mi?

"degisiklik_gerekli": true de, eğer:
- bağlı madde, değişen süreyi, sayıyı, oranı, koşulu, usulü veya fıkrayı aynen tekrar ediyor, ona atıf yapıyor
  ya da onunla çelişir hâle geliyorsa;
- değişiklik sonrası bağlı madde eksik, yanlış veya uygulanamaz kalıyorsa;
- emin değilsen.

"degisiklik_gerekli": false de, eğer:
- bağlı madde üst maddeye yalnızca genel olarak dayanıyor ve değişen kısma hiç değinmiyorsa;
- değişiklik bağlı maddenin düzenlediği konuyu etkilemiyorsa.

Her bağlı madde için bir karar ver; madde_id değerlerini listede verildiği gibi yaz. Gerekçe tek cümle,
somut olsun (ör. "m.128/2'deki 'dokuz ay' ifadesi ana maddedeki süreye atıf yapıyor").
"""


class CascadeTriageAgent:
    def __init__(self, llm_client: Optional[EvrenLLMClient] = None, corpus: Any = None) -> None:
        self.corpus = corpus
        self.llm_client = llm_client or EvrenLLMClient()

    @staticmethod
    def build_prompt(parents: Dict[str, Dict[str, str]], items: List[Dict[str, str]]) -> str:
        parts: List[str] = ["DEĞİŞEN MADDELER:"]
        for pid, p in parents.items():
            parts.append(
                f"\n### {pid} — {p.get('etiket', '')}\n"
                f"ESKİ METİN:\n{relevant_excerpt(p.get('eski', ''), p.get('yeni', ''), PARENT_TEXT_LIMIT)}\n"
                f"YENİ METİN:\n{relevant_excerpt(p.get('yeni', ''), p.get('eski', ''), PARENT_TEXT_LIMIT)}"
            )
        parts.append("\nDEĞERLENDİRİLECEK BAĞLI MADDELER:")
        for it in items:
            parent = parents.get(it["parent_id"], {})
            query = f"{parent.get('eski', '')} {parent.get('yeni', '')}"
            parts.append(
                f"\n### madde_id: {it['madde_id']} — {it.get('etiket', '')}\n"
                f"Bağlı olduğu değişen madde: {it['parent_id']} (ilişki: {it.get('iliski_tipi', '')})\n"
                f"METİN:\n{relevant_excerpt(it.get('metin', ''), query, CHILD_TEXT_LIMIT)}"
            )
        return "\n".join(parts)

    @staticmethod
    def rule_override(parent: Dict[str, str], child_text: str) -> Optional[str]:
        """Ebeveynden çıkarılan ya da değişen süre/sayı bağlı maddede geçiyorsa gerekçe döndürür."""
        removed = quantities(parent.get("eski", "")) - quantities(parent.get("yeni", ""))
        hits = sorted(q for q in removed if q in quantities(child_text))
        if hits:
            return (
                f"Üst maddede değişen \"{', '.join(hits)}\" ifadesi bu maddede de geçiyor; "
                "uyum taslağı hazırlanmalı."
            )
        return None

    def triage(
        self, parents: Dict[str, Dict[str, str]], items: List[Dict[str, str]]
    ) -> Dict[str, Dict[str, Any]]:
        """
        parents: {madde_id: {etiket, eski, yeni}}  — değişen (onaylanan) maddeler
        items:   [{madde_id, parent_id, etiket, iliski_tipi, metin}] — değerlendirilecek bağlı maddeler
        Dönüş:   {madde_id: {gerekli: bool, gerekce: str, kaynak: "llm"|"kural"|"varsayilan"}}
        LLM hatasında istisna yükseltir; çağıran taraf hepsini "gerekli" sayar.
        """
        if not items:
            return {}
        out = self.llm_client.generate_structured_output(
            kurumla(TRIAGE_SYSTEM_PROMPT, self.corpus),
            self.build_prompt(parents, items),
            TriageOutput,
            temperature=0.0,
            thinking=thinking_for("triyaj"),
        )
        by_id = {d.madde_id.strip(): d for d in out.kararlar}
        results: Dict[str, Dict[str, Any]] = {}
        for it in items:
            d = by_id.get(it["madde_id"])
            if d is None:
                results[it["madde_id"]] = {
                    "gerekli": True,
                    "gerekce": "Ön değerlendirmede bu madde için karar alınamadı; uyum taslağı hazırlanıyor.",
                    "kaynak": "varsayilan",
                }
                continue
            res = {"gerekli": bool(d.degisiklik_gerekli), "gerekce": d.gerekce.strip(), "kaynak": "llm"}
            if not res["gerekli"]:
                override = self.rule_override(parents.get(it["parent_id"], {}), it.get("metin", ""))
                if override:
                    res = {"gerekli": True, "gerekce": override, "kaynak": "kural"}
            results[it["madde_id"]] = res
        return results
