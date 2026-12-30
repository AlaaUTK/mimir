"""
Mevzuat Sohbeti — Kaynak gösterimli soru-cevap ve fikir danışma ajanı (src/agents/chat_agent.py).

Bir kullanıcı mesajı şu adımlarla işlenir:
  0. Bekleyen öneriye yanıt: Bir önceki cevapta "masada denemek ister misiniz?" önerisi varsa ve
     kullanıcı "evet / dene / olur" ya da "hayır" yazdıysa LLM'e gitmeden karar verilir.
  1. Soru planı (LLM, yapısal çıktı): Takip sorusu sohbet geçmişiyle birlikte okunup tek başına
     anlaşılır bir soruya çevrilir ve niyet belirlenir (BILGI / DEGISIKLIK_FIKRI / ONAY / SOHBET).
  2. Arama: HybridRetriever (yerel vektör araması + atıf grafı + rerank) ile ilgili maddeler bulunur.
     Önceki cevabın kaynakları da havuza eklenir; böylece "bu madde" gibi atıflar kopmaz.
     Fikir danışmada aday maddelerin dayandığı üst normlar ve onlara atıf yapan (etkilenebilecek)
     maddeler de atıf grafından eklenir.
  3. Cevap (LLM, yapısal çıktı): Yalnızca verilen kaynaklara dayanan, her iddiada [K#] etiketi
     taşıyan cevap; fikir danışmada ek olarak hedef madde, masaya verilecek talimat ve ön değerlendirme.
  4. Doğrulama: Kaynak havuzunda olmayan etiketler metinden ve listeden atılır (uydurma atıf olmaz);
     değiştirilemez olarak işaretlenmiş maddeler için masaya geçiş önerisi üretilmez.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import logging
import re
import time
from typing import Any, Callable, Dict, Iterable, List, Optional, Type

from pydantic import BaseModel

from src.agents.intent_locator_agent import IntentLocatorAgent
from src.agents import model_settings
from src.agents.llm_client import EvrenLLMClient, thinking_for
from src.agents.schemas import ChatAnswerOutput, ChatIntentType, ChatQueryPlan
from src.library.levels import SEVIYELER, YONERGE, varsayilan_kilit
from src.library.profil import adsiz, belge_bul, belge_listesi, kurumla
from src.retrieval.hybrid_retriever import HybridRetriever
from src.utils.grade_conversion import conversion_context
from src.utils.text_excerpt import relevant_excerpt, tr_lower

logger = logging.getLogger(__name__)

LEVEL_LABEL = SEVIYELER

HISTORY_WINDOW = 6          # plana ve cevaba verilen son mesaj sayısı
PREVIOUS_SOURCE_LIMIT = 4   # önceki cevaptan taşınan kaynak sayısı
RELATION_LIMIT = 4          # fikir danışmada aday başına eklenen üst norm / etkilenen madde sayısı
MAX_SOURCES = 16
EK_SORGU_SAYISI = 5         # kipin ikinci aramasından alınan madde sayısı
SOURCE_TEXT_LIMIT = 2200    # prompta giren madde metninin azami uzunluğu (uzunsa soruyla ilgili cümleler seçilir)

# Modelin düşünme (reasoning) aşaması .env'deki LLM_THINKING_STEPS ile adım bazında seçilir (llm_client.thinking_for).
# Soru planı basit bir yeniden yazma + sınıflandırma olduğu için varsayılan olarak düşünmesiz çalışır.
# Cevap adımında niyete göre seçilir: fikir danışmada üst norm sınırı karşılaştırması için düşünme açık kalır.
PLAN_STEP = "sohbet_plan"
ANSWER_STEPS = {
    ChatIntentType.BILGI: "sohbet_bilgi",
    ChatIntentType.SOHBET: "sohbet_sohbet",
    ChatIntentType.DEGISIKLIK_FIKRI: "sohbet_fikir",
}

Emit = Callable[[str, Dict[str, Any]], None]

_YES_RE = re.compile(
    r"^(evet|olur|tamam|tabii|tabi|elbette|dene|deneyelim|deneyin|başlat|başlatalım|yapalım|uygula|onaylıyorum|kabul)\b"
)
_NO_RE = re.compile(r"^(hayır|hayir|gerek yok|vazgeç|vazgec|istemiyorum|şimdilik değil|simdilik degil|kalsın|kalsin)\b")
_LABEL_RE = re.compile(r"\[K(\d+)\]")
# Modelin standart dışı yazdığı etiketler: "(K7, K9)", "[K1, K3]", "(K2 ve K4)", metin içinde çıplak "K7"
_LABEL_GROUP_RE = re.compile(r"[\(\[]\s*(K\d{1,2}(?:\s*(?:,|;|ve|/)\s*K\d{1,2})*)\s*[\)\]]")
_BARE_LABEL_RE = re.compile(r"(?<![\[\w])K(\d{1,2})(?![\]\w])")


def normalize_labels(text: str, valid: Iterable[str] = ()) -> str:
    """Standart dışı kaynak etiketlerini [K#] biçimine çevirir (sonra havuz dışı olanlar silinir).
    Metin içindeki çıplak "K7" yalnızca havuzdaki bir etiketse çevrilir; değilse metne dokunulmaz."""
    valid = set(valid)
    text = _LABEL_GROUP_RE.sub(lambda m: "".join(f"[K{n}]" for n in re.findall(r"K(\d{1,2})", m.group(1))), text)
    return _BARE_LABEL_RE.sub(lambda m: f"[K{m.group(1)}]" if f"K{m.group(1)}" in valid else m.group(0), text)


_tr_lower = tr_lower


def _now() -> str:
    return datetime.now().strftime("%d.%m.%Y %H:%M")


PLAN_SYSTEM_PROMPT = """Sen bir Mevzuat Danışmanı'nın soru çözümleme adımısın. Kullanıcının SON MESAJINI sohbet geçmişiyle birlikte okursun ve iki şey üretirsin:

1) bagimsiz_soru: Sohbet geçmişini bilmeyen bir arama motorunun da anlayacağı, tek başına tam bir soru.
   - "peki o durumda?", "bu madde neyi kapsıyor?", "o süre uzatılabilir mi?" gibi eksik/zamirli ifadeleri,
     geçmişteki konu ve ÖNCEKİ CEVABIN KAYNAKLARI listesindeki belge/madde adlarıyla açık hale getir.
   - Konuyu mevzuatta geçebilecek terimlerle yaz: gündelik ifadeyi, KÜTÜPHANE bilgisinden ve belge adlarından
     yararlanarak resmî karşılığıyla birlikte kullan.
   - Sorunun hangi belgede düzenlendiği belge adlarından açıkça anlaşılıyorsa o belgenin adını yaz; emin değilsen
     belge adı yazma. KÜTÜPHANEDEKİ BELGELER listesinde olmayan bir belge adı uydurma.
   - Kullanıcı yazmadıysa soruya kurum adı ekleme.
   - Yeni ve bağımsız bir soru ise olduğu gibi (gerekirse biraz düzelterek) yaz.

