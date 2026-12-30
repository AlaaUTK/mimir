/* admin.js — Yönetici paneli ve Model Ayarları.
   Ortak durum ve yardımcılar core.js'tedir; yükleme sırası index.html'dedir. */
'use strict';

/* =====================================================================
   YÖNETİCİ PANELİ (yalnızca yönetici rolü)
   Külliyat, kullanıcılar, projelerin aşama dağılımı, oturumlar ve teknik bilgiler.
   ===================================================================== */
const STAGE_COLOR = { tamamlandi: 'var(--st-done)', bagli: 'var(--st-cascade)', duzenleme: 'var(--st-edit)', baslandi: 'var(--st-start)' };
const EVENT_LABEL = { GIRIS: 'Giriş', GIRIS_BASARISIZ: 'Başarısız giriş', GIRIS_ENGELLENDI: 'Giriş engellendi', CIKIS: 'Çıkış', KAYIT: 'Kayıt', KAYIT_BASARISIZ: 'Kayıt başarısız', KAYIT_REDDEDILDI: 'Kayıt reddedildi', SIFRE_DEGISTI: 'Şifre değişti', OTURUM_KAPATILDI: 'Oturum kapatıldı', HESAP_PASIF: 'Hesap pasif', HESAP_AKTIF: 'Hesap aktif', DEMO_HESAP: 'Demo hesap', ROL_DEGISTI: 'Yetki değişti', PERSONEL_REDDEDILDI: 'Personel başvurusu reddedildi' };
const ROLLER = { ogrenci: 'Öğrenci', kullanici: 'Personel', yonetici: 'Yönetici' };

async function loadAdmin() {
  ui.adminLoading = true;
  try { ui.admin = await api('/api/admin/overview'); ui.adminError = ''; } catch (err) { ui.adminError = err.message; }
  ui.adminLoading = false;
  if (ui.page === 'admin') render();
}

// Yetki değişikliği: onaylanmazsa seçim eski hâline döner
async function adminRolDegistir(el) {
  const u = ui.admin.users.find((x) => x.id === Number(el.dataset.rol));
  const yeni = el.value;
  if (!(await confirmBox('Yetki değişsin mi?', `${u.full_name} artık “${ROLLER[yeni]}” olacak.`, 'Değiştir'))) { render(); return; }
  await adminHesapIste(`/api/admin/kullanici/${u.id}/rol`, { rol: yeni }, `${u.full_name}: ${ROLLER[yeni]}`);
}
async function adminHesapIste(yol, govde, mesaj) {
  try { ui.admin = await api(yol, govde); toast(mesaj, 'success'); } catch (e) { toast(e.message, 'error'); }
  if (ui.page === 'admin') render();
}

function donutSVG(parts, total) {
  const R = 62, r = 40, C = 80;
  if (!total) return `<svg class="donut" viewBox="0 0 160 160"><circle cx="${C}" cy="${C}" r="${(R + r) / 2}" fill="none" stroke="#eef0f2" stroke-width="${R - r}"/><text x="${C}" y="${C + 5}" text-anchor="middle" font-size="13" fill="#7b828c">Proje yok</text></svg>`;
  let a0 = -Math.PI / 2;
  const gap = parts.filter((p) => p.count).length > 1 ? 0.025 : 0;
  const pt = (rad, a) => `${(C + rad * Math.cos(a)).toFixed(2)} ${(C + rad * Math.sin(a)).toFixed(2)}`;
  const paths = parts.filter((p) => p.count).map((p) => {
    const sweep = (p.count / total) * Math.PI * 2;
    if (sweep >= Math.PI * 2 - 1e-6) {
      return `<circle cx="${C}" cy="${C}" r="${(R + r) / 2}" fill="none" stroke="${STAGE_COLOR[p.key]}" stroke-width="${R - r}"><title>${esc(p.label)}: ${p.count}</title></circle>`;
    }
    const s = a0 + gap / 2, e = a0 + sweep - gap / 2;
    a0 += sweep;
    const large = e - s > Math.PI ? 1 : 0;
    return `<path d="M ${pt(R, s)} A ${R} ${R} 0 ${large} 1 ${pt(R, e)} L ${pt(r, e)} A ${r} ${r} 0 ${large} 0 ${pt(r, s)} Z" fill="${STAGE_COLOR[p.key]}"><title>${esc(p.label)}: ${p.count} proje (%${Math.round((p.count / total) * 100)})</title></path>`;
  }).join('');
  return `<svg class="donut" viewBox="0 0 160 160" role="img" aria-label="Projelerin aşamalara göre dağılımı">${paths}
    <text x="${C}" y="${C + 2}" text-anchor="middle" font-size="26" font-weight="750" fill="#1f252d">${total}</text>
    <text x="${C}" y="${C + 20}" text-anchor="middle" font-size="11" fill="#7b828c">proje</text></svg>`;
}

