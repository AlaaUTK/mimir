/* review.js — Son kontrol: LLM incelemesi, etkileşimli düzeltme ve rapor.
   Ortak durum ve yardımcılar core.js'tedir; yükleme sırası index.html'dedir. */
'use strict';

/* ---- Son kontrol: bozuk atıflar, son metinlerin LLM denetimi, atıfı olmayan ilgili maddeler ---- */
const FINAL_UYUM = { UYUMLU: ['Üst norma uygun', 'green'], UYARI: ['Uyarı', 'amber'], IHLAL: ['Aykırılık şüphesi', 'red'] };
function finalReviewIssues(fr) {
  if (!fr) return 0;
  // "Kalsın" denen ilgili maddeler açık konu sayılmaz
  const openRel = (fr.ilgili_maddeler || []).filter((m) => !S?.review_kept?.[m.madde_id]).length;
  return (fr.bozuk_atiflar || []).length + (fr.tutarlilik_bulgulari || []).filter((c) => !c.onceden_var).length + openRel;
}
function finalReviewHTML(fr) {
  if (!fr) return '';
  const broken = fr.bozuk_atiflar || [], allCons = fr.tutarlilik_bulgulari || [], rel = fr.ilgili_maddeler || [], verdicts = fr.madde_degerlendirmeleri || [];
  // titleHTML kaçışlanmış gelir; düzenlenen maddenin adının sağında "✓ Düzenlendi" işareti durur
  const row = (titleHTML, text, actions) => `<div class="fr-item fr-finding"><div class="fr-body"><strong>${titleHTML}</strong><p>${text}</p></div>${actions || ''}</div>`;
  const llmNote = fr.llm_durumu === 'TAMAM' ? '' : fr.llm_durumu === 'HATA'
    ? '<div class="banner amber" style="margin:0 0 10px">Yapay zekâ denetimi bu sefer yapılamadı (model yanıt vermedi); kural tabanlı denetimler yapıldı. "Kontrolü yenile" ile tekrar deneyebilirsiniz.</div>' : '';
  const sections = [];
  // Değişiklikten önce de var olan tutarsızlıklar kapalı bir bilgi bölümünde, düzenleme düğmesi olmadan gösterilir
  const cons = allCons.filter((c) => !c.onceden_var), oldCons = allCons.filter((c) => c.onceden_var);
  const consRow = (c) => {
    const labels = c.maddeler || [];
    const i = frRegister({ kaynak: 'tutarlilik', madde_id: (c.madde_idleri || [])[0] || '', etiket: labels.join(' ↔ '), aciklama: c.aciklama });
    const title = labels.map((l, k) => esc(l) + (c.onceden_var ? '' : frEditedPill((c.madde_idleri || [])[k]))).join(' ↔ ');
    return row(title, esc(c.aciklama), frActionsHTML(i, c.onceden_var ? [] : c.madde_idleri || [], { labels }));
  };
  sections.push(`<div class="fr-sec"><h4>Bozuk fıkra / bent atıfları <span class="fr-count ${broken.length ? 'bad' : ''}">${broken.length}</span></h4>${broken.length
    ? broken.map((b) => row(esc(b.atif_yapan_etiket) + frEditedPill(b.atif_yapan_id), `${esc(b.sorun)}<br><small>“${esc(b.alinti)}”</small>`,
      frActionsHTML(frRegister({ kaynak: 'atif', madde_id: b.atif_yapan_id, etiket: b.atif_yapan_etiket, aciklama: b.sorun }), [b.atif_yapan_id], { open: true }))).join('')
    : '<p class="fr-ok">✓ Kaldırılan ya da numarası kayan fıkra/bende yapılmış atıf yok.</p>'}</div>`);
  if (fr.llm_durumu === 'TAMAM') {
    sections.push(`<div class="fr-sec"><h4>Son metinlerin üst norm denetimi</h4>${verdicts.map((v) => `<div class="fr-item"><div><strong>${esc(v.etiket)}</strong> ${pill(...(FINAL_UYUM[v.kod] || [v.kod, '']))}<p>${esc(v.gerekce)}</p></div></div>`).join('')}</div>`);
    sections.push(`<div class="fr-sec"><h4>Değişen maddelerin birbiriyle tutarlılığı <span class="fr-count ${cons.length ? 'bad' : ''}">${cons.length}</span></h4>${cons.length
      ? `<p class="fr-hint">Bulguyu maddeyi değiştirmeden pakete not olarak ekleyebilir ya da ilgili maddeyi yeniden düzenletebilirsiniz.</p>` + cons.map(consRow).join('')
      : `<p class="fr-ok">✓ ${verdicts.length > 1 ? 'Değişikliğin doğurduğu bir çelişki bulunmadı.' : 'Tek madde değişti; karşılaştırılacak başka madde yok.'}</p>`}</div>`);
    if (oldCons.length) sections.push(`<details class="fr-sec"><summary>Bilgi: mevzuatta önceden var olan tutarsızlıklar (${oldCons.length})</summary>
      <p class="fr-hint">Bunlar yürürlükteki metinde de vardı; sizin değişikliğinizden kaynaklanmıyor ve bu paket için düzeltmeniz gerekmez. İsterseniz pakete not olarak ekleyebilirsiniz.</p>${oldCons.map(consRow).join('')}</details>`);
  }
  const keptIds = Object.keys(S?.review_kept || {});
  // "Tümünü düzenle": kalsın denmemiş, değiştirilebilir ve bu rapordan sonra düzenlenmemiş maddeler
  const batchable = rel.filter((m) => !m.ust_norm_engeli && !S?.review_kept?.[m.madde_id] && !isLockedId(m.madde_id)
    && !(S?.full_check_stale && S.package_decisions?.[m.madde_id]?.son_kontrol));
  ui.relBatch = batchable.map((m) => ({ madde_id: m.madde_id, gerekce: m.gerekce || '', etiket: m.etiket || '', kaynak: 'ilgili' }));
  const batchBtn = batchable.length > 1 && !(S?.review_queue || []).length
    ? `<button class="btn btn-primary btn-sm fr-batch" data-act="reviewBatch">Tümünü düzenle (${batchable.length})</button>` : '';
  sections.push(`<div class="fr-sec"><h4>Atıfı olmayan ama ilgili maddeler <span class="fr-count ${rel.length ? 'bad' : ''}">${rel.length}</span>${batchBtn}</h4>${rel.length
    ? `<p class="fr-hint">Göz simgesiyle maddeyi açıp metne bakıp "Değiştir" ya da "Kalsın" diyebilirsiniz.</p>` + rel.map((m) => row(esc(`${m.etiket} — ${m.baslik}`) + frEditedPill(m.madde_id), `${esc(m.gerekce)}${upperBlockHTML(m.ust_norm_engeli)}<br><small>Benzediği değişiklik: ${esc(m.degisen_etiket)}</small>`,
      frActionsHTML(frRegister({ kaynak: 'ilgili', madde_id: m.madde_id, etiket: m.etiket, baslik: m.baslik, aciklama: m.gerekce, engel: m.ust_norm_engeli || null }), m.ust_norm_engeli ? [] : [m.madde_id], { open: true, keep: true }))).join('')
    : `<p class="fr-ok">✓ ${fr.aday_sayisi ? `Anlamsal aramada ${fr.aday_sayisi} benzer madde incelendi; gözden geçirilmesi gereken çıkmadı.` : 'Atıf grafı dışında benzer madde bulunmadı.'}</p>`}
    ${keptIds.length ? `<p class="fr-hint" style="margin-top:6px">"Kalsın" dediğiniz maddeler (tekrar önerilmez): ${keptIds.map((id) => `${esc(S.review_kept[id].etiket || id)} <a class="text-link" data-act="frUnkeep" data-arg="${esc(id)}">geri al</a>`).join(' · ')}</p>` : ''}</div>`);
  const staleNote = S?.full_check_stale ? '<div class="banner amber" style="margin:0 0 10px">Bu rapor son düzeltmelerinizden önce hazırlandı. "✓ Düzenlendi" işaretli maddeler değişti; düzenlemeleri bitirince üstteki "Son kontrolü yenile" ile raporu güncelleyin.</div>' : '';
  return `<div class="card fr-card"><div class="card-head"><div><h3>Son kontrol</h3><div class="card-sub">Son metinler yapay zekâ ile yeniden okundu, atıflar kural ile tarandı${fr.sure_sn ? ` · ${String(fr.sure_sn).replace('.', ',')} sn` : ''}</div></div></div>
    ${staleNote}${llmNote}${fr.genel_degerlendirme ? `<p class="fr-summary">${esc(fr.genel_degerlendirme)}</p>` : ''}${sections.join('')}</div>`;
}

