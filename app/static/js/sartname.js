/* sartname.js — Şartnameler: yükleme, gereksinim listesi, alt sistemler ve madde arama.
   Ortak durum ve yardımcılar core.js'tedir; ACTIONS'a kendi işlemlerini eklediği için actions.js'ten sonra yüklenir. */
'use strict';

// Şartname değişince sıfırlanan sekme durumları
const SART_BELGE_BOS = () => ({ teklifler: null, teklif: null, teklifSuz: '', risk: null, riskSuz: '', degisiklikler: null, degisiklik: null, degSecili: [], sorular: null, soru: '' });
const SART_BOS = { kullanici: null, liste: null, turler: {}, gerTurleri: {}, belge: null, sekme: 'gereksinim', tur: '', suzgec: '', sorgu: '', arama: null, araniyor: false, yukTur: '', hata: '', yonerge: '', acikGrup: null, secili: [], bolmeAcik: false,
  takipSuz: '', grupSuz: '', ...SART_BELGE_BOS() };
ui.sart = { ...SART_BOS };
let sartZamanlayici = null;
// Ek sekmeler kendi dosyalarından eklenir: { id, ad, sayi(d), ciz(d), suruyor(d), yenile() }
const SART_SEKMELER = [];
const sartSekme = (id) => SART_SEKMELER.find((x) => x.id === id);
// Dosya seçici sayfa içeriğinin dışındadır: seçim penceresi açıkken ekran yenilenirse seçilen dosya kaybolmaz
let sartDosyaIsle = null;  // seçilen dosyaları alan işlev
function sartDosyaSec(isle, coklu) { sartDosyaIsle = isle; sartDosya.multiple = !!coklu; sartDosya.click(); }
const sartDosya = Object.assign(document.createElement('input'), { type: 'file', id: 'sartDosya', className: 'hidden', accept: '.pdf,.docx,.txt', multiple: true });
document.body.appendChild(sartDosya);

const SART_RENK = { TEKNIK: 'blue', CEZA: 'red', SURE: 'amber', MALI: 'green' };

// "603 b1", "603b1", "madde 603" süzgeçte "603-b1"i bulur (sunucudaki karşılığı: isler.kod_uyanlar)
const sartKodSade = (m) => trLower(m || '').normalize('NFD').replace(/[\u0300-\u036f\s.\-–_/]+/g, '');
function sartKodUyar(no, q) {
  const k = sartKodSade(no), a = sartKodSade(q.replace(/^\s*(madde|article|art)(?=[\s.\d])\.?/, ''));
  if (/^[a-zçğıöşü]{1,3}\d[\d.]*$/.test(trLower(no || ''))) return /^[a-zçğıöşü]{1,3}[\s.]?\d/.test(q) && sartKodSade(no).startsWith(a) && trLower(no).startsWith(q.replace(/^\s*(madde|article|art)\s+/, '').replace(/^([a-zçğıöşü]+)[\s.]+/, '$1').trim());
  return (no || '').includes('-') && /^\d{2}/.test(a) && k.startsWith(a)
    && (no.split('-').some((_, i, p) => sartKodSade(p.slice(0, i + 1).join('')).length === a.length) || !(/\d$/.test(a) && /\d/.test(k[a.length] || '')));
}

/* ---------------------------- Veri ---------------------------- */
async function sartListeYukle() {
  try {
    const r = await api('/api/sartname');
    Object.assign(ui.sart, { liste: r.sartnameler, turler: r.turler, gerTurleri: r.gereksinim_turleri, takipDurumlari: r.takip_durumlari, teklifDurumlari: r.teklif_durumlari, riskTurleri: r.risk_turleri, seviyeler: r.seviyeler, farkTurleri: r.fark_turleri, hata: '' });
  } catch (err) { ui.sart.hata = err.message; }
  sartCiz();
}
async function sartBelgeYukle(id) {
  const belge = await api(`/api/sartname/${encodeURIComponent(id)}`);
  if (ui.sart.belge && ui.sart.belge.id === id) { ui.sart.belge = belge; sartCiz(); }
}
function sartCiz() { if (ui.page === 'sartname' && ME && S) render(); }

