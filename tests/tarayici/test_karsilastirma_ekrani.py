"""
Tarayıcı testi: karşılaştırma ekranı. Canlı LLM gerekir (elle düzenlemenin denetimi).

- Panellerin kendi tekerlek kaydırması kapalı; ortadaki çubuk iki paneli birlikte kaydırır
  (tekerlek, sürükleme, ize tıklama, Home/End).
- Elle düzenleme kaydedilince sonuç kutusu ekranda; geri alınca önerilen metin vurgulanır.
- Proje yeniden açılınca karşılaştırmaya inilir ve imleç komut kutusunda olur.
- Dar ekranda çubuk gizlenir, paneller kendi kaydırmasıyla çalışır.
"""

from __future__ import annotations

from tests.tarayici.ortak import BASE, CIKTI, ORNEK_MADDE, Sonuclar, api, giris_yap, tarayici, wait

LLM_GEREKIR = True


def main() -> None:
    s = Sonuclar()
    with tarayici(s) as (_, page):
        J = page.evaluate
        giris_yap(page)
        api(page, "/api/projects/new", timeout=240000)
        pid = api(page, "/api/open_article", {"madde_id": ORNEK_MADDE}, timeout=240000).get("current_project_id")
        page.goto(BASE + "/#/editor")
        page.reload()
        s.check("orta çubuk görünüyor", wait(page, "!!document.getElementById('vrail') && !!document.getElementById('vs-left')", 20000))
        page.wait_for_timeout(1500)  # belgenin tamamı yüklensin
        page.screenshot(path=str(CIKTI / "karsilastirma_1.png"))
        ov = J("getComputedStyle(document.getElementById('vs-left')).overflowY")
        s.check("panel tekerleği kapalı (overflow hidden)", ov == "hidden", ov)

        # 1) Fare sol panelin üzerinde: tekerlek sayfayı kaydırmalı, paneli değil
        J("window.scrollTo(0,0)")
        box = page.locator("#vs-left").bounding_box()
        page.mouse.move(box["x"] + box["width"] / 2, box["y"] + 100)
        l0 = J("document.getElementById('vs-left').scrollTop")
        page.mouse.wheel(0, 400)
        page.wait_for_timeout(500)
        l1 = J("document.getElementById('vs-left').scrollTop")
        w1 = J("window.scrollY")
        s.check("paneldeyken tekerlek sayfayı kaydırıyor", w1 > 0 and l1 == l0, f"window={w1} panel {l0}->{l1}")

        # 2) Fare orta çubukta: tekerlek karşılaştırmayı kaydırmalı, sayfayı değil
        rb = page.locator("#vrail .vrail-track").bounding_box()
        page.mouse.move(rb["x"] + rb["width"] / 2, rb["y"] + rb["height"] / 2)
        r0 = J("document.getElementById('vs-right').scrollTop")
        w0 = J("window.scrollY")
        page.mouse.wheel(0, 300)
        page.wait_for_timeout(500)
        l2 = J("document.getElementById('vs-left').scrollTop")
        r2 = J("document.getElementById('vs-right').scrollTop")
        w2 = J("window.scrollY")
        s.check("çubukta tekerlek iki paneli birlikte kaydırıyor", l2 != l1 and r2 != r0 and w2 == w0,
                f"sol {l1}->{l2} sağ {r0}->{r2} sayfa {w0}->{w2}")

        # 3) Tutamacı sürükle
        tb = page.locator("#vrail .vrail-thumb").bounding_box()
        page.mouse.move(tb["x"] + tb["width"] / 2, tb["y"] + 10)
        page.mouse.down()
        page.mouse.move(tb["x"] + tb["width"] / 2, tb["y"] + 160, steps=8)
        page.wait_for_timeout(200)
        mid = J("!!document.querySelector('#vrail.dragging')")
        page.mouse.up()
        page.wait_for_timeout(300)
        l3 = J("document.getElementById('vs-left').scrollTop")
        s.check("tutamaç çekince kayıyor", l3 > l2 + 50 and mid, f"sol {l2}->{l3}")
        tb2 = page.locator("#vrail .vrail-thumb").bounding_box()
        s.check("tutamaç konumu kaydırmayı izliyor", tb2["y"] > tb["y"] + 100, f"{tb['y']:.0f}->{tb2['y']:.0f}")

        # 4) Boş ize tıklama
        rb = page.locator("#vrail .vrail-track").bounding_box()
        page.mouse.click(rb["x"] + rb["width"] / 2, rb["y"] + rb["height"] - 15)
        page.wait_for_timeout(300)
        l4 = J("document.getElementById('vs-left').scrollTop")
        s.check("ize tıklayınca oraya atlıyor", l4 > l3 + 3000, f"{l3}->{l4}")

        # 5) Klavye
        J("document.getElementById('vrail').focus()")
        page.keyboard.press("End")
        page.wait_for_timeout(200)
        l5 = J("document.getElementById('vs-left').scrollTop")
        mx = J("(()=>{const s=document.getElementById('vs-left');return s.scrollHeight-s.clientHeight})()")
        s.check("End tuşu sona götürüyor", abs(l5 - mx) <= 1, f"{l5}/{mx}")
        page.keyboard.press("Home")
        page.wait_for_timeout(200)
        s.check("Home tuşu başa götürüyor", J("document.getElementById('vs-left').scrollTop") == 0)
        page.screenshot(path=str(CIKTI / "karsilastirma_2.png"))

        # 6) Elle düzenle -> kaydet: sayfanın altındayken sonuç kutusu görünür olmalı
        page.click('button[data-act="toggleManual"]')
        page.wait_for_timeout(300)
        s.check("elle düzenlemede imleç metin kutusunda", J("document.activeElement && document.activeElement.id") == "manualText")
        J("document.getElementById('manualText').value += ' Başvurular elektronik ortamda alınır.'")
        J("window.scrollTo(0, document.body.scrollHeight)")
        page.click('button[data-act="saveManual"]')
        ok = wait(page, "!document.querySelector('#manualText') && !!document.getElementById('turnBanner')", 180000)
        page.wait_for_timeout(1200)
        top = J("document.getElementById('turnBanner')?.getBoundingClientRect().top")
        s.check("kaydettikten sonra sonuç kutusu ekranda", ok and top is not None and 60 <= top <= 500, f"banner top={top}")
        page.screenshot(path=str(CIKTI / "karsilastirma_3.png"))

        # 7) Sayfa altındayken "Önceki hâline dön": sağ kart vurgulanır
        J("window.scrollTo(0,0)")
        if J("!!document.querySelector('button[data-act=\"undo\"]')"):
            page.click('button[data-act="undo"]')
            s.check("geri alınca önerilen metin vurgulanıyor", wait(page, "!!document.querySelector('#focus-right.reveal-flash')", 10000))

        # 8) Projeyi yeniden aç: karşılaştırmaya gelir, imleç komut kutusunda
        page.goto(BASE + "/#/projects")
        page.wait_for_timeout(800)
        api(page, "/api/projects/new")
        if pid:
            page.reload()
            page.wait_for_timeout(800)
            page.click(f'[data-act="openProject"][data-arg="{pid}"]')
            ok = wait(page, "location.hash==='#/editor' && !!document.getElementById('wsHead')", 15000)
            page.wait_for_timeout(1200)
            ws = J("document.getElementById('wsHead').getBoundingClientRect().top")
            foc = J("document.activeElement && document.activeElement.id")
            s.check("proje açılınca karşılaştırmaya iniyor + imleç komut kutusunda", ok and 60 <= ws <= 110 and foc == "cmdInput",
                    f"wsHead top={ws} focus={foc}")
            page.screenshot(path=str(CIKTI / "karsilastirma_4.png"))

        # 9) Dar ekran: çubuk gizli, paneller kendi kaydırmasıyla
        page.set_viewport_size({"width": 900, "height": 900})
        page.wait_for_timeout(400)
        s.check("dar ekranda çubuk gizli, panel kaydırması açık",
                J("getComputedStyle(document.getElementById('vrail')).display") == "none"
                and J("getComputedStyle(document.getElementById('vs-left')).overflowY") == "auto")
        if pid:
            api(page, "/api/projects/delete", {"project_id": pid})
    s.bitir()


if __name__ == "__main__":
    main()
