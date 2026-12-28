"""
Durum bilgili (stateful), sürüm hafızalı ve çok turlu ana orkestratör
(src/agents/stateful_orchestrator.py).

Değişiklik akışının bütün adımlarını yönetir: hedef maddenin bulunması, taslak yazımı, Kırmızı Duvar
denetimi, eş madde ve bağlı madde (domino) işlemleri, son kontrol ve çıktı üretimi.

Yönetilen Diyalog Akışları (`process_turn`):
  1. `YENI_MADDE_AC_VE_DUZENLE` : Hedef maddeyi ve yarı şeffaf komşu maddeleri yükler,
     atıf grafı bağlamını ve domino etkisini önbelleğe alır, Kırmızı Duvar denetiminden
     geçerse `v1` taslağını üretir.
  2. `AKTIF_TASLAGI_REVIZE_ET`  : Önbellekteki bağlamı kullanarak (veritabanına tekrar gitmeden)
     son aktif taslak (`v_n`) üzerine yeni düzenlemeyi uygular (`v_{n+1}`). Eğer ara adımda
     üst norm ihlali (`BLOKLAYICI_KIRMIZI_DUVAR`) tespit edilirse mevcut `v_n` taslağını bozmadan
     korur ve alt konsol için uyarı + Ajan 3 tavsiyesi döndürür.
  3. `GERI_AL_UNDO`             : LLM çağrısı beklemeden hafızadaki bir önceki versiyona (`v_{n-1}`)
     anında geri döner.
  4. `DOMINO_ETKILENENLERE_GEC` : "Etkilenen maddeleri de düzelt" komutu; "Düzenlemeyi onayla"
     düğmesiyle aynı işi yapar. Uyum taslakları arka planda (ön değerlendirme + /api/adapt_cascade_article)
     hazırlanır.
  5. `BILGI_VE_ETKI_SORUSU`     : Taslağı değiştirmeden etki ve hiyerarşi bilgisini döndürür.

Sınıf, akış adımlarına göre ayrılmış parçalardan (mixin) oluşur; bkz. `src/agents/orchestrator/`:
  - `context.py`    : madde bağlamı ve hızlı etki analizi
  - `targeting.py`  : hedef maddenin bulunması
  - `turn.py`       : taslak turu, elle düzenleme, geri alma
  - `correction.py` : Kırmızı Duvar'a takılan taslağın bir kez düzeltilip yeniden denetlenmesi
  - `cascade.py`    : bağlı madde (domino) uyum taslakları ve ön eleme
  - `peers.py`      : eş madde taraması
  - `review.py`     : son kontrol düzeltmeleri
  - `full_check.py` : tam mevzuat kontrolü
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from src.agents.cascade_triage_agent import CascadeTriageAgent
from src.agents.conflict_auditor_agent import ConflictAuditorAgent
from src.agents.intent_locator_agent import IntentLocatorAgent
from src.agents.interactive_advisor_agent import InteractiveAdvisorAgent
from src.agents.legal_drafter_agent import LegalDrafterAgent
from src.agents.llm_client import EvrenLLMClient
from src.agents.peer_article_agent import PeerArticleAgent
from src.agents.session_state import DraftSessionManager
from src.retrieval.hybrid_retriever import HybridRetriever

from src.agents.orchestrator.context import ContextMixin
from src.agents.orchestrator.correction import CorrectionMixin
from src.agents.orchestrator.targeting import TargetingMixin
from src.agents.orchestrator.turn import TurnMixin
from src.agents.orchestrator.cascade import CascadeMixin
from src.agents.orchestrator.peers import PeerMixin
from src.agents.orchestrator.review import ReviewEditMixin
from src.agents.orchestrator.full_check import (  # noqa: F401 (eski import yolu)
    FullCheckMixin,
    _changed_quantities,
    _quantities,
)


class StatefulMevzuatOrchestrator(
    ContextMixin, TargetingMixin, CorrectionMixin, TurnMixin, CascadeMixin, PeerMixin, ReviewEditMixin, FullCheckMixin
):
    """
    VS Code Split-Diff + PDF Mizanpaj Önizlemeli Mevzuat Editörünün
    çok turlu ve hafızalı arka plan orkestratörü.
    """

    def __init__(
        self,
        session_manager: Optional[DraftSessionManager] = None,
        llm_client: Optional[EvrenLLMClient] = None,
        retriever: Optional[HybridRetriever] = None,
    ) -> None:
        self._owns_llm = llm_client is None
        self._owns_retriever = retriever is None

        self.session = session_manager or DraftSessionManager()
        self.llm_client = llm_client or EvrenLLMClient()
        self.retriever = retriever or HybridRetriever(corpus=self.session.doc_loader)

        self.intent_agent = IntentLocatorAgent(
            llm_client=self.llm_client, retriever=self.retriever, corpus=self.session.doc_loader
        )
        self.conflict_auditor = ConflictAuditorAgent(llm_client=self.llm_client, corpus=self.session.doc_loader)
        self.advisor_agent = InteractiveAdvisorAgent(llm_client=self.llm_client, corpus=self.session.doc_loader)
        self.drafter_agent = LegalDrafterAgent(llm_client=self.llm_client, corpus=self.session.doc_loader)
        self.triage_agent = CascadeTriageAgent(llm_client=self.llm_client, corpus=self.session.doc_loader)
        self.peer_agent = PeerArticleAgent(llm_client=self.llm_client, corpus=self.session.doc_loader)
        self._prepared_turn_cache: Optional[tuple[str, Any, float]] = None
        # Hedef bulmada aranan aday maddeler (mesaj, adaylar); "hangi madde?" yanıtında yeniden kullanılır
        self._target_candidates_cache: Optional[tuple[str, List[Dict[str, Any]]]] = None

    @property
    def local_graph_edges(self) -> List[Dict[str, Any]]:
        """Atıf grafının bütün kenarları (kütüphane başına bir kez yüklenir, kullanıcılar arasında ortak)."""
        return self.session.doc_loader.graph.all_edges()

    def close(self) -> None:
        if self._owns_retriever:
            self.retriever.close()
        if self._owns_llm:
            self.llm_client.close()

    def __enter__(self) -> "StatefulMevzuatOrchestrator":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()
