/* sartname-teklif.js — Alt yüklenici teklifleri: yükleme, gereksinimlerle karşılaştırma, takibe aktarma.
   sartname.js'ten sonra yüklenir. */
'use strict';

const SART_TEKLIF_RENK = { KARSILIYOR: 'green', KISMEN: 'amber', KARSILAMIYOR: 'red', BELIRTILMEMIS: '' };

async function sartTeklifYenile() {
  const s = ui.sart, sid = s.belge.id, tid = s.teklif?.id, yol = `/api/sartname/${encodeURIComponent(sid)}/teklif`;
  const [liste, teklif] = await Promise.all([api(yol), tid ? api(`${yol}/${tid}`) : null]);
  if (s.belge?.id !== sid) return;
  s.teklifler = liste.teklifler;
  s.belge.teklif_sayisi = liste.teklifler.length;
  if (tid && s.teklif?.id === tid) s.teklif = teklif;
  sartCiz();
}
async function sartTeklifIste() { try { await sartTeklifYenile(); } catch (err) { if (err.message !== 'Oturum kapandı.') toast(err.message, 'error'); } }

function sartTeklifSayac(t) {
  return Object.entries(ui.sart.teklifDurumlari).filter(([k]) => t.sayac[k]).map(([k, ad]) => pill(`${ad}: ${t.sayac[k]}`, SART_TEKLIF_RENK[k])).join(' ');
}
function sartTeklifDurum(t) {
  if (t.ilerleme) return pill(t.ilerleme, 'amber');
  return t.durum === 'YARIM' ? pill(`Yarım kaldı · ${t.toplam - Object.values(t.sayac).reduce((a, b) => a + b, 0)} eksik`, 'red') : '';
}

