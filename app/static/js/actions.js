/* actions.js — İşlemler: komut, karar, bağlı madde taslakları ve data-act eylem tablosu (ACTIONS).
   Ortak durum ve yardımcılar core.js'tedir; yükleme sırası index.html'dedir. */
'use strict';

/* =====================================================================
   İŞLEMLER
   ===================================================================== */
async function runPrompt(message) {
  const msg = (message || '').trim();
  if (!msg) { toast('Lütfen bir komut yazın.'); return; }
  ui.manual = false;
  const quote = ui.quote || null;
  const ok = await busy('Hedef madde bulunuyor...', 'Komutunuz çözümleniyor', async () => {
    const prep = await api('/api/prepare_turn', { message: msg });
    S = prep;
    if (ui.page !== 'editor') navigate('editor'); else render();
    showLoading('Taslak hazırlanıyor...', 'Değişiklik yazılıyor ve üst norm denetimi yapılıyor');
    const res = await api('/api/turn', { message: msg, selected_quote: quote });
    ui.cmd = ''; ui.quote = ''; ui.dismissedBanner = null;
    ui.scrollTarget = resultTarget();
    applyState(res);
    return true;
  });
  if (!ok) render();
}

async function decide(decision) {
  const isPrimary = !S.primary_approved || S.active_madde_id === S.primary_madde_id;
  // Ana madde için "orijinal metni koru" kararı yoktur; yalnızca bağlı maddelerde orijinal korunabilir
  if (decision === 'ONAYLANMADI' && isPrimary) return;
  // Uyum önerisi hazırlanırken "orijinal metni koru" denirse o maddenin isteği bırakılır, diğerleri sürer
  if (decision === 'ONAYLANMADI' && !isPrimary) ui.adaptControllers[S.active_madde_id]?.abort();
  const res = await busy(decision === 'ONAYLANDI' ? 'Onaylanıyor...' : 'Karar kaydediliyor...', '', () => api('/api/decision', { decision }));
  if (!res) return;
  ui.manual = false;
  ui.dismissedBanner = null;
  ui.scrollTarget = res.all_cascade_completed ? '#doneCard' : ['#dominoPanel', '#wsHead'];
  applyState(res);
  if (decision === 'ONAYLANDI') toast('Karar kaydedildi.', 'success');
}

async function openArticleAnywhere(maddeId) {
  const res = await busy('Madde açılıyor...', '', () => api('/api/open_article', { madde_id: maddeId }));
  if (res) {
    ui.manual = false; ui.quote = ''; S = res;
    ui.scrollTarget = landingTarget();
    navigate('editor'); render(); maybeRunCascade();
  }
}

/* Bağlı maddeler için arka planda uyum taslağı üretimi.
   - Aynı anda en fazla 2 madde işlenir; biri bitince sıradaki başlar.
   - Başarısız olan madde bir daha otomatik denenmez, "tekrar dene" ile yeniden başlatılır.
   - Öneri hazırlanırken kullanıcı "Orijinal metni koru" derse o maddenin isteği iptal edilir
     (AbortController); sunucu da gelen sonucu karar verilmiş madde için yok sayar. */
const CASCADE_CONCURRENCY = 2;
function maybeRunCascade() {
  maybePrefetchReview();
  if (!S || !S.primary_approved) return;
  maybeNextReview();
  // 0) Eş madde taraması: ana madde onaylanınca, bağlı maddelerden önce aynı değişikliği alması gereken maddeler aranır
  if (S.peer_phase === 'ARANIYOR') {
    if (!ui.peerSearching && !S.peer_searching && !ui.peerSearchFailed) runPeerSearch();
    return;
  }
  // 1) Hızlı ön eleme: bekleyen maddeler için tek çağrıda "değişiklik gerekiyor mu?" sorulur
  const untriaged = (S.cascade_queue || []).filter(needsTriage);
  if (untriaged.length && !ui.triageFailed) {
    if (!ui.triaging && !S.cascade_triaging) runTriage();
    return; // ön eleme bitmeden taslak üretimine başlanmaz
  }
  const slots = CASCADE_CONCURRENCY - ui.adaptingIds.size;
  if (slots <= 0) return;
  (S.cascade_queue || [])
    .filter((i) => !i.has_draft && !i.is_adapting && !ui.adaptingIds.has(i.madde_id) && !ui.adaptFailures.has(i.madde_id)
      && (i.triage === 'GEREKLI' || (ui.triageFailed && i.triage == null))
      && !['ONAYLANDI', 'ONAYLANMADI', 'ONERI'].includes(i.status))
    .slice(0, slots)
    .forEach(runCascadeAdaptation);
}

