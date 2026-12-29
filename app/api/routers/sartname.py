"""Şartname uç noktaları: yükleme, liste, gereksinimler, arama ve Word çıktısı (`/api/sartname`).

Olmayan ya da silinmiş kayıt için SartnameBulunamadi fırlatılır; app/api/errors.py bunu 404'e çevirir.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote, unquote

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app.api.deps import current_ws
from app.user_sessions import UserWorkspace
from src.sartname.extractor import TUR_ADLARI
from src.sartname.degisiklik import FARK_TURLERI
from src.sartname.parser import TURLER
from src.sartname.risk import RISK_TURLERI, SEVIYELER
from src.sartname.takip import TAKIP_DURUMLARI, takip_excel
from src.sartname.teklif import TEKLIF_DURUMLARI
from src.sartname.word import gereksinim_word, grup_word

router = APIRouter(prefix="/api/sartname")

MAX_DOSYA_BYTES = 25 * 1024 * 1024


class AramaIstegi(BaseModel):
    sorgu: str = Field(max_length=500)
    sartname_id: Optional[str] = Field(default=None, max_length=20)


class BolmeIstegi(BaseModel):
    yonerge: str = Field(default="", max_length=1000)


class GrupIstegi(BaseModel):
    id: str = Field(default="", max_length=10)  # boşsa yeni alt sistem
    ad: str = Field(max_length=80)
    aciklama: str = Field(default="", max_length=400)
    yuklenici: str = Field(default="", max_length=120)


class BirlestirmeIstegi(BaseModel):
    id: str = Field(max_length=10)
    hedef: str = Field(max_length=10)


class TasimaIstegi(BaseModel):
    maddeler: List[str] = Field(max_length=5000)
    hedef: str = Field(max_length=10)


class TakipIstegi(BaseModel):
    idler: List[str] = Field(max_length=20000)
    durum: Optional[str] = Field(default=None, max_length=20)
    sorumlu: Optional[str] = Field(default=None, max_length=120)
    aciklama: Optional[str] = Field(default=None, max_length=1000)


class SoruIstegi(BaseModel):
    soru: str = Field(max_length=1000)


class RiskIstegi(BaseModel):
    bastan: bool = False


class RiskKapatIstegi(BaseModel):
    kapali: bool


class UygulaIstegi(BaseModel):
    farklar: Optional[List[str]] = Field(default=None, max_length=5000)


@router.get("")
def liste(ws: UserWorkspace = Depends(current_ws)) -> Dict[str, Any]:
    return {"sartnameler": ws.sartname.listele(), "turler": TURLER, "gereksinim_turleri": TUR_ADLARI,
            "takip_durumlari": TAKIP_DURUMLARI, "teklif_durumlari": TEKLIF_DURUMLARI, "risk_turleri": RISK_TURLERI, "seviyeler": SEVIYELER,
            "fark_turleri": FARK_TURLERI}


async def _dosya(request: Request) -> Tuple[str, bytes]:
    """Dosya, istek gövdesinde olduğu gibi gelir; adı X-Dosya-Adi başlığındadır."""
    govde = bytearray()
    async for parca in request.stream():
        govde += parca
        if len(govde) > MAX_DOSYA_BYTES:
            raise HTTPException(status_code=413, detail="Dosya çok büyük (en fazla 25 MB).")
    return unquote(request.headers.get("x-dosya-adi", "")), bytes(govde)


@router.post("/yukle")
async def yukle(request: Request, ws: UserWorkspace = Depends(current_ws)) -> Dict[str, Any]:
    ad, icerik = await _dosya(request)
    return await run_in_threadpool(ws.sartname.yukle, ad, icerik, request.headers.get("x-tur", ""))


@router.post("/ara")
def ara(req: AramaIstegi, ws: UserWorkspace = Depends(current_ws)) -> Dict[str, Any]:
    return ws.sartname.ara(req.sorgu, req.sartname_id)


@router.get("/{sid}")
def getir(sid: str, ws: UserWorkspace = Depends(current_ws)) -> Dict[str, Any]:
    return ws.sartname.getir(sid)


@router.post("/{sid}/devam")
def devam(sid: str, ws: UserWorkspace = Depends(current_ws)) -> Dict[str, Any]:
    ws.sartname.islemeyi_baslat(sid)
    return ws.sartname.getir(sid)


@router.delete("/{sid}")
def sil(sid: str, ws: UserWorkspace = Depends(current_ws)) -> Dict[str, Any]:
    ws.sartname.sil(sid)
    return {"ok": True}


@router.get("/{sid}/kaynak")
def kaynak(sid: str, ws: UserWorkspace = Depends(current_ws)) -> FileResponse:
    """Yüklenen dosyanın aslı. Tarayıcıda açılmaz, indirilir (dosyanın içeriği kullanıcıdan gelir)."""
    yol, ad = ws.sartname.kaynak_dosya(sid)
    return FileResponse(yol, media_type="application/octet-stream", filename=ad)


@router.get("/{sid}/word")
def word(sid: str, ws: UserWorkspace = Depends(current_ws)) -> Response:
    belge = ws.sartname.getir(sid)
    return _word_yaniti(gereksinim_word(belge), f"Gereksinimler - {belge['ad']}")


def _word_yaniti(icerik: bytes, ad: str) -> Response:
    return Response(
        content=icerik,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(ad + '.docx', safe='')}"},
    )


# ---------------------------------------------------------------- alt sistemler
@router.post("/{sid}/grupla")
def grupla(sid: str, req: BolmeIstegi, ws: UserWorkspace = Depends(current_ws)) -> Dict[str, Any]:
    ws.sartname.gruplamayi_baslat(sid, req.yonerge)
    return ws.sartname.getir(sid)


@router.post("/{sid}/grup")
def grup_kaydet(sid: str, req: GrupIstegi, ws: UserWorkspace = Depends(current_ws)) -> Dict[str, Any]:
    ws.sartname.grup_kaydet(sid, req.id, req.ad, req.aciklama, req.yuklenici)
    return ws.sartname.getir(sid)


@router.post("/{sid}/grup-birlestir")
def grup_birlestir(sid: str, req: BirlestirmeIstegi, ws: UserWorkspace = Depends(current_ws)) -> Dict[str, Any]:
    ws.sartname.grup_birlestir(sid, req.id, req.hedef)
    return ws.sartname.getir(sid)


@router.post("/{sid}/madde-tasi")
def madde_tasi(sid: str, req: TasimaIstegi, ws: UserWorkspace = Depends(current_ws)) -> Dict[str, Any]:
    ws.sartname.madde_tasi(sid, req.maddeler, req.hedef)
    return ws.sartname.getir(sid)


@router.get("/{sid}/grup/{gid}/word")
def grup_paketi(sid: str, gid: str, ws: UserWorkspace = Depends(current_ws)) -> Response:
    belge = ws.sartname.getir(sid)
    ad = next((g["ad"] for g in belge["gruplama"]["gruplar"] if g["id"] == gid), None)
    if ad is None:
        raise HTTPException(status_code=404, detail="Alt sistem bulunamadı; silinmiş olabilir.")
    return _word_yaniti(grup_word(belge, gid), f"{ad} - {belge['ad']}")


def _excel_yaniti(icerik: bytes, ad: str) -> Response:
    return Response(
        content=icerik,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(ad + '.xlsx', safe='')}"},
    )


# ---------------------------------------------------------------- uygunluk takibi
@router.post("/{sid}/takip")
def takip(sid: str, req: TakipIstegi, ws: UserWorkspace = Depends(current_ws)) -> Dict[str, Any]:
    return {"takip": ws.sartname.takip_guncelle(sid, req.idler, req.durum, req.sorumlu, req.aciklama)}


@router.get("/{sid}/takip/excel")
def takip_indir(sid: str, ws: UserWorkspace = Depends(current_ws)) -> Response:
    belge = ws.sartname.getir(sid)
    return _excel_yaniti(takip_excel(belge), f"Uygunluk - {belge['ad']}")


# ---------------------------------------------------------------- alt yüklenici teklifleri
@router.get("/{sid}/teklif")
def teklifler(sid: str, ws: UserWorkspace = Depends(current_ws)) -> Dict[str, Any]:
    return {"teklifler": ws.sartname.teklif_listele(sid)}


@router.post("/{sid}/teklif/yukle")
async def teklif_yukle(sid: str, request: Request, ws: UserWorkspace = Depends(current_ws)) -> Dict[str, Any]:
    """Firma adı, alt sistem ve genel hükümler seçimi başlıklardadır (X-Firma, X-Grup, X-Genel)."""
    ad, icerik = await _dosya(request)
    b = request.headers
    return await run_in_threadpool(ws.sartname.teklif_yukle, sid, ad, icerik, unquote(b.get("x-firma", "")),
                                   b.get("x-grup", ""), b.get("x-genel", "") == "1")


@router.get("/{sid}/teklif/excel")
def teklif_karsilastirma(sid: str, ws: UserWorkspace = Depends(current_ws)) -> Response:
    return _excel_yaniti(ws.sartname.teklif_excel(sid), f"Teklifler - {ws.sartname.getir(sid)['ad']}")


@router.get("/{sid}/teklif/{tid}")
def teklif(sid: str, tid: str, ws: UserWorkspace = Depends(current_ws)) -> Dict[str, Any]:
    return ws.sartname.teklif_getir(sid, tid)


@router.get("/{sid}/teklif/{tid}/excel")
def teklif_indir(sid: str, tid: str, ws: UserWorkspace = Depends(current_ws)) -> Response:
    return _excel_yaniti(ws.sartname.teklif_excel(sid, tid), f"Teklif - {ws.sartname.teklif_getir(sid, tid)['firma']}")


@router.post("/{sid}/teklif/{tid}/devam")
def teklif_devam(sid: str, tid: str, ws: UserWorkspace = Depends(current_ws)) -> Dict[str, Any]:
    ws.sartname.teklif_isle(sid, tid)
    return ws.sartname.teklif_getir(sid, tid)


@router.post("/{sid}/teklif/{tid}/aktar")
def teklif_aktar(sid: str, tid: str, ws: UserWorkspace = Depends(current_ws)) -> Dict[str, Any]:
    sayi = ws.sartname.teklif_takibe_aktar(sid, tid)
    return {"aktarilan": sayi, "takip": ws.sartname.getir(sid)["takip"]}


@router.delete("/{sid}/teklif/{tid}")
def teklif_sil(sid: str, tid: str, ws: UserWorkspace = Depends(current_ws)) -> Dict[str, Any]:
    ws.sartname.teklif_sil(sid, tid)
    return {"ok": True}


# ---------------------------------------------------------------- şartnameye soru
@router.get("/{sid}/soru")
def sorular(sid: str, ws: UserWorkspace = Depends(current_ws)) -> Dict[str, Any]:
    return ws.sartname.sorular(sid)


@router.post("/{sid}/soru")
def soru_sor(sid: str, req: SoruIstegi, ws: UserWorkspace = Depends(current_ws)) -> Dict[str, Any]:
    ws.sartname.soru_sor(sid, req.soru)
    return ws.sartname.sorular(sid)


@router.delete("/{sid}/soru")
def sorulari_sil(sid: str, ws: UserWorkspace = Depends(current_ws)) -> Dict[str, Any]:
    ws.sartname.sorulari_sil(sid)
    return ws.sartname.sorular(sid)


# ---------------------------------------------------------------- risk ve çelişki taraması
@router.get("/{sid}/risk")
def risk(sid: str, ws: UserWorkspace = Depends(current_ws)) -> Dict[str, Any]:
    return ws.sartname.risk_getir(sid)


@router.post("/{sid}/risk/tara")
def risk_tara(sid: str, req: RiskIstegi, ws: UserWorkspace = Depends(current_ws)) -> Dict[str, Any]:
    ws.sartname.risk_tara(sid, req.bastan)
    return ws.sartname.risk_getir(sid)


@router.post("/{sid}/risk/{bid}/kapat")
def risk_kapat(sid: str, bid: str, req: RiskKapatIstegi, ws: UserWorkspace = Depends(current_ws)) -> Dict[str, Any]:
    ws.sartname.risk_kapat(sid, bid, req.kapali)
    return ws.sartname.risk_getir(sid)


@router.get("/{sid}/risk/word")
def risk_word(sid: str, ws: UserWorkspace = Depends(current_ws)) -> Response:
    return _word_yaniti(ws.sartname.risk_word(sid), f"Risk raporu - {ws.sartname.getir(sid)['ad']}")


# ---------------------------------------------------------------- değişiklik karşılaştırma
@router.get("/{sid}/degisiklik")
def degisiklikler(sid: str, ws: UserWorkspace = Depends(current_ws)) -> Dict[str, Any]:
    return {"degisiklikler": ws.sartname.degisiklik_listele(sid)}


@router.post("/{sid}/degisiklik/yukle")
async def degisiklik_yukle(sid: str, request: Request, ws: UserWorkspace = Depends(current_ws)) -> Dict[str, Any]:
    """X-Bicim: "tam" (yeni sürümün tamamı) ya da "zeyilname" (yalnızca değişiklikler)."""
    ad, icerik = await _dosya(request)
    return await run_in_threadpool(ws.sartname.degisiklik_yukle, sid, ad, icerik, request.headers.get("x-bicim", ""))


@router.get("/{sid}/degisiklik/{did}")
def degisiklik(sid: str, did: str, ws: UserWorkspace = Depends(current_ws)) -> Dict[str, Any]:
    return ws.sartname.degisiklik_getir(sid, did)


@router.post("/{sid}/degisiklik/{did}/devam")
def degisiklik_devam(sid: str, did: str, ws: UserWorkspace = Depends(current_ws)) -> Dict[str, Any]:
    ws.sartname.degisiklik_isle(sid, did)
    return ws.sartname.degisiklik_getir(sid, did)


@router.post("/{sid}/degisiklik/{did}/uygula")
def degisiklik_uygula(sid: str, did: str, req: UygulaIstegi, ws: UserWorkspace = Depends(current_ws)) -> Dict[str, Any]:
    return ws.sartname.degisiklik_uygula(sid, did, req.farklar)


@router.get("/{sid}/degisiklik/{did}/excel")
def degisiklik_indir(sid: str, did: str, ws: UserWorkspace = Depends(current_ws)) -> Response:
    return _excel_yaniti(ws.sartname.degisiklik_excel(sid, did), f"Değişiklikler - {ws.sartname.getir(sid)['ad']}")


@router.delete("/{sid}/degisiklik/{did}")
def degisiklik_sil(sid: str, did: str, ws: UserWorkspace = Depends(current_ws)) -> Dict[str, Any]:
    ws.sartname.degisiklik_sil(sid, did)
    return {"ok": True}
