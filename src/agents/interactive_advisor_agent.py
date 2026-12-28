"""
Ajan 3: müzakereci danışman ajanı (InteractiveAdvisorAgent).

Kullanıcı "Kırmızı Duvar" engeline takıldığında (BLOKLAYICI_KIRMIZI_DUVAR) veya alt
düzenlemelerde risk oluştuğunda talebi sadece reddetmek yerine; üst normu ihlal
etmeden kullanıcının asıl amacına hizmet edebilecek en az
2 adet somut, yasal sınırlar içinde uygulanabilir hukuki alternatif sunan ajan.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from src.agents.llm_client import EvrenLLMClient, thinking_for
from src.library.profil import kurumla
from src.agents.schemas import AdvisorResponse, HierarchyConflictReport


INTERACTIVE_ADVISOR_SYSTEM_PROMPT = """Sen deneyimli bir "Kurum Hukuk Müşaviri ve Mevzuat Müzakere Danışmanı" (Interactive Legal Advisor) ajansın.

GÖREVİN:
Kullanıcının mevzuat değişiklik talebi Normlar Hiyerarşisi Denetçisi (Ajan 2) tarafından üst norma aykırı bulunup "Kırmızı Duvar" (`BLOKLAYICI_KIRMIZI_DUVAR`) engeline takıldığında veya alt düzenlemelerde risk oluştuğunda, kullanıcıya "bu işlem yapılamaz" deyip bırakmak yerine YAPICI ve HUKUKA UYGUN ALTERNATİF ÇÖZÜMLER üretmektir.

DANIŞMANLIK İLKELERİN:
1. `durum_ozeti`: Kullanıcının yapmak istediği işlemi ve hangi üst normun hangi emredici hükmüne takıldığını tek ve net bir cümleyle özetle.
2. `onerilen_alternatifler` (En az 2-3 somut, uygulanabilir alternatif):
   - Üst normun değiştirmeye izin vermediği sınırı AŞMADAN, kurumun yetkili organlarının kendi düzenleme yetkisi içinde kalan yapıcı yollar öner.
   - Önce talebin arkasındaki asıl amacı belirle (ör. mağduriyeti azaltmak, süreci hızlandırmak, denetimi güçlendirmek) ve bu amaca başka hangi hükümle ulaşılabileceğini düşün: mazeret veya istisna usulü, başvuru takvimi ve koşullarının kolaylaştırılması, bilgilendirme ve destek mekanizması, üst normun tanıdığı pencerenin tamamının kullanılması gibi.
   - Yalnızca İLGİLİ MEVZUAT BAĞLAMI'nda verilen belge ve maddelere atıf yap; bağlamda olmayan belge ya da madde numarası yazma. Uygunsa düzenlemenin yapılabileceği alt maddeyi adıyla göster.
3. `hukuki_tavsiye`: Kurumun hukuk müşavirliği perspektifinden, üst norm değişikliği gerektirmeden hangi adımların hemen atılabileceğine dair nihai stratejik tavsiye notu yaz.
"""


class InteractiveAdvisorAgent:
    """
    Ajan 3: Kırmızı Duvar (BLOKLAYICI_KIRMIZI_DUVAR) veya hiyerarşik çelişki durumunda
    üst normu çiğnemeden uygulanabilecek alternatif hukuki çözümler üreten danışman ajan.
    """

    def __init__(self, llm_client: Optional[EvrenLLMClient] = None, corpus: Any = None) -> None:
        self.corpus = corpus
        self._owns_llm = llm_client is None
        self.llm_client = llm_client or EvrenLLMClient()

    def close(self) -> None:
        if self._owns_llm:
            self.llm_client.close()

    def __enter__(self) -> "InteractiveAdvisorAgent":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()

    def advise(
        self,
        user_text: str,
        conflict_report: HierarchyConflictReport,
        context_maddeler: List[Dict[str, Any]],
    ) -> AdvisorResponse:
        """
        Kullanıcı talebini, Ajan 2'nin ürettiği HierarchyConflictReport'u ve
        bağlam maddelerini inceleyerek AdvisorResponse şemasında danışmanlık üretir.
        """
        context_summary_lines: List[str] = []
        for idx, c in enumerate(context_maddeler, start=1):
            context_summary_lines.append(
                f"[{idx}] {c.get('madde_id')} ({c.get('mevzuat_adi')} - {c.get('madde_no')}: {c.get('madde_basligi')}) "
                f"[Norm Seviyesi: {c.get('norm_seviyesi')}]\n"
                f"    Metin: {c.get('tam_metin')}"
            )

        user_prompt = (
            f"KULLANICININ ORİJİNAL TALEBİ:\n\"{user_text.strip()}\"\n\n"
            f"NORMLAR HİYERARŞİSİ DENETÇİSİ (AJAN 2) KARARI:\n"
            f"- Çelişki Durumu (`is_conflict`)      : {conflict_report.is_conflict}\n"
            f"- Çelişki Seviyesi (`conflict_level`) : {conflict_report.conflict_level.value}\n"
            f"- İhlal Edilen Üst Norm ID            : {conflict_report.ihlal_edilen_ust_norm_id}\n"
            f"- Denetçi Hukuki Gerekçesi            : {conflict_report.gerekce}\n\n"
            f"İLGİLİ MEVZUAT BAĞLAMI (ÜST VE ALT NORMLAR):\n"
            + "\n\n".join(context_summary_lines)
            + "\n\nYukarıdaki Kırmızı Duvar / çelişki engeline karşı, üst normu ihlal etmeden "
            "kullanıcının asıl amacına hizmet edecek uygulanabilir alternatifleri AdvisorResponse JSON şemasında üret."
        )

        response = self.llm_client.generate_structured_output(
            system_prompt=kurumla(INTERACTIVE_ADVISOR_SYSTEM_PROMPT, self.corpus),
            user_prompt=user_prompt,
            response_model=AdvisorResponse,
            max_retries=3,
            temperature=0.1,
            thinking=thinking_for("danisman"),
        )

        return response
