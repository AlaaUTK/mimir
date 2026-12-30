"""
Öğrenci ve personel ekranları (yapay zekâ gerekmez): kayıt, menü ayrımı, dilekçe formu, taslak düzenleme, bilgiler,
soru iletme ve personelin yanıtı. Dilekçe taslağı yapay zekâ çağrılmadan öğrencinin klasörüne yazılır.

    python -m tests.run_all --tarayici --sadece ogrenci_ekrani
"""

from __future__ import annotations

import io

from tests.tarayici.ortak import BASE, CIKTI, SIFRE, Sonuclar, giris_yap, tarayici, wait

OGRENCI = "ogrenci-test@example.com"
MENU = "[...document.querySelectorAll('#nav .nav-item')].filter(a => a.offsetParent).map(a => a.dataset.page)"
TASLAK = {
    "konu_id": "mazeret", "konu_adi": "Mazeret sınavı", "kutuphane": "", "cevaplar": {}, "onceki": None, "makam": "Bölüm Başkanlığına",
    "makam_guveni": "tahmin", "konu": "Mazeret sınavı talebi", "metin": "[sınavın tarihi] tarihli sınava giremedim.\n\nGereğini arz ederim.",
    "ekler": ["Sağlık raporu"], "sure": {"metin": "5 gün", "alinti": "beş gün içinde", "madde_id": "x"}, "eksikler": ["Sınavın tarihi nedir?"],
    "uyarilar": ["Rapor aslını ekleyin."], "dayanaklar": [], "kaynak_havuzu": [],
}


