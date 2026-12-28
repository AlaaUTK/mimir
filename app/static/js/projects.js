/* projects.js — Aşama hesabı, proje etiketleri ve Projeler sayfası.
   Ortak durum ve yardımcılar core.js'tedir; yükleme sırası index.html'dedir. */
'use strict';

/* ---------------------------- Aşama hesabı ---------------------------- */
function currentStage() {
  if (!S) return 1;
  if (S.all_cascade_completed) return 6;
  if (S.primary_approved) return 5;
  if (S.has_active_article) return (S.active_version_index || 0) > 0 ? 4 : 3;
  if (S.selected_mevzuat_id) return 2;
  return 1;
}
function stepperHTML() {
  const st = currentStage();
  return `<div class="stepper">${STEPS.map((name, i) => {
    const n = i + 1;
    const cls = n < st ? 'done' : n === st ? 'current' : '';
    return `<div class="step ${cls}"><b>${n < st ? '✓' : n}</b>${esc(name)}</div>`;
  }).join('')}</div>`;
}
function approvedCount() { return Object.values(S?.package_decisions || {}).filter((d) => d.decision === 'ONAYLANDI').length; }
function activeLabel() {
  const cv = S?.comparison_view;
  if (cv && cv.document_bundle) {
    const ta = cv.document_bundle.target_article || {};
    return `${cv.document_bundle.mevzuat_adi} — ${ta.madde_no || ''}`;
  }
  const p = S?.primary_article_info;
  return p ? `${p.mevzuat_adi} — ${p.madde_no}` : '';
}

function currentProject() {
  return (S?.projects || []).find((x) => x.project_id === S?.current_project_id) || null;
}
// Baştaki uzun kurum adı, seçili kütüphanenin kısa adıyla yazılır
function shortDoc(name) {
  const n = String(name || ''), k = S?.kutuphane;
  return k?.ad && k.kisa_ad && trLower(n).startsWith(`${trLower(k.ad)} `) ? `${k.kisa_ad} ${n.slice(k.ad.length).trim()}` : n;
}
function projectLabel() {
  // Açık projenin adı (kullanıcının verdiği ya da otomatik ad) öncelikli
  const cur = currentProject();
  if (cur && cur.name && !(cur.auto_name && /^Proje P-/.test(cur.name))) return cur.name;
  return shortDoc(rawProjectLabel());
}
function rawProjectLabel() {
  const p = S?.primary_article_info;
  if (p) return `${p.mevzuat_adi} — ${p.madde_no}`;
  if (S?.has_active_article) return activeLabel();
  const pre = S?.preselected_article;
  if (pre && S?.selected_document_view?.mevzuat_adi) return `${S.selected_document_view.mevzuat_adi} — ${pre.madde_no}`;
  const fallback = S?.current_project_id ? `Proje ${S.current_project_id}` : 'Yeni proje';
  if (S?.selected_mevzuat_id) return S.selected_document_view?.mevzuat_adi || fallback;
  return fallback;
}

/* =====================================================================
   PROJELER
   Her değişiklik kimlikli bir projedir (P-0001 …) ve otomatik kaydedilir.
   Kutucukta: kimlik, ad, ilk değişiklik komutu, ilerleme özeti, durum ve son güncelleme.
   ===================================================================== */