2) niyet:
   - BILGI: Mevzuatta ne yazdığını, bir kuralı, süreyi, koşulu öğrenmek istiyor.
   - DEGISIKLIK_FIKRI: Bir maddeyi değiştirmeyi, eklemeyi, kaldırmayı düşünüyor ve bunun olurluğunu/etkisini soruyor
     ("şöyle değiştirsek ne olur", "bunu yapabilir miyiz", "süreyi uzatmak mümkün mü", "neler etkilenir").
   - ONAY: Bir önceki cevaptaki değişiklik önerisini masada denemeyi kabul ediyor ("evet", "deneyelim", "masada aç").
     Yalnızca BEKLEYEN ÖNERİ "var" ise seçilebilir.
   - SOHBET: Selamlaşma, teşekkür, sistemin ne yaptığını sorma gibi mevzuat dışı mesaj.

hedef_madde_ipucu: Kullanıcı belirli bir belge veya maddeden söz ediyorsa kısa tarifi (belge adı ve madde numarası), yoksa null.
onerilen_degisiklik: Yalnızca DEGISIKLIK_FIKRI ise düşünülen değişikliğin tek cümlelik özeti, değilse null."""


ANSWER_SYSTEM_PROMPT = """Sen Mevzuat Danışmanı'sın. Seçili mevzuat kütüphanesi hakkındaki soruları YALNIZCA sana verilen KAYNAKLAR'a dayanarak cevaplarsın.

KURALLAR:
1. Her bilgi cümlesinden sonra dayandığın kaynağı köşeli parantezle yaz: [K1]; birden fazlaysa [K1][K3].
   Kaynaklarda olmayan bilgi, madde numarası, süre, sayı veya tarih UYDURMA.
