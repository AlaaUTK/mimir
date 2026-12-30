/* libraries.js — Kütüphane yönetimi: kütüphane kartları, atıf grafı, düzenleme (belge, seviye, kilit) ve işleme.
   Ortak durum ve yardımcılar core.js'tedir; yükleme sırası index.html'dedir. */
'use strict';

/* =====================================================================
   DURUM
   ===================================================================== */
const LIB_POLL_MS = 1500;
const lib = {
  list: null, loading: false, viewId: null, tab: 'belgeler',
  corpus: {},        // kütüphane kimliği -> belge listesi (seçili kütüphaneninki CORPUS'tadır)
  detail: null, dirty: new Set(), openRows: new Set(), docFilter: '',
  graphDoc: null, graphArticle: null, graphData: null, graphPick: null, graphUnlinked: [], polling: false, upload: null
};
function libById(id) { return (lib.list || []).find((k) => k.id === id) || null; }
function libViewId() { return lib.viewId && libById(lib.viewId) ? lib.viewId : S?.kutuphane?.id; }
function libCorpus() { const id = libViewId(); return id === CORPUS?.kutuphane?.id ? CORPUS : lib.corpus[id]; }

// Sunucudaki kütüphane (seçim ya da yeni sürüm) ekrandakinden farklıysa belge listesi yenilenir
let corpusLoading = null;
function syncCorpus() {
  const k = S?.kutuphane, c = CORPUS?.kutuphane;
  if (!k || (c && c.id === k.id && c.surum === k.surum) || corpusLoading) return;
  corpusLoading = api('/api/corpus').then((data) => { CORPUS = data; ui.docCache = {}; ui.libDoc = null; }).catch((e) => toast(e.message, 'error'))
    .finally(() => { corpusLoading = null; if (ME && S) { render(); renderLibPicker(); } });
}

async function loadLibraries() {
  if (lib.loading) return;
  lib.loading = true;
  try { lib.list = (await api('/api/kutuphaneler')).kutuphaneler; } catch (e) { toast(e.message, 'error'); } finally { lib.loading = false; }
  renderLibPicker();
  if (ui.page === 'library' && !ui.libDoc) render();
  if ((lib.list || []).some((k) => k.islem)) pollLibraries();
}

/* Üst çubuktaki seçici: sohbet, projeler ve arama bu kütüphaneyle çalışır */
function renderLibPicker() {
  const el = $('#libPicker');
  if (!el || !S?.kutuphane) return;
  const usable = (lib.list || []).filter((k) => k.hazir);
  const items = usable.length ? usable : [S.kutuphane];
  el.innerHTML = items.map((k) => `<option value="${esc(k.id)}" ${k.id === S.kutuphane.id ? 'selected' : ''}>${esc(k.kisa_ad)}</option>`).join('');
}
async function selectLibrary(id) {
  const res = await busy('Kütüphane açılıyor...', '', () => api(`/api/kutuphaneler/${encodeURIComponent(id)}/sec`, {}));
  if (!res) { renderLibPicker(); return; }
  Object.assign(ui, { cmd: '', quote: '', manual: false, docSearch: '', articleSearch: '', libDoc: null });
  Object.assign(ui.chat, { convId: null, conv: null, focusIdx: null, focusLabel: null, openSources: new Set() });
  lib.viewId = id;
  S = res;
  ui.dil = dilBos(); ui.destek = destekBos();
  if (!isStudent()) destekYukle();
  (lib.list || []).forEach((k) => { k.secili = k.id === id; });
  syncCorpus();
  if (corpusLoading) await corpusLoading;
  render(); renderLibPicker();
  toast(`${S.kutuphane.ad} ile çalışıyorsunuz.`, 'success');
}

/* =====================================================================
   SAYFA
   ===================================================================== */
