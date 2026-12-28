"""
Tarayıcı testi: onaydan sonra bağlı maddeler (domino) ekranı. Canlı LLM gerekir.

Ana madde elle düzenlenip onaylanır. Bağlı maddeler paneli ekrana gelir; eş madde sorusu çıkarsa
"Hayır" denir ve sıradaki bölümün ekranda olduğu doğrulanır. Arka planda hazırlanan uyum taslağı
geldiğinde önerilen metnin vurgulandığı kontrol edilir (en fazla 5 dk beklenir).
"""

from __future__ import annotations

import time

from tests.tarayici.ortak import BASE, ORNEK_MADDE, Sonuclar, api, giris_yap, tarayici, wait

LLM_GEREKIR = True


def main() -> None:
    s = Sonuclar()
    with tarayici(s) as (_, page):
        giris_yap(page)
        api(page, "/api/projects/new", timeout=240000)
        st = api(page, "/api/open_article", {"madde_id": ORNEK_MADDE}, timeout=240000)
        pid = st["current_project_id"]
        orig = st["comparison_view"]["original_version"]["draft_text"]
        st = api(page, "/api/manual_edit", {
            "new_text": orig + " Çift ana dal programına başvurabilmek için genel not ortalamasının en az 2,75 olması gerekir.",
            "note": "GNO",
        }, timeout=240000)
        print("elle düzenleme:", st["last_turn"]["turn_action"], flush=True)

        page.goto(BASE + "/#/editor")
        page.reload()
        wait(page, "!!document.getElementById('wsHead')")
        page.wait_for_timeout(1500)
        page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
        page.locator('.decision-bar button.btn-success, .decision-bar [data-act="decide"][data-arg="ONAYLANDI"]').first.click()
        ok = wait(page, "!!document.getElementById('dominoPanel')", 30000)
        page.wait_for_timeout(1200)
        top = page.evaluate("document.getElementById('dominoPanel')?.getBoundingClientRect().top")
        s.check("onaydan sonra bağlı maddeler paneli ekranda", ok and top is not None and 60 <= top <= 300, f"top={top}")

        # Eş madde sorusu çıkarsa "Hayır" denir; ardından uyum taslağının gelmesi beklenir
        t0 = time.time()
        flashed = False
        peer_ok = None
        while time.time() - t0 < 300:
            if page.evaluate("!!document.querySelector('[data-act=\"peerNo\"]:not([disabled])')"):
                page.click('[data-act="peerNo"]')
                page.wait_for_timeout(1500)
                peer_ok = page.evaluate("(()=>{const e=document.getElementById('peerView')||document.getElementById('wsHead');if(!e)return false;const r=e.getBoundingClientRect();return r.top>50&&r.top<200})()")
                continue
            if page.evaluate("!!document.querySelector('#focus-right.reveal-flash')"):
                flashed = True
                break
            if page.evaluate("!!document.getElementById('doneCard')"):
                break
            page.wait_for_timeout(200)
        if peer_ok is not None:
            s.check("eş madde 'Hayır' sonrası sıradaki bölüm ekranda", peer_ok)
        s.check("arka plan uyum taslağı gelince önerilen metin vurgulandı", flashed, f"{time.time() - t0:.0f} sn")
        api(page, "/api/projects/delete", {"project_id": pid})
    s.bitir()


if __name__ == "__main__":
    main()
