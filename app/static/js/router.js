/* router.js — Sayfa yönlendirme, durum uygulama, render() ve eylem sonrası yönlendirme (reveal).
   Ortak durum ve yardımcılar core.js'tedir; yükleme sırası index.html'dedir. */
'use strict';

/* ---------------------------- Yönlendirme ---------------------------- */
function isAdmin() { return ME?.role === 'yonetici'; }
function isStudent() { return ME?.role === 'ogrenci'; }
function pageFromHash() { let p = (location.hash || '').replace('#/', ''); p = PAGE_ALIAS[p] || p; if ((p === 'admin' || p === 'llm') && !isAdmin()) return 'chat'; if (isStudent() && !STUDENT_PAGES.includes(p)) return 'chat'; return PAGES[p] ? p : 'chat'; }
// Sayfa hemen değişir: navigate'ten sonra çağrılan render() doğrudan yeni sayfayı çizer; böylece kaydırma
// hedefi ve imleç konumu kaybolmaz
function navigate(page) { page = PAGE_ALIAS[page] || page; if (location.hash !== `#/${page}`) { location.hash = `#/${page}`; ui.page = pageFromHash(); } else { ui.page = page; render(); } }
window.addEventListener('hashchange', () => {
  const p = pageFromHash();
  if (p === ui.page && ui.lastPage === p) return;  // navigate + render ile zaten çizildi
  ui.page = p;
  if (ME && S) render();
});

function applyState(data, { silent = false } = {}) {
  if (!data) return;
  S = data;
  if (!silent || ['editor', 'projects'].includes(ui.page)) render();
  maybeRunCascade();
}

function render() {
  syncCorpus();
  // Orta kaydırma çubuğu sürüklenirken ekran yeniden çizilmez (çubuk elden kaçmasın); bırakınca çizilir
  if (ui.railDrag) { ui.renderPending = true; return; }
  ui.renderPending = false;
  // Proje ekranı Projeler menüsünün altındadır
  const navPage = ui.page === 'editor' ? 'projects' : ui.page;
  document.querySelectorAll('.nav-item').forEach((a) => a.classList.toggle('active', a.dataset.page === navPage));
  $('#crumb').textContent = ui.page === 'editor' ? `Projeler / ${projectLabel()}` : (ui.page === 'chat' && isStudent() ? 'Soru Sor' : PAGES[ui.page] || '');
  const badge = $('#navEditorBadge');
  const pending = (S?.cascade_queue || []).filter((q) => !['ONAYLANDI', 'ONAYLANMADI'].includes(q.status)).length;
  if (S?.primary_approved && pending) { badge.textContent = pending; badge.classList.remove('hidden'); } else badge.classList.add('hidden');
  const keep = captureViewerScroll();
  const listTop = $('#articleList')?.scrollTop;
  const winTop = window.scrollY;
  // Odaktaki yazı kutusu hatırlanır: arka plandan gelen yeniden çizimde imleç kaçmasın
  const act = document.activeElement;
  const keepFocus = act && act.id && (act.tagName === 'INPUT' || act.tagName === 'TEXTAREA') && ui.lastPage === ui.page
    ? { id: act.id, s: act.selectionStart, e: act.selectionEnd } : null;
  const v = $('#view');
  const renderers = { projects: renderProjects, chat: renderChat, editor: renderEditor, library: renderLibrary, sartname: renderSartname, destek: renderDestek, dilekce: renderDilekce, admin: renderAdmin, llm: renderLlmSettings };
  (renderers[ui.page] || renderChat)(v);
  const nf = keepFocus && document.getElementById(keepFocus.id);
  if (nf && document.activeElement !== nf) {
    nf.focus({ preventScroll: true });
    try { nf.setSelectionRange(Math.min(keepFocus.s, nf.value.length), Math.min(keepFocus.e, nf.value.length)); } catch (_) { /* seçim desteklenmeyen alan */ }
  }
  setupViewers(keep);
  setupRail();
  // Aynı ekranda yeniden çizimde sol madde listesi ve sayfa konumu korunur (zıplama olmasın).
  // Yeni içeriğe doğru yumuşak kaydırma sürerken araya giren çizim kaydırmayı kesmesin.
  if (listTop !== undefined && $('#articleList')) $('#articleList').scrollTop = listTop;
  if (Date.now() >= ui.revealUntil) { if (ui.lastPage === ui.page) window.scrollTo(0, winTop); else window.scrollTo(0, 0); }
  ui.lastPage = ui.page;
  // Eş madde aşaması başlayınca (arama ya da sorular) sayfa eş madde bölümüne kayar
  const phase = ui.page === 'editor' ? S?.peer_phase : null;
  if (phase && phase !== ui.lastPeerPhase && ['ARANIYOR', 'SORULUYOR'].includes(phase) && ui.lastPeerPhase !== undefined) ui.scrollTarget = ui.scrollTarget || '#peerSection';
  if (ui.page === 'editor') ui.lastPeerPhase = phase;
  // Bağlı maddelerde sıradaki madde kendiliğinden açıldıysa başlığı kısa süre vurgulanır (madde değişti)
  const activeId = ui.page === 'editor' ? S?.active_madde_id || null : undefined;
  if (activeId && ui.lastActiveMadde && activeId !== ui.lastActiveMadde && !ui.scrollTarget) ui.scrollTarget = { sel: '#wsHead', scroll: false };
  if (activeId !== undefined) ui.lastActiveMadde = activeId;
  if (ui.scrollTarget) {
    const t = ui.scrollTarget;
    ui.scrollTarget = null;
    requestAnimationFrame(() => reveal(t));
  }
}