// İşlenen şartname varken ekran 3 saniyede bir yenilenir
function sartIzle() {
  clearTimeout(sartZamanlayici);
  const s = ui.sart;
  const ek = s.belge ? sartSekme(s.sekme) : null;
  const ekSuruyor = !!ek?.suruyor?.(s.belge);
  const suren = s.belge ? s.belge.durum === 'ISLENIYOR' || !!s.belge.gruplama.ilerleme || ekSuruyor : (s.liste || []).some((d) => d.durum === 'ISLENIYOR');
  if (!suren) return;
  sartZamanlayici = setTimeout(async () => {
    if (ui.page !== 'sartname' || !ME) return;
    if (document.activeElement?.matches?.('#view select')) { sartIzle(); return; }  // açık seçim listesi kapanmasın
    try { if (ekSuruyor) await ek.yenile(); else if (s.belge) await sartBelgeYukle(s.belge.id); else await sartListeYukle(); } catch (_) { sartIzle(); }
  }, 3000);
}

/* ---------------------------- Çizim ---------------------------- */
function renderSartname(v) {
  if (ui.sart.kullanici !== ME.id) { ui.sart = { ...SART_BOS, kullanici: ME.id }; }  // önceki kullanıcının verisi kalmasın
  const s = ui.sart;
  if (s.liste === null && !s.hata) {
    v.innerHTML = '<div class="empty"><span class="spinner"></span><p>Şartnameler yükleniyor...</p></div>';
    sartListeYukle();
    return;
  }
  v.innerHTML = s.belge ? sartBelgeHTML(s.belge) : sartListeHTML();
  sartIzle();
}

function sartDurum(d) {
  if (d.ilerleme) return pill(d.ilerleme, 'amber');
  if (!d.madde_sayisi) return d.durum === 'ISLENIYOR' ? pill('Belge okunuyor', 'amber') : pill('Okuma yarım kaldı', 'red');
  if (d.durum === 'ISLENIYOR') return pill(`Gereksinimler çıkarılıyor · ${d.islenen_sayisi}/${d.madde_sayisi} madde`, 'amber');
  if (d.durum === 'YARIM') return pill(`Yarım kaldı · ${d.islenen_sayisi}/${d.madde_sayisi} madde`, 'red');
  return pill(`${d.gereksinim_sayisi} gereksinim`, 'green');
}

function sartAramaHTML(ipucu) {
  const s = ui.sart;
  return `<div class="searchbar"><input id="sartSorgu" class="input" maxlength="500" aria-label="Maddelerde ara" placeholder="${esc(ipucu)}" value="${esc(s.sorgu)}">
    <button class="btn btn-primary" data-act="sartAra" ${s.araniyor ? 'disabled' : ''}>${s.araniyor ? 'Aranıyor...' : 'Ara'}</button>
    ${s.arama ? '<button class="btn btn-outline" data-act="sartAramaKapat">Aramayı kapat</button>' : ''}</div>`;
}
function sartSonucHTML() {
  const a = ui.sart.arama;
  if (!a) return '';
  const uyari = a.anlamsal ? '' : '<p class="field-hint">Yapay zekâ servisine ulaşılamadı; yalnızca kelime eşleşmesiyle arandı.</p>';
  return `<div class="section-title"><h2>En ilgili maddeler</h2></div>${uyari}
    ${a.sonuclar.map((m) => sartMaddeHTML(m, m.gereksinimler, ui.sart.belge ? '' : m.sartname_adi, m.sartname_id)).join('') || '<div class="card empty">Eşleşen madde bulunamadı.</div>'}`;
}