/* Kutucuktaki kısa durum yazısı + alt şeridin rengi (done: yeşil, cascade: mavi, edit: turuncu) */
function projectStatus(pr) {
  const st = Number(pr.stage || 0);
  const o = pr.overview || {};
  if (st >= 6) return ['Tamamlandı', 'done'];
  if (st === 5) return [o.linked_total ? `Bağlı maddeler ${o.linked_total - (o.linked_pending || 0)}/${o.linked_total}` : 'Bağlı maddeler', 'cascade'];
  if (st === 4) return ['Düzenleniyor', 'edit'];
  if (o.has_article) return ['Madde seçildi', ''];
  if (o.has_document) return ['Belge seçildi', ''];
  return ['Yeni proje', ''];
}
function projectProgress(pr) {
  const o = pr.overview || {};
  const st = Number(pr.stage || 0);
  if (!o.has_document) return 'Henüz belge seçilmedi';
  if (!o.has_article) return 'Belge seçildi · madde seçilmedi';
  if (st >= 5) {
    const total = o.linked_total || 0;
    if (!total) return 'Ana madde onaylandı · bağlı madde yok';
    if (st >= 6) {
      const parts = [];
      if (o.linked_approved) parts.push(`${o.linked_approved} bağlı madde güncellendi`);
      if (o.linked_rejected) parts.push(`${o.linked_rejected} aynen kaldı`);
      return `Ana madde onaylandı · ${parts.join(', ')}`;
    }
    return `Ana madde onaylandı · bağlı maddeler ${total - (o.linked_pending || 0)}/${total}`;
  }
  if (!o.edit_count) return 'Madde seçildi · henüz değişiklik yok';
  const imp = o.impact_count ? `${o.impact_count} maddeyi etkileyebilir` : 'bağlı madde yok';
  return `${o.edit_count} düzenleme · ${imp}`;
}
function renderProjects(v) {
  const projects = S.projects || [];
  const card = (pr) => {
    const [label, cls] = projectStatus(pr);
    const o = pr.overview || {};
    const change = o.first_change;
    // Ayrıntılar kutucukta değil, fareyle üzerine gelince açılan kutuda
    const rows = [];
    if (change) rows.push(`<div class="ph-row"><span>İlk istek</span><p>“${esc(change)}”</p></div>`);
    if (o.edit_count > 1) rows.push(`<div class="ph-row"><span>Düzenleme</span><p>${o.edit_count} istek uygulandı</p></div>`);
    const progress = projectProgress(pr);
    rows.push(`<div class="ph-row"><span>Durum</span><p>${esc(progress)}</p></div>`);
    if (o.impact_count && !progress.includes('etkileyebilir')) rows.push(`<div class="ph-row"><span>Etki</span><p>${o.impact_count} maddeyi etkileyebilir</p></div>`);
    rows.push(`<div class="ph-row"><span>Kaynak</span><p>${esc(pr.origin || 'Yeni proje')}</p></div>`);
    rows.push(`<div class="ph-dates">Açıldı: ${esc(pr.created_at || '-')} · Son: ${esc(pr.updated_at || '-')}</div>`);
    return `<div class="project-card ${pr.is_current ? 'current' : ''} ${cls ? `stage-${cls}` : ''}">
      <button class="project-open" data-act="openProject" data-arg="${esc(pr.project_id)}" aria-label="${esc(pr.name)} projesini aç">
        <span class="project-id">${esc(pr.project_id)}${pr.is_current ? '<span class="project-here">açık</span>' : ''}</span>
        <strong class="project-name">${esc(pr.name)}</strong>
        <span class="project-meta"><span class="project-state">${esc(label)}</span><small>${pr.kutuphane?.kisa_ad && pr.kutuphane.id !== S?.kutuphane?.id ? `${esc(pr.kutuphane.kisa_ad)} · ` : ''}${esc(pr.updated_at || '')}</small></span>
      </button>
      <div class="project-hover" role="tooltip">${rows.join('')}</div>
      <div class="project-tools">
        <button data-act="renameProject" data-arg="${esc(pr.project_id)}" title="Adını değiştir" aria-label="Adını değiştir">✎</button>
        <button class="del" data-act="deleteProject" data-arg="${esc(pr.project_id)}" title="Projeyi sil" aria-label="Projeyi sil">×</button>
      </div></div>`;
  };
  v.innerHTML = `
  <div class="page-head"><div><h1>Projelerim</h1><p>Her değişiklik bir projedir ve otomatik kaydedilir. İstediğiniz zaman kaldığınız yerden devam edebilirsiniz.</p></div></div>
  <div class="project-grid">
    <button class="project-card project-new" data-act="newWork"><span class="project-plus">＋</span><strong>Yeni proje</strong></button>
    ${projects.map(card).join('')}
  </div>`;
}
