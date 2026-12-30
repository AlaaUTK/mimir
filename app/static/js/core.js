/* =====================================================================
   Mimir — Kurumsal tek sayfa arayüz (app/static/js/)
   - Giriş / kayıt ekranı (sunucu tarafı oturum çerezi)
   - Hash tabanlı sayfa yönlendirme: #/projects, #/editor (proje ekranı), #/chat, #/library
   - Tek akışlı proje ekranı: mevzuat seç → madde seç → değişikliği yaz → onayla →
     bağlı maddeler → bitir ve indir (etki listesi ve son kontrol aynı ekranda)
   Tüm kullanıcı/LLM metinleri esc() ile kaçışlanır; tıklamalar data-act ile yönetilir.
   Arayüz sayfalara göre dosyalara bölünmüştür; dosyalar index.html'deki sırayla
   düz <script> olarak yüklenir ve ortak durumu (ME, S, ui) paylaşır.
   ===================================================================== */
'use strict';

/* ---------------------------- Sabitler ---------------------------- */
const VIS_URL = '/static/vendor/vis-network-9.1.9/vis-network.min.js';
const LEVEL = { 1: 'Anayasa', 2: 'Kanun / KHK', 3: 'Üst kurum düzenlemesi', 4: 'Kurum yönetmeliği', 5: 'Yönerge / usul ve esaslar', 6: 'Politika / rehber' };
const LEVELS = [1, 2, 3, 4, 5, 6];
const REL = {
  DAYANAK_ALIR: 'Dayanak alır', SURE_VEYA_SAYI_BAGLAR: 'Süre / sayı bağı',
  USUL_BELIRLER: 'Usul belirler', ISTISNA_GETIRIR: 'İstisna getirir', KAVRAM_TANIMLAR: 'Kavram tanımlar', ES_MADDE: 'Eş madde', SON_KONTROL: 'Son kontrol'
};
const QSTATUS = {
  BEKLIYOR: ['Bekliyor', ''], DUZENLENIYOR: ['İnceleniyor', 'amber'],
  ONAYLANDI: ['Onaylandı', 'green'], ONAYLANMADI: ['Orijinal korundu', 'red'], ONERI: ['Karar bekliyor', 'amber']
};
// Bağlı madde kaydının görünen durumu (ön elemede otomatik korunan madde ayrı gösterilir)
function isPeer(item) { return !!item && item.iliski_tipi === 'ES_MADDE'; }
function queueStatus(item) {
  if (item.status === 'ONAYLANMADI' && item.otomatik_karar) return ['Değişiklik gerekmedi', ''];
  if (isPeer(item) && item.status === 'ONAYLANMADI') return ['Değiştirilmedi', ''];
  return QSTATUS[item.status] || [item.status, ''];
}
function activeQueueItem() { return (S?.cascade_queue || []).find((q) => q.madde_id === S.active_madde_id) || null; }
// Ön eleme bekleyen madde: henüz "değişiklik gerekiyor mu?" sorusu cevaplanmamış, taslağı ve kararı yok
function needsTriage(item) { return item && item.triage == null && !item.has_draft && !['ONAYLANDI', 'ONAYLANMADI'].includes(item.status); }
const UYUM = {
  UYUMLU: ['Üst norma uygun', 'green'], UYARI: ['Denetim uyarısı', 'amber'], IHLAL: ['Üst norma aykırı', 'red'],
  IHLAL_BASKA_NORM: ['Üst norma aykırı', 'red'], DENETLENMEDI: ['Denetlenmedi', 'amber']
};
// Öğrenciye açık sayfalar; kalanların uçları sunucuda da kapalıdır (app/api/deps.py)
const STUDENT_PAGES = ['chat', 'dilekce'];
const PAGES = { chat: 'Sohbet Asistanı', projects: 'Projeler', editor: 'Proje', library: 'Mevzuat Kütüphanesi', sartname: 'Şartnameler', destek: 'Öğrenci Desteği', dilekce: 'Dilekçe Yardımcısı', admin: 'Yönetici Paneli', llm: 'Model Ayarları' };
// Kaldırılan sayfaların eski bağlantıları (yer imleri, eski düğmeler) yeni yerlerine yönlenir
const PAGE_ALIAS = { dashboard: 'projects', history: 'projects', impact: 'editor', check: 'editor' };
const STEPS = ['Belge', 'Madde', 'Değişikliği yaz', 'Onay', 'Bağlı maddeler', 'Bitir ve indir'];

