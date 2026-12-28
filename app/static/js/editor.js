/* editor.js — Proje ekranı: belge/madde seçimi, karşılaştırma, karar çubuğu, bağlı maddeler, bildirim bandı.
   Ortak durum ve yardımcılar core.js'tedir; yükleme sırası index.html'dedir. */
'use strict';

/* =====================================================================
   DEĞİŞİKLİK MASASI
   ===================================================================== */
function renderEditor(v) {
  const st = currentStage();
  let body = '';
  if (st === 1) body = editorDocPicker();
  else if (st === 2) body = editorArticlePicker();
  else if (st === 6) body = editorDoneHTML();
  else body = editorCompare();
  v.innerHTML = `
  <div class="page-head"><div><div class="eyebrow"><button class="text-link" data-act="go" data-arg="projects">← Projeler</button>${S.current_project_id ? ` · ${esc(S.current_project_id)}` : ''}</div>
    <h1 class="project-title">${esc(projectLabel())}${S.current_project_id ? `<button class="title-edit" data-act="renameProject" data-arg="${esc(S.current_project_id)}" title="Proje adını değiştir" aria-label="Proje adını değiştir">✎</button>` : ''}</h1></div>
    <div class="actions">${st > 1 ? '<button class="btn btn-ghost btn-sm" data-act="newWork">＋ Yeni proje</button>' : ''}</div></div>
  ${stepperHTML()}
  ${body}`;
  bindEditorDom();
}

/* ---- Adım 6: bitir ve indir (eski "Kontrol ve Çıktılar" sayfası) ---- */
function editorDoneHTML() {
  const r = S.full_check_report;
  const exportsList = S.modified_document_exports || [];
  const notes = S.review_notes || [];
  return `
  ${bannerHTML()}
  ${reviewPreviewHTML()}
  ${(S.review_queue || []).length && !S.review_edit ? `<div class="card review-edit-card"><div><div class="mini-label">Toplu düzenleme duraklatıldı</div>
    <strong>Sırada ${S.review_queue.length} madde var</strong><div class="card-sub">${S.review_queue.map((x) => esc(x.etiket || x.madde_id)).join(', ')}</div></div>
    <div class="actions"><button class="btn btn-ghost btn-sm" data-act="reviewBatchCancel">İptal et</button><button class="btn btn-primary btn-sm" data-act="reviewNext">Devam et</button></div></div>` : ''}
  <div class="card done-card ${S.full_check_stale ? 'stale' : ''}" id="doneCard"><div><h3>Tüm kararlar verildi</h3>
    <div class="card-sub">${!r ? 'Son kontrolü yapın; ardından belgeleri indirin.'
      : S.full_check_stale ? 'Son kontrolden sonra değişiklik yaptınız; aşağıdaki rapor güncel değil. Düzenlemeleri bitirince son kontrolü yenileyin.'
        : 'Belgeleri aşağıdan indirebilirsiniz.'}</div></div>
    <div class="actions">${!r ? '<button class="btn btn-primary" data-act="runCheck">✓ Son kontrolü yap</button>'
      : S.full_check_stale ? '<button class="btn btn-primary" data-act="runCheck">↻ Son kontrolü yenile</button>'
        : '<button class="btn btn-secondary btn-sm" data-act="runCheck">↻ Kontrolü yenile</button>'}</div></div>

  <div class="card" style="margin-top:16px"><div class="card-head"><h3>İndir</h3></div>
    ${S.docx_filename || S.comparison_pdf_filename ? `<div class="list-row"><div class="row-main"><strong>Değişiklik paketi</strong><small>Tüm kararlarınız ve mevcut / önerilen metin karşılaştırması</small></div>
      <div class="actions">${S.docx_filename ? dlLink('docx', S.docx_filename, '⬇ Word') : ''}${S.comparison_pdf_filename ? dlLink('pdf', S.comparison_pdf_filename, '⬇ Karşılaştırma cetveli') : ''}</div></div>` : ''}
    ${exportsList.map((e) => `<div class="list-row"><div class="row-main"><strong>${esc(e.mevzuat_adi)}</strong><small>Değişikliklerin işlendiği son hâli</small></div>
      <div class="actions">${e.full_docx_filename ? dlLink('docx', e.full_docx_filename, '⬇ Word') : ''}${e.updated_pdf_filename ? dlLink('pdf', e.updated_pdf_filename, '⬇ PDF') : ''}</div></div>`).join('')}
    ${S.docx_filename || exportsList.length ? '' : '<div class="empty">Onaylanmış değişiklik olmadığı için indirilecek belge yok.</div>'}
    ${notes.length ? `<div class="review-notes"><div class="mini-label">Pakete eklenen son kontrol notları (${notes.length}) · Word çıktısında "Son kontrol notları" bölümünde yer alır</div>
      ${notes.map((n, i) => `<div class="list-row"><div class="row-main"><strong>${esc(n.etiket || 'Son kontrol bulgusu')}</strong><small>${esc(n.aciklama)}</small></div>
        <div class="actions"><button class="btn btn-ghost btn-sm" data-act="noteRemove" data-arg="${i}">Paketten çıkar</button></div></div>`).join('')}</div>` : ''}</div>

  ${r ? `<div id="checkReport" style="margin-top:16px">${checkReportHTML(r)}</div>` : ''}`;
}