function sartListeHTML() {
  const s = ui.sart;
  const satirlar = (s.liste || []).map((d) => `<div class="list-row"><div class="row-main"><strong>${esc(d.ad)}</strong>
      <small>${esc(d.tur_adi)} · ${d.madde_sayisi} madde · ${esc(new Date(d.yuklenme).toLocaleDateString('tr-TR'))}</small></div>
    <div class="actions">${sartDurum(d)}<button class="btn btn-outline btn-sm" data-act="sartAc" data-arg="${esc(d.id)}">Aç</button>
      <button class="btn btn-ghost btn-sm" data-act="sartSil" data-arg="${esc(d.id)}" data-ad="${esc(d.ad)}" aria-label="${esc(d.ad)} şartnamesini sil">Sil</button></div></div>`).join('');
  return `<div class="page-head"><div><h1>Şartnameler</h1>
      <p>Şartname yükleyin; maddelere ayrılsın, içindeki gereksinimler listelensin.</p></div>
      <div class="actions"><select id="sartTur" class="input" style="width:auto" aria-label="Şartname türü"><option value="">Türü otomatik belirle</option>
        ${Object.entries(s.turler).map(([k, ad]) => `<option value="${esc(k)}" ${s.yukTur === k ? 'selected' : ''}>${esc(ad)}</option>`).join('')}</select>
        <button class="btn btn-primary" data-act="sartSec">Şartname yükle</button></div></div>
    ${s.hata ? `<div class="form-error" style="margin-bottom:14px">${esc(s.hata)} <button class="text-link" data-act="sartYenile">Tekrar dene</button></div>` : ''}
    ${s.liste && s.liste.length ? sartAramaHTML('Bütün şartnamelerde ara: gecikme cezası, garanti süresi, en az 16 GB bellek...') + sartSonucHTML() : ''}
    ${s.arama ? '' : `<div class="card">${satirlar || '<div class="empty"><h3>Henüz şartname yok</h3><p>PDF, Word (.docx) veya metin dosyası yükleyin; taranmış PDF de okunur. Belgenin içeriği, işlenmek üzere Evren yapay zekâ servisine gönderilir.</p></div>'}</div>`}`;
}

function sartMaddeHTML(m, gereksinimler, belgeAdi, belgeId) {
  const yer = [m.bolum, m.baslik].filter(Boolean).join(' › ');
  const ger = (gereksinimler || []).map((g) => `<li>${pill(ui.sart.gerTurleri[g.tur] || g.tur, SART_RENK[g.tur] || '')} ${esc(g.ozet)}</li>`).join('');
  return `<div class="card sart-madde"><div class="card-head"><h3>${m.no ? `Madde ${esc(m.no)}` : esc(m.baslik)}${m.sayfa ? ` <small>s. ${m.sayfa}</small>` : ''}</h3>
      ${belgeAdi ? `<button class="text-link" data-act="sartAc" data-arg="${esc(belgeId)}">${esc(belgeAdi)}</button>` : ''}</div>
    ${yer && m.no ? `<div class="card-sub">${esc(yer)}</div>` : ''}<div class="sart-metin">${esc(m.metin)}</div>
    ${ger ? `<ul class="sart-ger">${ger}</ul>` : ''}</div>`;
}

function sartBelgeHTML(d) {
  const s = ui.sart;
  const sayilar = {};
  d.gereksinimler.forEach((g) => { sayilar[g.tur] = (sayilar[g.tur] || 0) + 1; });
  const suphe = d.gereksinimler.filter((g) => !g.dogrulandi).length;
  const icerik = s.arama ? sartSonucHTML() : `
    <div class="tabs"><button class="tab ${s.sekme === 'gereksinim' ? 'active' : ''}" data-act="sartSekme" data-arg="gereksinim">Gereksinimler <span class="count">${d.gereksinim_sayisi}</span></button>
      <button class="tab ${s.sekme === 'madde' ? 'active' : ''}" data-act="sartSekme" data-arg="madde">Maddeler <span class="count">${d.madde_sayisi}</span></button>
      <button class="tab ${s.sekme === 'grup' ? 'active' : ''}" data-act="sartSekme" data-arg="grup">Alt sistemler${d.gruplama.gruplar.length ? ` <span class="count">${d.gruplama.gruplar.length}</span>` : ''}</button>
      ${SART_SEKMELER.map((x) => `<button class="tab ${s.sekme === x.id ? 'active' : ''}" data-act="sartSekme" data-arg="${x.id}">${x.ad}${x.sayi?.(d) ? ` <span class="count">${x.sayi(d)}</span>` : ''}</button>`).join('')}</div>
    ${s.sekme === 'gereksinim' ? `<div class="chips" style="margin-bottom:12px"><button class="chip ${s.tur ? '' : 'on'}" data-act="sartTurSuz" data-arg="">Tümü</button>
      ${Object.entries(s.gerTurleri).filter(([k]) => sayilar[k]).map(([k, ad]) => `<button class="chip ${s.tur === k ? 'on' : ''}" data-act="sartTurSuz" data-arg="${esc(k)}">${esc(ad)} (${sayilar[k]})</button>`).join('')}
      ${suphe ? `<button class="chip ${s.tur === 'SUPHELI' ? 'on' : ''}" data-act="sartTurSuz" data-arg="SUPHELI">Kontrol edilecek (${suphe})</button>` : ''}</div>${sartTakipHTML(d)}` : ''}
    ${sartSekme(s.sekme) ? sartSekme(s.sekme).ciz(d) : s.sekme === 'grup' ? sartGruplarHTML(d) : `<div class="searchbar"><input id="sartSuzgec" class="input" aria-label="Listeyi süz" placeholder="Listeyi süz..." value="${esc(s.suzgec)}"></div>
    <div id="sartIcerik">${sartIcerikHTML()}</div>`}`;
  return `<div class="page-head"><div><button class="text-link" data-act="sartGeri">← Şartnameler</button><h1>${esc(d.ad)}</h1>
      <p>${esc(d.tur_adi)} · ${d.madde_sayisi} madde</p></div>
    <div class="actions">${sartDurum(d)}
      ${d.durum === 'YARIM' ? '<button class="btn btn-primary" data-act="sartDevam">Devam et</button>' : ''}
      ${d.gereksinim_sayisi ? `<a class="btn btn-outline" href="/api/sartname/${encodeURIComponent(d.id)}/word">Word olarak indir</a>` : ''}
      <a class="btn btn-ghost" href="/api/sartname/${encodeURIComponent(d.id)}/kaynak">Aslını indir</a></div></div>
    ${d.ayrim_uyarisi ? `<p class="field-hint" style="margin-bottom:12px">${esc(d.ayrim_uyarisi)}</p>` : ''}
    ${d.ocr && d.madde_sayisi ? '<p class="field-hint" style="margin-bottom:12px">Bu belge taranmış sayfalar içeriyor, metni OCR ile okundu. Özellikle sayıları aslıyla karşılaştırın.</p>' : ''}
    ${d.hata && d.durum === 'YARIM' ? `<div class="form-error" style="margin-bottom:14px">${esc(d.hata)}</div>` : ''}
    ${sartAramaHTML('Bu şartnamede ara: gecikme cezası, garanti süresi, madde 5.2...')}${icerik}`;
}

