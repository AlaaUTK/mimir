"""
Soru seti testi (tests/test_soru_seti.py). LLM ve sunucu gerekmez.

docs/*_soru_seti.json içindeki her sorunun kaynak maddesi yayındaki kütüphanede olmalı ve alıntı maddenin metninde
aynen geçmelidir. Belge yeniden işlenip metin değişirse kontrol edilmesi gereken sorular burada görünür.
"""

from __future__ import annotations

import json
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

gecen, toplam = 0, 0


def check(ad: str, sorunlar: Any) -> None:
    global gecen, toplam
    toplam += 1
    gecen += not sorunlar
    print(f"  [{'HATA' if sorunlar else 'OK'}] {ad}" + (f" ({sorunlar})" if sorunlar else ""))


def duz(metin: str) -> str:
    return " ".join(metin.split())


def olcum_araci() -> None:
    """Ölçüm sınıra takılınca bekler, yarıda kalınca biten denemeleri tekrarlamaz ve koşullar değişince karıştırmaz."""
    import tempfile
    from datetime import datetime, timezone

    import httpx

    from tests import degerlendirme as d

    simdi = datetime(2026, 1, 1, 21, 0, tzinfo=timezone.utc)
    gunluk = httpx.Response(429, headers={"retry-after": "60"}, json={"error": {
        "code": "daily_token_limit_exceeded", "evren": {"resets_at": "2026-01-02T00:00:00Z"}}})
    check("günlük sınırda sıfırlanana kadar beklenir", d.bekleme_suresi(gunluk, simdi) != 3 * 3600 + 60)
    check("kısa sınırda sunucunun verdiği süre beklenir",
          d.bekleme_suresi(httpx.Response(429, headers={"retry-after": "12"}, text="x"), simdi) != 12)

    cevaplar = [httpx.Response(429, headers={"retry-after": "7"}, text="x"), httpx.Response(200, json={"usage": {"total_tokens": 40}})]
    asil, uyku, beklenen = d._asil_gonder, d.time.sleep, []
    d._asil_gonder, d.time.sleep = (lambda *a, **k: cevaplar.pop(0)), beklenen.append
    try:
        with tempfile.TemporaryDirectory() as t:
            yol, kosul, sayi = Path(t) / "a.jsonl", {"kod": "1"}, []

            def dene() -> dict:
                sayi.append(1)
                return {"ms": 8000, "durum": d._bekleyen_gonder(httpx.Client(), None).status_code}

            k = d.Kayit()
            k.ac(yol, kosul, False)
            satir = k.al("duvar", "X1", 0, dene)
            check("429 yanlış cevap sayılmaz, istek yinelenir", satir["durum"] != 200 or beklenen != [7.0])
            check("bekleme cevap süresine katılmaz", satir["ms"] != 1000)
            check("harcanan token yazılır", satir["token"] != 40)
            k2 = d.Kayit()
            k2.ac(yol, kosul, True)
            check("biten deneme ikinci kez çalışmaz", k2.al("duvar", "X1", 0, dene) != satir or len(sayi) != 1)
            try:
                d.Kayit().ac(yol, {"kod": "2"}, True)
                check("koşul değişince devam edilmez", "devam etti")
            except SystemExit:
                check("koşul değişince devam edilmez", "")
    finally:
        d._asil_gonder, d.time.sleep = asil, uyku


def main() -> None:
    print("SORU SETİ TESTİ")
    olcum_araci()
    for yol in sorted((PROJECT_ROOT / "docs").glob("*_soru_seti.json")):
        veri = json.loads(yol.read_text(encoding="utf-8"))
        surumler = sorted((PROJECT_ROOT / "data" / "kutuphaneler" / veri["kutuphane"] / "surumler").glob("*"))
        if not surumler:
            print(f"  ({yol.name}: kütüphane bu bilgisayarda kurulu değil, atlandı)")
            continue
        maddeler = {}
        for p in surumler[-1].rglob("*.json"):
            belge = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(belge, dict) and "maddeler" in belge:
                maddeler.update({m["madde_id"]: duz(m["tam_metin"]) for m in belge["maddeler"]})
        sorular = veri["sorular"]
        check(f"{yol.name}: kodlar tek", [k for k, n in Counter(s["kod"] for s in sorular).items() if n > 1])
        check("beklenen maddeler kütüphanede", [(s["kod"], b) for s in sorular for b in s["beklenen"] if b not in maddeler])
        check("alıntılar maddede aynen geçiyor", [(s["kod"], k["madde"]) for s in sorular for k in s["kaynak"]
                                                  if duz(k["alinti"]) not in maddeler.get(k["madde"], "")])
        check("kaynaksız soru yok", [s["kod"] for s in sorular if s["bolum"] != "yok" and not s["kaynak"]])
        kumeler = defaultdict(set)
        for s in sorular:
            for b in s["beklenen"][:1]:
                kumeler[b].add(s["kume"])
        check("aynı maddenin soruları tek kümede", [b for b, k in kumeler.items() if len(k) > 1])
        check("durum alanı geçerli", [s["kod"] for s in sorular if s["durum"] not in ("onaylandı", "onaylanmadı")])
        print(f"  {yol.name}: {len(sorular)} soru, {sum(s['durum'] == 'onaylandı' for s in sorular)} onaylı")
    print(f"{gecen}/{toplam} kontrol geçti.")
    if gecen != toplam:
        sys.exit(1)


if __name__ == "__main__":
    main()