/* ---------------------------- Durum ---------------------------- */
let ME = null;       // giriş yapan kullanıcı
let S = null;        // sunucudan gelen çalışma alanı durumu
let CORPUS = null;   // seçili kütüphane (belgeler, sayılar)
const ui = {
  showExamples: false,
  page: 'chat', authMode: 'login', cmd: '', quote: '', manual: false,
  docSearch: '', articleSearch: '', libSearch: '', libLevel: '', libDoc: null, libArticleSearch: '',
  checkTab: 'cross', graphFocus: undefined, dismissedBanner: null, frItems: [], reviewPreview: null,
  adaptingIds: new Set(), adaptFailures: new Set(), adaptControllers: {}, triaging: false, triageFailed: false,
  docCache: {}, docLoading: new Set(), expectedScroll: {}, syncPauseUntil: 0, scrollAnchor: null, revealUntil: 0, railDrag: null,
  chat: { loaded: false, list: [], convId: null, conv: null, sending: false, pendingText: '', draft: '', focusIdx: null, focusLabel: null, scrollBottom: false, openSources: new Set(),
    liveConvId: null, startedAck: false, followLive: false, pollTimer: null }
};
let visNetwork = null;

/* ---------------------------- Yardımcılar ---------------------------- */
const $ = (sel) => document.querySelector(sel);
function esc(s) {
  return String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}
function nl2br(s) { return esc(s).replace(/\n/g, '<br>'); }
function pill(text, cls = '') { return `<span class="pill ${cls}">${esc(text)}</span>`; }
function lvl(level) { return `<span class="lvl lvl-${level}"><i></i>${esc(LEVEL[level] || 'Mevzuat')}</span>`; }
// Kilit bilgisi sunucudan gelir: kütüphanede "değiştirilemez" işaretlenen belgeler.
function lockedPrefixes() { return ((CORPUS && CORPUS.documents) || []).filter((d) => d.degistirilemez).map((d) => d.madde_prefix).filter(Boolean); }
function articlePrefix(id) { const m = String(id || '').split(':').pop().match(/^(.+)_(?:(?:m|em|gm)\d.*|giris)$/); return m ? m[1] : ''; }
function isLockedId(id) { return lockedPrefixes().includes(articlePrefix(id)); }
function initials(name) { return (name || '?').split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0].toLocaleUpperCase('tr')).join(''); }
function trLower(s) { return String(s || '').toLocaleLowerCase('tr'); }
function trFold(s) { return trLower(s).normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/ı/g, 'i'); }
function dlLink(kind, name, label) {
  return `<a class="btn btn-outline btn-sm" href="/api/download_${kind}/${encodeURIComponent(name)}">${esc(label)}</a>`;
}

class ApiError extends Error {}

// Sunucu 401 ile oturumun neden kapandığını bildirir (ör. başka cihazdan giriş yapıldı)
function sessionClosedMessage(data) {
  const d = data && typeof data.detail === 'string' ? data.detail : '';
  return d && !d.startsWith('Oturumunuzun süresi doldu') ? d : 'Oturumunuzun süresi doldu. Lütfen yeniden giriş yapın.';
}
const BUSY_RETRY_MS = 2000, BUSY_MAX_WAIT_MS = 5 * 60 * 1000;

async function api(path, body, method, signal) {
  const opts = { method: method || (body === undefined ? 'GET' : 'POST'), headers: {}, credentials: 'same-origin', signal };
  if (body !== undefined) { opts.headers['Content-Type'] = 'application/json'; opts.body = JSON.stringify(body); }
  let res, data = null;
  const started = Date.now();
  for (;;) {
    try { res = await fetch(path, opts); } catch (e) { if (e && e.name === 'AbortError') throw e; throw new ApiError('Sunucuya ulaşılamadı. Sunucunun çalıştığından emin olun.'); }
    data = null;
    try { data = await res.json(); } catch (_) { data = null; }
    // Çalışma alanında uzun bir işlem sürüyorsa okuma (GET) istekleri işlem bitene kadar kısa aralıklarla yeniden denenir
    if (res.status === 409 && data && data.busy && opts.method === 'GET' && Date.now() - started < BUSY_MAX_WAIT_MS) {
      await new Promise((r) => setTimeout(r, BUSY_RETRY_MS));
      continue;
    }
    break;
  }
  if (res.status === 401 && !path.startsWith('/api/auth/')) {
    showLogin(sessionClosedMessage(data));
    throw new ApiError('Oturum kapandı.');
  }
  if (!res.ok) throw new ApiError((data && data.detail && (typeof data.detail === 'string' ? data.detail : 'Gönderilen bilgiler geçersiz.')) || 'İşlem tamamlanamadı.');
  return data;
}