function sartGerSuzulmus() {
  const s = ui.sart, d = s.belge, q = trLower(s.suzgec), atama = d.gruplama.atama;
  const no = Object.fromEntries(d.maddeler.map((m) => [m.id, m.no]));
  return d.gereksinimler.filter((g) => {
    const t = d.takip[g.id];
    return (!s.tur || (s.tur === 'SUPHELI' ? !g.dogrulandi : g.tur === s.tur))
      && (!s.takipSuz || (t?.durum || 'BOS') === s.takipSuz) && (!s.grupSuz || atama[g.madde_id]?.grup === s.grupSuz)
      && (!q || sartKodUyar(no[g.madde_id], q) || trLower(`${no[g.madde_id]} ${g.ozet} ${g.deger} ${g.alinti} ${t?.sorumlu || ''} ${t?.not || ''}`).includes(q));
  });
}

function sartIcerikHTML() {
  const s = ui.sart, d = s.belge, q = trLower(s.suzgec);
  const maddeler = Object.fromEntries(d.maddeler.map((m) => [m.id, m]));
  if (s.sekme === 'madde') {
    return d.maddeler.filter((m) => !q || sartKodUyar(m.no, q) || trLower(`${m.no} ${m.bolum} ${m.baslik} ${m.metin}`).includes(q))
      .map((m) => sartMaddeHTML(m)).join('') || '<div class="card empty">Eşleşen madde yok.</div>';
  }
  const rows = sartGerSuzulmus();
  if (!rows.length) {
    const bos = d.gereksinimler.length ? 'Eşleşen gereksinim yok.' : d.durum === 'ISLENIYOR' ? 'Gereksinimler çıkarıldıkça burada görünecek. Bu sırada maddelerde arama yapabilirsiniz.' : 'Bu şartnamede gereksinim bulunamadı.';
    return `<div class="card empty">${bos}</div>`;
  }
  return `<div class="card sart-tablo sart-gertablo"><table class="admin-table"><thead><tr><th>Madde</th><th>Tür</th><th>Gereksinim</th><th>Değer</th><th>Uygunluk</th></tr></thead><tbody>
    ${rows.map((g) => { const m = maddeler[g.madde_id]; return `<tr><td><button class="text-link" data-act="sartMadde" data-arg="${esc(m.id)}">${esc(m.no || m.baslik)}</button></td>
      <td>${pill(s.gerTurleri[g.tur] || g.tur, SART_RENK[g.tur] || '')}</td>
      <td>${esc(g.ozet)}<div class="sart-alinti">“${esc(g.alinti)}”</div>${g.dogrulandi ? '' : pill('Kontrol edin: metinle birebir eşleşmedi', 'amber')}</td><td>${esc(g.deger)}</td>${sartTakipHucre(d, g)}</tr>`; }).join('')}
    </tbody></table></div>`;
}