/* ---- Adım 1: Mevzuat seçimi ---- */
function docGroupsHTML() {
  // Sözcükler sırasız ve Türkçe harf ayrımı olmadan aranır ("lisans yonetmelik" de bulur)
  const words = trFold(ui.docSearch).split(/\s+/).filter(Boolean);
  const hit = (d) => { const name = trFold(d.mevzuat_adi); return words.every((w) => name.includes(w)); };
  const groups = LEVELS.map((level) => {
    const all = (CORPUS.documents || []).filter((d) => d.norm_seviyesi === level);
    const docs = all.filter(hit);
    if (!docs.length) return '';
    return `<div class="doc-group"><div class="doc-group-head">${lvl(level)}${all.every((d) => d.degistirilemez) ? '<span class="card-sub" style="margin:0">· yalnızca incelenebilir</span>' : ''}</div>
      <div class="doc-list">${docs.map(docRow).join('')}</div></div>`;
  }).join('');
  return groups || (words.length ? '<div class="empty">Aramanızla eşleşen belge yok.</div>' : '');
}
function editorDocPicker() {
  return `
  ${bannerHTML()}
  <div class="card composer-hero"><h3 style="margin-bottom:10px">Ne değiştirmek istiyorsunuz?</h3>
  ${composerHTML('Örn. Lisans yönetmeliği 35. maddeye, başvuruların elektronik ortamda alınacağını ekle.', ['Lisans yönetmeliğinde azami öğrenim süresini değiştir', 'Ek sınav başvurularının elektronik ortamda alınacağını ekle'])}</div>
  <div class="card" style="margin-top:16px"><div class="card-head"><div><h3>Ya da belgeyi seçin</h3><div class="card-sub">Belgeyi açıp değiştirmek istediğiniz maddeye tıklayın.</div></div>
    <label class="doc-search"><svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="M20 20l-4-4"/></svg>
      <input type="search" class="input" id="docSearch" placeholder="Belge ara..." aria-label="Belge ara" autocomplete="off" value="${esc(ui.docSearch)}"></label></div>
    <div id="docGroups">${docGroupsHTML()}</div></div>`;
}
function docRow(d) {
  const locked = !!d.degistirilemez;
  return `<button class="doc-row" data-act="selectDoc" data-arg="${esc(d.mevzuat_id)}" title="${esc(d.mevzuat_adi)}">
    <span class="doc-row-icon">${locked ? '🔒' : '▤'}</span><span class="doc-row-name">${esc(d.mevzuat_adi)}</span>
    <span class="doc-row-count">${d.article_count} madde</span></button>`;
}

/* ---- Adım 2: Madde seçimi ---- */
function editorArticlePicker() {
  const doc = S.selected_document_view || {};
  const pre = S.preselected_article;
  const locked = (doc.maddeler || []).length && isLockedId(doc.maddeler[0].madde_id);
  const preArt = pre ? ((doc.maddeler || []).find((m) => m.madde_id === pre.madde_id) || pre) : null;
  const focus = preArt ? `<div class="focus-card select" id="focus-main" data-act="preselect" data-arg="${esc(preArt.madde_id)}" title="Seçimi kaldırmak için tıklayın"><div class="focus-top"><span class="focus-chip">Seçili madde</span></div>
      ${preArt.bolum ? `<div class="pdf-bolum">${esc(preArt.bolum)}</div>` : ''}<div class="pdf-art-title">${esc(articleTitle(preArt))}</div>
      <div class="pdf-art-body">${esc(preArt.tam_metin)}</div></div>` : '';
  return `
  ${bannerHTML()}
  ${locked ? `<div class="banner amber"><h4>Bu belge değiştirilemez</h4>Kütüphanede değiştirilemez olarak işaretli. Maddeleri inceleyebilir, bunlara dayanan kurum düzenlemelerinde değişiklik yapabilirsiniz.</div>` : ''}
  <div class="picker">
    <div class="card"><div class="card-head" style="align-items:flex-start"><div><div class="mini-label">${esc(LEVEL[doc.norm_seviyesi] || '')}</div><h3>${esc(doc.mevzuat_adi)}</h3>
      <div class="card-sub">${doc.article_count || 0} madde</div></div></div>
      <button class="btn btn-ghost btn-sm" data-act="selectDoc" data-arg="" style="padding-left:0">← Başka belge seç</button>
      <div class="searchbar" style="margin-top:8px"><input class="input" id="articleSearch" placeholder="Madde no, başlık veya metinde ara..." value="${esc(ui.articleSearch)}"></div>
      <div class="article-list" id="articleList">${articleListHTML(doc.maddeler || [], S.preselected_madde_id)}</div></div>
    <div>
      ${viewerHTML('main', 'Belge önizleme', pre ? pill(`Seçili: ${pre.madde_no}`, 'blue') : pill('Değiştirmek istediğiniz maddeye tıklayın'),
        docPageHTML(doc.mevzuat_adi, doc.maddeler || [], pre ? pre.madde_id : null, focus, { clickable: true }))}
      ${locked ? '' : `<div style="margin-top:14px">${pre
        ? `<div class="mini-label">${esc(pre.madde_no)} maddesinde ne değişsin?</div>${composerHTML('Örn. Başvuruların elektronik ortamda alınacağını ve sonuçların ilan edileceğini ekle.', ['Başvuruların elektronik ortamda alınacağını ekle', 'Bu fıkrayı daha anlaşılır hale getir', 'Bu maddenin etkisi nedir?'])}`
        : `<div class="mini-label">Ya da madde numarasıyla doğrudan yazın</div>${composerHTML('Örn. 10. maddeye, başvuruların dönem başında ilan edileceğini ekle.', [])}`}</div>`}
    </div>
  </div>`;
}
function articleListHTML(maddeler, selectedId) {
  const q = trLower(ui.articleSearch);
  const rows = maddeler.filter((m) => !q || trLower(`${m.madde_no} ${m.madde_basligi} ${m.tam_metin}`).includes(q));
  if (!rows.length) return '<div class="empty">Aramanızla eşleşen madde yok.</div>';
  return rows.map((m) => `<button class="article-item ${m.madde_id === selectedId ? 'active' : ''}" data-act="preselect" data-arg="${esc(m.madde_id)}">
    <strong>${esc(m.madde_no)} — ${esc(m.madde_basligi || 'Başlıksız')}</strong></button>`).join('');
}