function libCardHTML(k) {
  const state = k.islem ? `<span class="pill blue"><span class="spinner"></span> ${esc(k.islem.asama_adi)}</span>`
    : k.hata ? pill('İşleme tamamlanamadı', 'red') : !k.hazir ? pill('Henüz işlenmedi', 'amber') : !k.guncel ? pill('Değişiklikler işlenmedi', 'amber') : '';
  return `<button class="lib-card ${k.id === libViewId() ? 'active' : ''}" data-act="libView" data-arg="${esc(k.id)}">
    <span class="lib-card-top"><strong>${esc(k.ad)}</strong></span>
    <small>${k.belge_sayisi} belge · ${k.madde_sayisi} madde · ${k.atif_sayisi} atıf${k.iliski_sayisi ? ` · ${k.iliski_sayisi} ilişki` : ''}</small>
    <span class="lib-card-pills">${k.id === S?.kutuphane?.id ? pill('Çalışılan', 'green') : ''}${k.varsayilan ? pill('Ana kütüphane', '') : ''}${k.ortak ? '' : pill('Yalnızca siz', '')}${state}</span></button>`;
}
function libraryHeadHTML() {
  const k = libById(libViewId());
  const tab = (id, label) => `<button class="${lib.tab === id ? 'active' : ''}" data-act="libTab" data-arg="${id}">${label}</button>`;
  return `
  <div class="page-head"><div><div class="eyebrow">KURUMSAL KAYNAKLAR</div><h1>Mevzuat Kütüphanesi</h1>
    <p>Kütüphaneleri inceleyin, atıf grafını görün, yeni kütüphane oluşturun.</p></div>
    <button class="btn btn-primary" data-act="libNew">+ Yeni kütüphane</button></div>
  <div class="lib-cards">${(lib.list || []).map(libCardHTML).join('') || '<div class="empty"><span class="spinner"></span></div>'}</div>
  ${k ? `<div class="lib-bar"><div class="lib-tabs">${k.hazir ? tab('belgeler', 'Belgeler') + tab('graf', 'Atıf grafı') : ''}${k.yonetebilir ? tab('duzenle', 'Düzenle') : ''}</div>
    <div class="actions">${k.hazir && k.id !== S?.kutuphane?.id ? `<button class="btn btn-secondary btn-sm" data-act="libSelect" data-arg="${esc(k.id)}">Bu kütüphaneyle çalış</button>` : ''}
    ${isAdmin() && k.ortak && k.hazir && !k.varsayilan ? `<button class="btn btn-ghost btn-sm" data-act="libDefault" data-arg="${esc(k.id)}">Ana kütüphane yap</button>` : ''}</div></div>` : ''}`;
}
function renderLibrary(v) {
  if (ui.libDoc) { renderLibraryDoc(v); return; }
  if (!lib.list) loadLibraries();
  const k = libById(libViewId());
  if (k && !k.hazir && lib.tab !== 'duzenle') lib.tab = 'duzenle';
  if (k && !k.yonetebilir && lib.tab === 'duzenle') lib.tab = 'belgeler';
  const body = lib.tab === 'graf' ? libGraphHTML() : lib.tab === 'duzenle' ? libEditHTML() : libDocsHTML();
  v.innerHTML = `${libraryHeadHTML()}<div id="libBody">${body}</div>`;
  if (lib.tab === 'graf') drawLibGraph();
}

/* =====================================================================
   ATIF GRAFI
   ===================================================================== */
