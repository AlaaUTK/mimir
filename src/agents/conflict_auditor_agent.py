"""
Ajan 2: hiyerarşi ve çelişki denetçisi ajanı (ConflictAuditorAgent).

Bu modül, iki katmanlı bir denetim mekanizması çalıştırır:
  - Katman 1 (_check_rule_based_hierarchy): Matematiksel ve kural tabanlı normlar hiyerarşisi
    ön denetimi. Hedef maddenin norm seviyesi (örn. Yönetmelik=3) ile bağlamdaki üst normların
    (örn. Kanun=2, üst kurum düzenlemesi=3) seviyelerini karşılaştırır; üst normda kısıtlayıcı/amir
    süre, sayı veya hak ifadeleri ("iki ek sınav hakkı verilir", "azami yedi yıl", "14 yarıyıl",
    "üç yarıyıl", "dört yarıyıl", "en çok", "aşamaz" vb.) olup olmadığını tespit eder.
  - Katman 2 (Semantik ve Hukuki Akıl Yürütme - qwen3.8-flash-next + Pydantic): EvrenLLMClient üzerinden
    HierarchyConflictReport şemasıyla çalışarak:
      * Üst norm ihlali varsa BLOKLAYICI_KIRMIZI_DUVAR,
      * Üst norm ihlali olmayıp yalnızca alt düzenlemelerde uyumsuzluk varsa UYARI_DUZENLEME_GEREKLI,
      * Herhangi bir normlar hiyerarşisi çelişkisi yoksa YOK kararı üretir.
"""

from __future__ import annotations

import json
import re
import time
from typing import Any, Dict, List, Optional

from src.agents.cascade_triage_agent import quantities
from src.agents.llm_client import EvrenLLMClient, thinking_for
from src.library.levels import KURUM_YONETMELIGI
from src.library.profil import kurumla
from src.library.runtime import varsayilan_kutuphane
from src.utils.text_excerpt import tr_lower
from src.utils.grade_conversion import conversion_context
from src.agents.schemas import (
    ConflictLevel,
    HierarchyConflictReport,
    IntentExtractionResult,
    UserIntentType,
)


