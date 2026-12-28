"""
Son kontrol (src/agents/final_check.py).

"Bitir ve indir" adımında, orkestratördeki kural tabanlı kontrollere (karar defteri, "elektronik
ortam / yazılı dilekçe" terimi, süre/sayı ifadeleri) ek olarak üç denetim yapar:

1. Bozuk fıkra/bent atıfları (kural, LLM'siz):
   Değişen maddeden bir fıkra ya da bent çıkarıldıysa veya numarası kaydıysa, o fıkraya/bende
   atıf yapan maddeler bulunur. Örnek: ÇAP m.7'den 3. fıkra çıkarılırsa eski 4. fıkra 3. olur;
   "7. maddesinin 4-b bendi" diyen Geçici Madde 1 artık yanlış yeri gösterir.

2. Atıfı olmayan ama ilgili maddeler (anlamsal arama):
   Atıf grafında değişen maddeye bağlı görünmeyen, ama içerik olarak benzer maddeler vektör
   aramasıyla bulunur. Bunlar LLM'e "gözden geçirilmeli mi?" diye sorulur.

3. Son metinlerin LLM ile denetimi (tek, düşünmesiz çağrı):
   Değişen bütün maddelerin SON metinleri birlikte okunur: üst normlara uygunluk, maddelerin
   birbiriyle tutarlılığı ve 2. adımdaki aday maddeler. LLM hatası son kontrolü durdurmaz;
   rapora "yapılamadı" notu düşülür.
"""

from __future__ import annotations

import difflib
import logging
import re
import time
from typing import Any, Dict, Iterable, List, Literal, Optional, Tuple

from pydantic import BaseModel, Field

from src.library.profil import kisalt, kurumla
from src.agents.llm_client import thinking_for
from src.utils.text_excerpt import relevant_excerpt, tr_lower

logger = logging.getLogger(__name__)

# ----------------------------------------------------------------------
# 1. Madde yapısı ve bozuk atıflar
# ----------------------------------------------------------------------
_FIKRA_RE = re.compile(r"^\s*\((\d{1,2})\)\s*", re.MULTILINE)
_BENT_RE = re.compile(r"^\s*([a-zçğıöşü])\)\s+", re.MULTILINE)

ORDINALS = {
    "birinci": 1, "ikinci": 2, "üçüncü": 3, "dördüncü": 4, "beşinci": 5,
    "altıncı": 6, "yedinci": 7, "sekizinci": 8, "dokuzuncu": 9, "onuncu": 10,
}
_ORD_ALT = "|".join(ORDINALS)
_SUFFIX = r"(?:\s*\.|\s*['’]?\s*(?:inci|nci|ncı|ıncı|üncü|uncu|ncü|ıncı))?"
# "28 inci maddenin", "7. maddesinin", "7 nci maddesi" (ardından fıkra/bent tanımı aranır)
_ARTICLE_REF = r"(?<![\d.,])({n}){suffix}\s*madde(?:si|nin|sinin|de|sinde|ye|sine)?(?![a-zçğıöşü])"
# fıkra tanımları: "4-b bendi", "dördüncü fıkrası", "(4) numaralı fıkrası", "4 üncü fıkrasının (b) bendi"
_SPEC_DASH = re.compile(r"^\W{0,3}(\d{1,2})\s*[-/]\s*([a-zçğıöşü])\)?\s*bend", re.IGNORECASE)
_SPEC_FIKRA = re.compile(
    rf"^\W{{0,3}}(?:\((\d{{1,2}})\)\s*numaralı|(\d{{1,2}}){_SUFFIX}|({_ORD_ALT}))\s*fıkra(?:sının|sına|sında|sı|da)?"
    rf"(?:\s*\(?([a-zçğıöşü])\)?\s*bend)?",
    re.IGNORECASE,
)
_SELF_REF = re.compile(
    rf"bu maddenin\s*(?:\((\d{{1,2}})\)\s*numaralı|(\d{{1,2}}){_SUFFIX}|({_ORD_ALT}))\s*fıkra(?:sının|sına|sında|sı|da)?"
    rf"(?:\s*\(?([a-zçğıöşü])\)?\s*bend)?",
    re.IGNORECASE,
)
_OTHER_LAW = re.compile(r"(kanun|kanunu|kanunun|kanununun|yönetmeliğin|yönetmeliğinin|esasların|yönergenin)\s*$", re.IGNORECASE)