function sartTekliflerHTML(d) {
  const s = ui.sart;
  if (s.teklifler === null) return '<div class="card empty"><span class="spinner"></span></div>';
  if (s.teklif) return sartTeklifHTML(d, s.teklif);
  const satirlar = s.teklifler.map((t) => `<div class="list-row"><div class="row-main"><strong>${esc(t.firma)}</strong><small>${esc(t.kapsam)} · ${t.toplam} gereksinim · ${esc(t.dosya)}</small>
      <div class="chips" style="margin-top:6px">${sartTeklifSayac(t)} ${sartTeklifDurum(t)}</div></div>
    <div class="actions"><button class="btn btn-outline btn-sm" data-act="sartTeklifAc" data-arg="${esc(t.id)}">Aç</button>
      <button class="btn btn-ghost btn-sm" data-act="sartTeklifSil" data-arg="${esc(t.id)}" data-ad="${esc(t.firma)}" aria-label="${esc(t.firma)} teklifini sil">Sil</button></div></div>`).join('');
  return `<div class="actions" style="margin-bottom:14px"><button class="btn btn-primary" data-act="sartTeklifForm">Teklif yükle</button>
      ${s.teklifler.length > 1 ? `<a class="btn btn-outline" href="/api/sartname/${encodeURIComponent(d.id)}/teklif/excel">Teklifleri Excel'de karşılaştır</a>` : ''}</div>
    <div class="card">${satirlar || '<div class="empty"><h3>Henüz teklif yok</h3><p>Alt yüklenicinin teklifini yükleyin; şartnamenin istedikleriyle tek tek karşılaştırılsın. Metin, işlenmek üzere Evren yapay zekâ servisine gönderilir.</p></div>'}</div>`;
}

function sartTeklifHTML(d, t) {
  const s = ui.sart, maddeler = Object.fromEntries(d.maddeler.map((m) => [m.id, m])), kapsam = new Set(t.gereksinimler);
  const rows = d.gereksinimler.filter((g) => kapsam.has(g.id)).filter((g) => {
    const r = t.sonuclar[g.id];
    return !s.teklifSuz || (s.teklifSuz === 'KONTROL' ? r && !r.dogrulandi : r?.durum === s.teklifSuz);
  });
  const chip = (k, ad) => `<button class="chip ${s.teklifSuz === k ? 'on' : ''}" data-act="sartTeklifSuz" data-arg="${k}">${esc(ad)}</button>`;
  return `<div class="card" style="margin-bottom:12px"><button class="text-link" data-act="sartTeklifGeri">← Teklifler</button>
      <div class="card-head" style="margin:6px 0 8px;flex-wrap:wrap"><div class="row-main" style="min-width:min(240px,100%)"><h3>${esc(t.firma)}</h3><div class="card-sub">${esc(t.kapsam)} · ${esc(t.dosya)}</div></div>
      <div class="actions">${sartTeklifDurum(t)}${t.durum === 'YARIM' ? '<button class="btn btn-primary btn-sm" data-act="sartTeklifDevam">Devam et</button>' : ''}
        ${Object.keys(t.sonuclar).length && !t.ilerleme ? `<button class="btn btn-outline btn-sm" data-act="sartTeklifAktar">Uygunluk takibine aktar</button>
        <a class="btn btn-outline btn-sm" href="/api/sartname/${encodeURIComponent(d.id)}/teklif/${encodeURIComponent(t.id)}/excel">Excel olarak indir</a>` : ''}</div></div>
      ${t.hata ? `<div class="form-error">${esc(t.hata)}</div>` : ''}
      <div class="chips">${chip('', `Tümü (${t.toplam})`)}${Object.entries(s.teklifDurumlari).filter(([k]) => t.sayac[k]).map(([k, ad]) => chip(k, `${ad} (${t.sayac[k]})`)).join('')}${t.kontrol ? chip('KONTROL', `Kontrol edilecek (${t.kontrol})`) : ''}</div></div>
    ${rows.length ? `<div class="card sart-tablo sart-tekliftablo"><table class="admin-table"><thead><tr><th>Madde</th><th>Şartname istiyor</th><th>Sonuç</th><th>Teklifte yazan</th></tr></thead><tbody>
      ${rows.map((g) => { const m = maddeler[g.madde_id], r = t.sonuclar[g.id]; return `<tr><td><button class="text-link" data-act="sartMadde" data-arg="${esc(m.id)}">${esc(m.no || m.baslik)}</button></td><td>${esc(g.ozet)}</td>
        ${r ? `<td>${pill(s.teklifDurumlari[r.durum], SART_TEKLIF_RENK[r.durum])}</td><td>${esc(r.aciklama)}${r.alinti ? `<div class="sart-alinti">“${esc(r.alinti)}”${r.yer || r.sayfa ? ` — ${esc([r.yer, r.sayfa ? `s. ${r.sayfa}` : ''].filter(Boolean).join(', '))}` : ''}</div>` : ''}
          ${r.dogrulandi ? '' : pill('Kontrol edin: teklif metniyle eşleşmedi', 'amber')}</td>` : `<td>${pill('Bekliyor')}</td><td></td>`}</tr>`; }).join('')}
      </tbody></table></div>` : '<div class="card empty">Bu süzgece uyan gereksinim yok.</div>'}`;
}

SART_SEKMELER.push({
  id: 'teklif', ad: 'Teklifler', sayi: (d) => d.teklif_sayisi, ciz: sartTekliflerHTML, ac: sartTeklifIste, yenile: sartTeklifYenile,
  suruyor: () => (ui.sart.teklifler || []).some((t) => t.ilerleme),
});

Object.assign(ACTIONS, {
  sartTeklifForm: () => {
    const d = ui.sart.belge, gruplar = d.gruplama.gruplar.filter((x) => x.id !== 'genel');
    if (d.durum !== 'HAZIR') { toast('Önce şartnamenin gereksinimleri tamamlanmalı.'); return; }
    openModal(`<div class="modal-head"><h2>Teklif yükle</h2><button class="close" data-act="closeModal" aria-label="Kapat">×</button></div>
      <div class="field"><label for="sartTkFirma">Firma adı (boş bırakırsanız dosya adı kullanılır)</label><input id="sartTkFirma" maxlength="120"></div>
      <div class="field"><label for="sartTkGrup">Hangi işe teklif verdi?</label><select id="sartTkGrup"><option value="">Bütün şartname</option>${sartSecenekler(gruplar.map((x) => [x.id, x.ad]), '')}</select>
        ${gruplar.length ? '' : '<small class="field-hint">Yalnızca bir iş koluna gelen teklif için önce Alt sistemler sekmesinden şartnameyi bölün.</small>'}</div>
      ${gruplar.length ? '<label class="sart-onay"><input type="checkbox" id="sartTkGenel"> Genel hükümleri de kontrol et (ödeme, ceza, garanti...)</label>' : ''}
      <div class="modal-foot"><button class="btn btn-outline" data-act="closeModal">Vazgeç</button><button class="btn btn-primary" data-act="sartTeklifSec">Dosya seç ve yükle</button></div>`);
  },
  sartTeklifSec: () => {
    const b = { 'X-Firma': encodeURIComponent($('#sartTkFirma').value.trim()), 'X-Grup': $('#sartTkGrup').value, 'X-Genel': $('#sartTkGenel')?.checked ? '1' : '' };
    const sid = ui.sart.belge.id;
    sartDosyaSec(async ([f]) => {
      const t = await busy('Teklif yükleniyor...', f.name, () => sartDosyaGonder(`${encodeURIComponent(sid)}/teklif/yukle`, f, b));
      if (!t) return;
      closeModal();
      if (ui.sart.belge?.id === sid) { ui.sart.teklif = { ...t, sonuclar: {}, gereksinimler: [] }; sartTeklifIste(); }
    });
  },
  sartTeklifAc: async (id) => {
    const t = await busy('Teklif açılıyor...', '', () => api(`/api/sartname/${encodeURIComponent(ui.sart.belge.id)}/teklif/${encodeURIComponent(id)}`));
    if (t) { Object.assign(ui.sart, { teklif: t, teklifSuz: '' }); render(); }
  },
  sartTeklifGeri: () => { Object.assign(ui.sart, { teklif: null, teklifSuz: '' }); render(); sartTeklifIste(); },
  sartTeklifSuz: (k) => { ui.sart.teklifSuz = k; render(); },
  sartTeklifDevam: async () => {
    const s = ui.sart, t = await busy('Başlatılıyor...', '', () => api(`/api/sartname/${encodeURIComponent(s.belge.id)}/teklif/${encodeURIComponent(s.teklif.id)}/devam`, {}));
    if (t) { s.teklif = t; sartTeklifIste(); }
  },
  sartTeklifAktar: async () => {
    const s = ui.sart;
    if (!await confirmBox('Uygunluk takibine aktarılsın mı?', 'Henüz değerlendirmediğiniz gereksinimler teklif sonucuna göre işaretlenir. Teklifte bulunamayanlar ve kontrol edilecekler "Sorulacak" olur. Elle işaretledikleriniz değişmez.', 'Aktar')) return;
    const r = await busy('Aktarılıyor...', '', () => api(`/api/sartname/${encodeURIComponent(s.belge.id)}/teklif/${encodeURIComponent(s.teklif.id)}/aktar`, {}));
    if (r) { s.belge.takip = r.takip; toast(`${r.aktarilan} gereksinim işaretlendi.`, 'success'); render(); }
  },
  sartTeklifSil: async (id, el) => {
    if (!await confirmBox('Teklif silinsin mi?', `"${el.dataset.ad}" teklifi ve karşılaştırma sonucu kalıcı olarak silinecek.`, 'Sil', true)) return;
    if (await busy('Siliniyor...', '', () => api(`/api/sartname/${encodeURIComponent(ui.sart.belge.id)}/teklif/${encodeURIComponent(id)}`, undefined, 'DELETE'))) sartTeklifIste();
  },
});