/* ---- Adım 3-6: Karşılaştırma, onay ve bağlı maddeler ---- */
function editorCompare() {
  const cv = S.comparison_view;
  if (!cv || !cv.document_bundle) return `${bannerHTML()}<div class="card empty"><h3>Açık madde yok</h3><button class="btn btn-primary" data-act="newWork">Yeni çalışma başlat</button></div>`;
  const b = cv.document_bundle;
  const ta = b.target_article || {};
  const cur = cv.current_version || {};
  const versions = S.versions || [];
  const idx = S.active_version_index || 0;
  const isCascade = S.primary_approved && S.active_madde_id !== S.primary_madde_id;
  const locked = isLockedId(S.active_madde_id);
  const decided = S.package_decisions?.[S.active_madde_id]?.decision;
  // Uyum taslağı yalnızca bağlı maddelerde hazırlanır. (Komut işlenirken active_madde_id ve
  // needs_llm_adaptation_for ikisi de null olabilir; null === null ana maddede yanlış mesaj gösteriyordu.)
  const qItem = isCascade ? activeQueueItem() : null;
  const review = S.review_edit;
  const isReviewArticle = !!review && review.madde_id === S.active_madde_id;
  const triagePending = isCascade && !decided && needsTriage(qItem) && !ui.triageFailed;
  const adapting = isCascade && !!S.active_madde_id && !decided
    && (triagePending || S.needs_llm_adaptation_for === S.active_madde_id || ui.adaptingIds.has(S.active_madde_id)) && versions.length <= 1;
  // Belgenin tamamı (önbellekte yoksa arka planda yüklenir; o sırada komşu maddeler gösterilir)
  const fullDoc = ui.docCache[b.mevzuat_id];
  if (!fullDoc) setTimeout(() => ensureDoc(b.mevzuat_id), 0);
  const articles = fullDoc ? fullDoc.maddeler : [...(b.previous_articles || []), ta, ...(b.next_articles || [])];
  const note = fullDoc ? '' : 'Belgenin tamamı yükleniyor...';
  const changed = {};
  Object.values(S.package_decisions || {}).forEach((d) => {
    if (d.decision === 'ONAYLANDI' && d.madde_id !== S.active_madde_id && d.proposed_text) changed[d.madde_id] = d.proposed_text;
  });
  const stats = cv.split_diff?.stats || {};
  const hasDraft = idx > 0 || versions.length > 1;
  const bolumHTML = ta.bolum ? `<div class="pdf-bolum">${esc(ta.bolum)}</div>` : '';
  const leftFocus = `<div class="focus-card left" id="focus-left"><div class="focus-top"><span class="focus-chip">Yürürlükteki hâli</span></div>
    ${bolumHTML}<div class="pdf-art-title">${esc(articleTitle(ta))}</div>
    <div class="pdf-art-body">${cv.split_diff?.left_html || esc(cv.original_version?.draft_text)}</div></div>`;
  let rightBody;
  if (adapting) rightBody = `<div class="empty" style="font-family:Inter,sans-serif"><span class="spinner"></span><p>${triagePending
    ? 'Bu maddede değişiklik gerekip gerekmediğine bakılıyor...'
    : isPeer(qItem) ? 'Ana maddeyle aynı değişikliği uygulayan taslak hazırlanıyor...' : 'Onaylanan üst maddeye göre uyum taslağı hazırlanıyor...'}</p></div>`;
  else if (ui.manual) rightBody = `<textarea id="manualText">${esc(ui.manualDraft ?? cur.draft_text)}</textarea>
    <div style="display:flex;gap:8px;margin-top:8px;font-family:Inter,sans-serif"><input id="manualNote" class="input" placeholder="Değişiklik notu (isteğe bağlı)">
    <button class="btn btn-outline btn-sm" data-act="toggleManual">Vazgeç</button><button class="btn btn-success btn-sm" data-act="saveManual">Denetle ve kaydet</button></div>`;
  else rightBody = `<div class="pdf-art-body" id="draftPane">${hasDraft ? (cv.split_diff?.right_html || esc(cur.draft_text)) : esc(cur.draft_text)}</div>`;
  const rightFocus = `<div class="focus-card right" id="focus-right"><div class="focus-top"><span class="focus-chip">${hasDraft ? 'Önerilen hâli' : 'Henüz değişiklik yok'}</span>
    ${locked || adapting || ui.manual ? '' : '<button class="focus-btn" data-act="toggleManual">✎ Metni elle düzenle</button>'}</div>
    ${bolumHTML}<div class="pdf-art-title">${esc(articleTitle(ta))}</div>${rightBody}</div>`;

  return `
  ${review ? reviewEditCardHTML(isReviewArticle) : ''}
  ${S.primary_approved ? dominoPanelHTML() : ''}
  ${bannerHTML()}
  <div class="ws-head" id="wsHead">
    <div><div class="mini-label">${esc(b.mevzuat_adi)}</div>
      <div class="ws-title">${esc(ta.madde_no)} — ${esc(ta.madde_basligi || '')}</div>
      <div class="actions" style="margin-top:6px">${isReviewArticle ? pill('Son kontrol düzeltmesi', 'blue') : isCascade ? pill(isPeer(qItem) ? 'Eş madde' : qItem && qItem.depth > 1 ? `Bağlı madde · ${qItem.depth}. seviye` : 'Bağlı madde', 'blue') : ''} ${locked ? pill('Üst norm · değiştirilemez', 'amber') : ''}
        ${decided ? (qItem ? pill(...queueStatus(qItem)) : pill(decided === 'ONAYLANDI' ? 'Onaylandı' : 'Orijinal korundu', decided === 'ONAYLANDI' ? 'green' : 'red')) : ''}</div>
      ${isReviewArticle ? `<div class="card-sub" style="margin-top:6px">Son kontrolde bulunan konu: ${esc(review.gerekce || '—')}</div>` : isCascade && qItem ? chainNoteHTML(qItem) : ''}</div>
    <div class="toolbar">
      ${idx > 0 && !decided ? '<button class="btn btn-outline btn-sm" data-act="undo" title="Son değişikliği geri al">↶ Önceki hâline dön</button>' : ''}
    </div>
  </div>

  ${qItem?.status === 'ONERI' ? `<div class="single-view" id="peerView">
    ${viewerHTML('main', 'Yürürlükteki metin', '', docPageHTML(b.mevzuat_adi, articles, S.active_madde_id, leftFocus.replace('id="focus-left"', 'id="focus-main"'), { note, changed }))}
  </div>` : `<div class="compare has-rail">
    ${viewerHTML('left', 'Yürürlükteki metin', pill(`−${stats.removed_words || 0}`, 'red'), docPageHTML(b.mevzuat_adi, articles, S.active_madde_id, leftFocus, { note }))}
    ${railHTML()}
    ${viewerHTML('right', 'Önerilen metin', pill(`+${stats.added_words || 0}`, 'green'), docPageHTML(b.mevzuat_adi, articles, S.active_madde_id, rightFocus, { note, changed }))}
  </div>`}
  ${!hasDraft && !locked && !adapting ? '<div class="card-sub" style="margin-top:10px">İpucu: Sağdaki metinden bir bölümü fareyle seçerseniz değişiklik yalnızca o bölüme uygulanır.</div>' : ''}

  ${locked || S.all_cascade_completed || qItem?.status === 'ONERI' || isReviewArticle ? '' : `<div style="margin-top:14px">${composerHTML(
    idx > 0 ? 'Taslakta başka ne değişsin?' : 'Bu maddede ne değişsin? Örn. "Başvuruların elektronik ortamda alınacağını ekle"',
    idx > 0 ? ['Daha sade yaz', 'Son değişikliği geri al'] : [])}</div>`}

  ${decisionBarHTML(isCascade, idx, locked, adapting)}

  ${impactLineHTML()}`;
}

