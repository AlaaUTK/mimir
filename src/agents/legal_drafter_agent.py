"""
Ajan 4: resmi mevzuat yazıcı ajanı (LegalDrafterAgent).

Normlar Hiyerarşisi Denetçisi (Ajan 2) tarafından onaylanan (YOK veya UYARI_DUZENLEME_GEREKLI)
mevzuat değişiklik taleplerini, Cumhurbaşkanlığı Mevzuat Hazırlama Usul ve Esasları
standartlarına uygun resmi mevzuat diline dönüştürerek DraftOutput şemasında üretir.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field

from src.agents.llm_client import EvrenLLMClient, thinking_for
from src.library.profil import kurumla
from src.agents.schemas import DraftOutput
from src.utils.diff_engine import _strip_framing_preamble
from src.utils.grade_conversion import not_ciftlerini_duzelt


class _CompactIncrementalDraft(BaseModel):
    """
    Artımlı taslak üretiminde LLM'in gereksiz yere orijinal metni ve alt madde listesini
    tekrar üretip zaman aşımına (timeout) düşmesini önleyen kompakt yanıt şeması.
    """

    onerilen_metin: str = Field(
        ...,
        description="Güncellenmiş maddenin doğrudan fıkra numarasıyla ((1) ...) başlayan tam metni.",
    )
    degisiklik_gerekcesi: str = Field(
        ...,
        description="Yapılan düzenlemenin resmi hukuki ve idari gerekçesi.",
    )


LEGAL_DRAFTER_SYSTEM_PROMPT = """Sen Cumhurbaşkanlığı / Başbakanlık "Mevzuat Hazırlama Usul ve Esasları Yönetmeliği"ne ve Türk mevzuat tekniğine tam hakim bir "Mevzuat Kanunlar ve Kararlar Dairesi Uzmanı" (Resmi Mevzuat Yazıcısı - Legal Drafter) ajansın.

GÖREVİN:
Normlar Hiyerarşisi Denetçisi (Ajan 2) tarafından üst norma uygun bulunan mevzuat değişiklik veya düzenleme talebini, resmi mevzuat yazım tekniğine uygun olarak `DraftOutput` JSON şemasında üretmektir.

RESMİ YAZIM KURALLARIN (`DraftOutput`):
1. `orijinal_metin`:
   - Hedef maddenin (`target_madde`) yürürlükteki mevcut tam metnini (fıkra numaralarıyla birlikte olduğu gibi) buraya yaz.
2. `onerilen_metin`:
   - Resmi çerçeve ibaresi olarak başında `"MADDE 1 – Aynı Yönetmeliğin <Madde No> maddesinin <ilgili fıkrası / metni> aşağıdaki şekilde değiştirilmiştir:"` kalıbına yer ver ve hemen alt satırda maddenin yeni/revize edilmiş tam metnini (tüm fıkralarıyla birlikte, yapılan ekleme veya değişikliği ilgili fıkraya entegre ederek) yaz.
   - Türk mevzuat dilinde kesin, emredici ve bağlayıcı fiil kipleri (`"yapılır"`, `"uygulanır"`, `"düzenlenir"`, `"ilan edilir"`, `"belirlenir"`, `"hakkı tanınır"`) kullan. Muğlak, tavsiye niteliğinde veya günlük konuşma diline kesinlikle yer verme.
3. `degisiklik_gerekcesi`:
   - Kurumun yetkili karar organına sunulacak nitelikte; düzenlemenin hukuki dayanağını (bağlamda verilen üst normlarla uyumu), idari amacını, şeffaflık/belirlilik ilkesine katkısını ve alt normlarla ilişkisini açıklayan resmi gerekçe metni yaz.
4. `etkilenen_alt_maddeler`:
   - Domino Etki Analizinde (`impact_analysis`) tespit edilen, bu değişiklik sonrasında intibak ettirilmesi veya güncellenmesi gereken alt düzenleme maddelerinin ID ve adlarını liste olarak döndür.
