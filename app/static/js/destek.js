/* destek.js — Öğrenci Desteği: personelin gelen sorular, sık sorulanlar ve dilekçe konuları sayfası;
   öğrencinin sohbet yanındaki sık sorulanlar ve birime ilettiği sorular kutuları.
   Ortak durum ve yardımcılar core.js'tedir; yükleme sırası index.html'dedir. */
'use strict';

function destekBos() { return { veri: null, yukleniyor: false, hata: '', sekme: 'sorular', yanitlar: {}, ogrenci: null, ogrenciYukleniyor: false }; }
ui.destek = destekBos();

/* ---------------------------- Personel sayfası ---------------------------- */
async function destekYukle() {
  if (ui.destek.yukleniyor) return;
  ui.destek.yukleniyor = true;
  try { destekUygula(await api('/api/destek')); ui.destek.hata = ''; } catch (e) { ui.destek.hata = e.message; }
  ui.destek.yukleniyor = false;
  if (ui.page === 'destek') render();
}
function destekUygula(veri) {
  ui.destek.veri = veri;
  const r = $('#navDestekBadge');
  r.textContent = veri.bekleyen; r.classList.toggle('hidden', !veri.bekleyen);
}
// Kaydeden işlemlerin ortak yolu: başarılıysa sayfa yeni veriyle çizilir
async function destekIste(yol, govde, method, mesaj) {
  try { destekUygula(await api(yol, govde, method)); if (mesaj) toast(mesaj, 'success'); render(); return true; } catch (e) { toast(e.message, 'error'); return false; }
}