function decisionBarHTML(isCascade, idx, locked, adapting) {
  if (S.review_edit && S.review_edit.madde_id === S.active_madde_id) return reviewDecisionBarHTML();
  if (locked || S.all_cascade_completed) return '';
  if (!isCascade && S.primary_approved) return '';
  // Kırmızı Duvar'a takılmış metin onaylanamaz (sunucu da reddeder)
  const curVer = S.comparison_view?.current_version || {};
  const redWall = curVer.conflict_level === 'BLOKLAYICI_KIRMIZI_DUVAR';
  const redText = redWall ? redWallTextHTML(curVer) : '';
  const canApprove = (isCascade ? !adapting : idx > 0) && !redWall;
  const decided = isCascade ? S.package_decisions?.[S.active_madde_id]?.decision : null;
  const qItem = isCascade ? activeQueueItem() : null;
  if (qItem && qItem.status === 'ONERI') {
    return `<div class="decision-bar"><div><strong>Bu madde de konuyla ilgili görünüyor</strong>
      <div class="card-sub">${esc(qItem.triage_gerekce || 'Ana maddedeki değişiklikle aynı kuralı içeriyor.')}<br>Bu maddeyi de değiştirmek ister misiniz? "Evet" derseniz ana maddeyle aynı değişikliği uygulayan taslak hazırlanır; onaylamadan önce inceleyebilirsiniz.</div></div>
      <div class="actions"><button class="btn btn-outline btn-sm" data-act="peerNo" data-arg="${esc(qItem.madde_id)}" ${ui.peerDeciding ? 'disabled' : ''}>Hayır, kalsın</button>
      <button class="btn btn-primary" data-act="peerYes" data-arg="${esc(qItem.madde_id)}" ${ui.peerDeciding ? 'disabled' : ''}>Evet, değiştir</button></div></div>`;
  }
  if (qItem && isPeer(qItem) && decided === 'ONAYLANMADI') {
    return `<div class="decision-bar"><div><strong>Bu eş madde değiştirilmedi</strong>
      <div class="card-sub">Yürürlükteki metin korundu.</div></div></div>`;
  }
  if (qItem && qItem.otomatik_karar && decided === 'ONAYLANMADI') {
    // Ön elemede "değişiklik gerekmiyor" denip orijinali otomatik korunan madde
    return `<div class="decision-bar"><div><strong>Bu maddede değişiklik gerekmedi</strong>
      <div class="card-sub">Ön değerlendirme: ${esc(qItem.triage_gerekce || 'üst maddedeki değişiklik bu maddeyi etkilemiyor.')} Orijinal metin korundu.</div></div>
      <div class="actions"><button class="btn btn-outline btn-sm" data-act="forceAdapt" data-arg="${esc(qItem.madde_id)}">Yine de uyum taslağı hazırla</button></div></div>`;
  }
  const sub = redWall
    ? `${redText} Maddeyi önceki hâlinde bırakabilir ya da bu sınıra uyan yeni bir talimat yazabilirsiniz.`
    : isCascade
    ? (decided ? `Kararınız: ${decided === 'ONAYLANDI' ? 'düzenleme onaylandı' : 'orijinal metin korundu'}. İsterseniz değiştirebilirsiniz.`
      : adapting ? 'Uyum önerisi hazırlanıyor. Bu maddede değişiklik gerekmiyorsa orijinal metni şimdi koruyabilirsiniz.'
        : 'Önerilen uyum metnini onaylayın ya da mevcut metni koruyun.'
          + (qItem && qItem.triage === 'GEREKLI' && qItem.triage_gerekce ? ` <br><span style="color:var(--muted)">Neden: ${esc(qItem.triage_gerekce)}</span>` : ''))
    : idx > 0 ? 'Onayladığınızda önce aynı değişikliği alması gerekebilecek eş maddelere, sonra bağlı maddelere bakılır.' : 'Onaylamak için önce bir değişiklik yapın.';
  return `<div class="decision-bar"><div><strong>${isCascade ? (isPeer(qItem) ? 'Bu eş madde için kararınız' : 'Bu bağlı madde için kararınız') : 'Taslak hazır mı?'}</strong>
    <div class="card-sub">${sub}</div></div>
    <div class="actions">${isCascade ? `<button class="btn btn-danger-outline btn-sm" data-act="decide" data-arg="ONAYLANMADI">${redWall ? 'Önceki hâli kalsın' : 'Orijinal metni koru'}</button>` : ''}
    ${redWall ? '<button class="btn btn-primary btn-sm" data-act="redWallChange">Talimatı değiştir</button>' : ''}
    <button class="btn btn-success" data-act="decide" data-arg="ONAYLANDI" ${canApprove ? '' : 'disabled'}>✓ Düzenlemeyi onayla</button></div></div>`;
}

