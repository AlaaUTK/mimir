/* chat.js — Sohbet Asistanı: sohbet listesi, akışlı cevap, daktilo tamponu, projede dene.
   Ortak durum ve yardımcılar core.js'tedir; yükleme sırası index.html'dedir. */
'use strict';

/* =====================================================================
   MEVZUAT SOHBETİ
   Kaynak gösterimli soru-cevap ve fikir danışma. Cevaptaki [K#] etiketleri tıklanabilir;
   fikir danışmada "projede dene" önerisi yeni bir proje açar.
   ===================================================================== */
const CHAT_EXAMPLES = {
  info: ['Lisans öğrencileri için azami öğrenim süresi ne kadar?', 'Ek sınav hakkı kaç defa kullanılabilir?', 'Çift ana dal başvuru koşulları nelerdir?'],
  idea: ['Lisans yönetmeliğinde azami süreyi bir yıl uzatsak ne olur?', 'Çift ana dal için not ortalaması şartını 2,50\'ye düşürebilir miyiz?']
};
const STUDENT_EXAMPLES = ['Sınavı kaçırdım, mazeret sınavına nasıl girerim?', 'Notuma nasıl itiraz ederim, kaç günüm var?', 'Bir dönem okula ara verebilir miyim?', 'Azami öğrenim süresi dolarsa ne olur?', 'Çift ana dal başvuru koşulları nelerdir?'];
const ASSESS = { UYGUN: ['Yapılabilir görünüyor', 'green'], DIKKAT: ['Dikkat gerektiriyor', 'amber'], UYGUN_DEGIL: ['Uygun değil', 'red'] };

async function loadChatList() {
  try { const r = await api('/api/chat/conversations'); ui.chat.list = r.conversations || []; ui.chat.loaded = true; } catch (_) { ui.chat.loaded = true; }
  if (ui.page === 'chat') render();
}

// Cevap metni: önce kaçışlanır, sonra **kalın** ve "- " listeleri eklenir.
// Kaynak etiketleri ([K1] gibi) metinde gösterilmez; kaynaklar cevabın altındaki açılır listede yer alır.
function chatTextHTML(text) {
  const clean = String(text || '').replace(/\s*\[K\d+\]/g, '');
  const inline = (s) => esc(s).replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>');
  const out = [];
  let list = [];
  const flush = () => { if (list.length) { out.push(`<ul>${list.map((li) => `<li>${inline(li)}</li>`).join('')}</ul>`); list = []; } };
  clean.split('\n').forEach((line) => {
    const t = line.trim();
    if (/^[-•*]\s+/.test(t)) list.push(t.replace(/^[-•*]\s+/, ''));
    else { flush(); if (t) out.push(`<p>${inline(t)}</p>`); }
  });
  flush();
  return out.join('');
}

function proposalHTML(p, idx) {
  const a = ASSESS[p.degerlendirme] || ASSESS.DIKKAT;
  let foot;
  // Proje listesi her durumda güncel gelir; listede yoksa proje silinmiştir (kimlik tekrar verilmez)
  const gone = p.project_id && !(S?.projects || []).some((x) => x.project_id === p.project_id);
  const goBtn = !p.project_id ? '' : gone
    ? `<span class="project-gone" title="${esc(p.project_id)} silindi">${esc(p.project_id)} · Bu deneme silindi</span>`
    : `<button class="btn btn-outline btn-sm" data-act="openProject" data-arg="${esc(p.project_id)}">${esc(p.project_id)} · Projeye git →</button>`;
  if (p.status === 'MASADA_ACILDI') foot = `<div class="actions">${gone ? '' : p.masa_sonucu === 'RED_WALL_BLOCKED' ? pill('Kırmızı Duvar\'a takıldı', 'red') : pill('Projede açıldı', 'green')}${goBtn}<button class="btn btn-ghost btn-sm" data-act="chatStartDraft" data-arg="${idx}">Tekrar dene</button></div>`;
  else if (p.status === 'REDDEDILDI') foot = `<div class="actions">${pill('Denenmedi', '')}<button class="btn btn-ghost btn-sm" data-act="chatStartDraft" data-arg="${idx}">Yine de projede dene</button></div>`;
  else foot = `<div class="actions"><button class="btn btn-primary btn-sm" data-act="chatStartDraft" data-arg="${idx}">Evet, projede dene</button><button class="btn btn-ghost btn-sm" data-act="chatDecline" data-arg="${idx}">Hayır</button></div>`;
  return `<div class="proposal"><div class="proposal-head">${pill(a[0], a[1])}<strong>Bu değişikliği yeni bir projede denemek ister misiniz?</strong></div>
    <div class="proposal-body"><small>${esc(p.label)}</small><p>“${esc(p.talimat)}”</p></div>${foot}</div>`;
}