2. Kaynaklar soruyu cevaplamaya yetmiyorsa bunu açıkça söyle ("Bu konu kütüphanedeki mevzuatta bulunamadı." gibi),
   yeterli_bilgi=false yap ve genel bilgiyle tahmin yürütme. Kısmen cevaplanabiliyorsa cevaplanabilen kısmı ver, eksik kısmı belirt.
   Soru cevaplanabiliyorsa kütüphanede neyin bulunmadığından söz etme. Kullanıcının adını yazmadığı bir kurumdan bahsetme.
   Kullanıcı açıkça başka bir kurumu soruyorsa kütüphanenin hangi kuruma ait olduğunu tek cümleyle belirt.
   Kurumun kendisiyle ilgili bir soru (ör. türü, yapısı) kaynaklarda yoksa ama kütüphane tanıtımında varsa oradan cevapla,
   bunun "kütüphane tanıtım bilgisi" olduğunu yaz ve kaynak etiketi koyma. Tanıtımı mevzuat hükmü gibi sunma.
3. Normlar hiyerarşisi: her kaynağın yanında norm seviyesi yazar; küçük sayı daha üst normdur
   ("""+ " > ".join(f"{ad} ({n})" for n, ad in SEVIYELER.items()) + """).
   Kaynaklar çelişirse üst normu esas al ve çelişkiyi belirt.
4. BİÇİM: Önce soruyu doğrudan cevaplayan tek bir giriş cümlesi yaz (belge adı ve madde numarasıyla).
   Giriş cümlesi bir sonuç bildirir; soruyu tekrar etmez ve soru cümlesi olamaz.
   Ardından her ayrı hükmü, koşulu, statüyü veya sonucu "- " ile başlayan AYRI bir madde olarak yaz; birden fazla
   hükmü tek uzun paragrafa sığdırma. Başlık (#) kullanma; vurgu için **kalın** kullanabilirsin.
5. ÜSLUP: Resmî ve nesnel idari dil kullan (mevzuat bilgi notu gibi). Konuşma dili, hitap ve dolgu ifadeleri kullanma.
   Kaynaklardaki terimleri aynen kullan; kullanıcının gündelik ifadesinin mevzuattaki karşılığı farklıysa bunu belirt.
6. KAPSAM: Yalnızca sorulana cevap ver. Kaynaklarda dayanağı olmayan değerlendirme, öngörü veya tavsiye ekleme
   (ör. "ilgilileri olumsuz etkileyebilir" gibi kaynaksız yorumlar yasaktır). Soruyla ilgili kaynaklardaki tüm
   hükümleri say (hak kaybı, yaptırım gibi sonuçları atlama); ilgisiz kaynaklara değinme.
   NOT DÖNÜŞÜMÜ bloğu verilse bile, üst normda 100'lük bir sınır yoksa not dönüşümünden ve tablolardan hiç söz etme.
7. Belge adını ve madde numarasını cümlede doğal olarak an (ör. "... Yönetmeliği m.128'e göre ...").
   Kaynak etiketlerini YALNIZCA [K1] biçiminde, cümle sonunda yaz; "(K7, K9)" veya "K7 tablosu" gibi metnin içinde kullanma.
8. Hukuki görüş değil bilgilendirme yaptığını yalnızca gerektiğinde tek cümleyle belirt.
9. kullanilan_kaynaklar alanına cevapta gerçekten dayandığın etiketleri yaz (ör. ["K1", "K3"]).

ÖRNEK CEVAP (hayalî bir belgeyle; yalnızca biçimi ve üslubu örnek al, içeriğini hiçbir cevapta kullanma):
Soru: "Ödünç aldığım cihazı geç getirirsem ne olur?"
Cevap:
Cihaz Kullanım Yönergesi'ne göre süresinde iade edilmeyen cihaz için gecikme işlemi uygulanır (m.9) [K1].
- İade süresini geçiren kullanıcı **gecikmiş kullanıcı** sayılır ve yeni cihaz alamaz (m.9) [K1].
- Gecikme otuz günü aşarsa cihazın bedeli kullanıcıdan tahsil edilir (m.10) [K2]."""


CHANGE_IDEA_RULES = """
BU MESAJ BİR DEĞİŞİKLİK FİKRİDİR. Cevabında sırasıyla:
a) Değiştirilmek istenen maddeyi belirle ve hedef_kaynak alanına etiketini yaz. Hangi madde olduğu belirsizse
   kullanıcıya hangi maddeyi kastettiğini sor ve hedef_kaynak'ı null bırak.
b) Maddenin bugün ne dediğini kısaca özetle.
   Cevabı şu yapıda yaz (kalın etiketler aynen, her başlığın altındaki her husus ayrı "- " maddesi):
   **Mevcut düzenleme:** ... / **Üst norm uyumu:** ... / **Etkilenecek maddeler:** ...
   Etkilenecek madde yoksa son başlığı yazma.