// Kırmızı Duvar'a takılmış sürümde sınırı anlatan metin: hangi üst norm ve neden
function redWallTextHTML(ver) {
  const id = ver.ihlal_edilen_ust_norm_id;
  const doc = id ? docIdForMadde(id) : null;
  const label = id ? (doc ? `${doc.mevzuat_adi} m.${id.split('_m').pop()}` : id) : '';
  return `Bu metin üst norm denetiminde Kırmızı Duvar'a takıldı${label ? ` (${esc(label)})` : ''}; onaylanamaz.${ver.audit_gerekce ? ` <details class="more"><summary>Sınır ne?</summary><div>${esc(ver.audit_gerekce)}</div></details>` : ''}`;
}

function impactLineHTML() {
  const ia = S.impact_analysis || {};
  const n = ia.total_affected_count ?? (ia.direct_dependents || []).length;
  if (!Object.keys(ia).length || S.primary_approved) return '';
  const deps = [...(ia.direct_dependents || []), ...(ia.indirect_dependents || [])];
  const mapBtn = S.active_madde_id ? '<button class="btn btn-ghost btn-sm" data-act="openGraph">İlişki haritası</button>' : '';
  if (!n) {
    return `<div class="card" style="margin-top:14px;display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap">
      <div><strong>Bu maddeye bağlı başka madde görünmüyor</strong><div class="card-sub">Değişiklik yalnızca bu maddeyi etkiler.</div></div>${mapBtn}</div>`;
  }
  return `<details class="card impact-box" style="margin-top:14px">
    <summary><span><strong>Bu değişiklik ${n} maddeyi etkileyebilir</strong>
      <span class="card-sub" style="display:block">Onayladıktan sonra bu maddeler size tek tek gösterilecek. Listeyi görmek için tıklayın.</span></span></summary>
    <div style="margin-top:10px">${deps.map((d) => `<div class="list-row"><div class="row-main"><strong>${esc(d.mevzuat_adi)} — ${esc(d.madde_no)}</strong>
      <small>${esc(d.madde_basligi || '')}${d.degree === 2 ? ' · dolaylı' : ''}</small></div>${pill(REL[d.iliski_tipi] || 'Bağlı', '')}</div>`).join('')}
    <div style="display:flex;justify-content:flex-end;margin-top:8px">${mapBtn}</div></div></details>`;
}