CONFLICT_AUDITOR_SYSTEM_PROMPT = """Sen Türk İdare Hukuku ve Normlar Hiyerarşisi (Hans Kelsen Piramidi) konusunda en üst karar mercii olan "Mevzuat Başdenetçisi" (Normlar Hiyerarşisi Koruyucusu) ajansın.

TEMEL HUKUKİ İLKE:
Anayasa'nın 124. maddesi ve Türk İdare Hukuku ilkeleri gereğince alt norm niteliğindeki düzenleyici işlemler (Seviye 4: kurum yönetmeliği, Seviye 5: yönerge / usul ve esaslar) üst norm niteliğindeki kanunlara (Seviye 2) ve üst kurum düzenlemelerine (Seviye 3) AYKIRI OLAMAZ. Yönerge ve esaslar aynı kurumun yönetmeliğine de aykırı olamaz.
Alt norm, üst normun emredici hükmünü aşamaz. Yalnızca bağlamda metni verilen üst normlara dayan; ezberden hüküm ekleme. Sayısal sınırları türüne göre ayırt et:
- ÜST NORMUN DOĞRUDAN TANIDIĞI HAKLAR VE KESİN SÜRELER (örn. "iki ücretsiz bakım hakkı verilir", "bağlama süresi en çok dokuz aydır", "yirmi gün içinde itiraz edilebilir"): Alt norm bu hakları genişletemez, daraltamaz, değiştiremez.
- ÜST NORMUN ÇİZDİĞİ BAŞVURU PENCERESİ VE ASGARİ ŞARTLAR (örn. "en erken … en geç …" başvuru aralığı, "en az 12 metre" iskele boyu, "en az dört yıl kaptanlık"): Alt norm pencerenin DIŞINA çıkamaz ve asgari şartı GEVŞETEMEZ. İhlal örnekleri: "en erken" sınırını daha ÖNE çekmek, "en geç" sınırını daha İLERİ atmak, asgari ölçüyü veya süreyi DÜŞÜRMEK, üst normun aradığı bir şartı kaldırmak.
- PENCERE İÇİNDE DARALTMA VE EK KOŞUL YETKİSİ: Bağlamdaki üst norm kurumun bir organına (örn. meclis, genel kurul, yönetim kurulu) açıkça ilave koşul getirme yetkisi veriyorsa (örn. "... kararı ile bu Yönetmelikte belirtilenlere ilave olarak yeni koşullar getirilebilir"), üst normun penceresi bir HAK değil, dış çerçevedir. Yetkili organın onayladığı yönerge ya da esaslarla "en erken" sınırını İLERİ almak, "en geç" sınırını GERİ çekmek (pencerenin içinde kalarak aralığı makul ölçüde daraltmak) veya asgari şartı YÜKSELTMEK İHLAL DEĞİLDİR; `conflict_level = "YOK"` ver. Bu yetki yalnızca üst normun adını verdiği organa aittir. İki durumu ayır:
  a) Yeni sınır ya da koşul doğrudan düzenlemenin metnine yazılıyor: Denetlediğin taslak yetkili organın onayına sunulacak metindir, yani kararı o organ verir. İHLAL DEĞİLDİR.
  b) Metne, üst normun adını vermediği bir birimin (örn. bir şube ya da alt birim) kendi kararıyla pencereyi daraltabileceği yazılıyor: yetki devridir ve BLOKLAYICI ihlaldir.
  Yalnızca talebin değiştirdiği kısmı denetle; maddede önceden bulunan ve talebin dokunmadığı hükümler ihlal gerekçesi olamaz.
- HÜKÜM KALDIRMA: Kaldırılan ya da gevşetilen hüküm, bağlamdaki bir üst normun aradığı şartı (örn. belge, asgari ölçü, süre) uyguluyorsa kaldırma sonucunda o şartı sağlamayanların önü açılır; bu, üst normun şartını kaldırmakla aynıdır ve BLOKLAYICI ihlaldir. "Üst norm zaten uygulanır" gerekçesi ihlali ortadan kaldırmaz.

KARAR KURALLARIN (`HierarchyConflictReport`):
1. BLOKLAYICI KIRMIZI DUVAR (`BLOKLAYICI_KIRMIZI_DUVAR`):
   - Eğer talep edilen değişiklik, bağlamda yer alan bir üst normun açık sayısal sınırını, süresini veya emredici hükmünü ihlal ediyorsa (Örn: kanun açıkça "iki ücretsiz bakım hakkı verilir" diyorken yönetmelikle bunun üçe çıkarılması isteniyorsa):
     * `is_conflict = true`
     * `conflict_level = "BLOKLAYICI_KIRMIZI_DUVAR"`
     * `ihlal_edilen_ust_norm_id = "<İhlal edilen üst normun bağlamda yazan madde_id değeri>"`
     * `gerekce`: İhlal edilen üst normun adını, madde numarasını ve ilgili emredici ifadeyi tırnak içinde aynen alıntılayarak neden alt düzenlemeyle değiştirilemeyeceğini kesin bir hukuki dille açıkla.
   - Yetki bulunan bir pencerenin İÇİNDE kalan daraltma ya da asgari şartın yükseltilmesi bu kurala GİRMEZ (yukarıdaki "Pencere içinde daraltma" ilkesine bak).

2. YASAL SINIRLAR İÇİNDE DÜZENLEME / ÇELİŞKİ YOK (`YOK`):
   - Eğer talep edilen değişiklik üst normun emredici sınırlarına aykırı DEĞİLSE ve üst normun kuruma bıraktığı uygulama, usul, başvuru takvimi veya ilan esasları sınırları içindeyse (Örn: boş bağlama yerlerinin sezon başında ilan edilmesinin zorunlu kılınması gibi):
     * `is_conflict = false`
     * `conflict_level = "YOK"`
     * `ihlal_edilen_ust_norm_id = null`
     * `gerekce`: Talebin bağlamdaki üst normlarla neden uyumlu olduğunu, emredici sınırları ihlal etmediğini ve kurumun düzenleme yetkisi içinde kaldığını hukuki gerekçesiyle açıkla. Bağlamda ilgili üst norm yoksa bunu açıkça yaz (alt normlarda yapılacak uyumlaştırmalar Domino Etki kapsamında ayrıca yürütülür).

3. UYARI / DÜZENLEME GEREKLİ (`UYARI_DUZENLEME_GEREKLI`):
   - Üst norma doğrudan bir aykırılık bulunmamakla birlikte, talep edilen düzenleme mevcut başka bir hükümle lafzi muğlaklık yaratıyorsa ve revizyon şartıyla geçebilecekse `is_conflict = true`, `conflict_level = "UYARI_DUZENLEME_GEREKLI"` kullan.
"""


