"""
Tarayıcı testi: arayüz dosyalarının yüklenmesi, giriş/çıkış ekranı, kütüphane belge sayfası,
yönetici paneli ve Model Ayarları. LLM gerekmez.

Arayüz app/static/js/ altında sırayla yüklenen dosyalardan oluşur. Bu test her dosyanın
sunulduğunu ve içindeki fonksiyonların tanımlı olduğunu, ardından diğer tarayıcı testlerinin
uğramadığı ekranların hatasız çizildiğini doğrular.

Yönetici paneli için test hesabına yetki verilmez: tarayıcının gördüğü /api/auth/me cevabında rol
"yonetici" yapılır, panel verisi ise sunucunun kullandığı fonksiyonlarla bu süreçte (salt okunur)
üretilip sayfaya verilir. Böylece arayüz kodu gerçek veri biçimiyle sınanır, kullanıcı verisi değişmez.
"""

from __future__ import annotations

import json
import re

from tests.tarayici.ortak import BASE, CIKTI, EMAIL, SIFRE, Sonuclar, giris_yap, tarayici, wait

LLM_GEREKIR = False

# Her dosyadan, yüklendiğinde tanımlı olması gereken bir ad
DOSYA_ADLARI = {
    "core.js": "esc", "auth.js": "submitAuth", "router.js": "render", "viewer.js": "setupRail",
    "projects.js": "renderProjects", "chat.js": "renderChat", "editor.js": "renderEditor",
    "graph.js": "drawGraph", "review.js": "checkReportHTML", "admin.js": "renderAdmin",
    "library.js": "renderLibrary", "libraries.js": "renderLibPicker", "actions.js": "ACTIONS",
    "sartname.js": "renderSartname", "sartname-takip.js": "sartTakipHTML", "sartname-teklif.js": "sartTekliflerHTML",
    "sartname-risk.js": "sartRisklerHTML", "sartname-degisiklik.js": "sartDegisikliklerHTML", "sartname-soru.js": "sartSorularHTML",
    "dilekce.js": "renderDilekce", "destek.js": "renderDestek",
}


def _gorunur(sel: str) -> str:
    return f"(()=>{{const e=document.querySelector('{sel}');return !!e && !e.classList.contains('hidden')}})()"


