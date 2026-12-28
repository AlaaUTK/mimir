/* viewer.js — Belge görüntüleyici, panellerin birlikte kayması ve ortak kaydırma çubuğu.
   Ortak durum ve yardımcılar core.js'tedir; yükleme sırası index.html'dedir. */
'use strict';

/* =====================================================================
   PDF BENZERİ BELGE GÖRÜNTÜLEYİCİ
   Belgenin tüm maddeleri silik olarak, hedef madde ise ortada vurgulu kart olarak
   gösterilir. Sol/sağ paneller birlikte kayar; hedef madde ekrandan çıkınca köşede
   "Hedef maddeye dön" oku belirir.
   ===================================================================== */
function articleTitle(m) { return `${m.madde_no || ''} – ${m.madde_basligi || ''}`.replace(/ – $/, ''); }

async function ensureDoc(mevzuatId) {
  if (!mevzuatId || ui.docCache[mevzuatId] || ui.docLoading.has(mevzuatId)) return;
  ui.docLoading.add(mevzuatId);
  try {
    ui.docCache[mevzuatId] = await api(`/api/library/document?mevzuat_id=${encodeURIComponent(mevzuatId)}`);
    if (ui.page === 'editor') render();
  } catch (_) { /* tam belge alınamazsa komşu maddelerle devam edilir */ } finally { ui.docLoading.delete(mevzuatId); }
}

/* articles: belgedeki maddeler; focusHTML: hedef maddenin kartı; opts.clickable: maddeye tıklayınca seç;
   opts.changed: {madde_id: yeni metin} (onaylanmış değişikliği olan diğer maddeler) */
function docPageHTML(docTitle, articles, targetId, focusHTML, opts = {}) {
  const out = [`<div class="pdf-doc-title">${esc(docTitle)}</div>`];
  if (opts.note) out.push(`<div class="viewer-loading">${esc(opts.note)}</div>`);
  let lastBolum = null;
  for (const m of articles) {
    const bolum = m.bolum || '';
    if (m.madde_id === targetId) { out.push(focusHTML); lastBolum = bolum; continue; }
    if (bolum && bolum !== lastBolum) out.push(`<div class="pdf-bolum" style="opacity:.45">${esc(bolum)}</div>`);
    lastBolum = bolum;
    const changed = opts.changed && opts.changed[m.madde_id];
    const titleHTML = `<div class="pdf-art-title">${esc(articleTitle(m))}${changed ? '<span class="changed-tag">ONAYLI DEĞİŞİKLİK</span>' : ''}</div>`;
    const bodyHTML = `<div class="pdf-art-body">${esc(changed || m.tam_metin || '')}</div>`;
    if (opts.clickable) out.push(`<div class="pdf-article clickable" data-act="preselect" data-arg="${esc(m.madde_id)}" title="Bu maddeyi seçmek için tıklayın">${titleHTML}${bodyHTML}</div>`);
    else out.push(`<div class="pdf-article ${changed ? 'changed' : 'faded'}">${titleHTML}${bodyHTML}</div>`);
  }
  return out.join('');
}

function viewerHTML(side, headTitle, headRight, pageInner) {
  return `<div class="viewer"><div class="viewer-head"><span>${headTitle}</span>${headRight || ''}</div>
    <div class="viewer-scroll" id="vs-${side}"><div class="pdf-page">${pageInner}</div></div>
    <button class="jump-btn hidden" id="jump-${side}" data-act="jumpTarget" data-arg="${side}">↑ Hedef maddeye dön</button></div>`;
}

function viewerKey() { return `${ui.page}|${S?.active_madde_id || ''}|${S?.preselected_madde_id || ''}|${S?.selected_mevzuat_id || ''}|${ui.reviewPreview?.madde_id || ''}`; }

function captureViewerScroll() {
  const offsets = {};
  ['left', 'right', 'main'].forEach((s) => {
    const sc = document.getElementById(`vs-${s}`);
    const f = document.getElementById(`focus-${s}`);
    if (sc && f) offsets[s] = sc.scrollTop - f.offsetTop;
  });
  return Object.keys(offsets).length ? { key: viewerKey(), offsets } : null;
}