/* ---------------------------- Alt sistemler ---------------------------- */
function sartBolmeFormu(yeniden) {
  return `<div class="card" style="margin-bottom:14px"><h3>${yeniden ? 'Yeniden böl' : 'Şartnameyi alt sistemlere böl'}</h3>
    <p class="card-sub">${yeniden ? 'Şimdiki gruplar ve elle yaptığınız düzenlemeler yenisiyle değişir.' : 'Maddeler iş kollarına göre gruplanır; her grubu ayrı bir alt yükleniciye verebilirsiniz.'}</p>
    <div class="field"><label for="sartYonerge">Nasıl bölünsün? (isteğe bağlı)</label>
      <textarea id="sartYonerge" class="input" rows="2" maxlength="1000" placeholder="Örn. elektrik, mekanik ve yazılım olarak üç gruba ayır">${esc(ui.sart.yonerge)}</textarea></div>
    <div class="actions"><button class="btn btn-primary" data-act="sartGrupla">Alt sistemlere böl</button>
      ${yeniden ? '<button class="btn btn-outline" data-act="sartBolmeAc">Vazgeç</button>' : ''}</div></div>`;
}

function sartGruplarHTML(d) {
  const s = ui.sart, g = d.gruplama;
  const hata = g.hata ? `<div class="form-error" style="margin-bottom:14px">${esc(g.hata)}</div>` : '';
  if (g.ilerleme) return `<div class="card empty"><span class="spinner"></span><p>${esc(g.ilerleme)}</p></div>`;
  if (!g.gruplar.length) return hata + sartBolmeFormu(false);
  const maddeler = {}, gerSayisi = {}, ortak = {};
  let belirsiz = 0;
  d.maddeler.forEach((m) => {
    const a = g.atama[m.id];
    (maddeler[a.grup] = maddeler[a.grup] || []).push(m);
    a.ilgili.forEach((x) => { ortak[x] = (ortak[x] || 0) + 1; });
    if (a.belirsiz) belirsiz += 1;
  });
  d.gereksinimler.forEach((x) => { const k = g.atama[x.madde_id].grup; gerSayisi[k] = (gerSayisi[k] || 0) + 1; });
  return `${hata}${s.bolmeAcik ? sartBolmeFormu(true) : `<div class="actions" style="margin-bottom:14px"><button class="btn btn-outline" data-act="sartGrupDuzenle" data-arg="">Alt sistem ekle</button>
      <button class="btn btn-outline" data-act="sartBolmeAc">Yeniden böl</button></div>`}
    ${belirsiz ? `<p class="field-hint" style="margin-bottom:12px">${belirsiz} madde bir alt sisteme atanamadı; Genel hükümler içinde işaretli duruyor. Doğru gruba taşıyın.</p>` : ''}
    ${g.gruplar.map((x) => sartGrupHTML(d, x, maddeler[x.id] || [], gerSayisi[x.id] || 0, ortak[x.id] || 0)).join('')}`;
}

function sartGrupHTML(d, x, maddeler, gerSayisi, ortak) {
  const s = ui.sart, acik = s.acikGrup === x.id, genel = x.id === 'genel';
  const degerlendirilen = d.gereksinimler.filter((y) => d.gruplama.atama[y.madde_id].grup === x.id && d.takip[y.id]?.durum).length;
  const bilgi = [`${maddeler.length} madde`, `${gerSayisi} gereksinim`, ortak ? `${ortak} ortak madde` : '',
    degerlendirilen ? `${degerlendirilen}/${gerSayisi} değerlendirildi` : ''].filter(Boolean).join(' · ');
  return `<div class="card sart-grup" id="sartGrup-${esc(x.id)}"><div class="card-head"><div class="row-main"><h3>${esc(x.ad)}</h3><div class="card-sub">${bilgi}</div></div>
      <div class="actions"><a class="btn btn-outline btn-sm" href="/api/sartname/${encodeURIComponent(d.id)}/grup/${encodeURIComponent(x.id)}/word">Word paketi</a>
        ${genel ? '' : `<button class="btn btn-ghost btn-sm" data-act="sartGrupDuzenle" data-arg="${esc(x.id)}" aria-label="${esc(x.ad)} alt sistemini düzenle">Düzenle</button>
        <button class="btn btn-ghost btn-sm" data-act="sartGrupKaldir" data-arg="${esc(x.id)}" aria-label="${esc(x.ad)} alt sistemini kaldır">Kaldır</button>`}</div></div>
    <p style="margin:0 0 8px">${esc(x.aciklama)}</p>
    ${x.yuklenici ? `<p style="margin:0 0 8px"><b>Alt yüklenici:</b> ${esc(x.yuklenici)}</p>` : x.uzmanlik ? `<p class="card-sub" style="margin:0 0 8px">Uygun uzmanlık: ${esc(x.uzmanlik)}</p>` : ''}
    <button class="text-link" data-act="sartGrupAc" data-arg="${esc(x.id)}" aria-expanded="${acik}">${acik ? 'Maddeleri gizle' : 'Maddeleri göster'}</button>
    ${acik ? sartGrupMaddeleriHTML(d, x, maddeler) : ''}</div>`;
}