function chatMessageHTML(m, idx) {
  if (m.role === 'user') return `<div class="msg user"><div class="bubble">${nl2br(m.content)}</div></div>`;
  const notice = m.yeterli_bilgi === false ? `<div class="chat-note">Bu soru için yüklü mevzuatta yeterli dayanak bulunamadı.</div>` : '';
  const assess = !m.proposal && m.niyet === 'DEGISIKLIK_FIKRI' && m.degerlendirme ? `<div style="margin-top:8px">${pill((ASSESS[m.degerlendirme] || [''])[0], (ASSESS[m.degerlendirme] || ['', ''])[1])}</div>` : '';
  const srcs = m.kaynaklar || [];
  const open = ui.chat.openSources.has(idx);
  const src = srcs.length ? `<button class="text-link chat-src-link" data-act="chatToggleSources" data-arg="${idx}">${srcs.length} kaynak madde ${open ? '▴' : '▾'}</button>` : '';
  const sec = m.metrics?.total_ms ? `<span>${(m.metrics.total_ms / 1000).toFixed(0)} sn</span>` : '';
  const list = open ? `<div class="source-list" id="srcList-${idx}">${srcs.map((s) => `<button class="source-item" data-act="chatOpenSource" data-arg="${idx}|${esc(s.label)}">
      <span class="source-main"><strong>${esc(s.madde_no)} — ${esc(s.madde_basligi || 'Başlıksız')}</strong>
      <small>${s.degistirilemez ? '🔒 ' : ''}${esc(s.mevzuat_adi)}</small></span></button>`).join('')}</div>` : '';
  return `<div class="msg"><div class="msg-avatar">✳</div><div class="bubble">
    ${chatTextHTML(m.content)}${notice}${assess}
    ${m.proposal ? proposalHTML(m.proposal, idx) : ''}${destekCevapDugmeleri(m, idx)}
    <div class="msg-meta">${src}${sec}</div>${list}</div></div>`;
}