/* ---- Model Ayarları (yalnızca yönetici): model, düşünme, eş madde, domino, sohbet, bağlantı ayarları ---- */
async function loadLlmSettings() {
  ui.llmLoading = true;
  try { ui.llmSettings = await api('/api/admin/model_settings'); ui.llmError = ''; } catch (err) { ui.llmError = err.message; }
  ui.llmLoading = false;
  if (ui.page === 'llm') render();
}
function llmSettingItem(key) {
  for (const g of ui.llmSettings?.groups || []) { const it = g.settings.find((x) => x.key === key); if (it) return it; }
  return null;
}
async function saveLlmSetting(key, value) {
  if (ui.llmSaving) return;
  const it = llmSettingItem(key);
  ui.llmSaving = true;
  try {
    ui.llmSettings = await api('/api/admin/model_settings', { key, value });

    toast(value === null ? `${it?.label || key}: varsayılana döndü` : `${it?.label || key}: kaydedildi`);
  } catch (err) { toast(err.message, 'error'); }
  ui.llmSaving = false;
  if (ui.page === 'llm') render();
}
async function resetLlmSettings() {
  if (!(await confirmBox('Bütün ayarlar varsayılana dönsün mü?', 'Panelden yapılan bütün değişiklikler silinir; .env dosyasındaki ve koddaki varsayılan değerler geçerli olur.', 'Varsayılana döndür'))) return;
  try { ui.llmSettings = await api('/api/admin/model_settings/reset', {}); toast('Bütün ayarlar varsayılana döndü'); } catch (err) { toast(err.message, 'error'); }
  if (ui.page === 'llm') render();
}
function llmFmt(it, v) { return `${v}${it.unit ? ' ' + it.unit : ''}`; }
function llmControlHTML(it) {
  const dis = ui.llmSaving ? 'disabled' : '';
  if (it.type === 'bool') {
    return `<button class="switch ${it.value ? 'on' : ''}" role="switch" aria-checked="${it.value}" aria-label="${esc(it.label)}" data-act="llmToggle" data-arg="${esc(it.key)}" ${dis}><i></i></button>`;
  }
  if (it.type === 'select') {
    return `<select class="input llm-select" data-llm-key="${esc(it.key)}" ${dis}>${it.options.map((o) => `<option value="${esc(o.value)}" ${o.value === it.value ? 'selected' : ''}>${esc(o.label)}</option>`).join('')}</select>`;
  }
  return `<div class="llm-range"><input type="range" min="${it.min}" max="${it.max}" step="${it.step || 1}" value="${it.value}" data-llm-key="${esc(it.key)}" aria-label="${esc(it.label)}" ${dis}>
    <b id="llmVal-${esc(it.key)}">${esc(llmFmt(it, it.value))}</b></div>
    <div class="llm-range-ends"><span>${esc(llmFmt(it, it.min))}</span><span>${esc(llmFmt(it, it.max))}</span></div>`;
}
function renderLlmSettings(v) {
  if (!isAdmin()) { navigate('chat'); return; }
  const d = ui.llmSettings;
  if (!d) {
    if (!ui.llmLoading) loadLlmSettings();
    v.innerHTML = ui.llmError
      ? `<div class="card empty"><h3>Ayarlar yüklenemedi</h3><p>${esc(ui.llmError)}</p><button class="btn btn-primary" data-act="llmReload">Tekrar dene</button></div>`
      : '<div class="empty"><span class="spinner"></span><p>Ayarlar yükleniyor...</p></div>';
    return;
  }
  const defLabel = (it) => it.type === 'bool' ? (it.default_value ? 'açık' : 'kapalı')
    : it.type === 'select' ? (it.options.find((o) => o.value === it.default_value)?.value || it.default_value) : llmFmt(it, it.default_value);
  v.innerHTML = `
  <div class="page-head"><div><h1>Model Ayarları</h1><p>Dil modelinin ve yapay zekâ adımlarının nasıl çalışacağını buradan ayarlayın. Değişiklikler kaydedildiği anda,
    bir sonraki istekten itibaren bütün kullanıcılar için geçerli olur; sunucuyu yeniden başlatmak gerekmez. Yalnızca yönetici hesapları görebilir.</p></div>
    <button class="btn btn-secondary" data-act="llmResetAll">Tümünü varsayılana döndür</button></div>
  ${d.groups.map((g) => `<div class="admin-card llm-group"><h3>${esc(g.title)}</h3>
    ${g.settings.map((it) => `<div class="llm-row">
      <div class="llm-text"><b>${esc(it.label)}</b><p>${esc(it.desc)}</p>
        <small>Varsayılan: ${esc(defLabel(it))}${it.changed ? ` · <a class="text-link" data-act="llmDefault" data-arg="${esc(it.key)}">varsayılana dön</a>` : ''}</small></div>
      <div class="llm-control">${llmControlHTML(it)}</div></div>`).join('')}</div>`).join('')}`;
}

