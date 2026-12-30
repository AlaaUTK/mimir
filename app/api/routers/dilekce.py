"""Dilekçe yardımcısı uç noktaları (`/api/dilekce`): taslak, düzeltme, kişisel bilgiler ve Word / PDF çıktısı."""
from __future__ import annotations

from contextlib import contextmanager
from typing import Any, Dict, Iterator, List, Literal, Optional
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field

from app.api.deps import current_ws, gunluk_sinir, registry
from app.api.routers.destek import destek
from app.user_sessions import UserWorkspace
from src.dilekce import cikti
from src.dilekce.ajan import DilekceAjani
from src.dilekce.depo import DURUMLAR, simdi
from src.dilekce.konular import konulari_birlestir

router = APIRouter(prefix="/api/dilekce")

MAX_CEVAP = 4000


class HazirlaIstegi(BaseModel):
    konu_id: str = Field(max_length=40)
    cevaplar: Dict[str, str] = Field(max_length=20)


class DuzeltIstegi(BaseModel):
    yonerge: str = Field(max_length=1000)


class KaydetIstegi(BaseModel):
    makam: Optional[str] = Field(default=None, max_length=200)
    konu: Optional[str] = Field(default=None, max_length=160)
    metin: Optional[str] = Field(default=None, max_length=8000)
    ekler: Optional[List[str]] = Field(default=None, max_length=12)
    durum: Optional[Literal["TASLAK", "VERILDI", "SONUCLANDI"]] = None
    verilme: Optional[str] = Field(default=None, max_length=10)
    sonuc: Optional[str] = Field(default=None, max_length=1000)


class BilgiIstegi(BaseModel):
    ad_soyad: str = Field(default="", max_length=120)
    ogrenci_no: str = Field(default="", max_length=40)
    program: str = Field(default="", max_length=160)
    duzey: Literal["", "Ön lisans", "Lisans", "Yüksek lisans", "Doktora", "Hazırlık"] = ""
    sinif: str = Field(default="", max_length=40)
    telefon: str = Field(default="", max_length=40)
    eposta: str = Field(default="", max_length=254)
    adres: str = Field(default="", max_length=300)


def _konular(kutuphane: str) -> List[Dict[str, Any]]:
    return konulari_birlestir(destek.oku(kutuphane))


def _konu(kutuphane: str, kimlik: str, acik: bool = False) -> Dict[str, Any]:
    konu = next((k for k in _konular(kutuphane) if k["id"] == kimlik and (k["acik"] or not acik)), None)
    if konu is None:
        raise HTTPException(status_code=404, detail="Bu dilekçe konusu artık kullanılmıyor.")
    return konu


def _bilgiler(ws: UserWorkspace) -> Dict[str, str]:
    """Kayıtlı bilgiler; hiç kaydedilmediyse hesaptaki ad ve e-posta önerilir."""
    return ws.dilekceler.bilgiler() or {"ad_soyad": ws.user["full_name"], "eposta": ws.user["email"]}


def _program(ws: UserWorkspace) -> str:
    """Modele gönderilen tek öğrenci bilgisi: hangi yönetmeliğin uygulanacağını ve makamı belirler."""
    b = _bilgiler(ws)
    return " · ".join(x for x in (b.get("duzey"), b.get("program")) if x)


@contextmanager
def _tek_istek(ws: UserWorkspace) -> Iterator[None]:
    """Aynı kullanıcıya aynı anda tek taslak yazılır (çift tıklama iki dilekçe üretmesin)."""
    if not ws.dilekce_kilidi.acquire(blocking=False):
        raise HTTPException(status_code=409, detail="Bir dilekçeniz zaten hazırlanıyor. Bitince yeniden deneyin.")
    try:
        yield
    finally:
        ws.dilekce_kilidi.release()


def _ajan(ws: UserWorkspace, kutuphane: Optional[str] = None) -> DilekceAjani:
    k = ws.kutuphane if kutuphane in (None, ws.kutuphane.id) else registry.kutuphane_al(ws.user, kutuphane)
    return DilekceAjani(k.retriever, ws.dilekce_llm)


@router.get("")
def ozet(ws: UserWorkspace = Depends(current_ws)) -> Dict[str, Any]:
    return {
        "konular": [k for k in _konular(ws.kutuphane.id) if k["acik"]], "liste": ws.dilekceler.listele(),
        "bilgiler": _bilgiler(ws), "bilgi_alanlari": cikti.BILGI_ALANLARI, "durumlar": DURUMLAR,
    }


@router.post("/bilgiler")
def bilgileri_kaydet(req: BilgiIstegi, ws: UserWorkspace = Depends(current_ws)) -> Dict[str, Any]:
    ws.dilekceler.bilgileri_kaydet({k: v.strip() for k, v in req.model_dump().items() if v.strip()})
    return {"bilgiler": _bilgiler(ws)}