function libGraphHTML() {
  return `<div class="card"><div class="card-head"><div id="libGraphHead" style="flex:1"></div></div><div id="libGraphFilters"></div>
    <div class="graph-box lib-graph" id="libGraphBox"><div class="empty"><span class="spinner"></span><p>Graf yükleniyor...</p></div></div>
    <div class="legend">${LEVELS.map(lvl).join('')}</div><div id="libGraphFoot"></div></div>`;
}
function libGraphHeadHTML(data) {
  if (data.madde) {
    const m = data.madde;
    return `<h3>${esc(m.ad)}${m.baslik ? ` - ${esc(m.baslik)}` : ''}</h3><div class="card-sub">Fıkra ve bentleri, atıfları ve ilişkili maddeleri. Başka bir maddeye tıklayınca ona geçilir.</div>
      <div class="actions" style="margin-top:8px"><button class="btn btn-ghost btn-sm" data-act="libGraphDoc" data-arg="${esc(m.mevzuat_id)}">← Belgenin maddeleri</button>
      <button class="btn btn-outline btn-sm" data-act="libGraphRead" data-arg="${esc(m.madde_id)}">Maddeyi oku</button></div>`;
  }
  const doc = lib.graphDoc && (libCorpus()?.documents || []).find((d) => d.mevzuat_id === lib.graphDoc);
  if (!lib.graphDoc) return `<h3>Belgeler arası atıf grafı</h3><div class="card-sub">${data.nodes.length} belge, ${data.edges.length} bağlantı. Maddelerini görmek için bir belgeye tıklayın; büyük daireler daha çok atıf alır.</div>`;
  return `<h3>${esc(doc?.mevzuat_adi || 'Belge')}</h3><div class="card-sub">Bu belgenin maddeleri ve bağlı maddeler. Fıkra ve bentlerini görmek için bir maddeye tıklayın.</div>
    <div class="actions" style="margin-top:8px"><button class="btn btn-ghost btn-sm" data-act="libGraphBack">← Tüm belgeler</button>
    <button class="btn btn-outline btn-sm" data-act="libOpen" data-arg="${esc(lib.graphDoc)}">Belgeyi oku</button></div>`;
}
async function drawLibGraph() {
  const id = libViewId(), doc = lib.graphDoc, madde = lib.graphArticle;
  const sorgu = madde ? `?madde=${encodeURIComponent(madde)}` : doc ? `?belge=${encodeURIComponent(doc)}` : '';
  try {
    [lib.graphData] = await Promise.all([api(`/api/kutuphaneler/${encodeURIComponent(id)}/graf${sorgu}`), ensureLibCorpus(id), loadScript(VIS_URL)]);
  } catch (e) { const b = $('#libGraphBox'); if (b) b.innerHTML = `<div class="empty">${esc(e.message)}</div>`; return; }
  if (!$('#libGraphBox') || id !== libViewId() || doc !== lib.graphDoc || madde !== lib.graphArticle) return;  // bu arada başka görünüme geçildi
  paintLibGraph();
}
/** Alınmış grafı çizer; bağ türü süzgeci değişince yeniden istek atılmaz. */
function paintLibGraph() {
  const data = lib.graphData, box = $('#libGraphBox'), madde = lib.graphArticle, doc = lib.graphDoc;
  if (!box || !data) return;
  $('#libGraphHead').innerHTML = libGraphHeadHTML(data);
  $('#libGraphFilters').innerHTML = doc || madde ? edgeFilterHTML(data) : '';
  $('#libGraphFoot').innerHTML = madde ? articleLinksHTML(data) : data.baglantisiz?.length
    ? `<details class="lib-unlinked"><summary>${data.baglantisiz.length} belgenin başka belgeyle bağlantısı yok</summary>${data.baglantisiz.map((d) => `<button class="text-link" data-act="libOpen" data-arg="${esc(d.mevzuat_id)}">${esc(d.ad)}</button>`).join('')}</details>` : '';
  const shown = doc || madde ? filterGraph(data, (n) => n.id === madde || n.tur === 'parca' || (!madde && n.id.startsWith('madde:') && articlePrefix(n.id) === docPrefix(doc))) : data;
  if (!shown.nodes.length) { box.innerHTML = '<div class="empty">Bu görünümde bağ yok.</div>'; return; }
  drawVis(box, shown, { focused: !!madde, onClick: libGraphClick });
}
function docPrefix(mevzuatId) { return (libCorpus()?.documents || []).find((d) => d.mevzuat_id === mevzuatId)?.madde_prefix; }
function libGraphClick(id) {
  const hedef = graphNodeTarget(id);
  if (!hedef || hedef === lib.graphArticle) return;
  if (hedef.startsWith('madde:')) showLibArticle(hedef);
  else { lib.graphDoc = hedef; lib.graphArticle = null; render(); }
}
function showLibArticle(maddeId) {
  lib.graphArticle = maddeId;
  lib.graphDoc = (libCorpus()?.documents || []).find((d) => d.madde_prefix === articlePrefix(maddeId))?.mevzuat_id || lib.graphDoc;
  render();
}
async function openGraphArticle(maddeId) {
  const c = libCorpus();
  const pref = articlePrefix(maddeId);
  const d = (c?.documents || []).find((x) => x.madde_prefix === pref);
  const full = d && await busy('Madde açılıyor...', '', () => fetchLibDoc(d.mevzuat_id));
  const m = full && (full.maddeler || []).find((x) => x.madde_id === maddeId);
  if (!m) return;
  openModal(`<div class="modal-head"><div><div class="mini-label" style="margin:0">${esc(LEVEL[full.norm_seviyesi] || '')}${full.degistirilemez ? ' · 🔒 değiştirilemez' : ''}</div>
      <h2>${esc(articleTitle(m))}</h2><div class="card-sub">${esc(full.mevzuat_adi)}</div></div><button class="close" data-act="confirmClose">×</button></div>
    <div class="source-text">${nl2br(m.tam_metin)}</div>
    <div class="modal-foot"><button class="btn btn-primary" data-act="confirmClose">Kapat</button></div>`);
}
async function ensureLibCorpus(id) {
  if (id === CORPUS?.kutuphane?.id || lib.corpus[id]) return;
  lib.corpus[id] = await api(`/api/kutuphaneler/${encodeURIComponent(id)}/belgeler`);
}
function fetchLibDoc(mevzuatId) {
  return api(`/api/library/document?mevzuat_id=${encodeURIComponent(mevzuatId)}&kutuphane=${encodeURIComponent(libViewId())}`);
}

