"""
Tarayıcı testi: Kırmızı Duvar'ın iki çıkışı. LLM gerekmez; engellenmiş tur sonucu sayfadaki duruma yazılır.

- Uyarı kutusu sınırı (üst norm, gerekçe, metni) ve iki çıkışı gösterir.
- "Talimatı değiştir" takılan talimatı komut kutusuna getirir; elle düzenlemede metin kutusunu açar ve yazılan metin durur.
- "Önceki hâli kalsın" uyarıyı kapatır, metni değiştirmez.
- Bağlı maddede engellenmiş taslağın karar çubuğunda da iki çıkış vardır.
"""

from __future__ import annotations

from tests.tarayici.ortak import BASE, CIKTI, ORNEK_MADDE, Sonuclar, api, giris_yap, tarayici, wait

LLM_GEREKIR = False

ENGEL = """(asama, sonuc) => {
  S.last_turn = { turn_action: 'RED_WALL_BLOCKED', status_message: 'engel ' + asama, blocked_stage: asama,
    self_correction: sonuc ? { sonuc, ust_norm: 'Örnek Kanun MADDE 1' } : null,
    limit: { ust_norm: 'Örnek Kanun MADDE 1', ust_norm_basligi: 'Sınır', ust_norm_metni: 'Süre en çok <b>iki</b> yıldır.',
             talimat: asama === 'ELLE_DUZENLEME' ? '' : 'süreyi beş yıla çıkar' },
    conflict_report: { conflict_level: 'BLOKLAYICI_KIRMIZI_DUVAR', gerekce: 'Üst norm iki yılla sınırlar.' } };
  ui.dismissedBanner = null; ui.manual = false; ui.cmd = ''; render(); }"""


def main() -> None:
    s = Sonuclar()
    with tarayici(s) as (_, page):
        J = page.evaluate
        giris_yap(page)
        api(page, "/api/projects/new", timeout=240000)
        pid = api(page, "/api/open_article", {"madde_id": ORNEK_MADDE}, timeout=240000).get("current_project_id")
        page.goto(BASE + "/#/editor")
        page.reload()
        s.check("karşılaştırma ekranı açıldı", wait(page, "!!document.getElementById('cmdInput') && !!document.getElementById('vs-left')", 20000))
        metin = J("S.comparison_view.current_version.draft_text")

        page.evaluate("([a, b]) => (" + ENGEL + ")(a, b)", ["URETILEN_METIN", "YINE_ENGELLENDI"])
        kutu = page.locator("#turnBanner")
        yazi = kutu.inner_text()
        s.check("sınır ve gerekçe görünür", "Sınır: Örnek Kanun MADDE 1" in yazi and "iki yılla sınırlar" in yazi)
        s.check("otomatik düzeltme denendiği söylenir", "bir kez otomatik düzeltilmeye çalışıldı" in yazi)
        s.check("üst norm metni kaçışlı yazılır", kutu.locator("details b").count() == 0)
        s.check("iki çıkış var", kutu.locator('[data-act="redWallKeep"]').count() == 1 and kutu.locator('[data-act="redWallChange"]').count() == 1)
        page.screenshot(path=str(CIKTI / "kirmizi_duvar_1.png"))

        kutu.locator('[data-act="redWallChange"]').click()
        s.check("talimat komut kutusuna gelir ve imleç oradadır",
                J("document.getElementById('cmdInput').value") == "süreyi beş yıla çıkar" and J("document.activeElement.id") == "cmdInput")

        page.locator('#turnBanner [data-act="redWallKeep"]').click()
        page.wait_for_timeout(300)
        s.check("önceki hâli kalsın: uyarı kapanır, metin aynı kalır",
                page.locator("#turnBanner").count() == 0 and J("S.comparison_view.current_version.draft_text") == metin)

        page.evaluate("([a, b]) => (" + ENGEL + ")(a, b)", ["ELLE_DUZENLEME", None])
        J("() => { ui.manualDraft = 'kendi metnim'; }")
        page.locator('#turnBanner [data-act="redWallChange"]').click()
        s.check("elle düzenlemede yazılan metin kaybolmaz", J("document.getElementById('manualText')?.value") == "kendi metnim")

        # Bağlı maddede engellenmiş taslak: karar çubuğundaki çıkışlar (yalnızca çizim)
        html = J("""() => {
          const yedek = JSON.parse(JSON.stringify(S));
          S.primary_approved = true; S.primary_madde_id = 'baska'; S.last_turn = null; ui.manual = false;
          S.cascade_queue = [{ madde_id: S.active_madde_id, status: 'DUZENLENIYOR', has_draft: true, mevzuat_adi: 'x', madde_no: 'y' }];
          Object.assign(S.comparison_view.current_version, { version_no: 1, conflict_level: 'BLOKLAYICI_KIRMIZI_DUVAR',
            ihlal_edilen_ust_norm_id: S.active_madde_id, audit_gerekce: 'sınır açıklaması' });
          const h = decisionBarHTML(true, 1, false, false); S = yedek; render(); return h; }""")
        s.check("karar çubuğunda iki çıkış ve sınır", "Önceki hâli kalsın" in html and "redWallChange" in html and "sınır açıklaması" in html, html[:200])
        s.check("sayfada JS hatası yok", not s.js_hatalari, str(s.js_hatalari))
        if pid:
            api(page, "/api/projects/delete", {"project_id": pid})
    s.bitir()


if __name__ == "__main__":
    main()