function sartGrupMaddeleriHTML(d, x, maddeler) {
  const s = ui.sart, g = d.gruplama, ad = Object.fromEntries(g.gruplar.map((y) => [y.id, y.ad]));
  if (!maddeler.length) return '<p class="card-sub">Bu alt sistemde madde yok. Başka bir gruptan madde taşıyabilirsiniz.</p>';
  return `<div class="sart-tasi"><label><input type="checkbox" id="sartHepsi" ${s.secili.length === maddeler.length ? 'checked' : ''}> Tümünü seç</label>
      <select id="sartHedef" class="input" aria-label="Taşınacak alt sistem"><option value="">Seçilenleri taşı...</option>
        ${g.gruplar.filter((y) => y.id !== x.id).map((y) => `<option value="${esc(y.id)}">${esc(y.ad)}</option>`).join('')}</select></div>
    ${maddeler.map((m) => { const a = g.atama[m.id]; return `<div class="sart-satir"><input type="checkbox" data-sart-sec="${esc(m.id)}" aria-label="Madde ${esc(m.no || m.baslik)} seç" ${s.secili.includes(m.id) ? 'checked' : ''}>
      <div class="row-main"><button class="text-link" data-act="sartMadde" data-arg="${esc(m.id)}">${esc(m.no || m.baslik)}</button> ${esc(m.metin.length > 220 ? `${m.metin.slice(0, 220)}…` : m.metin)}
        ${a.ilgili.length ? `<small>Birlikte yürütülecek: ${esc(a.ilgili.map((y) => ad[y]).join(', '))}</small>` : ''}
        ${a.belirsiz ? pill('Kontrol edin: atanamadı', 'amber') : ''}</div></div>`; }).join('')}`;
}

async function sartGrupIslem(yol, govde) {
  const belge = await busy('Kaydediliyor...', '', () => api(`/api/sartname/${encodeURIComponent(ui.sart.belge.id)}/${yol}`, govde));
  if (!belge) return false;
  Object.assign(ui.sart, { belge, secili: [] });
  render();
  return true;
}

/* ---------------------------- İşlemler ---------------------------- */
async function sartDosyaGonder(yol, f, basliklar) {
  if (f.size > 25 * 1024 * 1024) throw new ApiError(`${f.name}: dosya çok büyük (en fazla 25 MB).`);
  let res, data = null;
  try {
    res = await fetch(`/api/sartname/${yol}`, { method: 'POST', credentials: 'same-origin', body: f,
      headers: { 'Content-Type': 'application/octet-stream', 'X-Dosya-Adi': encodeURIComponent(f.name), ...basliklar } });
  } catch (_) { throw new ApiError('Sunucuya ulaşılamadı. Sunucunun çalıştığından emin olun.'); }
  try { data = await res.json(); } catch (_) { data = null; }
  if (res.status === 401) { showLogin(sessionClosedMessage(data)); throw new ApiError('Oturum kapandı.'); }
  if (!res.ok) throw new ApiError(`${f.name}: ${(data && typeof data.detail === 'string' && data.detail) || 'yüklenemedi.'}`);
  return data;
}