function renderDestek(v) {
  const d = ui.destek;
  if (!d.veri) {
    if (!d.hata) destekYukle();
    v.innerHTML = d.hata ? `<div class="card empty"><h3>Sayfa yüklenemedi</h3><p>${esc(d.hata)}</p><button class="btn btn-primary" data-act="destekYenile">Tekrar dene</button></div>`
      : '<div class="empty"><span class="spinner"></span><p>Yükleniyor...</p></div>';
    return;
  }
  const sekme = (k, ad, n) => `<button class="tab ${d.sekme === k ? 'active' : ''}" data-act="destekSekme" data-arg="${k}">${ad}<span class="count">${n}</span></button>`;
  v.innerHTML = `<div class="page-head"><div><h1>Öğrenci Desteği</h1><p>${esc(S.kutuphane.ad)} öğrencilerinin gördüğü içerik. Burada yazdıklarınız öğrenci ekranına hemen yansır.</p></div>
    <button class="btn btn-outline" data-act="destekDilekce">Dilekçe Yardımcısını dene</button></div>
  <div class="tabs">${sekme('sorular', 'Gelen sorular', d.veri.bekleyen)}${sekme('sss', 'Sık sorulanlar', d.veri.sss.length)}${sekme('konular', 'Dilekçe konuları', d.veri.konular.filter((k) => k.acik).length)}</div>
  ${{ sorular: destekSorularHTML, sss: destekSssHTML, konular: destekKonularHTML }[d.sekme]()}`;
}
function destekSorularHTML() {
  const l = ui.destek.veri.sorular;
  if (!l.length) return '<div class="card empty"><h3>Gelen soru yok</h3><p>Asistanın cevabı yetmediğinde öğrenci sorusunu buraya iletebilir.</p></div>';
  return l.map((s) => {
    const bekliyor = s.durum === 'BEKLIYOR';
    return `<div class="card destek-soru"><div class="card-head"><div><strong>${esc(s.soru)}</strong>
        <div class="card-sub">${s.gonderen ? `${esc(s.gonderen)} · ${esc(s.eposta)}` : 'Adını gizledi'} · ${dilTarih(s.tarih)}</div></div>${pill(bekliyor ? 'Yanıt bekliyor' : 'Yanıtlandı', bekliyor ? 'amber' : 'green')}</div>
      ${s.asistan_cevabi ? `<details class="more"><summary>Asistanın verdiği cevap</summary><div>${chatTextHTML(s.asistan_cevabi)}</div></details>` : ''}
      ${bekliyor ? '' : `<div class="sart-soru">${nl2br(s.yanit)}<div class="card-sub">${esc(s.yanitlayan)} · ${dilTarih(s.yanit_tarihi)}</div></div>`}
      ${bekliyor || ui.destek.yanitlar[s.id] !== undefined
    ? `<div class="field"><label for="yanit_${esc(s.id)}">Yanıtınız</label><textarea id="yanit_${esc(s.id)}" data-yanit="${esc(s.id)}" rows="3" maxlength="4000" placeholder="Öğrenci bu yanıtı adınızla görür">${esc(ui.destek.yanitlar[s.id] || '')}</textarea></div>
        <div class="actions"><button class="btn btn-primary btn-sm" data-act="destekYanitla" data-arg="${esc(s.id)}">Yanıtı gönder</button><button class="btn btn-ghost btn-sm" data-act="destekSoruSil" data-arg="${esc(s.id)}">Soruyu sil</button></div>`
    : `<div class="actions" style="margin-top:10px"><button class="btn btn-secondary btn-sm" data-act="destekSoruSss" data-arg="${esc(s.id)}">Sık sorulanlara ekle</button><button class="btn btn-ghost btn-sm" data-act="destekYanitDuzenle" data-arg="${esc(s.id)}">Yanıtı düzenle</button><button class="btn btn-ghost btn-sm" data-act="destekSoruSil" data-arg="${esc(s.id)}">Sil</button></div>`}</div>`;
  }).join('');
}
function destekSssHTML() {
  const l = ui.destek.veri.sss;
  return `<div class="card"><div class="card-head"><div><h3>Sık sorulanlar</h3><div class="card-sub">Öğrencinin soru sorma ekranında hazır cevap olarak görünür.</div></div><button class="btn btn-primary btn-sm" data-act="destekSssAc" data-arg="">Soru ekle</button></div>
    ${l.map((s) => `<div class="list-row"><div class="row-main"><strong>${esc(s.soru)}</strong><small>${esc(s.cevap.slice(0, 160))}${s.cevap.length > 160 ? '…' : ''} · ${esc(s.guncelleyen)}, ${dilTarih(s.tarih)}</small></div>
      <button class="btn btn-outline btn-sm" data-act="destekSssAc" data-arg="${esc(s.id)}">Düzenle</button><button class="btn btn-ghost btn-sm" data-act="destekSssSil" data-arg="${esc(s.id)}">Sil</button></div>`).join('') || '<div class="empty">Henüz soru eklenmedi.</div>'}</div>`;
}
function destekKonularHTML() {
  return `<div class="card"><div class="card-head"><div><h3>Dilekçe konuları</h3><div class="card-sub">Başvuru yerini ve istenen belgeleri yazarsanız dilekçeler buna göre hazırlanır; yazmazsanız asistan mevzuattan bulmaya çalışır.</div></div><button class="btn btn-primary btn-sm" data-act="destekKonuAc" data-arg="">Konu ekle</button></div>
    ${ui.destek.veri.konular.map((k) => `<div class="list-row"><div class="row-main"><strong>${esc(k.ad)}</strong><small>${k.makam ? `Başvuru yeri: ${esc(k.makam)}` : 'Başvuru yeri yazılmadı'}${k.belgeler.length ? ` · Belgeler: ${esc(k.belgeler.join(', '))}` : ''}${k.guncelleyen ? ` · ${esc(k.guncelleyen)}` : ''}</small></div>
      ${k.ozel ? pill('Okulun konusu', 'blue') : ''}${k.acik ? '' : pill('Öğrenciye kapalı', 'amber')}<button class="btn btn-outline btn-sm" data-act="destekKonuAc" data-arg="${esc(k.id)}">Düzenle</button></div>`).join('')}</div>`;
}
function destekKonuPenceresi(id) {
  const k = ui.destek.veri.konular.find((x) => x.id === id) || { id: '', ozel: true, acik: true, ad: '', aciklama: '', ek_sorular: [], makam: '', belgeler: [], not: '', guncelleyen: '' };
  openModal(`<div class="modal-head"><h2>${k.id ? esc(k.ad) : 'Yeni dilekçe konusu'}</h2><button class="close" data-act="closeModal" aria-label="Kapat">×</button></div>
    ${k.ozel ? `<div class="field"><label for="konuAd">Konunun adı</label><input id="konuAd" maxlength="80" value="${esc(k.ad)}"></div>
      <div class="field"><label for="konuAciklama">Kısa açıklama</label><input id="konuAciklama" maxlength="200" value="${esc(k.aciklama)}"></div>
      <div class="field"><label for="konuSorular">Öğrenciye sorulacaklar</label><textarea id="konuSorular" rows="3" placeholder="Her satıra bir soru (en fazla 8)">${esc((k.ek_sorular || []).join('\n'))}</textarea></div>` : ''}
    <div class="field"><label for="konuMakam">Başvuru yeri</label><input id="konuMakam" maxlength="200" value="${esc(k.makam)}" placeholder="Örn. Mühendislik Fakültesi Dekanlığına"><small class="field-hint">Her öğrencide farklıysa (ör. kendi fakültesi) boş bırakıp aşağıdaki nota yazın.</small></div>
    <div class="field"><label for="konuBelgeler">İstenen belgeler</label><textarea id="konuBelgeler" rows="2" placeholder="Her satıra bir belge">${esc(k.belgeler.join('\n'))}</textarea></div>
    <div class="field"><label for="konuNot">Öğrenciye not</label><textarea id="konuNot" rows="2" maxlength="600" placeholder="Örn. Dilekçe elden ya da kurumsal e-postayla verilir">${esc(k.not)}</textarea></div>
    <label class="sart-onay"><input type="checkbox" id="konuAcik" ${k.acik ? 'checked' : ''}> Öğrenciler bu konuyu görsün</label>
    <div class="modal-foot">${k.id && (k.ozel || k.guncelleyen) ? `<button class="btn btn-ghost" style="margin-right:auto" data-act="destekKonuSil" data-arg="${esc(k.id)}">${k.ozel ? 'Konuyu sil' : 'Ayarı sıfırla'}</button>` : ''}
      <button class="btn btn-outline" data-act="closeModal">Vazgeç</button><button class="btn btn-primary" data-act="destekKonuKaydet" data-arg="${esc(k.id)}">Kaydet</button></div>`);
}
function destekSssPenceresi(id, soru = '', cevap = '') {
  const s = ui.destek.veri.sss.find((x) => x.id === id) || { id: '', soru, cevap };
  openModal(`<div class="modal-head"><h2>${s.id ? 'Soruyu düzenle' : 'Sık sorulanlara ekle'}</h2><button class="close" data-act="closeModal" aria-label="Kapat">×</button></div>
    ${soru ? '<div class="banner amber">Bütün öğrenciler görür. Soruda kişisel bilgi varsa çıkarın.</div>' : ''}
    <div class="field"><label for="sssSoru">Soru</label><input id="sssSoru" maxlength="500" value="${esc(s.soru)}"></div>
    <div class="field"><label for="sssCevap">Cevap</label><textarea id="sssCevap" rows="6" maxlength="4000">${esc(s.cevap)}</textarea></div>
    <div class="modal-foot"><button class="btn btn-outline" data-act="closeModal">Vazgeç</button><button class="btn btn-primary" data-act="destekSssKaydet" data-arg="${esc(s.id)}">Kaydet</button></div>`);
}