async function runPeerSearch() {
  ui.peerSearching = true;
  if (ui.page === 'editor') render();
  try {
    const data = await api('/api/peer_search', {});
    if (data) S = data;
  } catch (err) {
    if (err.message !== 'Oturum kapandı.') { ui.peerSearchFailed = true; toast(`Eş madde taraması yapılamadı: ${err.message}`, 'error'); }
  } finally {
    ui.peerSearching = false;
  }
  if (ME) { if (['editor', 'projects'].includes(ui.page)) render(); maybeRunCascade(); }
}

async function peerDecide(id, accept) {
  if (ui.peerDeciding) return;
  ui.peerDeciding = true; render();
  try {
    const data = await api('/api/peer_decision', { madde_id: id, accept });
    if (data) { S = data; ui.scrollTarget = landingTarget(); }
  } catch (err) { toast(err.message, 'error'); }
  ui.peerDeciding = false;
  if (ME) { if (['editor', 'projects'].includes(ui.page)) render(); maybeRunCascade(); }
}

async function runTriage() {
  ui.triaging = true;
  if (ui.page === 'editor') render();
  try {
    const data = await api('/api/triage_cascade', {});
    if (data) S = data;
  } catch (err) {
    if (err.message !== 'Oturum kapandı.') {
      // Ön değerlendirme yapılamazsa bütün bağlı maddeler için taslak hazırlanır
      ui.triageFailed = true;
      toast(`Ön değerlendirme yapılamadı; bütün bağlı maddeler için uyum taslağı hazırlanacak. ${err.message}`, 'error');
    }
  } finally {
    ui.triaging = false;
  }
  if (ME) { if (['editor', 'projects'].includes(ui.page)) render(); maybeRunCascade(); }
}

async function runCascadeAdaptation(item) {
  const id = item.madde_id;
  const ctl = new AbortController();
  ui.adaptControllers[id] = ctl;
  ui.adaptingIds.add(id);
  if (ui.page === 'editor') render();
  try {
    const data = await api('/api/adapt_cascade_article', { madde_id: id }, undefined, ctl.signal);
    if (!ctl.signal.aborted) {
      S = data;
      if (ui.page === 'editor' && S.active_madde_id === id && !ui.scrollTarget) ui.scrollTarget = { sel: '#focus-right', scroll: false };
    }
  } catch (err) {
    if (!ctl.signal.aborted && err.message !== 'Oturum kapandı.') {
      ui.adaptFailures.add(id);
      toast(`${item.mevzuat_adi} ${item.madde_no}: uyum taslağı üretilemedi. ${err.message}`, 'error');
    }
  } finally {
    ui.adaptingIds.delete(id);
    delete ui.adaptControllers[id];
  }
  if (ME) { if (['editor', 'projects'].includes(ui.page)) render(); maybeRunCascade(); }
}