def main() -> None:
    from app.auth import AuthStore
    from app.user_sessions import USERS_DATA_DIR
    from src.dilekce.depo import DilekceDeposu

    s = Sonuclar()
    with tarayici(s) as (b, page):
        giris_yap(page)  # ilk hesap (yönetici) önce açılır ki kayıt ekranı öğrenci hesabı açsın
        ogr = b.new_context(viewport={"width": 1400, "height": 900}, accept_downloads=True).new_page()
        ogr.on("pageerror", lambda e: s.js_hatalari.append(str(e)))
        ogr.goto(BASE)
        wait(ogr, "!!document.querySelector('#authTabs')")
        if ogr.request.post(BASE + "/api/auth/login", data={"email": OGRENCI, "password": SIFRE}).status != 200:
            ogr.click("#authTabs [data-mode=register]")
            ogr.click("text=Okulda çalışıyorum")
            s.check("personel seçilince birim sorulur", ogr.is_visible("#authBirim"))
            ogr.click("text=Öğrenciyim")
            s.check("öğrencide birim sorulmaz", not ogr.is_visible("#authBirim"))
            ogr.fill("#authName", "Deneme Öğrenci"); ogr.fill("#authEmail", OGRENCI); ogr.fill("#authPass", SIFRE); ogr.fill("#authPass2", SIFRE)
            ogr.screenshot(path=str(CIKTI / "ogr_kayit.png"))
            ogr.click("#authSubmit")
        else:
            ogr.goto(BASE)
        s.check("öğrenci sohbet ekranıyla başlar", wait(ogr, "ui.page==='chat' && !!document.querySelector('#chatInput')", 30000))
        s.check("öğrenci menüsünde yalnızca iki sayfa var", ogr.evaluate(MENU) == ["chat", "dilekce"], str(ogr.evaluate(MENU)))
        ogr.screenshot(path=str(CIKTI / "ogr_sohbet.png"))
        ogr.evaluate("location.hash = '#/projects'")
        ogr.wait_for_timeout(400)
        s.check("adres yazarak personel sayfası açılmaz", ogr.evaluate("ui.page") == "chat")
        s.check("sunucu da kapalı", ogr.request.get(BASE + "/api/destek").status == 403)

        # Form
        ogr.click("#nav [data-page=dilekce]")
        s.check("dilekçe konuları geliyor", wait(ogr, "document.querySelectorAll('.dil-konu').length > 10"))
        ogr.screenshot(path=str(CIKTI / "ogr_konular.png"))
        ogr.click(".dil-konu:has-text('Mazeret sınavı')")
        ogr.fill("#dil_ders", "MAT101")
        ogr.fill("#dil_sinav", "Ara sınav")
        ogr.select_option("#dilDuzey", "Lisans")
        ogr.click("[data-act=dilHazirla]")
        s.check("boş zorunlu alan uyarılır, yazılan silinmez", "tarihi" in ogr.inner_text("#toastRoot") and ogr.input_value("#dil_ders") == "MAT101")
        ogr.screenshot(path=str(CIKTI / "ogr_form.png"))
        ogr.click("[data-act=dilGeri] >> nth=0")
        s.check("yazılan varken geri dönmek sorulur", ogr.is_visible("[data-act=confirmYes]"))
        ogr.click("[data-act=confirmYes]")

        # Taslak
        kimlik = next(u["id"] for u in AuthStore().list_users() if u["email"] == OGRENCI)
        depo = DilekceDeposu(USERS_DATA_DIR / str(kimlik) / "dilekceler")
        d = depo.ekle({**TASLAK, "kutuphane": ogr.evaluate("S.kutuphane.id")})
        ogr.evaluate("dilYukle()")
        wait(ogr, f"!!document.querySelector('[data-act=dilAc][data-arg=\"{d['id']}\"]')")
        ogr.click(f"[data-act=dilAc][data-arg=\"{d['id']}\"]")
        s.check("taslak, eksikler ve süre görünür", wait(ogr, "!!document.querySelector('#dilMetin')") and "Sınavın tarihi nedir?" in ogr.inner_text("#view") and "beş gün içinde" in ogr.inner_text("#view"))
        ogr.screenshot(path=str(CIKTI / "ogr_taslak.png"), full_page=True)
        ogr.click("[data-act=dilIndir][data-arg=word]")
        s.check("boşluk varken indirme sorulur", ogr.is_visible("[data-act=confirmYes]"))
        ogr.click("[data-act=confirmNo] >> nth=1")
        ogr.fill("#dilMetin", "28.12.2026 tarihli sınava giremedim.\n\nGereğini arz ederim.")
        with ogr.expect_download() as indir:  # alandan çıkmadan indirme: önce kaydedilmeli
            ogr.click("[data-act=dilIndir][data-arg=word]")
        from docx import Document
        metin = "\n".join(p.text for p in Document(io.BytesIO(open(indir.value.path(), "rb").read())).paragraphs)
        s.check("indirilen Word son yazılanı taşır", "28.12.2026 tarihli" in metin and "[sınavın" not in metin, metin[:120])
        ogr.click("[data-act=dilBilgilerim]")
        ogr.fill("#dilB_ogrenci_no", "2026001")
        ogr.click("[data-act=dilBilgiKaydet]")
        s.check("bilgiler dilekçenin altında görünür", wait(ogr, "document.querySelector('.dil-imza').innerText.includes('2026001')"))
        ogr.select_option("#dilDurum", "VERILDI")
        s.check("okula verildi seçilince tarih alanı gelir", wait(ogr, "!!document.querySelector('#dilVerilme') && !!document.querySelector('#dilVerilme').value"))
        ogr.set_viewport_size({"width": 390, "height": 800})
        s.check("telefonda yana taşma yok", ogr.evaluate("document.querySelector('#view').scrollWidth <= document.querySelector('#view').clientWidth + 1"))
        ogr.screenshot(path=str(CIKTI / "ogr_telefon.png"))
        ogr.set_viewport_size({"width": 1400, "height": 900})

        # Soru iletme ve personelin yanıtı
        ogr.request.post(BASE + "/api/destek/ilet", data={"soru": "Rapor nereye verilir?", "asistan_cevabi": "**Bulamadım**"})
        page.goto(BASE + "/#/destek")
        page.reload()  # yalnızca # değişince sayfa yeniden yüklenmez; giriş çerezi yenilemeyle görülür
        s.check("personel gelen soruyu görür", wait(page, "document.querySelectorAll('.destek-soru').length >= 1", 30000) and "Adını gizledi" in page.inner_text("#view"))
        s.check("personel menüsünde rozet var, dilekçe yok", page.is_visible("#navDestekBadge") and "dilekce" not in page.evaluate(MENU))
        page.fill(".destek-soru textarea", "Sağlık birimine verilir.")
        page.screenshot(path=str(CIKTI / "per_sorular.png"))
        page.click("[data-act=destekYanitla]")
        s.check("yanıt kaydedilir", wait(page, "document.querySelector('.destek-soru').innerText.includes('Yanıtlandı')"))
        page.click("[data-act=destekSoruSss]")
        page.click("[data-act=destekSssKaydet]")
        page.click("[data-act=destekSekme][data-arg=konular]")
        page.click("[data-act=destekKonuAc][data-arg=mazeret]")
        page.fill("#konuMakam", "Dekanlığa")
        page.screenshot(path=str(CIKTI / "per_konu.png"))
        page.click("[data-act=destekKonuKaydet]")
        s.check("konu ayarı listede görünür", wait(page, "document.querySelector('#view').innerText.includes('Başvuru yeri: Dekanlığa')"))
        ogr.goto(BASE + "/#/chat")
        ogr.reload()
        s.check("öğrenci yanıtı ve sık sorulanı görür", wait(ogr, "document.querySelector('#view').innerText.includes('Yanıtlandı') && document.querySelector('#view').innerText.includes('Sık sorulanlar')", 30000))
        ogr.click("[data-act=destekSorum]")
        s.check("yanıt pencerede açılır", "Sağlık birimine verilir." in ogr.inner_text("#modalRoot"))
        ogr.screenshot(path=str(CIKTI / "ogr_yanit.png"))

        page.goto(BASE + "/#/admin")
        page.reload()
        wait(page, "!!S")
        if page.evaluate("ME && ME.role") == "yonetici":
            s.check("yönetici panelinde hesap türü seçilebilir", wait(page, "document.querySelectorAll('.rol-secim').length >= 1", 30000))
            page.screenshot(path=str(CIKTI / "yon_panel.png"), full_page=True)
        # Test verisi geri alınır
        depo.sil(d["id"])
        v = page.request.get(BASE + "/api/destek").json()
        for x in v["sorular"]:
            page.request.delete(BASE + f"/api/destek/soru/{x['id']}")
        for x in v["sss"]:
            page.request.delete(BASE + f"/api/destek/sss/{x['id']}")
        page.request.delete(BASE + "/api/destek/konu/mazeret")
    s.check("sayfada JavaScript hatası yok", not s.js_hatalari)
    s.bitir()


if __name__ == "__main__":
    main()