def parse_structure(text: str) -> List[Dict[str, Any]]:
    """Maddeyi fıkralara ve bentlere ayırır: [{no, text, bents: {harf: metin}}]. Fıkra numarası yoksa tek fıkra."""
    text = text or ""
    marks = list(_FIKRA_RE.finditer(text))
    if not marks:
        chunks = [(1, text)]
    else:
        chunks = []
        for i, m in enumerate(marks):
            end = marks[i + 1].start() if i + 1 < len(marks) else len(text)
            chunks.append((int(m.group(1)), text[m.end():end]))
    out = []
    for no, body in chunks:
        bents: Dict[str, str] = {}
        bmarks = list(_BENT_RE.finditer(body))
        for j, b in enumerate(bmarks):
            end = bmarks[j + 1].start() if j + 1 < len(bmarks) else len(body)
            bents[b.group(1).lower()] = body[b.end():end].strip()
        head = body[: bmarks[0].start()] if bmarks else body
        out.append({"no": no, "text": " ".join(head.split()), "bents": bents})
    return out


def _sim(a: str, b: str) -> float:
    return difflib.SequenceMatcher(None, tr_lower(a), tr_lower(b)).ratio()


def structure_changes(original: str, final: str) -> Dict[Tuple[int, Optional[str]], Dict[str, Any]]:
    """
    Eski metindeki her fıkra/bent için yeni metindeki karşılığını bulur.
    Dönüş: {(fıkra, bent|None): {"durum": "KALDIRILDI"|"NUMARA_DEGISTI", "yeni": (fıkra, bent)|None}}
    Değişmeyen ya da yalnızca metni değişen parçalar listede yer almaz.
    """
    old, new = parse_structure(original), parse_structure(final)
    if len(old) <= 1 and len(new) <= 1 and not (old and old[0]["bents"]):
        return {}
    changes: Dict[Tuple[int, Optional[str]], Dict[str, Any]] = {}
    used: set = set()
    new_by_no = {f["no"]: f for f in new}

    def full(f):
        return f["text"] + " " + " ".join(f["bents"].values())

    for f in old:
        # Önce aynı numaralı fıkra yeterince benziyorsa onu eşle; değilse en benzer fıkrayı ara
        same = new_by_no.get(f["no"])
        best, best_score = None, 0.0
        if same is not None and _sim(full(f), full(same)) >= 0.5:
            best, best_score = same, 1.0
        else:
            for g in new:
                if g["no"] in used:
                    continue
                s = _sim(full(f), full(g))
                if s > best_score:
                    best, best_score = g, s
        if best is None or best_score < 0.5:
            changes[(f["no"], None)] = {"durum": "KALDIRILDI", "yeni": None}
            continue
        used.add(best["no"])
        if best["no"] != f["no"]:
            changes[(f["no"], None)] = {"durum": "NUMARA_DEGISTI", "yeni": (best["no"], None)}
        # Bentler
        for letter, btxt in f["bents"].items():
            cand = best["bents"].get(letter)
            if cand is not None and _sim(btxt, cand) >= 0.45:
                if best["no"] != f["no"]:
                    changes[(f["no"], letter)] = {"durum": "NUMARA_DEGISTI", "yeni": (best["no"], letter)}
                continue
            match = max(((l2, _sim(btxt, t2)) for l2, t2 in best["bents"].items()), key=lambda t: t[1], default=(None, 0))
            if match[0] and match[1] >= 0.6:
                changes[(f["no"], letter)] = {"durum": "NUMARA_DEGISTI", "yeni": (best["no"], match[0])}
            else:
                changes[(f["no"], letter)] = {"durum": "KALDIRILDI", "yeni": None}
    return changes


def _parse_spec(after: str) -> Optional[Tuple[int, Optional[str]]]:
    m = _SPEC_DASH.match(after)
    if m:
        return int(m.group(1)), m.group(2).lower()
    m = _SPEC_FIKRA.match(after)
    if m:
        num = m.group(1) or m.group(2)
        no = int(num) if num else ORDINALS.get(tr_lower(m.group(3) or ""), 0)
        if no:
            return no, (m.group(4) or "").lower() or None
    return None


def find_part_references(text: str, madde_no: int, same_document: bool) -> List[Dict[str, Any]]:
    """Metinde "<madde_no>. maddenin X fıkrası / X-y bendi" atıflarını bulur."""
    out = []
    pattern = re.compile(_ARTICLE_REF.format(n=madde_no, suffix=_SUFFIX), re.IGNORECASE)
    for m in pattern.finditer(text or ""):
        before = text[max(0, m.start() - 40): m.start()]
        # Başka bir mevzuatın aynı numaralı maddesi ("Kanunun 7 nci maddesi") sayılmaz
        if same_document and _OTHER_LAW.search(before.strip()) and not re.search(r"\bbu\s+\w+$", before.strip(), re.IGNORECASE):
            continue
        spec = _parse_spec(text[m.end(): m.end() + 80])
        if spec:
            s, e = max(0, m.start() - 30), min(len(text), m.end() + 70)
            out.append({"fikra": spec[0], "bent": spec[1], "alinti": " ".join(text[s:e].split())})
    return out


