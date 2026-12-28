"""
Atıf grafı görünümleri (app/components/graph_view.py).

`vis-network` tuvali için düğüm (`nodes`) ve yönlü kenar (`edges`) verisi üretir: açık maddenin çevresi,
kütüphanenin bütün madde grafı, belgeler arası graf, tek belgenin madde grafı ve tek maddenin ayrıntı grafı
(fıkra ve bentleri, atıf yaptığı / ona atıf yapan yerler, ilişkili maddeler, kütüphane dışı mevzuat).

Kenarlardaki `grup`, arayüzdeki süzgeçlerin karşılığıdır: atif | iliski | paralel | belge | dis | yapi.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Set, Tuple

from src.library.levels import KURUM_YONETMELIGI, SEVIYELER, YONERGE

# Renkler arayüzdeki seviye renkleriyle aynıdır (app.css: --lvl1 … --lvl6)
NORM_LEVEL_COLORS: Dict[int, str] = {1: "#5b2a86", 2: "#991b1b", 3: "#b4690e", 4: "#1e3a8a", 5: "#15803d", 6: "#64748b"}
DIS_RENK = {"background": "#ffffff", "border": "#94a3b8"}
ILISKI_RENK = {"iliski": "#0f766e", "paralel": "#a3b8b5"}
NORM_LEVEL_SIZES: Dict[int, int] = {1: 32, 2: 30, 3: 25, 4: 27, 5: 22, 6: 20}

EDGE_RELATION_COLORS: Dict[str, str] = {
    "DAYANAK_ALIR": "#64748B",
    "SURE_VEYA_SAYI_BAGLAR": "#EF4444",
    "USUL_BELIRLER": "#3B82F6",
    "ISTISNA_GETIRIR": "#8B5CF6",
}


def _short_mevzuat_tag(corpus: Any, madde_id: str, mevzuat_adi: str = "") -> str:
    """Düğüm etiketi okunaklı olsun diye belgenin kısa adını döndürür."""
    doc = corpus.document_of(madde_id)
    if doc:
        return doc["kisa_ad"]
    return (mevzuat_adi[:18] + "...") if len(mevzuat_adi) > 18 else (mevzuat_adi or "Mevzuat")


def build_legislation_graph_data(
    corpus: Any,
    target_madde: Dict[str, Any],
    context_articles: List[Dict[str, Any]],
    impact_data: Dict[str, Any],
) -> Dict[str, List[Dict[str, Any]]]:
    """
    Hedef maddeyi, bağlamdaki üst/alt norm maddelerini ve Domino Etki Puanlayıcının
    tespit ettiği bağımlı maddeleri Web IDE `vis-network` graf formatında döndürür.
    """
    node_map: Dict[str, Dict[str, Any]] = {}
    target_id = str(
        (target_madde or {}).get("madde_id")
        or (impact_data or {}).get("target_madde_id")
        or ""
    )

    if target_id:
        node_map[target_id] = {
            "madde_id": target_id,
            "madde_no": (target_madde or {}).get("madde_no")
            or (impact_data or {}).get("target_madde_no")
            or target_id.split("_")[-1],
            "madde_basligi": (target_madde or {}).get("madde_basligi")
            or (impact_data or {}).get("target_madde_basligi")
            or "",
            "mevzuat_adi": (target_madde or {}).get("mevzuat_adi")
            or (impact_data or {}).get("target_mevzuat_adi")
            or "",
            "norm_seviyesi": int(
                (target_madde or {}).get("norm_seviyesi")
                or (impact_data or {}).get("target_norm_seviyesi")
                or KURUM_YONETMELIGI
            ),
        }

    for art in context_articles or []:
        m_id = str(art.get("madde_id") or "")
        if not m_id:
            continue
        node_map[m_id] = {
            "madde_id": m_id,
            "madde_no": art.get("madde_no", ""),
            "madde_basligi": art.get("madde_basligi", ""),
            "mevzuat_adi": art.get("mevzuat_adi", ""),
            "norm_seviyesi": int(art.get("norm_seviyesi") or KURUM_YONETMELIGI),
        }

    for dep in (impact_data or {}).get("direct_dependents", []):
        m_id = str(dep.get("madde_id") or "")
        if m_id and m_id not in node_map:
            node_map[m_id] = {
                "madde_id": m_id,
                "madde_no": dep.get("madde_no", ""),
                "madde_basligi": dep.get("madde_basligi", ""),
                "mevzuat_adi": dep.get("mevzuat_adi", ""),
                "norm_seviyesi": int(dep.get("norm_seviyesi") or YONERGE),
            }

    for dep2 in (impact_data or {}).get("indirect_dependents", []):
        m_id = str(dep2.get("madde_id") or "")
        if m_id and m_id not in node_map:
            node_map[m_id] = {
                "madde_id": m_id,
                "madde_no": dep2.get("madde_no", ""),
                "madde_basligi": dep2.get("madde_basligi", ""),
                "mevzuat_adi": dep2.get("mevzuat_adi", ""),
                "norm_seviyesi": int(dep2.get("norm_seviyesi") or YONERGE),
            }

    nodes: List[Dict[str, Any]] = []
    for m_id, info in node_map.items():
        level = int(info.get("norm_seviyesi") or KURUM_YONETMELIGI)
        is_center = m_id == target_id
        short_tag = _short_mevzuat_tag(corpus, m_id, info.get("mevzuat_adi", ""))
        madde_no = str(info.get("madde_no") or m_id.split(":")[-1])
        if not madde_no.lower().startswith("madde"):
            madde_no = f"Madde {madde_no}"
        baslik = info.get("madde_basligi") or ""

        nodes.append(
            {
                "id": m_id,
                "label": f"[ODAK]\n{short_tag}\n{madde_no}" if is_center else f"{short_tag}\n{madde_no}",
                "title": f"{info.get('mevzuat_adi', short_tag)} | {madde_no} - {baslik} (Seviye {level})",
                "size": 34 if is_center else NORM_LEVEL_SIZES.get(level, 24),
                "color": {
                    "background": NORM_LEVEL_COLORS.get(level, "#1E3A8A"),
                    "border": "#F59E0B" if is_center else "#475569",
                },
                "borderWidth": 4 if is_center else 2,
                "level": level,
            }
        )

    edges: List[Dict[str, Any]] = []
    seen_edges: Set[Tuple[str, str, str]] = set()

    def add_edge(src: str, dst: str, rel_type: str) -> None:
        if not src or not dst or src == dst:
            return
        if src not in node_map or dst not in node_map:
            return
        key = (src, dst, rel_type)
        if key in seen_edges:
            return
        seen_edges.add(key)

        edge_color = EDGE_RELATION_COLORS.get(rel_type, "#64748B")
        edges.append(
            {
                "from": src,
                "to": dst,
                "label": rel_type,
                "color": {"color": edge_color, "highlight": "#F59E0B"},
                "dashes": rel_type == "SURE_VEYA_SAYI_BAGLAR",
                "width": 2.4 if rel_type == "SURE_VEYA_SAYI_BAGLAR" else 1.8,
                "arrows": "to",
            }
        )

    if target_id:
        for dep in (impact_data or {}).get("direct_dependents", []):
            add_edge(
                src=str(dep.get("madde_id") or ""),
                dst=target_id,
                rel_type=str(dep.get("iliski_tipi") or "DAYANAK_ALIR"),
            )
        for dep2 in (impact_data or {}).get("indirect_dependents", []):
            add_edge(
                src=str(dep2.get("madde_id") or ""),
                dst=str(dep2.get("araci_madde_id") or target_id),
                rel_type=str(dep2.get("iliski_tipi") or "DAYANAK_ALIR"),
            )

    for k_edge in corpus.graph.all_edges():
        add_edge(
            str(k_edge.get("kaynak_madde_id") or ""),
            str(k_edge.get("hedef_madde_id") or ""),
            str(k_edge.get("iliski_tipi") or "DAYANAK_ALIR"),
        )

    return {"nodes": nodes, "edges": edges}


def _madde_etiketi(madde_no: str, madde_id: str) -> str:
    no = str(madde_no or madde_id.split("_")[-1])
    return no if no.lower().startswith(("madde", "geçici", "ek")) else f"Madde {no}"


def _madde_dugumu(corpus: Any, madde_id: str) -> Optional[Dict[str, Any]]:
    art = corpus.get_article(madde_id)
    if not art:
        return None
    level = int(art.get("norm_seviyesi") or KURUM_YONETMELIGI)
    no, baslik = _madde_etiketi(art.get("madde_no", ""), madde_id), art.get("madde_basligi") or ""
    return {
        "id": madde_id, "tur": "madde", "level": level, "borderWidth": 2,
        "label": f"{_short_mevzuat_tag(corpus, madde_id, art.get('mevzuat_adi', ''))}\n{no}",
        "title": f"{art.get('mevzuat_adi', '')} | {no}" + (f" - {baslik}" if baslik else "") + f" (Seviye {level}) — Açmak için tıklayın",
        "size": NORM_LEVEL_SIZES.get(level, 22),
        "color": {"background": NORM_LEVEL_COLORS.get(level, "#1E3A8A"), "border": "#475569"},
    }


def _belge_dugumu(corpus: Any, mevzuat_id: str) -> Dict[str, Any]:
    info = corpus.doc_index[mevzuat_id]
    level = info["norm_seviyesi"]
    return {
        "id": mevzuat_id, "tur": "belge", "level": level, "shape": "square", "size": 16, "borderWidth": 2,
        "label": _kisalt(info["kisa_ad"], 34), "title": f"{info['ad']} (belgenin bütünü)",
        "color": {"background": NORM_LEVEL_COLORS.get(level, "#1E3A8A"), "border": "#475569"},
    }


def _kisalt(ad: str, n: int) -> str:
    return ad if len(ad) <= n else ad[: n - 1] + "…"


# Atıf yapılan maddenin kütüphanede olmama nedeni (`src/library/build.py` yazar)
EKSIK_NEDENLERI = {
    "kapsam_disi": "bu madde kütüphaneye alınmadı",
    "yururlukte_degil": "yürürlükten kaldırılmış",
    "belgede_yok": "belgede bu numarada madde yok",
}


def _yer_adi(fikra: str = "", bent: str = "", alt_bent: str = "") -> str:
    """"f.2 (b) 1" biçiminde kısa yer adı."""
    return " ".join(p for p in (f"f.{fikra}" if fikra and fikra != "0" else "", f"({bent})" if bent else "", alt_bent) if p)


def _iliski_kenari(k: Dict[str, Any]) -> Dict[str, Any]:
    grup = "paralel" if k.get("bag") == "paralel" else "iliski"
    ad = "Benzer düzenleme" if grup == "paralel" else "İlişkili madde (atıf yok)"
    return {
        "from": k["kaynak_madde_id"], "to": k["hedef_madde_id"], "grup": grup, "label": "",
        "title": ad + (f": {k['konu']}" if k.get("konu") else ""),
        "dashes": [2, 5] if grup == "paralel" else [7, 5], "width": 1.2 if grup == "paralel" else 1.6,
        "color": {"color": ILISKI_RENK[grup], "highlight": "#F59E0B"},
    }


def _atif_kenari(src: str, dst: str, rel_type: str, **ek: Any) -> Dict[str, Any]:
    return {
        "from": src, "to": dst, "label": rel_type, "grup": "atif", "arrows": "to",
        "color": {"color": EDGE_RELATION_COLORS.get(rel_type, "#64748B"), "highlight": "#F59E0B"},
        "dashes": False, "width": 2.0 if rel_type == "SURE_VEYA_SAYI_BAGLAR" else 1.4, **ek,
    }


def _belge_kenari(src: str, dst: str) -> Dict[str, Any]:
    return {
        "from": src, "to": dst, "grup": "belge", "label": "", "arrows": "to", "width": 1.2, "title": "Belgenin bütününe atıf (madde numarası yazılmamış)",
        "color": {"color": "#94a3b8", "highlight": "#F59E0B"},
    }


def build_full_corpus_graph_data(corpus: Any, mevzuat_id: Optional[str] = None) -> Dict[str, Any]:
    """
    Kütüphanedeki atıf yapan / atıf alan bütün maddelerin grafı. `mevzuat_id` verilirse yalnızca o belgenin
    maddeleri ve onlara bağlı maddeler alınır; bu görünümde ilişkili maddeler ve belge atıfları da bulunur.
    """
    graph = corpus.graph
    nodes: Dict[str, Dict[str, Any]] = {}

    def _ekle(*idler: str) -> bool:
        for i in idler:
            if i not in nodes:
                n = _belge_dugumu(corpus, i) if i in corpus.doc_index else _madde_dugumu(corpus, i)
                if n is None:
                    return False
                nodes[i] = n
        return True

    edges: List[Dict[str, Any]] = []
    seen: Set[Tuple[str, str]] = set()
    for e in graph.all_edges():
        if mevzuat_id and mevzuat_id not in (e.get("kaynak_mevzuat_id"), e.get("hedef_mevzuat_id")):
            continue
        src, dst = str(e.get("kaynak_madde_id") or ""), str(e.get("hedef_madde_id") or "")
        if src and dst and src != dst and (src, dst) not in seen and _ekle(src, dst):
            seen.add((src, dst))
            edges.append(_atif_kenari(src, dst, str(e.get("iliski_tipi") or "DAYANAK_ALIR")))
    if mevzuat_id:
        belge_atifli = {(e["from"], str(corpus.get_article(e["to"]).get("mevzuat_id"))) for e in edges}
        for k in graph.data.get("belge_atiflari") or []:
            src, hedef = k["kaynak_madde_id"], k["hedef_mevzuat_id"]
            if k["kaynak_mevzuat_id"] == mevzuat_id and (src, hedef) not in belge_atifli | seen and _ekle(src, hedef):
                seen.add((src, hedef))
                edges.append(_belge_kenari(src, hedef))
        for k in graph.data.get("iliskiler") or []:
            if mevzuat_id in (k["kaynak_mevzuat_id"], k["hedef_mevzuat_id"]) and _ekle(k["kaynak_madde_id"], k["hedef_madde_id"]):
                edges.append(_iliski_kenari(k))
        # Hiçbir bağı olmayan maddeler de grafta görünür
        _ekle(*(m["madde_id"] for m in corpus.documents_by_id[mevzuat_id].get("maddeler", [])))
    return {"nodes": list(nodes.values()), "edges": edges}


def build_article_graph_data(corpus: Any, madde_id: str) -> Dict[str, Any]:
    """
    Tek maddenin ayrıntı grafı ve bağlantı listesi. Atıflar, yapıldıkları fıkra / bent düğümünden çıkar;
    maddeye gelen atıflar gösterdikleri fıkra / bende bağlanır.
    """
    graph, art = corpus.graph, corpus.get_article(madde_id)
    merkez = _madde_dugumu(corpus, madde_id)
    merkez.update(size=34, borderWidth=4, color={**merkez["color"], "border": "#F59E0B"})
    nodes: Dict[str, Dict[str, Any]] = {madde_id: merkez}
    edges: List[Dict[str, Any]] = []
    liste: Dict[str, List[Dict[str, Any]]] = {"cikan": [], "gelen": [], "iliskili": [], "belge": [], "dis": [], "eksik": []}
    # Eklerin metni fıkralara ayrılmaz (fikra_no 0); atıfları maddenin kendisinden çıkar
    fikralar = {str(f.get("fikra_no", 1)): f for f in art.get("fikralar", []) if f.get("fikra_no") != 0}

    def _yapi(ust: str, kimlik: str, etiket: str, baslik: str, boy: int) -> str:
        if kimlik not in nodes:
            nodes[kimlik] = {
                "id": kimlik, "tur": "parca", "label": etiket, "title": baslik[:300], "size": boy, "borderWidth": 1, "level": merkez["level"],
                "color": {"background": "#e8edf5", "border": merkez["color"]["background"]},
            }
            edges.append({"from": ust, "to": kimlik, "grup": "yapi", "label": "", "width": 1, "color": {"color": "#cbd5e1", "highlight": "#94a3b8"}})
        return kimlik

    def _parca(fikra: str = "", bent: str = "") -> str:
        """Fıkra / bent düğümünün kimliği; tek fıkralı maddede fıkra düğümü açılmaz."""
        ust = madde_id
        if fikra and fikra != "0" and (len(fikralar) > 1 or fikra not in fikralar):
            ust = _yapi(ust, f"{madde_id}#f{fikra}", f"{fikra}. fıkra", (fikralar.get(fikra) or {}).get("metin") or f"{fikra}. fıkra", 13)
        if bent:
            kayit = next((b for f, v in fikralar.items() if not fikra or f == fikra for b in v.get("bentler", []) if str(b.get("bent_no", "")).lower() == bent.lower()), {})
            ust = _yapi(ust, f"{madde_id}#f{fikra}b{bent.lower()}", f"({bent})", kayit.get("metin") or f"{bent} bendi", 9)
        return ust

    for no, f in fikralar.items():
        if len(fikralar) > 1:
            _parca(no)
        for b in f.get("bentler", []):
            _parca(no, str(b.get("bent_no", "")))

    def _baslik(mid: str) -> Dict[str, Any]:
        a = corpus.get_article(mid)
        return {
            "madde_id": mid, "ad": f"{_short_mevzuat_tag(corpus, mid, a.get('mevzuat_adi', ''))} {_madde_etiketi(a.get('madde_no', ''), mid)}",
            "baslik": a.get("madde_basligi") or "", "norm_seviyesi": a.get("norm_seviyesi"), "degistirilemez": bool(a.get("degistirilemez")),
        }

    for yon, kenarlar in (("cikan", graph.out_edges(madde_id)), ("gelen", graph.in_edges(madde_id))):
        for e in kenarlar:
            diger = e["hedef_madde_id"] if yon == "cikan" else e["kaynak_madde_id"]
            dugum = nodes.get(diger) or _madde_dugumu(corpus, diger)
            if not dugum:
                continue
            nodes[diger] = dugum
            tip = str(e.get("iliski_tipi") or "DAYANAK_ALIR")
            yerler = e.get("yerler") or [{}]
            gorulen: Set[Tuple[str, str]] = set()
            for y in yerler:
                kaynak = _yer_adi(y.get("kaynak_fikra", ""), y.get("kaynak_bent", ""))
                hedef = _yer_adi(y.get("hedef_fikra", ""), y.get("hedef_bent", ""), y.get("hedef_alt_bent", ""))
                if yon == "cikan":
                    uc, etiket = _parca(y.get("kaynak_fikra", ""), y.get("kaynak_bent", "")), hedef
                else:
                    uc, etiket = _parca(y.get("hedef_fikra", ""), y.get("hedef_bent", "")), kaynak
                if (uc, etiket) in gorulen:
                    continue
                gorulen.add((uc, etiket))
                edges.append(_atif_kenari(*((uc, diger) if yon == "cikan" else (diger, uc)), tip, label=etiket, title=e.get("atif_metni", "")[:300]))
            liste[yon].append({
                **_baslik(diger), "tip": tip, "metin": e.get("atif_metni", ""), "uzman": e.get("kaynak") == "uzman_eslemesi",
                "yerler": [
                    {"kaynak": _yer_adi(y.get("kaynak_fikra", ""), y.get("kaynak_bent", "")),
                     "hedef": _yer_adi(y.get("hedef_fikra", ""), y.get("hedef_bent", ""), y.get("hedef_alt_bent", "")),
                     "bulunamadi": bool(y.get("yer_bulunamadi"))} for y in yerler
                ],
            })
    for y in graph.ic_atiflar.get(madde_id, []):
        a, b = _parca(y.get("kaynak_fikra", ""), y.get("kaynak_bent", "")), _parca(y.get("hedef_fikra", ""), y.get("hedef_bent", ""))
        if a != b:
            edges.append(_atif_kenari(a, b, "USUL_BELIRLER", label="", title="Madde içi atıf", grup="yapi", width=1.2))
    for k in sorted(graph.iliskiler.get(madde_id, []), key=lambda k: (k.get("bag") == "paralel", -k["skor"])):
        diger = k["hedef_madde_id"] if k["kaynak_madde_id"] == madde_id else k["kaynak_madde_id"]
        dugum = nodes.get(diger) or _madde_dugumu(corpus, diger)
        if dugum:
            nodes[diger] = dugum
            edges.append(_iliski_kenari(k))
            liste["iliskili"].append({**_baslik(diger), "konu": k.get("konu", ""), "paralel": k.get("bag") == "paralel", "dogrulanmadi": bool(k.get("dogrulanmadi"))})
    atifli_belgeler = {corpus.get_article(x["madde_id"]).get("mevzuat_id") for x in liste["cikan"]}
    for k in graph.belge_atiflari.get(madde_id, []):
        if k["hedef_mevzuat_id"] in atifli_belgeler or k["hedef_mevzuat_id"] not in corpus.doc_index:
            continue
        nodes.setdefault(k["hedef_mevzuat_id"], _belge_dugumu(corpus, k["hedef_mevzuat_id"]))
        edges.append(_belge_kenari(madde_id, k["hedef_mevzuat_id"]))
        liste["belge"].append({"mevzuat_id": k["hedef_mevzuat_id"], "ad": corpus.doc_index[k["hedef_mevzuat_id"]]["ad"], "metin": k.get("atif_metni", "")})
    dislar: Dict[str, Dict[str, Any]] = {}
    for k in graph.dis_atiflar.get(madde_id, []):
        d = dislar.setdefault(k["ad"], {"ad": k["tam_ad"], "maddeler": [], "metin": k.get("atif_metni", "")})
        d["ad"] = max(d["ad"], k["tam_ad"], key=len)
        d["maddeler"] += [m for m in k.get("maddeler", []) if m not in d["maddeler"]]
    for ad, d in dislar.items():
        kimlik = f"dis:{ad}"
        nodes[kimlik] = {
            "id": kimlik, "tur": "dis", "label": _kisalt(d["ad"], 34), "title": f"{d['ad']} — kütüphanede yok", "shape": "square", "size": 12,
            "borderWidth": 2, "level": 9, "color": DIS_RENK, "shapeProperties": {"borderDashes": [4, 3]},
        }
        edges.append({**_belge_kenari(madde_id, kimlik), "grup": "dis", "label": ("m. " + ", ".join(d["maddeler"]))[:30] if d["maddeler"] else "", "title": d["metin"]})
        liste["dis"].append(d)
    for k in graph.eksik_atiflar.get(madde_id, []):
        belge = corpus.doc_index.get(k.get("hedef_mevzuat_id") or "", {})
        kayit = {"ad": f"{belge.get('kisa_ad', '')} {_kimlikten_no(k['aranan'])}".strip(), "metin": k.get("atif_metni", ""),
                 "neden": EKSIK_NEDENLERI.get(k.get("neden", ""), "")}
        if kayit not in liste["eksik"]:
            liste["eksik"].append(kayit)
    return {"nodes": list(nodes.values()), "edges": edges, "madde": {**_baslik(madde_id), "mevzuat_id": art.get("mevzuat_id")}, "baglar": liste}


def _kimlikten_no(madde_id: str) -> str:
    m = re.search(r"_(gm|em|m)(\d+)(\w*)$", madde_id)
    return f"{ {'gm': 'Geçici m.', 'em': 'Ek m.', 'm': 'm.'}[m.group(1)] }{m.group(2)}{('/' + m.group(3).upper()) if m.group(3) else ''}" if m else ""


def build_document_graph_data(corpus: Any) -> Dict[str, Any]:
    """
    Belgeler arası graf: her düğüm bir belgedir; kenarın kalınlığı iki belge arasındaki atıf sayısını
    gösterir. Hiç bağlantısı olmayan belgeler `baglantisiz` listesinde döner.
    """
    counts: Dict[Tuple[str, str], int] = {}
    for e in [*corpus.graph.all_edges(), *(corpus.graph.data.get("belge_atiflari") or [])]:
        key = (str(e.get("kaynak_mevzuat_id") or ""), str(e.get("hedef_mevzuat_id") or ""))
        if key[0] != key[1] and key[0] in corpus.documents_by_id and key[1] in corpus.documents_by_id:
            counts[key] = counts.get(key, 0) + 1
    incoming: Dict[str, int] = {}
    for (_, dst), n in counts.items():
        incoming[dst] = incoming.get(dst, 0) + n
    linked = {mid for key in counts for mid in key}
    nodes = []
    for mid, info in corpus.doc_index.items():
        if mid not in linked:
            continue
        level = info["norm_seviyesi"]
        nodes.append({
            "id": mid,
            "label": info["kisa_ad"] if len(info["kisa_ad"]) <= 34 else info["kisa_ad"][:32] + "…",
            "title": f"{info['ad']} · {SEVIYELER.get(level, '')} · {incoming.get(mid, 0)} atıf alıyor",
            "size": min(44, 13 + 3.2 * incoming.get(mid, 0) ** 0.5),
            # Çok atıf alan belgelerin adı uzaktan da okunur
            "font": {"size": round(11 + 1.6 * incoming.get(mid, 0) ** 0.5)},
            "color": {"background": NORM_LEVEL_COLORS.get(level, "#1E3A8A"), "border": "#475569"},
            "borderWidth": 1,
            "level": level,
        })
    edges = [
        {
            "from": src, "to": dst, "title": f"{n} atıf", "arrows": "to", "width": min(6.0, 0.8 + 0.5 * n ** 0.5),
            "color": {"color": "#a9b0bb", "highlight": "#9d1d32"},
        }
        for (src, dst), n in counts.items()
    ]
    return {
        "nodes": nodes, "edges": edges,
        "baglantisiz": [{"mevzuat_id": m, "ad": i["ad"]} for m, i in corpus.doc_index.items() if m not in linked],
    }
