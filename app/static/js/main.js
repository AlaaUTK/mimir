/* main.js — Olay bağlama ve açılış (en son yüklenir).
   Ortak durum ve yardımcılar core.js'tedir; yükleme sırası index.html'dedir. */
'use strict';

/* ---------------------------- Olay bağlama ---------------------------- */
document.addEventListener('click', (e) => {
  const nav = e.target.closest('.nav-item[data-page]');
  if (nav) { e.preventDefault(); if (nav.dataset.page === 'library') ui.libDoc = null; if (nav.dataset.page === 'sartname') Object.assign(ui.sart, { liste: null, belge: null, arama: null, sorgu: '' }); if (nav.dataset.page === 'destek') ui.destek.veri = null; navigate(nav.dataset.page); return; }
  const el = e.target.closest('[data-act]');
  if (!el) return;
  const fn = ACTIONS[el.dataset.act];
  if (fn) { e.preventDefault(); e.stopPropagation(); fn(el.dataset.arg, el, e); }
});

document.addEventListener('input', (e) => {
  const id = e.target.id;
  if (e.target.dataset.llmKey && e.target.type === 'range') {
    const it = llmSettingItem(e.target.dataset.llmKey);
    const out = document.getElementById(`llmVal-${e.target.dataset.llmKey}`);
    if (it && out) out.textContent = llmFmt(it, e.target.value);
    return;
  }
  if (id === 'cmdInput') ui.cmd = e.target.value;
  else if (e.target.dataset.dil || e.target.dataset.dilTaslak || id === 'dilYonerge') dilYazildi(e.target);
  else if (e.target.dataset.yanit) ui.destek.yanitlar[e.target.dataset.yanit] = e.target.value;
  else if (id === 'chatInput') ui.chat.draft = e.target.value;
  else if (id === 'docSearch') { ui.docSearch = e.target.value; $('#docGroups').innerHTML = docGroupsHTML(); }
  else if (id === 'articleSearch') { ui.articleSearch = e.target.value; const list = $('#articleList'); if (list) list.innerHTML = articleListHTML(S.selected_document_view?.maddeler || [], S.preselected_madde_id); }
  else if (id === 'libSearch') { ui.libSearch = e.target.value; $('#libRows').innerHTML = libRowsHTML(); }
  else if (id === 'libArticleSearch') { ui.libArticleSearch = e.target.value; const d = ui.libDoc; $('#libArticles').innerHTML = libArticlesHTML(d, !libDocEditable(d)); }
  else if (id === 'libDocFilter') { lib.docFilter = e.target.value; $('#libDocRows').innerHTML = libDocRowsHTML(); }
  else if (e.target.dataset.lib || e.target.dataset.doc) libFieldChanged(e.target);
});
document.addEventListener('change', (e) => {
  if (e.target.id === 'libPicker') selectLibrary(e.target.value);
  else if (e.target.dataset.dil) dilYazildi(e.target);
  else if (e.target.dataset.dilTaslak) { dilYazildi(e.target); const p = dilKaydet(e.target.dataset.dilTaslak); if (e.target.id === 'dilDurum') p.then(render); }
  else if (e.target.name === 'authTur') setAuthTur();
  else if (e.target.dataset.rol) adminRolDegistir(e.target);
  else if (e.target.id === 'libFiles') { uploadLibFiles(e.target.files); }
  else if (e.target.dataset.doc) libFieldChanged(e.target);
  else if (e.target.id === 'libLevel') { ui.libLevel = e.target.value; $('#libRows').innerHTML = libRowsHTML(); }
  else if (e.target.dataset.llmKey) {
    // Model Ayarları: kaydırma çubuğu bırakıldığında / listeden seçim yapıldığında kaydedilir
    const it = llmSettingItem(e.target.dataset.llmKey);
    if (it) saveLlmSetting(it.key, it.type === 'int' ? Number(e.target.value) : e.target.value);
  }
});
document.addEventListener('keydown', (e) => {
  if (e.target.id === 'cmdInput' && e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); runPrompt(e.target.value); }
  if (e.target.id === 'reviewNote' && e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); ACTIONS.reviewRedraft(); }
  if (e.target.id === 'chatInput' && e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); chatSend(e.target.value); }
  if (['libNewName', 'libNewShort'].includes(e.target.id) && e.key === 'Enter' && !e.isComposing) { e.preventDefault(); ACTIONS.libCreate(); }
  if (e.target.id === 'renameInput' && e.key === 'Enter' && !e.isComposing) { e.preventDefault(); ACTIONS.saveRename(e.target.closest('.modal')?.querySelector('[data-act="saveRename"]')?.dataset.arg); }
  if (e.key === 'Tab' && $('#modalRoot').innerHTML) trapModalTab(e);
  if (e.key === 'Escape' && $('#modalRoot').innerHTML) { if (confirmResolver) { const r = confirmResolver; confirmResolver = null; r(false); } else closeModal(); }
});

Object.assign(ACTIONS, LIBRARY_ACTIONS, DILEKCE_ACTIONS, DESTEK_ACTIONS);
$('#authForm').addEventListener('submit', submitAuth);
document.querySelectorAll('#authTabs button').forEach((b) => b.addEventListener('click', () => setAuthMode(b.dataset.mode)));
$('#logoutBtn').addEventListener('click', logout);

/* ---------------------------- Açılış ---------------------------- */
(async function boot() {
  try {
    const cfg = await api('/api/auth/config');
    registrationAllowed = !!cfg.registration_allowed;
  } catch (_) { registrationAllowed = false; }
  $('#authTabs').classList.toggle('hidden', !registrationAllowed);
  $('#authHint').textContent = registrationAllowed
    ? 'Hesabınız yoksa "Hesap oluştur" sekmesinden kayıt olabilirsiniz.'
    : 'Hesabınız yoksa sistem yöneticisinden hesap açmasını isteyin.';
  try {
    const me = await api('/api/auth/me');
    ME = me.user;
    await enterApp();
  } catch (_) {
    showLogin();
    setAuthMode('login');
  }
})();