/* ---- Etkileşimli son kontrol ----
   Her bulguda: "Değişiklik paketine ekle" (madde değişmez, Word çıktısına not düşer),
   "Maddeyi düzenle" (onay aşamasına dönülür, yalnızca o madde LLM'e yeniden yazdırılır) ve
   "Maddeyi aç" (göz simgesi; ortada tekli önizleme; altında "Değiştir / Kalsın"). Düğmeler bulguyu sıra numarasıyla
   (ui.frItems) gösterir; liste her rapor çiziminde yeniden kurulur. */
// Farkın üst normdan geldiği maddede düzeltme önerilmez; yazılacak taslak üst norm denetiminden geçemez
function upperBlockHTML(e) {
  return e ? `<span class="fr-upper"><strong>Bu fark üst normdan geliyor, giderilemez:</strong> ${esc(e.etiket)}. ${esc(e.gerekce || '')}</span>` : '';
}
function frRegister(it) {
  it.anahtar = `${it.kaynak}|${it.madde_id || it.etiket || ''}|${String(it.aciklama || '').slice(0, 160)}`;
  ui.frItems.push(it);
  return ui.frItems.length - 1;
}
function frHasNote(it) { return (S?.review_notes || []).some((n) => n.anahtar === it.anahtar); }
// Bu rapordan sonra son kontrolde düzenlenip onaylanan madde
function frEdited(id) { return !!(id && S?.full_check_stale && S.package_decisions?.[id]?.son_kontrol); }
function frEditedPill(id) { return frEdited(id) ? ` <span class="pill green fr-done">✓ Düzenlendi</span>` : ''; }
function frActionsHTML(i, ids, opts = {}) {
  const it = ui.frItems[i];
  const btns = [];
  const editable = (ids || []).filter((id) => id && !isLockedId(id));
  if (opts.keep && it.madde_id && S?.review_kept?.[it.madde_id]) {
    return `<div class="fr-actions">${pill('Kalsın dendi', '')}<button class="btn btn-ghost btn-sm" data-act="frUnkeep" data-arg="${esc(it.madde_id)}">Geri al</button></div>`;
  }
  // Sütunlar: pakete ekle | maddeyi aç | düzenle. Izgara bulguya özeldir;
  // düzenle düğmeleri yalnızca kendi bulgusundaki en uzun ada göre eşitlenir.
  const names = Object.fromEntries((ids || []).map((id, k) => [id, (opts.labels || [])[k] || '']));
  it.adlar = names;
  const noted = frHasNote(it);
  btns.push(frIconBtn('frNote', i, noted ? 'check' : 'plus', noted ? 'Pakette · çıkar' : 'Değişiklik paketine ekle', noted ? 'fr-note on' : 'fr-note'));
  const openBtn = (id) => frIconBtn('frOpen', `${i}|${id}`, 'eye', 'Maddeyi aç', 'fr-open', names[id]);
  if (!editable.length && opts.open && it.madde_id) btns.push(openBtn(it.madde_id));
  if (it.engel) btns.push(`<button class="btn btn-primary btn-sm fr-main" data-act="frKeep" data-arg="${i}">Kalsın</button>`);
  editable.forEach((id) => {
    const name = names[id];
    const edited = frEdited(id);
    const lbl = editable.length > 1 ? `${name || 'Maddeyi'} ${edited ? 'tekrar ' : ''}düzenle` : (edited ? 'Tekrar düzenle' : 'Maddeyi düzenle');
    btns.push(openBtn(id), `<button class="btn btn-primary btn-sm fr-main" data-act="frEdit" data-arg="${i}|${esc(id)}">${esc(lbl)}</button>`);
  });
  return `<div class="fr-actions fr-grid">${btns.join('')}</div>`;
}
const FR_ICONS = {
  eye: '<path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  check: '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
};
// Simge düğmesi: adı üzerine gelince ya da klavyeyle odaklanınca balonda görünür
function frIconBtn(act, arg, icon, tip, cls, name) {
  return `<button class="btn btn-outline btn-sm fr-icon ${cls}" data-act="${act}" data-arg="${esc(String(arg))}" data-tip="${esc(tip)}" aria-label="${esc(name ? `${tip}: ${name}` : tip)}"><svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${FR_ICONS[icon]}</svg></button>`;
}