const ACTIONS = {
  go: (page) => navigate(page),
  reload: () => location.reload(),
  adminRefresh: () => { ui.admin = null; ui.adminError = ''; render(); },
  peerYes: (id) => peerDecide(id, true),
  peerNo: (id) => peerDecide(id, false),
  llmToggle: (key) => { const it = llmSettingItem(key); if (it) saveLlmSetting(key, !it.value); },
  llmDefault: (key) => saveLlmSetting(key, null),
  llmReload: () => { ui.llmSettings = null; ui.llmError = ''; render(); },
  llmResetAll: () => resetLlmSettings(),
  closeModal: () => closeModal(),
  modalBackdrop: (_, el, e) => { if (e.target === el) { if (confirmResolver) { const r = confirmResolver; confirmResolver = null; r(false); } else closeModal(); } },
  confirmYes: () => { if (confirmResolver) { const r = confirmResolver; confirmResolver = null; r(true); } },
  confirmNo: () => { if (confirmResolver) { const r = confirmResolver; confirmResolver = null; r(false); } },
  dismissBanner: (key) => { ui.dismissedBanner = key; render(); },
  jumpTarget: (side) => {
    // Karşılaştırma ekranında iki panel birlikte, seçme ekranında tek panel hedef maddeye kaydırılır
    const sides = side === 'main' ? ['main'] : ['left', 'right'];
    ui.syncPauseUntil = Date.now() + 900;
    sides.forEach((s) => {
      const sc = document.getElementById(`vs-${s}`), f = document.getElementById(`focus-${s}`);
      if (sc && f) sc.scrollTo({ top: centerTop(sc, f), behavior: 'smooth' });
    });
  },

  newWork: async () => {
    // Açık proje kendi klasöründe kayıtlı; yeni proje her zaman yeni bir kimlikle açılır
    const res = await busy('Yeni proje açılıyor...', '', () => api('/api/projects/new', {}));
    if (res) { Object.assign(ui, { cmd: '', quote: '', manual: false, docSearch: '', articleSearch: '', dismissedBanner: null, reviewPreview: null }); ui.adaptFailures.clear(); ui.triageFailed = false; S = res; ui.scrollTarget = landingTarget(); navigate('editor'); render(); }
  },
  openProject: async (id) => {
    const r = await busy('Proje açılıyor...', 'Değişiklikler ve kararlar yükleniyor', () => api('/api/projects/open', { project_id: id }));
    if (r) { Object.assign(ui, { cmd: '', quote: '', manual: false, docSearch: '', articleSearch: '', dismissedBanner: null, reviewPreview: null }); ui.adaptFailures.clear(); ui.triageFailed = false; S = r; ui.scrollTarget = landingTarget(); navigate('editor'); render(); maybeRunCascade(); }
  },
  renameProject: (id) => {
    const pr = (S.projects || []).find((x) => x.project_id === id);
    if (!pr) return;
    const auto = pr.overview?.auto_label || '';
    openModal(`<div class="modal-head"><h2>${esc(id)} · Proje adı</h2><button class="close" data-act="closeModal">×</button></div>
      <input id="renameInput" class="input" maxlength="120" value="${esc(pr.name)}" autocomplete="off" aria-label="Proje adı">
      <p class="field-hint">${auto ? `Boş bırakırsanız otomatik ad verilir: <b>${esc(auto)}</b>` : 'Boş bırakırsanız ad, seçilen belge ve maddeye göre otomatik verilir.'}</p>
      <div class="modal-foot"><button class="btn btn-outline" data-act="closeModal">Vazgeç</button>
      <button class="btn btn-primary" data-act="saveRename" data-arg="${esc(id)}">Kaydet</button></div>`);
    const inp = $('#renameInput'); if (inp) inp.select();
  },
  saveRename: async (id) => {
    const inp = $('#renameInput');
    if (!inp) return;
    const name = inp.value.trim();
    const pr = (S.projects || []).find((x) => x.project_id === id);
    closeModal();
    if (pr && name === pr.name) return;
    try {
      const r = await api('/api/projects/rename', { project_id: id, name });
      if (r) { S = r; render(); toast(name ? 'Proje adı değiştirildi.' : 'Proje adı otomatiğe döndü.', 'success'); }
    } catch (err) { toast(err.message, 'error'); }
  },
  deleteProject: async (id) => {
    const pr = (S.projects || []).find((x) => x.project_id === id);
    const yes = await confirmBox(`${id} silinsin mi?`, `"${pr ? pr.name : id}" projesindeki tüm değişiklikler ve kararlar kalıcı olarak silinecek.`, 'Sil', true);
    if (!yes) return;
    const r = await busy('Siliniyor...', '', () => api('/api/projects/delete', { project_id: id }));
    if (r) { S = r; render(); }
  },
  toggleExamples: () => { ui.showExamples = !ui.showExamples; render(); },
  selectDoc: async (id) => {
    const res = await busy('Belge açılıyor...', '', () => api('/api/select_document', { mevzuat_id: id || null }));
    if (res) { ui.articleSearch = ''; ui.dismissedBanner = null; S = res; ui.scrollTarget = landingTarget(); navigate('editor'); render(); }
  },
  preselect: async (id, el) => {
    // Sayfadaki maddeye tıklandıysa, maddenin ekrandaki konumunu sakla; yeniden çizimde aynı yerde tutulur
    const sc = document.getElementById('vs-main');
    const anchor = sc && el && sc.contains(el) ? { side: 'main', top: el.offsetTop - sc.scrollTop } : null;
    let res;
    try { res = await api('/api/preselect_article', { madde_id: id }); } catch (err) { toast(err.message, 'error'); return; }
    ui.scrollAnchor = anchor;
    ui.dismissedBanner = `${res.last_turn?.turn_action}|${res.last_turn?.status_message}`;
    applyState(res);
    const c = $('#cmdInput');
    if (c) c.focus({ preventScroll: true });
  },
  openArticle: (id) => openArticleAnywhere(id),
  openArticleAnywhere: (id) => openArticleAnywhere(id),
  fillCmd: (text) => { ui.cmd = text; const c = $('#cmdInput'); if (c) { c.value = text; c.focus(); } },
  sendCmd: () => { const c = $('#cmdInput'); runPrompt(c ? c.value : ui.cmd); },
  clearQuote: () => { ui.quote = ''; render(); },
  useAlt: (i) => {
    const alt = S.last_turn?.advisor_response?.onerilen_alternatifler?.[Number(i)];
    if (alt) { ui.cmd = alt; render(); const c = $('#cmdInput'); if (c) { c.focus(); c.scrollIntoView({ behavior: 'smooth', block: 'center' }); } }
  },
  undo: async () => { const r = await busy('Önceki hâline dönülüyor...', '', () => api('/api/undo', {})); if (r) { ui.scrollTarget = { sel: '#focus-right', scroll: false }; applyState(r); } },
  // Kırmızı Duvar'ın iki çıkışı: metin olduğu gibi kalır ya da takılan talimat değiştirilir
  redWallKeep: async () => {
    const t = S.last_turn || {};
    ui.dismissedBanner = `${t.turn_action}|${t.status_message}`;
    ui.manual = false; ui.manualDraft = null; ui.cmd = '';
    const q = activeQueueItem();
    const open = S.primary_approved && q && !['ONAYLANDI', 'ONAYLANMADI', 'ONERI'].includes(q.status);
    // Uygun taslağı olmayan bağlı maddede bu seçim maddenin kararıdır; sıradaki madde açılır
    if (open && (!q.has_draft || S.comparison_view?.current_version?.conflict_level === 'BLOKLAYICI_KIRMIZI_DUVAR')) { await decide('ONAYLANMADI'); return; }
    render();
    toast('Metin önceki hâliyle kaldı.', 'success');
  },
  redWallChange: () => {
    const t = S.last_turn || {};
    if (t.turn_action === 'RED_WALL_BLOCKED' && t.blocked_stage === 'ELLE_DUZENLEME') {
      ui.manual = true; render(); $('#manualText')?.focus();
      return;
    }
    if (t.turn_action === 'RED_WALL_BLOCKED' && t.limit?.talimat) ui.cmd = t.limit.talimat;
    render();
    const c = $('#cmdInput');
    if (c) { c.focus(); c.scrollIntoView({ behavior: 'smooth', block: 'center' }); }
  },
  toggleManual: () => { ui.manual = !ui.manual; ui.manualDraft = null; render(); if (ui.manual) $('#manualText')?.focus(); },
  saveManual: async () => {
    const text = $('#manualText')?.value || '';
    const note = $('#manualNote')?.value || '';
    const r = await busy('Elle düzenleme denetleniyor...', 'Üst normlara uygunluk kontrol ediliyor', () => api('/api/manual_edit', { new_text: text, note }));
    // Engellenen elle düzenleme kaybolmaz; kullanıcı kendi metnini düzeltmeye devam eder
    if (r) { const blocked = r.last_turn?.turn_action === 'RED_WALL_BLOCKED'; ui.manualDraft = blocked ? text : null; if (!blocked) ui.manual = false; ui.dismissedBanner = null; ui.scrollTarget = resultTarget(); applyState(r); }
  },
  decide: (d) => decide(d),
  frNote: async (i) => {
    const it = ui.frItems[Number(i)];
    if (!it) return;
    const res = await busy('Kaydediliyor...', '', () => api('/api/review_note', { anahtar: it.anahtar, aciklama: it.aciklama, etiket: it.etiket, madde_id: it.madde_id || '', kaynak: it.kaynak, remove: frHasNote(it) }));
    if (res) { S = res; render(); toast(res.last_turn?.status_message || (frHasNote(it) ? 'Not pakete eklendi; yukarıdaki "İndir" kartında görünür.' : 'Not paketten çıkarıldı.'), 'success'); }
  },
  noteRemove: async (i) => {
    const n = (S.review_notes || [])[Number(i)];
    if (!n) return;
    const res = await busy('Kaydediliyor...', '', () => api('/api/review_note', { anahtar: n.anahtar, remove: true }));
    if (res) { S = res; render(); }
  },
  frOpen: (arg) => {
    const [i, id] = String(arg).split('|');
    const it = ui.frItems[Number(i)];
    const maddeId = id || it?.madde_id;
    if (!it || !maddeId) return;
    ui.reviewPreview = { ...it, i: Number(i), madde_id: maddeId, etiket: it.adlar?.[maddeId] || it.etiket };
    ui.reviewReturnY = window.scrollY;
    ui.scrollTarget = '#reviewPreview';
    render();
  },
  frClose: () => {
    const y = ui.reviewReturnY;
    ui.reviewPreview = null; ui.reviewReturnY = null;
    render();
    if (y != null) { ui.revealUntil = Date.now() + 900; window.scrollTo({ top: y, behavior: REDUCED_MOTION ? 'auto' : 'smooth' }); }
  },
  frKeep: async (arg) => {
    const [i, id] = String(arg).split('|');
    const it = ui.frItems[Number(i)];
    if (!it) return;
    const maddeId = id || it.madde_id;
    const res = await busy('Kaydediliyor...', '', () => api('/api/review_keep', { madde_id: maddeId, etiket: it.adlar?.[maddeId] || it.etiket || '', gerekce: it.aciklama || '' }));
    if (res) { const y = ui.reviewReturnY; ui.reviewPreview = null; ui.reviewReturnY = null; S = res; render(); if (y != null) window.scrollTo({ top: y, behavior: REDUCED_MOTION ? 'auto' : 'smooth' }); toast('Madde değiştirilmeyecek.', 'success'); }
  },
  frUnkeep: async (id) => {
    const res = await busy('Kaydediliyor...', '', () => api('/api/review_keep', { madde_id: id, undo: true }));
    if (res) { S = res; render(); }
  },
  frEdit: (arg) => {
    const [i, id] = String(arg).split('|');
    const it = ui.frItems[Number(i)];
    if (it && id) reviewEdit(it, id);
  },
  reviewRedraft: async () => {
    const r = S.review_edit;
    if (!r) return;
    const note = ($('#reviewNote')?.value || '').trim();
    ui.reviewNote = note;
    await reviewEdit({ aciklama: r.gerekce, kaynak: r.kaynak, talimat: note }, r.madde_id);
    if (S.review_edit?.madde_id === r.madde_id && S.last_turn?.turn_action === 'REVIEW_DRAFT_READY') { ui.reviewNote = ''; render(); }
  },
  reviewDecide: (a) => reviewDecide(a === '1'),
  reviewBatch: async () => {
    const items = ui.relBatch || [];
    if (!items.length) return;
    const yes = await confirmBox('Tümü düzenlensin mi?', `${items.length} madde sırayla yapay zekâya yeniden yazdırılacak. Her taslak için ayrı ayrı "Onayla" ya da "Önceki hâli kalsın" diyeceksiniz; istediğiniz an kalanları iptal edebilirsiniz.`, 'Başlat');
    if (!yes) return;
    const res = await busy('Sıra hazırlanıyor...', '', () => api('/api/review_batch', { items }));
    if (!res) return;
    S = res; ui.reviewPreview = null; ui.reviewBatchActive = true; ui.reviewPrefetchPauseUntil = 0; render(); maybeNextReview(); maybePrefetchReview();
  },
  reviewNext: () => { ui.reviewBatchActive = true; ui.reviewPrefetchPauseUntil = 0; maybeNextReview(); maybePrefetchReview(); },
  reviewBatchCancel: async () => {
    const res = await busy('İptal ediliyor...', '', () => api('/api/review_batch', { items: [] }));
    if (res) { ui.reviewBatchActive = false; S = res; render(); toast('Toplu düzenleme iptal edildi.', 'success'); }
  },
  retryAdapt: (id) => { ui.adaptFailures.delete(id); reveal('#wsHead'); maybeRunCascade(); },
  forceAdapt: async (id) => {
    const res = await busy('Madde açılıyor...', '', () => api('/api/cascade_force_adapt', { madde_id: id }));
    if (res) { S = res; ui.scrollTarget = { sel: '#wsHead', always: true }; render(); maybeRunCascade(); }
  },

  openGraph: () => openGraphModal(),
  graphReset: () => { ui.graphFocus = null; drawGraph(); },
  graphEdit: async (maddeId) => {
    const doc = docIdForMadde(maddeId);
    if (!doc) return;
    closeModal();
    const res = await busy('Madde hazırlanıyor...', '', () => api('/api/projects/start_article', { madde_id: maddeId }));
    if (res) { Object.assign(ui, { cmd: '', quote: '', manual: false, docSearch: '', articleSearch: '' }); ui.dismissedBanner = `${res.last_turn?.turn_action}|${res.last_turn?.status_message}`; S = res; ui.scrollTarget = landingTarget(); navigate('editor'); render(); }
  },
  runCheck: async () => {
    const r = await busy('Son kontrol yapılıyor...', 'Son metinler üst normlarla ve birbirleriyle karşılaştırılıyor, atıflar taranıyor', () => api('/api/full_legislation_check', {}));
    if (r) { ui.checkTab = 'cross'; S = r; ui.scrollTarget = '#checkReport'; navigate('editor'); render(); toast('Kontrol tamamlandı.', 'success'); }
  },
  checkTab: (t) => { ui.checkTab = t; ui.reviewPreview = null; render(); },
  approveGm: async (mevzuatId) => {
    const body = { mevzuat_id: mevzuatId, gecici_madde_no: $('#gmNo').value, gecici_madde_text: $('#gmText').value, rationale: $('#gmRationale').value };
    if (!body.gecici_madde_text.trim()) { toast('Geçici madde metni boş olamaz.', 'error'); return; }
    const r = await busy('Geçici madde ekleniyor...', 'Çıktılar güncelleniyor', () => api('/api/approve_transitional_article', body));
    if (r) { S = r; render(); toast('Geçici madde pakete eklendi.', 'success'); }
  },

  libOpen: async (id) => {
    const doc = await busy('Belge yükleniyor...', '', () => fetchLibDoc(id));
    if (doc) {
      ui.libReturn = { y: ui.libDoc ? 0 : window.scrollY, id };
      ui.libDoc = doc; ui.libArticleSearch = ''; ui.scrollTarget = { focus: '#libArticleSearch', scroll: false, flash: false }; render(); window.scrollTo(0, 0);
    }
  },
  libBack: () => {
    const back = ui.libReturn;
    ui.libDoc = null; ui.libReturn = null;
    render();
    if (back) {
      window.scrollTo(0, back.y);
      const btn = document.querySelector(`[data-act="libOpen"][data-arg="${CSS.escape(back.id)}"]`);
      if (btn) { reveal({ sel: btn.closest('.list-row') || btn, block: 'nearest' }); btn.focus({ preventScroll: true }); }
    }
  },
  editArticle: async (maddeId) => {
    const res = await busy('Madde hazırlanıyor...', '', () => api('/api/projects/start_article', { madde_id: maddeId }));
    if (res) { ui.dismissedBanner = `${res.last_turn?.turn_action}|${res.last_turn?.status_message}`; S = res; ui.scrollTarget = landingTarget(); navigate('editor'); render(); }
  },

  chatSend: () => chatSend($('#chatInput')?.value || ''),
  chatAskExample: (q) => chatSend(q),
  chatNew: () => { Object.assign(ui.chat, { convId: null, conv: null, draft: '', focusIdx: null, focusLabel: null, openSources: new Set(), followLive: false }); render(); },
  chatOpen: async (id) => {
    const r = await busy('Sohbet açılıyor...', '', () => api(`/api/chat/conversations/${encodeURIComponent(id)}`));
    if (r) { Object.assign(ui.chat, { conv: r.conversation, convId: id, focusIdx: null, focusLabel: null, scrollBottom: true, openSources: new Set(), followLive: false }); render(); }
  },
  chatDelete: async (id) => {
    const yes = await confirmBox('Sohbet silinsin mi?', 'Bu sohbetteki tüm mesajlar kalıcı olarak silinecek.', 'Sil', true);
    if (!yes) return;
    let r;
    try { r = await api(`/api/chat/conversations/${encodeURIComponent(id)}`, undefined, 'DELETE'); } catch (err) { toast(err.message, 'error'); return; }
    ui.chat.list = r.conversations || [];
    if (ui.chat.convId === id) Object.assign(ui.chat, { convId: null, conv: null, focusIdx: null, focusLabel: null });
    render();
  },
  chatOpenSource: (arg) => { const [i, lab] = String(arg).split('|'); chatOpenSource(i, lab); },
  chatToggleSources: (i) => {
    const k = Number(i);
    if (ui.chat.openSources.has(k)) ui.chat.openSources.delete(k);
    else { ui.chat.openSources.add(k); ui.scrollTarget = { sel: `#srcList-${k}`, block: 'nearest', flash: false }; }
    render();
  },
  chatOpenInLibrary: async (id) => { closeModal(); ui.libDoc = null; lib.viewId = ui.chat.conv?.kutuphane || S.kutuphane.id; lib.tab = 'belgeler'; navigate('library'); await ACTIONS.libOpen(id); },
  chatStartDraft: (i) => chatStartDraft(i),
  chatDecline: (i) => {
    const msgs = ui.chat.conv?.messages || [];
    const lastAssistant = msgs.map((m, k) => (m.role === 'assistant' ? k : -1)).filter((k) => k >= 0).pop();
    if (Number(i) === lastAssistant) chatSend('Hayır, şimdilik denemeyelim.');
    else { const p = msgs[Number(i)]?.proposal; if (p) { p.status = 'REDDEDILDI'; render(); } }
  },
};