def _part_label(fikra: int, bent: Optional[str]) -> str:
    return f"{fikra}. fıkranın ({bent}) bendi" if bent else f"{fikra}. fıkra"


def _missing_in_final(ref: Dict[str, Any], final_structure: List[Dict[str, Any]]) -> Optional[str]:
    """Değişmiş bir metindeki atıf yeni numaralamaya göredir: atıf yapılan fıkra/bent son metinde var mı?"""
    f = next((x for x in final_structure if x["no"] == ref["fikra"]), None)
    if f is None or (ref["bent"] and ref["bent"] not in f["bents"]):
        return f"Atıf yapılan {_part_label(ref['fikra'], ref['bent'])} maddenin son metninde yok."
    return None


def _problem(ref: Dict[str, Any], changes: Dict) -> Optional[str]:
    key_f, key_b = (ref["fikra"], None), (ref["fikra"], ref["bent"])
    if ref["bent"] and key_b in changes:
        c = changes[key_b]
    elif key_f in changes:
        c = changes[key_f]
    else:
        return None
    if c["durum"] == "KALDIRILDI":
        return f"{_part_label(ref['fikra'], ref['bent'])} değişiklikle kaldırıldı; atıf dayanaksız kaldı."
    nf, nb = c["yeni"]
    return (
        f"{_part_label(ref['fikra'], ref['bent'])} değişiklikten sonra {_part_label(nf, nb or ref['bent'])} oldu; "
        "atıf yanlış yeri gösteriyor."
    )


def madde_number(madde_no: str) -> Optional[int]:
    m = re.match(r"^\s*madde\s+(\d+)", tr_lower(madde_no or ""))
    return int(m.group(1)) if m else None