/* Yönlendirme: bir eylemden sonra yeni çıkan ya da değişen bölüm kullanıcıya gösterilir.
   t: seçici, seçici listesi (ilk bulunan) ya da { sel, focus, scroll, flash, also }.
   - Bölüm ekranda değilse yumuşakça oraya kaydırılır (üstteki sabit çubuk payı CSS'te: scroll-padding-top)
   - Bölüm 1,5 sn hafifçe vurgulanır; "also" verilirse o öğe de vurgulanır (örn. önerilen metin kartı)
   - focus verilirse imleç o alana konur (sayfa kaydırılmadan) */
const REDUCED_MOTION = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
function reveal(t) {
  if (!t) return;
  if (typeof t === 'string' || Array.isArray(t)) t = { sel: t };
  const pick = (s) => [].concat(s || []).map((x) => (typeof x === 'string' ? $(x) : x)).find(Boolean) || null;
  const el = pick(t.sel);
  if (el && t.scroll !== false && t.block === 'nearest') {
    ui.revealUntil = Date.now() + 900;
    el.scrollIntoView({ behavior: REDUCED_MOTION ? 'auto' : 'smooth', block: 'nearest' });
  } else if (el && t.scroll !== false) {
    const r = el.getBoundingClientRect();
    const top = 72, vh = window.innerHeight;
    // Başı üst kısımda görünüyorsa ya da tamamı ekrandaysa kaydırılmaz
    const visible = t.always ? Math.abs(r.top - 84) < 24 : r.top >= top && (r.bottom <= vh || r.top <= vh * 0.45);
    if (!visible) {
      ui.revealUntil = Date.now() + 900;
      el.scrollIntoView({ behavior: REDUCED_MOTION ? 'auto' : 'smooth', block: 'start' });
    }
  }
  if (t.flash !== false) [el, pick(t.also)].forEach(flashEl);
  const f = pick(t.focus);
  if (f) f.focus({ preventScroll: true });
}
function flashEl(el) {
  if (!el) return;
  el.classList.remove('reveal-flash');
  void el.offsetWidth;  // animasyonu yeniden başlat
  el.classList.add('reveal-flash');
  setTimeout(() => el.classList.remove('reveal-flash'), 1700);
}
/* Proje / madde açılınca kalınan yere gidilir: aşamaya göre komut kutusu, madde arama,
   karşılaştırma ya da "Bitir ve indir" bölümü */
function landingTarget() {
  const st = currentStage();
  if (st === 1) return { focus: '#cmdInput', scroll: false, flash: false };
  if (st === 2) return { focus: '#articleSearch', scroll: false, flash: false };
  if (st === 6) return { sel: '#doneCard', always: true };
  if (activeQueueItem()?.status === 'ONERI') return { sel: '#peerView', always: true };
  return { sel: '#wsHead', always: true, focus: st <= 4 ? '#cmdInput' : null };
}
/* Komut / elle düzenleme sonucu: uyarı ya da bilgi kutusu varsa ona, yoksa karşılaştırmaya;
   önerilen metin kartı da vurgulanır */
function resultTarget() { return { sel: ['#turnBanner', '#wsHead'], also: '#focus-right' }; }