function renderAdmin(v) {
  if (!isAdmin()) { navigate('chat'); return; }
  const d = ui.admin;
  if (!d) {
    if (!ui.adminLoading) loadAdmin();
    v.innerHTML = ui.adminError
      ? `<div class="card empty"><h3>Panel yüklenemedi</h3><p>${esc(ui.adminError)}</p><button class="btn btn-primary" data-act="adminRefresh">Tekrar dene</button></div>`
      : '<div class="empty"><span class="spinner"></span><p>Sistem bilgileri toplanıyor...</p></div>';
    return;
  }
  const c = d.corpus, p = d.projects, sys = d.system;
  const byKey = Object.fromEntries(p.by_stage.map((x) => [x.key, x.count]));
  const stat = (label, value, sub) => `<div class="admin-stat"><span>${esc(label)}</span><b>${esc(value)}</b><small>${esc(sub)}</small></div>`;
  const LVL_SHORT = { 1: 'anayasa', 2: 'kanun', 3: 'üst kurum düzenlemesi', 4: 'yönetmelik', 5: 'yönerge / esas', 6: 'politika / rehber' };
  const levels = Object.entries(c.by_level).sort().map(([k, n]) => `${n} ${LVL_SHORT[k] || k}`).join(' · ');
  const stageBar = (u) => {
    const tot = u.project_count;
    if (!tot) return '<span style="color:var(--muted)">—</span>';
    return `<div class="stage-bar" title="${p.by_stage.map((s) => `${s.label}: ${u.projects_by_stage[s.key]}`).join(' · ')}">${p.by_stage.filter((s) => u.projects_by_stage[s.key]).map((s) => `<i style="flex:${u.projects_by_stage[s.key]};background:${STAGE_COLOR[s.key]}"></i>`).join('')}</div>`;
  };
  const users = d.users.map((u) => `<tr>
      <td>${u.online ? '<span class="online-dot" title="Açık oturumu var"></span>' : ''}<strong>${esc(u.full_name)}</strong><br><small style="color:var(--muted)">${esc(u.email)}</small></td>
      <td>${u.id === ME.id ? pill(ROLLER[u.role], 'red') : `<select class="input rol-secim" data-rol="${u.id}" aria-label="${esc(u.full_name)} yetkisi">${Object.entries(ROLLER).map(([k, ad]) => `<option value="${k}" ${k === u.role ? 'selected' : ''}>${ad}</option>`).join('')}</select>`}${u.is_active ? '' : ' ' + pill('Pasif', 'amber')}${u.birim ? `<br><small style="color:var(--muted)">${esc(u.birim)}</small>` : ''}</td>
      <td class="num">${u.project_count}</td>
      <td>${stageBar(u)}</td>
      <td class="num">${u.chat_count}</td>
      <td><small>${esc((u.last_login_at || '-').replace('T', ' ').slice(0, 16))}</small></td>
      <td><small>${esc((u.created_at || '').slice(0, 10))}</small></td></tr>`).join('');
  const recent = p.recent.map((r) => `<tr><td><small style="color:var(--muted)">${esc(r.project_id)}</small> ${esc(r.name)}</td><td>${esc(r.owner)}</td>
      <td><span style="display:inline-flex;align-items:center;gap:6px"><i style="width:9px;height:9px;border-radius:3px;background:${STAGE_COLOR[r.group]};display:inline-block"></i>${esc(p.by_stage.find((s) => s.key === r.group)?.label || '')}</span></td>
      <td><small>${esc(r.updated_at)}</small></td></tr>`).join('');
  const events = d.events.map((e) => `<tr><td><small>${esc((e.ts || '').replace('T', ' ').slice(5, 16))}</small></td><td>${esc(EVENT_LABEL[e.event] || e.event)}</td><td><small>${esc(e.email || '-')}</small></td><td><small>${esc(e.ip || '-')}</small></td></tr>`).join('');
  v.innerHTML = `
  <div class="page-head"><div><h1>Yönetici Paneli</h1><p>Sistemin teknik özeti. Yalnızca yönetici hesapları görebilir.</p></div>
    <button class="btn btn-secondary" data-act="adminRefresh">↻ Yenile</button></div>
  ${d.pending_staff.length ? `<div class="admin-card" style="margin-bottom:16px"><h3>Onay bekleyen personel (${d.pending_staff.length})</h3>
    ${d.pending_staff.map((u) => `<div class="list-row"><div class="row-main"><strong>${esc(u.full_name)}</strong><small>${esc(u.email)} · ${esc(u.birim || 'birim yazmadı')}</small></div>
      <button class="btn btn-primary btn-sm" data-act="adminOnayla" data-arg="${u.id}">Onayla</button><button class="btn btn-outline btn-sm" data-act="adminReddet" data-arg="${u.id}">Reddet</button></div>`).join('')}
    <p class="hint">Onaylamadan önce kişinin gerçekten okulda çalıştığını doğrulayın; e-posta adresi sistemde ayrıca doğrulanmaz.</p></div>` : ''}
  <div class="admin-grid">
    ${stat('Mevzuat belgesi', c.document_count, `${c.article_count} madde · ${c.raw_file_count} kaynak dosya`)}
    ${stat('Kullanıcı', d.user_count, `${d.student_count} öğrenci · ${d.admin_count} yönetici · ${d.open_session_count} açık oturum`)}
    ${stat('Proje', p.total, `${byKey.tamamlandi || 0} tamamlandı · ${(byKey.duzenleme || 0) + (byKey.bagli || 0)} sürüyor`)}
    ${stat('Sohbet', d.chat_count, 'tüm kullanıcılarda kayıtlı sohbet')}
  </div>
  <div class="admin-row">
    <div class="admin-card"><h3>Projelerin aşamaları</h3>
      <div class="donut-wrap">${donutSVG(p.by_stage, p.total)}
        <div class="donut-legend">${p.by_stage.map((s) => `<div><i style="background:${STAGE_COLOR[s.key]}"></i><span>${esc(s.label)}<small>${s.count} proje</small></span></div>`).join('')}</div></div></div>
    <div class="admin-card"><h3>Son çalışılan projeler</h3>
      <table class="admin-table"><thead><tr><th>Proje</th><th>Sahibi</th><th>Aşama</th><th>Son</th></tr></thead><tbody>${recent || '<tr><td colspan="4">Henüz proje yok.</td></tr>'}</tbody></table></div>
  </div>
  <div class="admin-card" style="margin-bottom:16px"><h3>Kullanıcılar</h3>
    <table class="admin-table"><thead><tr><th>Ad / e-posta</th><th>Yetki</th><th style="text-align:right">Proje</th><th>Aşamalar</th><th style="text-align:right">Sohbet</th><th>Son giriş</th><th>Kayıt</th></tr></thead><tbody>${users}</tbody></table></div>
  <div class="admin-row">
    <div class="admin-card"><h3>Teknik bilgiler</h3><div class="kv">
      <span>Dil modeli</span><b>${esc(sys.model_llm)} · <a class="text-link" href="#/llm">Model Ayarları →</a></b>
      <span>Gömme modeli</span><b>${esc(sys.model_embedding)}</b>
      <span>Sıralama modeli</span><b>${esc(sys.model_reranker)}</b>
      <span>Belge seviyeleri</span><b>${esc(levels)}</b>
      <span>Değiştirilemez belge</span><b>${c.locked_count}</b>
      <span>Atıf bağlantısı</span><b>${c.edge_count}</b>
      <span>Kullanıcı verisi</span><b>${sys.user_data_mb} MB</b>
      <span>Python / sistem</span><b>${esc(sys.python)} · ${esc(sys.platform)}</b>
      <span>Sunucu çalışma süresi</span><b>${sys.uptime_min} dk</b></div></div>
    <div class="admin-card"><h3>Son oturum olayları</h3>
      <table class="admin-table"><thead><tr><th>Zaman</th><th>Olay</th><th>E-posta</th><th>IP</th></tr></thead><tbody>${events || '<tr><td colspan="4">Kayıt yok.</td></tr>'}</tbody></table></div>
  </div>`;
}