/* =====================================================================
   DÜZENLEME
   ===================================================================== */
async function loadLibDetail(id) {
  try { const d = await api(`/api/kutuphaneler/${encodeURIComponent(id)}`); lib.detail = d; lib.dirty = new Set(); lib.openRows = new Set(); } catch (e) { toast(e.message, 'error'); lib.tab = 'belgeler'; }
  if (ui.page === 'library' && !ui.libDoc) render();
}
function libEditHTML() {
  const id = libViewId();
  if (lib.detail?.id !== id) { loadLibDetail(id); return '<div class="empty"><span class="spinner"></span></div>'; }
  const d = lib.detail, k = libById(id) || d;
  const busyNow = !!k.islem;
  return `
  <div id="libProgress">${libProgressHTML(k)}</div>
  <fieldset class="lib-edit" ${busyNow ? 'disabled' : ''}>
  <div class="card"><div class="lib-fields">
    <label>Kütüphane adı<input class="input" data-lib="ad" value="${esc(d.ad)}" maxlength="160"></label>
    <label>Kısa ad<input class="input" data-lib="kisa_ad" value="${esc(d.kisa_ad)}" maxlength="40"></label>
    <label>Kurumun metinlerde geçen adları <small>virgülle ayırın; atıflar bulunurken kullanılır</small><input class="input" data-lib="kurum_adlari" value="${esc((d.kurum_adlari || []).join(', '))}"></label></div>
    <label class="lib-about">Kütüphane tanıtımı <small>Yapay zekâ soruları bu bilgiyle yorumlar. Kurumun ne olduğunu, türünü (vakıf, devlet, şirket), organlarını ve kuruma özgü terimleri yazın. Kaydedince hemen geçerli olur, yeniden işleme gerekmez.</small>
      <textarea class="input" data-lib="tanitim" rows="6" maxlength="4000" placeholder="Bu mevzuat ... Üniversitesine aittir. Vakıf üniversitesidir; en üst karar organı mütevelli heyettir. Öğrenciler ders ücreti öder...">${esc(d.tanitim || '')}</textarea></label></div>
  <label class="lib-drop" id="libDrop"><input type="file" id="libFiles" multiple accept=".pdf,.docx,.txt" hidden>
    <strong>Belge ekle</strong><span>PDF, Word (.docx) ya da metin dosyalarını buraya bırakın veya tıklayıp seçin. Ad, tür ve seviye dosyadan önerilir.</span><span id="libUpload">${esc(lib.upload || '')}</span></label>
  <div class="card"><div class="card-head"><h3>Belgeler (${d.belgeler.length})</h3>
    <input class="input" id="libDocFilter" style="max-width:280px" placeholder="Belgelerde ara..." value="${esc(lib.docFilter)}"></div>
    <div id="libDocRows">${libDocRowsHTML()}</div></div>
  <div class="lib-save"><button class="btn btn-ghost btn-sm" data-act="libDelete">Kütüphaneyi sil</button>
    <div class="actions"><small>Kaydedince belgeler maddelere ayrılır, atıf grafı ve arama vektörleri yenilenir.</small>
    <button class="btn btn-primary" data-act="libSave">Kaydet</button></div></div></fieldset>`;
}
function libProgressHTML(k) {
  if (k.islem) {
    const pct = k.islem.toplam > 1 ? Math.round((100 * k.islem.n) / k.islem.toplam) : null;
    return `<div class="lib-progress"><span class="spinner"></span><div><strong>${esc(k.islem.asama_adi)}${pct === null ? '...' : ` · %${pct}`}</strong>
      <div class="lib-track"><i style="width:${pct ?? 5}%"></i></div><small>Bu sırada kütüphanenin yayındaki sürümü kullanılmaya devam eder.</small></div></div>`;
  }
  if (k.hata) return `<div class="lib-progress error"><div><strong>Son işleme tamamlanamadı</strong><small>${esc(k.hata)}</small></div><button class="btn btn-outline btn-sm" data-act="libRebuild">Yeniden dene</button></div>`;
  return '';
}
function libDocRowsHTML() {
  const d = lib.detail, q = trLower(lib.docFilter);
  const rows = d.belgeler.filter((b) => !q || trLower(`${b.ad} ${b.dosya}`).includes(q));
  return rows.map(libDocRowHTML).join('') || `<div class="empty">${d.belgeler.length ? 'Eşleşen belge yok.' : 'Henüz belge yok. Yukarıdan dosya ekleyin.'}</div>`;
}
function libDocRowHTML(b) {
  const id = esc(b.belge_id), r = b.rapor, open = lib.openRows.has(b.belge_id), o = lib.detail.secenekler;
  const sel = (name, options, value) => `<select class="input" data-doc="${id}" data-field="${name}">${Object.entries(options).map(([k, v]) => `<option value="${esc(k)}" ${String(value) === String(k) ? 'selected' : ''}>${esc(v)}</option>`).join('')}</select>`;
  const notes = r ? [r.hata, ...(r.uyarilar || [])].filter(Boolean) : [];
  const info = r ? (r.hata ? pill('İşlenemedi', 'red') : `<small>${r.madde} madde</small>${notes.length ? pill(`${notes.length} not`, 'amber') : ''}`) : pill('Yeni', 'blue');
  const modes = o.ayristirmalar[b.ayristirma] ? o.ayristirmalar : { ...o.ayristirmalar, [b.ayristirma]: 'Belgeye özel' };
  return `<div class="lib-doc" id="doc-${id}"><div class="lib-doc-main">
      <input class="input" data-doc="${id}" data-field="ad" value="${esc(b.ad)}" title="${esc(b.dosya)}" aria-label="Belge adı">
      ${sel('norm_seviyesi', o.seviyeler, b.norm_seviyesi)}
      <label class="lib-lock" title="Kilitli belgenin maddeleri değiştirilemez, yalnızca denetimde dayanak olur"><input type="checkbox" data-doc="${id}" data-field="degistirilemez" ${b.degistirilemez ? 'checked' : ''}> 🔒 Değiştirilemez</label>
      <span class="lib-doc-info">${info}</span>
      <button class="btn btn-ghost btn-sm" data-act="libDocMore" data-arg="${id}" aria-expanded="${open}">${open ? 'Kapat' : 'Ayrıntı'}</button></div>
    ${open ? `<div class="lib-doc-more">
      ${notes.length ? `<ul class="lib-notes">${notes.map((n) => `<li>${esc(n)}</li>`).join('')}</ul>` : ''}
      <div class="lib-fields">
      <label>Kısa ad<input class="input" data-doc="${id}" data-field="kisa_ad" value="${esc(b.kisa_ad)}"></label>
      <label>Tür<input class="input" list="docTypes" data-doc="${id}" data-field="norm_turu" value="${esc(b.norm_turu)}"></label>
      <label>Yürürlük tarihi<input type="date" class="input" data-doc="${id}" data-field="yururluk_tarihi" value="${esc(b.yururluk_tarihi || '')}"></label>
      <label>Durum${sel('durum', { yururlukte: 'Yürürlükte', mulga: 'Yürürlükten kalktı (kullanılmaz)' }, b.durum)}</label>
      <label>Alınacak maddeler${sel('kapsam', o.kapsamlar, b.kapsam)}</label>
      <label>Seçilen maddeler <small>yalnızca "Seçilen maddeler" için</small><input class="input" data-doc="${id}" data-field="secili_maddeler" value="${esc(b.secili_maddeler || '')}" placeholder="1-5, 12, geçici 3"></label>
      <label>Ayrıştırma${sel('ayristirma', modes, b.ayristirma)}</label>
      <label>Diğer adları <small>virgülle; metinlerde böyle anılıyorsa</small><input class="input" data-doc="${id}" data-field="takma_adlar" value="${esc((b.takma_adlar || []).join(', '))}"></label>
      <label>Kaynak<input class="input" data-doc="${id}" data-field="kaynak" value="${esc(b.kaynak || '')}"></label></div>
      <div class="actions"><small>Dosya: ${esc(b.dosya)}</small><button class="btn btn-danger-outline btn-sm" data-act="libDocDelete" data-arg="${id}">Belgeyi çıkar</button></div></div>` : ''}</div>`;
}
/* Form alanı değişince taslağa yazılır (kaydedilene kadar sunucuya gitmez) */
function libFieldChanged(el) {
  const d = lib.detail;
  if (!d) return;
  if (el.dataset.lib) { d[el.dataset.lib] = el.dataset.lib === 'kurum_adlari' ? el.value.split(',').map((x) => x.trim()).filter(Boolean) : el.value; return; }
  const b = d.belgeler.find((x) => x.belge_id === el.dataset.doc);
  if (!b) return;
  const f = el.dataset.field;
  b[f] = el.type === 'checkbox' ? el.checked : f === 'norm_seviyesi' ? Number(el.value) : f === 'takma_adlar' ? el.value.split(',').map((x) => x.trim()).filter(Boolean) : el.value;
  lib.dirty.add(b.belge_id);
  if (f === 'norm_seviyesi') {
    // Üst kurum düzenlemesi ve üstü kilitli önerilir; kullanıcı ayrıca değiştirebilir
    b.degistirilemez = b.norm_seviyesi <= 3;
    const box = document.querySelector(`[data-doc="${CSS.escape(b.belge_id)}"][data-field="degistirilemez"]`);
    if (box) box.checked = b.degistirilemez;
  }
}
async function uploadLibFiles(files) {
  const id = lib.detail?.id, all = [...(files || [])];
  if (!id || !all.length) return;
  const errors = [];
  let n = 0;
  for (const f of all) {
    lib.upload = `Yükleniyor: ${++n}/${all.length} · ${f.name}`;
    if ($('#libUpload')) $('#libUpload').textContent = lib.upload;
    try {
      const res = await fetch(`/api/kutuphaneler/${encodeURIComponent(id)}/belge?ad=${encodeURIComponent(f.name)}`, { method: 'POST', body: f, credentials: 'same-origin', headers: { 'Content-Type': 'application/octet-stream' } });
      const data = await res.json().catch(() => null);
      if (res.status === 401) { showLogin(sessionClosedMessage(data)); return; }
      if (!res.ok) throw new Error(data?.detail || 'Yüklenemedi.');
      if (lib.detail?.id === id) lib.detail.belgeler.unshift(data.belge);
    } catch (e) { errors.push(`${f.name}: ${e.message}`); }
  }
  lib.upload = null;
  if (errors.length) openModal(`<div class="modal-head"><h2>${errors.length} dosya eklenemedi</h2><button class="close" data-act="confirmClose">×</button></div><ul class="lib-notes">${errors.map((e) => `<li>${esc(e)}</li>`).join('')}</ul><div class="modal-foot"><button class="btn btn-primary" data-act="confirmClose">Tamam</button></div>`);
  if (all.length > errors.length) toast(`${all.length - errors.length} belge eklendi. Seviyeleri kontrol edip kaydedin.`, 'success');
  await loadLibraries();
}