function reviewPreviewHTML() {
  const p = ui.reviewPreview;
  if (!p) return '';
  const doc = docIdForMadde(p.madde_id);
  const full = doc ? ui.docCache[doc.mevzuat_id] : null;
  if (doc && !full) setTimeout(() => ensureDoc(doc.mevzuat_id), 0);
  const arts = full ? full.maddeler || [] : [];
  const m = arts.find((a) => a.madde_id === p.madde_id);
  const dec = S.package_decisions?.[p.madde_id];
  const approvedTxt = dec?.decision === 'ONAYLANDI' ? dec.proposed_text : null;
  const changed = {};
  Object.values(S.package_decisions || {}).forEach((d) => { if (d.decision === 'ONAYLANDI' && d.madde_id !== p.madde_id && d.proposed_text) changed[d.madde_id] = d.proposed_text; });
  const focus = m ? `<div class="focus-card left" id="focus-main"><div class="focus-top"><span class="focus-chip">${approvedTxt ? 'Pakette onaylanan hâli' : 'Yürürlükteki hâli'}</span></div>
    ${m.bolum ? `<div class="pdf-bolum">${esc(m.bolum)}</div>` : ''}<div class="pdf-art-title">${esc(articleTitle(m))}</div>
    <div class="pdf-art-body">${esc(approvedTxt || m.tam_metin || '')}</div></div>` : '';
  const body = full
    ? viewerHTML('main', esc(full.mevzuat_adi), approvedTxt ? pill('Bu pakette değişti', 'green') : '', docPageHTML(full.mevzuat_adi, arts, p.madde_id, focus, { changed }))
    : '<div class="empty"><span class="spinner"></span><p>Belge yükleniyor...</p></div>';
  const locked = isLockedId(p.madde_id);
  return `<div class="card review-preview" id="reviewPreview">
    <div class="card-head"><div><div class="mini-label">Son kontrol · madde önizleme</div><h3>${esc(p.etiket || p.madde_id)}${p.baslik ? ` — ${esc(p.baslik)}` : ''}</h3>
      ${p.aciklama ? `<div class="card-sub">${esc(p.aciklama)}</div>` : ''}</div><button class="close" data-act="frClose" title="Önizlemeyi kapat">×</button></div>
    <div class="single-view">${body}</div>
    <div class="decision-bar">${p.engel
      ? `<div><strong>Bu madde değiştirilemez</strong><div class="card-sub">${upperBlockHTML(p.engel)}</div></div>
      <div class="actions"><button class="btn btn-primary btn-sm" data-act="frKeep" data-arg="${p.i}">Kalsın</button></div>`
      : locked
      ? '<div><strong>Bu madde üst normdur</strong><div class="card-sub">Belgesi kütüphanede değiştirilemez olarak işaretli; isterseniz bulguyu pakete not olarak ekleyin.</div></div>'
      : `<div><strong>Bu madde değiştirilsin mi?</strong><div class="card-sub">"Değiştir" derseniz proje onay aşamasına döner; yalnızca bu madde yapay zekâya yeniden yazdırılır ve sonucu onayınıza sunulur. Onaylarsanız sonuç çıktılara eklenir.</div></div>
      <div class="actions"><button class="btn btn-outline btn-sm" data-act="frKeep" data-arg="${p.i}|${esc(p.madde_id)}">Kalsın</button>
      <button class="btn btn-primary" data-act="frEdit" data-arg="${p.i}|${esc(p.madde_id)}">Değiştir</button></div>`}</div></div>`;
}