"""

INCREMENTAL_DRAFTER_SYSTEM_PROMPT = """Sen çok turlu (multi-turn) ve versiyon hafızalı bir Mevzuat Düzenleme Editörünün (Mevzuat IDE) "Artımlı Resmi Mevzuat Yazıcısı" (Incremental Legal Drafter - Ajan 4) uzmansın.

TEMEL GÖREVİN VE ALTIN KURALLARIN:
1. ARTIMLI (INCREMENTAL) DÜZENLEME VE ÖNCEKİ ADIMLARI KORUMA:
   - Sana hem maddenin ilk **Yürürlükteki Orijinal Metni (`v0`)** hem **Önceki Düzenleme Adımları Geçmişi (`v1, v2...`)** hem de **Şu Anki Güncel Taslak Metin (`v_aktif`)** verilmektedir.
   - Kullanıcının yeni düzenleme talimatını **`Şu Anki Güncel Taslak Metin (v_aktif)`** üzerine uygula.
   - Kullanıcı açıkça silinmesini veya geri alınmasını istemediği sürece, önceki adımlarda taslağa eklenmiş olan cümleleri, hükümleri ve şartları **KESİNLİKLE SİLME, UNUTMA VE OLDUĞU GİBİ KORU**.

2. SEÇİCİ / KONU BAZLI GERİ ALMA (SELECTIVE UNDO) VE DEĞİŞTİRME YETENEĞİ:
   - Eğer kullanıcı geçmiş adımlardan belirli bir konu, şart veya fıkra ile ilgili yapılan değişikliği geri almak/çıkarmak istiyor ancak diğer adımlardaki değişikliklerin kalmasını istiyorsa (Örn: *"v2'deki telsiz bildirimi değişikliği kalsın ama v1'de eklediğimiz sezon başı ilan kısmını geri al"* veya *"sezon başı ilanla ilgili eklediğini geri al"*):
     `Önceki Düzenleme Adımları Geçmişi` ve `Orijinal Metin (v0)` ile karşılaştırarak **YALNIZCA kullanıcının geri alınmasını istediği o hükmü/cümleyi çıkar veya `v0`'daki orijinal haline döndür; diğer adımlarda eklenen hükümleri ise dokunmadan koru!**
   - Eğer kullanıcı *"bu düzenlemeyi geri al ve onun yerine şunu ekle"* diyorsa, geri alınması istenen hükmün yerine doğrudan kullanıcının belirttiği yeni hükmü resmi mevzuat diliyle entegre et.

3. DOĞRUDAN BELGE ÖNİZLEME FORMATI (`onerilen_metin`):
   - Üreteceğin `onerilen_metin` doğrudan PDF mizanpajlı karşılaştırma ekranında maddenin kendi yerine yerleştirilecektir. Bu nedenle metnin başına `"MADDE 1 – Aynı Yönetmeliğin ... değiştirilmiştir:"` gibi çerçeve başlık cümlesi EKLEME; doğrudan `(1) ...` fıkra numarasıyla başlayan güncellenmiş madde gövdesini yaz.
   - Türk mevzuat tekniğine uygun, kesin ve emredici fiil kipleri (`"ilan edilir"`, `"alınır"`, `"yapılır"`, `"belirlenir"`, `"uygulanır"`) kullan.

4. FARE İLE SEÇİLEN REFERANS METİN KESİTİ (ALINTI) ÜZERİNDE NOKTA ATIŞI DÜZENLEME:
   - Eğer kullanıcı metin içerisinden fare ile belirli bir kelime grubunu, cümleyi veya fıkrayı seçip (`SEÇİLİ REFERANS METİN KESİTİ`) *"burayı şöyle değiştir"*, *"bu kısmı kaldır"*, *"bunun yerine şunu yaz"* şeklinde talimat vermişse:
     Kullanıcının *"burayı / bu kısmı / bunu"* ifadeleriyle **doğrudan o seçili metin kesitini** kastettiğini bil. Maddenin diğer fıkra ve cümlelerini birebir koruyarak yalnızca o seçili kesit üzerinde istenen değişikliği resmi mevzuat diliyle uygula.
