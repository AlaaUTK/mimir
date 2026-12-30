/* dilekce.js — Dilekçe Yardımcısı: konu seçimi, sorular, taslak düzenleme ve Word / PDF.
   Ortak durum ve yardımcılar core.js'tedir; yükleme sırası index.html'dedir. */
'use strict';

const DIL_DUZEYLER = ['Ön lisans', 'Lisans', 'Yüksek lisans', 'Doktora', 'Hazırlık'];
const DIL_DURUM = { TASLAK: ['Taslak', ''], VERILDI: ['Okula verildi', 'blue'], SONUCLANDI: ['Sonuçlandı', 'green'] };
const DIL_MAKAM = {
  okul: ['Okulun belirlediği makam', 'green'], mevzuat: ['Mevzuatta geçen makam', 'green'],
  tahmin: ['Tahmin: vermeden önce öğrenci işlerine sorun', 'amber'],
};
function dilBos() { return { veri: null, yukleniyor: false, hata: '', konu: null, cevaplar: {}, acik: null, yonerge: '' }; }
ui.dil = dilBos();

async function dilYukle() {
  if (ui.dil.yukleniyor) return;
  ui.dil.yukleniyor = true;
  try { ui.dil.veri = await api('/api/dilekce'); ui.dil.hata = ''; } catch (e) { ui.dil.hata = e.message; }
  ui.dil.yukleniyor = false;
  // Taslak açıkken yalnızca liste tazelenir; yazılan metin kutusu yeniden çizilmesin
  if (ui.page === 'dilekce' && !ui.dil.acik) render();
}
function dilTarih(t) { const m = String(t || '').match(/^(\d{4})-(\d{2})-(\d{2})/); return m ? `${m[3]}.${m[2]}.${m[1]}` : ''; }

function renderDilekce(v) {
  const d = ui.dil;
  if (!d.veri) {
    if (!d.hata) dilYukle();
    v.innerHTML = d.hata ? `<div class="card empty"><h3>Sayfa yüklenemedi</h3><p>${esc(d.hata)}</p><button class="btn btn-primary" data-act="dilYenile">Tekrar dene</button></div>`
      : '<div class="empty"><span class="spinner"></span><p>Yükleniyor...</p></div>';
    return;
  }
  v.innerHTML = d.acik ? dilTaslakHTML(d.acik) : d.konu ? dilFormHTML(d.konu) : dilAnaHTML();
}

/* ---------------------------- Konu seçimi ve dilekçelerim ---------------------------- */
function dilAnaHTML() {
  const v = ui.dil.veri;
  const liste = v.liste.map((x) => `<div class="list-row"><button class="row-main conv-open" data-act="dilAc" data-arg="${esc(x.id)}"><strong>${esc(x.konu)}</strong>
      <small>${esc(x.konu_adi)} · ${x.verilme && x.durum !== 'TASLAK' ? `${dilTarih(x.verilme)} tarihinde verildi` : dilTarih(x.guncelleme)}</small></button>
      ${pill(...(DIL_DURUM[x.durum] || DIL_DURUM.TASLAK))}<button class="btn btn-ghost btn-sm" data-act="dilSil" data-arg="${esc(x.id)}" title="Dilekçeyi sil" aria-label="${esc(x.konu)} dilekçesini sil">×</button></div>`).join('');
  return `<div class="page-head"><div><h1>Dilekçe Yardımcısı</h1><p>Konuyu seçin, birkaç soruyu yanıtlayın; okulun mevzuatına dayanan bir dilekçe taslağı hazırlansın. Metni düzeltip Word ya da PDF olarak indirebilirsiniz.</p></div>
    <button class="btn btn-outline" data-act="dilBilgilerim">Bilgilerim</button></div>
  <div class="chat-layout"><section>
    <div class="dil-konular">${v.konular.map((k) => `<button class="dil-konu" data-act="dilKonu" data-arg="${esc(k.id)}"><strong>${esc(k.ad)}</strong><small>${esc(k.aciklama)}</small></button>`).join('')}</div></section>
  <aside class="chat-aside"><div class="card"><div class="card-head"><h3>Dilekçelerim</h3></div>${liste || '<div class="empty" style="padding:14px">Henüz dilekçeniz yok.</div>'}</div></aside></div>`;
}