def check_broken_references(
    changed: List[Dict[str, Any]],
    doc_loader,
    edges: Iterable[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """
    changed: [{madde_id, mevzuat_id, etiket, madde_no, original_text, final_text}]
    Değişen maddelerin kaldırılan/kayan fıkra ve bentlerine yapılan atıfları döndürür.
    Atıf yapan madde de değiştirildiyse onun SON metni taranır.
    """
    final_by_id = {c["madde_id"]: c["final_text"] for c in changed}
    edges = list(edges)
    findings: List[Dict[str, Any]] = []
    for c in changed:
        changes = structure_changes(c["original_text"], c["final_text"])
        if not changes:
            continue
        num = madde_number(c.get("madde_no", ""))
        final_structure = parse_structure(c["final_text"])
        # (a) maddenin kendi içindeki "bu maddenin X fıkrası" atıfları
        for m in _SELF_REF.finditer(c["final_text"]):
            num_s = m.group(1) or m.group(2)
            ref = {
                "fikra": int(num_s) if num_s else ORDINALS.get(tr_lower(m.group(3) or ""), 0),
                "bent": (m.group(4) or "").lower() or None,
                "alinti": " ".join(m.group(0).split()),
            }
            msg = _missing_in_final(ref, final_structure)
            if msg:
                findings.append({**_base(c, c, doc_loader), "alinti": ref["alinti"], "sorun": msg})
        if num is None:
            continue
        # (b) aynı belgedeki diğer maddeler + atıf grafında bu maddeye bağlı başka belgelerdeki maddeler
        doc = doc_loader.get_full_document(c["mevzuat_id"]) or {}
        candidates: List[Tuple[str, bool]] = [(a["madde_id"], True) for a in doc.get("maddeler", []) if a["madde_id"] != c["madde_id"]]
        same_ids = {cid for cid, _ in candidates}
        for e in edges:
            if e.get("hedef_madde_id") == c["madde_id"] and e.get("kaynak_madde_id") not in same_ids:
                candidates.append((e["kaynak_madde_id"], False))
        for cid, same_doc in candidates:
            art = doc_loader.get_article(cid) or {}
            text = final_by_id.get(cid, art.get("tam_metin", ""))
            for ref in find_part_references(text, num, same_document=same_doc):
                # Atıf yapan madde de değiştirildiyse son metni yeni numaralamaya göre yazılmıştır
                msg = _missing_in_final(ref, final_structure) if cid in final_by_id else _problem(ref, changes)
                if msg:
                    findings.append({**_base(c, {"madde_id": cid, **art}, doc_loader), "alinti": ref["alinti"], "sorun": msg})
    # Aynı atıf bir kez yazılsın
    uniq, seen = [], set()
    for f in findings:
        key = (f["atif_yapan_id"], f["hedef_id"], f["alinti"])
        if key not in seen:
            seen.add(key)
            uniq.append(f)
    return uniq


def _base(target: Dict[str, Any], citing: Dict[str, Any], doc_loader) -> Dict[str, Any]:
    cart = doc_loader.get_article(citing["madde_id"]) or citing
    return {
        "hedef_id": target["madde_id"],
        "hedef_etiket": target["etiket"],
        "atif_yapan_id": citing["madde_id"],
        "atif_yapan_etiket": f"{kisalt(cart.get('mevzuat_adi', ''), doc_loader)} {cart.get('madde_no', '')}".strip(),
    }


# ----------------------------------------------------------------------
# 2. Atıfı olmayan ama ilgili maddeler (anlamsal arama)
# ----------------------------------------------------------------------
RELATED_PER_ARTICLE = 3
RELATED_MIN_SCORE = 0.45


def changed_passage(original: str, final: str) -> str:
    """Arama sorgusu: yeni metinde eklenen/değişen cümleler; yoksa çıkarılan cümleler."""
    def sents(t):
        return [s.strip() for s in re.split(r"(?<=[.;:])\s+|\n", t or "") if len(s.strip()) > 15]
    old, new = sents(original), sents(final)
    added = [s for s in new if s not in old]
    removed = [s for s in old if s not in new]
    return " ".join(added or removed)[:1200] or (final or "")[:1200]


def find_related_candidates(
    changed: List[Dict[str, Any]],
    retriever,
    doc_loader,
    edges: Iterable[Dict[str, Any]],
    exclude_ids: Iterable[str] = (),
) -> List[Dict[str, Any]]:
    changed_ids = {c["madde_id"] for c in changed}
    excluded = set(exclude_ids)  # eş madde önerisi olarak kararı verilmiş / kuyruktaki maddeler
    neighbors: set = set()
    for e in edges:
        if e.get("kaynak_madde_id") in changed_ids:
            neighbors.add(e.get("hedef_madde_id"))
        if e.get("hedef_madde_id") in changed_ids:
            neighbors.add(e.get("kaynak_madde_id"))
    out: List[Dict[str, Any]] = []
    taken: set = set()
    for c in changed:
        query = changed_passage(c["original_text"], c["final_text"])
        try:
            hits = retriever._vector_search(query, top_k=15)  # noqa: SLF001 - yalnızca vektör adımı (rerank'siz, hızlı)
        except Exception as exc:  # gömme servisi yoksa bu denetim atlanır
            logger.warning("Son kontrol anlamsal arama yapılamadı: %s", exc)
            return out
        n = 0
        for h in hits:
            hid = h.get("madde_id")
            art = doc_loader.get_article(hid) or {}
            if (
                not hid or hid in changed_ids or hid in excluded or hid in neighbors or hid in taken
                or art.get("degistirilemez")  # üst normlar ayrıca denetleniyor; değiştirilemezler
                or float(h.get("vektor_skoru") or 0) < RELATED_MIN_SCORE
            ):
                continue
            taken.add(hid)
            out.append({
                "madde_id": hid,
                "etiket": f"{kisalt(art.get('mevzuat_adi', ''), doc_loader)} {art.get('madde_no', '')}".strip(),
                "baslik": art.get("madde_basligi", ""),
                "metin": art.get("tam_metin", ""),
                "skor": round(float(h.get("vektor_skoru") or 0), 3),
                "degisen_id": c["madde_id"],
                "degisen_etiket": c["etiket"],
            })
            n += 1
            if n >= RELATED_PER_ARTICLE:
                break
    return out


RELATED_UPPERS = 4   # maddeye benzerlikle eklenen en fazla üst norm
REVIEW_UPPERS = 6    # değişen madde başına isteme giren en fazla üst norm


def upper_norms_of(madde_id: str, doc_loader, edges: Iterable[Dict[str, Any]], retriever=None) -> List[Dict[str, Any]]:
    """Maddenin değiştirilemez üst normları: önce aynı konuyu düzenleyenler, sonra atıf yaptıkları."""
    ids = [e.get("hedef_madde_id") for e in edges if e.get("kaynak_madde_id") == madde_id]
    benzer = getattr(retriever, "similar_upper_norms", None)
    ids = (list(benzer(madde_id)) if benzer else []) + ids
    out: List[Dict[str, Any]] = []
    for uid in dict.fromkeys(i for i in ids if i):
        art = doc_loader.get_article(uid) or {}
        if not art.get("degistirilemez"):
            continue
        out.append({
            "madde_id": uid,
            "etiket": f"{kisalt(art.get('mevzuat_adi', ''), doc_loader)} {art.get('madde_no', '')}".strip(),
            "metin": art.get("tam_metin", ""),
        })
        if len(out) >= RELATED_UPPERS:
            break
    return out


# ----------------------------------------------------------------------
# 3. Son metinlerin LLM ile denetimi
# ----------------------------------------------------------------------
TEXT_LIMIT = 2200
UPPER_LIMIT = 1600
RELATED_LIMIT = 900


class ArticleVerdict(BaseModel):
    madde_id: str = Field(..., description="Değişen maddenin kimliği (listede verildiği gibi).")
    ust_norm_uyumu: Literal["UYUMLU", "UYARI", "IHLAL"] = Field(
        ..., description="SON metin, verilen üst norm maddelerine uygun mu?"
    )
    gerekce: str = Field(..., description="Tek-iki cümle; uyarı/ihlalde hangi üst norm hükmü, hangi ifade.")


class ConsistencyFinding(BaseModel):
    maddeler: List[str] = Field(..., description="Çelişen/tutarsız maddelerin kimlikleri.")
    aciklama: str = Field(..., description="Somut tutarsızlık: hangi ifadeler birbirini tutmuyor.")
    onceden_var: bool = Field(
        default=False,
        description="Aynı tutarsızlık bu maddelerin ESKİ metinleri arasında da var mıydı? Değişiklik doğurduysa ya da emin değilsen false.",
    )


class RelatedVerdict(BaseModel):
    madde_id: str
    gozden_gecirilmeli: bool = Field(..., description="Bu madde, değişiklikler yüzünden gözden geçirilmeli mi?")
    gerekce: str


class UpperNormCheck(BaseModel):
    madde_id: str = Field(..., description="Maddenin kimliği (listede verildiği gibi).")
    gereken_degisiklik: str = Field(..., description="Bulguyu gidermek için maddede hangi ifade ne yapılmalı? (eski değer → yeni değer)")
    ilgili_hukum: str = Field(default="", description="Bu konuyu düzenleyen üst norm cümlesi, aynen; yoksa boş.")
    yukseltme_yetkisi: str = Field(
        default="", description="Bu maddenin kendi konusu için sınırı değiştirme yetkisi veren üst norm cümlesi, aynen; yoksa boş."
    )
    engel: bool = Field(..., description="Gereken değişiklik üst norma aykırı mı?")
    ust_norm_id: Optional[str] = Field(default=None, description="Engel varsa aykırı düşülen üst normun kimliği.")
    gerekce: str = Field(default="", description="Tek cümle: üst norm hangi sınırı ya da hakkı koyuyor.")


class UpperNormCheckOutput(BaseModel):
    maddeler: List[UpperNormCheck]


class FinalReviewOutput(BaseModel):
    madde_degerlendirmeleri: List[ArticleVerdict]
    tutarlilik_bulgulari: List[ConsistencyFinding] = Field(default_factory=list)
    ilgili_maddeler: List[RelatedVerdict] = Field(default_factory=list)
    genel_degerlendirme: str = Field(..., description="2-3 cümlelik genel sonuç.")


FINAL_REVIEW_PROMPT = """Sen kurum mevzuatında son kontrol yapan bir hukuk uzmanısın.

Bir değişiklik paketi tamamlandı. Sana değişen maddelerin ESKİ ve SON metinleri, her birinin dayandığı
üst norm maddeleri ve atıf grafında bağlı görünmeyen ama içerik olarak ilgili olabilecek maddeler verilecek.

Görevlerin:
1. Her değişen madde için SON metni verilen üst norm maddeleriyle karşılaştır:
   - UYUMLU: üst normun emredici sınırları (süre, sayı, oran, yetkili organ, zorunlu şart) içinde.
   - UYARI: açık bir ihlal yok ama belirsizlik, eksik şart ya da yorum farkı riski var.
   - IHLAL: üst normun açık bir sınırını aşıyor ya da zorunlu bir şartı kaldırıyor.
   UYARI yalnızca değişikliğin getirdiği ya da artırdığı risk içindir; eski metinde de aynen bulunan bir eksiklik için
   UYUMLU de ve eksikliği gerekçede belirt. Açık ihlal, eski metinde de olsa IHLAL'dir.
   Yalnızca verilen üst norm metinlerine dayan; verilmeyen bir sınırı ezberden yazma. Üst norm verilmemişse ve metinde
   açık bir sorun yoksa UYUMLU de ve gerekçede "Bu madde için üst norm bulunamadı" yaz.
2. Değişen maddeleri BİRLİKTE oku: aynı konuda farklı süre, sayı, oran, usul ya da yetkili organ öngörüyorlarsa
   ya da biri diğerinin kaldırdığı bir hükme dayanıyorsa "tutarlilik_bulgulari"na yaz. Sorun yoksa boş liste ver.
   Yalnızca somut çelişkileri yaz; üslup farklarını yazma. Bir maddenin ayrıntı verip diğerinin susması çelişki değildir.
   Her bulguda maddelerin ESKİ metinlerini de karşılaştır: aynı tutarsızlık eski metinler arasında da varsa
   onceden_var=true, değişiklik yüzünden doğduysa onceden_var=false yaz.
3. "İlgili olabilecek maddeler" listesindeki her madde için: değişiklik sonrası bu maddenin metni yanlış, eksik
   ya da çelişkili kalıyor mu? Kalıyorsa gozden_gecirilmeli=true. Konu yalnızca benzerse false.
4. genel_degerlendirme: paketin son hâli hakkında 2-3 cümle.

Kimlikleri (madde_id) listede verildiği gibi yaz. Gerekçeler kısa ve somut olsun.
"""


UPPER_CHECK_PROMPT = """Sen normlar hiyerarşisi denetçisisin.

Son kontrolde bazı maddeler için "değişikliklerle tutarlı değil" bulgusu çıktı. Her madde için şunu denetle: bulguyu
gidermek üzere bu maddede yapılacak değişiklik, maddenin üst normlarına aykırı olur mu?

Sırayla ilerle:
1. gereken_degisiklik: Maddeyi değişen maddelerle aynı hâle getirecek somut değişikliği yaz.
2. ilgili_hukum: Verilen üst normlarda tam bu konuyu (aynı kişiler, aynı işlem, aynı aşama) düzenleyen cümleyi aynen al.
3. yukseltme_yetkisi: Üst norm bu konuda kuruma sınırı değiştirme ya da ek koşul koyma yetkisi veriyorsa o cümleyi aynen al.
   Yetki yalnızca adını andığı konu için geçerlidir; bir işlem için verilen yetki başka işleme taşınmaz.
4. engel kararı:
   - Üst norm kişilere bir hak ya da istisna tanıyorsa (örn. "ilk sezon için … kadar ertelenebilir") ve değişiklik bunu
     daraltıyor ya da kaldırıyorsa engel=true.
   - Değişiklik üst normun kesin sınırının dışına çıkıyor ya da asgari şartını gevşetiyorsa engel=true.
   - Yükseltme yetkisi bu konuyu kapsıyorsa engel=false.
   - İlgili hüküm yoksa engel=false.

Yalnızca verilen metinlere dayan.
"""


def build_review_prompt(
    changed: List[Dict[str, Any]],
    uppers: Dict[str, List[Dict[str, Any]]],
    related: List[Dict[str, Any]],
    rule_notes: List[str],
) -> str:
    parts = ["DEĞİŞEN MADDELER:"]
    for c in changed:
        parts.append(
            f"\n### madde_id: {c['madde_id']} — {c['etiket']} ({c.get('karar', 'ONAYLANDI')})\n"
            f"ESKİ METİN:\n{relevant_excerpt(c['original_text'], c['final_text'], TEXT_LIMIT)}\n"
            f"SON METİN:\n{relevant_excerpt(c['final_text'], c['original_text'], TEXT_LIMIT)}"
        )
        ups = uppers.get(c["madde_id"]) or []
        if ups:
            parts.append("ÜST NORMLARI:")
            for u in ups[:REVIEW_UPPERS]:
                parts.append(
                    f"- {u['etiket']}: {relevant_excerpt(u['metin'], c['final_text'], UPPER_LIMIT)}"
                )
        else:
            parts.append("ÜST NORMLARI: (bulunamadı)")
    if related:
        parts.append("\nİLGİLİ OLABİLECEK MADDELER (atıf grafında bağlı değil, içerik benzer):")
        for r in related:
            parts.append(
                f"\n### madde_id: {r['madde_id']} — {r['etiket']} ({r['baslik']}); benzediği değişen madde: {r['degisen_etiket']}\n"
                f"{relevant_excerpt(r['metin'], r.get('sorgu', ''), RELATED_LIMIT)}"
            )
    if rule_notes:
        parts.append("\nKURAL TABANLI DENETİMİN BULDUKLARI (bilgi için):\n" + "\n".join(f"- {n}" for n in rule_notes))
    return "\n".join(parts)


class FinalReviewAgent:
    def __init__(self, llm_client, corpus: Any = None) -> None:
        self.llm_client = llm_client
        self.corpus = corpus

    def review(
        self,
        changed: List[Dict[str, Any]],
        uppers: Dict[str, List[Dict[str, Any]]],
        related: List[Dict[str, Any]],
        rule_notes: List[str],
    ) -> FinalReviewOutput:
        return self.llm_client.generate_structured_output(
            kurumla(FINAL_REVIEW_PROMPT, self.corpus),
            build_review_prompt(changed, uppers, related, rule_notes),
            FinalReviewOutput,
            temperature=0.0,
            thinking=thinking_for("son_kontrol"),
        )


def check_upper_blocks(
    findings: List[Dict[str, Any]], changed: List[Dict[str, Any]], llm_client, corpus: Any
) -> Dict[str, Dict[str, str]]:
    """
    İşaretlenen maddelerden hangilerinin farkı üst normdan geliyor? {madde_id: {madde_id, etiket, gerekce}}.
    findings: {madde_id, etiket, metin, gerekce, ust_normlar}. Model listede olmayan bir üst norm gösterirse engel sayılmaz.
    """
    findings = [f for f in findings if f.get("ust_normlar")]
    if not findings:
        return {}
    parts = ["DEĞİŞEN MADDELER (son metin):"]
    for c in changed:
        parts.append(f"\n### {c['etiket']}\n{relevant_excerpt(c['final_text'], changed_passage(c['original_text'], c['final_text']), RELATED_LIMIT)}")
    parts.append("\nDENETLENECEK MADDELER:")
    for f in findings:
        parts.append(f"\n### madde_id: {f['madde_id']} — {f['etiket']}\nBULGU: {f['gerekce']}\nMETİN:\n{f['metin'][:TEXT_LIMIT]}\nÜST NORMLARI:")
        parts += [
            f"- {u['madde_id']} ({u['etiket']}):\n{relevant_excerpt(u['metin'], f['gerekce'] + ' ' + f['metin'][:600], TEXT_LIMIT)}"
            for u in f["ust_normlar"]
        ]
    out = llm_client.generate_structured_output(
        kurumla(UPPER_CHECK_PROMPT, corpus), "\n".join(parts), UpperNormCheckOutput,
        temperature=0.0, thinking=thinking_for("son_kontrol"),
    )
    by_id = {f["madde_id"]: f for f in findings}
    engeller: Dict[str, Dict[str, str]] = {}
    for v in out.maddeler:
        f = by_id.get(v.madde_id.strip())
        u = next((u for u in f["ust_normlar"] if u["madde_id"] == (v.ust_norm_id or "").strip()), None) if f else None
        if v.engel and u is not None:
            engeller[f["madde_id"]] = {"madde_id": u["madde_id"], "etiket": u["etiket"], "gerekce": v.gerekce}
    return engeller


def run_final_review(
    changed: List[Dict[str, Any]],
    uppers: Dict[str, List[Dict[str, Any]]],
    doc_loader,
    edges: Iterable[Dict[str, Any]],
    retriever=None,
    llm_client=None,
    exclude_ids: Iterable[str] = (),
) -> Dict[str, Any]:
    """
    Üç denetimi sırayla çalıştırır. Dönüş (rapora `final_review` olarak yazılır):
      bozuk_atiflar, ilgili_maddeler (yalnızca LLM'in gözden geçirilmeli dediği ya da LLM yoksa adaylar),
      madde_degerlendirmeleri, tutarlilik_bulgulari, genel_degerlendirme, llm_durumu, sure_sn, sorun_sayisi
    Değişiklikten önce de var olan tutarsızlıklar (`onceden_var`) bilgi olarak yazılır, sorun sayılmaz.
    """
    t0 = time.perf_counter()
    edges = list(edges)
    # Atıf grafında üst norm bağı olmayan (ya da eksik olan) maddeye aynı konudaki üst normlar eklenir
    uppers = {k: list(v) for k, v in uppers.items()}
    for c in changed:
        mevcut = uppers.setdefault(c["madde_id"], [])
        etiketler = {u["etiket"] for u in mevcut}
        mevcut += [u for u in upper_norms_of(c["madde_id"], doc_loader, edges, retriever) if u["etiket"] not in etiketler]
    broken = check_broken_references(changed, doc_loader, edges)
    related = (
        find_related_candidates(changed, retriever, doc_loader, edges, exclude_ids=exclude_ids)
        if retriever is not None else []
    )
    for r in related:
        src = next((c for c in changed if c["madde_id"] == r["degisen_id"]), None)
        r["sorgu"] = changed_passage(src["original_text"], src["final_text"]) if src else ""
        r["ust_normlar"] = upper_norms_of(r["madde_id"], doc_loader, edges, retriever)

    result: Dict[str, Any] = {
        "bozuk_atiflar": broken,
        "ilgili_maddeler": [],
        "madde_degerlendirmeleri": [],
        "tutarlilik_bulgulari": [],
        "genel_degerlendirme": "",
        "llm_durumu": "YAPILMADI",
        "aday_sayisi": len(related),
    }
    labels = {c["madde_id"]: c["etiket"] for c in changed} | {r["madde_id"]: r["etiket"] for r in related}

    def human(text: str) -> str:
        """Model gerekçede iç kimlik ("madde:…_m35") yazarsa okunur ada çevrilir."""
        def sub(m):
            mid = m.group(0)
            if mid in labels:
                return labels[mid]
            art = doc_loader.get_article(mid) or {}
            return f"{kisalt(art.get('mevzuat_adi', ''), doc_loader)} {art.get('madde_no', '')}".strip() or mid
        return re.sub(r"madde:[a-z0-9_]+", sub, (text or "").strip())
    if llm_client is not None and changed:
        try:
            out = FinalReviewAgent(llm_client, doc_loader).review(
                changed, uppers, related, [f"{b['atif_yapan_etiket']}: {b['sorun']}" for b in broken]
            )
            by_id = {v.madde_id.strip(): v for v in out.madde_degerlendirmeleri}
            result["madde_degerlendirmeleri"] = [
                {
                    "madde_id": c["madde_id"],
                    "etiket": c["etiket"],
                    "kod": by_id[c["madde_id"]].ust_norm_uyumu if c["madde_id"] in by_id else "UYARI",
                    "gerekce": human(by_id[c["madde_id"]].gerekce) if c["madde_id"] in by_id
                    else "Son kontrolde bu madde için değerlendirme alınamadı; elle incelenmeli.",
                }
                for c in changed
            ]
            changed_ids = {c["madde_id"] for c in changed}
            by_label = {c["etiket"]: c["madde_id"] for c in changed}

            def finding_ids(names: List[str]) -> List[str]:
                """Bulgudaki maddelerin kimlikleri (yalnızca değişen maddeler; arayüz "düzenle" düğmesi için)."""
                ids: List[str] = []
                for m in names:
                    m = m.strip()
                    mid = m if m in changed_ids else by_label.get(m) or by_label.get(human(m))
                    if mid and mid not in ids:
                        ids.append(mid)
                return ids

            result["tutarlilik_bulgulari"] = [
                {
                    "maddeler": [labels.get(m.strip(), human(m)) for m in f.maddeler],
                    "madde_idleri": finding_ids(f.maddeler),
                    "aciklama": human(f.aciklama),
                    "onceden_var": f.onceden_var,
                }
                for f in out.tutarlilik_bulgulari if f.aciklama.strip()
            ]
            rel_by_id = {r["madde_id"]: r for r in related}

            result["ilgili_maddeler"] = [
                {**{k: rel_by_id[v.madde_id.strip()][k] for k in ("madde_id", "etiket", "baslik", "degisen_etiket", "skor")},
                 "gerekce": human(v.gerekce)}
                for v in out.ilgili_maddeler if v.gozden_gecirilmeli and v.madde_id.strip() in rel_by_id
            ]
            result["genel_degerlendirme"] = human(out.genel_degerlendirme)
            try:
                engeller = check_upper_blocks(
                    [{**rel_by_id[m["madde_id"]], "gerekce": m["gerekce"]} for m in result["ilgili_maddeler"]],
                    changed, llm_client, doc_loader,
                )
                for m in result["ilgili_maddeler"]:
                    if m["madde_id"] in engeller:
                        m["ust_norm_engeli"] = {**engeller[m["madde_id"]], "gerekce": human(engeller[m["madde_id"]]["gerekce"])}
            except Exception as exc:  # bu denetim yapılamazsa bulgu yine gösterilir
                logger.warning("Son kontrolde üst norm engeli denetlenemedi: %s", exc)
            result["llm_durumu"] = "TAMAM"
        except Exception as exc:  # LLM hatası son kontrolü durdurmaz
            logger.warning("Son kontrol LLM denetimi yapılamadı: %s", exc)
            result["llm_durumu"] = "HATA"
            result["ilgili_maddeler"] = [
                {**{k: r[k] for k in ("madde_id", "etiket", "baslik", "degisen_etiket", "skor")},
                 "gerekce": "İçerik olarak benziyor; LLM denetimi yapılamadığı için elle bakılması önerilir."}
                for r in related
            ]
    result["sorun_sayisi"] = (
        len(broken)
        + sum(1 for f in result["tutarlilik_bulgulari"] if not f["onceden_var"])
        + len(result["ilgili_maddeler"])
        + sum(1 for v in result["madde_degerlendirmeleri"] if v["kod"] != "UYUMLU")
    )
    result["sure_sn"] = round(time.perf_counter() - t0, 1)
    return result