function parentLabel(id) {
  const q = (S.cascade_queue || []).find((x) => x.madde_id === id);
  if (q) return shortDoc(`${q.mevzuat_adi} ${q.madde_no}`);
  const pa = S.primary_article_info || {};
  return id === S.primary_madde_id && pa.madde_no ? shortDoc(`${pa.mevzuat_adi || ''} ${pa.madde_no}`.trim()) : id;
}
// Proje ekranı başlığında, bağlı maddenin hangi maddeye bağlı olarak listeye girdiği
function chainNoteHTML(item) {
  if (item.iliski_tipi === 'SON_KONTROL') return `<div class="card-sub" style="margin-top:6px">Son kontrolde eklendi${item.triage_gerekce ? `: ${esc(item.triage_gerekce)}` : ''}</div>`;
  if (isPeer(item)) return `<div class="card-sub" style="margin-top:6px">Eş madde: ${esc(parentLabel(item.parent_madde_id))} ile aynı kuralı içeriyor${item.triage_gerekce ? ` — ${esc(item.triage_gerekce)}` : ''}</div>`;
  const chain = [];
  let cur = item;
  while (cur && chain.length < 6) {
    chain.unshift(parentLabel(cur.parent_madde_id));
    cur = (S.cascade_queue || []).find((x) => x.madde_id === cur.parent_madde_id);
  }
  return `<div class="card-sub" style="margin-top:6px">Değişiklik zinciri: ${chain.map(esc).join(' → ')} → <strong>bu madde</strong></div>`;
}

function peerSectionHTML() {
  const peers = (S.cascade_queue || []).filter(isPeer);
  const searching = S.peer_phase === 'ARANIYOR';
  if (!searching && !peers.length) return '';
  const head = `<div class="peer-head"><strong>Konuyla ilgili diğer maddeler (eş maddeler)</strong>
    <div class="card-sub">Bu maddeler ana maddeye atıf yapmıyor ama aynı kuralı içeriyor. Her biri için değiştirmek isteyip istemediğinizi seçin;
      "Evet" derseniz ana maddeyle aynı değişikliği uygulayan taslak hazırlanır ve onayınıza sunulur.</div></div>`;
  if (searching) return `<div id="peerSection">${head}<div class="peer-searching"><span class="spinner"></span>Aynı değişikliğin uygulanması gerekebilecek maddeler aranıyor...</div></div>`;
  return '<div id="peerSection">' + head + peers.map((item) => {
    const [label, cls] = queueStatus(item);
    const decidedItem = ['ONAYLANDI', 'ONAYLANMADI'].includes(item.status);
    const adapting = !decidedItem && item.status !== 'ONERI' && !item.has_draft && (item.is_adapting || ui.adaptingIds.has(item.madde_id));
    const failed = ui.adaptFailures.has(item.madde_id) && !item.has_draft;
    const ask = item.status === 'ONERI';
    return `<div class="peer-item ${item.madde_id === S.active_madde_id ? 'active' : ''}">
      <button class="queue-item peer" data-act="openArticle" data-arg="${esc(item.madde_id)}">
        <span class="queue-num">≡</span><span class="row-main"><strong>${esc(item.mevzuat_adi)} — ${esc(item.madde_no)}</strong>${item.triage_gerekce ? `<small>${esc(item.triage_gerekce)}</small>` : ''}</span>
        ${adapting ? '<span class="spinner" title="Taslak hazırlanıyor"></span>' : failed ? `<span class="pill red" data-act="retryAdapt" data-arg="${esc(item.madde_id)}">Hazırlanamadı · tekrar dene</span>` : ''}
        ${pill(label, cls)}</button>
      ${ask ? `<div class="peer-actions"><span>Bu maddeyi de değiştirmek ister misiniz?</span>
        <button class="btn btn-outline btn-sm" data-act="peerNo" data-arg="${esc(item.madde_id)}" ${ui.peerDeciding ? 'disabled' : ''}>Hayır, kalsın</button>
        <button class="btn btn-primary btn-sm" data-act="peerYes" data-arg="${esc(item.madde_id)}" ${ui.peerDeciding ? 'disabled' : ''}>Evet, değiştir</button></div>` : ''}
    </div>`;
  }).join('');
}