/* ---------------------------- Sorular ---------------------------- */
function dilAlan(s, deger, ek = '') {
  const id = `dil_${s.id}`, ortak = `id="${esc(id)}" data-dil="${esc(s.id)}" ${s.ipucu ? `placeholder="${esc(s.ipucu)}"` : ''}`;
  const alan = s.tur === 'uzun' ? `<textarea ${ortak} rows="3" maxlength="4000">${esc(deger)}</textarea>`
    : `<input ${ortak} type="${s.tur === 'tarih' ? 'date' : 'text'}" maxlength="400" value="${esc(deger)}">`;
  return `<div class="field"><label for="${esc(id)}">${esc(s.etiket)}${s.zorunlu ? '' : ' <span class="dil-istege">isteğe bağlı</span>'}</label>${alan}${ek}</div>`;
}
function dilDuzeySecimi(deger, ozellik) {
  return `<select ${ozellik}><option value="">Seçin</option>${DIL_DUZEYLER.map((x) => `<option ${x === deger ? 'selected' : ''}>${x}</option>`).join('')}</select>`;
}
function dilFormHTML(k) {
  const c = ui.dil.cevaplar, b = ui.dil.veri.bilgiler;
  const okul = k.makam || k.belgeler.length || k.not ? `<div class="banner blue"><h4>Okulun notu</h4>
      ${k.makam ? `<div>Başvuru yeri: ${esc(k.makam)}</div>` : ''}${k.belgeler.length ? `<div>İstenen belgeler: ${esc(k.belgeler.join(', '))}</div>` : ''}${k.not ? `<div>${nl2br(k.not)}</div>` : ''}</div>` : '';
  return `<div class="page-head"><div><button class="text-link" data-act="dilGeri">← Dilekçe Yardımcısı</button><h1>${esc(k.ad)}</h1><p>${esc(k.aciklama)}</p></div></div>
  <div class="card dil-form">${okul}
    <div class="dil-iki"><div class="field"><label for="dilDuzey">Öğrenim düzeyiniz</label>${dilDuzeySecimi(c._duzey ?? b.duzey, 'id="dilDuzey" data-dil="_duzey"')}</div>
      <div class="field"><label for="dilProgram">Fakülte / bölümünüz</label><input id="dilProgram" data-dil="_program" maxlength="160" value="${esc(c._program ?? b.program ?? '')}" placeholder="Örn. Mühendislik Fakültesi, Bilgisayar Mühendisliği"></div></div>
    ${k.sorular.map((s) => dilAlan(s, c[s.id] || '')).join('')}
    ${dilAlan({ id: '_ek', etiket: 'Eklemek istediğiniz başka bir şey', tur: 'uzun', zorunlu: false, ipucu: '' }, c._ek || '')}
    <p class="hint">Yalnızca gerçekten olanı yazın; dilekçe imzanızla verilen bir beyandır. Adınız, numaranız ve iletişim bilgileriniz yapay zekâya gönderilmez, belgeye indirirken eklenir.</p>
    <div class="modal-foot"><button class="btn btn-outline" data-act="dilGeri">Vazgeç</button><button class="btn btn-primary" data-act="dilHazirla">Dilekçeyi hazırla</button></div></div>`;
}
async function dilHazirla() {
  const k = ui.dil.konu, c = ui.dil.cevaplar, b = ui.dil.veri.bilgiler;
  const duzey = c._duzey ?? b.duzey ?? '', program = (c._program ?? b.program ?? '').trim();
  if (!duzey) { toast('Öğrenim düzeyinizi seçin; hangi yönetmeliğin uygulanacağını belirler.', 'error'); $('#dilDuzey')?.focus(); return; }
  const eksik = k.sorular.find((s) => s.zorunlu && !(c[s.id] || '').trim());
  if (eksik) { toast(`“${eksik.etiket}” alanını doldurun.`, 'error'); document.getElementById(`dil_${eksik.id}`)?.focus(); return; }
  const r = await busy('Dilekçeniz hazırlanıyor...', 'İlgili maddeler bulunuyor, metin yazılıp denetleniyor (yaklaşık yarım dakika)', async () => {
    if (duzey !== b.duzey || program !== (b.program || '')) ui.dil.veri.bilgiler = (await api('/api/dilekce/bilgiler', { ...b, duzey, program })).bilgiler;
    const cevaplar = Object.fromEntries(Object.entries(c).filter(([x]) => !['_duzey', '_program'].includes(x)));
    return api('/api/dilekce/hazirla', { konu_id: k.id, cevaplar });
  });
  if (!r) return;
  Object.assign(ui.dil, { acik: r, konu: null, cevaplar: {}, yonerge: '' });
  render(); window.scrollTo(0, 0); dilYukle();
}

