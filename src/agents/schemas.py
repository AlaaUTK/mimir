"""
Çoklu ajan sistemi Pydantic v2 şemaları.

Bu modül, 4 uzman ajanın (Niyet ve Madde Konumlandırıcı, Hiyerarşi ve Çelişki Denetçisi,
Müzakereci Danışman ve Resmi Mevzuat Yazıcısı) veri alışverişini standartlaştırmak
ve tip güvenliği sağlamak için kullanılan Pydantic v2 şemalarını içerir.
"""

from __future__ import annotations

from enum import Enum
from typing import List, Optional

from pydantic import BaseModel, Field, field_validator


class UserIntentType(str, Enum):
    """Kullanıcının mevzuat talebinin niyet sınıflandırması."""

    MADDE_DEGISIKLIGI = "MADDE_DEGISIKLIGI"  # Mevcut madde metnini değiştirme veya yeni fıkra/bent ekleme talebi
    YENI_MADDE_EKLEME = "YENI_MADDE_EKLEME"  # Mevzuata bağımsız yeni bir madde veya geçici/ek madde ekleme
    MADDE_MULGA = "MADDE_MULGA"              # Madde veya fıkrayı yürürlükten kaldırma talebi
    BILGI_VE_ANALIZ = "BILGI_VE_ANALIZ"      # Salt soru sorma, etki öğrenme veya mevzuat analizi talebi


class SessionTurnIntentType(str, Enum):
    """
    Çok turlu (multi-turn) ve hafızalı mevzuat düzenleme
    oturumunda kullanıcının her bir mesajının diyalogsal niyet sınıflandırması.
    """

    YENI_MADDE_AC_VE_DUZENLE = "YENI_MADDE_AC_VE_DUZENLE"    # İlk kez bir madde açma veya başka bir maddeye geçip düzenleme başlatma
    AKTIF_TASLAGI_REVIZE_ET = "AKTIF_TASLAGI_REVIZE_ET"      # Üzerinde çalışılan aktif taslağa ekleme/çıkarma/düzeltme yapma ("şunu da ekle", "şurayı düzelt")
    GERI_AL_UNDO = "GERI_AL_UNDO"                            # Son yapılan düzenlemeyi beğenmeyip önceki versiyona dönme ("beğenmedim, bir önceki haline getir")
    DOMINO_ETKILENENLERE_GEC = "DOMINO_ETKILENENLERE_GEC"    # Ana madde düzenlemesini onaylayıp etkilenen alt maddeleri düzeltmeye geçme ("bunu beğendim, etkilenen maddeleri de düzelt")
    BILGI_VE_ETKI_SORUSU = "BILGI_VE_ETKI_SORUSU"            # Taslağı değiştirmeden etki, çelişki veya kapsam hakkında soru sorma



class ConflictLevel(str, Enum):
    """Normlar hiyerarşisi çelişki ve risk seviyesi."""

    YOK = "YOK"
    UYARI_DUZENLEME_GEREKLI = "UYARI_DUZENLEME_GEREKLI"
    BLOKLAYICI_KIRMIZI_DUVAR = "BLOKLAYICI_KIRMIZI_DUVAR"


class ImpactLevel(str, Enum):
    """Domino etki puanı şiddet seviyeleri (0-100; bkz. src/retrieval/impact_rules.py)."""

    DUSUK = "DUSUK"      # 0 - 20: Yalnızca münferit usul maddeleri etkilenir
    ORTA = "ORTA"        # 21 - 50: Birden fazla alt fıkra veya tek bir senato esası revizyon gerektirir
    YUKSEK = "YUKSEK"    # 51 - 80: Yönetmelik ve senato esaslarında zincirleme revizyon zorunludur
    KRITIK = "KRITIK"    # 81 - 100: Tüm alt mevzuat ve senato usul esasları doğrudan kadük kalır