/* ---------------------------- Öğrenci: sohbetin yanındaki kutular ---------------------------- */
async function destekOgrenciYukle() {
  if (ui.destek.ogrenciYukleniyor) return;
  ui.destek.ogrenciYukleniyor = true;
  try { ui.destek.ogrenci = await api('/api/destek/sss'); } catch (_) { ui.destek.ogrenci = { sss: [], sorularim: [] }; }
  ui.destek.ogrenciYukleniyor = false;
  if (ui.page === 'chat') render();
}
function destekOgrenciHTML() {
  if (!isStudent()) return '';
  if (!ui.destek.ogrenci) { destekOgrenciYukle(); return ''; }
  const { sss, sorularim } = ui.destek.ogrenci;
  const kutu = (baslik, l) => (l.length ? `<div class="card"><div class="card-head"><h3>${baslik}</h3></div>${l.join('')}</div>` : '');
  return kutu('Birime ilettiklerim', sorularim.map((s) => `<div class="list-row"><button class="row-main conv-open" data-act="destekSorum" data-arg="${esc(s.id)}">${esc(s.soru)}</button>${s.durum === 'BEKLIYOR' ? pill('Bekliyor', 'amber') : pill('Yanıtlandı', 'green')}</div>`))
    + kutu('Sık sorulanlar', sss.map((s) => `<div class="list-row"><button class="row-main conv-open" data-act="destekSssOku" data-arg="${esc(s.id)}">${esc(s.soru)}</button></div>`));
}
// Asistanın cevabının altındaki öğrenci düğmeleri: dilekçe hazırla ve birime ilet
function destekCevapDugmeleri(m, idx) {
  if (!isStudent() || m.niyet === 'SOHBET') return '';
  return `<div class="actions ogr-dugmeler">${m.dilekce_konusu ? `<button class="btn btn-primary btn-sm" data-act="ogrDilekce" data-arg="${idx}">Dilekçe hazırla: ${esc(m.dilekce_konusu)}</button>` : ''}
    <button class="btn btn-outline btn-sm" data-act="ogrIlet" data-arg="${idx}">Okula sor</button></div>`;
}
function destekMetinPenceresi(baslik, govde) {
  openModal(`<div class="modal-head"><h2>${esc(baslik)}</h2><button class="close" data-act="closeModal" aria-label="Kapat">×</button></div>${govde}<div class="modal-foot"><button class="btn btn-primary" data-act="closeModal">Kapat</button></div>`);
}