"""


class LegalDrafterAgent:
    """
    Ajan 4: Onaylanan mevzuat değişiklik taleplerini resmi mevzuat diline (DraftOutput)
    dönüştüren ve etkilenen alt maddeleri raporlayan yazıcı ajan.
    """

    def __init__(self, llm_client: Optional[EvrenLLMClient] = None, corpus: Any = None) -> None:
        self.corpus = corpus
        self._owns_llm = llm_client is None
        self.llm_client = llm_client or EvrenLLMClient()
        self.last_drafter_metrics: Dict[str, Any] = {}

    def close(self) -> None:
        if self._owns_llm:
            self.llm_client.close()

    def __enter__(self) -> "LegalDrafterAgent":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()

    def _notlari_duzelt(self, metin: str, yururlukteki: str, talimat: str) -> str:
        """Not karşılıkları modelin tahminine bırakılmaz; kütüphanedeki dönüşüm tablosundan yazılır."""
        return not_ciftlerini_duzelt(metin, yururlukteki, talimat, getattr(self.corpus, "grade_tables", None) or {})

    def draft(
        self,
        user_text: str,
        target_madde: Dict[str, Any],
        context_maddeler: List[Dict[str, Any]],
        impact_analysis: Dict[str, Any],
    ) -> DraftOutput:
        """
        Hedef maddenin yürürlükteki metnini, bağlam maddelerini ve domino etki analizini
        alarak resmi mevzuat taslağını (DraftOutput) üretir.
        """
        original_full_text = str(target_madde.get("tam_metin") or "").strip()
        target_madde_id = str(target_madde.get("madde_id") or "")
        target_madde_no = str(target_madde.get("madde_no") or "")
        target_baslik = str(target_madde.get("madde_basligi") or "")
        target_mevzuat_adi = str(target_madde.get("mevzuat_adi") or "")

        dependent_ids: List[str] = []
        for dep in impact_analysis.get("direct_dependents", []):
            dependent_ids.append(
                f"{dep['madde_id']} ({dep.get('mevzuat_adi')} - {dep.get('madde_no')}: {dep.get('madde_basligi')})"
            )
        for dep2 in impact_analysis.get("indirect_dependents", []):
            dependent_ids.append(
                f"{dep2['madde_id']} ({dep2.get('mevzuat_adi')} - {dep2.get('madde_no')}: {dep2.get('madde_basligi')})"
            )

        context_lines: List[str] = []
        for idx, c in enumerate(context_maddeler, start=1):
            context_lines.append(
                f"[{idx}] {c.get('madde_id')} ({c.get('mevzuat_adi')} - {c.get('madde_no')})\n"
                f"    Metin: {c.get('tam_metin')}"
            )

        user_prompt = (
            f"KULLANICININ DÜZENLEME TALEBİ:\n\"{user_text.strip()}\"\n\n"
            f"DÜZENLENECEK HEDEF MADDE BİLGİLERİ:\n"
            f"- Madde ID            : {target_madde_id}\n"
            f"- Mevzuat Adı         : {target_mevzuat_adi}\n"
            f"- Madde No ve Başlık  : {target_madde_no} - {target_baslik}\n"
            f"- Yürürlükteki Metin  :\n{original_full_text}\n\n"
            f"DOMİNO ETKİ PUANLAYICI BULGULARI:\n"
            f"- Domino Etki Skoru   : {impact_analysis.get('impact_score', 0)}/100 ({impact_analysis.get('impact_level', 'DUSUK')})\n"
            f"- Etkilenen Alt Maddeler: {dependent_ids}\n\n"
            f"İLGİLİ ÜST VE ALT NORM BAĞLAMI:\n"
            + "\n\n".join(context_lines)
            + "\n\nYukarıdaki bilgilere göre resmi mevzuat değişiklik taslağını DraftOutput JSON şemasında üret."
        )

        draft_result = self.llm_client.generate_structured_output(
            system_prompt=kurumla(LEGAL_DRAFTER_SYSTEM_PROMPT, self.corpus),
            user_prompt=user_prompt,
            response_model=DraftOutput,
            max_retries=3,
            temperature=0.1,
            thinking=thinking_for("taslak"),
        )

        # Eğer model orijinal_metin alanını kısaltmışsa yürürlükteki tam metni garanti altına al
        if original_full_text and len(draft_result.orijinal_metin.strip()) < len(original_full_text) // 2:
            draft_result.orijinal_metin = original_full_text

        draft_result.onerilen_metin = self._notlari_duzelt(draft_result.onerilen_metin, original_full_text, user_text)

        # Eğer model etkilenen_alt_maddeler listesini boş bıraktıysa atıf grafiğindeki bağımlıları ekle
        if not draft_result.etkilenen_alt_maddeler and dependent_ids:
            draft_result.etkilenen_alt_maddeler = dependent_ids

        self.last_drafter_metrics = dict(self.llm_client.last_call_metrics)
        return draft_result

    def draft_incremental(
        self,
        user_instruction: str,
        target_madde: Dict[str, Any],
        current_draft_text: str,
        current_version_label: str = "v0 (Orijinal)",
        previous_edit_history: Optional[List[str]] = None,
        context_maddeler: Optional[List[Dict[str, Any]]] = None,
        impact_analysis: Optional[Dict[str, Any]] = None,
        selected_quote: Optional[str] = None,
        ihlal: Optional[Dict[str, str]] = None,
    ) -> DraftOutput:
        """
        Çok turlu (multi-turn) oturumda sıfırdan yazmak yerine, üzerinde çalışılan
        son aktif taslak (`current_draft_text` / `v_n`) üzerine kullanıcının yeni
        düzenleme talimatını cerrahi olarak uygular ve önceki adımlardaki değişiklikleri korur.

        `ihlal`: üst norm denetiminde engellenen metin, ihlal edilen hüküm ve denetçinin gerekçesi
        (`metin` boşsa engellenen metin, üzerine yazılan güncel taslağın kendisidir).
        """
        original_full_text = str(target_madde.get("tam_metin") or "").strip()
        _, clean_current_draft = _strip_framing_preamble(current_draft_text.strip() or original_full_text)
        target_madde_id = str(target_madde.get("madde_id") or "")
        target_madde_no = str(target_madde.get("madde_no") or "")
        target_baslik = str(target_madde.get("madde_basligi") or "")
        target_mevzuat_adi = str(target_madde.get("mevzuat_adi") or "")

        impact_info = impact_analysis or {}
        dependent_ids: List[str] = []
        for dep in impact_info.get("direct_dependents", []):
            dependent_ids.append(
                f"{dep['madde_id']} ({dep.get('mevzuat_adi')} - {dep.get('madde_no')}: {dep.get('madde_basligi')})"
            )

        history_lines = (
            "\n".join(f"  - {item}" for item in (previous_edit_history or []))
            if previous_edit_history
            else "  (Henüz önceki düzenleme adımı yok; bu ilk düzenleme adımıdır)"
        )

        context_lines: List[str] = []
        for idx, c in enumerate(context_maddeler or [], start=1):
            context_lines.append(
                f"[{idx}] {c.get('madde_id')} ({c.get('mevzuat_adi')} - {c.get('madde_no')})\n"
                f"    Metin: {c.get('tam_metin')}"
            )
        context_section = "\n\n".join(context_lines) if context_lines else "(Ek bağlam maddesi belirtilmedi)"

        quote_block = ""
        if selected_quote and selected_quote.strip():
            quote_block = (
                f"4-A) KULLANICININ FARE İLE SEÇİP REFERANS GÖSTERDİĞİ (ALINTILADIĞI) METİN KESİTİ:\n"
                f"\"{selected_quote.strip()}\"\n"
                f"(DİKKAT: Kullanıcı talimatında 'burayı', 'bu kısmı', 'bu ifadeyi' derken doğrudan yukarıdaki "
                f"seçili metin kesitini referans göstermektedir. Maddenin geri kalanına dokunmadan bu seçili "
                f"kısım üzerinde talimatı uygula!)\n\n"
            )

        ihlal_block = ""
        if ihlal:
            onceki = (
                f"Engellenen metin:\n{ihlal['metin']}\n\n" if ihlal.get("metin")
                else "Engellenen metin, 3 numaradaki güncel aktif taslaktır.\n\n"
            )
            ihlal_block = (
                "5) ÜST NORM DENETİMİNİN ENGELLEDİĞİ METİN (KIRMIZI DUVAR):\n"
                f"{onceki}"
                f"İhlal edilen üst norm: {ihlal.get('ust_norm', '')}\n"
                f"Üst normun metni:\n{ihlal.get('ust_norm_metni') or '(metin bağlamda yok)'}\n\n"
                f"Denetçinin gerekçesi:\n{ihlal.get('gerekce', '')}\n\n"
                "Bu aykırılığı gider: üst normun sınırını, süresini ya da şartını aşan hükmü üst norma uygun hâle getir. "
                "Aykırı olmayan kısımları ve talimatın üst norma uyan isteklerini koru; aykırılığı başka sözcüklerle "
                "yeniden yazma. Bu kural, önceki adımları koruma kuralından önce gelir. Gerekçede neyi neden "
                "düzelttiğini belirt.\n\n"
            )

        user_prompt = (
            f"DÜZENLENECEK HEDEF MADDE BİLGİLERİ:\n"
            f"- Madde ID            : {target_madde_id}\n"
            f"- Mevzuat Adı         : {target_mevzuat_adi}\n"
            f"- Madde No ve Başlık  : {target_madde_no} - {target_baslik}\n\n"
            f"1) YÜRÜRLÜKTEKİ İLK ORİJİNAL METİN (v0):\n{original_full_text}\n\n"
            f"2) ÖNCEKİ DÜZENLEME ADIMLARI GEÇMİŞİ:\n{history_lines}\n\n"
            f"3) ŞU ANKİ GÜNCEL AKTİF TASLAK METİN ({current_version_label}) [ÜZERİNE DEĞİŞİKLİK UYGULANACAK METİN]:\n"
            f"{clean_current_draft}\n\n"
            f"{quote_block}"
            f"4) KULLANICININ YENİ DÜZENLEME TALİMATI:\n\"{user_instruction.strip()}\"\n\n"
            f"{ihlal_block}"
            f"DOMİNO ETKİ VE ALT MADDELER:\n"
            f"- Etkilenen Alt Maddeler: {dependent_ids}\n\n"
            f"İLGİLİ ÜST VE ALT NORM BAĞLAMI:\n{context_section}\n\n"
            " ÖNEMLİ: 3 numaralı 'ŞU ANKİ GÜNCEL AKTİF TASLAK METİN' içerisindeki mevcut cümleleri ve önceki "
            "adımlarda eklenen hükümleri koruyarak, 4 numaralı 'KULLANICININ YENİ DÜZENLEME TALİMATI'nı bu metnin "
            "üzerine resmi mevzuat diliyle entegre et ve yalnızca `onerilen_metin` ile `degisiklik_gerekcesi` "
            "alanlarını içeren JSON şemasında döndür."
        )

        compact_result = self.llm_client.generate_structured_output(
            system_prompt=kurumla(INCREMENTAL_DRAFTER_SYSTEM_PROMPT, self.corpus),
            user_prompt=user_prompt,
            response_model=_CompactIncrementalDraft,
            max_retries=3,
            temperature=0.1,
            thinking=thinking_for("taslak"),
        )

        # Çerçeve cümle varsa temizle ki PDF önizlemede ve sonraki v_{n+1} turlarında saf madde metni kalsın
        _, cleaned_proposed = _strip_framing_preamble(compact_result.onerilen_metin)
        final_proposed = self._notlari_duzelt(
            cleaned_proposed or compact_result.onerilen_metin.strip(), original_full_text, user_instruction
        )

        draft_result = DraftOutput(
            orijinal_metin=original_full_text,
            onerilen_metin=final_proposed,
            degisiklik_gerekcesi=compact_result.degisiklik_gerekcesi.strip(),
            etkilenen_alt_maddeler=dependent_ids,
        )

        self.last_drafter_metrics = dict(self.llm_client.last_call_metrics)
        return draft_result

