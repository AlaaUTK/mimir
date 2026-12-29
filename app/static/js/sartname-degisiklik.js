/* sartname-degisiklik.js — Yeni sürüm ve zeyilname karşılaştırma. sartname.js'ten sonra yüklenir. */
'use strict';

const SART_FARK_RENK = { DEGISTI: 'amber', EKLENDI: 'green', CIKARILDI: 'red', TASINDI: 'blue' };

function sartDegYolu(ek = '') { return `/api/sartname/${encodeURIComponent(ui.sart.belge.id)}/degisiklik${ek}`; }
async function sartDegYenile() {
  const s = ui.sart, sid = s.belge.id, did = s.degisiklik?.id;
  const [liste, kayit] = await Promise.all([api(sartDegYolu()), did ? api(sartDegYolu(`/${did}`)) : null]);
  if (s.belge?.id !== sid) return;
  s.degisiklikler = liste.degisiklikler;
  s.belge.degisiklik_sayisi = liste.degisiklikler.length;
  if (did && s.degisiklik?.id === did) sartDegKoy(kayit);
  sartCiz();
}
// Zeyilnamede doğrulanan değişiklikler seçili gelir; kullanıcı seçimi değiştirebilir
function sartDegKoy(k) {
  const s = ui.sart;
  if (s.degisiklik?.id !== k.id || !s.degisiklik.hazir) s.degSecili = k.farklar.filter((f) => f.dogrulandi).map((f) => f.id);
  s.degisiklik = k;
}
async function sartDegIste() { try { await sartDegYenile(); } catch (err) { if (err.message !== 'Oturum kapandı.') toast(err.message, 'error'); } }

function sartFarkSayac(k) { return Object.entries(ui.sart.farkTurleri).filter(([t]) => k.sayac[t]).map(([t, ad]) => pill(`${ad}: ${k.sayac[t]}`, SART_FARK_RENK[t])).join(' '); }

function sartDegisikliklerHTML(d) {
  const s = ui.sart;
  if (s.degisiklikler === null) return '<div class="card empty"><span class="spinner"></span></div>';
  if (s.degisiklik) return sartDegisiklikHTML(d, s.degisiklik);
  const satirlar = s.degisiklikler.map((k) => `<div class="list-row"><div class="row-main"><strong>${esc(k.dosya)}</strong><small>${k.bicim === 'tam' ? 'Yeni sürümün tamamı' : 'Zeyilname'} · ${esc(new Date(k.yuklenme).toLocaleDateString('tr-TR'))}</small>
      <div class="chips" style="margin-top:6px">${sartFarkSayac(k)}${k.ilerleme ? pill(k.ilerleme, 'amber') : k.hata ? pill('Okunamadı', 'red') : ''}</div></div>
    <div class="actions"><button class="btn btn-outline btn-sm" data-act="sartDegAc" data-arg="${esc(k.id)}">Aç</button>
      <button class="btn btn-ghost btn-sm" data-act="sartDegSil" data-arg="${esc(k.id)}" data-ad="${esc(k.dosya)}" aria-label="${esc(k.dosya)} karşılaştırmasını sil">Sil</button></div></div>`).join('');
  return `<div class="actions" style="margin-bottom:14px"><button class="btn btn-primary" data-act="sartDegYukle" data-arg="zeyilname">Zeyilname yükle</button>
      <button class="btn btn-outline" data-act="sartDegYukle" data-arg="tam">Yeni sürümün tamamını yükle</button></div>
    ${d.onceki_surum ? `<p class="field-hint" style="margin-bottom:12px">Bu sürüm “${esc(d.onceki_surum.ad)}” şartnamesinden oluşturuldu.</p>` : ''}
    <div class="card">${satirlar || '<div class="empty"><h3>Henüz karşılaştırma yok</h3><p>İdare zeyilname yayımladıysa ya da şartnamenin yeni sürümü geldiyse yükleyin. Hangi maddenin değiştiğini ve hangi alt sistemi etkilediğini görürsünüz. Zeyilname metni, işlenmek üzere Evren yapay zekâ servisine gönderilir.</p></div>'}</div>`;
}

function sartFarkMetni(f) {
  if (f.fark.length) return f.fark.map(([t, m]) => (t === '-' ? `<del>${esc(m)}</del>` : t === '+' ? `<ins>${esc(m)}</ins>` : esc(m))).join('');
  if (f.tur === 'EKLENDI') return `<ins>${esc(f.yeni_metin)}</ins>`;
  if (f.tur === 'CIKARILDI') return `<del>${esc(f.eski_metin)}</del>`;
  return esc(f.yeni_metin || f.eski_metin);
}