function centerTop(sc, f) { return Math.max(0, f.offsetTop - Math.max(40, (sc.clientHeight - f.offsetHeight) / 2)); }

function setupViewers(keep) {
  const anchor = ui.scrollAnchor;
  ui.scrollAnchor = null;
  ['left', 'right', 'main'].forEach((s) => {
    const sc = document.getElementById(`vs-${s}`);
    const f = document.getElementById(`focus-${s}`);
    if (!sc) return;
    if (f) {
      if (anchor && anchor.side === s) {
        // Kullanıcı sayfadaki bir maddeye tıkladıysa: o madde ekranda tıklandığı yerde kalsın (kayma olmasın)
        sc.scrollTop = Math.max(0, f.offsetTop - anchor.top);
      } else {
        const restore = keep && keep.key === viewerKey() && keep.offsets[s] !== undefined;
        sc.scrollTop = restore ? f.offsetTop + keep.offsets[s] : centerTop(sc, f);
      }
      ui.expectedScroll[s] = sc.scrollTop;
    }
    sc.addEventListener('scroll', () => { updateJump(s); syncScroll(s); }, { passive: true });
    updateJump(s);
  });
}

function updateJump(s) {
  const sc = document.getElementById(`vs-${s}`);
  const f = document.getElementById(`focus-${s}`);
  const btn = document.getElementById(`jump-${s}`);
  if (!sc || !btn) return;
  if (!f) { btn.classList.add('hidden'); return; }
  const top = f.offsetTop - sc.scrollTop;
  const visible = top < sc.clientHeight - 30 && top + f.offsetHeight > 30;
  btn.classList.toggle('hidden', visible);
  if (!visible) btn.textContent = top < 0 ? '↑ Hedef maddeye dön' : '↓ Hedef maddeye dön';
}

/* Sol (orijinal) ve sağ (taslak) paneli hedef maddeye göre hizalı tutar.
   Kodla yapılan kaydırmanın oluşturduğu "yankı" olayı, beklenen konum (expectedScroll) ile
   tanınıp yok sayılır; böylece paneller birbirini geri kaydırıp animasyonu kesmez. */
function syncScroll(s) {
  if (s !== 'left' && s !== 'right') return;
  const sc = document.getElementById(`vs-${s}`);
  if (!sc) return;
  const expected = ui.expectedScroll[s];
  if (expected !== undefined && expected !== null && Math.abs(sc.scrollTop - expected) <= 1) { ui.expectedScroll[s] = null; return; }
  if (Date.now() < ui.syncPauseUntil) return;
  const other = s === 'left' ? 'right' : 'left';
  const f = document.getElementById(`focus-${s}`);
  const osc = document.getElementById(`vs-${other}`), of = document.getElementById(`focus-${other}`);
  if (!f || !osc || !of) return;
  osc.scrollTop = of.offsetTop + (sc.scrollTop - f.offsetTop);
  ui.expectedScroll[other] = osc.scrollTop;
  updateJump(other);
}

/* Karşılaştırma ekranının ortasındaki ortak kaydırma çubuğu.
   Panellerin kendi tekerlek kaydırması kapalıdır (CSS: .compare.has-rail .viewer-scroll), böylece fare
   panelin üzerindeyken tekerlek sayfayı kaydırır. Karşılaştırma yalnızca bu çubukla kayar: üzerinde
   tekerlek, tutup çekme, boş yere tıklama ya da (odaktayken) ok / Page Up-Down / Home-End tuşları.
   Çubuk sol paneli sürer; sağ panel syncScroll ile hedef maddeye hizalı izler. */
