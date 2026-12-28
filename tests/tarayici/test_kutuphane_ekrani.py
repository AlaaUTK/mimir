"""
Tarayıcı testi: kütüphane kartları, atıf grafı, yeni kütüphane oluşturma, belge yükleme, seviye / kilit ayarı
ve kütüphane değiştirme. LLM ve gömme servisi gerekmez (kaydetme isteği tarayıcıda karşılanır).
Oluşturulan kütüphane testin sonunda silinir.
"""
from __future__ import annotations

import json
from pathlib import Path
import shutil

from tests.tarayici.ortak import BASE, CIKTI, Sonuclar, giris_yap, tarayici, wait

KUTUPHANELER = Path(__file__).resolve().parents[2] / "data" / "kutuphaneler"
METIN = """DENEME ÜNİVERSİTESİ BURS YÖNERGESİ
Amaç
MADDE 1 – (1) Bu Yönerge burs verilmesine ilişkin esasları düzenler.
Kapsam
MADDE 2 – (1) Bu Yönerge bütün öğrencileri kapsar.
"""


def main() -> None:
    s = Sonuclar()
    kid = None
    with tarayici(s) as (_, page):
        giris_yap(page)
        page.goto(BASE + "/#/library")
        page.reload()
        s.check("iki kütüphane kartı var", wait(page, "document.querySelectorAll('.lib-card').length >= 2", 20000))
        s.check("üst çubukta kütüphane seçici dolu", wait(page, "document.querySelectorAll('#libPicker option').length >= 2", 10000))
        for k in ("ostim", "odtu"):
            page.click(f'[data-act="libView"][data-arg="{k}"]')
            page.click('[data-act="libTab"][data-arg="graf"]')
            ok = wait(page, "!!document.querySelector('#libGraphBox canvas') && /belge, \\d+ bağlantı/.test(document.querySelector('#libGraphHead').innerText)", 30000)
            page.wait_for_timeout(1500)
            page.screenshot(path=str(CIKTI / f"graf_{k}.png"))
            s.check(f"{k}: belgeler arası atıf grafı çizildi", ok, page.evaluate("document.querySelector('#libGraphBox')?.innerText.slice(0,120)"))
        page.evaluate("(()=>{lib.graphDoc='mevzuat:kanun_2547'; render();})()")
        ok = wait(page, "/2547/.test(document.querySelector('#libGraphHead')?.innerText||'') && !!document.querySelector('#libGraphBox canvas')", 20000)
        s.check("belgeye tıklanınca maddelerinin grafı açılıyor", ok)
        s.check("belge grafında bağ türü süzgeçleri var", page.evaluate("document.querySelectorAll('#libGraphFilters .edge-filter').length") >= 2)
        page.evaluate("libGraphClick('madde:kanun_2547_m44')")
        ok = wait(page, "!!lib.graphData?.madde && lib.graphData.madde.madde_id === 'madde:kanun_2547_m44' && !!document.querySelector('.article-links li')", 20000)
        page.wait_for_timeout(1500)
        page.screenshot(path=str(CIKTI / "graf_madde.png"), full_page=True)
        s.check("maddeye tıklanınca bağları ve bağlantı listesi açılıyor", ok)
        once = page.evaluate("visNetwork.body.data.edges.length")
        page.click('#libGraphFilters [data-arg="atif"]')
        s.check("süzgeç bağ türünü gizliyor", page.evaluate("visNetwork.body.data.edges.length") < once)
        page.click('#libGraphFilters [data-arg="atif"]')
        ilk = page.evaluate("document.querySelector('.article-links [data-act=\"graphArticle\"]').dataset.arg")
        page.click('.article-links [data-act="graphArticle"]')
        s.check("listedeki maddeye geçiliyor", wait(page, f"lib.graphData?.madde?.madde_id === '{ilk}'", 15000))
        page.click('[data-act="libGraphRead"]')
        s.check("maddenin metni açılıyor", wait(page, "(document.querySelector('#modalRoot .source-text')?.innerText||'').length > 20", 15000))
        page.click('#modalRoot [data-act="confirmClose"]')
        # Boş veritabanında açılan ilk hesap yönetici olur; sekme yetkiye göre görünür
        s.check("ortak kütüphanede Düzenle sekmesi yalnızca yöneticide",
                bool(page.query_selector('[data-act="libTab"][data-arg="duzenle"]')) == page.evaluate("isAdmin()"))

        page.click('[data-act="libTab"][data-arg="belgeler"]')
        s.check("belgeler sekmesinde kütüphane tanıtımı görünüyor", wait(page, "(document.querySelector('.lib-intro p')?.innerText||'').length > 50", 15000))
        page.screenshot(path=str(CIKTI / "kutuphane_tanitim.png"))

        page.click('[data-act="libNew"]')
        page.fill("#libNewName", "Tarayıcı testi kütüphanesi")
        page.click('[data-act="libCreate"]')
        s.check("yeni kütüphane düzenleme ekranıyla açılıyor", wait(page, "!!document.querySelector('#libDrop')", 10000))
        kid = page.evaluate("lib.detail?.id")
        page.set_input_files("#libFiles", {"name": "Burs Yönergesi.txt", "mimeType": "text/plain", "buffer": METIN.encode()})
        s.check("yüklenen belge listede", wait(page, "document.querySelectorAll('.lib-doc').length === 1", 15000))
        s.check("tür ve seviye önerildi", page.evaluate("lib.detail.belgeler[0].norm_turu + lib.detail.belgeler[0].norm_seviyesi") == "Yönerge5",
                page.evaluate("JSON.stringify(lib.detail.belgeler[0])"))
        page.select_option('[data-field="norm_seviyesi"]', "3")
        s.check("üst kurum seviyesi seçilince kilit öneriliyor", page.is_checked('[data-field="degistirilemez"]'))
        page.uncheck('[data-field="degistirilemez"]')
        page.click('[data-act="libDocMore"]')
        s.check("belge ayrıntısı açılıyor", wait(page, "!!document.querySelector('.lib-doc-more [data-field=kapsam]')", 5000))
        page.screenshot(path=str(CIKTI / "kutuphane_duzenle.png"))

        page.fill('[data-lib="tanitim"]', "Bu mevzuat bir vakıf enstitüsüne aittir.")
        gonderilen = {}

        def kaydet(route):
            if route.request.method != "PUT":
                return route.continue_()
            gonderilen.update(json.loads(route.request.post_data))
            return route.fulfill(status=200, content_type="application/json", body=page.evaluate("JSON.stringify(lib.detail)"))

        page.route(f"**/api/kutuphaneler/{kid}", kaydet)
        page.evaluate("ACTIONS.libSave()")
        page.wait_for_timeout(800)
        b = (gonderilen.get("belgeler") or [{}])[0]
        s.check("kaydederken seviye ve kilit gönderiliyor", b.get("norm_seviyesi") == 3 and b.get("degistirilemez") is False, str(b))
        s.check("tanıtım yazısı gönderiliyor", gonderilen.get("tanitim") == "Bu mevzuat bir vakıf enstitüsüne aittir.", str(gonderilen.get("tanitim")))
        page.unroute(f"**/api/kutuphaneler/{kid}")

        secili = page.evaluate("S.kutuphane.id")
        diger = "ostim" if secili == "odtu" else "odtu"
        page.select_option("#libPicker", diger)
        s.check("kütüphane değişince belgeler yenileniyor", wait(page, f"S.kutuphane.id==='{diger}' && CORPUS.kutuphane.id==='{diger}'", 30000))
        page.select_option("#libPicker", secili)
        wait(page, f"S.kutuphane.id==='{secili}' && CORPUS.kutuphane.id==='{secili}'", 30000)

        if kid:
            r = page.request.delete(f"{BASE}/api/kutuphaneler/{kid}")
            s.check("kütüphane siliniyor", r.status == 200, str(r.status))
        # Son kontrol: farkı üst normdan gelen maddede "Düzenle" yerine açıklama ve "Kalsın" gösterilir
        page.evaluate("""() => { ui.frItems = []; const m = { baslik: 'Koşullar', degisen_etiket: 'Yandal Yönergesi Madde 14', gerekce: 'Sınırlar farklı.' };
          const d = document.createElement('div'); d.id = 'frDeneme'; d.style.cssText = 'position:fixed;inset:20px;z-index:99;overflow:auto;background:#fff';
          d.innerHTML = finalReviewHTML({ llm_durumu: 'TAMAM', ilgili_maddeler: [
            { ...m, madde_id: 'madde:a_m1', etiket: 'A Yönergesi Madde 1', ust_norm_engeli: { madde_id: 'madde:u_m17', etiket: 'Üst Yönetmelik Madde 17', gerekce: 'Bir defaya mahsus 65 hakkı tanır.' } },
            { ...m, madde_id: 'madde:b_m1', etiket: 'B Yönergesi Madde 1' }] }); document.body.append(d); }""")
        page.screenshot(path=str(CIKTI / "son_kontrol_engel.png"))
        dugme = page.evaluate("[...document.querySelectorAll('#frDeneme .fr-item')].map(x => x.innerText)")
        s.check("üst normdan gelen farkta düzenle düğmesi yok, neden ve Kalsın var",
                "Maddeyi düzenle" not in dugme[0] and "Üst Yönetmelik Madde 17" in dugme[0] and "Kalsın" in dugme[0], dugme[0])
        s.check("diğer maddede düzenle düğmesi duruyor", "Maddeyi düzenle" in dugme[1], dugme[1])
        # Birden fazla maddeli bulgu: her satırda düzenle + göz, düzenle düğmeleri yalnızca o bulguda eşit genişlikte
        page.evaluate("""() => { ui.frItems = [];
          const c = (a, b) => ({ madde_idleri: ['madde:x_m1', 'madde:y_m2'], maddeler: [a, b], aciklama: 'İki maddedeki süre farklı.' });
          document.querySelector('#frDeneme').innerHTML = finalReviewHTML({ llm_durumu: 'TAMAM', tutarlilik_bulgulari: [
            c('A Yönergesi Madde 1', 'Uzun Adlı Uygulama Yönergesi Madde 2'), c('A Madde 1', 'B Madde 2')] }); }""")
        page.hover("#frDeneme .fr-open")
        page.wait_for_timeout(300)
        page.screenshot(path=str(CIKTI / "son_kontrol_dugmeler.png"))
        izgara = page.evaluate("""() => [...document.querySelectorAll('#frDeneme .fr-grid')].map((g) => {
          const k = (q) => [...g.querySelectorAll(q)].map((x) => { const r = x.getBoundingClientRect(); return { x: Math.round(r.x), y: Math.round(r.y + r.height / 2), w: Math.round(r.width) }; });
          return { ana: k('.fr-main'), goz: k('.fr-open'), not: k('.fr-note') }; })""")
        s.check("düzenle düğmeleri alt alta, eşit genişlikte ve yanlarında göz var", len(izgara) == 2 and all(
            len(g["ana"]) == len(g["goz"]) == 2 and g["ana"][0]["w"] == g["ana"][1]["w"] and g["ana"][0]["x"] == g["ana"][1]["x"]
            and g["ana"][0]["y"] < g["ana"][1]["y"] and all(abs(a["y"] - z["y"]) <= 1 and z["x"] < a["x"] for a, z in zip(g["ana"], g["goz"]))
            for g in izgara), str(izgara))
        s.check("pakete ekle ilk satırda ve en solda", all(
            len(g["not"]) == 1 and g["not"][0]["x"] < g["goz"][0]["x"] and abs(g["not"][0]["y"] - g["ana"][0]["y"]) <= 1 for g in izgara))
        s.check("genişlik başka bulguyu etkilemiyor", izgara[0]["ana"][0]["w"] > izgara[1]["ana"][0]["w"])
        dar = page.evaluate("""() => { const d = document.querySelector('#frDeneme'), once = d.innerHTML, eski = ui.frItems;
          d.innerHTML = checkReportHTML({ cross_check_warnings: [{ alt_mevzuat_adi: 'A Yönergesi', alt_madde_no: 'Madde 1', alt_madde_id: 'madde:a_m1',
            uyari_tipi: 'ONAYLANMAYAN_ALT_MADDE', otomatik: true, gerekce: 'Uzun gerekçe cümlesi. '.repeat(30) }] });
          const h = d.querySelector('.banner .fr-main').getBoundingClientRect().height; d.innerHTML = once; ui.frItems = eski; return h; }""")
        s.check("uzun uyarının yanında düzenle yazısı tek satırda", 0 < dar < 40, str(dar))
        isaret = page.evaluate("""() => { const d = document.querySelector('#frDeneme'), once = d.innerHTML, eski = ui.frItems; window.__geri = [once, eski, S];
          S = { ...S, full_check_stale: true, package_decisions: { 'madde:y_m2': { son_kontrol: true } } };
          d.innerHTML = finalReviewHTML({ llm_durumu: 'TAMAM', tutarlilik_bulgulari: [
            { madde_idleri: ['madde:x_m1', 'madde:y_m2'], maddeler: ['A Yönergesi Madde 1', 'B Yönergesi Madde 32'], aciklama: 'Süre farklı.' }] });
          return { baslik: d.querySelector('.fr-body strong').innerText, dugmede: d.querySelectorAll('.fr-grid .fr-done').length }; }""")
        page.screenshot(path=str(CIKTI / "son_kontrol_duzenlendi.png"))
        page.evaluate("() => { [document.querySelector('#frDeneme').innerHTML, ui.frItems, S] = window.__geri; delete window.__geri; }")
        s.check("düzenlendi işareti yalnızca düzenlenen maddenin adının sağında",
                " ".join(isaret["baslik"].split()) == "A Yönergesi Madde 1 ↔ B Yönergesi Madde 32 ✓ Düzenlendi"
                and isaret["dugmede"] == 0, isaret["baslik"])
        s.check("göz kendi satırındaki maddeyi açıyor", page.evaluate("""() => { const eski = render; try { render = () => {};
          ACTIONS.frOpen(document.querySelectorAll('#frDeneme .fr-open')[1].dataset.arg);
          return ui.reviewPreview.madde_id === 'madde:y_m2' && ui.reviewPreview.etiket === 'Uzun Adlı Uygulama Yönergesi Madde 2';
          } finally { render = eski; ui.reviewPreview = null; ui.scrollTarget = null; } }"""))
        page.evaluate("document.querySelector('#frDeneme').remove()")
        s.check("sayfa hatası (JS) yok", not s.js_hatalari, " | ".join(s.js_hatalari[:3]))
    if kid:
        for p in (KUTUPHANELER / "_silinenler").glob(f"{kid}_*"):
            shutil.rmtree(p, ignore_errors=True)
    s.bitir()


if __name__ == "__main__":
    main()