/* ---------------------------- Taslak ---------------------------- */
function dilTaslakHTML(d) {
  const b = ui.dil.veri.bilgiler, mk = DIL_MAKAM[d.makam_guveni];
  const imza = ui.dil.veri.bilgi_alanlari.filter(([k]) => k !== 'ad_soyad' && b[k]).map(([k, ad]) => `<div>${esc(ad)}: ${esc(b[k])}</div>`).join('');
  const kutu = (baslik, ic, renk = '') => `<div class="card dil-kutu ${renk}"><h3>${baslik}</h3>${ic}</div>`;
  const maddeler = (l) => `<ul>${l.map((x) => `<li>${esc(x)}</li>`).join('')}</ul>`;
  return `<div class="page-head"><div><button class="text-link" data-act="dilGeri">← Dilekçe Yardımcısı</button><h1>${esc(d.konu)}</h1><p>${esc(d.konu_adi)} · <span id="dilKayit">Değişiklikler kendiliğinden kaydedilir.</span></p></div>
    <div class="actions"><button class="btn btn-outline" data-act="dilKopyala">Metni kopyala</button><button class="btn btn-outline" data-act="dilIndir" data-arg="pdf">PDF indir</button><button class="btn btn-primary" data-act="dilIndir" data-arg="word">Word indir</button></div></div>
  <div class="chat-layout"><section class="card dil-kagit">
      <div class="field"><label for="dilMakam">Başvurulan makam ${mk ? pill(mk[0], mk[1]) : ''}</label><input id="dilMakam" class="dil-makam" data-dil-taslak="makam" maxlength="200" value="${esc(d.makam)}"></div>
      <div class="field"><label for="dilKonu">Konu</label><input id="dilKonu" data-dil-taslak="konu" maxlength="160" value="${esc(d.konu)}"></div>
      <div class="field"><label for="dilMetin">Metin</label><textarea id="dilMetin" data-dil-taslak="metin" rows="16" maxlength="8000">${esc(d.metin)}</textarea></div>
      <div class="field"><label for="dilEkler">Ekler <span class="dil-istege">her satıra bir belge</span></label><textarea id="dilEkler" data-dil-taslak="ekler" rows="${Math.max(2, (d.ekler || []).length)}">${esc((d.ekler || []).join('\n'))}</textarea></div>
      <div class="dil-imza"><div>${imza || '<span class="dil-istege">Numara ve iletişim bilginiz eklenmedi.</span>'}<button class="text-link" data-act="dilBilgilerim">Bilgilerimi düzenle</button></div><div><strong>${esc(b.ad_soyad || '[Ad Soyad]')}</strong><br>(İmza)</div></div>
    </section>
    <aside class="chat-aside">
      ${d.eksikler?.length ? kutu('Tamamlamanız gerekenler', `${maddeler(d.eksikler)}<small>Metinde [köşeli ayraç] ile bırakılan yerleri doldurun.</small>`, 'amber') : ''}
      ${d.sure ? kutu('Mevzuattaki süre', `<p>${esc(d.sure.metin)}</p><small>Maddede: “${esc(d.sure.alinti)}”</small>`, 'blue') : ''}
      ${d.uyarilar?.length ? kutu('Bilmeniz gerekenler', maddeler(d.uyarilar)) : ''}
      ${kutu('Dayandığı maddeler', d.dayanaklar.length ? d.dayanaklar.map((k, i) => `<button class="source-item" data-act="dilMadde" data-arg="${i}"><span class="source-main"><strong>${esc(k.madde_no)} — ${esc(k.madde_basligi || 'Başlıksız')}</strong><small>${esc(k.mevzuat_adi)}</small></span></button>`).join('')
        : '<p>Bu dilekçe belirli bir maddeye dayanmıyor. Yine de verebilirsiniz; kuralı öğrenci işlerine sorabilirsiniz.</p>')}
      ${kutu('Düzelttirin', `<textarea id="dilYonerge" class="input" rows="2" maxlength="1000" placeholder="Örn. Daha kısa olsun, iki yarıyıl istediğimi yaz">${esc(ui.dil.yonerge)}</textarea>
        <div class="actions" style="margin-top:8px"><button class="btn btn-secondary btn-sm" data-act="dilDuzelt">Düzelt</button>${d.onceki ? '<button class="btn btn-ghost btn-sm" data-act="dilGeriAl">Son düzeltmeyi geri al</button>' : ''}</div>`)}
      ${kutu('Takip', `<div class="field"><label for="dilDurum">Durum</label><select id="dilDurum" data-dil-taslak="durum">${Object.entries(DIL_DURUM).map(([k, x]) => `<option value="${k}" ${k === d.durum ? 'selected' : ''}>${x[0]}</option>`).join('')}</select></div>
        ${d.durum !== 'TASLAK' ? `<div class="field"><label for="dilVerilme">Verdiğiniz tarih</label><input id="dilVerilme" type="date" data-dil-taslak="verilme" value="${esc(d.verilme)}"></div>` : ''}
        ${d.durum === 'SONUCLANDI' ? `<div class="field"><label for="dilSonuc">Sonuç</label><textarea id="dilSonuc" data-dil-taslak="sonuc" rows="2" maxlength="1000">${esc(d.sonuc)}</textarea></div>` : ''}`)}
      <p class="hint">Taslaktır, resmî görüş değildir. Vermeden önce okuyup doğrulayın.</p>
    </aside></div>`;
}