function renderChat(v) {
  if (!ui.chat.loaded) loadChatList();
  const msgs = ui.chat.conv?.messages || [];
  const viewingLive = isViewingLiveChat();
  // Başka bir sekmede / sayfa yenilenmeden önce gönderilmiş, cevabı hâlâ hazırlanan sohbet
  const externalPending = !!ui.chat.conv?.pending && !viewingLive && !(ui.chat.sending && ui.chat.convId === ui.chat.liveConvId);
  const welcome = !msgs.length && !viewingLive && !externalPending;
  const stream = welcome
    ? `<div class="msg"><div class="msg-avatar">✳</div><div class="bubble">
        ${isStudent() ? `<p>Merhaba! Yönetmelik ve yönergelerle ilgili sorularınızı yanıtlıyorum. Her cevabın altında dayandığı maddeleri görebilirsiniz.</p>
        <p>Dilekçe gerekiyorsa taslağını birlikte hazırlarız. Cevap yetmezse “Okula sor” ile sorunuzu okul çalışanlarına iletebilirsiniz.</p></div></div>`
    : `<p>Merhaba! Mevzuat hakkındaki sorularınızı yanıtlıyorum. Her cevabın altında dayandığı maddeleri görebilirsiniz.</p>
        <p>Bir değişiklik fikriniz varsa da sorabilirsiniz: üst normlara uygun olup olmadığını ve hangi maddeleri etkileyeceğini değerlendirip isterseniz yeni bir projede deneriz.</p></div></div>`}`
    : msgs.map(chatMessageHTML).join('');
  // Soru sunucuya yazılana kadar (birkaç milisaniye) soru balonu istemcide gösterilir; sonra sohbetin kendisinde durur
  const pendingUser = viewingLive
    ? `${ui.chat.startedAck ? '' : `<div class="msg user"><div class="bubble">${nl2br(ui.chat.pendingText)}</div></div>`}
    <div class="msg"><div class="msg-avatar">✳</div><div class="bubble" id="chatLive">${chatLiveHTML()}</div></div>`
    : externalPending ? '<div class="msg"><div class="msg-avatar">✳</div><div class="bubble"><div class="typing"><span class="spinner"></span> Cevap hazırlanıyor...</div></div></div>' : '';
  const list = ui.chat.list || [];
  const prevScroll = $('#chatStream')?.scrollTop;
  v.innerHTML = `
  <div class="page-head"><div><h1>${isStudent() ? 'Soru Sor' : 'Sohbet Asistanı'}</h1></div></div>
  ${isStudent() && ME.personel_talebi ? '<div class="banner blue"><h4>Personel başvurunuz onay bekliyor</h4>Yönetici onaylayınca sayfayı yenileyin; personel araçları açılır.</div>' : ''}
  <div class="chat-layout">
    <section class="card chat-main">
      <div class="card-head chat-head"><div><strong>${esc(ui.chat.conv?.title || 'Yeni sohbet')}</strong><div class="card-sub">Cevaplar bilgilendirme amaçlıdır; resmî hukuki görüş yerine geçmez.</div></div></div>
      <div class="chat-stream" id="chatStream">${stream}${pendingUser}</div>
      <div class="composer"><div class="composer-row"><textarea id="chatInput" placeholder="${ui.chat.sending && !viewingLive ? 'Diğer sohbetteki sorunun cevabı hazırlanıyor; cevap gelince yeni soru sorabilirsiniz.' : 'Sorunuzu yazın... (ör. Azami süre sonunda kaç ek sınav hakkı var?)'}" ${ui.chat.sending || externalPending ? 'disabled' : ''}>${esc(ui.chat.draft || '')}</textarea>
        <button class="btn btn-primary btn-sm composer-send" data-act="chatSend" ${ui.chat.sending || externalPending ? 'disabled' : ''}>Gönder ↑</button></div>
        <div class="examples-toggle"><button class="text-link" data-act="toggleExamples" aria-expanded="${ui.showExamples}" title="Örnek sorular">Örnek sorular <span class="arrow">${ui.showExamples ? '▴' : '▾'}</span></button></div>
        ${ui.showExamples ? `<div class="chips composer-chips">${(isStudent() ? STUDENT_EXAMPLES : [...CHAT_EXAMPLES.info, ...CHAT_EXAMPLES.idea]).map((q) => `<button class="chip" data-act="chatAskExample" data-arg="${esc(q)}">${esc(q)}</button>`).join('')}</div>` : ''}</div>
    </section>
    <aside class="chat-aside">
      <div class="card"><button class="new-chat-btn" data-act="chatNew">＋ Yeni sohbet</button>
        <div class="card-head" style="margin-top:12px"><h3>Sohbetlerim</h3></div>
        ${list.map((c) => {
          const busyConv = c.pending || (ui.chat.sending && c.conversation_id === ui.chat.liveConvId);
          return `<div class="list-row conv-row ${c.conversation_id === ui.chat.convId ? 'active' : ''}"><button class="row-main conv-open" data-act="chatOpen" data-arg="${esc(c.conversation_id)}" title="${esc(c.title)}">${esc(c.title)}</button>
          ${busyConv ? '<span class="spinner conv-spinner" title="Cevap hazırlanıyor"></span>' : `<button class="btn btn-ghost btn-sm" data-act="chatDelete" data-arg="${esc(c.conversation_id)}" title="Sohbeti sil">×</button>`}</div>`;
        }).join('')
          || '<div class="empty" style="padding:14px">Henüz sohbetiniz yok.</div>'}</div>
      ${destekOgrenciHTML()}
    </aside>
  </div>`;
  const st = $('#chatStream');
  if (st && ui.chat.scrollBottom) { st.scrollTop = st.scrollHeight; ui.chat.scrollBottom = false; }
  else if (st && prevScroll !== undefined) st.scrollTop = prevScroll;
  if (!ui.chat.sending) $('#chatInput')?.focus({ preventScroll: true });
  // Cevabı bu sekmenin dışında hazırlanan sohbet açıksa, cevap gelene kadar birkaç saniyede bir yenilenir
  if (externalPending && !ui.chat.pollTimer) {
    ui.chat.pollTimer = setTimeout(async () => {
      ui.chat.pollTimer = null;
      const id = ui.chat.convId;
      if (!id || ui.page !== 'chat') return;
      try {
        const r = await api(`/api/chat/conversations/${encodeURIComponent(id)}`);
        if (ui.chat.convId === id) { ui.chat.conv = r.conversation; if (!r.conversation.pending) { ui.chat.scrollBottom = true; loadChatList(); } }
      } catch (_) { /* sohbet silinmiş olabilir */ }
      if (ui.page === 'chat') render();
    }, 4000);
  }
}

