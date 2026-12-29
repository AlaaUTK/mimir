/* sartname-risk.js — Risk ve çelişki taraması. sartname.js'ten sonra yüklenir. */
'use strict';

const SART_SEVIYE_RENK = { YUKSEK: 'red', ORTA: 'amber', DUSUK: '' };

function sartRiskYolu(ek = '') { return `/api/sartname/${encodeURIComponent(ui.sart.belge.id)}/risk${ek}`; }
function sartRiskKoy(sid, r) {
  const s = ui.sart;
  if (!r || s.belge?.id !== sid) return;
  s.risk = r;
  s.belge.risk_sayisi = r.bulgular.filter((b) => !b.kapali).length;
  sartCiz();
}
async function sartRiskYenile() { const sid = ui.sart.belge.id; sartRiskKoy(sid, await api(sartRiskYolu())); }
async function sartRiskIste() { try { await sartRiskYenile(); } catch (err) { if (err.message !== 'Oturum kapandı.') toast(err.message, 'error'); } }

function sartRisklerHTML(d) {
  const s = ui.sart, r = s.risk;
  if (!r) return '<div class="card empty"><span class="spinner"></span></div>';
  const ilerleme = r.ilerleme ? `<div class="card" style="margin-bottom:12px"><span class="spinner"></span> ${esc(r.ilerleme)}</div>` : '';
  if (!r.basladi && !r.ilerleme) {
    return `<div class="card empty"><h3>Risk ve çelişki taraması</h3><p>Ağır cezalar, belirsiz ifadeler, tek taraflı hükümler ve birbiriyle çelişen maddeler bulunur; idareye sorulacak sorular hazırlanır.</p>
      <button class="btn btn-primary" data-act="sartRiskTara">Taramayı başlat</button></div>`;
  }
  const acik = r.bulgular.filter((b) => !b.kapali), kapali = r.bulgular.length - acik.length, say = (f) => acik.filter(f).length;
  const chip = (k, ad, n) => (n || !k ? `<button class="chip ${s.riskSuz === k ? 'on' : ''}" data-act="sartRiskSuz" data-arg="${k}">${esc(ad)} (${n})</button>` : '');
  const liste = r.bulgular.filter((b) => (s.riskSuz === 'KAPALI' ? b.kapali : !b.kapali && (!s.riskSuz || b.seviye === s.riskSuz || b.tur === s.riskSuz)));
  return `${ilerleme}${r.hata && !r.ilerleme ? `<div class="form-error" style="margin-bottom:12px">${esc(r.hata)}</div>` : ''}
    <div class="actions" style="margin-bottom:12px">${r.hata && !r.ilerleme ? '<button class="btn btn-primary btn-sm" data-act="sartRiskTara">Devam et</button>' : ''}
      ${r.ilerleme ? '' : `<a class="btn btn-outline btn-sm" href="${sartRiskYolu('/word')}">Rapor ve soruları Word olarak indir</a><button class="btn btn-ghost btn-sm" data-act="sartRiskBastan">Baştan tara</button>`}</div>
    <div class="chips" style="margin-bottom:12px">${chip('', 'Tümü', acik.length)}${chip('CELISKI', 'Çelişki', say((b) => b.tur === 'CELISKI'))}
      ${Object.entries(s.seviyeler).map(([k, ad]) => chip(k, `${ad} önem`, say((b) => b.seviye === k))).join('')}${chip('KAPALI', 'Kapatılanlar', kapali)}</div>
    ${liste.map((b) => sartBulguHTML(d, b)).join('') || `<div class="card empty">${r.ilerleme ? 'Bulgular geldikçe burada görünecek.' : 'Bu listede bulgu yok.'}</div>`}`;
}

function sartBulguHTML(d, b) {
  const s = ui.sart, m = b.maddeler.map((id) => d.maddeler.find((x) => x.id === id));
  return `<div class="card sart-madde"><div class="card-head" style="flex-wrap:wrap"><div class="chips">${pill(s.riskTurleri[b.tur], b.tur === 'CELISKI' ? 'red' : 'blue')} ${pill(`${s.seviyeler[b.seviye]} önem`, SART_SEVIYE_RENK[b.seviye])}
      ${b.dogrulandi ? '' : pill('Kontrol edin: metinde olmayan bilgi içerebilir', 'amber')}</div>
      <button class="btn btn-ghost btn-sm" data-act="sartRiskKapat" data-arg="${esc(b.id)}" data-kapali="${b.kapali ? '' : '1'}">${b.kapali ? 'Yeniden aç' : 'Kapat'}</button></div>
    <p style="margin:0 0 8px">${esc(b.aciklama)}</p>
    ${b.alintilar.map((a, i) => `<div class="sart-alinti"><button class="text-link" data-act="sartMadde" data-arg="${esc(m[i].id)}">Madde ${esc(m[i].no || m[i].baslik)}</button> “${esc(a)}”</div>`).join('')}
    ${b.soru ? `<div class="sart-soru"><b>İdareye sorulabilir:</b> ${esc(b.soru)}</div>` : ''}</div>`;
}

SART_SEKMELER.push({ id: 'risk', ad: 'Riskler', sayi: (d) => d.risk_sayisi, ciz: sartRisklerHTML, ac: sartRiskIste, yenile: sartRiskYenile, suruyor: () => !!ui.sart.risk?.ilerleme });

async function sartRiskIslem(baslik, yol, govde) {
  const sid = ui.sart.belge.id;
  sartRiskKoy(sid, await busy(baslik, '', () => api(yol, govde)));
}
Object.assign(ACTIONS, {
  sartRiskTara: () => sartRiskIslem('Tarama başlatılıyor...', sartRiskYolu('/tara'), {}),
  sartRiskBastan: async () => {
    if (await confirmBox('Baştan taransın mı?', 'Şimdiki bulgular ve kapattıklarınız silinir, şartname yeniden taranır.', 'Baştan tara', true)) sartRiskIslem('Tarama başlatılıyor...', sartRiskYolu('/tara'), { bastan: true });
  },
  sartRiskSuz: (k) => { ui.sart.riskSuz = k; render(); },
  sartRiskKapat: (id, el) => sartRiskIslem('Kaydediliyor...', sartRiskYolu(`/${encodeURIComponent(id)}/kapat`), { kapali: !!el.dataset.kapali }),
});
