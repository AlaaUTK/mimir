"""API istek modelleri (Pydantic). Metin alanlarının üst sınırları burada tanımlıdır."""
from __future__ import annotations

from typing import Any, List, Literal, Optional

from pydantic import BaseModel, Field



# ----------------------------------------------------------------------
# İstek modelleri
# ----------------------------------------------------------------------
# Her metin alanının bir üst sınırı vardır; aşırı uzun girdi LLM'e gönderilmeden reddedilir.
MAX_COMMAND_CHARS = 4000
MAX_ARTICLE_CHARS = 50_000


class LoginRequest(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=1024)


class RegisterRequest(BaseModel):
    email: str = Field(max_length=254)
    full_name: str = Field(max_length=200)
    password: str = Field(max_length=1024)
    # "personel" hemen yetki vermez: hesap öğrenci olarak açılır, yönetici onaylayınca personel olur
    tur: Literal["ogrenci", "personel"] = "ogrenci"
    birim: str = Field(default="", max_length=120)


class RolRequest(BaseModel):
    rol: Literal["ogrenci", "kullanici", "yonetici"]


class TurnRequest(BaseModel):
    message: str = Field(max_length=MAX_COMMAND_CHARS)
    selected_quote: Optional[str] = Field(default=None, max_length=5000)


class ManualEditRequest(BaseModel):
    new_text: str = Field(max_length=MAX_ARTICLE_CHARS)
    note: Optional[str] = Field(default="", max_length=1000)


class OpenArticleRequest(BaseModel):
    madde_id: str = Field(max_length=200)


class ArticleDecisionRequest(BaseModel):
    decision: str = Field(max_length=20)  # "ONAYLANDI" | "ONAYLANMADI"


class SelectDocumentRequest(BaseModel):
    mevzuat_id: Optional[str] = Field(default=None, max_length=200)


class TransitionalApproveRequest(BaseModel):
    mevzuat_id: str = Field(max_length=200)
    gecici_madde_no: str = Field(max_length=100)
    gecici_madde_text: str = Field(max_length=MAX_ARTICLE_CHARS)
    rationale: Optional[str] = Field(default="", max_length=5000)


class ProjectIdRequest(BaseModel):
    project_id: str = Field(max_length=20)


class ProjectRenameRequest(BaseModel):
    project_id: str = Field(max_length=20)
    name: str = Field(default="", max_length=500)


class ChatAskRequest(BaseModel):
    message: str = Field(max_length=20_000)  # 4000 sınırı aşağıda Türkçe mesajla denetlenir
    conversation_id: Optional[str] = Field(default=None, max_length=200)


class ChatStartDraftRequest(BaseModel):
    conversation_id: str = Field(max_length=200)
    message_index: int = Field(ge=0, le=100_000)


class ModelSettingRequest(BaseModel):
    key: str = Field(..., max_length=60)
    value: Any = None  # None: panel ayarını kaldır (varsayılana dön)


class PeerDecisionRequest(BaseModel):
    madde_id: str = Field(..., max_length=200)
    accept: bool


class ReviewEditRequest(BaseModel):
    madde_id: str = Field(..., max_length=200)
    gerekce: str = Field(default="", max_length=2000)
    kaynak: str = Field(default="", max_length=40)
    # "Yeni taslak iste" kutusuna yazılan yorum: mevcut düzeltme taslağının üzerine uygulanır
    talimat: str = Field(default="", max_length=2000)


class ReviewDecisionRequest(BaseModel):
    accept: bool


class ReviewNoteRequest(BaseModel):
    anahtar: str = Field(..., max_length=400)
    aciklama: str = Field(default="", max_length=3000)
    etiket: str = Field(default="", max_length=400)
    madde_id: str = Field(default="", max_length=200)
    kaynak: str = Field(default="", max_length=40)
    remove: bool = False


class ReviewBatchItem(BaseModel):
    madde_id: str = Field(..., max_length=200)
    gerekce: str = Field(default="", max_length=2000)
    etiket: str = Field(default="", max_length=400)
    kaynak: str = Field(default="ilgili", max_length=40)


class ReviewBatchRequest(BaseModel):
    items: List[ReviewBatchItem] = Field(default_factory=list, max_length=20)


class ReviewKeepRequest(BaseModel):
    madde_id: str = Field(..., max_length=200)
    etiket: str = Field(default="", max_length=400)
    gerekce: str = Field(default="", max_length=2000)
    undo: bool = False
