"""
Kütüphane yönetimi: oluşturma, belge ekleme, seviye / kilit ayarı, işleme (madde ayrıştırma, atıf grafı,
vektörler), atıf grafını görüntüleme ve çalışılacak kütüphaneyi seçme.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from app.api.deps import current_user, current_ws, registry, ws_locked
from app.components.graph_view import build_article_graph_data, build_document_graph_data, build_full_corpus_graph_data
from app.user_sessions import UserWorkspace
from src.library import levels
from src.library.profil import TANITIM_SINIRI
from src.library.store import (
    AYRISTIRMALAR, DUZENLENEBILIR, KAPSAMLAR, KutuphaneHatasi, KutuphaneYok, tanim_ozeti,
)

router = APIRouter()

MAX_BELGE_BYTES = 25 * 1024 * 1024
MAX_BELGE_SAYISI = 400
MAX_OZEL_KUTUPHANE = 5  # kullanıcı başına


class KutuphaneOlustur(BaseModel):
    ad: str = Field(max_length=160)
    kisa_ad: str = Field(default="", max_length=40)
    ortak: bool = False


class KutuphaneKaydet(BaseModel):
    ad: str = Field(max_length=160)
    kisa_ad: str = Field(default="", max_length=40)
    kurum_adlari: Optional[List[str]] = Field(default=None, max_length=10)
    tanitim: Optional[str] = Field(default=None, max_length=TANITIM_SINIRI)
    belgeler: List[Dict[str, Any]] = Field(default_factory=list, max_length=MAX_BELGE_SAYISI)


def _tanim(user: Dict[str, Any], kimlik: str, yonetim: bool = False) -> Dict[str, Any]:
    tanim = registry.depo.oku(kimlik)
    if not registry.gorebilir(user, tanim):
        raise KutuphaneYok("Kütüphane bulunamadı.")
    if yonetim and not registry.yonetebilir(user, tanim):
        raise HTTPException(status_code=403, detail="Bu kütüphaneyi yalnızca yönetici düzenleyebilir.")
    return tanim


def _degistirilebilir(user: Dict[str, Any], kimlik: str) -> Dict[str, Any]:
    tanim = _tanim(user, kimlik, yonetim=True)
    if registry.islemler.suruyor(kimlik):
        raise KutuphaneHatasi("Kütüphane şu an işleniyor. Bitince değişiklik yapabilirsiniz.")
    return tanim


def _ozet(user: Dict[str, Any], t: Dict[str, Any], secili: str) -> Dict[str, Any]:
    r = t.get("son_islem") or {}
    return {
        "id": t["id"], "ad": t["ad"], "kisa_ad": t["kisa_ad"], "ortak": t.get("sahip") is None,
        "varsayilan": bool(t.get("varsayilan")), "secili": t["id"] == secili, "hazir": bool(t.get("yayin")),
        "guncel": bool(t.get("yayin")) and t.get("yayin_ozeti") == tanim_ozeti(t),
        "yonetebilir": registry.yonetebilir(user, t), "belge_sayisi": len(t["belgeler"]),
        "madde_sayisi": r.get("madde_sayisi", 0), "atif_sayisi": r.get("kenar_sayisi", 0),
        "iliski_sayisi": r.get("iliski_sayisi", 0),
        "islem": registry.islemler.durum(t["id"]), "hata": r.get("mesaj") if r.get("durum") == "hata" else None,
        "son_islem": r.get("zaman"),
    }


def _detay(user: Dict[str, Any], t: Dict[str, Any], secili: str) -> Dict[str, Any]:
    raporlar = {r["belge_id"]: r for r in (t.get("son_islem") or {}).get("belgeler") or []}
    alanlar = ("belge_id", "dosya", *DUZENLENEBILIR)
    return {
        **_ozet(user, t, secili),
        "kurum_adlari": t.get("kurum_adlari") or [],
        "tanitim": t.get("tanitim") or "",
        "belgeler": [{**{a: b.get(a) for a in alanlar}, "rapor": raporlar.get(b["belge_id"])} for b in t["belgeler"]],
        "secenekler": {"seviyeler": levels.SEVIYELER, "kapsamlar": KAPSAMLAR, "ayristirmalar": AYRISTIRMALAR},
    }


@router.get("/api/kutuphaneler")
def get_kutuphaneler(user: Dict[str, Any] = Depends(current_user), ws: UserWorkspace = Depends(current_ws)) -> Dict[str, Any]:
    return {"kutuphaneler": [_ozet(user, t, ws.kutuphane.id) for t in registry.depo.listele() if registry.gorebilir(user, t)]}


@router.post("/api/kutuphaneler")
def post_kutuphane(
    req: KutuphaneOlustur, user: Dict[str, Any] = Depends(current_user), ws: UserWorkspace = Depends(current_ws)
) -> Dict[str, Any]:
    if req.ortak and user.get("role") != "yonetici":
        raise HTTPException(status_code=403, detail="Ortak kütüphaneyi yalnızca yönetici oluşturabilir.")
    if not req.ortak:
        benim = [t for t in registry.depo.listele() if t.get("sahip") is not None and int(t["sahip"]) == int(user["id"])]
        if len(benim) >= MAX_OZEL_KUTUPHANE:
            raise KutuphaneHatasi(f"En fazla {MAX_OZEL_KUTUPHANE} özel kütüphane oluşturabilirsiniz.")
    t = registry.depo.olustur(req.ad, req.kisa_ad, sahip=None if req.ortak else int(user["id"]))
    return _detay(user, t, ws.kutuphane.id)


@router.get("/api/kutuphaneler/{kimlik}")
def get_kutuphane(
    kimlik: str, user: Dict[str, Any] = Depends(current_user), ws: UserWorkspace = Depends(current_ws)
) -> Dict[str, Any]:
    return _detay(user, _tanim(user, kimlik), ws.kutuphane.id)


@router.get("/api/kutuphaneler/{kimlik}/belgeler")
def get_kutuphane_belgeler(kimlik: str, user: Dict[str, Any] = Depends(current_user)) -> Dict[str, Any]:
    """Yayındaki sürümün belge listesi (seçili kütüphane için /api/corpus ile aynı biçim)."""
    return registry.corpus_info(registry.kutuphane_al(user, kimlik))


@router.get("/api/kutuphaneler/{kimlik}/durum")
def get_kutuphane_durum(
    kimlik: str, user: Dict[str, Any] = Depends(current_user), ws: UserWorkspace = Depends(current_ws)
) -> Dict[str, Any]:
    return _ozet(user, _tanim(user, kimlik), ws.kutuphane.id)


@router.put("/api/kutuphaneler/{kimlik}")
def put_kutuphane(
    kimlik: str, req: KutuphaneKaydet, user: Dict[str, Any] = Depends(current_user), ws: UserWorkspace = Depends(current_ws)
) -> Dict[str, Any]:
    """Kütüphane tanımını kaydeder ve değişiklik varsa işlemeyi arka planda başlatır."""
    _degistirilebilir(user, kimlik)
    t = registry.depo.tanim_kaydet(kimlik, req.ad, req.kisa_ad, req.belgeler, req.kurum_adlari, req.tanitim)
    if t.get("yayin"):
        registry.kutuphaneler.al(kimlik)  # ad ve tanıtım açık sohbetlerde de hemen geçerli olsun
    if t["belgeler"] and t.get("yayin_ozeti") != tanim_ozeti(t):
        registry.islemler.baslat(kimlik)
    return _detay(user, t, ws.kutuphane.id)


@router.post("/api/kutuphaneler/{kimlik}/isle")
def post_kutuphane_isle(
    kimlik: str, user: Dict[str, Any] = Depends(current_user), ws: UserWorkspace = Depends(current_ws)
) -> Dict[str, Any]:
    """Tanım değişmeden yeniden işler (ör. önceki deneme yarıda kaldıysa)."""
    t = _degistirilebilir(user, kimlik)
    registry.islemler.baslat(kimlik)
    return _ozet(user, t, ws.kutuphane.id)


@router.delete("/api/kutuphaneler/{kimlik}")
def delete_kutuphane(
    kimlik: str, user: Dict[str, Any] = Depends(current_user), ws: UserWorkspace = Depends(current_ws)
) -> Dict[str, Any]:
    _degistirilebilir(user, kimlik)
    if ws.kutuphane.id == kimlik:
        raise KutuphaneHatasi("Şu an bu kütüphaneyle çalışıyorsunuz. Silmeden önce başka bir kütüphane seçin.")
    registry.depo.sil(kimlik)
    registry.kutuphaneler.unut(kimlik)
    return get_kutuphaneler(user, ws)


@router.post("/api/kutuphaneler/{kimlik}/belge")
async def post_belge(kimlik: str, ad: str, request: Request, user: Dict[str, Any] = Depends(current_user)) -> Dict[str, Any]:
    """Dosya içeriği istek gövdesinde ham olarak gelir; `ad` dosyanın adıdır."""
    tanim = await run_in_threadpool(_degistirilebilir, user, kimlik)
    if len(tanim["belgeler"]) >= MAX_BELGE_SAYISI:
        raise KutuphaneHatasi(f"Bir kütüphanede en fazla {MAX_BELGE_SAYISI} belge olabilir.")
    icerik = bytearray()
    async for parca in request.stream():
        icerik += parca
        if len(icerik) > MAX_BELGE_BYTES:
            raise HTTPException(status_code=413, detail=f"Dosya çok büyük (en fazla {MAX_BELGE_BYTES // 2**20} MB).")
    belge = await run_in_threadpool(registry.depo.belge_ekle, kimlik, ad, bytes(icerik))
    return {"belge": {a: belge.get(a) for a in ("belge_id", "dosya", *DUZENLENEBILIR)}}


@router.delete("/api/kutuphaneler/{kimlik}/belge/{belge_id}")
def delete_belge(kimlik: str, belge_id: str, user: Dict[str, Any] = Depends(current_user)) -> Dict[str, Any]:
    _degistirilebilir(user, kimlik)
    registry.depo.belge_sil(kimlik, belge_id)
    return {"ok": True}


@router.get("/api/kutuphaneler/{kimlik}/graf")
def get_kutuphane_graf(
    kimlik: str, belge: Optional[str] = None, madde: Optional[str] = None, tam: bool = False, user: Dict[str, Any] = Depends(current_user)
) -> Dict[str, Any]:
    """
    Atıf grafı: varsayılan olarak belgeler arası; `belge` verilirse o belgenin maddeleri ve bağlı maddeler;
    `madde` verilirse o maddenin fıkra / bentleri, bütün bağları ve bağlantı listesi; `tam` ile kütüphanenin bütün madde grafı.
    """
    k = registry.kutuphane_al(user, kimlik)
    if madde:
        if not k.doc_loader.get_article(madde):
            raise HTTPException(status_code=404, detail="Madde bulunamadı.")
        return build_article_graph_data(k.doc_loader, madde)
    if belge:
        if belge not in k.doc_loader.documents_by_id:
            raise HTTPException(status_code=404, detail="Mevzuat belgesi bulunamadı.")
        return build_full_corpus_graph_data(k.doc_loader, belge)
    return k.full_graph_data if tam else build_document_graph_data(k.doc_loader)


@router.post("/api/kutuphaneler/{kimlik}/sec")
def post_kutuphane_sec(kimlik: str, ws: UserWorkspace = Depends(current_ws)) -> Dict[str, Any]:
    """Çalışılan kütüphaneyi değiştirir; açık proje kaydedilir, masa boş açılır."""
    with ws_locked(ws):
        ws.kutuphane_sec(kimlik)
        return ws.build_client_state()


@router.post("/api/kutuphaneler/{kimlik}/varsayilan")
def post_kutuphane_varsayilan(
    kimlik: str, user: Dict[str, Any] = Depends(current_user), ws: UserWorkspace = Depends(current_ws)
) -> Dict[str, Any]:
    if user.get("role") != "yonetici":
        raise HTTPException(status_code=403, detail="Ana kütüphaneyi yalnızca yönetici değiştirebilir.")
    registry.depo.varsayilan_yap(kimlik)
    return get_kutuphaneler(user, ws)