_KALDIRMA_RE = re.compile(r"(?<!\w)(?:kaldır|çıkar(?!t)|sil(?:in|el|me)|iptal|vazgeç|arama(?:sın|yal))")


def _uclemeler(metin: str) -> set:
    """Ardışık üç sözcüklük ifadeler; çekim ekleri sayılmasın diye sözcüklerin ilk beş harfi alınır."""
    s = [w[:5] for w in re.findall(r"[a-zçğıöşüâîû]+", tr_lower(metin))]
    return set(zip(s, s[1:], s[2:]))


def kaldirilan_sart(talep: str, ust_metin: str, belge_adlari: str) -> str:
    """
    Talep bir hükmü kaldırıyorsa, talepte geçen bir ifadeyi ("başarı sıralaması şartı" gibi) taşıyan üst norm cümlesi;
    yoksa boş metin. Belge adlarında geçen ifadeler konu değil başlık olduğu için sayılmaz.
    """
    if not _KALDIRMA_RE.search(tr_lower(talep)):
        return ""
    aranan = _uclemeler(talep) - _uclemeler(belge_adlari)
    cumleler = re.split(r"(?<=[.;])\s+|\n+", ust_metin or "")
    en_iyi = max(cumleler, key=lambda c: len(aranan & _uclemeler(c)), default="")
    return en_iyi.strip()[:500] if aranan & _uclemeler(en_iyi) else ""


