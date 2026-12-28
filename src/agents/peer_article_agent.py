"""
Eş madde ajanı (src/agents/peer_article_agent.py).

Sorun: Bir değişiklik çoğu zaman tek bir maddeye sığmaz. Örn. "başarısızlık sınırını 2,00'dan 2,50'ye
çıkar" talimatı Lisans Yönetmeliği m.30 (başarılı öğrenci), m.31 (başarısız öğrenci) ve m.32 (sınamalı
öğrenci) maddelerinin üçünü de ilgilendirir; ama bu maddeler birbirine atıf yapmaz. Domino (atıf grafı)
bunları yakalayamıyordu; son kontrol yalnızca "atıfı olmayan ama ilgili madde" diye rapor ediyordu.

Akış (ana madde onaylandıktan sonra, bağlı maddelerden ÖNCE):
  1. Aday toplama (LLM'siz, ~1-2 sn):
     - Değer eşleşmesi: ana maddede değişen sayı/süre ifadesi ("2,00", "15 gün") hangi maddelerde geçiyor;
     - Anlamsal arama: değişen bölüme vektörce en çok benzeyen maddeler.
     Yalnızca değiştirilebilir maddeler aday olur; aynı belgedekiler önce gelir. Ana maddeye atıf
     yapan maddeler domino ile zaten geleceği için aday olmaz.
  2. Eleme (tek, düşünmesiz LLM çağrısı): "Bu maddenin de AYNI değişikliği alması gerekir mi?"
     Aynı sayının başka anlamda geçtiği maddeler (ör. m.26'daki CC harf notunun 2,00 katsayısı) elenir.
  3. Kalanlar (Model Ayarları'ndaki üst sınıra kadar) kullanıcıya "bunu da değiştirmek ister misiniz?"
     diye sorulur. Bu ajan taslak YAZMAZ; taslak yalnızca kullanıcı "evet" derse yazılır.
"""

from __future__ import annotations

import logging
import re
from typing import Any, Dict, Iterable, List, Optional

from pydantic import BaseModel, Field

from src.agents.cascade_triage_agent import quantities
from src.agents.llm_client import EvrenLLMClient, thinking_for
from src.library.profil import kurumla
from src.utils.text_excerpt import relevant_excerpt

logger = logging.getLogger(__name__)

ES_MADDE = "ES_MADDE"           # kuyruktaki ilişki türü
MAX_CANDIDATES = 10             # LLM'e gönderilen en fazla aday
VECTOR_TOP_K = 25
VECTOR_MIN_SCORE = 0.55         # bundan düşük benzerlik aday sayılmaz
PRIMARY_TEXT_LIMIT = 1800
CANDIDATE_TEXT_LIMIT = 900

_DECIMAL_RE = re.compile(r"(?<![\d,.])(\d{1,3}[,.]\d{1,2})(?![\d])")


def _norm_decimal(v: str) -> str:
    whole, frac = re.split(r"[,.]", v)
    return f"{int(whole)},{frac.ljust(2, '0')}"


def changed_values(old_text: str, new_text: str) -> List[str]:
    """Eski metinde olup yeni metinde kalmayan ondalık sayılar ve süre/sayı ifadeleri ("2,00", "15 gün")."""
    old_dec = {_norm_decimal(m) for m in _DECIMAL_RE.findall(old_text or "")}
    new_dec = {_norm_decimal(m) for m in _DECIMAL_RE.findall(new_text or "")}
    removed = sorted(old_dec - new_dec)
    removed += sorted(quantities(old_text or "") - quantities(new_text or ""))
    return removed


def text_has_value(text: str, value: str) -> bool:
    if "," in value and value.replace(",", "").isdigit():
        return value in {_norm_decimal(m) for m in _DECIMAL_RE.findall(text or "")}
    return value in quantities(text or "")


class PeerHit(BaseModel):
    madde_id: str = Field(..., description="Aynı değişikliği alması gereken aday maddenin kimliği (listede verildiği gibi).")
    gerekce: str = Field(..., description="En fazla 20 kelimelik tek cümle; maddedeki ilgili ifadeyi tırnak içinde göster.")


class PeerOutput(BaseModel):
    # Yalnızca "evet" denen adaylar listelenir (çıktı kısa kalır; listede olmayan aday "hayır" sayılır)
    gerekenler: List[PeerHit]