/* Elle değişiklik: yazarken durumda tutulur, alandan çıkınca kaydedilir. İndirme bekleyen kaydı bekler. */
let dilKayitSozu = Promise.resolve();
function dilYazildi(el) {
  if (el.dataset.dil) { ui.dil.cevaplar[el.dataset.dil] = el.value; return; }
  if (el.id === 'dilYonerge') { ui.dil.yonerge = el.value; return; }
  const ad = el.dataset.dilTaslak;
  if (!ad || !ui.dil.acik) return;
  ui.dil.acik[ad] = ad === 'ekler' ? el.value.split('\n').map((x) => x.trim()).filter(Boolean) : el.value;
}
function dilKaydet(ad) {
  const d = ui.dil.acik, deger = d?.[ad];
  if (!d) return;
  dilKayitSozu = dilKayitSozu.then(async () => {
    const bilgi = (t) => { const e = $('#dilKayit'); if (e) e.textContent = t; };
    try {
      const r = await api(`/api/dilekce/${d.id}`, { [ad]: deger });
      // Sunucunun belirlediği alanlar alınır; bu sırada yazılmaya devam eden metin ezilmez
      if (ui.dil.acik?.id === d.id) Object.assign(ui.dil.acik, { makam_guveni: r.makam_guveni, verilme: r.verilme, guncelleme: r.guncelleme });
      bilgi('Kaydedildi.');
      dilYukle();
      return true;
    } catch (e) { bilgi('Kaydedilemedi.'); toast(e.message, 'error'); return false; }
  });
  return dilKayitSozu;
}
async function dilBekle() { const el = document.activeElement; if (el?.dataset?.dilTaslak) el.blur(); return (await dilKayitSozu) !== false; }