class ConflictAuditorAgent:
    """
    Ajan 2: Kullanıcı talebini ve HybridRetriever bağlamını Normlar Hiyerarşisi
    açısından denetleyen iki katmanlı (Kural Tabanlı + LLM Hukuki Muhakeme) ajan.
    """

    RESTRICTIVE_KEYWORDS: List[str] = [
        "azami", "asgari", "en çok", "en az", "en fazla", "en geç", "en erken", "aşamaz", "geçemez",
        "hakkı verilir", "zorunludur", "şarttır", "yapılamaz", "verilemez", "uygulanmaz",
    ]

    def __init__(self, llm_client: Optional[EvrenLLMClient] = None, corpus: Any = None) -> None:
        self._owns_llm = llm_client is None
        self.llm_client = llm_client or EvrenLLMClient()
        self.corpus = corpus or varsayilan_kutuphane().doc_loader
        self.last_audit_metrics: Dict[str, Any] = {}

    def close(self) -> None:
        if self._owns_llm:
            self.llm_client.close()

    def __enter__(self) -> "ConflictAuditorAgent":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()

    def _resolve_target_norm_level(
        self,
        intent_result: IntentExtractionResult,
        context_maddeler: List[Dict[str, Any]],
    ) -> int:
        if intent_result.target_madde_id:
            for m in context_maddeler:
                if m.get("madde_id") == intent_result.target_madde_id:
                    return int(m.get("norm_seviyesi") or KURUM_YONETMELIGI)
        if intent_result.target_mevzuat:
            return self.corpus.prefix_norm_levels().get(intent_result.target_mevzuat, KURUM_YONETMELIGI)
        return KURUM_YONETMELIGI

    # ------------------------------------------------------------------------
    # KATMAN 1: MATEMATİKSEL / KURAL TABANLI HİYERARŞİ ÖN DENETİMİ
    # ------------------------------------------------------------------------
    def _check_rule_based_hierarchy(
        self,
        user_text: str,
        intent_result: IntentExtractionResult,
        context_maddeler: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        """
        Bağlamdaki maddeleri tarayarak hedef maddeden daha üst norm seviyesine sahip
        (context_norm_seviyesi < target_norm_seviyesi) maddeleri ve içerdikleri
        sınırlayıcı/emredici ifadeleri tespit eder.
        """
        t0 = time.perf_counter()
        target_level = self._resolve_target_norm_level(intent_result, context_maddeler)

        upper_norms: List[Dict[str, Any]] = []
        lower_or_peer_norms: List[Dict[str, Any]] = []
        numeric_contradiction_signals: List[str] = []

        target_text = next(
            (str(m.get("tam_metin") or "") for m in context_maddeler if m.get("madde_id") == intent_result.target_madde_id), ""
        )
        target_quantities = quantities(target_text)
        target_doc = next(
            (str(m.get("mevzuat_adi") or "") for m in context_maddeler if m.get("madde_id") == intent_result.target_madde_id), ""
        )

        for m in context_maddeler:
            m_level = int(m.get("norm_seviyesi") or KURUM_YONETMELIGI)
            m_text = str(m.get("tam_metin") or "")
            m_text_lower = m_text.lower()

            if m_level < target_level:
                matched_keywords = [
                    kw for kw in self.RESTRICTIVE_KEYWORDS if kw in m_text_lower
                ]
                # Hedef maddeyle aynı süre/sayıyı taşıyan üst norm: talep bu sayıya dokunuyorsa sınır oradan gelir
                ortak = sorted(target_quantities & quantities(m_text))
                if ortak:
                    numeric_contradiction_signals.append(
                        f"AYNI SAYISAL İFADE: Üst norm ({m.get('madde_id')} - Seviye {m_level}) ile hedef maddede "
                        f"\"{', '.join(ortak)}\" geçiyor. Talep ya da yeni metin bu ifadeyi değiştiriyorsa üst normdaki "
                        "hükmün aynı konuda olup olmadığını ve sınırın aşılıp aşılmadığını özellikle denetle."
                    )

                sart = kaldirilan_sart(user_text, m_text, f"{m.get('mevzuat_adi')} . {target_doc}")
                if sart:
                    numeric_contradiction_signals.append(
                        f"KALDIRILAN HÜKÜM: Üst norm ({m.get('madde_id')} - Seviye {m_level}) aynı konuyu düzenliyor: "
                        f"\"{sart}\" Kaldırılan hüküm bu şartı uyguluyorsa kaldırma üst norma aykırıdır."
                    )

                upper_norms.append(
                    {
                        "madde_id": m.get("madde_id"),
                        "madde_no": m.get("madde_no"),
                        "madde_basligi": m.get("madde_basligi"),
                        "mevzuat_adi": m.get("mevzuat_adi"),
                        "norm_seviyesi": m_level,
                        "norm_turu": m.get("norm_turu"),
                        "kisitlayici_ifadeler": matched_keywords,
                        "tam_metin": m_text,
                    }
                )
            elif m_level > target_level:
                lower_or_peer_norms.append(
                    {
                        "madde_id": m.get("madde_id"),
                        "madde_no": m.get("madde_no"),
                        "mevzuat_adi": m.get("mevzuat_adi"),
                        "norm_seviyesi": m_level,
                        "iliski_tipi": m.get("iliski_tipi"),
                    }
                )

        rule_latency_ms = round((time.perf_counter() - t0) * 1000, 3)
        return {
            "target_norm_seviyesi": target_level,
            "detected_upper_norms": upper_norms,
            "detected_lower_norms": lower_or_peer_norms,
            "has_restrictive_upper_norm": any(
                bool(u["kisitlayici_ifadeler"]) for u in upper_norms
            ),
            "numeric_contradiction_signals": numeric_contradiction_signals,
            "rule_check_latency_ms": rule_latency_ms,
        }

    # ------------------------------------------------------------------------
    # KATMAN 2: SEMANTİK VE HUKUKİ AKIL YÜRÜTME (qwen3.8-flash-next + Pydantic)
    # ------------------------------------------------------------------------
    def audit(
        self,
        user_text: str,
        intent_result: IntentExtractionResult,
        context_maddeler: List[Dict[str, Any]],
    ) -> HierarchyConflictReport:
        """
        Katman 1 (Kural Tabanlı Hiyerarşi Ön Denetimi) bulgularını ve bağlam maddelerini
        birleştirerek qwen3.8-flash-next üzerinden HierarchyConflictReport üretir.
        """
        rule_report = self._check_rule_based_hierarchy(
            user_text=user_text,
            intent_result=intent_result,
            context_maddeler=context_maddeler,
        )

        # Bağlam maddelerini norm seviyesine göre sıralayarak LLM'e net bir hiyerarşi tablosu sun
        # (Üst normlar ve hedef seviye tam metin olarak, alt normlar ise özet başlık olarak verilir)
        target_lvl = int(rule_report["target_norm_seviyesi"] or KURUM_YONETMELIGI)
        sorted_context = sorted(
            context_maddeler, key=lambda x: int(x.get("norm_seviyesi") or KURUM_YONETMELIGI)
        )
        context_blocks: List[str] = []
        for idx, c in enumerate(sorted_context, start=1):
            c_lvl = int(c.get("norm_seviyesi") or KURUM_YONETMELIGI)
            if c_lvl <= target_lvl:
                context_blocks.append(
                    f"[{idx}] Madde ID: {c.get('madde_id')} | Norm Seviyesi: {c_lvl} ({c.get('norm_turu')})\n"
                    f"    Mevzuat : {c.get('mevzuat_adi')}\n"
                    f"    Başlık  : {c.get('madde_no')} - {c.get('madde_basligi')}\n"
                    f"    Graf İlişkisi: {c.get('iliski_tipi')}\n"
                    f"    Tam Metin: {c.get('tam_metin')}"
                )
            else:
                context_blocks.append(
                    f"[{idx}] Alt Norm (Bilgi Amaçlı - Üst Norm Değildir): {c.get('madde_id')} | "
                    f"Seviye {c_lvl} | {c.get('mevzuat_adi')} — {c.get('madde_no')} ({c.get('madde_basligi')})"
                )

        # 4'lük not içeren taleplerde üst normdaki 100'lük sınırlarla kesin karşılaştırma (tahmin değil)
        conversion_note, _ = conversion_context(
            self.corpus.grade_tables,
            [user_text, intent_result.degisiklik_ozeti or ""],
            [str(c.get("tam_metin") or "") for c in context_maddeler if int(c.get("norm_seviyesi") or KURUM_YONETMELIGI) <= target_lvl],
        )
        user_prompt = (
            f"KULLANICI TALEBİ:\n\"{user_text.strip()}\"\n\n"
            f"AJAN 1 (NİYET ANALİZİ) ÖZETİ:\n"
            f"- Niyet Türü       : {intent_result.intent_type.value}\n"
            f"- Hedef Mevzuat    : {intent_result.target_mevzuat}\n"
            f"- Hedef Madde ID   : {intent_result.target_madde_id}\n"
            f"-Hedef Norm Seviyesi: Seviye {rule_report['target_norm_seviyesi']}\n"
            f"- Değişiklik Özeti : {intent_result.degisiklik_ozeti}\n\n"
            f"KATMAN 1 (KURAL TABANLI ÖN DENETİM) BULGULARI:\n"
            f"- Tespit Edilen Üst Norm Sayısı: {len(rule_report['detected_upper_norms'])}\n"
            f"- Üst Norm Kısıtlayıcı İfade Tespiti: {rule_report['has_restrictive_upper_norm']}\n"
            f"- Kural Tabanlı Çelişki Sinyalleri: {json.dumps(rule_report['numeric_contradiction_signals'], ensure_ascii=False)}\n\n"
            f"BAĞLAM MADDELERİ (NORMLAR HİYERARŞİSİ SIRASIYLA - SEVİYE 1 EN ÜST NORMDUR):\n"
            + "\n\n".join(context_blocks)
            + (f"\n\n{conversion_note}" if conversion_note else "")
            + "\n\nYukarıdaki verileri Normlar Hiyerarşisi ilkelerine göre denetle ve "
            "HierarchyConflictReport JSON şemasına tam uyumlu kararını üret."
        )

        report = self.llm_client.generate_structured_output(
            system_prompt=kurumla(CONFLICT_AUDITOR_SYSTEM_PROMPT, self.corpus),
            user_prompt=user_prompt,
            response_model=HierarchyConflictReport,
            max_retries=3,
            temperature=0.1,
            thinking=thinking_for("denetim"),
        )

        # Güvenlik Kilidi: Eğer conflict_level == YOK ise is_conflict=False ve ihlal_edilen_ust_norm_id=None olmalı
        if report.conflict_level == ConflictLevel.YOK:
            report.is_conflict = False
            report.ihlal_edilen_ust_norm_id = None
        else:
            report.is_conflict = True

        self.last_audit_metrics = {
            "rule_check_latency_ms": rule_report["rule_check_latency_ms"],
            "llm_audit_latency_ms": self.llm_client.last_call_metrics.get(
                "llm_latency_ms", 0.0
            ),
            "attempts_used": self.llm_client.last_call_metrics.get("attempts_used", 1),
            "had_markdown_fences": self.llm_client.last_call_metrics.get(
                "had_markdown_fences", False
            ),
            "rule_based_summary": {
                "target_norm_seviyesi": rule_report["target_norm_seviyesi"],
                "upper_norm_ids": [
                    u["madde_id"] for u in rule_report["detected_upper_norms"]
                ],
                "matched_restrictive_keywords": {
                    u["madde_id"]: u["kisitlayici_ifadeler"]
                    for u in rule_report["detected_upper_norms"]
                },
                "numeric_contradiction_signals": rule_report[
                    "numeric_contradiction_signals"
                ],
            },
        }
        return report

    def audit_turn(
        self,
        user_instruction: str,
        target_madde_id: str,
        target_mevzuat: Optional[str],
        current_draft_text: str,
        context_maddeler: List[Dict[str, Any]],
        degisiklik_ozeti: str = "",
    ) -> HierarchyConflictReport:
        """
        Çok turlu düzenleme sırasında aktif taslak (`current_draft_text`) üzerine yapılmak
        istenen yeni düzenleme talimatının (`user_instruction`) üst normlarla çelişip
        çelişmediğini denetler.
        """
        synthetic_intent = IntentExtractionResult(
            intent_type=UserIntentType.MADDE_DEGISIKLIGI,
            target_mevzuat=target_mevzuat,
            target_madde_no=(
                target_madde_id.rsplit("_m", 1)[1] if "_m" in target_madde_id else None
            ),
            target_madde_id=target_madde_id,
            degisiklik_ozeti=degisiklik_ozeti or user_instruction,
            arama_sorgusu=user_instruction,
            confidence_score=1.0,
        )
        combined_text = (
            f"Üzerinde çalışılan mevcut taslak metin:\n{current_draft_text}\n\n"
            f"Bu taslak üzerine uygulanmak istenen yeni düzenleme talimatı:\n{user_instruction}"
        )
        return self.audit(
            user_text=combined_text,
            intent_result=synthetic_intent,
            context_maddeler=context_maddeler,
        )

    def audit_proposed_text(
        self,
        target_madde_id: str,
        target_mevzuat: Optional[str],
        previous_text: str,
        proposed_text: str,
        context_maddeler: List[Dict[str, Any]],
        user_instruction: str = "",
    ) -> HierarchyConflictReport:
        """
        LLM'in (Ajan 4) ÜRETTİĞİ metni denetler. Kullanıcının talimatı masum olsa bile
        üretilen metin üst normu aşabilir (halüsinasyon); kaydedilen her taslak bu denetimden geçer.
        Bağlı madde uyum taslakları da aynı yoldan denetlenir.
        """
        if not target_mevzuat and ":" in target_madde_id and "_" in target_madde_id:
            target_mevzuat = target_madde_id.split(":", 1)[1].rsplit("_", 1)[0]
        synthetic_intent = IntentExtractionResult(
            intent_type=UserIntentType.MADDE_DEGISIKLIGI,
            target_mevzuat=target_mevzuat,
            target_madde_no=(
                target_madde_id.rsplit("_m", 1)[1] if "_m" in target_madde_id else None
            ),
            target_madde_id=target_madde_id,
            degisiklik_ozeti=user_instruction or "Taslak metnin üst norm uygunluk denetimi.",
            arama_sorgusu=user_instruction or proposed_text[:200],
            confidence_score=1.0,
        )
        combined_text = (
            f"Değişiklikten önceki metin:\n{previous_text}\n\n"
            f"Önerilen YENİ METİN (denetlenecek olan budur):\n{proposed_text}\n\n"
            + (f"Bu metni doğuran talimat: {user_instruction}\n\n" if user_instruction else "")
            + "Önerilen yeni metnin kendisi üst normlarla çelişiyor mu? Yalnızca metinde gerçekten "
            "yazan hükümlere göre karar ver; talimatta istenip metne yansımamış şeyleri değerlendirme."
        )
        return self.audit(
            user_text=combined_text,
            intent_result=synthetic_intent,
            context_maddeler=context_maddeler,
        )