PEER_SYSTEM_PROMPT = """Sen kurum mevzuatında değişiklik etki analizi yapan bir uzmansın.

Bir maddede değişiklik yapıldı ve onaylandı (talimat, eski ve yeni metin verilecek). Aşağıdaki aday maddeler
değişen maddeye ATIF YAPMIYOR; ama aynı konuyu düzenliyor olabilirler. Her aday için şu soruyu düşün:
Mevzuatın kendi içinde tutarlı kalması için bu maddenin de AYNI DEĞİŞİKLİĞİ alması gerekir mi?
"gerekenler" listesine YALNIZCA cevabı "evet" olan adayları yaz; "hayır" olanları hiç yazma.

"Evet" de, eğer:
- aday madde, değişen eşiği, süreyi, sayıyı, oranı veya koşulu AYNI ANLAMDA tekrar ediyor ya da onun tersini/
  tamamlayıcısını tanımlıyorsa (ör. küçük tekne sınırı 8 metreden 10 metreye çıkarıldıysa, büyük tekne tanımındaki
  "en az 8 metre" ve indirimli tekne tanımındaki "8 metrenin altında" ifadeleri);
- aday madde değiştirilmezse değişen maddeyle açıkça çelişecekse.

"Hayır" de (listeye yazma), eğer:
- aynı sayı başka bir anlamda geçiyorsa (ör. iskele numarası, motor gücü, ücret);
- madde yalnızca konu olarak benziyor ama değişen kuralı içermiyorsa;
- değişiklik bu maddenin düzenlediği şeyi etkilemiyorsa.

madde_id değerlerini listede verildiği gibi yaz. Hiçbir aday uygun değilse boş liste döndür. Kullanıcı her öneriyi ayrıca
onaylayacak; bu yüzden gerçekten aynı kuralı içeren maddeyi atlama, ama yalnızca konu benzerliği yüzünden önerme.
Gerekçe en fazla 20 kelimelik tek cümle olsun ve maddedeki ilgili ifadeyi tırnak içinde göstersin.
"""


def collect_candidates(
    primary_id: str,
    old_text: str,
    new_text: str,
    instruction: str,
    doc_loader: Any,
    retriever: Any,
    exclude_ids: Iterable[str],
    is_locked: Any,
    max_candidates: int = MAX_CANDIDATES,
) -> List[Dict[str, Any]]:
    """Kural ve vektör aramasıyla eş madde adaylarını toplar (LLM'siz). Öncelik sırasıyla döner."""
    primary = doc_loader.get_article(primary_id) or {}
    primary_doc = primary.get("mevzuat_id")
    exclude = set(exclude_ids) | {primary_id}
    values = changed_values(old_text, new_text)
    found: Dict[str, Dict[str, Any]] = {}

    def _add(art: Dict[str, Any], source: str, score: float, hit_values: List[str]) -> None:
        mid = art.get("madde_id")
        if not mid or mid in exclude or is_locked(mid):
            return
        cur = found.get(mid)
        if cur is None:
            found[mid] = {
                "madde_id": mid,
                "mevzuat_id": art.get("mevzuat_id", ""),
                "mevzuat_adi": art.get("mevzuat_adi", ""),
                "madde_no": art.get("madde_no", ""),
                "madde_basligi": art.get("madde_basligi", ""),
                "metin": art.get("tam_metin", ""),
                "kaynaklar": {source},
                "degerler": list(hit_values),
                "skor": score,
                "ayni_belge": art.get("mevzuat_id") == primary_doc,
            }
        else:
            cur["kaynaklar"].add(source)
            cur["skor"] = max(cur["skor"], score)
            cur["degerler"] = sorted(set(cur["degerler"]) | set(hit_values))

    # 1) Değer eşleşmesi: değişen sayı / süre ifadesini içeren değiştirilebilir maddeler
    if values:
        for doc in doc_loader.list_all_documents():
            if doc.get("degistirilemez"):
                continue
            full = doc_loader.get_full_document(doc["mevzuat_id"]) or {}
            for m in full.get("maddeler") or []:
                text = m.get("tam_metin", "")
                hits = [v for v in values if text_has_value(text, v)]
                if hits:
                    art = dict(m)
                    art.setdefault("mevzuat_id", doc["mevzuat_id"])
                    art.setdefault("mevzuat_adi", doc["mevzuat_adi"])
                    art.setdefault("norm_seviyesi", doc["norm_seviyesi"])
                    _add(art, "deger", 0.0, hits)

    # 2) Anlamsal arama: değişen bölüm + talimat
    if retriever is not None:
        query = f"{instruction}\n{relevant_excerpt(new_text, old_text, 1200)}"
        try:
            hits = retriever._vector_search(query, top_k=VECTOR_TOP_K)  # noqa: SLF001 - rerank'siz, hızlı
        except Exception as exc:  # gömme servisi yoksa yalnızca değer eşleşmesi kullanılır
            logger.warning("Eş madde anlamsal araması yapılamadı: %s", exc)
            hits = []
        for h in hits:
            score = float(h.get("vektor_skoru") or 0)
            if score < VECTOR_MIN_SCORE:
                continue
            art = doc_loader.get_article(h.get("madde_id") or "")
            if art:
                _add(art, "anlamsal", score, [])

    def _priority(c: Dict[str, Any]) -> tuple:
        # Aynı belge önce; sonra değer eşleşmesi; sonra anlamsal benzerlik (değer eşleşmeleri arasında da)
        return (0 if c["ayni_belge"] else 1, 0 if "deger" in c["kaynaklar"] else 1, -c["skor"])

    ordered = sorted(found.values(), key=_priority)[:max_candidates]
    for c in ordered:
        c["kaynaklar"] = sorted(c["kaynaklar"])
    return ordered