def main() -> None:
    s = Sonuclar()
    konsol = []
    with tarayici(s) as (_, page):
        page.on("console", lambda m: konsol.append((m.type, m.text)))

        # 1) Dosyalar sunuluyor ve yükleme sırası index.html'deki gibi
        page.goto(BASE)
        srcs = page.evaluate("[...document.scripts].map(s=>s.getAttribute('src')).filter(Boolean)")
        adlar = [re.sub(r"^/static/js/|\?.*$", "", x) for x in srcs]
        s.check("arayüz dosyaları core.js ile başlayıp main.js ile bitiyor",
                adlar[:1] == ["core.js"] and adlar[-1:] == ["main.js"], " ".join(adlar))
        s.check("dosya adresleri dosyanın değişiklik zamanını taşıyor",
                srcs and all(re.search(r"\?v=[\d.]+-[0-9a-f]+$", x) for x in srcs), srcs[0] if srcs else "")
        bozuk = []
        for src in srcs:
            r = page.request.get(BASE + src)
            if r.status != 200 or "javascript" not in r.headers.get("content-type", ""):
                bozuk.append(f"{src} ({r.status})")
        s.check(f"{len(srcs)} dosyanın hepsi sunuluyor", srcs and not bozuk, ", ".join(bozuk))
        tanimsiz = [f"{d}:{ad}" for d, ad in DOSYA_ADLARI.items()
                    if page.evaluate(f"typeof {ad}") not in ("function", "object")]
        s.check("her dosyanın fonksiyonları tanımlı", not tanimsiz, ", ".join(tanimsiz))

        # 2) Giriş formu ve çıkış düğmesi
        giris_yap(page)  # hesap yoksa açılır
        page.request.post(BASE + "/api/auth/logout", data={})
        page.goto(BASE)
        s.check("oturum yokken giriş ekranı açılıyor", wait(page, _gorunur("#login"), 15000))
        page.fill("#authEmail", EMAIL)
        page.fill("#authPass", SIFRE)
        page.click("#authSubmit")
        s.check("formla giriş yapılıyor ve uygulama açılıyor",
                wait(page, _gorunur("#app") + " && !document.querySelector('#login:not(.hidden)')", 20000))
        # Adreste sayfa yoksa giriş Sohbet Asistanı ile açılır (adres değiştirilmez)
        s.check("giriş sonrası sohbet sayfası çiziliyor",
                wait(page, "ui.page==='chat' && !!document.querySelector('#chatInput')", 20000))

        # Yeni proje: belge listesi yazdıkça süzülür; sözcük sırası ve Türkçe harfler fark etmez
        wait(page, "!!(CORPUS && CORPUS.documents && CORPUS.documents.length)", 20000)
        page.evaluate("""() => { const d = document.createElement('div'); d.id = 'belgeDeneme';
          d.style.cssText = 'position:fixed;inset:20px;z-index:99;overflow:auto;background:#fff'; d.innerHTML = editorDocPicker(); document.body.append(d); }""")
        satir = "[...document.querySelectorAll('#docGroups .doc-row-name')].map(x => x.textContent)"
        hepsi = page.evaluate(satir)
        page.fill("#docSearch", "YONETMELIGI lisans")
        bulunan = page.evaluate(satir)
        page.locator("#docSearch").scroll_into_view_if_needed()
        page.screenshot(path=str(CIKTI / "belge_arama.png"))
        s.check("belge araması listeyi süzüyor", 0 < len(bulunan) < len(hepsi)
                and all("lisans" in b.lower() and "netmeli" in b.lower() for b in bulunan), f"{len(bulunan)}/{len(hepsi)}")
        page.fill("#docSearch", "zzzz")
        s.check("eşleşme yoksa bilgi yazısı çıkıyor", "eşleşen belge yok" in page.inner_text("#docGroups"))
        page.fill("#docSearch", "")
        s.check("arama silinince bütün belgeler dönüyor", page.evaluate(satir) == hepsi)
        page.evaluate("document.querySelector('#belgeDeneme').remove()")

        # 3) Kütüphane: belge sayfası açılıp geri dönülüyor
        page.goto(BASE + "/#/library")
        ok = wait(page, "!!document.querySelector('[data-act=\"libOpen\"]')", 20000)
        if ok:
            page.locator('[data-act="libOpen"]').first.click()
            ok = wait(page, "document.querySelectorAll('#libArticles > *').length > 0", 20000)
        s.check("kütüphanede belge sayfası maddeleriyle açılıyor", ok)
        if ok:
            page.locator('[data-act="libBack"]').first.click()
            s.check("kütüphane listesine dönülüyor", wait(page, "!!document.querySelector('#libRows')", 10000))

        # 4) Yönetici paneli ve Model Ayarları (rol yalnızca tarayıcıda yönetici gösterilir)
        from app.admin import build_admin_overview
        from app.auth import AuthStore
        from src.agents import model_settings

        corpus = page.request.get(BASE + "/api/corpus").json()
        corpus_info = {k: corpus.get(k) for k in ("documents", "document_count", "article_count", "edge_count")}
        overview = build_admin_overview(AuthStore(), corpus_info)
        ayarlar = {"groups": model_settings.describe()}

        def me_yonetici(route):
            r = route.fetch()
            data = r.json()
            if isinstance(data.get("user"), dict):
                data["user"]["role"] = "yonetici"
            route.fulfill(response=r, body=json.dumps(data), content_type="application/json")

        page.route("**/api/auth/me", me_yonetici)
        page.route("**/api/admin/overview", lambda r: r.fulfill(json=overview))
        page.route("**/api/admin/model_settings", lambda r: r.fulfill(json=ayarlar))
        page.goto(BASE + "/#/admin")
        page.reload()
        s.check("yönetici menüsü görünüyor", wait(page, _gorunur("#navAdmin") + " && " + _gorunur("#navLlm"), 20000))
        ok = wait(page, "location.hash==='#/admin' && !!document.querySelector('.admin-grid, .admin-card') && !document.querySelector('#view .spinner')", 20000)
        s.check("yönetici paneli çiziliyor", ok,
                f"{len(overview.get('users', []))} kullanıcı, {page.evaluate('document.querySelectorAll(\".admin-card\").length')} kart")
        page.screenshot(path=str(CIKTI / "yonetici_paneli.png"), full_page=True)
        page.click("#navLlm")
        s.check("Model Ayarları çiziliyor", wait(page, "location.hash==='#/llm' && document.querySelectorAll('.llm-row').length > 0", 20000),
                f"{page.evaluate('document.querySelectorAll(\".llm-row\").length')} ayar satırı")
        page.unroute("**/api/auth/me")
        page.unroute("**/api/admin/overview")
        page.unroute("**/api/admin/model_settings")

        # 5) Çıkış düğmesi
        page.click("#logoutBtn")
        s.check("çıkış düğmesi giriş ekranına döndürüyor", wait(page, _gorunur("#login"), 15000))

        cspmsg = [t for _, t in konsol if "Content Security Policy" in t or "Refused to" in t]
        s.check("konsolda CSP ihlali yok", not cspmsg, " | ".join(cspmsg[:3]))
        s.check("sayfa hatası (JS) yok", not s.js_hatalari, " | ".join(s.js_hatalari[:3]))
    s.bitir()


if __name__ == "__main__":
    main()
