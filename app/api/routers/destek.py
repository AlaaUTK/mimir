"""
Öğrenci desteği uç noktaları (`/api/destek`). Öğrenci yalnızca `/sss` ve `/ilet` uçlarını kullanır (app/api/deps.py);
kalanlar okul çalışanlarınındır: gelen sorular, sık sorulanlar ve dilekçe konularının ayarı.
"""
from __future__ import annotations

from typing import Any, Dict, List

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.api.deps import APP_DATA_DIR, current_ws
from app.user_sessions import UserWorkspace
from src.dilekce.destek import DestekDeposu
from src.dilekce.konular import konulari_birlestir

router = APIRouter(prefix="/api/destek")
destek = DestekDeposu(APP_DATA_DIR / "destek")


class IletIstegi(BaseModel):
    soru: str = Field(max_length=2000)
    asistan_cevabi: str = Field(default="", max_length=6000)
    adimla: bool = False


class YanitIstegi(BaseModel):
    yanit: str = Field(max_length=4000)


class SssIstegi(BaseModel):
    id: str = Field(default="", max_length=20)
    soru: str = Field(max_length=500)
    cevap: str = Field(max_length=4000)


class KonuIstegi(BaseModel):
    id: str = Field(default="", max_length=40)  # boşsa yeni konu
    ad: str = Field(default="", max_length=80)
    aciklama: str = Field(default="", max_length=200)
    sorular: List[str] = Field(default_factory=list, max_length=8)
    makam: str = Field(default="", max_length=200)
    belgeler: List[str] = Field(default_factory=list, max_length=12)
    not_: str = Field(default="", max_length=600, alias="not")
    acik: bool = True


def _imza(ws: UserWorkspace) -> str:
    return ws.user["full_name"] + (f" · {ws.user['birim']}" if ws.user.get("birim") else "")


def _personel_gorunumu(ws: UserWorkspace) -> Dict[str, Any]:
    v = destek.oku(ws.kutuphane.id)
    sorular = [{k: d for k, d in s.items() if k != "user_id"} for s in v["sorular"]]
    # Önce yanıt bekleyenler (en eski üstte), sonra yanıtlananlar (en yeni üstte)
    bekleyen = [s for s in sorular if s["durum"] == "BEKLIYOR"]
    return {
        "sorular": bekleyen + [s for s in reversed(sorular) if s["durum"] != "BEKLIYOR"],
        "bekleyen": len(bekleyen), "sss": v["sss"], "konular": konulari_birlestir(v),
    }


@router.get("/sss")
def sss(ws: UserWorkspace = Depends(current_ws)) -> Dict[str, Any]:
    kimlik = ws.kutuphane.id
    return {"sss": [{k: s[k] for k in ("id", "soru", "cevap")} for s in destek.oku(kimlik)["sss"]], "sorularim": destek.sorularim(kimlik, ws.user["id"])}


@router.post("/ilet")
def ilet(req: IletIstegi, ws: UserWorkspace = Depends(current_ws)) -> Dict[str, Any]:
    destek.soru_ilet(ws.kutuphane.id, ws.user, req.soru, req.asistan_cevabi, req.adimla)
    return sss(ws)


@router.get("")
def personel(ws: UserWorkspace = Depends(current_ws)) -> Dict[str, Any]:
    return _personel_gorunumu(ws)


@router.post("/soru/{kimlik}/yanit")
def yanitla(kimlik: str, req: YanitIstegi, ws: UserWorkspace = Depends(current_ws)) -> Dict[str, Any]:
    destek.soru_yanitla(ws.kutuphane.id, kimlik, req.yanit, _imza(ws))
    return _personel_gorunumu(ws)


@router.delete("/soru/{kimlik}")
def soru_sil(kimlik: str, ws: UserWorkspace = Depends(current_ws)) -> Dict[str, Any]:
    destek.soru_sil(ws.kutuphane.id, kimlik)
    return _personel_gorunumu(ws)


@router.post("/sss")
def sss_kaydet(req: SssIstegi, ws: UserWorkspace = Depends(current_ws)) -> Dict[str, Any]:
    destek.sss_kaydet(ws.kutuphane.id, req.id, req.soru, req.cevap, _imza(ws))
    return _personel_gorunumu(ws)


@router.delete("/sss/{kimlik}")
def sss_sil(kimlik: str, ws: UserWorkspace = Depends(current_ws)) -> Dict[str, Any]:
    destek.sss_sil(ws.kutuphane.id, kimlik)
    return _personel_gorunumu(ws)


@router.post("/konu")
def konu_kaydet(req: KonuIstegi, ws: UserWorkspace = Depends(current_ws)) -> Dict[str, Any]:
    temiz = lambda liste, sinir: [x.strip()[:sinir] for x in liste if x.strip()]  # noqa: E731
    destek.konu_kaydet(ws.kutuphane.id, req.id, {
        "ad": req.ad.strip(), "aciklama": req.aciklama.strip(), "sorular": temiz(req.sorular, 200), "makam": req.makam.strip(),
        "belgeler": temiz(req.belgeler, 160), "not": req.not_.strip(), "acik": req.acik,
    }, _imza(ws))
    return _personel_gorunumu(ws)


@router.delete("/konu/{kimlik}")
def konu_sil(kimlik: str, ws: UserWorkspace = Depends(current_ws)) -> Dict[str, Any]:
    destek.konu_sil(ws.kutuphane.id, kimlik)
    return _personel_gorunumu(ws)