@router.post("/hazirla")
def hazirla(req: HazirlaIstegi, ws: UserWorkspace = Depends(current_ws)) -> Dict[str, Any]:
    konu = _konu(ws.kutuphane.id, req.konu_id, acik=True)
    izinli = {s["id"] for s in konu["sorular"]} | {"_ek"}
    cevaplar = {k: v.strip()[:MAX_CEVAP] for k, v in req.cevaplar.items() if k in izinli and v.strip()}
    eksik = [s["etiket"].rstrip("?") for s in konu["sorular"] if s["zorunlu"] and not cevaplar.get(s["id"])]
    if eksik:
        raise HTTPException(status_code=400, detail=f"Şu alanları doldurun: {', '.join(eksik)}")
    if not cevaplar and konu["id"] != "kayit_silme":
        raise HTTPException(status_code=400, detail="Durumunuzu kısaca anlatın.")
    with _tek_istek(ws):
        ws.dilekceler.yer_var_mi()
        gunluk_sinir.kullan(ws.user)
        taslak = _ajan(ws).hazirla(konu, cevaplar, _program(ws))
        return ws.dilekceler.ekle({"konu_id": konu["id"], "konu_adi": konu["ad"], "kutuphane": ws.kutuphane.id, "cevaplar": cevaplar, "onceki": None, **taslak})


@router.get("/{did}")
def getir(did: str, ws: UserWorkspace = Depends(current_ws)) -> Dict[str, Any]:
    return ws.dilekceler.oku(did)


@router.post("/{did}")
def kaydet(did: str, req: KaydetIstegi, ws: UserWorkspace = Depends(current_ws)) -> Dict[str, Any]:
    alanlar = {k: v.strip() if isinstance(v, str) else v for k, v in req.model_dump(exclude_none=True).items()}
    if any(alanlar.get(k) == "" for k in ("makam", "konu", "metin")):
        raise HTTPException(status_code=400, detail="Makam, konu ve metin boş bırakılamaz.")
    if "ekler" in alanlar:
        alanlar["ekler"] = [e.strip()[:160] for e in alanlar["ekler"] if e.strip()]
    if "makam" in alanlar and alanlar["makam"] != ws.dilekceler.oku(did)["makam"]:
        alanlar["makam_guveni"] = "ogrenci"
    if alanlar.get("durum") == "VERILDI" and not alanlar.get("verilme") and not ws.dilekceler.oku(did).get("verilme"):
        alanlar["verilme"] = simdi()[:10]
    return ws.dilekceler.guncelle(did, alanlar)


@router.post("/{did}/duzelt")
def duzelt(did: str, req: DuzeltIstegi, ws: UserWorkspace = Depends(current_ws)) -> Dict[str, Any]:
    if not req.yonerge.strip():
        raise HTTPException(status_code=400, detail="Neyin değişmesini istediğinizi yazın.")
    with _tek_istek(ws):
        d = ws.dilekceler.oku(did)
        konu = _konu(d["kutuphane"], d["konu_id"])
        ajan = _ajan(ws, d["kutuphane"])
        gunluk_sinir.kullan(ws.user)
        yeni = ajan.duzelt(d, konu, req.yonerge, _program(ws))
        # Öğrencinin elle yazdığı makam, düzeltme sırasında okul ayarına ya da tahmine dönmesin
        if d["makam_guveni"] == "ogrenci":
            yeni.update(makam=d["makam"], makam_guveni="ogrenci")
        return ws.dilekceler.guncelle(did, {**yeni, "onceki": {k: d[k] for k in yeni}})


@router.post("/{did}/geri_al")
def geri_al(did: str, ws: UserWorkspace = Depends(current_ws)) -> Dict[str, Any]:
    d = ws.dilekceler.oku(did)
    if not d.get("onceki"):
        raise HTTPException(status_code=400, detail="Geri alınacak bir düzeltme yok.")
    return ws.dilekceler.guncelle(did, {**d["onceki"], "onceki": None})


@router.delete("/{did}")
def sil(did: str, ws: UserWorkspace = Depends(current_ws)) -> Dict[str, Any]:
    ws.dilekceler.sil(did)
    return {"liste": ws.dilekceler.listele()}


@router.get("/{did}/{bicim}")
def indir(did: str, bicim: Literal["word", "pdf"], ws: UserWorkspace = Depends(current_ws)) -> Response:
    d = ws.dilekceler.oku(did)
    uzanti, tur, uret = {
        "word": ("docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document", cikti.word),
        "pdf": ("pdf", "application/pdf", cikti.pdf),
    }[bicim]
    ad = quote(f"Dilekçe - {d['konu']}.{uzanti}", safe="")
    return Response(content=uret(d, _bilgiler(ws)), media_type=tur, headers={"Content-Disposition": f"attachment; filename*=UTF-8''{ad}"})
