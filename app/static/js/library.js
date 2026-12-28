/* library.js — Mevzuat Kütüphanesi.
   Ortak durum ve yardımcılar core.js'tedir; yükleme sırası index.html'dedir. */
'use strict';

/* =====================================================================
   MEVZUAT KÜTÜPHANESİ
   ===================================================================== */
/* Görüntülenen kütüphanenin belge listesi (sayfanın çerçevesi libraries.js'tedir) */
function libDocsHTML() {
  const c = libCorpus();
  if (!c) {
    const id = libViewId();
    if (id) ensureLibCorpus(id).then(() => { if (ui.page === 'library') render(); }).catch((e) => toast(e.message, 'error'));
    return '<div class="empty"><span class="spinner"></span></div>';
  }
  const used = LEVELS.filter((l) => c.documents.some((d) => d.norm_seviyesi === l));
  return `${c.tanitim ? `<div class="card lib-intro"><h3>Kütüphane hakkında</h3><p>${nl2br(c.tanitim)}</p></div>` : ''}<div class="legend lib-legend">${used.map(lvl).join('')}<span class="lvl">🔒 Değiştirilemez</span></div>
  <div class="card"><div class="searchbar"><input id="libSearch" class="input" placeholder="Mevzuat adında ara..." value="${esc(ui.libSearch)}">
    <select id="libLevel" class="input" style="max-width:220px"><option value="">Tüm norm seviyeleri</option>${used.map((l) => `<option value="${l}" ${String(ui.libLevel) === String(l) ? 'selected' : ''}>${esc(LEVEL[l])}</option>`).join('')}</select></div>
    <div id="libRows">${libRowsHTML()}</div></div>`;
}
function libRowsHTML() {
  const q = trLower(ui.libSearch);
  const rows = (libCorpus()?.documents || []).filter((d) => (!q || trLower(d.mevzuat_adi).includes(q)) && (!ui.libLevel || String(d.norm_seviyesi) === String(ui.libLevel)));
  return rows.map((d) => {
    const locked = !!d.degistirilemez;
    return `<div class="list-row"><span class="lvl lvl-${d.norm_seviyesi}" title="${esc(LEVEL[d.norm_seviyesi] || '')}"><i></i></span>
      <div class="row-main"><strong>${esc(d.mevzuat_adi)}</strong><small>${d.article_count} madde${locked ? ' · 🔒' : ''}</small></div>
      <div class="actions"><button class="btn btn-outline btn-sm" data-act="libOpen" data-arg="${esc(d.mevzuat_id)}">İncele</button></div></div>`;
  }).join('') || '<div class="empty">Aramanızla eşleşen belge yok.</div>';
}
function renderLibraryDoc(v) {
  const d = ui.libDoc;
  const locked = !libDocEditable(d);
  v.innerHTML = `
  <div class="page-head"><div><div class="eyebrow"><button class="text-link" data-act="libBack">← Kütüphane</button> / BELGE</div><h1>${esc(d.mevzuat_adi)}</h1>
    <p>${d.article_count} madde</p></div>
    <div class="actions">${lvl(d.norm_seviyesi)}${d.degistirilemez ? pill('Değiştirilemez', 'amber') : ''}</div></div>
  <div class="searchbar"><input id="libArticleSearch" class="input" placeholder="Bu belgede ara (madde no, başlık veya metin)..." value="${esc(ui.libArticleSearch)}"></div>
  <div class="viewer"><div class="viewer-scroll" style="height:auto;min-height:0;overflow:visible"><div class="pdf-page">
    <div class="pdf-doc-title">${esc(d.mevzuat_adi)}</div><div id="libArticles">${libArticlesHTML(d, locked)}</div></div></div></div>`;
}
// Düzenleme yalnızca çalışılan kütüphanede açılır
function libDocEditable(d) { return !d.degistirilemez && libViewId() === S?.kutuphane?.id; }
function libArticlesHTML(d, locked) {
  const q = trLower(ui.libArticleSearch);
  const rows = (d.maddeler || []).filter((m) => !q || trLower(`${m.madde_no} ${m.madde_basligi} ${m.tam_metin}`).includes(q));
  let lastBolum = null;
  return rows.map((m) => {
    const head = m.bolum && m.bolum !== lastBolum ? `<div class="pdf-bolum">${esc(m.bolum)}</div>` : '';
    lastBolum = m.bolum || lastBolum;
    return `${head}<div class="pdf-article"><div class="focus-top" style="margin:0"><div class="pdf-art-title" style="font-family:'Times New Roman',Times,serif">${esc(articleTitle(m))}</div>
      ${locked ? '' : `<button class="focus-btn" style="flex:none" data-act="editArticle" data-arg="${esc(m.madde_id)}" data-doc="${esc(d.mevzuat_id)}">Bu maddeyi düzenle</button>`}</div>
      <div class="pdf-art-body">${esc(m.tam_metin)}</div></div>`;
  }).join('') || '<div class="empty">Aramanızla eşleşen madde yok.</div>';
}