async function sartDosyaYukle(dosyalar) {
  const tur = ui.sart.yukTur;
  for (const f of dosyalar) {
    await busy('Şartname yükleniyor...', f.name, async () => {
      const data = await sartDosyaGonder('yukle', f, { 'X-Tur': tur });
      toast(data.madde_sayisi ? `${data.ad}: ${data.madde_sayisi} madde bulundu.` : `${data.ad}: taranmış belge, sayfaları okunuyor.`, 'success');
    });
  }
  if (ME) await sartListeYukle();
}

async function sartAra() {
  const s = ui.sart, sorgu = s.sorgu.trim();
  if (!sorgu || s.araniyor) return;
  const belgeId = s.belge ? s.belge.id : null;
  s.araniyor = true; sartCiz();
  let sonuc = null;
  try { sonuc = await api('/api/sartname/ara', { sorgu, sartname_id: belgeId }); } catch (err) { if (err.message !== 'Oturum kapandı.') toast(err.message, 'error'); }
  s.araniyor = false;
  if (sonuc && (s.belge ? s.belge.id : null) === belgeId) s.arama = sonuc;  // bu arada başka sayfaya geçildiyse sonuç gösterilmez
  sartCiz();
}

Object.assign(ACTIONS, {
  sartSec: () => sartDosyaSec(sartDosyaYukle, true),
  sartYenile: () => sartListeYukle(),
  sartAra,
  sartAramaKapat: () => { Object.assign(ui.sart, { arama: null, sorgu: '' }); render(); },
  sartAc: async (id) => {
    const belge = await busy('Şartname açılıyor...', '', () => api(`/api/sartname/${encodeURIComponent(id)}`));
    if (belge) { Object.assign(ui.sart, { belge, sekme: 'gereksinim', tur: '', suzgec: '', arama: null, sorgu: '', yonerge: '', acikGrup: null, secili: [], bolmeAcik: false, takipSuz: '', grupSuz: '', ...SART_BELGE_BOS() }); render(); window.scrollTo(0, 0); }
  },
  sartGeri: () => { Object.assign(ui.sart, { belge: null, arama: null, sorgu: '' }); render(); sartListeYukle(); },
  sartSekme: (sekme) => { Object.assign(ui.sart, { sekme, suzgec: '' }); render(); sartSekme(sekme)?.ac?.(); },
  sartTurSuz: (tur) => { ui.sart.tur = tur; render(); },
  sartMadde: (id) => {
    const m = ui.sart.belge.maddeler.find((x) => x.id === id);
    openModal(`<div class="modal-head"><h2>${m.no ? `Madde ${esc(m.no)}` : esc(m.baslik)}</h2><button class="close" data-act="closeModal" aria-label="Kapat">×</button></div>
      <div class="card-sub">${esc([m.bolum, m.no ? m.baslik : '', m.sayfa ? `s. ${m.sayfa}` : ''].filter(Boolean).join(' › '))}</div><div class="sart-metin">${esc(m.metin)}</div>`);
  },
  sartBolmeAc: () => { ui.sart.bolmeAcik = !ui.sart.bolmeAcik; render(); },
  sartGrupla: async () => { if (await sartGrupIslem('grupla', { yonerge: ui.sart.yonerge })) { Object.assign(ui.sart, { bolmeAcik: false, acikGrup: null }); render(); } },
  sartGrupAc: (id) => { Object.assign(ui.sart, { acikGrup: ui.sart.acikGrup === id ? null : id, secili: [] }); render(); },
  sartGrupDuzenle: (id) => {
    const x = ui.sart.belge.gruplama.gruplar.find((y) => y.id === id) || { id: '', ad: '', aciklama: '', yuklenici: '' };
    openModal(`<div class="modal-head"><h2>${id ? 'Alt sistemi düzenle' : 'Alt sistem ekle'}</h2><button class="close" data-act="closeModal" aria-label="Kapat">×</button></div>
      <div class="field"><label for="sartGAd">Ad</label><input id="sartGAd" maxlength="80" value="${esc(x.ad)}"></div>
      <div class="field"><label for="sartGAciklama">Kapsam</label><textarea id="sartGAciklama" rows="3" maxlength="400">${esc(x.aciklama)}</textarea></div>
      <div class="field"><label for="sartGYuklenici">Alt yüklenici (isteğe bağlı)</label><input id="sartGYuklenici" maxlength="120" value="${esc(x.yuklenici)}"></div>
      <div class="modal-foot"><button class="btn btn-outline" data-act="closeModal">Vazgeç</button><button class="btn btn-primary" data-act="sartGrupKaydet" data-arg="${esc(x.id)}">Kaydet</button></div>`);
  },
  sartGrupKaydet: async (id) => {
    if (await sartGrupIslem('grup', { id, ad: $('#sartGAd').value, aciklama: $('#sartGAciklama').value, yuklenici: $('#sartGYuklenici').value })) closeModal();
  },
  sartGrupKaldir: (id) => {
    const gruplar = ui.sart.belge.gruplama.gruplar, x = gruplar.find((y) => y.id === id);
    openModal(`<div class="modal-head"><h2>Alt sistemi kaldır</h2><button class="close" data-act="closeModal" aria-label="Kapat">×</button></div>
      <p>“${esc(x.ad)}” kaldırılır, maddeleri silinmez.</p>
      <div class="field"><label for="sartGHedef">Maddeler hangi gruba geçsin?</label><select id="sartGHedef">${gruplar.filter((y) => y.id !== id).map((y) => `<option value="${esc(y.id)}" ${y.id === 'genel' ? 'selected' : ''}>${esc(y.ad)}</option>`).join('')}</select></div>
      <div class="modal-foot"><button class="btn btn-outline" data-act="closeModal">Vazgeç</button><button class="btn btn-primary" data-act="sartGrupBirlestir" data-arg="${esc(id)}">Kaldır ve taşı</button></div>`);
  },
  sartGrupBirlestir: async (id) => { if (await sartGrupIslem('grup-birlestir', { id, hedef: $('#sartGHedef').value })) closeModal(); },
  sartDevam: async () => {
    const belge = await busy('Başlatılıyor...', '', () => api(`/api/sartname/${encodeURIComponent(ui.sart.belge.id)}/devam`, {}));
    if (belge) { ui.sart.belge = belge; render(); }
  },
  sartSil: async (id, el) => {
    if (!await confirmBox('Şartname silinsin mi?', `"${el.dataset.ad}" ve çıkarılan gereksinimleri kalıcı olarak silinecek.`, 'Sil', true)) return;
    if (await busy('Siliniyor...', '', () => api(`/api/sartname/${encodeURIComponent(id)}`, undefined, 'DELETE'))) sartListeYukle();
  },
});