class IntentExtractionResult(BaseModel):
    """Ajan 1 (IntentLocatorAgent) tarafından üretilen yapısal niyet ve konumlandırma çıktısı."""

    intent_type: UserIntentType = Field(
        ...,
        description="Kullanıcı talebinin niyet türü (MADDE_DEGISIKLIGI, YENI_MADDE_EKLEME, MADDE_MULGA, BILGI_VE_ANALIZ).",
    )
    target_mevzuat: Optional[str] = Field(
        default=None,
        description=(
            "Hedef mevzuatın KÜTÜPHANEDEKİ BELGELER listesindeki kısa kodu veya belirsizse None."
        ),
    )
    target_madde_no: Optional[str] = Field(
        default=None,
        description="Sadece madde numarası (Örn: '128', '203', 'GEÇİCİ 1' veya belirsizse None).",
    )
    target_madde_id: Optional[str] = Field(
        default=None,
        description=(
            "Madde ID'si formatı: 'madde:<target_mevzuat>_m<target_madde_no>' "
            "(belirsizse None)."
        ),
    )
    degisiklik_ozeti: str = Field(
        ...,
        description="Kullanıcının asıl yapmak veya öğrenmek istediği işlemin tek cümlelik teknik özeti.",
    )
    arama_sorgusu: str = Field(
        ...,
        description="HybridRetriever (4096-dim vektör + reranker) için optimize edilmiş semantik arama metni.",
    )
    confidence_score: float = Field(
        ...,
        ge=0.0,
        le=1.0,
        description="0.0 ile 1.0 arasında modelin tahmin güven skoru.",
    )

    @field_validator("target_mevzuat", mode="before")
    @classmethod
    def normalize_target_mevzuat(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        val = str(v).strip().lower()
        if not val or val in {"none", "null", "belirsiz", "yok"}:
            return None
        if val.startswith("mevzuat:"):
            val = val.split(":", 1)[1]
        return val

    @field_validator("target_madde_no", mode="before")
    @classmethod
    def normalize_target_madde_no(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        val = str(v).strip()
        if not val or val.lower() in {"none", "null", "belirsiz", "yok"}:
            return None
        # "Madde 35" veya "35." gibi ifadelerden sayıyı/kodu ayıkla
        cleaned = (
            val.replace("MADDE", "")
            .replace("Madde", "")
            .replace("madde", "")
            .strip(" .-–—")
        )
        return cleaned if cleaned else None


class HierarchyConflictReport(BaseModel):
    """Ajan 2 (Hiyerarşi ve Çelişki Denetçisi) için temel denetim şeması."""

    is_conflict: bool = Field(
        ...,
        description="Üst norma aykırılık veya çelişki var mı?",
    )
    conflict_level: ConflictLevel = Field(
        ...,
        description="Çelişki seviyesi: YOK, UYARI_DUZENLEME_GEREKLI veya BLOKLAYICI_KIRMIZI_DUVAR.",
    )
    ihlal_edilen_ust_norm_id: Optional[str] = Field(
        default=None,
        description="İhlal edilen üst normun madde ID'si (bağlamda yazıldığı gibi) veya None.",
    )
    gerekce: str = Field(
        ...,
        description="Aykırılığın veya uyumluluğun detaylı hukuki gerekçesi.",
    )


class AdvisorResponse(BaseModel):
    """Ajan 3 (Müzakereci Danışman - InteractiveAdvisorAgent) için danışmanlık şeması."""

    durum_ozeti: str = Field(
        ...,
        description="Mevcut durumun ve takılınan hukuki/hiyerarşik engelin tek cümlelik özeti.",
    )
    onerilen_alternatifler: List[str] = Field(
        ...,
        min_length=2,
        description=(
            "Üst normu çiğnemeden kullanıcının asıl amacına "
            "hizmet edebilecek en az 2 adet somut, uygulanabilir hukuki çözüm önerisi."
        ),
    )
    hukuki_tavsiye: str = Field(
        ...,
        description="Kurumun hukuk müşavirliği perspektifinden nihai stratejik ve hukuki tavsiye notu.",
    )


class DraftOutput(BaseModel):
    """Ajan 4 (Resmi Mevzuat Yazıcısı) için taslak çıktı şeması."""

    orijinal_metin: str = Field(
        ...,
        description="Değiştirilecek mevcut fıkra/madde metni (Yeni madde ekleniyorsa boş veya bilgi notu).",
    )
    onerilen_metin: str = Field(
        ...,
        description="Resmi mevzuat yazım tekniğine uygun olarak üretilen yeni/revize madde metni.",
    )
    degisiklik_gerekcesi: str = Field(
        ...,
        description="Hazırlanan taslağın hukuki ve idari gerekçesi.",
    )
    etkilenen_alt_maddeler: List[str] = Field(
        default_factory=list,
        description="Domino etkisiyle uyumlaştırılması/değişmesi gereken alt norm madde ID'leri listesi.",
    )


class TurnIntentClassificationResult(BaseModel):
    """
    Oturum hafızalı Ajan 1 (`IntentLocatorAgent.classify_turn`) tarafından her diyalog
    adımında üretilen çok turlu niyet ve yönlendirme çıktısı.
    """

    turn_intent: SessionTurnIntentType = Field(
        ...,
        description=(
            "Diyalog adımının türü: YENI_MADDE_AC_VE_DUZENLE, AKTIF_TASLAGI_REVIZE_ET, "
            "GERI_AL_UNDO, DOMINO_ETKILENENLERE_GEC veya BILGI_VE_ETKI_SORUSU."
        ),
    )
    target_mevzuat: Optional[str] = Field(
        default=None,
        description="Hedef mevzuatın KÜTÜPHANEDEKİ BELGELER listesindeki kısa kodu veya None.",
    )
    target_madde_no: Optional[str] = Field(
        default=None,
        description="Hedeflenen madde numarası (Örn: '128', '203' veya aktif madde üzerinde devam ediliyorsa aktif maddenin numarası).",
    )
    target_madde_id: Optional[str] = Field(
        default=None,
        description="Çözümlenen madde ID'si: 'madde:<target_mevzuat>_m<target_madde_no>'.",
    )
    kullanici_talimati_ozeti: str = Field(
        ...,
        description="Kullanıcının bu diyalog adımında yapılmasını istediği işlemin net teknik özeti.",
    )
    requires_db_retrieval: bool = Field(
        ...,
        description=(
            "Yeni bir madde/bağlam araması yapılması gerekiyor mu? "
            "(YENI_MADDE_AC_VE_DUZENLE için True; AKTIF_TASLAGI_REVIZE_ET, GERI_AL_UNDO ve DOMINO_ETKILENENLERE_GEC için False)."
        ),
    )
    confidence_score: float = Field(
        ...,
        ge=0.0,
        le=1.0,
        description="0.0 ile 1.0 arasında sınıflandırma güven skoru.",
    )
    undo_steps: int = Field(
        default=1,
        ge=1,
        description=(
            "Eğer turn_intent GERI_AL_UNDO ise kaç adım geriye gidileceği "
            "(Örn: 'bir önceki haline dön' -> 1, '2 düzenleme öncesine git' -> 2, 'ilk/orijinal haline dön' -> 99)."
        ),
    )
    undo_and_replace: bool = Field(
        default=False,
        description=(
            "Kullanıcı 'son düzenlemeyi geri al ve onun yerine şunu ekle/yaz' diyerek hem son adımı "
            "geri alıp hem de aynı anda yeni bir talimat uygulamak istiyorsa True."
        ),
    )

    @field_validator("target_mevzuat", mode="before")
    @classmethod
    def normalize_turn_mevzuat(cls, v: Optional[str]) -> Optional[str]:
        return IntentExtractionResult.normalize_target_mevzuat(v)

    @field_validator("target_madde_no", mode="before")
    @classmethod
    def normalize_turn_madde_no(cls, v: Optional[str]) -> Optional[str]:
        return IntentExtractionResult.normalize_target_madde_no(v)



# ----------------------------------------------------------------------------
# Mevzuat Sohbeti (src/agents/chat_agent.py)
# ----------------------------------------------------------------------------
class ChatIntentType(str, Enum):
    """Mevzuat Sohbeti'nde kullanıcının mesaj niyeti."""

    BILGI = "BILGI"                        # Mevzuatta ne yazdığını öğrenmek isteyen soru
    DEGISIKLIK_FIKRI = "DEGISIKLIK_FIKRI"  # "Şu maddeyi şöyle değiştirsek ne olur / yapabilir miyiz?" türü fikir danışma
    ONAY = "ONAY"                          # Bir önceki cevaptaki değişiklik önerisini masada denemeyi kabul etme
    SOHBET = "SOHBET"                      # Selamlaşma, teşekkür, sistemin ne yaptığını sorma gibi mevzuat dışı mesaj


class ChatQueryPlan(BaseModel):
    """Sohbet ajanının 1. adımı: takip sorusunu bağımsız soruya çevirme ve niyet belirleme."""

    bagimsiz_soru: str = Field(
        ...,
        description="Sohbet geçmişi bilinmeden de anlaşılacak, tek başına arama yapılabilecek tam soru.",
    )
    niyet: ChatIntentType
    hedef_madde_ipucu: Optional[str] = Field(
        default=None,
        description="Kullanıcı belirli bir belge/maddeden söz ediyorsa kısa tarifi (belge adı ve madde numarası).",
    )
    onerilen_degisiklik: Optional[str] = Field(
        default=None,
        description="DEGISIKLIK_FIKRI niyetinde kullanıcının düşündüğü değişikliğin kısa özeti.",
    )


class ChatChangeAssessment(str, Enum):
    """Fikir danışmada önerilen değişikliğin ön değerlendirmesi."""

    UYGUN = "UYGUN"              # Üst normlarla çelişmiyor, yapılabilir görünüyor
    DIKKAT = "DIKKAT"            # Yapılabilir ama bağlı maddelerde uyum veya üst norm sınırına dikkat gerekir
    UYGUN_DEGIL = "UYGUN_DEGIL"  # Üst norma aykırı ya da madde değiştirilemez


class ChatAnswerOutput(BaseModel):
    """Sohbet ajanının 2. adımı: kaynaklı cevap (ve fikir danışmada değişiklik önerisi)."""

    cevap: str = Field(..., description="Kullanıcıya verilecek cevap; her iddiadan sonra [K1] gibi kaynak etiketi.")
    kullanilan_kaynaklar: List[str] = Field(
        default_factory=list, description="Cevapta gerçekten dayanılan kaynak etiketleri, ör. ['K1', 'K3']."
    )
    yeterli_bilgi: bool = Field(
        default=True, description="Verilen kaynaklar soruyu cevaplamaya yetiyorsa true."
    )
    hedef_kaynak: Optional[str] = Field(
        default=None, description="DEGISIKLIK_FIKRI: değiştirilmesi düşünülen maddenin kaynak etiketi (ör. 'K1')."
    )
    degisiklik_talimati: Optional[str] = Field(
        default=None,
        description="DEGISIKLIK_FIKRI: Değişiklik Masası'na verilecek açık, emir kipinde talimat.",
    )
    degerlendirme: Optional[ChatChangeAssessment] = None