/* İşlenen kütüphaneler bitene kadar izlenir */
async function pollLibraries() {
  if (lib.polling) return;
  lib.polling = true;
  try {
    for (;;) {
      const active = (lib.list || []).filter((k) => k.islem);
      if (!active.length || !ME) break;
      await new Promise((r) => setTimeout(r, LIB_POLL_MS));
      for (const k of active) {
        let d;
        try { d = await api(`/api/kutuphaneler/${encodeURIComponent(k.id)}/durum`); } catch (_) { return; }
        Object.assign(k, d);
        if (d.islem) { if (k.id === libViewId() && $('#libProgress')) $('#libProgress').innerHTML = libProgressHTML(k); } else await libraryFinished(k);
      }
    }
  } finally { lib.polling = false; }
}
async function libraryFinished(k) {
  delete lib.corpus[k.id];
  if (lib.detail?.id === k.id) lib.detail = null;
  if (k.hata) toast(`${k.ad}: işleme tamamlanamadı.`, 'error');
  else toast(`${k.ad} hazır: ${k.belge_sayisi} belge, ${k.madde_sayisi} madde, ${k.atif_sayisi} atıf.`, 'success');
  // Masa boşsa yeni sürüme hemen geçilir; açık proje başladığı sürümle sürer, yeniden açılınca güncellenir
  if (!k.hata && k.id === S?.kutuphane?.id && !S.current_project_id) {
    try { S = await api(`/api/kutuphaneler/${encodeURIComponent(k.id)}/sec`, {}); } catch (_) { /* meşgulse sonraki işlemde geçilir */ }
  }
  renderLibPicker();
  if (ui.page === 'library' && !ui.libDoc) render(); else syncCorpus();
}