document.addEventListener('input', (e) => {
  if (e.target.id === 'sartSorgu') ui.sart.sorgu = e.target.value;
  else if (e.target.id === 'sartYonerge') ui.sart.yonerge = e.target.value;
  else if (e.target.id === 'sartSuzgec') { ui.sart.suzgec = e.target.value; $('#sartIcerik').innerHTML = sartIcerikHTML(); }
});
document.addEventListener('change', (e) => {
  // Seçimden sonra odak bırakılır: açık seçim listesi varken ekran yenilenmez, seçim bitince yenilenebilmeli
  if (ui.page === 'sartname' && e.target.matches('#view select')) e.target.blur();
  if (e.target.id === 'sartTur') ui.sart.yukTur = e.target.value;
  else if (e.target.dataset.sartSec) {
    const id = e.target.dataset.sartSec;
    ui.sart.secili = e.target.checked ? [...ui.sart.secili, id] : ui.sart.secili.filter((x) => x !== id);
    $('#sartHepsi').checked = [...document.querySelectorAll('[data-sart-sec]')].every((x) => x.checked);
  } else if (e.target.id === 'sartHepsi') {
    const kutular = [...document.querySelectorAll('[data-sart-sec]')];
    kutular.forEach((x) => { x.checked = e.target.checked; });
    ui.sart.secili = e.target.checked ? kutular.map((x) => x.dataset.sartSec) : [];
  } else if (e.target.id === 'sartHedef' && e.target.value) {
    if (!ui.sart.secili.length) { toast('Önce taşınacak maddeleri işaretleyin.'); e.target.value = ''; return; }
    sartGrupIslem('madde-tasi', { maddeler: ui.sart.secili, hedef: e.target.value });
  }
  else if (e.target === sartDosya && sartDosya.files.length) {
    const dosyalar = [...sartDosya.files];
    sartDosya.value = '';  // aynı dosya yeniden seçilebilsin
    (sartDosyaIsle || sartDosyaYukle)(dosyalar);
  }
});
document.addEventListener('keydown', (e) => {
  if (e.target.id === 'sartSorgu' && e.key === 'Enter' && !e.isComposing) { e.preventDefault(); sartAra(); }
});
