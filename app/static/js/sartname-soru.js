/* sartname-soru.js — Şartnameye soru sorma. sartname.js'ten sonra yüklenir. */
'use strict';

function sartSoruYolu() { return `/api/sartname/${encodeURIComponent(ui.sart.belge.id)}/soru`; }
function sartSoruKoy(sid, r) { if (r && ui.sart.belge?.id === sid) { ui.sart.sorular = r; sartCiz(); } }
async function sartSoruYenile() { const sid = ui.sart.belge.id; sartSoruKoy(sid, await api(sartSoruYolu())); }
async function sartSoruIste() { try { await sartSoruYenile(); } catch (err) { if (err.message !== 'Oturum kapandı.') toast(err.message, 'error'); } }

function sartSorularHTML(d) {
  const s = ui.sart, r = s.sorular;
  if (!r) return '<div class="card empty"><span class="spinner"></span></div>';
  const ornek = ['Toplam iş süresi ne kadar?', 'Gecikme cezası nasıl hesaplanıyor?', 'Hangi belgeler isteniyor?'];
  return `<div class="card" style="margin-bottom:12px"><label for="sartSoru"><b>Şartnameye sorun</b></label>
      <textarea id="sartSoru" class="input" rows="2" maxlength="1000" style="margin:8px 0" placeholder="Örn. Garanti süresi kaç yıl, ne zaman başlıyor?">${esc(s.soru)}</textarea>
      <div class="actions"><button class="btn btn-primary" data-act="sartSoruSor" ${r.ilerleme ? 'disabled' : ''}>Sor</button>
        ${r.sorular.length ? '<button class="btn btn-ghost" data-act="sartSoruTemizle">Geçmişi temizle</button>' : ornek.map((o) => `<button class="chip" data-act="sartSoruOrnek">${esc(o)}</button>`).join('')}</div></div>
    ${r.ilerleme ? `<div class="card" style="margin-bottom:12px"><span class="spinner"></span> ${esc(r.ilerleme)}</div>` : ''}
    ${r.sorular.map((x) => sartCevapHTML(d, x)).join('')}`;
}

function sartCevapHTML(d, x) {
  const maddeler = Object.fromEntries(d.maddeler.map((m) => [m.id, m]));
  const dugme = (id) => (maddeler[id] ? `<button class="text-link" data-act="sartMadde" data-arg="${esc(id)}">Madde ${esc(maddeler[id].no || maddeler[id].baslik)}</button>` : '');
  // Metin önce kaçışlanır; ardından yalnızca [m12] biçimindeki etiketler madde düğmesine çevrilir
  const cevap = nl2br(x.cevap).replace(/\[(m\d+)\]/g, (_, id) => dugme(id));
  return `<div class="card sart-madde"><h3>${esc(x.soru)}</h3>
    ${x.hata ? `<div class="form-error">${esc(x.hata)}</div>` : `<div class="sart-cevap">${cevap}</div>
      ${x.dogrulandi ? '' : `<p style="margin:8px 0 0">${pill('Kontrol edin: cevap maddelerle tam eşleşmedi', 'amber')}</p>`}
      ${x.kaynaklar.filter((k) => k.alinti).map((k) => `<div class="sart-alinti">${dugme(k.madde_id)} “${esc(k.alinti)}”</div>`).join('')}`}</div>`;
}

SART_SEKMELER.push({ id: 'soru', ad: 'Soru sor', ciz: sartSorularHTML, ac: sartSoruIste, yenile: sartSoruYenile, suruyor: () => !!ui.sart.sorular?.ilerleme });

async function sartSoruGonder(metin) {
  const s = ui.sart, soru = metin.trim(), sid = s.belge.id;
  if (!soru) { toast('Lütfen bir soru yazın.'); return; }
  if (s.sorular?.ilerleme) return;
  const r = await busy('Soru gönderiliyor...', '', () => api(sartSoruYolu(), { soru }));
  if (r) { s.soru = ''; sartSoruKoy(sid, r); }
}
Object.assign(ACTIONS, {
  sartSoruSor: () => sartSoruGonder(ui.sart.soru),
  sartSoruOrnek: (_, el) => sartSoruGonder(el.textContent),
  sartSoruTemizle: async () => {
    if (!await confirmBox('Geçmiş temizlensin mi?', 'Bu şartnameye sorduğunuz sorular ve cevapları kalıcı olarak silinecek.', 'Temizle', true)) return;
    const sid = ui.sart.belge.id;
    sartSoruKoy(sid, await busy('Temizleniyor...', '', () => api(sartSoruYolu(), undefined, 'DELETE')));
  },
});
document.addEventListener('input', (e) => { if (e.target.id === 'sartSoru') ui.sart.soru = e.target.value; });
document.addEventListener('keydown', (e) => {
  if (e.target.id === 'sartSoru' && e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); sartSoruGonder(ui.sart.soru); }
});