// Onay aşamasında, açık son kontrol düzeltmesinin üstteki bilgi kartı
function reviewEditCardHTML(isReviewArticle) {
  const r = S.review_edit;
  return `<div class="card review-edit-card" id="reviewEditCard"><div><div class="mini-label">Son kontrol düzeltmesi</div>
    <strong>${esc(r.etiket)}</strong><div class="card-sub">${isReviewArticle
      ? 'Proje onay aşamasına döndü. Yalnızca bu madde yeniden yazıldı; yeni taslağı onaylarsanız ikinci değişiklik kaydedilir, onaylamazsanız önceki hâli kalır.'
      : 'Bu maddenin düzeltmesi onayınızı bekliyor.'}</div>
    ${reviewQueueNoteHTML()}</div>
    <div class="actions">${(S.review_queue || []).length ? '<button class="btn btn-ghost btn-sm" data-act="reviewBatchCancel">Kalanları iptal et</button>' : ''}
    ${isReviewArticle ? '' : `<button class="btn btn-primary btn-sm" data-act="openArticle" data-arg="${esc(r.madde_id)}">Maddeye dön</button>`}</div></div>`;
}
function reviewQueueNoteHTML() {
  const q = S.review_queue || [];
  if (!q.length) return '';
  const ready = new Set(S.review_prefetched || []), running = new Set(S.review_prefetching || []);
  const tag = (x) => ready.has(x.madde_id) ? ' <span class="prefetch-tag ready">hazır ✓</span>'
    : running.has(x.madde_id) ? ' <span class="prefetch-tag">arka planda yazılıyor…</span>' : '';
  return `<div class="card-sub" style="margin-top:4px"><strong>Toplu düzenleme:</strong> siz bu maddeye karar verirken sıradakiler arka planda yazılır; karar verince sıradaki madde kendiliğinden açılır. Sırada ${q.length} madde var: ${q.map((x) => esc(x.etiket || x.madde_id) + tag(x)).join(', ')}.</div>`;
}
function reviewDecisionBarHTML() {
  const r = S.review_edit;
  const curVer = S.comparison_view?.current_version || {};
  const redWall = curVer.conflict_level === 'BLOKLAYICI_KIRMIZI_DUVAR';
  const sub = !r.draft_ready
    ? 'Düzeltme taslağı henüz yok. Yeni taslak isteyebilir ya da önceki hâlinde bırakabilirsiniz.'
    : redWall
      ? `${redWallTextHTML(curVer)} Önceki hâlinde bırakabilir ya da aşağıya bu sınıra uyan bir yorum yazıp yeni taslak isteyebilirsiniz.`
      : `Onaylarsanız bu metin pakete yazılır${r.had_decision ? ' ve ilk değişikliğin yerini alır' : ''}. Onaylamazsanız ${r.had_decision ? 'ilk değişiklik' : 'yürürlükteki metin'} kalır.`;
  return `<div class="decision-bar"><div><strong>Son kontrol düzeltmesi için kararınız</strong><div class="card-sub">${sub}</div></div>
    <div class="actions"><button class="btn btn-danger-outline btn-sm" data-act="reviewDecide" data-arg="0">Önceki hâli kalsın</button>
    <button class="btn btn-success" data-act="reviewDecide" data-arg="1" ${r.draft_ready && !redWall ? '' : 'disabled'}>✓ Düzeltmeyi onayla</button></div></div>
    <div class="review-redraft"><label for="reviewNote">Taslakta neyi değiştirelim? <span>Yorumunuz mevcut taslağın üzerine uygulanır; boş bırakırsanız taslak aynı konu için yeniden yazılır.</span></label>
      <div class="review-redraft-row"><textarea id="reviewNote" class="input" rows="2" placeholder="Örn. 2. fıkraya dokunma, yalnızca eşiği 2,50 yap; &quot;sınamalı&quot; ifadesini koru.">${esc(ui.reviewNote || '')}</textarea>
      <button class="btn btn-primary btn-sm" data-act="reviewRedraft">↻ Yeni taslak iste</button></div></div>`;
}

