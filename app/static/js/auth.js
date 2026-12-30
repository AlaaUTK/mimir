/* auth.js — Giriş / kayıt ekranı, çıkış ve uygulamaya giriş.
   Ortak durum ve yardımcılar core.js'tedir; yükleme sırası index.html'dedir. */
'use strict';

/* ---------------------------- Giriş ---------------------------- */
let registrationAllowed = true;

function setAuthMode(mode) {
  ui.authMode = mode;
  const reg = mode === 'register';
  document.querySelectorAll('#authTabs button').forEach((b) => b.classList.toggle('active', b.dataset.mode === mode));
  $('#nameField').classList.toggle('hidden', !reg);
  $('#pass2Field').classList.toggle('hidden', !reg);
  $('#turField').classList.toggle('hidden', !reg);
  setAuthTur();
  $('#authTitle').textContent = reg ? 'Hesap oluşturun' : 'Hoş geldiniz';
  $('#authSubtitle').textContent = reg ? 'E-posta adresinizle yeni bir hesap açın (Gmail, Hotmail, kurum adresi fark etmez).' : 'Devam etmek için hesabınızla giriş yapın.';
  $('#authSubmit').textContent = reg ? 'Hesap oluştur →' : 'Giriş yap →';
  $('#authPass').setAttribute('autocomplete', reg ? 'new-password' : 'current-password');
  $('#authError').classList.add('hidden');
}

// Kayıtta personel seçilirse birim sorulur; personel yetkisini yönetici onaylar
function authTur() { return document.querySelector('input[name="authTur"]:checked')?.value || 'ogrenci'; }
function setAuthTur() { $('#birimField').classList.toggle('hidden', ui.authMode !== 'register' || authTur() !== 'personel'); }

function showLogin(message) {
  ME = null; S = null;
  $('#app').classList.add('hidden');
  $('#login').classList.remove('hidden');
  hideLoading(); closeModal();
  if (message) { $('#authError').textContent = message; $('#authError').classList.remove('hidden'); }
}

async function submitAuth(e) {
  e.preventDefault();
  const email = $('#authEmail').value.trim();
  const password = $('#authPass').value;
  const errBox = $('#authError');
  errBox.classList.add('hidden');
  const fail = (msg) => { errBox.textContent = msg; errBox.classList.remove('hidden'); };
  if (!email || !password) return fail('E-posta ve şifre gerekli.');
  $('#authSubmit').disabled = true;
  try {
    if (ui.authMode === 'register') {
      const fullName = $('#authName').value.trim();
      if (password !== $('#authPass2').value) return fail('Şifreler eşleşmiyor.');
      const tur = authTur();
      const yeni = await api('/api/auth/register', { email, full_name: fullName, password, tur, birim: tur === 'personel' ? $('#authBirim').value : '' });
      toast(yeni.user.personel_talebi ? 'Hesabınız açıldı. Personel araçları yönetici onayından sonra açılır.' : 'Hesabınız oluşturuldu. Giriş yapılıyor...', 'success');
    }
    const res = await api('/api/auth/login', { email, password });
    ME = res.user;
    $('#authPass').value = ''; $('#authPass2').value = '';
    await enterApp();
  } catch (err) {
    fail(err.message);
  } finally {
    $('#authSubmit').disabled = false;
  }
}

async function logout() {
  try { await api('/api/auth/logout', {}); } catch (_) { /* yine de çıkış ekranına dön */ }
  if (visNetwork) { try { visNetwork.destroy(); } catch (_) {} visNetwork = null; }
  showLogin();
  setAuthMode('login');
}

async function enterApp() {
  $('#login').classList.add('hidden');
  $('#app').classList.remove('hidden');
  $('#userName').textContent = ME.full_name;
  $('#userRole').textContent = { yonetici: 'Yönetici', ogrenci: 'Öğrenci' }[ME.role] || ME.birim || 'Personel';
  $('#userRole').title = ME.email;
  $('#userAvatar').textContent = initials(ME.full_name);
  // Yönetici paneli yalnızca yöneticiye görünür; giriş yine Sohbet Asistanı ile açılır
  ['#navAdmin', '#navAdminSep', '#navLlm'].forEach((sel) => $(sel).classList.toggle('hidden', !isAdmin()));
  // Öğrenci yalnızca soru sorma ve dilekçe sayfalarını görür; personelin menüsünde Dilekçe Yardımcısı yer almaz
  document.querySelectorAll('#nav [data-kim]').forEach((a) => a.classList.toggle('hidden', a.dataset.kim !== (isStudent() ? 'ogrenci' : 'personel')));
  $('#navChatText').textContent = isStudent() ? 'Soru Sor' : 'Sohbet Asistanı';
  $('#brandSub').textContent = isStudent() ? 'Öğrenci' : 'Değişiklik ve etki analizi';
  ui.dil = dilBos(); ui.destek = destekBos();
  ui.admin = null; ui.llmSettings = null;
  $('#view').innerHTML = '<div class="empty"><span class="spinner"></span><p>Çalışma alanınız yükleniyor...</p></div>';
  // Önceki kullanıcının sohbet durumu yeni girişe taşınmasın
  Object.assign(ui.chat, { loaded: false, list: [], convId: null, conv: null, sending: false, pendingText: '', draft: '', focusIdx: null, focusLabel: null, openSources: new Set(), liveConvId: null, startedAck: false, followLive: false });
  try {
    const [corpus, state] = await Promise.all([api('/api/corpus'), api('/api/state')]);
    CORPUS = corpus;
    S = state;
    Object.assign(lib, { list: null, viewId: null, tab: 'belgeler', corpus: {}, detail: null, graphDoc: null });
    renderLibPicker();
    loadLibraries();
    ui.page = pageFromHash();
    render();
    maybeRunCascade();
    if (!isStudent()) destekYukle();
  } catch (err) {
    if (err.message !== 'Oturum kapandı.') $('#view').innerHTML = `<div class="card empty"><h3>Çalışma alanı yüklenemedi</h3><p>${esc(err.message)}</p><button class="btn btn-primary" data-act="reload">Tekrar dene</button></div>`;
  }
}