function dominoPanelHTML() {
  const all = S.cascade_queue || [];
  const q = all.filter((i) => !isPeer(i));
  const peerOpen = ['ARANIYOR', 'SORULUYOR'].includes(S.peer_phase);
  const done = all.filter((i) => ['ONAYLANDI', 'ONAYLANMADI'].includes(i.status)).length;
  const pct = all.length ? Math.round((done / all.length) * 100) : (peerOpen ? 0 : 100);
  // Tüm kararlar verilince 6. adıma (Bitir ve indir) geçilir; bu panel yalnızca 5. adımda görünür
  return `<div class="card" id="dominoPanel" style="margin-bottom:14px"><div class="card-head" style="margin-bottom:4px"><div><h3>${peerOpen ? 'Ana madde onaylandı' : 'Bağlı maddeler'}</h3>
    <div class="card-sub">${peerOpen
      ? 'Önce aynı değişikliği alması gerekebilecek eş maddelere bakılır. Eş maddelere karar verdikten sonra, onayladığınız bütün maddelerin bağlı maddeleri listelenir.'
      : 'Önce hangi maddelerin değişmesi gerektiğine bakılır; gerekenler için uyum önerisi hazırlanır. Değiştirerek onayladığınız maddenin kendi bağlı maddeleri de listeye eklenir.'}</div></div>
    <strong style="font-size:13px">${done}/${all.length}</strong></div>
    <div class="progress"><div style="width:${pct}%"></div></div>
    ${peerSectionHTML()}
    ${!peerOpen && all.some(isPeer) && q.length ? '<div class="peer-head" style="margin-top:12px"><strong>Bağlı maddeler</strong></div>' : ''}
    ${!peerOpen && !q.length ? '<div class="card-sub" style="margin-top:8px">Onaylanan maddelere atıf yapan, değiştirilebilir bir madde yok.</div>' : ''}
    ${q.map((item, i) => {
      const [label, cls] = queueStatus(item);
      const decidedItem = ['ONAYLANDI', 'ONAYLANMADI'].includes(item.status);
      const triaging = needsTriage(item) && (S.cascade_triaging || ui.triaging);
      const adapting = !decidedItem && (triaging || item.is_adapting || ui.adaptingIds.has(item.madde_id));
      const failed = ui.adaptFailures.has(item.madde_id) && !item.has_draft;
      const depth = Math.max(1, item.depth || 1);
      const sub = item.iliski_tipi === 'SON_KONTROL' ? 'Son kontrolde eklendi'
        : depth > 1 ? `${depth}. seviye · ${esc(parentLabel(item.parent_madde_id))} maddesine bağlı`
        : item.parent_madde_id && item.parent_madde_id !== S.primary_madde_id ? `${esc(parentLabel(item.parent_madde_id))} maddesine bağlı (eş madde)`
        : item.otomatik_karar && item.triage_gerekce ? esc(item.triage_gerekce) : '';
      return `<button class="queue-item ${item.madde_id === S.active_madde_id ? 'active' : ''} ${depth > 1 ? 'nested' : ''}" style="--depth:${depth - 1}" data-act="openArticle" data-arg="${esc(item.madde_id)}">
        <span class="queue-num">${i + 1}</span><span class="row-main"><strong>${esc(item.mevzuat_adi)} — ${esc(item.madde_no)}</strong>${sub ? `<small>${sub}</small>` : ''}</span>
        ${adapting ? `<span class="spinner" title="${triaging ? 'Değişiklik gerekip gerekmediğine bakılıyor' : 'Öneri hazırlanıyor'}"></span>` : failed ? `<span class="pill red" data-act="retryAdapt" data-arg="${esc(item.madde_id)}">Hazırlanamadı · tekrar dene</span>` : ''}
        ${pill(label, cls)}</button>`;
    }).join('')}</div>`;
}