function sartDegisiklikHTML(d, k) {
  const s = ui.sart, zeyil = k.bicim === 'zeyilname', gruplar = [...new Set(k.farklar.filter((f) => f.tur !== 'TASINDI' && f.alt_sistem).map((f) => f.alt_sistem + (f.yuklenici ? ` (${f.yuklenici})` : '')))];
  const n = zeyil ? s.degSecili.length : k.farklar.length;
  const bas = `<div class="card" style="margin-bottom:12px"><button class="text-link" data-act="sartDegGeri">← Karşılaştırmalar</button>
      <div class="card-head" style="margin:6px 0 8px;flex-wrap:wrap"><div class="row-main" style="min-width:min(240px,100%)"><h3>${esc(k.dosya)}</h3></div>
      <div class="actions">${k.hazir ? `${n ? '<button class="btn btn-primary btn-sm" data-act="sartDegUygula">Yeni sürüm oluştur</button>' : ''}
        <a class="btn btn-outline btn-sm" href="${sartDegYolu(`/${encodeURIComponent(k.id)}/excel`)}">Excel olarak indir</a>` : k.ilerleme ? '' : '<button class="btn btn-primary btn-sm" data-act="sartDegDevam">Yeniden dene</button>'}</div></div>
      <div class="chips">${sartFarkSayac(k)}</div>${gruplar.length ? `<p style="margin:10px 0 0"><b>Etkilenen alt sistemler:</b> ${esc(gruplar.join(', '))}</p>` : ''}
      ${k.hata ? `<div class="form-error">${esc(k.hata)}</div>` : ''}</div>`;
  if (!k.hazir) return `${bas}${k.ilerleme ? `<div class="card empty"><span class="spinner"></span><p>${esc(k.ilerleme)}</p></div>` : ''}`;
  return bas + (k.farklar.map((f) => `<div class="card sart-madde"><div class="card-head" style="flex-wrap:wrap"><div class="chips">
        ${zeyil ? `<input type="checkbox" data-sart-fark="${esc(f.id)}" aria-label="Madde ${esc(f.yeni_no || f.eski_no)} değişikliğini uygula" ${s.degSecili.includes(f.id) ? 'checked' : ''}>` : ''}
        <b>Madde ${esc(f.eski_no && f.yeni_no && f.eski_no !== f.yeni_no ? `${f.eski_no} → ${f.yeni_no}` : f.yeni_no || f.eski_no)}</b> ${pill(s.farkTurleri[f.tur], SART_FARK_RENK[f.tur])}${f.alt_sistem ? ` ${pill(f.alt_sistem)}` : ''}</div></div>
      ${f.baslik ? `<div class="card-sub">${esc(f.baslik)}</div>` : ''}<div class="sart-metin sart-fark">${sartFarkMetni(f)}</div>
      ${f.uyari ? `<p style="margin:8px 0 0">${pill('Kontrol edin', 'amber')} ${esc(f.uyari)}</p>` : ''}
      ${f.tur !== 'TASINDI' && f.gereksinim ? `<p class="card-sub" style="margin:8px 0 0">${f.gereksinim} gereksinimi etkiliyor${f.degerlendirilmis ? `; ${f.degerlendirilmis} tanesini daha önce değerlendirmiştiniz, yeniden bakın` : ''}.</p>` : ''}</div>`).join('')
    || '<div class="card empty">İki sürüm arasında fark bulunamadı.</div>');
}

SART_SEKMELER.push({ id: 'degisiklik', ad: 'Değişiklikler', sayi: (d) => d.degisiklik_sayisi, ciz: sartDegisikliklerHTML, ac: sartDegIste, yenile: sartDegYenile,
  suruyor: () => (ui.sart.degisiklikler || []).some((k) => k.ilerleme) || !!ui.sart.degisiklik?.ilerleme });

Object.assign(ACTIONS, {
  sartDegYukle: (bicim) => {
    const sid = ui.sart.belge.id;
    sartDosyaSec(async ([f]) => {
      const k = await busy('Belge karşılaştırılıyor...', f.name, () => sartDosyaGonder(`${encodeURIComponent(sid)}/degisiklik/yukle`, f, { 'X-Bicim': bicim }));
      if (k && ui.sart.belge?.id === sid) { ui.sart.degisiklik = null; sartDegKoy(k); sartDegIste(); }
    });
  },
  sartDegAc: async (id) => {
    const k = await busy('Karşılaştırma açılıyor...', '', () => api(sartDegYolu(`/${encodeURIComponent(id)}`)));
    if (k) { ui.sart.degisiklik = null; sartDegKoy(k); render(); }
  },
  sartDegGeri: () => { ui.sart.degisiklik = null; render(); sartDegIste(); },
  sartDegDevam: async () => {
    const k = await busy('Başlatılıyor...', '', () => api(sartDegYolu(`/${encodeURIComponent(ui.sart.degisiklik.id)}/devam`), {}));
    if (k) { sartDegKoy(k); sartDegIste(); }
  },
  sartDegUygula: async () => {
    const s = ui.sart, k = s.degisiklik;
    if (!await confirmBox('Yeni sürüm oluşturulsun mu?', `${k.bicim === 'zeyilname' ? `Seçili ${s.degSecili.length} değişiklik uygulanır. ` : ''}Şimdiki şartname olduğu gibi kalır, yeni sürüm listeye eklenir. Değişmeyen maddelerin gereksinimleri, uygunluk durumları ve alt sistemleri yeni sürüme taşınır.`, 'Yeni sürüm oluştur')) return;
    const belge = await busy('Yeni sürüm oluşturuluyor...', '', () => api(sartDegYolu(`/${encodeURIComponent(k.id)}/uygula`), { farklar: k.bicim === 'zeyilname' ? s.degSecili : null }));
    if (belge) { toast('Yeni sürüm oluşturuldu. Değişen maddelerin gereksinimleri çıkarılıyor.', 'success'); await ACTIONS.sartAc(belge.id); }
  },
  sartDegSil: async (id, el) => {
    if (!await confirmBox('Karşılaştırma silinsin mi?', `"${el.dataset.ad}" karşılaştırması kalıcı olarak silinecek. Oluşturduğunuz yeni sürüm silinmez.`, 'Sil', true)) return;
    if (await busy('Siliniyor...', '', () => api(sartDegYolu(`/${encodeURIComponent(id)}`), undefined, 'DELETE'))) sartDegIste();
  },
});

document.addEventListener('change', (e) => {
  const id = e.target.dataset.sartFark;
  if (!id) return;
  ui.sart.degSecili = e.target.checked ? [...ui.sart.degSecili, id] : ui.sart.degSecili.filter((x) => x !== id);
  render();
});