async function reviewEdit(it, id) {
  const res = await busy('Düzeltme taslağı hazırlanıyor...', 'Proje onay aşamasına döndü; yalnızca bu madde yeniden yazılıyor ve üst norm denetiminden geçiriliyor',
    () => api('/api/review_edit', { madde_id: id, gerekce: it.aciklama || '', kaynak: it.kaynak || '', talimat: it.talimat || '' }));
  if (!res) { ui.reviewBatchActive = false; return; }  // hata: toplu düzenleme duraklar ("Devam et" ile sürer)
  ui.reviewPreview = null; ui.manual = false; ui.dismissedBanner = null;
  S = res; ui.scrollTarget = { sel: ['#reviewEditCard', '#wsHead'], always: true, also: '#focus-right' };
  navigate('editor'); render();
  maybePrefetchReview();
}
// Toplu düzenleme: kullanıcı açık maddeye karar verirken sıradaki maddelerin taslakları arka planda
// (bekleme ekranı olmadan) tek tek önceden yazılır. Yorumla yeni taslak isteği bununla aynı anda çalışır.
function maybePrefetchReview() {
  if (!ui.reviewBatchActive || ui.reviewPrefetching || !S) return;
  if (ui.reviewPrefetchPauseUntil && Date.now() < ui.reviewPrefetchPauseUntil) return;
  const done = new Set([...(S.review_prefetched || []), ...(S.review_prefetching || [])]);
  const active = S.review_edit && S.review_edit.madde_id;
  // Sunucuyla aynı kural: açık düzeltme yokken sıranın ilk maddesini ön plan açar
  const candidates = (S.review_queue || []).slice(S.review_edit ? 0 : 1);
  if (!candidates.some((q) => !done.has(q.madde_id) && q.madde_id !== active)) return;
  ui.reviewPrefetching = true;
  (async () => {
    let ok = false;
    try {
      const data = await api('/api/review_prefetch', {});
      // Yalnızca önbellek alanları alınır: ön planda süren bir işlemin durumunun üzerine yazılmaz
      if (data && S) { S.review_prefetched = data.review_prefetched || []; S.review_prefetching = data.review_prefetching || []; render(); }
      ok = true;
    } catch (_) {
      ui.reviewPrefetchPauseUntil = Date.now() + 15000;  // sessizce durur; madde açılınca normal yoldan yazılır
    } finally { ui.reviewPrefetching = false; }
    if (ok) maybePrefetchReview();
  })();
}
// Toplu düzenleme: açık düzeltme yokken ve bütün kararlar verilmişken sıradaki madde açılır
function maybeNextReview() {
  if (!ui.reviewBatchActive || ui.reviewStarting || !S || S.review_edit || !S.all_cascade_completed) return;
  if (!(S.review_queue || []).length) { ui.reviewBatchActive = false; return; }
  ui.reviewStarting = true;
  setTimeout(async () => {
    const next = (S.review_queue || [])[0];
    try { if (next) await reviewEdit({ aciklama: next.gerekce, kaynak: next.kaynak }, next.madde_id); } finally { ui.reviewStarting = false; }
  }, 0);
}
async function reviewDecide(accept) {
  const res = await busy(accept ? 'Düzeltme onaylanıyor...' : 'Önceki hâline dönülüyor...', '', () => api('/api/review_decision', { accept }));
  if (!res) return;
  ui.manual = false; ui.dismissedBanner = null;
  // Sıradaki düzeltme açılacaksa reviewEdit yönlendirir; değilse "Bitir ve indir" kartına ya da bağlı maddelere
  ui.scrollTarget = (res.review_queue || []).length ? null : res.all_cascade_completed ? { sel: '#doneCard', always: true } : ['#dominoPanel', '#wsHead'];
  applyState(res);
  // Son kontrol kendiliğinden yenilenmez: kullanıcı düzenlemeleri bitirip "Son kontrolü yenile"ye basar
  if ((res.review_queue || []).length) { maybeNextReview(); return; }
  if (accept) toast(res.full_check_stale ? 'Düzeltme kaydedildi. Düzenlemeleri bitirince "Son kontrolü yenile"ye basın.' : 'Düzeltme kaydedildi.', 'success');
}