// Ekrandaki sohbet, cevabı şu an akan sohbet mi?
function isViewingLiveChat() {
  if (!ui.chat.sending) return false;
  if (ui.chat.liveConvId) return ui.chat.convId === ui.chat.liveConvId;
  return ui.chat.followLive && ui.chat.convId === null;  // yeni sohbetin kimliği henüz gelmedi
}

// Akış sırasındaki geçici asistan balonu: cevap gelmeye başlayana kadar aşama bilgisi,
// sonra gelen metin (nihai, doğrulanmış mesaj gelince sohbet yeniden çizilir).
const TYPE_CARET = '⁣';  // görünmez işaret: imlecin metindeki yeri

function chatLiveHTML() {
  const live = ui.chat.live || { status: '', shown: '' };
  const sec = `<span id="chatSec">${live.started ? `· ${Math.round((Date.now() - live.started) / 1000)} sn` : ''}</span>`;
  if (!live.shown) return `<div class="typing"><span class="spinner"></span> ${esc(live.status || 'Hazırlanıyor')}... ${sec}</div>`;
  // Yarım kalmış biçim parçaları bir an ham görünmesin: sondaki açık "**" ve "[K.." gizlenir
  let t = live.shown.replace(/\s*\[K?\d*$/, '');
  if (((t.match(/\*\*/g) || []).length) % 2 === 1) t = t.replace(/\*\*(?!.*\*\*)/s, '');
  t = t.replace(/\*$/, '');
  const body = chatTextHTML(t + TYPE_CARET).replace(TYPE_CARET, '<span class="type-caret"></span>');
  return `${body}<div class="typing chat-live-status"><span class="spinner"></span> ${esc(live.status)} ${sec}</div>`;
}

// Daktilo tamponu: sunucudan düzensiz paketlerle gelen metin (live.target) ekrana kare kare,
// harf harf (live.shown) yansıtılır. Hız tampondaki birikime göre ayarlanır; böylece ekran
// gerçek akışın en fazla ~0,2 sn gerisinde kalır ve toplam süre değişmez.
const TYPE_BASE_CPS = 35;     // birikim yokken saniyedeki harf
const TYPE_CATCHUP = 5;       // birikimdeki her harf için ek hız (harf/sn)
const TYPE_DRAIN_CATCHUP = 14; // akış bittiğinde kalan metni hızla tamamlamak için

function chatTypeStep(ts) {
  const live = ui.chat.live;
  if (!live) return;
  const dt = live.lastTs ? Math.min(ts - live.lastTs, 100) / 1000 : 0;
  live.lastTs = ts;
  const backlog = live.target.length - live.shown.length;
  if (backlog > 0) {
    const cps = TYPE_BASE_CPS + backlog * (live.draining ? TYPE_DRAIN_CATCHUP : TYPE_CATCHUP);
    live.carry += cps * dt;
    const n = Math.min(backlog, Math.floor(live.carry));
    if (n > 0) {
      live.carry -= n;
      live.shown = live.target.slice(0, live.shown.length + n);
      updateChatLive();
    }
  }
  if (live.shown.length < live.target.length) live.raf = requestAnimationFrame(chatTypeStep);
  else {
    live.raf = null; live.lastTs = 0; live.carry = 0;
    if (live.onDrained) { const f = live.onDrained; live.onDrained = null; f(); }
  }
}

function chatTypeKick() {
  const live = ui.chat.live;
  if (live && !live.raf && live.shown.length < live.target.length) live.raf = requestAnimationFrame(chatTypeStep);
}

// Akış bitti: kalan metni hızla yaz, en geç 1,5 sn sonra devam et (sekme arka plandaysa rAF durur)
function chatTypeDrain() {
  const live = ui.chat.live;
  if (!live || live.shown.length >= live.target.length) return Promise.resolve();
  live.draining = true;
  return new Promise((resolve) => {
    const timer = setTimeout(() => { live.onDrained = null; resolve(); }, 1500);
    live.onDrained = () => { clearTimeout(timer); resolve(); };
    chatTypeKick();
  });
}

function chatTypeStop() {
  const live = ui.chat.live;
  if (live && live.raf) cancelAnimationFrame(live.raf);
  if (live) { live.raf = null; live.onDrained = null; }
}

function updateChatLive() {
  const el = $('#chatLive');
  if (!el) return;
  const st = $('#chatStream');
  const nearBottom = st ? st.scrollHeight - st.scrollTop - st.clientHeight < 80 : false;
  el.innerHTML = chatLiveHTML();
  if (st && nearBottom) st.scrollTop = st.scrollHeight;
}

// /api/chat/ask_stream (SSE) yanıtını okur; her olay için onEvent(tür, veri) çağrılır, "done" verisi döner.
async function chatAskStream(body, onEvent) {
  let res;
  try {
    res = await fetch('/api/chat/ask_stream', { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream' }, body: JSON.stringify(body) });
  } catch (_) { throw new ApiError('Sunucuya ulaşılamadı. Sunucunun çalıştığından emin olun.'); }
  if (res.status === 401) { let d = null; try { d = await res.json(); } catch (_) { /* yok */ } showLogin(sessionClosedMessage(d)); throw new ApiError('Oturum kapandı.'); }
  if (!res.ok || !res.body) {
    let data = null; try { data = await res.json(); } catch (_) { /* yok */ }
    throw new ApiError((data && typeof data.detail === 'string' && data.detail) || 'İşlem tamamlanamadı.');
  }
  const reader = res.body.getReader();
  const decoder = new TextDecoder('utf-8');
  let buf = '', done = null;
  const handle = (block) => {
    let ev = 'message'; const lines = [];
    block.split('\n').forEach((l) => { if (l.startsWith('event:')) ev = l.slice(6).trim(); else if (l.startsWith('data:')) lines.push(l.slice(5).replace(/^ /, '')); });
    if (!lines.length) return;  // ": canli" gibi yorum satırları
    let data; try { data = JSON.parse(lines.join('\n')); } catch (_) { return; }
    if (ev === 'error') throw new ApiError(data.detail || 'Cevap üretilemedi.');
    if (ev === 'done') done = data; else onEvent(ev, data);
  };
  for (;;) {
    const { value, done: end } = await reader.read();
    if (value) buf += decoder.decode(value, { stream: true });
    buf = buf.replace(/\r\n/g, '\n');
    let i;
    while ((i = buf.indexOf('\n\n')) !== -1) { const block = buf.slice(0, i); buf = buf.slice(i + 2); handle(block); }
    if (end) break;
  }
  if (buf.trim()) handle(buf);
  if (!done) throw new ApiError('Bağlantı cevap tamamlanmadan kesildi. Cevap birazdan sohbet geçmişinde görünebilir.');
  return done;
}

async function chatSend(text) {
  const msg = (text || '').trim();
  if (!msg || ui.chat.sending) return;
  ui.chat.sending = true; ui.chat.pendingText = msg; ui.chat.draft = ''; ui.chat.focusIdx = null; ui.chat.scrollBottom = true;
  // Canlı cevabın sohbeti: mevcut sohbet ya da (yeni sohbetse) sunucunun "started" olayıyla gelecek kimlik
  ui.chat.liveConvId = ui.chat.convId; ui.chat.startedAck = false; ui.chat.followLive = true;
  ui.chat.live = { status: 'Mesaj gönderiliyor', target: '', shown: '', started: Date.now(), raf: null, lastTs: 0, carry: 0, draining: false, onDrained: null };
  render();
  const timer = setInterval(() => { const el = $('#chatSec'); if (el) el.textContent = `· ${Math.round((Date.now() - ui.chat.live.started) / 1000)} sn`; }, 1000);
  let res = null;
  try {
    res = await chatAskStream({ message: msg, conversation_id: ui.chat.convId }, (ev, data) => {
      if (ev === 'started') {
        // Soru sohbete yazıldı: yeni sohbet hemen "Sohbetlerim" listesinde, dönen işaretle görünür
        const id = data.conversation.conversation_id;
        ui.chat.liveConvId = id; ui.chat.startedAck = true;
        ui.chat.list = data.conversations || ui.chat.list;
        if (ui.chat.followLive && (ui.chat.convId === null || ui.chat.convId === id)) { ui.chat.convId = id; ui.chat.conv = data.conversation; ui.chat.scrollBottom = true; }
        if (ui.page === 'chat') render();
      } else if (ev === 'status') { ui.chat.live.status = data.text || ui.chat.live.status; updateChatLive(); }
      else if (ev === 'delta') { ui.chat.live.target += data.text || ''; chatTypeKick(); }
    });
    await chatTypeDrain();
  }
  catch (err) {
    if (err.message !== 'Oturum kapandı.') toast(err.message, 'error');
    if (isViewingLiveChat()) ui.chat.draft = msg;  // soru, yazıldığı sohbet açıksa kutuya geri konur
  }
  finally { clearInterval(timer); chatTypeStop(); }
  const liveId = ui.chat.liveConvId;
  const viewing = isViewingLiveChat();
  Object.assign(ui.chat, { sending: false, liveConvId: null, startedAck: false, followLive: false });
  if (res) {
    ui.chat.list = (res.conversations || ui.chat.list).map((c) => (c.conversation_id === liveId ? { ...c, pending: false } : c));
    if (viewing) { ui.chat.conv = res.conversation; ui.chat.convId = res.conversation.conversation_id; ui.chat.scrollBottom = true; }
  } else if (liveId) {
    // Cevap üretilemedi: sunucu soruyu geri aldı (boş kalan yeni sohbet silindi); ekran ve liste tazelenir
    await loadChatList();
    if (ui.chat.convId === liveId) {
      try { ui.chat.conv = (await api(`/api/chat/conversations/${encodeURIComponent(liveId)}`)).conversation; }
      catch (_) { ui.chat.convId = null; ui.chat.conv = null; }
    }
  }
  if (ui.page === 'chat') render();
  // "evet" gibi bir cevapla bekleyen öneri kabul edildiyse proje açılır (yalnızca o sohbet açıksa)
  const last = viewing ? res?.conversation?.messages?.slice(-1)[0] : null;
  if (last && last.start_draft_for != null) chatStartDraft(last.start_draft_for);
}

async function chatStartDraft(idx) {
  const m = ui.chat.conv?.messages?.[Number(idx)];
  if (!m || !m.proposal) return;
  const r = await busy('Proje açılıyor, taslak hazırlanıyor...', `${m.proposal.label} · değişiklik yazılıyor ve üst norm denetimi yapılıyor`,
    () => api('/api/chat/start_draft', { conversation_id: ui.chat.convId, message_index: Number(idx) }));
  if (!r) return;
  ui.chat.conv = r.conversation;
  Object.assign(ui, { cmd: '', quote: '', manual: false, docSearch: '', articleSearch: '', dismissedBanner: null, reviewPreview: null });
  ui.adaptFailures.clear(); ui.triageFailed = false;
  S = r.state;
  ui.scrollTarget = S.has_active_article ? resultTarget() : landingTarget();
  navigate('editor'); render();
  if ((S.work_stage || 0) >= 4) toast(`${S.current_project_id || 'Proje'} açıldı ve kaydedildi.`, 'success');
  else if (S.last_turn?.turn_action === 'RED_WALL_BLOCKED') toast('Proje açıldı ancak Kırmızı Duvar değişikliği durdurdu; gerekçesi ekranda.', 'error');
  else toast('Proje açıldı.', '');
}

async function chatOpenSource(idx, label) {
  const m = ui.chat.conv?.messages?.[Number(idx)];
  const s = [...(m?.kaynaklar || []), ...(m?.diger_kaynaklar || [])].find((x) => x.label === label);
  if (!s) return;
  ui.chat.focusIdx = Number(idx); ui.chat.focusLabel = label;
  // Sohbet, açıldığı kütüphanenin maddelerini gösterir; başka kütüphanenin belgesi önbelleğe yazılmaz
  const kut = ui.chat.conv?.kutuphane || S.kutuphane.id;
  const own = kut === S.kutuphane.id;
  const doc = (own && ui.docCache[s.mevzuat_id])
    || await busy('Madde açılıyor...', '', () => api(`/api/library/document?mevzuat_id=${encodeURIComponent(s.mevzuat_id)}&kutuphane=${encodeURIComponent(kut)}`));
  if (!doc) return;
  if (own) ui.docCache[s.mevzuat_id] = doc;
  const art = (doc.maddeler || []).find((x) => x.madde_id === s.madde_id);
  render();
  openModal(`<div class="modal-head"><div><div class="mini-label" style="margin:0">${esc(LEVEL[s.norm_seviyesi] || '')}${s.degistirilemez ? ' · 🔒 değiştirilemez' : ''}</div>
      <h2>${esc(s.madde_no)} — ${esc(s.madde_basligi || 'Başlıksız')}</h2><div class="card-sub">${esc(s.mevzuat_adi)}</div></div><button class="close" data-act="closeModal">×</button></div>
    <div class="source-text">${art ? nl2br(art.tam_metin) : '<div class="empty">Madde metni bulunamadı.</div>'}</div>
    <div class="modal-foot">${isStudent() ? '' : `<button class="btn btn-outline" data-act="chatOpenInLibrary" data-arg="${esc(s.mevzuat_id)}">Belgeyi Kütüphanede aç</button>`}<button class="btn btn-primary" data-act="closeModal">Kapat</button></div>`);
}
