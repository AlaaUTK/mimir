"""
Tarayıcı testi: klavye odağı ve pencereler. LLM gerekmez.

- Onay penceresi (proje silme): açılınca odak "Sil" düğmesinde, Tab pencerede kalır, Esc ile kapanınca
  odak pencereyi açan düğmeye döner.
- Kütüphane: belge açılınca imleç belge içi aramada; geri dönünce açılan belge ekranda ve odakta.
"""

from __future__ import annotations

from tests.tarayici.ortak import AKTIF_OGE, BASE, ORNEK_MADDE, Sonuclar, api, giris_yap, tarayici, wait

LLM_GEREKIR = False


def main() -> None:
    s = Sonuclar()
    with tarayici(s) as (_, page):
        giris_yap(page)
        api(page, "/api/projects/new")
        pid = api(page, "/api/open_article", {"madde_id": ORNEK_MADDE}).get("current_project_id")

        # --- Onay penceresi (proje silme) ---
        page.goto(BASE + "/#/projects")
        page.reload()
        sel = f'[data-act="deleteProject"][data-arg="{pid}"]'
        wait(page, f"!!document.querySelector('{sel}')")
        page.evaluate(f"document.querySelector('{sel}').focus()")
        page.keyboard.press("Enter")
        ok = wait(page, "!!document.querySelector('#modalRoot .modal')", 5000)
        s.check("silme penceresi açıldı, odak 'Sil' düğmesinde", ok and page.evaluate(AKTIF_OGE) == "confirmYes", page.evaluate(AKTIF_OGE))
        for _ in range(4):
            page.keyboard.press("Tab")
        s.check("Tab pencerenin içinde kalıyor", page.evaluate("document.querySelector('#modalRoot .modal').contains(document.activeElement)"))
        page.keyboard.press("Escape")
        page.wait_for_timeout(200)
        s.check("Esc ile kapanınca odak silme düğmesine dönüyor",
                not page.evaluate("!!document.querySelector('#modalRoot .modal')") and page.evaluate(AKTIF_OGE) == "deleteProject",
                page.evaluate(AKTIF_OGE))

        # --- Kütüphane: aç -> geri ---
        page.goto(BASE + "/#/library")
        wait(page, "document.querySelectorAll('[data-act=\"libOpen\"]').length > 20")
        target = page.locator('[data-act="libOpen"]').nth(20)
        tid = target.get_attribute("data-arg")
        target.scroll_into_view_if_needed()
        y0 = page.evaluate("window.scrollY")
        target.click()
        ok = wait(page, "!!document.getElementById('libArticleSearch')", 10000)
        page.wait_for_timeout(400)
        s.check("belge açılınca imleç belge içi aramada", ok and page.evaluate(AKTIF_OGE) == "libArticleSearch", page.evaluate(AKTIF_OGE))
        page.click('[data-act="libBack"]')
        page.wait_for_timeout(900)
        on = page.evaluate(f"(()=>{{const b=document.querySelector('[data-act=\"libOpen\"][data-arg=\"{tid}\"]');const r=b.getBoundingClientRect();return r.top>60&&r.bottom<innerHeight&&document.activeElement===b}})()")
        s.check("geri dönünce açılan belge ekranda ve odakta", on, f"y0={y0} y={page.evaluate('window.scrollY')}")

        if pid:
            api(page, "/api/projects/delete", {"project_id": pid})
    s.bitir()


if __name__ == "__main__":
    main()