/* ---------------------------- Katmanlar ---------------------------- */
function toast(msg, kind = '') {
  const el = document.createElement('div');
  el.className = `toast ${kind}`;
  el.textContent = msg;
  $('#toastRoot').appendChild(el);
  setTimeout(() => el.remove(), kind === 'error' ? 6000 : 3200);
}

let loadingTimer = null;
function showLoading(title, sub) {
  const started = Date.now();
  $('#loadingRoot').innerHTML = `<div class="loading-layer"><div class="loading-card"><span class="spinner"></span><div><strong>${esc(title)}</strong><small>${esc(sub || '')} <span id="loadingSec"></span></small></div></div></div>`;
  clearInterval(loadingTimer);
  loadingTimer = setInterval(() => {
    const el = $('#loadingSec');
    const sec = Math.round((Date.now() - started) / 1000);
    if (el && sec >= 3) el.textContent = `· ${sec} sn`;
  }, 1000);
}
function hideLoading() { clearInterval(loadingTimer); $('#loadingRoot').innerHTML = ''; }

async function busy(title, sub, fn) {
  showLoading(title, sub);
  try { return await fn(); } catch (err) { if (!(err instanceof ApiError && err.message === 'Oturum kapandı.')) toast(err.message || String(err), 'error'); return null; } finally { hideLoading(); }
}

let modalReturnFocus = null;
function openModal(html) {
  if (!$('#modalRoot').innerHTML) modalReturnFocus = document.activeElement;
  $('#modalRoot').innerHTML = `<div class="modal-backdrop" data-act="modalBackdrop"><div class="modal" role="dialog" aria-modal="true" tabindex="-1">${html}</div></div>`;
  // Odak pencereye geçer: önce yazı alanı, yoksa ana düğme (Enter ile onaylanır), o da yoksa pencere
  const first = $('#modalRoot input, #modalRoot textarea') || $('#modalRoot .modal-foot .btn-primary') || $('#modalRoot .modal');
  if (first) first.focus();
}
function closeModal() {
  if (visNetwork) { try { visNetwork.destroy(); } catch (_) {} visNetwork = null; }
  $('#modalRoot').innerHTML = '';
  // Odak pencereyi açan düğmeye döner (ekranda hâlâ varsa)
  const back = modalReturnFocus;
  modalReturnFocus = null;
  if (back && document.contains(back) && typeof back.focus === 'function') back.focus({ preventScroll: true });
}
// Pencere açıkken Tab tuşu pencerenin içinde döner
function trapModalTab(e) {
  const modal = $('#modalRoot .modal');
  if (!modal) return;
  const items = [...modal.querySelectorAll('button, input, textarea, select, a[href], [tabindex]:not([tabindex="-1"])')].filter((x) => !x.disabled && x.offsetParent !== null);
  if (!items.length) { e.preventDefault(); return; }
  const firstEl = items[0], lastEl = items[items.length - 1];
  if (!modal.contains(document.activeElement)) { e.preventDefault(); firstEl.focus(); }
  else if (e.shiftKey && document.activeElement === firstEl) { e.preventDefault(); lastEl.focus(); }
  else if (!e.shiftKey && document.activeElement === lastEl) { e.preventDefault(); firstEl.focus(); }
}

function confirmBox(title, text, okLabel = 'Devam et', danger = false) {
  return new Promise((resolve) => {
    openModal(`<div class="modal-head"><h2>${esc(title)}</h2><button class="close" data-act="confirmNo">×</button></div>
      <p style="color:#4b525c;line-height:1.6">${esc(text)}</p>
      <div class="modal-foot"><button class="btn btn-outline" data-act="confirmNo">Vazgeç</button>
      <button class="btn btn-primary" data-act="confirmYes">${esc(okLabel)}</button></div>`);
    confirmResolver = (v) => { closeModal(); resolve(v); };
  });
}
let confirmResolver = null;