const satirlar = (id) => ($(id)?.value || '').split('\n').map((x) => x.trim()).filter(Boolean);
const DESTEK_ACTIONS = {
  adminOnayla: (id) => adminHesapIste(`/api/admin/kullanici/${id}/rol`, { rol: 'kullanici' }, 'Personel hesabı onaylandı.'),
  adminReddet: async (id) => { if (await confirmBox('Başvuru reddedilsin mi?', 'Hesap öğrenci olarak kalır.', 'Reddet')) await adminHesapIste(`/api/admin/kullanici/${id}/talep_reddet`, {}, 'Başvuru reddedildi.'); },
  destekYenile: () => { ui.destek.hata = ''; render(); },
  destekSekme: (k) => { ui.destek.sekme = k; render(); },
  destekDilekce: () => navigate('dilekce'),
  destekYanitla: async (id) => { if (await destekIste(`/api/destek/soru/${id}/yanit`, { yanit: ui.destek.yanitlar[id] || '' }, undefined, 'Yanıt öğrenciye iletildi.')) { delete ui.destek.yanitlar[id]; render(); } },
  destekYanitDuzenle: (id) => { ui.destek.yanitlar[id] = ui.destek.veri.sorular.find((s) => s.id === id).yanit; render(); },
  destekSoruSil: async (id) => { if (await confirmBox('Soru silinsin mi?', 'Soru ve varsa yanıtı öğrencinin ekranından da kalkar.', 'Sil', true)) { delete ui.destek.yanitlar[id]; await destekIste(`/api/destek/soru/${id}`, undefined, 'DELETE'); } },
  destekSoruSss: (id) => { const s = ui.destek.veri.sorular.find((x) => x.id === id); destekSssPenceresi('', s.soru, s.yanit); },
  destekSssAc: (id) => destekSssPenceresi(id),
  destekSssKaydet: async (id) => { if (await destekIste('/api/destek/sss', { id, soru: $('#sssSoru').value, cevap: $('#sssCevap').value }, undefined, 'Kaydedildi.')) { closeModal(); } },
  destekSssSil: async (id) => { if (await confirmBox('Soru silinsin mi?', 'Öğrenci ekranından da kalkar.', 'Sil', true)) await destekIste(`/api/destek/sss/${id}`, undefined, 'DELETE'); },
  destekKonuAc: (id) => destekKonuPenceresi(id),
  destekKonuKaydet: async (id) => {
    const g = { id, ad: $('#konuAd')?.value || '', aciklama: $('#konuAciklama')?.value || '', sorular: satirlar('#konuSorular').slice(0, 8), makam: $('#konuMakam').value, belgeler: satirlar('#konuBelgeler').slice(0, 12), not: $('#konuNot').value, acik: $('#konuAcik').checked };
    if (await destekIste('/api/destek/konu', g, undefined, 'Kaydedildi.')) { closeModal(); ui.dil.veri = null; }
  },
  destekKonuSil: async (id) => { if (await confirmBox('Emin misiniz?', 'Okulun bu konu için yazdıkları silinir.', 'Sil', true)) { await destekIste(`/api/destek/konu/${id}`, undefined, 'DELETE'); ui.dil.veri = null; } },

  destekSorum: (id) => { const s = ui.destek.ogrenci.sorularim.find((x) => x.id === id); destekMetinPenceresi('İlettiğiniz soru', `<p><strong>${nl2br(s.soru)}</strong></p>${s.yanit ? `<div class="sart-soru">${nl2br(s.yanit)}<div class="card-sub">${esc(s.yanitlayan)} · ${dilTarih(s.yanit_tarihi)}</div></div>` : '<p class="hint">Henüz yanıtlanmadı. Süreli bir işiniz varsa ilgili birime doğrudan başvurun.</p>'}`); },
  destekSssOku: (id) => { const s = ui.destek.ogrenci.sss.find((x) => x.id === id); destekMetinPenceresi(s.soru, `<p style="line-height:1.65">${nl2br(s.cevap)}</p><p class="hint">Okul çalışanlarının yazdığı cevaptır.</p>`); },
  ogrDilekce: (i) => dilSohbettenAc(ui.chat.conv.messages[Number(i)].dilekce_konusu),
  ogrIlet: (i) => {
    const soru = ui.chat.conv.messages.slice(0, Number(i)).reverse().find((m) => m.role === 'user')?.content || '';
    openModal(`<div class="modal-head"><h2>Okula sor</h2><button class="close" data-act="closeModal" aria-label="Kapat">×</button></div>
      <p class="hint" style="margin:0">Sorunuz ve asistanın verdiği cevap okul çalışanlarına gider. Yanıtı bu sayfada, “Birime ilettiklerim” kutusunda görürsünüz.</p>
      <div class="field"><label for="iletSoru">Sorunuz</label><textarea id="iletSoru" rows="4" maxlength="2000">${esc(soru)}</textarea></div>
      <label class="sart-onay"><input type="checkbox" id="iletAd"> Adım ve e-postam görünsün</label>
      <div class="modal-foot"><button class="btn btn-outline" data-act="closeModal">Vazgeç</button><button class="btn btn-primary" data-act="ogrIletGonder" data-arg="${esc(i)}">Gönder</button></div>`);
  },
  ogrIletGonder: async (i, el) => {
    el.disabled = true;
    try {
      ui.destek.ogrenci = await api('/api/destek/ilet', { soru: $('#iletSoru').value, asistan_cevabi: String(ui.chat.conv.messages[Number(i)].content || '').replace(/\s*\[K\d+\]/g, '').slice(0, 6000), adimla: $('#iletAd').checked });
      closeModal(); render(); toast('Sorunuz iletildi.', 'success');
    } catch (e) { el.disabled = false; toast(e.message, 'error'); }
  },
};
