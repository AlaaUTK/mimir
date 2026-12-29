/* sartname-takip.js — Uygunluk takibi: gereksinim başına durum, sorumlu ve not.
   Gereksinimler sekmesinin parçalarıdır; sartname.js'ten sonra yüklenir. */
'use strict';

const SART_TAKIP_RENK = { KARSILIYOR: 'green', KISMEN: 'amber', KARSILAMIYOR: 'red', SORULACAK: 'blue' };

function sartSecenekler(kayitlar, secili) {
  return kayitlar.map(([k, ad]) => `<option value="${esc(k)}" ${k === secili ? 'selected' : ''}>${esc(ad)}</option>`).join('');
}

/* Özet çubuğu, süzgeçler ve toplu işaretleme */
function sartTakipHTML(d) {
  const s = ui.sart, sayac = {};
  if (!d.gereksinimler.length) return '';
  d.gereksinimler.forEach((g) => { const k = d.takip[g.id]?.durum || 'BOS'; sayac[k] = (sayac[k] || 0) + 1; });
  const toplam = d.gereksinimler.length, biten = toplam - (sayac.BOS || 0);
  const durumlar = [...Object.entries(s.takipDurumlari), ['BOS', 'Değerlendirilmedi']];
  return `<div class="sart-takip"><div class="sart-cubuk" role="img" aria-label="${biten}/${toplam} gereksinim değerlendirildi">
      ${durumlar.filter(([k]) => sayac[k]).map(([k, ad]) => `<i class="${SART_TAKIP_RENK[k] || 'bos'}" style="flex:${sayac[k]}" title="${esc(ad)}: ${sayac[k]}"></i>`).join('')}</div>
    <div class="sart-takip-alt"><span><b>${biten}/${toplam}</b> değerlendirildi${Object.entries(s.takipDurumlari).filter(([k]) => sayac[k]).map(([k, ad]) => ` · ${esc(ad)}: ${sayac[k]}`).join('')}</span>
      <div class="actions"><select id="sartTakipSuz" class="input" aria-label="Uygunluğa göre süz">${sartSecenekler([['', 'Bütün durumlar'], ...durumlar], s.takipSuz)}</select>
        ${d.gruplama.gruplar.length ? `<select id="sartGrupSuz" class="input" aria-label="Alt sisteme göre süz">${sartSecenekler([['', 'Bütün alt sistemler'], ...d.gruplama.gruplar.map((x) => [x.id, x.ad])], s.grupSuz)}</select>` : ''}
        <button class="btn btn-outline btn-sm" data-act="sartTopluAc">Listelenenleri işaretle</button>
        <a class="btn btn-outline btn-sm" href="/api/sartname/${encodeURIComponent(d.id)}/takip/excel">Excel olarak indir</a></div></div></div>`;
}

function sartTakipHucre(d, g) {
  const t = d.takip[g.id] || { durum: '', sorumlu: '', not: '' };
  return `<td class="sart-uygunluk"><select class="input ${SART_TAKIP_RENK[t.durum] || ''}" data-sart-takip="${esc(g.id)}" aria-label="Uygunluk durumu">${sartSecenekler([['', 'Değerlendirilmedi'], ...Object.entries(ui.sart.takipDurumlari)], t.durum)}</select>
    ${t.sorumlu ? `<small>Sorumlu: ${esc(t.sorumlu)}</small>` : ''}${t.not ? `<small>${esc(t.not)}</small>` : ''}
    <button class="text-link" data-act="sartNotAc" data-arg="${esc(g.id)}">${t.sorumlu || t.not ? 'Düzenle' : 'Sorumlu / not ekle'}</button></td>`;
}

async function sartTakipKaydet(govde, sessiz) {
  const id = ui.sart.belge.id;
  const istek = () => api(`/api/sartname/${encodeURIComponent(id)}/takip`, govde);
  let r = null;
  if (sessiz) { try { r = await istek(); } catch (err) { if (err.message !== 'Oturum kapandı.') toast(err.message, 'error'); } } else r = await busy('Kaydediliyor...', '', istek);
  if (ui.sart.belge?.id === id) { if (r) ui.sart.belge.takip = r.takip; sartCiz(); }
  return !!r;
}

Object.assign(ACTIONS, {
  sartNotAc: (id) => {
    const d = ui.sart.belge, g = d.gereksinimler.find((x) => x.id === id), t = d.takip[id] || { sorumlu: '', not: '' };
    openModal(`<div class="modal-head"><h2>Sorumlu ve not</h2><button class="close" data-act="closeModal" aria-label="Kapat">×</button></div>
      <p>${esc(g.ozet)}</p><div class="field"><label for="sartTSorumlu">Sorumlu</label><input id="sartTSorumlu" maxlength="120" value="${esc(t.sorumlu)}"></div>
      <div class="field"><label for="sartTNot">Not</label><textarea id="sartTNot" rows="4" maxlength="1000">${esc(t.not)}</textarea></div>
      <div class="modal-foot"><button class="btn btn-outline" data-act="closeModal">Vazgeç</button><button class="btn btn-primary" data-act="sartNotKaydet" data-arg="${esc(id)}">Kaydet</button></div>`);
  },
  sartNotKaydet: async (id) => {
    if (await sartTakipKaydet({ idler: [id], sorumlu: $('#sartTSorumlu').value, aciklama: $('#sartTNot').value })) closeModal();
  },
  sartTopluAc: () => {
    const n = sartGerSuzulmus().length;
    if (!n) { toast('Listede gereksinim yok.'); return; }
    openModal(`<div class="modal-head"><h2>${n} gereksinimi işaretle</h2><button class="close" data-act="closeModal" aria-label="Kapat">×</button></div>
      <p>Şu an listede görünen ${n} gereksinimin hepsine uygulanır.</p>
      <div class="field"><label for="sartTopluDurum">Durum</label><select id="sartTopluDurum">${sartSecenekler([['-', 'Değiştirme'], ['', 'Değerlendirilmedi'], ...Object.entries(ui.sart.takipDurumlari)], '-')}</select></div>
      <div class="field"><label for="sartTopluSorumlu">Sorumlu (boş bırakırsanız değişmez)</label><input id="sartTopluSorumlu" maxlength="120"></div>
      <div class="modal-foot"><button class="btn btn-outline" data-act="closeModal">Vazgeç</button><button class="btn btn-primary" data-act="sartTopluKaydet">Uygula</button></div>`);
  },
  sartTopluKaydet: async () => {
    const durum = $('#sartTopluDurum').value, sorumlu = $('#sartTopluSorumlu').value.trim();
    if (durum === '-' && !sorumlu) { toast('Durum seçin ya da sorumlu yazın.'); return; }
    const govde = { idler: sartGerSuzulmus().map((g) => g.id) };
    if (durum !== '-') govde.durum = durum;
    if (sorumlu) govde.sorumlu = sorumlu;
    if (await sartTakipKaydet(govde)) closeModal();
  },
});

document.addEventListener('change', (e) => {
  if (e.target.dataset.sartTakip) sartTakipKaydet({ idler: [e.target.dataset.sartTakip], durum: e.target.value }, true);
  else if (e.target.id === 'sartTakipSuz') { ui.sart.takipSuz = e.target.value; render(); }
  else if (e.target.id === 'sartGrupSuz') { ui.sart.grupSuz = e.target.value; render(); }
});
