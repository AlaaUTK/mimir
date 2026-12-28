"""
Tarayıcı testi: güvenlik başlıkları (CSP) ve ilişki haritası. LLM gerekmez.

Bütün ana sayfalar gezilir, ilişki haritası açılır; vis-network'ün yerel kopyadan yüklenip haritayı
çizdiği, sayfanın dışarıya (başka bir sunucuya) istek atmadığı ve konsolda CSP ihlali ya da JS
hatası olmadığı doğrulanır.
"""

from __future__ import annotations

from tests.tarayici.ortak import CIKTI, ORNEK_MADDE, Sonuclar, api, giris_yap, tarayici, wait, BASE

LLM_GEREKIR = False


def main() -> None:
    s = Sonuclar()
    konsol = []
    with tarayici(s) as (_, page):
        page.on("console", lambda m: konsol.append((m.type, m.text)))
        istekler = []
        page.on("request", lambda req: istekler.append(req.url))
        r = page.goto(BASE)
        csp = r.headers.get("content-security-policy", "")
        s.check("CSP başlığı gönderiliyor", "script-src" in csp, csp[:90])
        s.check("CSP dış betik kaynağına izin vermiyor", "script-src 'self';" in csp and "http" not in csp, csp[:90])
        giris_yap(page)

        for hash_, sel in [("#/chat", "#chatInput, textarea"), ("#/projects", "[data-act]"), ("#/library", "[data-act=\"libOpen\"]")]:
            page.goto(BASE + "/" + hash_)
            page.reload()
            s.check(f"{hash_} açıldı", wait(page, f"!!document.querySelector('{sel}')", 20000))

        api(page, "/api/projects/new")
        st = api(page, "/api/open_article", {"madde_id": ORNEK_MADDE})
        pid = st.get("current_project_id")
        page.goto(BASE + "/#/editor")
        page.reload()
        ok = wait(page, "!!document.querySelector('[data-act=\"openGraph\"]')", 20000)
        s.check("ilişki haritası düğmesi var", ok)
        if ok:
            page.evaluate("document.querySelectorAll('details.impact-box').forEach(d=>d.open=true)")
            page.locator('[data-act="openGraph"]:visible').first.click()
            drawn = wait(page, "!!window.vis && !!document.querySelector('#graphBox canvas') && document.querySelector('#graphBox canvas').width > 0", 20000)
            page.wait_for_timeout(1500)
            page.screenshot(path=str(CIKTI / "harita.png"))
            s.check("vis-network yüklendi ve harita çizildi", drawn,
                    page.evaluate("document.querySelector('#graphBox')?.innerText.slice(0,80) || ''"))
            # Tuvalde boş olmayan piksel var mı (gerçekten bir şey çizilmiş mi)
            painted = page.evaluate("""(()=>{const c=document.querySelector('#graphBox canvas'); if(!c) return 0;
                const d=c.getContext('2d').getImageData(0,0,c.width,c.height).data; let n=0;
                for(let i=3;i<d.length;i+=16) if(d[i]>0) n++; return n})()""")
            s.check("tuvalde çizim var", painted > 500, f"{painted} boyalı örnek piksel")
            s.check("haritada maddenin bağlantı listesi var", page.evaluate("document.querySelectorAll('#graphLinks li').length") > 0)
            page.click('[data-act="graphReset"]')
            s.check("tüm harita açılıyor", wait(page, "!ui.graphFocus && visNetwork.body.data.nodes.length > 50", 30000))

        cspmsg = [t for _, t in konsol if "Content Security Policy" in t or "Refused to" in t]
        s.check("vis-network yerel kopyadan yüklendi", any("/static/vendor/vis-network" in u for u in istekler))
        disari = sorted({u.split("/")[2] for u in istekler if u.startswith("http") and not u.startswith(BASE)})
        s.check("dışarıya istek yok", not disari, ", ".join(disari[:3]))
        s.check("konsolda CSP ihlali yok", not cspmsg, " | ".join(cspmsg[:3]))
        s.check("sayfa hatası (JS) yok", not s.js_hatalari, " | ".join(s.js_hatalari[:3]))
        if pid:
            api(page, "/api/projects/delete", {"project_id": pid})
    s.bitir()


if __name__ == "__main__":
    main()