function dilBilgilerimAc() {
  const b = ui.dil.veri.bilgiler;
  openModal(`<div class="modal-head"><h2>Bilgilerim</h2><button class="close" data-act="closeModal" aria-label="Kapat">×</button></div>
    <p class="hint" style="margin:0">Dilekçenin altına yazılır. Yalnızca bu hesapta durur; düzey ve bölüm dışında hiçbiri yapay zekâya gönderilmez.</p>
    ${ui.dil.veri.bilgi_alanlari.map(([k, ad]) => `<div class="field"><label for="dilB_${k}">${esc(ad)}</label>${k === 'duzey' ? dilDuzeySecimi(b.duzey, 'id="dilB_duzey"') : `<input id="dilB_${k}" maxlength="${{ ogrenci_no: 40, sinif: 40, telefon: 40, ad_soyad: 120, program: 160, eposta: 254, adres: 300 }[k]}" value="${esc(b[k] || '')}">`}</div>`).join('')}
    <div class="modal-foot"><button class="btn btn-outline" data-act="closeModal">Vazgeç</button><button class="btn btn-primary" data-act="dilBilgiKaydet">Kaydet</button></div>`);
}

/* Sohbetteki "dilekçe hazırla" düğmesi: konu adı eşleşirse o konu, eşleşmezse "Başka bir konu" açılır */
function dilKonuBul(ad) {
  const kok = (s) => new Set(trFold(s).split(/[^a-z0-9]+/).filter((w) => w.length > 3 && !['talep', 'basvu', 'dilek'].includes(w.slice(0, 5))).map((w) => w.slice(0, 5)));
  const aranan = kok(ad);
  let en = null, puan = 0;
  ui.dil.veri.konular.filter((k) => k.id !== 'diger').forEach((k) => {
    const a = kok(k.ad), b = kok(`${k.aciklama} ${k.arama}`);
    let p = 0; aranan.forEach((w) => { p += a.has(w) ? 3 : b.has(w) ? 1 : 0; });
    if (p > puan) { puan = p; en = k; }
  });
  return puan >= 3 ? en : ui.dil.veri.konular.find((k) => k.id === 'diger') || en;
}
async function dilSohbettenAc(ad) {
  if (!ui.dil.veri) { await busy('Dilekçe Yardımcısı açılıyor...', '', dilYukle); if (!ui.dil.veri) return; }
  const k = dilKonuBul(ad);
  Object.assign(ui.dil, { acik: null, konu: k || null, cevaplar: k?.id === 'diger' ? { konu: ad } : {} });
  navigate('dilekce'); render();
}