const LIBRARY_ACTIONS = {
  libView: (id) => { if (lib.viewId !== id) { lib.viewId = id; lib.graphDoc = null; lib.graphArticle = null; ui.libSearch = ''; ui.libLevel = ''; if (lib.tab === 'duzenle' && libById(id)?.hazir) lib.tab = 'belgeler'; } render(); },
  libTab: (t) => { lib.tab = t; lib.graphDoc = null; lib.graphArticle = null; render(); },
  libSelect: (id) => selectLibrary(id),
  libDefault: async (id) => {
    const yes = await confirmBox('Ana kütüphane değişsin mi?', 'Kütüphane seçmemiş kullanıcılar bundan sonra bu kütüphaneyle çalışır.', 'Ana kütüphane yap');
    if (!yes) return;
    const r = await busy('Kaydediliyor...', '', () => api(`/api/kutuphaneler/${encodeURIComponent(id)}/varsayilan`, {}));
    if (r) { lib.list = r.kutuphaneler; render(); }
  },
  libGraphBack: () => { lib.graphDoc = null; lib.graphArticle = null; render(); },
  libGraphDoc: (id) => { lib.graphDoc = id; lib.graphArticle = null; render(); },
  libGraphRead: (id) => openGraphArticle(id),
  graphArticle: (id) => { if ($('#graphBox')) { ui.graphFocus = id; drawGraph(); } else showLibArticle(id); },
  edgeGroup: (g) => { if (graphHidden.has(g)) graphHidden.delete(g); else graphHidden.add(g); if ($('#graphBox')) drawGraph(); else paintLibGraph(); },
  confirmClose: () => { $('#modalRoot').innerHTML = ''; },  // graf arkada durur; closeModal onu kapatırdı
  libNew: () => openModal(`<div class="modal-head"><h2>Yeni kütüphane</h2><button class="close" data-act="confirmClose">×</button></div>
      <div class="lib-fields one"><label>Ad<input class="input" id="libNewName" maxlength="160" placeholder="Örn. Ankara Üniversitesi"></label>
      <label>Kısa ad<input class="input" id="libNewShort" maxlength="40" placeholder="Örn. Ankara Ü."></label>
      ${isAdmin() ? '<label class="lib-lock"><input type="checkbox" id="libNewShared" checked> Bütün kullanıcılar kullanabilsin</label>' : ''}</div>
      <div class="modal-foot"><button class="btn btn-outline" data-act="confirmClose">Vazgeç</button><button class="btn btn-primary" data-act="libCreate">Oluştur</button></div>`),
  libCreate: async () => {
    const body = { ad: $('#libNewName').value.trim(), kisa_ad: $('#libNewShort').value.trim(), ortak: !!$('#libNewShared')?.checked };
    if (body.ad.length < 2) { toast('Kütüphane adını yazın.', 'error'); return; }
    const r = await busy('Oluşturuluyor...', '', () => api('/api/kutuphaneler', body));
    if (!r) return;
    $('#modalRoot').innerHTML = '';
    Object.assign(lib, { viewId: r.id, tab: 'duzenle', detail: r, docFilter: '', openRows: new Set(), dirty: new Set() });
    await loadLibraries();
  },
  libDocMore: (id) => {
    if (lib.openRows.has(id)) lib.openRows.delete(id); else lib.openRows.add(id);
    const b = lib.detail.belgeler.find((x) => x.belge_id === id);
    document.getElementById(`doc-${id}`).outerHTML = libDocRowHTML(b);
  },
  libDocDelete: async (id) => {
    const b = lib.detail.belgeler.find((x) => x.belge_id === id);
    const yes = await confirmBox('Belge çıkarılsın mı?', `“${b.ad}” ve yüklenen dosyası kütüphaneden silinir. Aramadan ve graftan çıkması için sonra kaydedin.`, 'Çıkar', true);
    if (!yes) return;
    const r = await busy('Çıkarılıyor...', '', () => api(`/api/kutuphaneler/${encodeURIComponent(lib.detail.id)}/belge/${encodeURIComponent(id)}`, undefined, 'DELETE'));
    if (r) { lib.detail.belgeler = lib.detail.belgeler.filter((x) => x.belge_id !== id); await loadLibraries(); render(); }
  },
  libSave: async () => {
    const d = lib.detail;
    const fields = ['belge_id', 'ad', 'kisa_ad', 'norm_turu', 'norm_seviyesi', 'degistirilemez', 'yururluk_tarihi', 'kaynak', 'durum', 'ayristirma', 'kapsam', 'secili_maddeler', 'takma_adlar'];
    const belgeler = d.belgeler.filter((b) => lib.dirty.has(b.belge_id)).map((b) => Object.fromEntries(fields.map((f) => [f, b[f]])));
    const r = await busy('Kaydediliyor...', '', () => api(`/api/kutuphaneler/${encodeURIComponent(d.id)}`, { ad: d.ad, kisa_ad: d.kisa_ad, kurum_adlari: d.kurum_adlari, tanitim: d.tanitim || '', belgeler }, 'PUT'));
    if (!r) return;
    lib.dirty = new Set(); lib.detail = r;
    delete lib.corpus[d.id];
    if (CORPUS?.kutuphane?.id === d.id) { CORPUS.tanitim = r.tanitim; Object.assign(CORPUS.kutuphane, { ad: r.ad, kisa_ad: r.kisa_ad }); }
    toast(r.islem ? 'Kaydedildi, kütüphane işleniyor.' : 'Kaydedildi.', 'success');
    ui.scrollTarget = { sel: '#libProgress', flash: false };
    await loadLibraries();
  },
  libRebuild: async () => { const r = await busy('Başlatılıyor...', '', () => api(`/api/kutuphaneler/${encodeURIComponent(libViewId())}/isle`, {})); if (r) await loadLibraries(); },
  libDelete: async () => {
    const d = lib.detail;
    const yes = await confirmBox('Kütüphane silinsin mi?', `“${d.ad}” listeden kalkar. Bu kütüphanede açılmış projeler artık açılamaz.`, 'Sil', true);
    if (!yes) return;
    const r = await busy('Siliniyor...', '', () => api(`/api/kutuphaneler/${encodeURIComponent(d.id)}`, undefined, 'DELETE'));
    if (r) { Object.assign(lib, { list: r.kutuphaneler, viewId: null, detail: null, tab: 'belgeler' }); render(); renderLibPicker(); }
  }
};
document.addEventListener('dragover', (e) => { if (e.target.closest?.('#libDrop')) { e.preventDefault(); $('#libDrop').classList.add('over'); } });
document.addEventListener('dragleave', (e) => { if (e.target.closest?.('#libDrop')) $('#libDrop').classList.remove('over'); });
document.addEventListener('drop', (e) => { if (e.target.closest?.('#libDrop')) { e.preventDefault(); $('#libDrop').classList.remove('over'); if (!libById(libViewId())?.islem) uploadLibFiles(e.dataTransfer.files); } });