function railHTML() {
  return `<div class="vrail" id="vrail" role="scrollbar" tabindex="0" aria-orientation="vertical" aria-controls="vs-left vs-right"
    aria-label="Karşılaştırmayı kaydır" title="Karşılaştırmayı kaydırın: tekerlek ya da tutup çekin">
    <div class="vrail-cap" aria-hidden="true">⇅</div>
    <div class="vrail-track"><div class="vrail-thumb"></div></div></div>`;
}
function setupRail() {
  const rail = document.getElementById('vrail');
  const sc = document.getElementById('vs-left');
  ui.railLayout = null;
  if (!rail || !sc) return;
  const track = rail.querySelector('.vrail-track');
  const thumb = rail.querySelector('.vrail-thumb');
  const cap = rail.querySelector('.vrail-cap');
  const geom = () => {
    const max = Math.max(0, sc.scrollHeight - sc.clientHeight);
    const th = track.clientHeight;
    const size = max > 0 ? Math.min(th, Math.max(44, (th * sc.clientHeight) / sc.scrollHeight)) : th;
    return { max, th, size, room: Math.max(1, th - size) };
  };
  const layout = () => {
    // İz, panellerin kaydırma alanıyla aynı hizada (başlık şeridinin altında) durur
    const rr = rail.getBoundingClientRect(), sr = sc.getBoundingClientRect();
    track.style.top = `${sr.top - rr.top}px`;
    track.style.height = `${sr.height}px`;
    if (cap) cap.style.height = `${sr.top - rr.top}px`;
    const g = geom();
    thumb.style.height = `${g.size}px`;
    thumb.style.transform = `translateY(${g.max ? (g.room * sc.scrollTop) / g.max : 0}px)`;
    rail.classList.toggle('disabled', !g.max);
    rail.setAttribute('aria-valuenow', String(g.max ? Math.round((100 * sc.scrollTop) / g.max) : 0));
  };
  const scrollBy = (dy) => { sc.scrollTop = Math.max(0, Math.min(geom().max, sc.scrollTop + dy)); };
  let raf = 0;
  sc.addEventListener('scroll', () => { if (!raf) raf = requestAnimationFrame(() => { raf = 0; layout(); }); }, { passive: true });
  rail.addEventListener('wheel', (e) => {
    e.preventDefault();
    scrollBy(e.deltaMode === 1 ? e.deltaY * 32 : e.deltaMode === 2 ? e.deltaY * sc.clientHeight : e.deltaY);
  }, { passive: false });
  rail.addEventListener('pointerdown', (e) => {
    if (e.button !== 0) return;
    e.preventDefault();
    rail.focus({ preventScroll: true });
    const g = geom();
    if (!g.max) return;
    const tr = track.getBoundingClientRect();
    let grab = e.clientY - thumb.getBoundingClientRect().top;
    // Boş iz üzerine tıklandıysa tutamaç tıklanan yere gelir ve oradan sürüklenmeye devam edilir
    if (e.target !== thumb) {
      grab = g.size / 2;
      sc.scrollTop = ((e.clientY - tr.top - grab) / g.room) * g.max;
    }
    ui.railDrag = { grab };
    rail.classList.add('dragging');
    rail.setPointerCapture(e.pointerId);
  });
  rail.addEventListener('pointermove', (e) => {
    if (!ui.railDrag) return;
    const g = geom();
    const tr = track.getBoundingClientRect();
    sc.scrollTop = Math.max(0, Math.min(g.max, ((e.clientY - tr.top - ui.railDrag.grab) / g.room) * g.max));
  });
  rail.addEventListener('pointerup', railDragEnd);
  rail.addEventListener('pointercancel', railDragEnd);
  rail.addEventListener('keydown', (e) => {
    const page = sc.clientHeight * 0.9;
    const map = { ArrowDown: 48, ArrowUp: -48, PageDown: page, PageUp: -page, Home: -Infinity, End: Infinity };
    if (!(e.key in map)) return;
    e.preventDefault();
    const d = map[e.key];
    if (d === -Infinity) sc.scrollTop = 0; else if (d === Infinity) sc.scrollTop = geom().max; else scrollBy(d);
  });
  ui.railLayout = layout;
  layout();
}
function railDragEnd() {
  if (!ui.railDrag) return;
  ui.railDrag = null;
  document.getElementById('vrail')?.classList.remove('dragging');
  if (ui.renderPending) render();
}
window.addEventListener('resize', () => { if (ui.railLayout) ui.railLayout(); });
window.addEventListener('pointerup', railDragEnd);
window.addEventListener('blur', railDragEnd);