/* ---- Son kontrol raporu (proje ekranının 6. adımında gösterilir) ---- */
function checkReportHTML(r) {
  ui.frItems = [];
  const warnings = r.cross_check_warnings || [];
  const items = r.comparison_items || [];
  const docs = r.modified_documents_preview || [];
  const gm = r.transitional_article_proposal || {};
  const tabs = [['cross', 'Sonuç', warnings.length + finalReviewIssues(r.final_review)], ['docs', 'Değişen belgeler', ''], ['gm', 'Geçiş hükmü', gm.is_approved ? '✓' : ''], ['senate', 'Senato özeti', '']];
  let body = '';
  if (ui.checkTab === 'cross') {
    body = `${warnings.length ? warnings.map((w) => `<div class="banner amber"><div style="display:flex;justify-content:space-between;gap:12px;align-items:flex-start"><div><h4>${esc(w.alt_mevzuat_adi)} — ${esc(w.alt_madde_no)}${frEditedPill(w.alt_madde_id)}</h4>${w.uyari_tipi === 'ONAYLANMAYAN_ALT_MADDE' ? (w.otomatik ? `Ön değerlendirmede değişiklik gerekmediği için mevcut metin otomatik korundu${w.gerekce ? `: ${esc(w.gerekce)}` : '.'}` : 'Bu maddede mevcut metni korudunuz; ana değişiklikle çelişmediğinden emin olun.') : 'Bu madde henüz ana değişikliğe göre gözden geçirilmedi.'}</div>
      ${frActionsHTML(frRegister({ kaynak: 'bagli', madde_id: w.alt_madde_id, etiket: shortDoc(`${w.alt_mevzuat_adi} ${w.alt_madde_no}`), aciklama: w.aciklama || '' }), [w.alt_madde_id], { open: true })}</div></div>`).join('') : '<div class="banner green">✓ Bağlı maddelerde eksik kalan bir şey görünmüyor.</div>'}
      ${finalReviewHTML(r.final_review)}
      <div class="section-title" style="margin-top:8px"><h2>Değişiklikleriniz</h2></div>
      ${items.map((it) => `<div class="card" style="margin-bottom:14px"><div class="card-head"><div><div class="mini-label">${esc(it.mevzuat_adi)}</div><h3>${esc(it.madde_no)} — ${esc(it.madde_basligi)}</h3></div>
        <div class="actions">${it.is_primary ? pill('Ana madde', 'red') : ''}${it.uyum_kodu && it.decision !== 'ONAYLANMADI' ? pill((UYUM[it.uyum_kodu] || [it.uyum_kodu])[0], (UYUM[it.uyum_kodu] || [, ''])[1]) : ''}${pill(it.decision === 'ONAYLANDI' ? 'Onaylandı' : it.decision === 'TASLAK_ACIK' ? 'Taslak (onaylanmadı)' : 'Orijinal korundu', it.decision === 'ONAYLANDI' ? 'green' : it.decision === 'TASLAK_ACIK' ? 'amber' : 'red')}</div></div>
        <div class="compare"><div><div class="mini-label">Mevcut metin</div><div class="diff-text" style="font-size:13px">${it.left_diff_html || ''}</div></div><div><div class="mini-label">Yeni metin</div><div class="diff-text" style="font-size:13px">${it.right_diff_html || ''}</div></div></div>
        </div>`).join('') || '<div class="empty">Henüz onaylanmış bir değişiklik yok.</div>'}`;
  } else if (ui.checkTab === 'docs') {
    body = (r.comparison_pdf_filename ? `<div class="banner" style="display:flex;justify-content:space-between;align-items:center;gap:12px"><span>Tüm değişen maddeler (onay bekleyenler dahil) yan yana karşılaştırma cetvelinde.</span>${dlLink('pdf', r.comparison_pdf_filename, '⬇ Karşılaştırma cetveli (PDF)')}</div>` : '') + docs.map((d) => `<div class="card" style="margin-bottom:14px"><div class="card-head"><div><h3>${esc(d.mevzuat_adi)}</h3><div class="card-sub">${d.modified_count} madde değişti</div></div>
      <div class="actions">${d.full_docx_filename ? dlLink('docx', d.full_docx_filename, '⬇ Word') : ''}${d.updated_pdf_filename ? dlLink('pdf', d.updated_pdf_filename, '⬇ PDF') : ''}</div></div>
      ${(d.maddeler || []).filter((m) => m.is_modified).map((m) => `<div style="border-top:1px solid #f0f1f3;padding:12px 0"><strong style="font-size:13px">${esc(m.madde_no)} — ${esc(m.madde_basligi)}</strong> ${m.is_new_transitional ? pill('Yeni geçici madde', 'blue') : ''}
        <div class="diff-text" style="font-size:13px;margin-top:6px">${m.rendered_html || nl2br(m.tam_metin)}</div></div>`).join('')}</div>`).join('') || '<div class="empty">Henüz onaylanmış değişiklik içeren belge yok.</div>';
  } else if (ui.checkTab === 'gm') {
    body = `<div class="card"><div class="card-head"><div><h3>Geçiş hükmü (geçici madde)</h3><div class="card-sub">Şu an kayıtlı öğrencilerin haklarını korumak için önerilen metin. Düzenleyip onaylayabilirsiniz.</div></div>${gm.is_approved ? pill('Onaylandı', 'green') : pill('Taslak', 'amber')}</div>
      <div class="field"><label for="gmNo">Madde numarası</label><input id="gmNo" value="${esc(gm.gecici_madde_no || '')}"></div>
      <div class="field"><label for="gmText">Madde metni</label><textarea id="gmText" rows="7">${esc(gm.proposed_text || '')}</textarea></div>
      <div class="field"><label for="gmRationale">Gerekçe</label><textarea id="gmRationale" rows="3">${esc(gm.rationale || '')}</textarea></div>
      <div style="display:flex;justify-content:flex-end"><button class="btn btn-success" data-act="approveGm" data-arg="${esc(gm.mevzuat_id || '')}">✓ ${gm.is_approved ? 'Güncelle' : 'Onayla ve pakete ekle'}</button></div></div>`;
  } else {
    const s = r.senate_summary || {};
    body = `<div style="display:flex;justify-content:flex-end;margin-bottom:10px">${S.docx_filename ? dlLink('docx', S.docx_filename, '⬇ Birleşik paket (Word)') : ''}</div>
      <div class="formal"><h2>${esc(s.baslik)}</h2><p style="text-align:right">${esc(s.tarih)}</p>
      <h4>Konu</h4><p>${esc(s.konu)}</p>
      <h4>Dayanak üst normlar</h4><ul>${(s.dayanak_ust_normlar || []).map((u) => `<li>${esc(u)}</li>`).join('')}</ul>
      <h4>Değişen belgeler</h4><ul>${(s.degisen_belgeler || []).map((d) => `<li>${esc(d.mevzuat_adi)} (${esc(d.norm_turu)}) — ${d.modified_count} madde</li>`).join('') || '<li>—</li>'}</ul>
      <h4>Genel gerekçe</h4><p>${esc(s.genel_gerekce)}</p>
      <h4>Madde kararları</h4><div class="table-wrap"><table class="table"><thead><tr><th>Mevzuat</th><th>Madde</th><th>Karar</th><th>Gerekçe</th></tr></thead><tbody>
      ${(s.madde_kararlari || []).map((m) => `<tr><td>${esc(m.mevzuat_adi)}</td><td>${esc(m.madde_no)} — ${esc(m.madde_basligi)}</td><td>${esc(m.decision)}</td><td>${esc(m.rationale)}</td></tr>`).join('')}</tbody></table></div></div>`;
  }
  const auditProblems = r.audit_problem_items || [];
  const consistencyWarn = r.internal_consistency_status && r.internal_consistency_status !== 'TUTARLI';
  const reviewCount = warnings.length + auditProblems.length + (consistencyWarn ? 1 : 0) + finalReviewIssues(r.final_review);
  const statusOk = reviewCount === 0;
  return `
  <div class="banner ${statusOk ? 'green' : 'amber'}"><h4>${statusOk ? '✓ Kontrol tamamlandı, açık konu yok' : `Kontrol tamamlandı, ${reviewCount} konu gözden geçirilmeli`}</h4>
    ${r.approved_changes_count} değişiklik onaylandı${r.open_draft_count ? `, ${r.open_draft_count} madde onaylanmamış taslak hâlinde` : ''}${r.rejected_changes_count ? `, ${r.rejected_changes_count} maddede mevcut metin korundu` : ''}. Bu kontrol otomatik bir ön incelemedir; hukuki inceleme yerine geçmez.
    ${auditProblems.length ? `<ul style="margin:6px 0 0 18px">${auditProblems.map((a) => `<li>${esc(a)}</li>`).join('')}</ul>` : ''}
    ${consistencyWarn ? `<ul style="margin:6px 0 0 18px">${(r.internal_consistency_notes || []).map((n) => `<li>${esc(n)}</li>`).join('')}</ul>` : ''}</div>
  <div class="tabs">${tabs.map(([k, label, count]) => `<button class="tab ${ui.checkTab === k ? 'active' : ''}" data-act="checkTab" data-arg="${k}">${esc(label)}${count !== '' && count !== 0 ? `<span class="count">${esc(count)}</span>` : ''}</button>`).join('')}</div>
  ${body}`;
}