class PeerArticleAgent:
    def __init__(self, llm_client: Optional[EvrenLLMClient] = None, corpus: Any = None) -> None:
        self.corpus = corpus
        self.llm_client = llm_client or EvrenLLMClient()
        self.last_metrics: Dict[str, Any] = {}

    @staticmethod
    def build_prompt(primary: Dict[str, str], candidates: List[Dict[str, Any]]) -> str:
        query = f"{primary.get('eski', '')} {primary.get('yeni', '')}"
        parts = [
            f"DEĞİŞEN (ONAYLANAN) MADDE: {primary.get('etiket', '')}",
            f"TALİMAT: {primary.get('talimat', '')}",
            f"ESKİ METİN:\n{relevant_excerpt(primary.get('eski', ''), primary.get('yeni', ''), PRIMARY_TEXT_LIMIT)}",
            f"YENİ METİN:\n{relevant_excerpt(primary.get('yeni', ''), primary.get('eski', ''), PRIMARY_TEXT_LIMIT)}",
            "\nADAY MADDELER:",
        ]
        for c in candidates:
            parts.append(
                f"\n### madde_id: {c['madde_id']} — {c['mevzuat_adi']} {c['madde_no']} ({c.get('madde_basligi') or 'başlıksız'})\n"
                f"{relevant_excerpt(c.get('metin', ''), query, CANDIDATE_TEXT_LIMIT)}"
            )
        return "\n".join(parts)

    def judge(self, primary: Dict[str, str], candidates: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
        """{madde_id: {gerekli, gerekce}}; LLM hatasında istisna yükseltir."""
        if not candidates:
            return {}
        out = self.llm_client.generate_structured_output(
            kurumla(PEER_SYSTEM_PROMPT, self.corpus),
            self.build_prompt(primary, candidates),
            PeerOutput,
            temperature=0.0,
            thinking=thinking_for("es_madde"),
        )
        self.last_metrics = dict(self.llm_client.last_call_metrics)
        valid = {c["madde_id"] for c in candidates}
        hits = {h.madde_id: h.gerekce.strip() for h in out.gerekenler if h.madde_id in valid}
        return {
            c["madde_id"]: {"gerekli": c["madde_id"] in hits, "gerekce": hits.get(c["madde_id"], "")}
            for c in candidates
        }

    def suggest(
        self, primary: Dict[str, str], candidates: List[Dict[str, Any]], limit: int
    ) -> List[Dict[str, Any]]:
        """
        Adayları eler ve kullanıcıya sorulacak en fazla `limit` öneriyi döndürür:
        [{madde_id, mevzuat_adi, madde_no, madde_basligi, gerekce, kaynak}]
        LLM yanıt vermezse yalnızca aynı belgedeki değer eşleşmeleri önerilir (kural yedeği).
        """
        if not candidates or limit <= 0:
            return []
        try:
            decisions = self.judge(primary, candidates)
            source = "llm"
        except Exception:
            logger.exception("Eş madde elemesi yapılamadı; kural yedeğine geçiliyor")
            decisions = {
                c["madde_id"]: {
                    "gerekli": c["ayni_belge"] and "deger" in c["kaynaklar"],
                    "gerekce": f"Ana maddede değişen \"{', '.join(c['degerler'])}\" ifadesi bu maddede de geçiyor.",
                }
                for c in candidates
            }
            source = "kural"
        result: List[Dict[str, Any]] = []
        for c in candidates:  # öncelik sırası korunur
            d = decisions.get(c["madde_id"])
            if not d or not d["gerekli"]:
                continue
            result.append({
                "madde_id": c["madde_id"],
                "mevzuat_adi": c["mevzuat_adi"],
                "madde_no": c["madde_no"],
                "madde_basligi": c.get("madde_basligi", ""),
                "gerekce": d["gerekce"] or "Ana maddedeki değişiklikle aynı kuralı içeriyor.",
                "kaynak": source,
            })
            if len(result) >= limit:
                break
        return result


def peer_instruction(primary_label: str, primary_instruction: str, primary_new_text: str) -> str:
    """Eş maddenin taslağı için yazıcıya verilen talimat."""
    return (
        f"Bu madde, {primary_label} maddesinde yapılan değişikliğin eş maddesidir: aynı kural bu maddede de geçiyor. "
        f"Ana maddeye verilen talimat: \"{primary_instruction}\".\n"
        f"Ana maddenin onaylanan yeni metni: \"{primary_new_text}\".\n"
        "Aynı değişikliği bu maddeye de uygula: yalnızca bu değişikliğin gerektirdiği ifadeleri (eşik, süre, sayı, "
        "koşul) ana maddeyle tutarlı hâle getir; maddenin diğer hükümlerini ve yapısını aynen koru."
    )