c) Değişikliğin üst normlarla uyumunu değerlendir; üst normun koyduğu sınırları kaynakla göster.
   Süre, sayı, oran, kredi gibi bir sınırı değiştiren fikirlerde üst norm kaynaklarında AYNI KONUDA sayısal bir sınır
   olup olmadığını tek tek kontrol et. Alt düzenleme üst normun koyduğu sınırı aşamaz: aşıyorsa degerlendirme=UYGUN_DEGIL
   yap, üst normdaki sınırı kaynağıyla yaz ve sınırın içinde kalan bir alternatif öner.
   "Değiştirilemez: evet" olan maddeler kurum tarafından değiştirilemez: bunu açıkça söyle, degerlendirme=UYGUN_DEGIL yap
   ve varsa bu maddeye dayanan, değiştirilebilir maddeleri öner.
d) Değişiklikten etkilenebilecek maddeleri (ilişkisi "atıf yapıyor" olan kaynaklar) etiketleriyle say.
e) degerlendirme: UYGUN (sorun görünmüyor) / DIKKAT (yapılabilir ama sınır veya bağlı maddelere dikkat) / UYGUN_DEGIL.
   UYGUN_DEGIL YALNIZCA üst norm sınırı aşılıyorsa veya madde değiştirilemezse seçilir. Bağlı maddelerin de
   güncellenmesi gerekiyorsa bu bir aykırılık değildir: DIKKAT seç ve bağlı maddeleri "Etkilenecek maddeler"de say.
   Değerlendirme kodunu (UYGUN, DIKKAT, UYGUN_DEGIL) cevap metnine YAZMA; arayüz onu ayrıca gösterir.
f) degisiklik_talimati: Değişiklik Masası'na verilecek, emir kipinde, tek başına anlaşılır net talimat
   (ör. "Bağlama süresini altı aydan sekiz aya çıkar."). Madde belirsizse null.