/* ---- Bildirim bandı (son işlemin sonucu) ---- */
function bannerHTML() {
  const t = S.last_turn;
  if (!t || !t.status_message) return '';
  const key = `${t.turn_action}|${t.status_message}`;
  if (ui.dismissedBanner === key) return '';
  const close = `<button class="close" style="float:right;width:24px;height:24px;font-size:14px" data-act="dismissBanner" data-arg="${esc(key)}">×</button>`;
  if (t.turn_action === 'RED_WALL_BLOCKED') {
    const c = t.conflict_report || {};
    const a = t.advisor_response || {};
    const l = t.limit;
    const tried = ['YINE_ENGELLENDI', 'DUZELTILEMEDI'].includes(t.self_correction?.sonuc);
    return `<div id="turnBanner" class="banner red">${close}<h4>⛔ Bu değişiklik yapılamaz: üst norma aykırı</h4>
      <div>Metin değiştirilmeden korundu.${tried ? ' Taslak bir kez otomatik düzeltilmeye çalışıldı, üst norma uygun hâle gelmedi.' : ''}</div>
      ${l ? `<div class="redwall-limit"><strong>Sınır: ${esc(l.ust_norm)}${l.ust_norm_basligi ? ` (${esc(l.ust_norm_basligi)})` : ''}</strong>${c.gerekce ? `<div>${esc(c.gerekce)}</div>` : ''}
        ${l.ust_norm_metni ? `<details class="more"><summary>Üst normun metni</summary><div>${nl2br(l.ust_norm_metni)}</div></details>` : ''}</div>
      <div class="actions redwall-exits"><button class="btn btn-outline btn-sm" data-act="redWallKeep">Önceki hâli kalsın</button>
        <button class="btn btn-primary btn-sm" data-act="redWallChange">Talimatı değiştir</button></div>`
      : c.gerekce ? `<details class="more"><summary>Neden?</summary><div>${esc(c.gerekce)}</div></details>` : ''}
      ${(a.onerilen_alternatifler || []).map((alt, i) => `<div class="alt-card"><div><div class="mini-label" style="margin-bottom:3px">Öneri ${i + 1}</div>${esc(alt)}</div>
        <button class="btn btn-outline btn-sm" data-act="useAlt" data-arg="${i}">Bunu kullan</button></div>`).join('')}
      ${a.hukuki_tavsiye ? `<details class="more"><summary>Hukuki tavsiye</summary><div>${esc(a.hukuki_tavsiye)}</div></details>` : ''}</div>`;
  }
  if (t.turn_action === 'TARGET_NEEDED') {
    // Komutun hangi maddeye ait olduğu belirlenemedi; hiçbir madde değiştirilmedi
    const cands = t.target_candidates || [];
    return `<div id="turnBanner" class="banner amber">${close}<h4>Hangi maddeyi kastettiniz?</h4>
      <div>Komutunuzun hangi maddeye uygulanacağı belirlenemedi, bu yüzden hiçbir madde değiştirilmedi. Belgeyi ve madde numarasını yazın (örn. "Lisans Yönetmeliği madde 35") ya da aşağıdan maddeyi açıp komutu tekrar gönderin.</div>
      ${cands.map((c) => `<div class="alt-card"><div><strong>${esc(c.mevzuat_adi)} — ${esc(c.madde_no)}</strong> ${esc(c.madde_basligi || '')}${c.degistirilemez ? ' ' + pill('Üst norm · değiştirilemez', 'amber') : ''}</div>
        ${c.degistirilemez ? '' : `<button class="btn btn-outline btn-sm" data-act="openArticleAnywhere" data-arg="${esc(c.madde_id)}">Bu maddeyi aç</button>`}</div>`).join('')}</div>`;
  }
  if (t.turn_action === 'DRAFT_UPDATED') {
    const c = t.conflict_report || {};
    const warn = c.conflict_level === 'UYARI_DUZENLEME_GEREKLI';
    const reason = t.draft_output?.degisiklik_gerekcesi;
    const fixed = t.self_correction?.sonuc === 'DUZELTILDI' ? t.self_correction : null;
    return `<div id="turnBanner" class="banner ${warn ? 'amber' : 'green'}">${close}<h4>${warn ? '⚠ Taslak güncellendi, dikkat edilmesi gereken bir nokta var' : '✓ Taslak güncellendi ve üst normlara uygun bulundu'}</h4>
      ${fixed ? `<div>İlk taslak ${esc(fixed.ust_norm)} ile çeliştiği için bir kez otomatik düzeltildi ve yeniden denetlendi; metnin isteğinizi karşıladığını kontrol edin.</div>` : ''}
      ${warn && c.gerekce ? `<div>${esc(c.gerekce)}</div>` : ''}
      ${reason ? `<details class="more"><summary>Değişikliğin gerekçesi</summary><div>${esc(reason)}</div></details>` : ''}</div>`;
  }
  // Son kontrolün sonucu zaten rapordaki durum bandında; teknik sayılı mesaj tekrar gösterilmez
  if (t.turn_action === 'FULL_LEGISLATION_CHECK_COMPLETED') return '';
  // Sürüm numaralı teknik mesajlar sade dille gösterilir
  const plain = { UNDO_RESTORED: 'Önceki hâline dönüldü.', REDO_RESTORED: 'Son değişiklik yeniden uygulandı.' }[t.turn_action];
  const green = /APPROVED|ONAYLANDI|ALL_COMPLETED|CASCADE_COMPLETED|LOADED|RESUMED/.test(t.turn_action || '');
  return `<div id="turnBanner" class="banner ${green ? 'green' : 'blue'}">${close}${esc(plain || t.status_message)}</div>`;
}

/* ---- Komut alanı ---- */
function composerHTML(placeholder, examples) {
  return `<div class="composer">
    ${ui.quote ? `<div class="quote-chip" style="margin-bottom:6px">Seçili bölüm: <span>“${esc(ui.quote)}”</span><button data-act="clearQuote" title="Seçimi kaldır">×</button></div>` : ''}
    <div class="composer-row"><textarea id="cmdInput" placeholder="${esc(placeholder)}">${esc(ui.cmd)}</textarea>
    <button class="btn btn-primary btn-sm composer-send" data-act="sendCmd">Gönder ↑</button></div>
    ${examples.length ? `<div class="chips composer-chips">${examples.map((ex) => `<button class="chip" data-act="fillCmd" data-arg="${esc(ex)}">${esc(ex)}</button>`).join('')}</div>` : ''}</div>`;
}

function bindEditorDom() {
  const pane = $('#draftPane');
  if (pane) {
    pane.addEventListener('mouseup', () => {
      const sel = (window.getSelection()?.toString() || '').trim();
      if (sel.length >= 3 && sel.length <= 1500 && sel !== ui.quote) { ui.quote = sel; render(); const c = $('#cmdInput'); if (c) c.focus(); }
    });
  }
}