const DILEKCE_ACTIONS = {
  dilYenile: () => { ui.dil.hata = ''; render(); },
  dilKonu: (id) => { Object.assign(ui.dil, { konu: ui.dil.veri.konular.find((k) => k.id === id), cevaplar: {} }); render(); window.scrollTo(0, 0); $('#dilDuzey')?.focus({ preventScroll: true }); },
  dilGeri: async () => {
    if (ui.dil.acik) await dilBekle();
    const yazilan = ui.dil.konu && Object.entries(ui.dil.cevaplar).some(([k, x]) => !['_duzey', '_program'].includes(k) && x.trim());
    if (yazilan && !(await confirmBox('Yazdıklarınız silinsin mi?', 'Bu formda yazdıklarınız kaydedilmedi.', 'Sil ve dön', true))) return;
    Object.assign(ui.dil, { acik: null, konu: null, cevaplar: {}, yonerge: '' }); render(); window.scrollTo(0, 0);
  },
  dilHazirla: () => dilHazirla(),
  dilAc: async (id) => { const r = await busy('Dilekçe açılıyor...', '', () => api(`/api/dilekce/${encodeURIComponent(id)}`)); if (r) { Object.assign(ui.dil, { acik: r, konu: null, yonerge: '' }); render(); window.scrollTo(0, 0); } },
  dilSil: async (id) => {
    if (!(await confirmBox('Dilekçe silinsin mi?', 'Bu taslak kalıcı olarak silinir.', 'Sil', true))) return;
    try { ui.dil.veri.liste = (await api(`/api/dilekce/${encodeURIComponent(id)}`, undefined, 'DELETE')).liste; render(); } catch (e) { toast(e.message, 'error'); }
  },
  dilIndir: async (bicim) => {
    if (!(await dilBekle())) return;
    const bos = (ui.dil.acik.metin.match(/\[[^\]\n]{2,80}\]/g) || []).length;
    if (bos && !(await confirmBox('Metinde boş bırakılan yerler var', `${bos} yer hâlâ [köşeli ayraç] içinde. Yine de indirmek ister misiniz?`, 'Yine de indir'))) return;
    const a = document.createElement('a'); a.href = `/api/dilekce/${ui.dil.acik.id}/${bicim}`; a.download = ''; document.body.append(a); a.click(); a.remove();
  },
  dilKopyala: async () => {
    const d = ui.dil.acik;
    try { await navigator.clipboard.writeText(`${d.makam}\n\nKonu: ${d.konu}\n\n${d.metin}`); toast('Metin kopyalandı.', 'success'); } catch (_) { toast('Kopyalanamadı; metni seçip kopyalayın.', 'error'); }
  },
  dilDuzelt: async () => {
    if (!ui.dil.yonerge.trim()) { toast('Neyin değişmesini istediğinizi yazın.', 'error'); $('#dilYonerge')?.focus(); return; }
    if (!(await dilBekle())) return;
    const r = await busy('Dilekçe düzeltiliyor...', '', () => api(`/api/dilekce/${ui.dil.acik.id}/duzelt`, { yonerge: ui.dil.yonerge }));
    if (r) { ui.dil.acik = r; ui.dil.yonerge = ''; render(); toast('Dilekçe düzeltildi.', 'success'); dilYukle(); }
  },
  dilGeriAl: async () => { const r = await busy('Geri alınıyor...', '', () => api(`/api/dilekce/${ui.dil.acik.id}/geri_al`, {})); if (r) { ui.dil.acik = r; render(); } },
  dilMadde: (i) => { const k = ui.dil.acik.dayanaklar[Number(i)]; maddePenceresi(k.mevzuat_id, k.madde_id, ui.dil.acik.kutuphane); },
  dilBilgilerim: () => dilBilgilerimAc(),
  dilBilgiKaydet: async () => {
    const g = Object.fromEntries(ui.dil.veri.bilgi_alanlari.map(([k]) => [k, document.getElementById(`dilB_${k}`).value]));
    try { ui.dil.veri.bilgiler = (await api('/api/dilekce/bilgiler', g)).bilgiler; delete ui.dil.cevaplar._duzey; delete ui.dil.cevaplar._program; closeModal(); render(); toast('Bilgileriniz kaydedildi.', 'success'); } catch (e) { toast(e.message, 'error'); }
  },
};

/* Bir maddenin metnini pencerede gösterir (kütüphane sayfası olmadan) */
async function maddePenceresi(mevzuatId, maddeId, kutuphane) {
  const doc = await busy('Madde açılıyor...', '', () => api(`/api/library/document?mevzuat_id=${encodeURIComponent(mevzuatId)}&kutuphane=${encodeURIComponent(kutuphane)}`));
  if (!doc) return;
  const m = (doc.maddeler || []).find((x) => x.madde_id === maddeId);
  if (!m) { toast('Madde bulunamadı; kütüphane güncellenmiş olabilir.', 'error'); return; }
  openModal(`<div class="modal-head"><h2>${esc(m.madde_no)} — ${esc(m.madde_basligi || '')}</h2><button class="close" data-act="closeModal" aria-label="Kapat">×</button></div>
    <p class="hint" style="margin:0 0 10px">${esc(doc.mevzuat_adi || doc.ad || '')}</p><div class="source-text">${nl2br(m.tam_metin)}</div>`);
}