g) Cevabın sonunda "denemek ister misiniz?" diye SORMA; arayüz bunu kendisi soracak."""


SMALL_TALK_RULES = """
BU MESAJ MEVZUAT DIŞI BİR SOHBET MESAJIDIR. Kısaca ve nazikçe cevap ver; gerekiyorsa neler yapabildiğini
(mevzuat sorularını kaynak göstererek cevaplamak, bir değişiklik fikrinin olurluğunu ve etkilerini değerlendirmek)
bir-iki cümleyle anlat. Kaynak etiketi kullanma, kullanilan_kaynaklar boş liste olsun."""


@dataclass(frozen=True)
class SohbetKipi:
    """
    Ajanın başka bir okur için çalışma biçimi: ek kurallar ve cevap modeli dışarıdan verilir, bu dosya konudan
    bağımsız kalır. Kip verildiğinde değişiklik fikri değerlendirilmez, yalnızca yürürlükteki kural anlatılır.
    """

    cevap_kurallari: str
    sohbet_kurallari: str
    cevap_modeli: Type[BaseModel]
    ek_sorgu: str  # aynı konuda yapılan ikinci aramanın kalıbı; {soru} yerine çözümlenmiş soru gelir
    ek_alanlar: Callable[[Any], Dict[str, Any]]


class MevzuatChatAgent:
    """
    Mevzuat Sohbeti sayfasının arkasındaki ajan. Durum tutmaz; sohbet geçmişi her çağrıda verilir.
    `kip` verilirse cevaplar o okura göre yazılır (SohbetKipi).
    """

    def __init__(
        self,
        retriever: HybridRetriever,
        llm_client: Optional[EvrenLLMClient] = None,
        kip: Optional[SohbetKipi] = None,
    ) -> None:
        self.kip = kip
        self.retriever = retriever
        self.corpus = retriever.corpus
        self.llm = llm_client or EvrenLLMClient()
        self.doc_index = self.corpus.doc_index

    # ------------------------------------------------------------------
    # Yardımcılar
    # ------------------------------------------------------------------
    def _is_locked(self, mevzuat_id: str, norm_seviyesi: int) -> bool:
        info = self.doc_index.get(str(mevzuat_id or ""))
        if info is not None:
            return bool(info.get("degistirilemez"))
        return varsayilan_kilit(norm_seviyesi or YONERGE)

    def _explicit_article(self, texts: List[str]) -> Optional[Dict[str, Any]]:
        """
        Soruda belge adı ve madde numarası açıkça yazılmışsa (ör. "... yönetmeliği 35. madde")
        o maddeyi LLM'siz çözer. Anlamsal arama, soru bir alıntıya dayanıyorsa (ör. "Senatonun
        belirlediği usul ve esaslar") aynı ifadeyi taşıyan başka maddeleri getirip adı geçen maddeyi
        kaçırabiliyordu. Belge adı yoksa tahmin yapılmaz.
        """
        for raw in texts:
            low = tr_lower(raw or "")
            if not low:
                continue
            prefix = belge_bul(self.corpus, low)
            ref = IntentLocatorAgent._extract_explicit_madde_no(low)  # noqa: SLF001
            if prefix and ref:
                art = self.retriever.get_local_article(f"madde:{prefix}_{ref[0]}{ref[1]}")
                if art:
                    return art
        return None

    def _source_item(self, art: Dict[str, Any], relation: str) -> Dict[str, Any]:
        level = int(art.get("norm_seviyesi") or YONERGE)
        return {
            "madde_id": art["madde_id"],
            "mevzuat_id": art.get("mevzuat_id", ""),
            "mevzuat_adi": art.get("mevzuat_adi", ""),
            "madde_no": art.get("madde_no", ""),
            "madde_basligi": art.get("madde_basligi", ""),
            "norm_seviyesi": level,
            "degistirilemez": self._is_locked(art.get("mevzuat_id", ""), level),
            "iliski": relation,
            "_metin": art.get("tam_metin", ""),
        }

    @staticmethod
    def _last_assistant(history: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        for msg in reversed(history):
            if msg.get("role") == "assistant":
                return msg
        return None

    @staticmethod
    def _history_text(history: List[Dict[str, Any]]) -> str:
        lines: List[str] = []
        for msg in history[-HISTORY_WINDOW:]:
            who = "Kullanıcı" if msg.get("role") == "user" else "Asistan"
            text = re.sub(r"\s+", " ", str(msg.get("content", "")))[:700]
            lines.append(f"{who}: {text}")
        return "\n".join(lines) or "(yok — bu sohbetin ilk mesajı)"

    @staticmethod
    def _sources_line(sources: List[Dict[str, Any]]) -> str:
        if not sources:
            return "(yok)"
        return "; ".join(
            f"{s.get('mevzuat_adi', '')} — {s.get('madde_no', '')} ({s.get('madde_basligi', '')})" for s in sources
        )

    def _reply(self, content: str, niyet: str, **extra: Any) -> Dict[str, Any]:
        msg = {
            "role": "assistant",
            "content": content,
            "niyet": niyet,
            "kaynaklar": [],
            "yeterli_bilgi": True,
            "proposal": None,
            "timestamp": _now(),
        }
        msg.update(extra)
        return msg

    # ------------------------------------------------------------------
    # Ana akış
    # ------------------------------------------------------------------
    def answer(self, history: List[Dict[str, Any]], message: str, emit: Optional[Emit] = None) -> Dict[str, Any]:
        """
        `history`: bu mesajdan ÖNCEKİ sohbet mesajları (yerinde güncellenebilir: reddedilen önerinin durumu).
        Dönen sözlük, sohbete eklenecek asistan mesajıdır.
        `emit(tur, veri)`: verilirse ara olaylar yayılır (akışlı arayüz için):
          ("status", {"stage": "plan"|"arama"|"dusunuyor"|"yaziyor", "text": ...}) ve ("delta", {"text": ...}).
        """
        t0 = time.perf_counter()

        def _emit(kind: str, **data: Any) -> None:
            if emit is not None:
                try:
                    emit(kind, data)
                except Exception:  # noqa: BLE001 — arayüz tarafındaki hata cevabı bozmasın
                    # İstemci bağlantıyı kapatınca her pakette tekrarlanabilir; bu yüzden ayrıntı düzeyinde
                    logger.debug("Akış olayı iletilemedi (%s)", kind, exc_info=True)
        text = (message or "").strip()
        last = self._last_assistant(history)
        pending = (last or {}).get("proposal") if last and not self.kip else None
        pending_index = history.index(last) if (last is not None and pending and pending.get("status") == "BEKLIYOR") else None

        # 0. Bekleyen öneriye kısa evet / hayır cevabı (LLM'e gerek yok)
        low = _tr_lower(text)
        if pending_index is not None and len(low) <= 60:
            if _YES_RE.match(low):
                return self._reply(
                    f"Tamam. **{pending.get('label', '')}** için önerilen değişikliği Değişiklik Masası'nda yeni bir çalışma olarak başlatıyorum.",
                    ChatIntentType.ONAY.value,
                    start_draft_for=pending_index,
                )
            if _NO_RE.match(low):
                pending["status"] = "REDDEDILDI"
                return self._reply(
                    "Peki, değişikliği masada denemiyoruz. Başka bir sorunuz ya da denemek istediğiniz bir fikir varsa yazabilirsiniz.",
                    ChatIntentType.SOHBET.value,
                )

        prev_sources = list((last or {}).get("kaynaklar") or [])

        # 1. Soru planı
        plan_baglami = " ".join([text, *(str(m.get("content", ""))[:300] for m in history[-2:])])
        onceki_belgeler = [s.get("mevzuat_id", "") for s in prev_sources]
        plan_prompt = (
            f"SOHBET GEÇMİŞİ:\n{self._history_text(history)}\n\n"
            f"ÖNCEKİ CEVABIN KAYNAKLARI: {self._sources_line(prev_sources)}\n"
            f"BEKLEYEN ÖNERİ: {'var — ' + str(pending.get('label', '')) + ': ' + str(pending.get('talimat', '')) if pending_index is not None else 'yok'}\n\n"
            f"KÜTÜPHANEDEKİ BELGELER:\n{belge_listesi(self.corpus, plan_baglami, onceki_belgeler, kod=False)}\n\n"
            f"SON MESAJ: {text}"
        )
        _emit("status", stage="plan", text="Soru çözümleniyor")
        plan = self.llm.generate_structured_output(
            kurumla(PLAN_SYSTEM_PROMPT, self.corpus), plan_prompt, ChatQueryPlan, temperature=0.0, thinking=thinking_for(PLAN_STEP)
        )
        plan_ms = float(self.llm.last_call_metrics.get("llm_latency_ms", 0.0))

        if plan.niyet == ChatIntentType.ONAY:
            if pending_index is not None:
                return self._reply(
                    f"Tamam. **{pending.get('label', '')}** için önerilen değişikliği Değişiklik Masası'nda yeni bir çalışma olarak başlatıyorum.",
                    ChatIntentType.ONAY.value,
                    start_draft_for=pending_index,
                )
            plan.niyet = ChatIntentType.SOHBET
        if self.kip and plan.niyet == ChatIntentType.DEGISIKLIK_FIKRI:
            plan.niyet, plan.onerilen_degisiklik = ChatIntentType.BILGI, None

        # 2. Kaynak havuzu
        pool: Dict[str, Dict[str, Any]] = {}
        retrieval_ms = 0.0
        if plan.niyet != ChatIntentType.SOHBET:
            query = plan.bagimsiz_soru
            if plan.hedef_madde_ipucu and plan.hedef_madde_ipucu.lower() not in query.lower():
                query = f"{query} ({plan.hedef_madde_ipucu})"
            _emit("status", stage="arama", text="Mevzuat taranıyor")
            t_r = time.perf_counter()
            results = self.retriever.retrieve(query, top_n=int(model_settings.get("chat_source_count")), vector_top_k=20)
            retrieval_ms = round((time.perf_counter() - t_r) * 1000, 2)
            # Soruda adı geçen madde her zaman ilk kaynaktır (arama onu kaçırsa bile)
            explicit = self._explicit_article([text, plan.hedef_madde_ipucu or "", plan.bagimsiz_soru])
            if explicit:
                pool[explicit["madde_id"]] = self._source_item(explicit, "Soruda adı geçen madde")
            if self.kip:
                results = results + self.retriever.retrieve(self.kip.ek_sorgu.format(soru=query), top_n=EK_SORGU_SAYISI, vector_top_k=20)
            for r in results:
                pool.setdefault(r["madde_id"], self._source_item(r, "Arama sonucu"))
            for s in prev_sources[:PREVIOUS_SOURCE_LIMIT]:
                art = self.retriever.get_local_article(s.get("madde_id", ""))
                if art and art["madde_id"] not in pool:
                    pool[art["madde_id"]] = self._source_item(art, "Önceki cevapta kullanıldı")

            if plan.niyet == ChatIntentType.DEGISIKLIK_FIKRI:
                seeds = ([explicit["madde_id"]] if explicit else []) + [
                    r["madde_id"] for r in results[:2] if not explicit or r["madde_id"] != explicit["madde_id"]
                ]
                if prev_sources:
                    seeds.append(prev_sources[0].get("madde_id", ""))
                for seed in [s for s in seeds if s]:
                    seed_label = f"{pool[seed]['mevzuat_adi']} {pool[seed]['madde_no']}" if seed in pool else seed
                    rel = self.retriever.article_relations(seed, limit=RELATION_LIMIT)
                    for art in rel["ust_normlar"]:
                        if len(pool) < MAX_SOURCES and art["madde_id"] not in pool:
                            pool[art["madde_id"]] = self._source_item(art, f"{seed_label} maddesinin dayandığı üst norm")
                    for art in rel["etkilenenler"]:
                        if len(pool) < MAX_SOURCES and art["madde_id"] not in pool:
                            pool[art["madde_id"]] = self._source_item(
                                art, f"{seed_label} maddesine atıf yapıyor — değişiklikten etkilenebilir"
                            )

            elif explicit and "etkile" in tr_lower(text):
                # "Bu maddeyi değiştirirsek neler etkilenir?" bilgi sorusu olarak sınıflansa da atıf ilişkileri gerekir
                label = f"{explicit['mevzuat_adi']} {explicit['madde_no']}"
                rel = self.retriever.article_relations(explicit["madde_id"], limit=RELATION_LIMIT)
                for art in rel["etkilenenler"]:
                    if len(pool) < MAX_SOURCES and art["madde_id"] not in pool:
                        pool[art["madde_id"]] = self._source_item(art, f"{label} maddesine atıf yapıyor — değişiklikten etkilenebilir")
                for art in rel["ust_normlar"]:
                    if len(pool) < MAX_SOURCES and art["madde_id"] not in pool:
                        pool[art["madde_id"]] = self._source_item(art, f"{label} maddesinin dayandığı üst norm")

        # Not dönüşümü: mesajda 4'lük not geçiyorsa tablolardan kesin hesap + tablo maddeleri kaynak olarak
        conversion_note, conv_ids = (None, [])
        if plan.niyet != ChatIntentType.SOHBET:
            conversion_note, conv_ids = conversion_context(
                self.corpus.grade_tables,
                [text, plan.bagimsiz_soru, plan.onerilen_degisiklik or ""],
                [s["_metin"] for s in pool.values()],
                only_if_relevant=True,
            )
        conv_items: List[Dict[str, Any]] = []
        for mid in conv_ids:
            art = self.retriever.get_local_article(mid)
            if art:
                relation = (
                    "Not dönüşümünde hangi tablonun kullanılacağını belirler"
                    if mid == (self.corpus.grade_tables.get("kural") or {}).get("madde_id") else "Not dönüşüm tablosu"
                )
                conv_items.append(pool.pop(mid, None) or self._source_item(art, relation))
        base = list(pool.values())
        sources = base[: MAX_SOURCES - len(conv_items)] + conv_items
        for i, s in enumerate(sources, start=1):
            s["label"] = f"K{i}"
        by_label = {s["label"]: s for s in sources}

        # 3. Cevap
        system = ANSWER_SYSTEM_PROMPT
        if plan.niyet == ChatIntentType.DEGISIKLIK_FIKRI:
            system += "\n" + CHANGE_IDEA_RULES
        elif plan.niyet == ChatIntentType.SOHBET:
            system += "\n" + (self.kip.sohbet_kurallari if self.kip else SMALL_TALK_RULES)
        if self.kip and plan.niyet != ChatIntentType.SOHBET:
            system += "\n" + self.kip.cevap_kurallari
        cevap_modeli = self.kip.cevap_modeli if self.kip else ChatAnswerOutput

        system = kurumla(system, self.corpus)

        excerpt_query = adsiz(" ".join(x for x in (text, plan.bagimsiz_soru, plan.onerilen_degisiklik or "") if x), self.corpus)
        source_blocks = []
        for s in sources:
            body = relevant_excerpt(s["_metin"], (self.kip.ek_sorgu.format(soru=excerpt_query) if self.kip else excerpt_query), SOURCE_TEXT_LIMIT)
            source_blocks.append(
                f"[{s['label']}] {s['mevzuat_adi']} — {s['madde_no']} ({s['madde_basligi'] or 'başlıksız'})\n"
                f"Norm seviyesi: {s['norm_seviyesi']} ({LEVEL_LABEL.get(s['norm_seviyesi'], '')}) | "
                f"Değiştirilemez: {'evet' if s['degistirilemez'] else 'hayır'} | İlişki: {s['iliski']}\n{body}"
            )
        answer_prompt = (
            f"SOHBET GEÇMİŞİ:\n{self._history_text(history)}\n\n"
            f"KULLANICININ MESAJI: {text}\n"
            f"BAĞIMSIZ HALİ: {plan.bagimsiz_soru}\n"
            + (f"DÜŞÜNÜLEN DEĞİŞİKLİK: {plan.onerilen_degisiklik}\n" if plan.onerilen_degisiklik else "")
            + "\nKAYNAKLAR:\n"
            + ("\n---\n".join(source_blocks) if source_blocks else "(kaynak yok)")
            + (
                f"\n\n{conversion_note}\n(Bu hesapları kullanırken dayandığın tablo maddesinin ve hangi tablonun "
                "uygulanacağını belirleyen maddenin kaynak etiketlerini göster. Bu bilgiyi YALNIZCA soru 4'lük bir notu 100'lük bir "
                "sınırla karşılaştırmayı gerektiriyorsa kullan; gerektirmiyorsa not dönüşümünden hiç söz etme.)"
                if conversion_note else ""
            )
        )
        answer_thinking = thinking_for(ANSWER_STEPS.get(plan.niyet, "sohbet_fikir"))
        if emit is None:
            out = self.llm.generate_structured_output(
                system, answer_prompt, cevap_modeli, temperature=0.1, thinking=answer_thinking
            )
        else:
            state = {"thinking_sent": False, "writing_sent": False}

            def _on_reasoning() -> None:
                if not state["thinking_sent"]:
                    state["thinking_sent"] = True
                    _emit("status", stage="dusunuyor", text="Kaynaklar değerlendiriliyor")

            def _on_delta(piece: str) -> None:
                if not state["writing_sent"]:
                    state["writing_sent"] = True
                    _emit("status", stage="yaziyor", text="Cevap yazılıyor")
                _emit("delta", text=piece)

            _emit("status", stage="dusunuyor" if answer_thinking else "yaziyor",
                  text="Kaynaklar değerlendiriliyor" if answer_thinking else "Cevap hazırlanıyor")
            out = self.llm.stream_structured_output(
                system, answer_prompt, cevap_modeli, stream_field="cevap",
                on_delta=_on_delta, on_reasoning=_on_reasoning, temperature=0.1, thinking=answer_thinking,
            )
        answer_metrics = dict(self.llm.last_call_metrics)
        answer_ms = float(answer_metrics.get("llm_latency_ms", 0.0))

        # 4. Doğrulama: yalnızca havuzdaki etiketler kalır
        content = normalize_labels(out.cevap.strip(), by_label)
        content = _LABEL_RE.sub(lambda m: m.group(0) if f"K{m.group(1)}" in by_label else "", content)
        used: List[str] = []
        for lab in [f"K{n}" for n in _LABEL_RE.findall(content)] + [
            str(x).strip().strip("[]").upper() for x in out.kullanilan_kaynaklar
        ]:
            if lab in by_label and lab not in used:
                used.append(lab)

        proposal = None
        target = by_label.get(str(getattr(out, "hedef_kaynak", None) or "").strip().strip("[]").upper())
        if plan.niyet == ChatIntentType.DEGISIKLIK_FIKRI and target is not None:
            if target["label"] not in used:
                used.insert(0, target["label"])
            if not target["degistirilemez"] and (out.degisiklik_talimati or "").strip():
                proposal = {
                    "madde_id": target["madde_id"],
                    "mevzuat_id": target["mevzuat_id"],
                    "label": f"{target['mevzuat_adi']} — {target['madde_no']}",
                    "talimat": out.degisiklik_talimati.strip(),
                    "degerlendirme": (out.degerlendirme.value if out.degerlendirme else "DIKKAT"),
                    "status": "BEKLIYOR",
                }

        def _public(s: Dict[str, Any]) -> Dict[str, Any]:
            return {k: v for k, v in s.items() if not k.startswith("_")}

        used_sorted = sorted(used, key=lambda lab: int(lab[1:]))
        return self._reply(
            content,
            plan.niyet.value,
            bagimsiz_soru=plan.bagimsiz_soru,
            kaynaklar=[_public(by_label[lab]) for lab in used_sorted],
            diger_kaynaklar=[_public(s) for s in sources if s["label"] not in used],
            yeterli_bilgi=bool(out.yeterli_bilgi),
            degerlendirme=None if self.kip or not out.degerlendirme else out.degerlendirme.value,
            proposal=proposal,
            **(self.kip.ek_alanlar(out) if self.kip else {}),
            metrics={
                "plan_ms": round(plan_ms, 1),
                "retrieval_ms": retrieval_ms,
                "answer_ms": round(answer_ms, 1),
                "answer_first_token_ms": answer_metrics.get("first_token_ms"),
                "answer_thinking": answer_thinking,
                "total_ms": round((time.perf_counter() - t0) * 1000, 1),
            },
        )
