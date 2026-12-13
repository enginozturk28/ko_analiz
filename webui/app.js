/* KO Takip — arayüz (tek dosya, kütüphanesiz). Sunucu: webserver.py; durum ~0,7 sn'de bir /api/state'ten çekilir.
   Pencereler: 'main' (bu sayfa) ve 'kucuk' (üstte duran özet). Oyunun üstündeki saydam 'mini' pencere yereldir (overlay.py). */
(() => {
'use strict';
const Q = new URLSearchParams(location.search), KEY = Q.get('k') || '', WIN = Q.get('w') === 'kucuk' ? 'kucuk' : 'main';
const $ = (s, el) => (el || document).querySelector(s);
const $$ = (s, el) => Array.from((el || document).querySelectorAll(s));
const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const fInt = n => Math.round(n || 0).toString().replace(/\B(?=(\d{3})+(?!\d))/g, '.');
const fCoin = n => { n = Math.round(n || 0); const a = Math.abs(n); return a >= 1e6 ? (n / 1e6).toFixed(2).replace('.', ',') + 'M' : a >= 1e4 ? Math.round(n / 1000) + 'K' : fInt(n); };
const hms = s => { s = Math.max(0, Math.floor(s || 0)); const p = n => String(n).padStart(2, '0'); return p(Math.floor(s / 3600)) + ':' + p(Math.floor(s % 3600 / 60)) + ':' + p(s % 60); };
const dur = s => { const m = Math.round(s / 60); return m >= 60 ? Math.floor(m / 60) + ' sa ' + (m % 60) + ' dk' : m + ' dk'; };
const dt = t => { const d = new Date(t * 1000), p = n => String(n).padStart(2, '0'); return p(d.getDate()) + '.' + p(d.getMonth() + 1) + ' ' + p(d.getHours()) + ':' + p(d.getMinutes()); };
const KIND = { normal: 'Normal', valuable: 'Değerli', track: 'Kazanç dışı', junk: 'Değersiz', unknown: 'Tanınmayan', coin: 'Coin' };
// (5.4) Sol menü: iki grup. Alt sekmeler (SUB) sayfanın üstünde durur; alt sayfanın menüdeki yeri PARENT'tadır.
const NAV = [['Çalışma alanı', [['canli', 'Canlı'], ['esyalar', 'Eşyalar'], ['gecmis', 'Analiz']]], ['Yönetim', [['ayarlar', 'Ayarlar'], ['kurulum', 'Kurulum']]]];
const SUB = { canli: [['canli', 'Özet'], ['droplar', 'Droplar'], ['olaylar', 'Olaylar']], gecmis: [['gecmis', 'Spotlar'], ['oturumlar', 'Oturumlar'], ['toplama', 'Toplama eşiği']] };
const PARENT = {};                                        // alt sayfa -> menüdeki sayfa (SUB'dan türetilir)
for (const k in SUB) for (const [c] of SUB[k]) if (c !== k) PARENT[c] = k;
const ico = d => '<svg width="18" height="18" viewBox="0 0 18 18" aria-hidden="true"><path d="' + d + '" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/></svg>';
const NAV_ICO = { canli: ico('M2 9.5 H5.5 L7.5 4 L10.5 14 L12.5 9.5 H16'), esyalar: ico('M9 2 L15.5 5.5 V12.5 L9 16 L2.5 12.5 V5.5 Z M2.5 5.5 L9 9 L15.5 5.5 M9 9 V16'),
  gecmis: ico('M3.5 15 V9 M9 15 V3 M14.5 15 V6.5'), ayarlar: ico('M2.5 5.5 H15.5 M2.5 12.5 H15.5 M6 3.5 V7.5 M12 10.5 V14.5'), kurulum: ico('M2.5 3.5 H15.5 V12 H2.5 Z M6.5 15 H11.5 M6 8 L8 10 L12 6') };

let S = null, ITEMS = [], FEED = [], VFEED = [], EVENTS = [], lastEv = 0, iv = null, route = '', scope = 'me', unread = 0;
let setDraft = null, lootSpot = '', histMode = 'spotlar';       // (5.4) kaydedilmemiş ayar taslağı · Toplama eşiği sayfasındaki spot · Analiz görünümü
let MODAL_UPD = null;                               // açık pencerenin canlı güncellenen kısmı (her durum turunda çağrılır)
const html = {};                                   // kap -> son yazılan html (aynıysa DOM'a dokunma)
function put(el, h) { if (!el) return; const k = el.id || el.dataset.k; if (html[k] !== h) { html[k] = h; el.innerHTML = h; } }
const fresh = p => { for (const k in html) if (k.startsWith(p)) delete html[k]; };      // sayfa yeniden kurulunca o sayfanın önbelleğini sil
// Küçük çizgi simgeler (uygulama internetsiz çalışır; simge yazı tipi yok)
const IC = {
  heart: '<path d="M8 13.3 2.9 8.4a3 3 0 0 1 4.2-4.3l.9.9.9-.9a3 3 0 0 1 4.2 4.3Z"/>',
  users: '<circle cx="6" cy="5.5" r="2.3"/><path d="M1.8 13c.3-2.2 2-3.6 4.2-3.6s3.9 1.4 4.2 3.6"/><path d="M10.6 3.4a2.3 2.3 0 0 1 0 4.3M12 9.7c1.3.5 2.1 1.7 2.3 3.3"/>',
  box: '<path d="M2.5 5 8 2.3 13.5 5v6L8 13.7 2.5 11Z"/><path d="M2.5 5 8 7.7 13.5 5M8 7.7v6"/>',
  link: '<path d="M6.7 9.3a2.7 2.7 0 0 0 3.8 0l2-2a2.7 2.7 0 0 0-3.8-3.8l-.7.7"/><path d="M9.3 6.7a2.7 2.7 0 0 0-3.8 0l-2 2a2.7 2.7 0 0 0 3.8 3.8l.7-.7"/>',
  target: '<circle cx="8" cy="8" r="5.6"/><circle cx="8" cy="8" r="2.1"/>',
  msg: '<path d="M2.5 3.2h11v7.3H7.6l-3 2.6v-2.6H2.5Z"/><path d="M5 6h6M5 8h4"/>'
};
const ic = n => '<svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + IC[n] + '</svg>';

// ------------------------------------------------------------------ sunucu
async function get(path) {
  const r = await fetch(path, { headers: { 'X-KT': KEY } });
  if (!r.ok) { const e = new Error('sunucu ' + r.status); e.status = r.status; throw e; }
  return r.json();
}
// Arayüzde yakalanan hatayı uygulamaya bildir (arayuz_teshis.txt'ye yazılır); kendisi asla hata fırlatmaz.
const reported = new Set();
function report(where, e) {
  try {
    const text = (e && (e.stack || e.message)) || String(e), key = where + '|' + text.slice(0, 120);
    if (reported.has(key) || reported.size > 20) return;
    reported.add(key);
    fetch('/api/do', { method: 'POST', headers: { 'X-KT': KEY, 'Content-Type': 'application/json' }, body: JSON.stringify({ a: 'ui_error', where, text }) }).catch(() => {});
  } catch (x) { /* yok say */ }
}
window.addEventListener('error', e => report('window', e.error || e.message));
// Pencereye geçmek ya da içinde bir şeye basmak "uygulamaya baktım" demektir: sıradaki telefon araması iptal edilir.
// (Arka planda süren durum sorguları sayılmaz; yalnızca gerçek etkileşim.)
let seenAt = 0;
function seen() {
  if (document.visibilityState !== 'visible' || Date.now() - seenAt < 4000) return;
  seenAt = Date.now();
  fetch('/api/do', { method: 'POST', headers: { 'X-KT': KEY, 'Content-Type': 'application/json' }, body: JSON.stringify({ a: 'seen' }) }).catch(() => {});
}
window.addEventListener('focus', seen);
document.addEventListener('visibilitychange', seen);
document.addEventListener('pointerdown', seen, true);
document.addEventListener('keydown', seen, true);
window.addEventListener('unhandledrejection', e => report('promise', e.reason));
async function act(a, args) {
  try {
    const r = await fetch('/api/do', { method: 'POST', headers: { 'X-KT': KEY, 'Content-Type': 'application/json' }, body: JSON.stringify(Object.assign({ a }, args || {})) });
    const j = await r.json();
    if (j.error) { toast(j.error, true); return null; }
    return j;
  } catch (e) { toast('Uygulamaya ulaşılamadı (kapanmış olabilir).', true); return null; }
}
function toast(msg, err) {
  const d = document.createElement('div');
  if (err) d.className = 'err';
  d.textContent = msg;
  $('#toast').appendChild(d);
  setTimeout(() => d.remove(), err ? 6000 : 3200);
}
function modal(h, wide) {
  const m = $('#modal');
  m.innerHTML = '<div class="dlg' + (wide === 'full' ? ' full' : wide ? ' wide' : '') + '" role="dialog" aria-modal="true">' + h + '</div>';
  m.hidden = false;
  const f = $('input,select,button', m); if (f) f.focus();
}
function closeModal() { MODAL_UPD = null; $('#modal').hidden = true; $('#modal').innerHTML = ''; }

// ------------------------------------------------------------------ döngü
let lastOk = 0, fails = 0;
async function poll() {
  let s = null, err = null;
  try { s = await get('/api/state?w=' + WIN + '&ev=' + lastEv + (iv == null ? '' : '&iv=' + iv)); } catch (e) { err = e; }
  if (s) {
    fails = 0; lastOk = Date.now();
    S = s;
    scope = s.scope || 'me';
    if (Date.now() > fLock) fFilter = s.feed_filter || 'all';
    if (Date.now() > sLock) dSort = s.drops_sort || '';
    if (Date.now() > dLock) detail = !!s.live_detail;
    if (s.items) { ITEMS = s.items; FEED = s.feed || []; VFEED = s.vfeed || []; iv = s.s.iv; }
    if (!s.s) { ITEMS = []; FEED = []; VFEED = []; iv = null; }
    for (const e of s.events || []) { EVENTS.unshift(e); lastEv = Math.max(lastEv, e.id); if (route !== 'olaylar' && (e.kind === 'alarm' || e.kind === 'warn')) unread++; }
    if (EVENTS.length > 600) EVENTS.length = 600;
    // Çizim hatası bağlantı hatası DEĞİLDİR: ayrı yakalanır, metniyle gösterilir ve uygulamaya bildirilir.
    try { render(); } catch (e) { report('çizim:' + route, e); put($('#foot'), '<span class="bad">Arayüz hatası: ' + esc(e && e.message || e) + ' (arayuz_teshis.txt’ye yazıldı)</span>'); }
  } else if (++fails >= 2 || err.status) connLost(err);
  setTimeout(poll, WIN === 'kucuk' ? 1000 : 700);
}
function connLost(err) {
  const t = lastOk ? new Date(lastOk).toLocaleTimeString('tr-TR') : '';
  let head = 'Bağlantı yok', msg;
  if (err.status === 403) { head = 'Eski pencere'; msg = 'Bu pencere uygulamanın önceki açılışından kalmış. Kapat; KO Takip’i yeniden açınca (ya da tepsi simgesine tıklayınca) yeni pencere gelir.'; }
  else if (err.status) msg = 'Uygulama hata verdi (' + err.status + '). Ayrıntı uygulama klasöründeki hata_kaydi.txt dosyasında.';
  else msg = 'KO Takip kapanmış ya da yanıt vermiyor' + (t ? ' (son yanıt ' + t + ')' : '') + '. Ekrandaki sayılar güncellenmiyor. Uygulamayı yeniden aç; bu pencere kapanır, yenisi açılır.';
  document.body.classList.remove('alarm');
  if (WIN === 'kucuk') return put($('#page'), '<div class="kp"><div class="hd" style="background:#2A2114;color:#F2D9A8">' + head + '</div><div class="sub" style="padding-top:8px;white-space:normal">' + esc(msg) + '</div></div>');
  put($('#alarm'), '<div class="ban past" role="alert"><div class="t">' + head + '</div><div>' + esc(msg) + '</div></div>');
  put($('#foot'), '<span class="bad">' + esc(msg) + '</span>');
}

function render() {
  if (WIN === 'kucuk') return renderSmall();
  const s = S, x = s.s;
  document.body.classList.toggle('alarm', !!(s.alarm && s.alarm.kind === 'alarm' && s.alarm.active));
  // üst çubuk
  const v = $('#ver');
  v.textContent = s.upd.available ? '⬆ v' + s.upd.version + ' hazır — güncelle' : 'v' + s.v + (s.build ? ' · ' + s.build : '');
  v.classList.toggle('new', s.upd.available);
  const sp = $('#spot');
  if (document.activeElement !== sp) sp.value = s.spot || '';
  let src = '<span class="dot"></span>Takip çalışmıyor';
  if (s.running) {
    if (s.paused) src = '<span class="dot" style="background:var(--amber)"></span>Duraklatıldı';
    else if (x.warn) src = '<span class="dot" style="background:var(--amber)"></span>' + esc(x.warn);
    else if (x.src === 'pencere') src = '<span class="dot" style="background:var(--green)"></span>Oyun penceresinden okunuyor';
    else if (x.src === 'ekran') src = '<span class="dot" style="background:var(--amber)"></span>Ekrandan okunuyor (oyun görünür kalmalı)';
    else src = '<span class="dot"></span>Bekleniyor…';
  }
  put($('#src'), src);
  const bm = $('#b-mute');
  bm.classList.toggle('on', !s.muted);
  bm.title = s.muted ? 'Ses kapalı' : 'Ses açık';
  put(bm, '<svg width="18" height="18" viewBox="0 0 18 18" aria-hidden="true"><path d="M3 7 H6 L10 3.5 V14.5 L6 11 H3 Z" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"/>' + (s.muted ? '<path d="M12.5 6.5 L16 11.5 M16 6.5 L12.5 11.5" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/>' : '<path d="M12.5 6.5 C13.8 7.8 13.8 10.2 12.5 11.5" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/>') + '</svg>');
  $('#b-top').classList.toggle('on', s.topmost);
  $('#b-mini').classList.toggle('on', !!s.mini);
  $('#b-kucuk').classList.toggle('on', !!s.kucuk);
  // uyarı şeridi
  let ban = '';
  if (s.alarm) {
    const a = s.alarm, cls = a.kind === 'valuable' ? 'valuable' : (a.active ? 'alarm' : 'past');
    ban = '<div class="ban ' + cls + '" role="alert"><div class="t">' + (a.kind === 'valuable' ? 'Değerli drop' : (a.active ? 'Uyarı' : 'Son uyarı')) + '</div><div>' + esc(a.text.replace(/^DEĞERLİ DROP:\s*/, '')) +
      '</div><div class="sub">' + esc(a.time) + (a.kind !== 'valuable' && !a.active ? ' · şu an normal' : '') + (a.call_in != null ? ' · 📞 ' + a.call_in + ' sn sonra aranacaksın' : '') +
      '</div><div class="grow"></div><button class="btn sm ghost" data-act="ack">Tamam, gördüm</button></div>';
  }
  put($('#alarm'), ban);
  const top = PARENT[route] || route, bdg = unread ? '<span class="badge">' + unread + '</span>' : '';
  put($('#tabs'), NAV.map(([g, items]) => '<div class="grp">' + g + '</div>' + items.map(([k, t]) => '<a href="#/' + k + '" title="' + t + '"' + (k === top ? ' class="on" aria-current="page"' : '') + '>' + NAV_ICO[k] + '<span class="t">' + t + '</span>' +
    (k === 'canli' ? bdg : k === 'ayarlar' && setDraft && route !== 'ayarlar' ? '<span class="badge draft" title="Kaydedilmemiş ayar değişikliği var">!</span>' : '') + '</a>').join('')).join(''));
  put($('#subtabs'), (SUB[top] || []).map(([k, t]) => '<a href="#/' + k + '"' + (k === route ? ' class="on" aria-current="page"' : '') + '>' + t + (k === 'olaylar' ? bdg : '') + '</a>').join(''));
  // oturum çubuğu (her sayfada): durum, süre, Duraklat / Bitir
  const lv = liveState();
  put($('#ses'), '<span class="pill2"><span class="dot" style="background:' + lv[1] + (s.running && !s.paused ? '' : ';animation:none') + '"></span><span style="color:' + (lv[1] === 'var(--dim)' ? 'var(--mut)' : lv[1]) + '">' + esc(lv[0]) + '</span></span>' +
    (x ? '<span class="clock" title="Oturum süresi (başlangıç ' + hmOf(x.started) + ')">' + hms(s.clock) + '</span>' : ''));
  put($('#ses-btns'), s.running ? '<button class="btn" data-act="pause">' + (s.paused ? 'Devam et' : 'Duraklat') + '</button><button class="btn red" data-act="stop" title="Durdur ve rapor al">Bitir</button>'
    // yarım kalan (raporlanmamış) oturum varken başka sayfadan doğrudan başlatılmaz: karar Canlı'daki kartta verilir
    : s.resume && !s.resume.done && route !== 'canli' ? '<a class="btn" href="#/canli" title="Yarım kalan bir oturum var: devam etmek ya da raporlayıp bitirmek için Canlı sayfasındaki karta bak">Yarım oturum var →</a>'
    : '<button class="btn green" data-act="start">' + (x ? 'Yeni takip başlat' : 'Takibi başlat') + '</button>');
  // teknik okuma sayaçları yalnızca Kurulum'da (tanılama); okuma sorunu üstteki durum yazısında her sayfada görünür
  put($('#foot'), route !== 'kurulum' ? '' : x ? '<span>' + esc(x.dbg) + '</span><span class="last">' + (x.last ? 'son satır: ' + esc(x.last) : '') + '</span>' : '<span>Hazır: Kurulum → Otomatik bul → Başlat</span>');
  try { (PAGES[route] || PAGES.canli).update(); if (MODAL_UPD && !$('#modal').hidden) MODAL_UPD(); }
  catch (e) { report('sayfa:' + route, e); put($('#foot'), '<span class="bad">Bu sayfa çizilirken hata oluştu: ' + esc(e && e.message || e) + ' (arayuz_teshis.txt’ye yazıldı)</span>'); }
}

// ------------------------------------------------------------------ ortak hesaplar
const hmOf = t => { const d = new Date(t * 1000); return String(d.getHours()).padStart(2, '0') + ':' + String(d.getMinutes()).padStart(2, '0'); };
// Oturumun durumu [yazı, renk] (üst çubuk). (4.22) tek süren uyarı 'mesaj kutusu izlenemiyor' ise ve okuma yeniden
// başladıysa kırmızı uyarı yerine 'düzeliyor' yazar: uyarı kısa süre sonra kendiliğinden kalkar.
function liveState() {
  const s = S, x = s.s;
  if (!x) return ['Takip çalışmıyor', 'var(--dim)'];
  if (!s.running) return ['Oturum bitti', 'var(--dim)'];
  if (s.paused) return ['Duraklatıldı', 'var(--amber)'];
  if (x.read_rec && x.active.length === 1 && x.state.read) return ['Mesaj kutusu düzeliyor…', 'var(--amber)'];
  return x.active.length ? ['Uyarı: ' + x.active[0], 'var(--red)'] : ['Canlı', 'var(--green)'];
}
const mine = () => scope !== 'party';
function people() { return ITEMS.filter(p => !mine() || p.me); }
// Drop'lar tablosunun sıralaması (5.2): başlığa tıklanan sütuna göre. Kişiler de aynı sütuna göre dizilir (ad / eşya
// adedi / toplam); 'Birim' yalnızca satırları sıralar. Coin satırı kişinin altında hep ilk sıradadır.
function dOrder(list, ppl) {
  const k = dSort.slice(0, -1), dir = dSort.slice(-1) === '+' ? 1 : -1;
  const f = (ppl ? { label: p => p.who, n: p => +p.total || 0, value: p => +p.value || 0 }
    : { label: r => r.label, n: r => +r.n || 0, price: r => +r.price || 0, value: r => +r.value || 0 })[k];
  if (!f) return list;
  const cmp = (a, b) => { const x = f(a), y = f(b); return (typeof x === 'string' ? x.localeCompare(y, 'tr') : x - y) * dir; };
  if (ppl) return list.slice().sort(cmp);
  return list.filter(r => r.kind === 'coin').concat(list.filter(r => r.kind !== 'coin').sort((a, b) => cmp(a, b) || a.label.localeCompare(b.label, 'tr')));
}
// Düşme oranı (5.1): bir eşya kaç mobda bir düşüyor ('Ben' görünümünde yalnızca senin aldıkların). Değerliler önce.
function dropRates(n) {
  const m = {};
  for (const p of people()) for (const r of p.rows) {
    if (r.kind === 'coin') continue;
    const o = m[r.label] || (m[r.label] = { n: 0, val: r.kind === 'valuable' });
    o.n += +r.n || 0;
  }
  return Object.entries(m).filter(e => e[1].n > 0).sort((a, b) => (b[1].val - a[1].val) || (b[1].n - a[1].n)).slice(0, n || 12);
}
const dec1 = v => String(Math.round(v * 10) / 10).replace('.', ',');
const perMob = (mobs, c) => !mobs || !c ? '—' : mobs / c >= 10 ? 'her ' + fInt(Math.round(mobs / c)) + ' mobda 1' : mobs / c >= 1 ? 'her ' + dec1(mobs / c) + ' mobda 1' : 'mob başına ' + dec1(c / mobs);
function spotRateDialog(name) {
  const s = ((H && H.spots) || []).find(x => x.spot === name);
  if (!s) return;
  let h = '<h2>' + esc(name) + ' <span class="mut" style="font-weight:400;font-size:14px">· düşme oranı</span></h2>';
  if (!s.mobs || !(s.drops || []).length) h += '<p class="mut">Bu spotta mob sayısı kaydedilmiş oturum yok ya da hiç drop düşmemiş.</p>';
  else h += '<p class="mut" style="font-size:13px">' + fInt(s.mobs) + ' mob · bütün partinin dropları · en çok düşen ' + s.drops.length + ' eşya</p><table class="t"><thead><tr><th>Eşya</th><th class="r">Adet</th><th class="r">Kaç mobda bir</th></tr></thead><tbody>' +
    s.drops.map(([n, c]) => '<tr><td>' + esc(n) + '</td><td class="r num">' + fInt(c) + '</td><td class="r num">' + perMob(s.mobs, c) + '</td></tr>').join('') + '</tbody></table>';
  modal(h + '<div style="margin-top:16px;display:flex;gap:8px"><button class="btn gold" data-act="close">Tamam</button><button class="btn ghost" data-act="lootdlg" data-v="' + esc(name) + '">Toplama eşiği önerisi</button></div>', true);
}
// 5.3: toplama (loot) fiyat eşiği önerisi (bkz. toplama.py). Yalnızca 'filtresiz' işaretli oturumlardan hesaplanır.
function lootDialog(name) { lootSpot = name; closeModal(); if (route === 'toplama') PAGES.toplama.load(); else location.hash = '#/toplama'; }
async function lootHtml(name) {
  let r;
  try { r = await get('/api/loot?spot=' + encodeURIComponent(name)); } catch (e) { return '<div class="empty">Öneri alınamadı.</div>'; }
  let h = '';
  if (!r || !r.ok) {
    return ('<div class="card"><p style="margin-top:0">' + esc(r && r.why || 'Öneri hesaplanamadı.') + '</p><p class="mut" style="font-size:13px">Toplama filtresi kapalıyken (her şeyi toplayarak) yaptığın bir farmı <a href="#/oturumlar">Analiz → Oturumlar</a> tablosunda <b>Filtresiz</b> diye işaretle. Filtreyle yapılan farm bütün dropları göstermediği için hesaba katılmaz.' +
      (r && r.all ? ' Bu spotta ' + r.all + ' oturum var, hiçbiri işaretli değil.' : '') + '</p></div>');
  }
  const b = r.cands[r.best], c0 = r.cands[0], sl = r.cands[r.sleep.i], p = r.p, tlOn = tlOf(1) != null;
  const thr = c => c.T ? fInt(c.T) : 'Filtresiz';
  const gain = b.net_h - c0.net_h;
  h += '<p class="mut" style="font-size:13px">' + r.n + ' filtresiz oturum · ' + dur(r.sec) + ' · coin ~' + fCoin(r.coin_h) + '/sa · yalnızca kendi karakterinin dropları' + (r.short ? ' · <span style="color:var(--amber)">⚠ bir saatten az veri: öneri oynak olabilir</span>' : '') + '</p>';
  if (r.no_junk) h += '<p style="color:var(--amber);font-size:13px">⚠ ' + (r.no_junk === r.n ? 'Bu oturumlar' : r.n + ' oturumun ' + r.no_junk + '’i') + ' 5.3 öncesinde kaydedildi: “Değersiz” işaretli eşyaların adedi o kayıtlarda yok. Çantayı doldurdukları hâlde hesaba girmediler; değersiz eşya çok düşüyorsa gerçek eşik daha yüksek olabilir. Yeni filtresiz oturumlarda sayılır.</p>';
  h += '<div class="tiles">' +
    tile('PC başında', thr(b), b.T ? (gain > 0 ? 'filtresize göre +' + fCoin(gain) + '/sa' + (tlOn ? ' (' + tlTxt(gain) + ')' : '') : 'filtresizle aynı') : 'her şeyi toplamak en kârlısı', 'main') +
    tile('Net kazanç', '~' + fCoin(b.net_h) + '/sa', 'saatte ' + b.trips_h.toFixed(1).replace('.', ',') + ' şehir turu · sürenin %' + Math.round(b.f * 100) + '’i farmda') +
    tile('Uyurken', r.sleep.fits ? thr(sl) : 'Uygun eşik yok', r.sleep.fits ? p.sleep_h + ' saatte ~' + Math.ceil(sl.sleep_slots) + ' slot (en çok ' + p.sleep_n + ')' : '⚠ en yüksek eşikte (' + thr(sl) + ') bile ' + p.sleep_h + ' saatte ~' + Math.ceil(sl.sleep_slots) + ' slot doluyor: etiketi bilinmeyen eşyaların fiyatını gir') + '</div>';
  h += '<p class="mut" style="font-size:12.5px;margin:8px 0">Sayıyı Genie’nin toplama fiyat ayarına yaz: etiketi (NPC satış fiyatı) bu sayı ve üstü olan eşyalar toplanır. Varsayım: ' + p.bag + ' slot dolunca ' + String(p.trip_min).replace('.', ',') + ' dakikalık şehir turu (Ayarlar → Fiyatlar → Toplama eşiği).' +
    (b.tie || sl.tie ? ' <span style="color:var(--amber)">Etiketi tam bu sayıya eşit bir eşya var: oyun “eşikten büyük” diye sayıyorsa o eşya toplanmaz.</span>' : '') + '</p>';
  if (r.skipped.length) h += '<p style="color:var(--amber);font-size:13px">⚠ PC başı eşiği (' + thr(b) + ') şu değerli eşyaları toplamaz (etiketi eşiğin altında): ' + r.skipped.map(esc).join(', ') + '</p>';
  const onlySleep = r.sleep.fits ? (r.skipped_sleep || []).filter(x => !r.skipped.includes(x)) : [];
  if (onlySleep.length) h += '<p style="color:var(--amber);font-size:13px">⚠ Uyku eşiği (' + thr(sl) + ') şu değerli eşyaları toplamaz (etiketi eşiğin altında): ' + onlySleep.map(esc).join(', ') + '</p>';
  if ((r.unsure || []).length && (b.T || sl.T)) h += '<p style="color:var(--amber);font-size:13px">⚠ Değerli ama oyundaki fiyat etiketi bilinmiyor: ' + r.unsure.map(esc).join(', ') + '. Hesapta toplanıyor sayıldılar; oyundaki etiketleri eşiğin altındaysa toplanmazlar. Etiketlerini gir.</p>';
  if (r.unknown.length) h += '<div class="card" style="margin:10px 0;padding:10px 12px"><b style="font-size:13px">Etiketi bilinmeyen ' + r.unknown.length + ' eşya</b> <span class="mut" style="font-size:12.5px">· her eşikte toplanıyor sayıldı; oyundaki fiyat etiketini girersen öneri kesinleşir</span><div style="margin-top:6px;display:flex;flex-wrap:wrap;gap:6px">' +
    r.unknown.map(u => '<button class="chip" data-act="lootitem" data-v="' + esc(u.label) + '" title="' + esc(u.why) + '">' + esc(u.label) + ' <span class="mut">×' + fInt(u.n) + '</span></button>').join('') + '</div></div>';
  h += '<details class="lvd"><summary>Eşikler karşılaştırması</summary><table class="t"><thead><tr><th>Eşik</th><th class="r">Slot / sa</th><th class="r">Eşya değeri / sa</th><th class="r">Tur / sa</th><th class="r">Net / sa</th><th class="r">' + p.sleep_h + ' saatte slot</th></tr></thead><tbody>' +
    r.cands.map((c, i) => '<tr' + (i === r.best ? ' class="sel"' : '') + '><td class="num">' + thr(c) + (i === r.best ? ' <span class="gold">· PC</span>' : '') + (i === r.sleep.i ? ' <span class="mut">· uyku</span>' : '') + '</td><td class="r num">' + c.slot_h.toFixed(1).replace('.', ',') + '</td><td class="r num">' + fCoin(c.val_h) + '</td><td class="r num">' + c.trips_h.toFixed(1).replace('.', ',') + '</td><td class="r num gold">' + fCoin(c.net_h) + '</td><td class="r num">' + Math.ceil(c.sleep_slots) + '</td></tr>').join('') + '</tbody></table></details>';
  h += '<details class="lvd" open><summary>Eşyalar (' + r.rows.length + ')</summary><table class="t"><thead><tr><th>Eşya</th><th class="r">Adet</th><th class="r">Saatte</th><th class="r" title="Oyundaki fiyat etiketi (NPC satış fiyatı): filtre buna bakar">Etiket</th><th class="r" title="Kazanca sayıldığı birim fiyat">Değer</th><th title="Önerilen eşikte toplanır mı">PC</th><th>Uyku</th><th title="İstiflenen eşya her düşüşte yeni slot açmaz">İstiflenir</th></tr></thead><tbody>' +
    r.rows.map(x => '<tr><td>' + esc(x.label) + (x.kind === 'valuable' ? ' <span class="gold">★</span>' : '') + '</td><td class="r num">' + fInt(x.n) + '</td><td class="r num">' + x.per_h.toFixed(1).replace('.', ',') + '</td><td class="r num">' + (x.tag ? fInt(x.tag) : '<span style="color:var(--amber)" title="' + esc(x.why) + '">?</span>') + '</td><td class="r num mut">' + (x.value ? fCoin(x.value) : '—') + '</td><td>' + (x.pc ? '✓' : '<span class="mut">—</span>') + '</td><td>' + (x.sl ? '✓' : '<span class="mut">—</span>') + '</td><td>' +
      (x.kind === 'unknown' ? '<span class="mut">—</span>' : x.fixed ? '<span class="mut" title="İksir (Kullanım: can / mana potu) her zaman istiflenir">evet · iksir</span>' : '<button class="chip' + (x.stack ? ' on' : '') + '" data-act="lootstack" data-v="' + esc(x.label) + '" data-on="' + (x.stack ? '' : '1') + '" data-spot="' + esc(name) + '">' + (x.stack ? 'evet' : 'hayır') + '</button>') + '</td></tr>').join('') + '</tbody></table><p class="mut" style="font-size:12.5px;margin-top:6px">Çantada üst üste biriken eşyayı (et, iksir, malzeme) “İstiflenir: evet” yap: her düşüşte yeni slot açmadığı için çantayı doldurmuyor sayılır ve öneri değişir. ★ = değerli.</p></details>';
  return h;
}
function topItems(n) {
  const m = {};
  for (const p of people()) for (const r of p.rows) {
    if (r.kind === 'coin' || r.kind === 'track' || !r.value) continue;
    const o = m[r.label] || (m[r.label] = { n: 0, v: 0 });
    o.n += +r.n || 0; o.v += r.value;
  }
  return Object.entries(m).sort((a, b) => b[1].v - a[1].v).slice(0, n || 6);
}
// 'sen' sayılan adlar: şimdiki karakterin + bu oturumda ekrandan doğrulanmış önceki karakterlerin
const isMe = who => { const x = S && S.s; return !!x && (x.mine ? x.mine.includes(who) : who === x.main); };
const feedRows = () => FEED.filter(f => !mine() || isMe(f.who));
const scopeSeg = () => '<div class="seg gold" role="group" aria-label="Kimin kazancı"><button data-act="scope" data-v="me" class="' + (mine() ? 'on' : '') + '">Ben</button><button data-act="scope" data-v="party" class="' + (mine() ? '' : 'on') + '">Parti</button></div>';
// TL karşılığı (GB alış fiyatıyla); fiyat yoksa null
const tlOf = v => { const g = S && S.gb; return g && g.on && g.buy && g.coin ? v / g.coin * g.buy : null; };
const fTL = v => v == null ? '' : v >= 100 ? fInt(v) : v >= 0.01 ? v.toFixed(2).replace('.', ',') : v > 0 ? '<0,01' : '0';
const fPrice = v => Math.abs(v - Math.round(v)) < 0.005 ? fInt(v) : v.toFixed(2).replace('.', ',');
const tlTxt = v => { const t = tlOf(v); return t == null || !v ? '' : '≈ ' + fTL(t) + ' ₺'; };
const ago = ts => { const m = Math.max(0, Math.round((Date.now() / 1000 - ts) / 60)); return m < 1 ? 'az önce' : m < 60 ? m + ' dk önce' : Math.floor(m / 60) + ' sa ' + (m % 60) + ' dk önce'; };
// Gösterge karosu: küçük etiket, büyük sayı, altında tek satır açıklama
const tile = (k, v, s, cls, attr) => '<div class="tile' + (cls ? ' ' + cls : '') + '"' + (attr || '') + '><div class="k">' + k + '</div><div class="v">' + v + '</div><div class="s">' + (s || '') + '</div></div>';
const barRow = (name, right, pct, color) => '<div style="margin-bottom:10px"><div style="display:flex;justify-content:space-between;gap:10px;font-size:13px;margin-bottom:4px"><span style="min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">' + name + '</span><span class="mut num" style="white-space:nowrap">' + right + '</span></div><div class="bar xs"><i style="width:' + Math.max(0, Math.min(100, Math.round(pct))) + '%;background:' + (color || 'var(--gold)') + '"></i></div></div>';

// ------------------------------------------------------------------ açılır liste (yazılabilir)
// Tarayıcının kendi listesi (datalist) ve otomatik doldurma önerileri yerine uygulamanın menüsü kullanılır.
function combo(box, opt) {
  // box: .combo sarmalayıcı (içinde input ve .menu). opt: items(), cur(), right(ad), pick(ad), onBlur(yazı), onOpen(çiz), allowNew, emptyText
  const inp = $('input', box), menu = $('.menu', box), st = { open: false, act: -1, typed: false, list: [], isNew: false };
  const low = s => s.toLocaleLowerCase('tr');
  function draw() {
    const all = opt.items(), val = inp.value.trim(), q = st.typed ? low(val) : '', cur = opt.cur ? opt.cur() : null;
    st.list = all.filter(n => !q || low(n).includes(q)).slice(0, 200);
    st.isNew = !!(opt.allowNew && val && !all.some(n => low(n) === low(val)));
    let h = st.list.map((n, i) => '<div class="opt' + (i === st.act ? ' act' : '') + (n === cur ? ' cur' : '') + '" role="option" data-i="' + i + '" aria-selected="' + (i === st.act) + '"><span class="nm">' + esc(n) +
      '</span><span class="rt">' + esc(opt.right ? opt.right(n) || '' : '') + '</span></div>').join('');
    if (st.isNew) h += '<div class="opt new' + (st.act === st.list.length ? ' act' : '') + '" role="option" data-i="' + st.list.length + '"><span class="nm">“' + esc(val) + '”</span><span class="rt">' + esc(opt.newText || 'yeni olarak ekle ↵') + '</span></div>';
    menu.innerHTML = h || '<div class="hint">' + esc(opt.emptyText || 'Eşleşen yok.') + '</div>';
    const a = $('.opt.act', menu);
    if (a) a.scrollIntoView({ block: 'nearest' });
  }
  function open() { if (st.open) return; st.open = true; st.act = -1; st.typed = false; menu.hidden = false; box.classList.add('open'); inp.setAttribute('aria-expanded', 'true'); draw(); if (opt.onOpen) opt.onOpen(() => st.open && draw()); }
  function close() { st.open = false; menu.hidden = true; box.classList.remove('open'); inp.setAttribute('aria-expanded', 'false'); }
  function choose(i) { const name = i < st.list.length ? st.list[i] : inp.value.trim(); inp.value = name; close(); opt.pick(name); }
  inp.setAttribute('autocomplete', 'off');
  inp.addEventListener('focus', () => { inp.select(); open(); });
  inp.addEventListener('input', () => { st.typed = true; if (!st.open) open(); draw(); st.act = (st.list.length || st.isNew) ? 0 : -1; draw(); });
  inp.addEventListener('keydown', e => {
    const n = st.list.length + (st.isNew ? 1 : 0);
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      if (!st.open) open();
      if (n) { st.act = e.key === 'ArrowDown' ? (st.act + 1) % n : (st.act <= 0 ? n - 1 : st.act - 1); draw(); }
    } else if (e.key === 'Enter') {
      e.preventDefault();
      if (st.open && st.act >= 0) choose(st.act); else { close(); opt.pick(inp.value.trim()); }
      inp.blur();
    } else if (e.key === 'Escape' && st.open) { e.stopPropagation(); if (opt.cur) inp.value = opt.cur() || ''; close(); inp.blur(); }
  });
  inp.addEventListener('blur', () => setTimeout(() => { if (st.open) { close(); if (opt.onBlur) opt.onBlur(inp.value.trim()); } }, 130));
  menu.addEventListener('mousedown', e => { e.preventDefault(); const o = e.target.closest('.opt'); if (o) { choose(+o.dataset.i); inp.blur(); } });
  const caret = $('.caret', box);
  if (caret) caret.addEventListener('mousedown', e => { e.preventDefault(); if (st.open) { close(); inp.blur(); } else inp.focus(); });
  box.addEventListener('mousedown', e => { if (e.target === box || e.target.tagName === 'SPAN' && e.target.parentNode === box) { e.preventDefault(); inp.focus(); } });
  return { close };
}
// Tarayıcı otomatik doldurma / yazım önerisi hiçbir yazı alanında çıkmasın
document.addEventListener('focusin', e => { const t = e.target; if (t && t.tagName === 'INPUT' && !t.dataset.af) { t.dataset.af = '1'; t.setAttribute('autocomplete', 'off'); t.setAttribute('spellcheck', 'false'); t.setAttribute('autocorrect', 'off'); t.setAttribute('writingsuggestions', 'false'); } });

// ================================================================== sayfalar
const PAGES = {};

// ------------------------------------------------------------------ Canlı
// Düzen (yukarıdan aşağı): oturum çubuğu · gösterge karoları · hedef · [son droplar | değerli droplar + kazanç eğilimi] ·
// durum şeridi (can, parti, envanter; istenirse ayrıntı kartları).
// Sayfa bölümlere ayrılır; her bölüm yalnızca KENDİ içeriği değişince yeniden yazılır (saat her saniye değişse de akışın
// kaydırma konumu, satır animasyonları ve o anda basılan düğme tıklaması bozulmaz).
let fFilter = 'all', fLock = 0, detail = false, dLock = 0, dSort = '', sLock = 0;      // dSort: Drop'lar tablosunun sıralaması ('n-' = adet, azalan)
const FEED_TABS = [['all', 'Tümü'], ['items', 'Eşyalar'], ['valuable', 'Değerli']];
const GRADE = /^(.*?)\s*\(\+\s*(\d{1,2})\s*\)$/;     // 'Raptor (+7)': kullanıcının + seviyesiyle işaretlediği drop (işaretsiz drop +1 sayılır)
const DROPS = new Map();                             // 'Son droplar' satır anahtarı -> satır (tıklayınca + seviyesi penceresi)

// Akış satırları: en yeni üstte. Art arda gelen aynı satırlar (aynı kişinin coin'leri, aynı eşya) tek satırda toplanır.
function feedGroups(filter) {
  let src = filter === 'valuable' ? VFEED : FEED;
  if (mine()) src = src.filter(f => isMe(f.who));
  if (filter === 'items') src = src.filter(f => f.kind !== 'coin');
  const out = [];
  for (const f of src) {
    const g = out[out.length - 1];
    // (fix: satırı okunamayıp cüzdandaki artıştan eklenen coin, 4.21; okunan coin satırlarıyla aynı satırda toplanmaz)
    if (g && filter !== 'valuable' && g.kind === f.kind && g.who === f.who && !g.fix === !f.fix && (f.kind === 'coin' || g.label === f.item)) { g.n++; g.value += f.value; g.first = f.ts; }
    else out.push({ ts: f.ts, first: f.ts, t: f.t, who: f.who, label: f.item, item: f.kind === 'coin' ? 'Coin' : f.item, kind: f.kind, n: 1, value: f.value, fix: !!f.fix });
  }
  return out;
}
// 'Adet' sütunu: art arda gelen aynı satırlar tek satırda toplanır (bkz. feedGroups). Coin satırında '×5' yazıyordu ve parti
// çarpanı sanılıyordu (4.20 ve öncesi): artık '5 kez' yazar (art arda 5 coin satırı; Değer sütunu bunların toplamıdır).
// Eşyada '×3' adettir.
function feedQty(g) {
  if (g.n <= 1) return '<span class="q num"></span>';
  const coin = g.kind === 'coin';
  return '<span class="q num" title="' + (coin ? 'Art arda ' + g.n + ' coin satırı tek satırda toplandı; değer bunların toplamıdır' : 'Art arda ' + g.n + ' adet') + '">' +
    (coin ? g.n + ' kez' : '×' + g.n) + '</span>';
}
function feedRowHtml(g, tlOn, noTag) {
  const coin = g.kind === 'coin';
  return '<span class="t" title="' + ago(g.ts) + '">' + g.t + '</span><span class="nm">' + esc(g.item) +
    (g.fix ? ' <span class="tag fix" title="Bu coin’in satırı mesaj kutusundan okunamadı; tutar cüzdandaki artıştan eklendi (coin sağlaması)">sağlama</span>' : '') +
    (!noTag && (g.kind === 'valuable' || g.kind === 'track' || g.kind === 'unknown') ? ' <span class="tag ' + g.kind + '">' + KIND[g.kind] + '</span>' : '') + '</span>' +
    '<span class="who">' + esc(g.who) + '</span>' + feedQty(g) +
    '<span class="val num">' + (coin ? '+' + fCoin(g.value) : g.value ? fCoin(g.value) : '—') + '</span>' +
    (tlOn ? '<span class="tl num">' + (g.value ? fTL(tlOf(g.value)) : '') + '</span>' : '');
}
// Anahtarlı liste: var olan satır yerinde kalır (yalnızca içeriği değiştiyse yazılır), yeni satır eklenir, eskisi silinir.
function keyed(el, rows, sig) {
  const first = el._sig !== sig;
  if (first) { el.innerHTML = ''; el._sig = sig; }
  const old = new Map();
  for (const c of Array.from(el.children)) old.set(c.dataset.key, c);
  let prev = null;
  for (const r of rows) {
    let c = old.get(r.key);
    if (c) {
      old.delete(r.key);
      if (c._h !== r.h) { c.innerHTML = r.h; c._h = r.h; c.classList.remove('new'); void c.offsetWidth; c.classList.add('new'); }
    } else {
      c = document.createElement('div');
      c.dataset.key = r.key; c.className = r.cls + (first ? '' : ' new'); c.innerHTML = r.h; c._h = r.h;
      for (const k in r.data || {}) c.dataset[k] = r.data[k];
    }
    const want = prev ? prev.nextSibling : el.firstChild;
    if (c !== want) el.insertBefore(c, want);
    prev = c;
  }
  for (const c of old.values()) c.remove();
}

// Kazanç eğilimi: 10 dakikalık dilimlerin saatlik hıza çevrilmiş çizgisi; kesik çizgi = bu spotun geçmiş ortalaması.
function trendPoints(x) {
  const raw = (x.trend && x.trend[mine() ? 'me' : 'party']) || [], end = x.ended || x.now, part = (end - x.started) % 600;
  let pts = [];
  // Son dilim yarımdır: tek başına saatliğe çevrilirse tek bir değerli drop dev bir sıçrama gibi görünür. Bunun yerine
  // "son 10 dakika" alınır: yarım dilim + bir önceki dilimin kalan süreye düşen payı.
  raw.forEach((v, i) => { if (i < raw.length - 1) pts.push(v * 6); else if (i > 0) pts.push((v + raw[i - 1] * (600 - part) / 600) * 6); });
  let per = 1;                                         // çok uzun oturum: komşu dilimler birleştirilir
  while (pts.length > 72) { const o = []; for (let i = 0; i < pts.length; i += 2) o.push(i + 1 < pts.length ? (pts[i] + pts[i + 1]) / 2 : pts[i]); pts = o; per *= 2; }
  return { pts, per };
}
function trendSvg(pts, per, avg) {
  const W = 360, H = 118, L = 6, R = 6, T = 16, B = 20, n = pts.length, max = Math.max(1, avg || 0, ...pts) * 1.12;
  const X = i => L + (n > 1 ? i / (n - 1) : 0.5) * (W - L - R), Y = v => H - B - v / max * (H - T - B);
  const line = pts.map((v, i) => X(i).toFixed(1) + ',' + Y(v).toFixed(1)).join(' ');
  let h = '<svg class="chart" viewBox="0 0 ' + W + ' ' + H + '" role="img" aria-label="10 dakikalık dilimlerle saatlik kazanç hızı"><line x1="' + L + '" y1="' + (H - B) + '" x2="' + (W - R) + '" y2="' + (H - B) + '" stroke="var(--line2)"/>';
  const hourEvery = Math.max(1, Math.ceil(n * per / 6 / 6));            // en çok ~6 saat etiketi
  for (let hr = 0; hr * 6 / per <= n - 1; hr += hourEvery) { const xx = X(hr * 6 / per); h += '<line x1="' + xx.toFixed(1) + '" y1="' + (H - B) + '" x2="' + xx.toFixed(1) + '" y2="' + (H - B + 4) + '" stroke="var(--line2)"/><text x="' + xx.toFixed(1) + '" y="' + (H - 5) + '" font-size="11" fill="var(--mut)" text-anchor="' + (hr ? 'middle' : 'start') + '">' + (hr ? hr + '. sa' : 'başlangıç') + '</text>'; }
  if (avg) h += '<line x1="' + L + '" y1="' + Y(avg).toFixed(1) + '" x2="' + (W - R) + '" y2="' + Y(avg).toFixed(1) + '" stroke="var(--mut)" stroke-dasharray="4 4"/>';
  if (n > 1) h += '<polygon points="' + L + ',' + (H - B) + ' ' + line + ' ' + X(n - 1).toFixed(1) + ',' + (H - B) + '" fill="rgba(232,184,74,.10)"/><polyline points="' + line + '" fill="none" stroke="var(--gold)" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>';
  h += '<circle cx="' + X(n - 1).toFixed(1) + '" cy="' + Y(pts[n - 1]).toFixed(1) + '" r="3.2" fill="var(--gold)"/>';
  return h + '<text x="' + L + '" y="11" font-size="11" fill="var(--mut)">en yüksek ~' + fCoin(Math.max(...pts)) + '/sa</text></svg>';
}
// Değerli dropların oturum boyunca zaman çizgisi
function valueLineSvg(list, x) {
  const W = 360, H = 40, L = 8, R = 8, t0 = x.started, t1 = Math.max(x.ended || x.now, t0 + 60), hrs = (t1 - t0) / 3600;
  const X = ts => L + Math.max(0, Math.min(1, (ts - t0) / (t1 - t0))) * (W - L - R);
  let h = '<svg class="chart" viewBox="0 0 ' + W + ' ' + H + '" role="img" aria-label="Oturum boyunca değerli droplar"><line x1="' + L + '" y1="13" x2="' + (W - R) + '" y2="13" stroke="var(--line2)"/>';
  const every = Math.max(1, Math.ceil(hrs / 6));
  for (let k = 0; k <= hrs; k += every) { const xx = X(t0 + k * 3600); h += '<line x1="' + xx.toFixed(1) + '" y1="13" x2="' + xx.toFixed(1) + '" y2="18" stroke="var(--line2)"/><text x="' + xx.toFixed(1) + '" y="34" font-size="11" fill="var(--mut)" text-anchor="' + (k ? 'middle' : 'start') + '">' + (k ? k + '. sa' : 'başlangıç') + '</text>'; }
  for (const f of list.slice().reverse()) { const xx = X(f.ts).toFixed(1); h += '<rect x="' + (xx - 4.5) + '" y="8.5" width="9" height="9" transform="rotate(45 ' + xx + ' 13)" fill="var(--gold)" stroke="var(--panel)" stroke-width="1"><title>' + esc(f.t + ' · ' + f.item + ' · ' + f.who) + '</title></rect>'; }
  return h + '</svg>';
}

// Kaldığı yerden sürdürülebilecek oturum (takip çalışmıyorken): uygulama oturum sürerken kapanmışsa 'yarım kalan',
// oturum raporlanıp bitmişse 'son oturum'. Devam edilirse aradaki süre duraklatma sayılır.
// OCR bileşeni (5.0): Tesseract bu bilgisayarda yoksa uygulama onu bir kez indirir; o sırada / indirilemezse durum
// 'Takip çalışmıyor' kartının üstünde görünür.
function ocrCard(o) {
  if (!o || o.state === 'ok') return '';
  const busy = o.state === 'indiriliyor';
  const bar = busy ? '<div style="height:8px;border-radius:4px;background:var(--line);margin:12px 0 4px;overflow:hidden"><div style="height:100%;width:' + Math.max(2, Math.min(100, o.pct || 0)) + '%;background:var(--gold)"></div></div>' : '';
  return '<div class="card" style="max-width:720px;padding:18px 24px;margin-bottom:12px;border-color:var(--gold)"><div class="ct" style="font-size:16px">' +
    (busy ? 'Yazı okuma bileşeni indiriliyor' : 'Yazı okuma bileşeni eksik') + '</div><p class="mut" style="margin:8px 0 0">' + esc(o.label || 'Tesseract bulunamadı.') + '</p>' + bar +
    (busy ? '' : '<div style="margin-top:12px"><button class="btn" data-act="ocrretry">Yeniden dene</button></div>') + '</div>';
}
function resumeCard(r) {
  if (!r) return '';
  const d = new Date(r.t * 1000), hm = String(d.getHours()).padStart(2, '0') + ':' + String(d.getMinutes()).padStart(2, '0');
  const ago = Math.max(0, Math.round(Date.now() / 1000 - r.t)), agoT = ago < 90 ? 'az önce' : ago < 5400 ? Math.round(ago / 60) + ' dk önce' : Math.round(ago / 3600) + ' sa önce';
  const facts = '<div class="pills" style="margin:10px 0 14px"><span class="pill">' + esc(r.spot || 'spot yok') + '</span><span class="pill">Süre <b>' + hms(r.dur) + '</b></span><span class="pill">Kazancın <b>' + fCoin(r.value) + '</b></span>' +
    (r.value_party > r.value ? '<span class="pill">Parti <b>' + fCoin(r.value_party) + '</b></span>' : '') + '</div>';
  const h = r.done
    ? '<div class="ct" style="font-size:18px">Son oturuma devam edebilirsin</div><p class="mut" style="margin:8px 0 0">Oturumun bitişi: ' + hm + ' (' + agoT + '). Devam edersen aynı oturum sürer: aradaki süre duraklatma sayılır ve Geçmiş’te tek kayıt kalır.</p>' + facts +
      '<button class="btn big green" data-act="resume">Kaldığı yerden devam et</button> <button class="btn big ghost" data-act="resume_drop">Gerek yok</button>'
    : '<div class="ct" style="font-size:18px">Yarım kalan oturum var</div><p class="mut" style="margin:8px 0 0">Uygulama bu oturum sürerken kapandı (son kayıt ' + hm + ', ' + agoT + '). Kaldığı yerden devam edebilirsin; kapalı kalınan süre duraklatma sayılır. Devam etmeyeceksen raporlayıp bitir: oturum Geçmiş’e yazılır.</p>' + facts +
      '<button class="btn big green" data-act="resume">Kaldığı yerden devam et</button> <button class="btn big ghost" data-act="resume_finish">Raporla ve bitir</button>';
  return '<div class="card" style="max-width:720px;padding:22px 24px;margin-bottom:12px;border-color:var(--gold)">' + h + '</div>';
}

PAGES.canli = {
  enter(el) {
    const tw = id => '<div class="tw" id="' + id + '"></div>';
    el.innerHTML = '<div id="lv-ocr"></div><div id="lv-empty" hidden><div id="lv-resume"></div><div class="card" style="max-width:720px;padding:22px 24px"><div class="ct" style="font-size:18px">Takip çalışmıyor</div>' +
      '<p class="mut" style="margin:8px 0 16px">İlk kullanımda Kurulum sayfasında “Otomatik bul” ile bölgeleri buldur, sonra başlat. Oyun açık olmalı; önüne pencere gelebilir ama oyunu simge durumuna küçültme.</p>' +
      '<button class="btn big green" data-act="start">Takibi başlat</button> <a class="btn big ghost" href="#/kurulum">Kurulum</a></div></div>' +
      '<div id="lv-main" hidden><div class="tbar"><span id="lv-live" hidden></span><span id="lv-btns" style="display:flex;flex-wrap:wrap;gap:8px"></span><div class="grow"></div><span id="lv-scope"></span></div>' +
      '<div class="tiles">' + tw('lv-k2') + tw('lv-k4') + tw('lv-k5') + tw('lv-k3') + tw('lv-k6') + '</div>' +
      '<div class="pills" id="lv-meta"></div><div class="card" id="lv-goal" style="margin-bottom:12px;padding:11px 16px"></div>' +
      '<div class="g2"><div class="card flush"><div id="lv-fhead"></div><div id="lv-fsum"></div><div id="lv-fcols"></div><div class="feed" id="lv-feed" style="overflow:auto;max-height:440px"></div><div id="lv-fempty"></div></div>' +
      '<div class="col"><div class="card" id="lv-val"></div><div class="card" id="lv-trend"></div></div></div>' +
      '<div class="card strip" id="lv-status"></div><div id="lv-detail"></div></div>';
    fresh('lv-');
  },
  update() {
    const s = S, x = s.s;
    if (!$('#lv-main')) return;
    $('#lv-empty').hidden = !!x; $('#lv-main').hidden = !x;
    put($('#lv-ocr'), ocrCard(s.ocr));                       // (takip çalışmıyorken de, biten oturumun özeti dururken de görünür)
    if (!x) return put($('#lv-resume'), resumeCard(s.resume));
    const r = x.rates[mine() ? 'me' : 'party'], st = x.state, me = x.me || {}, g = s.gb || {}, tlOn = tlOf(1) != null;
    // ---- oturum çubuğu
    // (5.4) durum, süre, Duraklat ve Bitir üst çubukta (her sayfada); burada yalnızca biten oturumun düğmeleri kalır
    put($('#lv-live'), '');
    put($('#lv-btns'), s.running ? '' : (s.resume && s.resume.done ? '<button class="btn" data-act="resume" title="Aynı oturum sürer: aradaki süre duraklatma sayılır, Geçmiş’te tek kayıt kalır.">Bu oturuma devam et</button>' : '') + (s.report ? '<button class="btn" data-act="report">Raporu göster</button>' : ''));
    put($('#lv-scope'), scopeSeg());
    // ---- gösterge karoları
    put($('#lv-k2'), tile(mine() ? 'Tahmini kazancın' : 'Partinin kazancı', fCoin(r.total), 'coin ' + fCoin(r.coin) + ' · drop ' + fCoin(r.items), 'main', ' title="' + fInt(r.total) + ' coin"'));
    put($('#lv-k3'), g.on ? '<button type="button" class="tile" data-act="gbdlg" title="GB fiyatı (TL): coin tutarlarının TL karşılığı bununla hesaplanır"><div class="k">TL karşılığı</div><div class="v">' + (tlOn && r.total > 0 ? '≈ ' + fTL(tlOf(r.total)) + ' ₺' : '—') + '</div><div class="s">' +
      (g.buy ? '1 GB = ' + fPrice(g.buy) + ' ₺' : '<span class="warn">fiyat yok</span>') + ' ▾</div></button>'
      : tile('Coin', fCoin(r.coin), r.coin_h ? 'saatte ~' + fCoin(r.coin_h) : (!mine() && x.est_on ? 'diğerleri tahmini' : 'yerden toplanan')));
    put($('#lv-k4'), tile('Saatte', r.total_h ? '~' + fCoin(r.total_h) : '—', r.total_h ? 'sadece coin ~' + fCoin(r.coin_h) + (tlOn ? ' · ≈ ' + fTL(tlOf(r.total_h)) + ' ₺' : '') : 'ilk 2 dakikadan sonra'));
    const mb = x.mobs || { n: 0, per_h: 0, coin_per: 0 };
    put($('#lv-k5'), tile('Kesilen mob', fInt(mb.n), (mb.per_h ? fInt(mb.per_h) + '/sa' : '') + (mb.coin_per ? (mb.per_h ? ' · ' : '') + 'mob başı ' + fInt(mb.coin_per) : '') || 'coin satırlarından sayılır', '', ' title="Her mobun kutusundan bir coin satırı düşer; mob sayısı bu satırlardan sayılır."'));
    const co = x.cost || {}, k6 = $('#lv-k6');                // masraf (Genie, Magic Hammer, iksirler) ve net kazanç
    k6.style.display = co.on ? '' : 'none';
    if (co.on) {
      // Parti görünümünde masraf tahminidir: her üyenin senin kadar masraf yaptığı varsayılır (co.party = masrafın × üye sayısı)
      const pc = !mine() && co.party ? co.party : null, cc = pc || co;
      const net = cc.coin != null ? r.total - cc.coin : null;
      put(k6, '<button type="button" class="tile" data-act="costdlg" title="Masraf dökümü ve net kazanç' + (pc ? ' · parti masrafı tahminidir: senin masrafın × ' + fK(pc.k) + ' üye' + (pc.free && pc.free.length ? ' (' + pc.free.length + ' üye masraf yapmıyor sayılıyor)' : '') : '') + '"><div class="k">' + (pc ? 'Parti masrafı' : 'Masraf') + '</div><div class="v">≈ ' + fTL(cc.tl) + ' ₺' + (co.partial ? '<small> + iksir</small>' : '') + '</div><div class="s">' +
        (net != null && tlOn ? 'net ≈ <b class="' + (net >= 0 ? 'good' : 'bad') + '" style="font-weight:600">' + (net < 0 ? '−' : '') + fTL(Math.abs(tlOf(net))) + ' ₺</b>' : co.rows.map(q => q.label).join(' · ')) + (pc ? ' · ×' + fK(pc.k) : '') + ' ▾</div></button>');
    }
    // ---- ek bilgiler
    let h = '';
    if (mine() && x.gold_net != null) h += '<span class="pill"><span class="mut">Altın net</span><b class="' + (x.gold_net >= 0 ? 'good' : 'bad') + '">' + (x.gold_net >= 0 ? '+' : '−') + fCoin(Math.abs(x.gold_net)) + '</b></span>';
    // Coin sağlaması: mesaj kutusundan sayılan coin ile cüzdandaki coin artışı karşılaştırılır. 4.19: yalnızca ölçülürdü;
    // 4.21: satırı okunamayan coin cüzdandaki artıştan eklenir (rc.fix; rc.left = düzeltilmemiş kalan fark).
    const rc = x.recon;
    if (mine() && rc && rc.n > 0) {
      const fix = rc.fix || 0, rd = rc.left != null ? rc.left : (rc.shown != null ? rc.shown : rc.diff);   // shown: birkaç sn'dir değişmeyen fark
      const sgn = v => (v > 0 ? '+' : '−') + fCoin(Math.abs(v));
      const tip = 'Topladığın her coin cüzdanını aynı tutarda artırır. Envanter açıkken cüzdandaki coin artışı ' + fCoin(rc.wallet) + ', aynı sürede mesaj kutusundan sayılan coin ' + fCoin(rc.counted) + '.' +
        (rc.fixing === false ? ' Düzeltme kapalı: fark yalnızca ölçülür, sayım değişmez.' : ' Satırı okunamayan coin cüzdandaki artıştan eklenir' + (fix ? ': bu oturumda ' + fInt(rc.fix_n || 0) + ' kez, ' + fCoin(fix) + ' (o sırada drop satırları da kaçmış olabilir).' : '.')) +
        (rd > 0 ? ' Kalan +' + fCoin(rd) + ': henüz eklenmedi (satırı bekleniyor) ya da düzeltme öncesinden kalan fark.' : rd < 0 ? ' Kalan −' + fCoin(-rd) + ': satırı sayıldı ama cüzdanda karşılığı görülmedi; sayımdan düşülmez.' : '') +
        (rc.on ? '' : ' Şu an altın görünmüyor (envanter kapalı): sağlama bekliyor.');
      h += '<span class="pill" title="' + tip + '"><span class="mut">Coin sağlaması</span><b>' + (fix > 0 ? sgn(fix) + ' eklendi' + (rd ? ' · fark ' + sgn(rd) : '') : rd === 0 ? 'tam' : sgn(rd)) + '</b></span>';
    }
    const tv = mine() ? x.track_me : x.track_value;
    if (tv) h += '<span class="pill"><span class="mut">Kazanç dışı</span><b class="cyan">' + fCoin(tv) + '</b></span>';
    if (!mine() && x.est_on) h += '<span class="pill"><span class="mut">Diğer üyelerin coin’i tahminidir</span></span>';
    if (x.drops30) h += '<span class="pill"><span class="mut">Son 30 dk</span><b>' + x.drops30 + ' drop</b></span>';
    put($('#lv-meta'), h);
    $('#lv-meta').style.display = h ? '' : 'none';
    // ---- oturum hedefi
    if (s.goal > 0) {
      const pct = Math.min(100, r.total / s.goal * 100), done = r.total >= s.goal, left = s.goal - r.total;
      h = '<div style="display:flex;flex-wrap:wrap;align-items:center;gap:8px 12px;margin-bottom:8px"><span style="color:var(--gold);display:inline-flex">' + ic('target') + '</span><span class="ct">Oturum hedefi</span><div class="grow"></div><span class="mut num" style="font-size:13px"><b style="color:var(--fg);font-weight:600">' + fCoin(r.total) + '</b> / ' + fCoin(s.goal) +
        (tlOn ? ' <span>(' + fTL(tlOf(s.goal)) + ' ₺)</span>' : '') + ' · %' + Math.floor(pct) + ' · ' + (done ? '<b class="good">hedefe ulaşıldı</b>' : r.total_h > 0 ? 'bu hızla ~' + dur(left / r.total_h * 3600) : 'süre hesabı için bekleniyor') + '</span><button type="button" class="lnk" data-act="goal">Değiştir</button></div>' +
        '<div class="prog' + (done ? ' done' : '') + '"><i style="width:' + pct.toFixed(1) + '%"></i></div>';
    } else h = '<div style="display:flex;align-items:center;gap:10px"><span class="mut" style="display:inline-flex">' + ic('target') + '</span><span class="mut" style="font-size:13px">Oturum hedefi yok. Bir hedef belirlersen ilerleme ve kalan süre burada görünür.</span><div class="grow"></div><button type="button" class="lnk" data-act="goal">Hedef belirle</button></div>';
    put($('#lv-goal'), h);
    // ---- son droplar (akış)
    put($('#lv-fhead'), '<div class="ch"><div class="ct">Son droplar</div><div class="seg sm" role="group" aria-label="Akışta gösterilecekler">' +
      FEED_TABS.map(([k, t]) => '<button data-act="ffilter" data-v="' + k + '" class="' + (fFilter === k ? 'on' : '') + '">' + (k === 'valuable' ? '<span class="star">◆</span> ' : '') + t + '</button>').join('') + '</div><div class="grow"></div><a href="#/droplar" style="font-size:13px">Kişiye göre tablo</a></div>');
    const groups = feedGroups(fFilter).slice(0, 70), allVal = feedGroups('valuable');
    let sum = '';
    if (fFilter === 'valuable' && allVal.length) {
      const tot = allVal.reduce((a, f) => a + f.value, 0);
      sum = '<div class="fsum"><span><b class="gold">' + allVal.length + '</b> değerli drop</span><span>toplam <b>' + fCoin(tot) + '</b>' + (tlOn && tot ? ' <span class="mut">≈ ' + fTL(tlOf(tot)) + ' ₺</span>' : '') + '</span><span>sonuncusu <b>' + ago(allVal[0].ts) + '</b></span>' +
        '<span class="mut">' + (mine() ? 'yalnızca senin aldıkların' : 'bütün parti') + '</span></div>';
    }
    put($('#lv-fsum'), sum);
    put($('#lv-fcols'), groups.length ? '<div class="it fcols' + (mine() ? ' nowho' : '') + '"><span class="t">Saat</span><span class="nm">Drop</span><span class="who">Kim</span><span class="q">Adet</span><span class="val">Değer</span>' + (tlOn ? '<span class="tl">TL</span>' : '') + '</div>' : '');
    const fd = $('#lv-feed');
    fd.classList.toggle('nowho', mine());
    DROPS.clear();
    keyed(fd, groups.map(f => {
      const key = f.kind + '|' + f.who + '|' + f.label + '|' + f.first;
      if (f.kind !== 'coin') DROPS.set(key, f);
      return { key, cls: 'it k-' + f.kind + (f.kind === 'coin' ? '' : ' clk'), h: feedRowHtml(f, tlOn, fFilter === 'valuable'), data: f.kind === 'coin' ? {} : { act: 'drop', v: key } };
    }), fFilter + '|' + scope);
    put($('#lv-fempty'), groups.length ? '' : '<div class="empty">' + (fFilter === 'valuable' ? 'Bu oturumda henüz değerli drop yok. Eşyalar sayfasında “Değerli” işaretli bir eşya düşünce burada görünür.' : fFilter === 'items' ? 'Henüz eşya dropu yok.' : 'Henüz drop yok. Coin ve eşya satırları okundukça burada akar.') + '</div>');
    // ---- değerli droplar (zaman çizgisi)
    h = '<div style="display:flex;align-items:baseline;gap:10px;margin-bottom:8px"><span class="ct">Değerli droplar</span><div class="grow"></div><span class="mut" style="font-size:13px">' + (allVal.length ? allVal.length + ' adet · sonuncusu ' + ago(allVal[0].ts) : '') + '</span></div>';
    if (allVal.length) {
      h += valueLineSvg(allVal, x);
      for (const f of allVal.slice(0, 3)) h += '<div class="vl"><span class="t">' + f.t.slice(0, 5) + '</span><span class="nm">' + esc(f.item) + (mine() ? '' : ' <span class="mut">· ' + esc(f.who) + '</span>') + '</span><b class="gold num">' + (f.value ? fCoin(f.value) : '—') + '</b>' + (tlOn && f.value ? '<span class="mut num">' + fTL(tlOf(f.value)) + ' ₺</span>' : '') + '</div>';
      if (allVal.length > 3) h += '<div class="vl"><button type="button" class="lnk" data-act="ffilter" data-v="valuable">Hepsini göster (' + allVal.length + ')</button></div>';
    } else h += '<div class="mut" style="font-size:13px">Henüz değerli drop yok. Düşünce zaman çizgisinde işaretlenir.</div>';
    put($('#lv-val'), h);
    // ---- kazanç eğilimi
    const tr = trendPoints(x), avg = mine() && x.bench && x.bench.avg ? x.bench.avg : 0;
    h = '<div style="display:flex;align-items:baseline;gap:10px;margin-bottom:6px"><span class="ct">Kazanç eğilimi</span><div class="grow"></div><span class="mut" style="font-size:13px">' +
      (x.bench && mine() ? (x.bench.pct == null ? 'spot ort. ~' + fCoin(x.bench.avg) + '/sa' : 'spot ortalamasının <b class="' + (x.bench.pct >= 0 ? 'good' : 'bad') + '">%' + Math.abs(x.bench.pct) + (x.bench.pct >= 0 ? ' üstünde' : ' altında') + '</b>') : '10 dk’lık dilimler') + '</span></div>';
    if (tr.pts.length >= 2) h += trendSvg(tr.pts, tr.per, avg) + (avg ? '<div class="mut" style="font-size:12px;margin-top:2px">Kesik çizgi: bu spotun geçmiş ortalaması (~' + fCoin(avg) + '/sa, ' + x.bench.n + ' oturum)</div>' : '');
    else h += '<div class="mut" style="font-size:13px">Eğilim çizgisi ilk 15 dakikadan sonra çizilir' + (r.total_h ? '; şu anki hız ~' + fCoin(r.total_h) + '/sa.' : '.') + '</div>';
    const hall = x.hourly && x.hourly[mine() ? 'me' : 'party'] || [];
    if (hall.length > 1 || (hall.length === 1 && hall[0][0] + hall[0][1] > 0)) { const off = Math.max(0, hall.length - 6); h += '<div class="hrs">' + hall.slice(-6).map((a, i) => '<span>' + (off + i + 1) + '. sa <b>' + fCoin(a[0] + a[1]) + '</b></span>').join('') + '</div>'; }
    put($('#lv-trend'), h);
    // ---- durum şeridi
    const dead = st.dead, con = st.game ? ['Oyun kapalı', 'bad'] : st.frozen ? ['Oyun dondu', 'bad'] : st.dc ? ['Bağlantı koptu', 'bad'] : ['Bağlı', 'good'];
    // karakter adı: kendiliğinden bulunur (sol üstteki ad satırı); kaynağı ipucunda yazar, doğrulanmadıysa '?' görünür
    const srcT = { ekran: 'ekranın sol üstünden okundu', drop: 'sol üstteki ad okunamadı; drop satırlarından anlaşıldı', '': 'henüz okunamadı' }[x.main_src || ''] || 'henüz doğrulanmadı';
    h = '<span class="si" title="Karakterin: ' + esc(x.main) + ' · ' + srcT + '"><span class="' + (dead || st.selfhp ? 'bad' : 'mut') + '" style="display:inline-flex">' + ic('heart') + '</span><b>' + esc(x.main) + '</b>' + (x.main_src === 'ekran' || !s.running ? '' : '<span class="mut" style="margin-left:-4px">?</span>') + (dead ? '<b class="bad">Karakter öldü</b>' : me.seen ? 'Can <b class="' + (st.selfhp ? 'bad' : '') + '">%' + (me.hp || 0) + '</b><span class="mb"><i style="width:' + (me.hp || 0) + '%;background:var(--red)"></i></span> Mana <b>%' + (me.mp || 0) + '</b><span class="mb"><i style="width:' + (me.mp || 0) + '%;background:var(--cyan)"></i></span>' : '<span class="mut">Can/mana okunmuyor</span>') + '</span>';
    h += '<span class="si"><span class="mut" style="display:inline-flex">' + ic('users') + '</span>Parti <b>' + (x.solo ? 'solo' : (x.party_now == null ? '…' : x.party_now + (x.ref ? ' / ' + x.ref : ''))) + '</b>' +
      (x.party_hp.length ? '<span class="pm">' + x.party_hp.map(m => '<i class="' + (m.low ? 'low' : '') + '" title="' + esc(m.name) + ' %' + m.pct + '"><b style="height:' + m.pct + '%"></b></i>').join('') + '</span>' : '') +
      x.party_hp.filter(m => m.low).map(m => '<b class="warn">' + esc(m.name) + ' %' + m.pct + '</b>').join(' ') + '</span>';
    // 5.0: 'pencere kapalı' = oyunda envanter penceresi açık değil (takip kapalı değil): AFK farmda Genie kapatır; sayım sürer
    const inv = x.inv || {}, invShut = x.inv_on && inv.checked && !inv.visible;
    h += '<span class="si"' + (invShut ? ' title="Oyunda envanter penceresi kapalı (Genie, Transformation Scroll basınca kapatır). Coin ve drop mesaj kutusundan sayılmaya devam eder; altın neti, sağlama ve doluluk pencere yeniden açılınca izlenir."' : '') + '><span class="' + (st.inv ? 'bad' : 'mut') + '" style="display:inline-flex">' + ic('box') + '</span>Envanter <b class="' + (st.inv ? 'bad' : '') + '">' + (!x.inv_on ? 'izlenmiyor' : inv.seen && inv.visible ? inv.used + ' / ' + inv.total : '—') + '</b>' +
      (x.inv_on && inv.seen && inv.visible && inv.eta ? '<span class="mut">~' + Math.max(1, Math.round(inv.eta / 60)) + ' dk sonra dolar</span>' : invShut ? '<span class="mut">pencere kapalı · altın izlenemiyor</span>' : '') + '</span>';
    h += '<span class="si"><span class="' + (con[1] === 'bad' ? 'bad' : 'mut') + '" style="display:inline-flex">' + ic('link') + '</span><b class="' + con[1] + '">' + con[0] + '</b>' +
      (x.genie_on ? '<span class="mut">· Genie ' + (!x.genie || x.genie.running == null ? 'bilinmiyor' : x.genie.running ? 'açık' : '<b class="bad">kapalı</b>') + '</span>' : '') + '</span>';
    // mesaj kutusu izlenemiyorsa (ya da bu oturumda bir süre izlenemediyse) burada görünür; sağlıklı oturumda satır çıkmaz
    const rb = x.read_bad || 0, rbt = rb >= 90 ? Math.round(rb / 60) + ' dk' : rb + ' sn';
    if (st.read && x.read_rec) h += '<span class="si" title="Okuma yeniden başladı: kutu kayıyor ve satırlar eşleşiyor. Böyle sürerse uyarı bir dakika içinde kendiliğinden kalkar."><span class="warn" style="display:inline-flex">' + ic('msg') + '</span><b class="warn">Mesaj kutusu yeniden okunuyor</b><span class="mut">uyarı birazdan kalkar</span></span>';
    else if (st.read) h += '<span class="si" title="Kutu çok küçük, üstü bir pencereyle örtülü ya da elle kaydırılıyor. Kutuyu kayıtlı bölgeyi dolduracak kadar büyüt (en az 14-16 satır) ve üstünü açık tut."><span class="bad" style="display:inline-flex">' + ic('msg') + '</span><b class="bad">Mesaj kutusu izlenemiyor</b><span class="mut">drop ve coin kaçıyor · kutuyu büyüt, üstünü açık tut</span></span>';
    else if (x.read_slow) h += '<span class="si" title="Okuyucu kutuyu bir önceki kareyle eşleştiremedi; o an görünen yeni satırlar (drop dahil) sayılmadı. Coin, envanter açıksa cüzdandan tamamlanır. Kutunun üstü açık mı, bölge kutuya oturuyor mu: Kurulum → Otomatik bul. Sürerse nedeni Raporlar\\teshis_hizalama klasöründeki kayıtlardan görülür."><span class="warn" style="display:inline-flex">' + ic('msg') + '</span>Mesaj kutusu <b class="warn">son 1 saatte ' + x.read_slow + ' kez okunamadı</b></span>';
    else if (rb) h += '<span class="si" title="Bu sürede gelen drop ve coin satırları kaçmış olabilir. Saatleri Olaylar sekmesinde."><span class="mut" style="display:inline-flex">' + ic('msg') + '</span>Mesaj kutusu <b class="warn">~' + rbt + ' izlenemedi</b></span>';
    h += '<div class="grow"></div><button type="button" class="lnk" data-act="detail">' + (detail ? 'Ayrıntıyı gizle' : 'Ayrıntı') + '</button>';
    put($('#lv-status'), h);
    // ---- ayrıntı kartları (istenirse): karakter, parti üyeleri, envanter ızgarası
    h = '';
    if (detail) {
      const hpTxt = me.cur != null && me.max ? me.cur + ' / ' + me.max : (me.hp != null ? '%' + me.hp : '—');
      h = '<div class="row" style="margin-top:12px;align-items:stretch"><div class="card" style="flex:1 1 260px"><div style="display:flex;align-items:baseline;gap:8px;margin-bottom:10px"><span class="ct">' + esc(x.main) + '</span><div class="grow"></div><b class="' + (dead ? 'bad' : (st.selfhp ? 'warn' : 'good')) + '" style="font-size:12.5px">' + (dead ? 'Öldü' : (st.selfhp ? 'Can düşük' : 'Hayatta')) + '</b></div>';
      if (me.seen) h += '<div style="display:flex;justify-content:space-between;font-size:12.5px" class="mut"><span>Can</span><span class="num" style="color:var(--fg)">' + hpTxt + '</span></div><div class="bar hp" style="margin:3px 0 10px"><i style="width:' + (me.hp || 0) + '%"></i></div>' +
        '<div style="display:flex;justify-content:space-between;font-size:12.5px" class="mut"><span>Mana</span><span class="num" style="color:var(--fg)">%' + (me.mp || 0) + '</span></div><div class="bar mp" style="margin-top:3px"><i style="width:' + (me.mp || 0) + '%"></i></div>';
      else h += '<div class="mut" style="font-size:13px">Can/mana barları okunmuyor (Kurulum → Otomatik bul).</div>';
      h += '</div><div class="card" style="flex:1 1 260px"><div style="display:flex;justify-content:space-between;align-items:baseline;margin-bottom:10px"><span class="ct">Parti</span><span class="mut">' + (x.solo ? 'solo' : (x.party_now == null ? '…' : x.party_now + (x.ref ? ' / ' + x.ref : ''))) + '</span></div>';
      if (x.party_hp.length) for (const m of x.party_hp) h += barRow(esc(m.name) + (m.me || m.name === x.main ? ' <span class="mut">(sen)</span>' : ''), '%' + m.pct, m.pct, m.low ? 'var(--amber)' : 'var(--red)');
      else h += '<div class="mut" style="font-size:13px">' + (x.solo ? 'Partide değilsin.' : 'Parti paneli okunuyor…') + '</div>';
      h += '</div><div class="card" style="flex:1 1 260px"><div style="display:flex;justify-content:space-between;align-items:baseline;margin-bottom:10px"><span class="ct">Envanter</span><span class="mut">' + (inv.seen && inv.visible ? inv.used + ' / ' + inv.total : '—') + '</span></div>';
      if (!x.inv_on) h += '<div class="mut" style="font-size:13px">Envanter takibi kapalı.</div>';
      else if (inv.seen && inv.visible) {
        h += '<div class="inv"' + (+inv.cols > 0 && +inv.cols !== 7 ? ' style="grid-template-columns:repeat(' + (+inv.cols) + ',minmax(0,1fr))"' : '') + '>';
        // 5.2: gerçek düzen (hangi slot dolu) ve slotun köşesindeki + seviye; bilgi yoksa eskisi gibi yalnızca sayı
        const cells = inv.cells && inv.cells.length === inv.total ? inv.cells : null, lvs = inv.lv || [];
        for (let i = 0; i < inv.total; i++) h += '<i class="' + ((cells ? cells[i] : i < inv.used) ? 'f' : '') + '">' + (cells && cells[i] && lvs[i] != null ? '+' + lvs[i] : '') + '</i>';
        h += '</div><div class="mut" style="font-size:12.5px;margin-top:10px">' + (inv.total - inv.used) + ' boş slot' + (inv.eta ? ' · bu hızla ~' + Math.max(1, Math.round(inv.eta / 60)) + ' dk sonra dolar' : '') + '</div>';
      } else h += '<div class="mut" style="font-size:13px">' + (inv.seen ? 'Envanter penceresi kapalı; açılınca okunur.' : 'Envanter penceresini oyunda açık tut.') + '</div>';
      h += '</div></div>';
    }
    put($('#lv-detail'), h);
  }
};

const fK = k => String(Math.round(k * 10) / 10).replace('.', ',');      // üye sayısı çarpanı: 5,8
const cfLock = {};      // Masraf penceresi: tıklanan 'masraf yapıyor' kutusu, yeni durum gelene kadar (kısa süre) tıklandığı gibi gösterilir
// Masraf dökümü ve net kazanç (Canlı sayfasındaki Masraf karosu)
function costDialog() {
  modal('<h2>Masraf ve net kazanç</h2><div id="co-body"></div><div id="co-mem"></div><div id="co-note"></div><div style="display:flex;flex-wrap:wrap;gap:8px;margin-top:16px"><button class="btn gold" data-act="close">Tamam</button><div class="grow"></div><button class="btn ghost" data-act="goto" data-v="ayarlar">Masraf ayarları</button></div>', true);
  MODAL_UPD = () => {
    const el = $('#co-body'), x = S.s, co = x && x.cost;
    if (!el) return;
    if (!co || !co.on) { put($('#co-mem'), ''); put($('#co-note'), ''); return put(el, '<p class="mut">Masraf hesabı kapalı (Ayarlar → Masraf).</p>'); }
    const r = x.rates[mine() ? 'me' : 'party'], tlOn = tlOf(1) != null;
    const pc = !mine() && co.party ? co.party : null, cc = pc || co;      // parti görünümü: tahmini parti masrafı
    let h = '<table class="t"><thead><tr><th>Kalem</th><th class="r">Miktar</th><th class="r">Birim</th><th class="r">Coin</th><th class="r">TL</th></tr></thead><tbody>';
    for (const q of co.rows) h += '<tr><td>' + q.label + (q.items ? '<div class="mut" style="font-size:12px">' + Object.entries(q.items).map(([n, c]) => esc(n) + ' ×' + c).join(', ') + '</div>' : '') + (q.noprice && q.noprice.length ? '<div class="warn" style="font-size:12px">fiyatı yok: ' + q.noprice.map(esc).join(', ') + ' (Eşyalar’da birim fiyat ver)</div>' : '') + '</td><td class="r num">' + (q.k === 'genie' ? hms(q.n) : fInt(q.n) + ' adet') +
      '</td><td class="r num mut">' + (q.unit != null ? fTL(q.unit) + ' ₺' + (q.k === 'genie' ? '/sa' : '') : '') + '</td><td class="r num mut">' + (q.coin != null ? fCoin(q.coin) : '') + '</td><td class="r num">' + (q.tl != null ? fTL(q.tl) + ' ₺' : '—') + '</td></tr>';
    h += '<tr class="who"><td>' + (pc ? 'Senin masrafın' : 'Toplam masraf') + (co.chars ? ' <span class="mut" style="font-weight:400">(sen + ' + co.chars.names.map(esc).join(', ') + ')</span>' : '') + '</td><td class="r num mut">' + (co.chars ? '× ' + fK(co.chars.k) + ' karakter' : '') + '</td><td></td><td class="r num">' + (co.coin != null ? fCoin(co.coin) : '') + '</td><td class="r num">≈ ' + fTL(co.tl) + ' ₺' + (co.partial ? ' + iksir' : '') + '</td></tr>';
    if (pc) h += '<tr class="who"><td>Parti masrafı <span class="mut" style="font-weight:400">(tahmini)</span></td><td class="r num mut">× ' + fK(pc.k) + ' üye</td><td></td><td class="r num">' + (pc.coin != null ? fCoin(pc.coin) : '') + '</td><td class="r num">≈ ' + fTL(pc.tl) + ' ₺' + (co.partial ? ' + iksir' : '') + '</td></tr>';
    h += '<tr><td>' + (mine() ? 'Tahmini kazancın' : 'Partinin kazancı') + '</td><td></td><td></td><td class="r num">' + fCoin(r.total) + '</td><td class="r num">' + (tlOn ? '≈ ' + fTL(tlOf(r.total)) + ' ₺' : '—') + '</td></tr>';
    if (cc.coin != null) { const net = r.total - cc.coin; h += '<tr class="who"><td>Net kazanç</td><td></td><td></td><td class="r num ' + (net >= 0 ? 'good' : 'bad') + '">' + (net < 0 ? '−' : '') + fCoin(Math.abs(net)) + '</td><td class="r num ' + (net >= 0 ? 'good' : 'bad') + '">' + (tlOn ? (net < 0 ? '−' : '') + '≈ ' + fTL(Math.abs(tlOf(net))) + ' ₺' : '—') + '</td></tr>'; }
    h += '</tbody></table>';
    put(el, h);
    // 5.1: üye üye 'masraf yapıyor' işareti (kaldırılan üye parti masrafına katılmaz). Tablo her turda yeniden yazılır
    // (süre ilerler); kutular AYRI bir kapta durur ve yalnızca liste değişince yazılır: yoksa tıklama, tam o anda
    // yenilenen kutuya denk gelip kaybolabilirdi.
    let mh = '';
    const mem = co.members || [];
    if (mem.length && (pc || mem.some(m => m.alt))) {      // ('Ben' görünümünde yalnızca ikinci karakterin varsa: masrafı sana yazılır)
      mh = '<div style="margin-top:14px"><div style="font-weight:600;font-size:13px">Masraf yapan üyeler</div><div style="display:flex;flex-wrap:wrap;gap:6px 18px;margin-top:8px">' +
        mem.filter(m => pc || m.alt).map(m => { const lk = cfLock[m.name], fr = lk && lk.t > Date.now() ? lk.v : m.free; return '<label style="display:flex;align-items:center;gap:7px;font-size:13px"><input type="checkbox" data-act="costfree" data-v="' + esc(m.name) + '"' + (fr ? '' : ' checked') + '> ' + esc(m.name) + (m.alt ? ' <span class="mut">(senin karakterin)</span>' : '') + (m.here ? '' : ' <span class="mut">(ayrıldı)</span>') + '</label>'; }).join('') +
        '</div><div class="mut" style="font-size:12.5px;margin-top:8px">İşaretini kaldırdığın üye masraf yapmıyor sayılır (örneğin yalnızca drop’a ortak olan ikinci karakterin) ve parti masrafına katılmaz. Yalnızca bu oturum için geçerlidir.' + (mem.some(m => m.alt) ? ' “Senin karakterin” olan üyenin masrafı senin masrafına eklenir; masraf yapmıyorsa işaretini kaldır.' : '') + (pc && pc.unnamed ? ' Adı henüz okunamayan üyeler masraflı sayılır.' : '') + '</div></div>';
    }
    put($('#co-mem'), mh);
    h = '<p class="mut" style="font-size:12.5px;margin:12px 0 0">Genie masrafı takip süresinden hesaplanır. Magic Hammer ve iksirler mesaj kutusundaki “Using …” satırlarından sayılır. Bilinen iksirler (Water of …, Potion of …) kendiliğinden sayılır; masrafa girmesi için Eşyalar’da birim fiyat ver. Başka bir iksir için Eşyalar’da <b>Kullanım</b>: “Can potu / Mana potu” seç.' +
      (mine() ? '' : pc ? ' <b>Parti masrafı tahminidir:</b> oyun diğer üyelerin harcamasını göstermez; coin tahminindeki gibi her üyenin senin kadar masraf yaptığı varsayılır (senin masrafın × masraf yapan üye sayısı). Ayarlar → Masraf’tan kapatılabilir.' : ' Parti görünümünde yalnızca senin masrafın düşülür.') + (tlOn ? '' : ' <span class="warn">GB fiyatı olmadığı için coin ↔ TL çevrilemiyor; TL karosundan elle fiyat girebilirsin.</span>') + '</p>';
    put($('#co-note'), h);
  };
  delete html['co-body']; delete html['co-mem']; delete html['co-note'];
  MODAL_UPD();
}

// İkinci Telegram hesabına giriş: Telegram'ın gönderdiği kod, sonra (varsa) iki adımlı doğrulama şifresi
function ubStep(u) {
  if (!u) return;
  if (u.state === 'bagli') { closeModal(); toast('İkinci hesap bağlandı: ' + (u.me || '')); return; }
  const pw = u.state === 'sifre';
  if (u.state !== 'kod' && !pw) { closeModal(); toast(u.label || 'Giriş yapılamadı', true); return; }
  modal('<h2>' + (pw ? 'İki adımlı doğrulama şifresi' : 'Giriş kodu') + '</h2><p class="mut" style="margin:0 0 12px">' + esc(u.label) +
    (pw ? '' : ' Kod, ikinci hesabın açık olduğu telefondaki Telegram’a gelir. Kodu başka bir Telegram sohbetine yazma; yalnızca buraya gir.') + '</p>' +
    '<input class="in" id="ub-in" style="width:100%"' + (pw ? ' type="password" placeholder="Şifre"' : ' inputmode="numeric" placeholder="örn. 12345"') + ' aria-label="' + (pw ? 'Şifre' : 'Giriş kodu') + '">' +
    '<div style="display:flex;gap:8px;margin-top:16px"><button class="btn gold" id="ub-ok">Gönder</button><button class="btn ghost" data-act="close">Vazgeç</button></div>');
  const send = async () => { const v = $('#ub-in').value; if (!v) return; $('#ub-ok').disabled = true; const r = await act(pw ? 'ub_pass' : 'ub_code', { v }); if (r) ubStep(r.ub); else if ($('#ub-ok')) $('#ub-ok').disabled = false; };
  $('#ub-ok').onclick = send;
  $('#ub-in').onkeydown = e => { if (e.key === 'Enter') send(); };
  $('#ub-in').focus();
}

// Oturum hedefi (Canlı sayfasındaki hedef kartı)
function goalDialog() {
  const cur = S.goal || 0;
  modal('<h2>Oturum hedefi</h2><p class="mut" style="margin:0 0 12px">Bu oturumda ulaşmak istediğin kazanç. Canlı sayfasında ilerleme çubuğu ve “bu hızla ne kadar kaldı” tahmini görünür; hedefe ulaşınca bir kez haber verilir (Telegram bağlıysa oraya da).</p>' +
    '<label class="lbl" for="g-v">Hedef (coin)</label><input class="in" id="g-v" style="width:100%;margin-top:4px" placeholder="20m · 1.5m · 500k" value="' + (cur ? esc(fCoin(cur)) : '') + '">' +
    '<div class="mut" style="font-size:12.5px;margin-top:6px" id="g-tl"></div>' +
    '<div style="display:flex;flex-wrap:wrap;gap:8px;margin-top:16px"><button class="btn gold" id="g-ok">Kaydet</button>' + (cur ? '<button class="btn ghost" id="g-del">Hedefi kaldır</button>' : '') + '<button class="btn ghost" data-act="close">Vazgeç</button></div>');
  const save = async v => { const r = await act('goal', { v }); if (r) { closeModal(); toast(r.goal ? 'Hedef: ' + fCoin(r.goal) : 'Hedef kaldırıldı'); } };
  $('#g-ok').onclick = () => save($('#g-v').value.trim());
  $('#g-v').onkeydown = e => { if (e.key === 'Enter') save($('#g-v').value.trim()); };
  if ($('#g-del')) $('#g-del').onclick = () => save('0');
  $('#g-v').select();
}

// GB fiyatı (Canlı sayfasındaki TL karosu): coin tutarlarının TL karşılığı elle girilen GB fiyatıyla hesaplanır
function gbDialog() {
  modal('<h2>GB fiyatı (TL)</h2><p class="mut" style="margin:0 0 12px">Coin tutarlarının TL karşılığı bu fiyatla hesaplanır: 1 GB = ' + fInt(S.gb.coin || 0) + ' coin.</p>' +
    '<label class="lbl" for="gb-man">1 GB kaç TL</label><div style="display:flex;gap:8px;margin-top:4px"><input class="in" id="gb-man" style="flex:1" placeholder="örn. 2200 (boş = TL gösterme)" inputmode="decimal"><button class="btn gold" id="gb-manset">Kaydet</button></div>' +
    '<p class="mut" style="font-size:12px;margin:10px 0 0">GB’yi satsan eline geçecek fiyatı yaz. “1 GB kaç coin” Ayarlar → Fiyatlar bölümünde.</p>' +
    '<div style="display:flex;flex-wrap:wrap;gap:8px;margin-top:16px"><button class="btn ghost" data-act="close">Kapat</button><div class="grow"></div><button class="btn ghost" data-act="goto" data-v="ayarlar">Ayarlar</button></div>');
  $('#gb-man').value = S.gb.manual || '';
  const setMan = async () => { const r = await act('gb_manual', { v: $('#gb-man').value.trim() }); if (r) { toast(r.manual ? 'GB fiyatı: ' + r.manual + ' ₺' : 'GB fiyatı kaldırıldı'); closeModal(); } };
  $('#gb-manset').onclick = setMan;
  $('#gb-man').onkeydown = e => { if (e.key === 'Enter') setMan(); };
  $('#gb-man').focus();
}

// ------------------------------------------------------------------ Drop'lar
let dFilter = 'all', dSearch = '';
PAGES.droplar = {
  enter(el) {
    el.innerHTML = '<div class="tiles" id="dp-tiles"></div><div class="g2"><div class="card flush"><div class="ch"><div id="dchips" style="display:flex;flex-wrap:wrap;gap:6px"></div><div class="grow"></div>' +
      '<input class="in" id="dsearch" placeholder="Eşya veya kişi ara" style="width:150px" aria-label="Ara"><span id="dscope"></span></div><div id="dtable"></div></div>' +
      '<div class="col"><div class="card" id="dp-top"></div><div class="card" id="dp-rate"></div><div class="card" id="dp-who"></div></div></div>' +
      '<p class="hint">Sütun başlığına tıkla: tabloyu o sütuna göre sırala. Bir eşyaya tıkla: fiyat ver, türünü seç (Değerli · Kazanç dışı · Değersiz) ya da yanlış okunmuş adı doğru eşyaya bağla. Kişi adına tıkla: başka bir kişiyle birleştir.</p>';
    $('#dsearch').value = dSearch;
    $('#dsearch').oninput = e => { dSearch = e.target.value; this.update(); };
    fresh('dp-'); delete html.dchips; delete html.dtable; delete html.dscope;
  },
  update() {
    if (!$('#dtable')) return;
    put($('#dscope'), scopeSeg());
    const x = S.s, tlOn = tlOf(1) != null, cnt = { all: 0, valuable: 0, normal: 0, track: 0, unknown: 0 }, val = { all: 0, valuable: 0 }, q = dSearch.trim().toLowerCase();
    for (const p of people()) for (const r of p.rows) if (r.kind !== 'coin') {
      cnt.all += +r.n || 0; cnt[r.kind] = (cnt[r.kind] || 0) + (+r.n || 0);
      if (r.kind !== 'track') val.all += r.value || 0;
      if (r.kind === 'valuable') val.valuable += r.value || 0;
    }
    const rt = x ? x.rates[mine() ? 'me' : 'party'] : null;
    put($('#dp-tiles'), tile('Toplam drop', fInt(cnt.all), x && x.drops30 ? 'son 30 dk: ' + x.drops30 : (mine() ? 'senin aldıkların' : 'bütün parti')) +
      tile('Değerli', fInt(cnt.valuable), val.valuable ? fCoin(val.valuable) + (tlOn ? ' · ' + tlTxt(val.valuable) : '') : 'değerli işaretli eşyalar') +
      tile('Drop değeri', fCoin(val.all), tlOn && val.all ? tlTxt(val.all) : 'adet × birim fiyat', 'main') +
      tile('Coin', rt ? fCoin(rt.coin) : '—', x && x.mobs && x.mobs.n ? fInt(x.mobs.n) + ' mob' : 'yerden toplanan') +
      tile('Tanınmayan', fInt(cnt.unknown), cnt.unknown ? 'tıklayıp listeye ekle' : 'hepsi listede'));
    put($('#dchips'), [['all', 'Tümü'], ['valuable', 'Değerli'], ['normal', 'Normal'], ['track', 'Kazanç dışı'], ['unknown', 'Tanınmayan']].map(([k, t]) =>
      '<button class="chip' + (dFilter === k ? ' on' : '') + '" data-act="dfilter" data-v="' + k + '">' + t + ' <b>' + (cnt[k] || 0) + '</b></button>').join(''));
    const sk = dSort.slice(0, -1), th = (k, t, r, ok) => '<th class="srt' + (r ? ' r' : '') + (sk === k && !ok ? ' on' : '') + '" data-act="dsort" data-v="' + k + '" title="Bu sütuna göre sırala (bir daha tıkla: ters sıra; üçüncüde uygulamanın sırası)">' +
      t + (sk === k && !ok ? ' <span class="ar">' + (dSort.slice(-1) === '+' ? '▲' : '▼') + '</span>' : '') + '</th>';
    let h = '<table class="t"><thead><tr>' + th('label', 'Karakter / drop') + th('n', 'Adet', 1) + th('price', 'Birim', 1) + th('value', 'Toplam', 1) + (tlOn ? th('value', 'TL', 1, 1) : '') + '</tr></thead><tbody>';
    let any = false;
    for (const p of dOrder(people(), true)) {
      const rows = dOrder(p.rows).filter(r => (r.kind === 'coin' ? dFilter === 'all' && !q : (dFilter === 'all' || r.kind === dFilter) && (!q || r.label.toLowerCase().includes(q) || p.who.toLowerCase().includes(q))));
      if (!rows.length && (dFilter !== 'all' || q)) continue;
      any = true;
      h += '<tr class="who clk" data-act="person" data-v="' + esc(p.who) + '"><td>' + esc(p.who) + (p.me ? ' <span class="mut" style="font-weight:400">(sen)</span>' : '') + '</td><td class="r mut" style="font-weight:400">' + (p.total ? p.total + ' eşya' : '') + '</td><td></td><td class="r num gold">' + (p.value ? fCoin(p.value) : '') + '</td>' +
        (tlOn ? '<td class="r num mut" style="font-weight:400">' + (p.value ? fTL(tlOf(p.value)) : '') + '</td>' : '') + '</tr>';
      for (const r of rows) {
        const coin = r.kind === 'coin';
        h += '<tr class="' + (coin ? '' : 'clk') + '"' + (coin ? '' : ' data-act="item" data-v="' + esc(r.label) + '"') + '><td style="padding-left:30px">' + esc(r.label) +
          (r.kind === 'valuable' || r.kind === 'track' || r.kind === 'unknown' ? ' <span class="tag ' + r.kind + '">' + KIND[r.kind] + '</span>' : '') + '</td><td class="r num">' + (coin ? '' : esc(r.n)) + '</td><td class="r num mut">' + (r.price ? fCoin(r.price) : (coin ? '' : '—')) +
          '</td><td class="r num"' + (r.kind === 'track' ? ' style="color:var(--cyan)" title="Kazanca katılmaz"' : '') + '>' + (r.value ? fCoin(r.value) : '') + '</td>' + (tlOn ? '<td class="r num mut">' + (r.value ? fTL(tlOf(r.value)) : '') + '</td>' : '') + '</tr>';
      }
    }
    h += '</tbody></table>';
    put($('#dtable'), any ? h : '<div class="empty">' + (S.s ? 'Bu filtrede drop yok.' : 'Takip başlayınca droplar burada kişi kişi listelenir.') + '</div>');
    // sağ sütun: en çok kazandıran eşyalar + kişilere göre dağılım
    const top = topItems(8), tmx = top.length ? top[0][1].v : 1;
    h = '<div class="ct">En çok kazandıran</div>';
    if (!top.length) h += '<div class="mut" style="font-size:13px">Fiyatı olan drop düşünce burada sıralanır.</div>';
    for (const [n, o] of top) h += barRow(esc(n), o.n + ' adet · <b style="color:var(--fg);font-weight:600">' + fCoin(o.v) + '</b>' + (tlOn ? ' · ' + fTL(tlOf(o.v)) + ' ₺' : ''), o.v / tmx * 100);
    put($('#dp-top'), h);
    const mobs = x && x.mobs ? x.mobs.n : 0, dr = dropRates(12), dmx = dr.reduce((a, e) => Math.max(a, e[1].n), 1);
    h = '<div class="ct">Düşme oranı' + (mobs ? ' <span class="mut" style="font-weight:400">· ' + fInt(mobs) + ' mob</span>' : '') + '</div>';
    if (!mobs || !dr.length) h += '<div class="mut" style="font-size:13px">Mob kesilip drop düştükçe her eşyanın kaç mobda bir düştüğü burada görünür.</div>';
    else for (const [n, o] of dr) h += barRow(esc(n) + (o.val ? ' <span class="tag valuable">' + KIND.valuable + '</span>' : ''), o.n + ' adet · <b style="color:var(--fg);font-weight:600">' + perMob(mobs, o.n) + '</b>', o.n / dmx * 100, 'var(--line2)');
    put($('#dp-rate'), h);
    const ppl = ITEMS.filter(p => p.value > 0).sort((a, b) => b.value - a.value), pmx = ppl.length ? ppl[0].value : 1, ptot = ppl.reduce((a, p) => a + p.value, 0) || 1;
    h = '<div class="ct">Kişilere göre</div>';
    if (!ppl.length) h += '<div class="mut" style="font-size:13px">Henüz kazanç yok.</div>';
    for (const p of ppl) h += barRow(esc(p.who) + (p.me ? ' <span class="mut">(sen)</span>' : ''), '%' + Math.round(p.value / ptot * 100) + ' · <b style="color:var(--fg);font-weight:600">' + fCoin(p.value) + '</b>', p.value / pmx * 100, p.me ? 'var(--gold)' : 'var(--line2)');
    if (ppl.length && S.s && S.s.est_on) h += '<div class="mut" style="font-size:12px">Diğer üyelerin coin’i tahminidir.</div>';
    put($('#dp-who'), h);
  }
};
// Bir dropun + seviyesi (Canlı > Son droplar satırına tıklayınca). Oyunun mesajında seviye yazmadığı için her drop +1
// sayılır; farklıysa burada işaretlenir ve o drop 'Ad (+N)' olarak, o seviyenin fiyatıyla sayılır.
function dropDialog(key) {
  const g = DROPS.get(key);
  if (!g) return;
  if (g.kind === 'unknown') return itemDialog(g.label);      // listede olmayan ad: önce listeye eklenir
  get('/api/items').then(list => {
    const m = GRADE.exec(g.label), base = m && list.find(i => i.name === m[1].trim()) ? m[1].trim() : g.label;
    const it = list.find(i => i.name === base), bg = it ? it.bg : 1, cur = base !== g.label ? +m[2] : bg;      // bg: eşyanın varsayılan seviyesi (takılarda +0)
    modal('<h2>' + esc(base) + '</h2><div class="mut" style="margin-bottom:12px">' + esc(g.who) + ' · ' + g.t + (g.n > 1 ? ' · bu satırda ' + g.n + ' drop var: en sonuncusu işaretlenir' : '') + '</div>' +
      '<div class="lbl">Bu dropun + seviyesi</div><div class="grseg" id="d-gr">' + [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10].map(n => '<button type="button" data-lv="' + n + '" class="' + (n === cur ? 'on' : '') + '"' + (n === bg ? ' title="Bu eşyanın varsayılan seviyesi"' : '') + '>+' + n + '</button>').join('') + '</div>' +
      '<p class="mut" style="font-size:13px;margin:10px 0 0">Oyunun mesajında + seviyesi yazmaz; bu eşyanın işaretlemediğin her dropu <b>+' + bg + '</b> sayılır' + (bg === 0 ? ' (takı)' : '') + '. Başka bir seviye seçersen bu drop “' + esc(base) + ' (+N)” olarak sayılır ve o seviyenin fiyatıyla değerlenir: Eşyalar’da o seviye için fiyat girdiysen o; değerli eşyada pazardaki (+N) fiyatı; ikisi de yoksa +' + bg + ' fiyatı. Varsayılan seviye yanlışsa “Eşyayı düzenle”den değiştir.</p>' +
      '<div style="display:flex;gap:8px;margin-top:16px"><button class="btn ghost" id="d-item">Eşyayı düzenle (fiyatlar, tür)</button><div class="grow"></div><button class="btn ghost" data-act="close">Kapat</button></div>');
    $$('#d-gr button').forEach(b => b.onclick = async () => {
      const r = await act('drop_grade', { ts: g.ts, who: g.who, item: g.label, lv: +b.dataset.lv });
      if (!r) return;
      closeModal(); iv = null;
      toast(r.shown + (r.price ? ' · ' + fCoin(r.price) : '') + (r.asking ? ' · bu seviyenin fiyatı piyasadan soruluyor' : r.defined ? '' : ' · bu seviyenin fiyatı tanımlı değil: +' + bg + ' fiyatı sayılıyor'));
    });
    $('#d-item').onclick = () => itemDialog(base);
  });
}
function itemDialog(label, fromUnknown) {
  get('/api/items').then(list => {
    let it = list.find(i => i.name === label);
    if (!it) { const g = GRADE.exec(label), b = g && list.find(i => i.name === g[1].trim()); if (b) { it = b; label = b.name; } }   // 'Ad (+N)': asıl eşya açılır
    const known = !!it, kind = it ? it.kind : 'normal', lv = it && it.lv || {}, nlv = Object.keys(lv).length;
    let bg = it ? it.bg : 1, bgTouched = false;              // varsayılan + seviyesi: işaretsiz drop bu seviyede sayılır (takılar +0)
    const lvGrid = () => [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10].filter(n => n !== bg).map(n => '<label><span>+' + n + '</span><input class="in" data-lv="' + n + '" placeholder="—" value="' + (lv[n] || '') + '"' + (it && it.ml && it.ml[n] && it.ml[n].err ? ' title="piyasa: ' + esc(it.ml[n].err) + '"' : '') + '></label>').join('');
    modal('<h2>' + (known ? 'Eşyayı düzenle' : 'Eşya listesine ekle') + '</h2><div class="mut" style="margin-bottom:10px">' + (known ? '' : 'Okunan ad: ') + '<b style="color:var(--fg)">' + esc(label) + '</b></div>' +
      '<label class="lbl" for="i-name">Ad</label><input class="in" id="i-name" style="width:100%;margin:4px 0 10px" value="' + esc(label) + '">' +
      '<label class="lbl" for="i-price">Birim fiyat <span class="mut" style="font-weight:400">(+ seviyesi olan eşyada varsayılan seviyenin fiyatı)</span></label><input class="in" id="i-price" style="width:100%;margin:4px 0 2px" placeholder="50000 · 50k · 1.5m" value="' + (it && it.price ? it.price : '') + '">' +
      '<label class="lbl" for="i-np" style="display:block;margin-top:8px">Oyundaki fiyat etiketi <span class="mut" style="font-weight:400">(NPC satış fiyatı; yalnızca değerli eşyada gerekir: toplama eşiği buna bakar)</span></label><input class="in" id="i-np" style="width:100%;margin:4px 0 2px" placeholder="boş = bilinmiyor" value="' + (it && it.np ? it.np : '') + '">' +
      '<details class="lvd"' + (nlv || (it && it.bg === 0) ? ' open' : '') + '><summary>+ seviyesi: varsayılan <b id="i-bgl">+' + bg + '</b>' + (nlv ? ' <span class="mut">· ' + nlv + ' seviye fiyatı tanımlı</span>' : '') + '</summary>' +
      '<div style="display:flex;align-items:center;gap:10px;margin:8px 0 4px;font-size:13px"><span class="mut">Dropta varsayılan seviye</span><div class="seg" id="i-bg"><button type="button" data-k="0" class="' + (bg === 0 ? 'on' : '') + '" title="Takılar +0 düşer; pazarda +0’ın adında ek yoktur">+0 (takı)</button><button type="button" data-k="1" class="' + (bg === 1 ? 'on' : '') + '">+1</button></div></div>' +
      '<div class="lvg" id="i-lv">' + lvGrid() + '</div><div class="mut" style="font-size:12.5px;margin-top:6px">İşaretlemediğin her drop varsayılan seviyede sayılır ve “Birim fiyat”la değerlenir. Değerli eşyada varsayılan seviye pazardan kendiliğinden öğrenilir (düz adlı ilanı olan eşya +0’dır). Boş bıraktığın seviye varsayılan fiyatla sayılır. Bir dropun seviyesini Canlı → Son droplar’da satıra tıklayıp seçersin; değerli eşyada o seviyenin fiyatı pazardan sorulur.</div></details>' +
      '<div class="lbl" style="margin-top:10px">Tür</div><div class="seg gold" id="i-kind" style="margin-top:4px">' + ['normal', 'valuable', 'track', 'junk'].map(k => '<button type="button" data-k="' + k + '" class="' + (k === kind ? 'on' : '') + '">' + KIND[k] + '</button>').join('') + '</div>' +
      '<div class="lbl" style="margin-top:10px">Kullanım (masraf)</div><div class="seg" id="i-use" style="margin-top:4px">' + [['', 'Yok'], ['hp', 'Can potu'], ['mp', 'Mana potu']].map(([u, t]) => '<button type="button" data-k="' + u + '" class="' + (u === (it && it.use || '') ? 'on' : '') + '">' + t + '</button>').join('') + '</div>' +
      '<label style="display:flex;align-items:center;gap:8px;margin-top:12px;font-size:13px"><input type="checkbox" id="i-mkt"' + (it && it.mx ? '' : ' checked') + '> Değerliyse fiyatını piyasadan güncelle' +
      (it && it.m && it.m.p ? ' <span class="mut">(son: ' + fInt(it.m.p) + ')</span>' : '') + '</label>' +
      '<p class="mut" style="font-size:13px;margin:8px 0 0">Değerli: düşünce ses + ekran görüntüsü + Telegram. <b>Kazanç dışı</b>: sayılır, adedi ve değeri listede görünür ama kazanca ve saatlik hıza katılmaz. Değersiz: listede hiç görünmez. <b>Kullanım</b>: içtiğin iksirse “Can potu / Mana potu” seç; her “Using …” satırı birim fiyatıyla masrafa yazılır.</p>' +
      (known ? '' : '<div class="lbl" style="margin-top:14px">Ya da: listedeki bir eşyanın yanlış okunuşu</div><div class="combo" id="i-aliasbox" style="margin-top:4px"><input class="in" id="i-alias" style="width:100%" placeholder="Doğru eşyayı seç (boş bırak: yeni eşya)"><div class="menu" role="listbox" hidden></div></div>') +
      '<div style="display:flex;gap:8px;margin-top:16px"><button class="btn gold" id="i-save">Kaydet</button><button class="btn ghost" data-act="close">Vazgeç</button>' + (known ? '<div class="grow"></div><button class="btn ghost" id="i-del">Listeden sil</button>' : '') + '</div>');
    if ($('#i-aliasbox')) combo($('#i-aliasbox'), { items: () => list.map(i => i.name), right: n => { const i = list.find(x => x.name === n); return i && i.price ? fCoin(i.price) : ''; }, pick: () => {}, emptyText: 'Eşleşen eşya yok.' });
    let k = kind, use = it && it.use || '';
    $$('#i-kind button').forEach(b => b.onclick = () => { k = b.dataset.k; $$('#i-kind button').forEach(o => o.classList.toggle('on', o === b)); });
    $$('#i-use button').forEach(b => b.onclick = () => { use = b.dataset.k; $$('#i-use button').forEach(o => o.classList.toggle('on', o === b)); });
    $$('#i-bg button').forEach(b => b.onclick = () => {      // varsayılan seviye değişti: seviye alanları ona göre yeniden dizilir (yazılanlar korunur)
      $$('#i-lv input').forEach(i => { lv[i.dataset.lv] = i.value.trim(); });
      bg = +b.dataset.k; bgTouched = true;
      $$('#i-bg button').forEach(o => o.classList.toggle('on', o === b));
      $('#i-bgl').textContent = '+' + bg; $('#i-lv').innerHTML = lvGrid();
    });
    $('#i-save').onclick = async () => {
      const al = $('#i-alias') && $('#i-alias').value.trim();
      const lvs = Object.assign({}, lv);                      // pencerede gösterilmeyen seviyeler (+11…) korunur
      $$('#i-lv input').forEach(i => { lvs[i.dataset.lv] = i.value.trim(); });
      const r = al ? await act('item_save', { alias_of: al, alias: label }) : await act('item_save', { name: $('#i-name').value, price: $('#i-price').value, kind: k, old: known ? label : null, alias: known ? null : label, mx: !$('#i-mkt').checked, use, lv: lvs, bg: bgTouched ? bg : null, np: $('#i-np').value });
      if (r) { closeModal(); toast('Kaydedildi: ' + r.name); iv = null; if (route === 'esyalar') PAGES.esyalar.load(); if (route === 'toplama') PAGES.toplama.load(); }
    };
    if ($('#i-del')) $('#i-del').onclick = async () => { if (!confirm('“' + label + '” listeden silinsin mi? Fiyatı, + seviye fiyatları ve yanlış okunuşları da silinir; geri alınamaz.')) return; if (await act('item_delete', { name: label })) { closeModal(); iv = null; if (route === 'esyalar') PAGES.esyalar.load(); if (route === 'toplama') PAGES.toplama.load(); } };
  });
}
function personDialog(who) {
  const UNREAD = 'Okunamayan ad';                      // adı kimseye bağlanamayan dropların toplandığı satır (tracker.UNREAD_NAME)
  const others = ITEMS.map(p => p.who).filter(n => n !== who && n !== UNREAD);
  // 5.1: 'ikinci karakterim' (kendi karakterin ve okunamayan ad için gösterilmez)
  const sx = S && S.s, alts = (sx && sx.alts) || [], isAlt = alts.includes(who);
  const canAlt = !!sx && who !== UNREAD && (isAlt || !isMe(who));
  modal('<h2>' + esc(who) + '</h2><p class="mut">' + (who === UNREAD
    ? 'Drop satırındaki adı okunamayan (hiçbir parti üyesine bağlanamayan) droplar burada toplanır. Kime ait olduklarını biliyorsan o kişiye taşıyabilirsin.'
    : 'Bu ad yanlış okunmuş bir kişiyse dropları doğru kişiye taşınır ve bu yazım bir daha o kişiye bağlanır.') + '</p>' +
    (others.length ? '<label class="lbl" for="p-dst">Bu kişi aslında</label><select class="in" id="p-dst" style="width:100%;margin-top:4px">' + others.map(n => '<option>' + esc(n) + '</option>').join('') + '</select>' : '<p>Birleştirilecek başka kişi yok.</p>') +
    '<div style="display:flex;gap:8px;margin-top:16px">' + (others.length ? '<button class="btn gold" id="p-ok">Birleştir</button>' : '') + '<button class="btn ghost" data-act="close">Vazgeç</button></div>' +
    (canAlt ? '<div style="margin-top:16px;border-top:1px solid var(--line);padding-top:12px"><label style="display:flex;align-items:center;gap:8px;font-size:13.5px"><input type="checkbox" id="p-alt"' + (isAlt ? ' checked' : '') + '> Bu benim ikinci karakterim</label>' +
      '<div class="mut" style="font-size:12.5px;margin-top:6px">Dropları ve coin payı “Ben” kazancına yazılır. Ad hatırlanır: sonraki oturumlarda partide görülünce kendiliğinden tanınır. Masraf yapmıyorsa Canlı → Masraf penceresinden işaretini kaldır.</div></div>' : ''));
  if ($('#p-alt')) $('#p-alt').onchange = async e => { const on = e.target.checked, r = await act('alt', { name: who, on }); if (r) { iv = null; toast(r.ok ? (on ? who + ' ikinci karakterin olarak işaretlendi' : 'İşaret kaldırıldı') : 'İşaretlenemedi (takip sürerken ve adı okunmuş parti üyesi için yapılır)', !r.ok); } };
  if ($('#p-ok')) $('#p-ok').onclick = async () => { const r = await act('merge', { src: who, dst: $('#p-dst').value }); if (r) { closeModal(); iv = null; toast(r.ok ? 'Birleştirildi' : 'Birleştirilemedi'); } };
}

// ------------------------------------------------------------------ Olaylar
let eFilter = 'all';
const EV_KIND = { alarm: 'Uyarı', warn: 'Dikkat', valuable: 'Önemli', info: 'Bilgi' };
PAGES.olaylar = {
  enter(el) {
    unread = 0;
    el.innerHTML = '<div class="tiles" id="ev-tiles"></div><div class="card flush"><div class="ch"><div id="ev-chips" style="display:flex;flex-wrap:wrap;gap:6px"></div><div class="grow"></div>' +
      '<button class="btn sm ghost" data-act="open" data-v="shots">Görüntüler klasörü</button></div><div id="evs"></div></div><p class="hint">Görüntülü olaya tıkla: o anın ekran görüntüsü açılır.</p>';
    fresh('ev');
  },
  update() {
    unread = 0;
    const c = { alarm: 0, warn: 0, valuable: 0, info: 0 };
    let shots = 0;
    for (const e of EVENTS) { c[e.kind in c ? e.kind : 'info']++; if (e.shot) shots++; }
    const last = EVENTS.find(e => e.kind === 'alarm');
    put($('#ev-tiles'), tile('Olay', fInt(EVENTS.length), 'bu açılıştan beri') + tile('Uyarı', fInt(c.alarm), last ? 'sonuncusu ' + last.t : 'uyarı yok', c.alarm ? '' : '') +
      tile('Dikkat', fInt(c.warn), 'hata ve bilgilendirme') + tile('Önemli', fInt(c.valuable), 'değerli drop, hedef, sürüm') + tile('Görüntülü', fInt(shots), 'ekran görüntüsü olan'));
    put($('#ev-chips'), [['all', 'Tümü', EVENTS.length], ['alarm', 'Uyarılar', c.alarm + c.warn], ['valuable', 'Önemli', c.valuable], ['info', 'Bilgi', c.info]].map(([k, t, n]) =>
      '<button class="chip' + (eFilter === k ? ' on' : '') + '" data-act="efilter" data-v="' + k + '">' + t + ' <b>' + n + '</b></button>').join(''));
    const rows = EVENTS.filter(e => eFilter === 'all' || (eFilter === 'alarm' ? e.kind === 'alarm' || e.kind === 'warn' : eFilter === 'info' ? !(e.kind in { alarm: 1, warn: 1, valuable: 1 }) : e.kind === eFilter));
    put($('#evs'), rows.length ? '<table class="t"><tbody>' + rows.map(e => '<tr' + (e.shot ? ' class="clk" data-act="shot" data-v="' + esc(e.shot) + '"' : '') + '><td class="num mut" style="width:84px">' + e.t + '</td><td style="width:84px"><span class="tag ' + (e.kind in EV_KIND ? e.kind : 'info') + '">' + (EV_KIND[e.kind] || 'Bilgi') + '</span></td><td>' + esc(e.text) +
      '</td><td class="r" style="width:90px">' + (e.shot ? '<span class="lnk">görüntü</span>' : '') + '</td></tr>').join('') + '</tbody></table>' : '<div class="empty">' + (EVENTS.length ? 'Bu filtrede olay yok.' : 'Henüz olay yok.') + '</div>');
  }
};

// ------------------------------------------------------------------ Eşyalar
let iFilter = 'all', iSearch = '', iList = [];
// Değerli eşyanın fiyatının altındaki küçük satır: piyasadan ne zaman, kaç ilandan alındı
function mktLine(i) {
  const st = 'display:block;font-size:11.5px;line-height:1.3;margin-top:2px';
  const lvs = Object.keys(i.lv || {}).map(Number).sort((a, b) => a - b);        // + seviyesi fiyatları (her türde)
  const lvLine = lvs.length ? '<span class="mut" style="' + st + '">' + lvs.map(n => '+' + n + ' <b style="font-weight:500;color:var(--fg)">' + fCoin(i.lv[n]) + '</b>').join(' · ') + '</span>' : '';
  if (i.kind !== 'valuable') return lvLine;
  if (i.mx) return '<span class="mut" style="' + st + '">elle · piyasadan güncellenmez</span>' + lvLine;
  const m = i.m;
  if (!m) return '<span class="mut" style="' + st + '">piyasa: henüz sorulmadı</span>' + lvLine;
  const hm = new Date(m.t * 1000).toLocaleTimeString('tr-TR', { hour: '2-digit', minute: '2-digit' });
  if (m.err) return '<span class="warn" style="' + st + '">piyasa ' + hm + ': ' + esc(m.err) + '</span>' + lvLine;
  return '<span class="' + (m.st ? 'warn' : 'mut') + '" style="' + st + '">piyasa ' + hm + (m.b != null ? ' · +' + m.b : '') + ' · ' + m.n + ' ilan, ' + m.s + ' satıcı · en ucuz ' + fCoin(m.low) +
    (m.st ? ' · eski fiyat' + (m.u ? ' (' + esc(m.u) + ')' : '') + ': servis tazeleyemedi' : '') + '</span>' + lvLine;
}
PAGES.esyalar = {
  enter(el) {
    el.innerHTML = '<div class="tiles" id="it-tiles"></div><div class="g2"><div class="card flush" style="overflow:visible"><div class="ch stick"><div id="ichips" style="display:flex;flex-wrap:wrap;gap:6px"></div><div class="grow"></div>' +
      '<input class="in" id="isearch" placeholder="Eşya ara" style="width:150px" aria-label="Eşya ara"><button class="btn gold" data-act="newitem">Yeni eşya</button></div><div id="itable"></div></div>' +
      '<div class="col"><div class="card"><div class="ct">Tanınmayan adlar</div><p class="mut" style="font-size:13px;margin:0 0 10px">Bu oturumda okunan, listede olmayan adlar. Tıkla: yeni eşya yap ya da doğru eşyaya bağla.</p><div id="iunk"></div></div>' +
      '<div class="card"><div style="display:flex;align-items:center;gap:10px;margin-bottom:8px"><span class="ct">Piyasa fiyatları</span><div class="grow"></div><button class="btn sm" data-act="mktnow">Şimdi güncelle</button></div><div id="imkt" style="font-size:13px"></div>' +
      '<p class="mut" style="font-size:12.5px;margin:8px 0 0">Değerli eşyaların fiyatı Pazar Fiyat API’sinden gelir: eşyanın varsayılan seviyesinin ilanlarından (silah / zırhta <b>+1</b>, takılarda <b>+0</b>; + seviyesi olmayan eşyada düz adından), en ucuz 5 satıcının ortancası. Bir dropu başka bir + seviyesiyle işaretlersen o seviyenin fiyatı da sorulur. Servis tazelemesi gereken eşyaları sıraya alır; sıradakiler kendiliğinden yeniden sorulur. Bir eşyayı dışarıda tutmak için eşyayı aç ve “piyasadan güncelle”yi kapat.</p></div>' +
      '<div class="card"><div class="ct">Türler</div><p class="mut" style="font-size:13px;margin:0;line-height:1.7"><span class="tag valuable">Değerli</span> düşünce uyarır.<br><span class="tag track">Kazanç dışı</span> sayılır ve değeri görünür, kazanca katılmaz.<br><span class="tag">Değersiz</span> hiç gösterilmez.</p></div></div></div>';
    $('#isearch').value = iSearch;
    $('#isearch').oninput = e => { iSearch = e.target.value; this.draw(); };
    fresh('it-'); delete html.ichips; delete html.itable; delete html.iunk; delete html.imkt;
    this.load();
  },
  async load() { try { iList = await get('/api/items'); this.draw(); } catch (e) { /* bir sonraki turda */ } },
  draw() {
    if (!$('#itable')) return;
    const cnt = { all: iList.length }, q = iSearch.trim().toLowerCase();
    let noPrice = 0;
    for (const i of iList) { cnt[i.kind] = (cnt[i.kind] || 0) + 1; if (!i.price && i.kind !== 'junk') noPrice++; }
    put($('#it-tiles'), tile('Eşya', fInt(iList.length), 'listede') + tile('Değerli', fInt(cnt.valuable || 0), 'düşünce uyarır', 'main') + '<button type="button" class="tile" data-act="ifilter" data-v="noprice" title="Fiyatı girilmemiş eşyaları listele"><div class="k">Fiyatı yok</div><div class="v">' + fInt(noPrice) + '</div><div class="s">' + (noPrice ? 'fiyat ver: kazanca katılsın ▾' : 'hepsinin fiyatı var') + '</div></button>' +
      tile('Kazanç dışı', fInt(cnt.track || 0), 'sayılır, kazanca katılmaz') + tile('Değersiz', fInt(cnt.junk || 0), 'listede gösterilmez'));
    cnt.noprice = noPrice;
    put($('#ichips'), [['all', 'Hepsi'], ['valuable', 'Değerli'], ['normal', 'Normal'], ['track', 'Kazanç dışı'], ['junk', 'Değersiz'], ['noprice', 'Fiyatı yok']].map(([k, t]) =>
      '<button class="chip' + (iFilter === k ? ' on' : '') + '" data-act="ifilter" data-v="' + k + '">' + t + ' <b>' + (cnt[k] || 0) + '</b></button>').join(''));
    const rows = iList.filter(i => (iFilter === 'all' || (iFilter === 'noprice' ? !i.price && i.kind !== 'junk' : i.kind === iFilter)) && (!q || i.name.toLowerCase().includes(q)));
    put($('#itable'), rows.length ? '<table class="t"><thead><tr><th>Eşya</th><th>Tür</th><th class="r">Birim fiyat</th></tr></thead><tbody>' + rows.map(i =>
      '<tr class="clk" data-act="item" data-v="' + esc(i.name) + '"><td style="white-space:nowrap">' + esc(i.name) + (i.aliases.length ? ' <span class="mut" style="font-size:12px">+' + i.aliases.length + ' yazım</span>' : '') + '</td><td><span class="tag ' + i.kind + '">' + KIND[i.kind] + '</span>' + (i.use ? ' <span class="tag track">' + (i.use === 'hp' ? 'can potu' : 'mana potu') + '</span>' : '') + '</td><td class="r num">' + (i.price ? fInt(i.price) : '<span class="mut">—</span>') + mktLine(i) + '</td></tr>').join('') + '</tbody></table>' : '<div class="empty">Eşya yok.</div>');
  },
  update() {
    const tone = { good: 'var(--green)', warn: 'var(--amber)', amber: 'var(--amber)', muted: 'var(--mut)' };
    if (S.market) put($('#imkt'), '<span style="color:' + (tone[S.market.tone] || tone.muted) + '">' + esc(S.market.label || '') + '</span>');
    if (S.market && S.market.label !== this.mkt) { this.mkt = S.market.label; this.load(); }      // piyasa fiyatı geldi: listeyi yenile
    const unk = new Set();
    for (const p of ITEMS) for (const r of p.rows) if (r.kind === 'unknown') unk.add(r.label);
    put($('#iunk'), unk.size ? Array.from(unk).sort().map(u => '<button class="chip" style="margin:0 6px 6px 0;color:#F7C679" data-act="item" data-v="' + esc(u) + '">' + esc(u) + '</button>').join('') : '<span class="mut" style="font-size:13px">Tanınmayan ad yok.</span>');
  }
};

// ------------------------------------------------------------------ Geçmiş
let H = null, hSel = new Set();
PAGES.gecmis = {
  enter(el) { histMode = route === 'oturumlar' ? 'oturumlar' : 'spotlar'; el.innerHTML = '<div id="hist"><div class="empty">Yükleniyor…</div></div>'; delete html.hist; hSel = new Set(); this.load(); },
  async load() { try { H = await get('/api/history'); this.draw(); } catch (e) { /* sonra */ } },
  draw() {
    if (!$('#hist') || !H) return;
    const tlOn = tlOf(1) != null, ss = H.sessions, sec = ss.reduce((a, s) => a + s.duration, 0), tot = ss.reduce((a, s) => a + s.value, 0), best = H.spots.find(s => !s.short);
    const mobs = ss.reduce((a, s) => a + (s.mobs || 0), 0);
    let h = '<div class="tiles">' + tile('Oturum', fInt(ss.length), H.spots.length + ' spot') + tile('Toplam süre', sec ? dur(sec) : '—', ss.length ? 'oturum başına ' + dur(sec / ss.length) : '') +
      tile('Toplam kazanç', fCoin(tot), tlOn && tot ? tlTxt(tot) + ' (bugünkü GB fiyatıyla)' : 'senin kazancın', 'main') + tile('Ortalama saatte', sec ? '~' + fCoin(tot * 3600 / sec) : '—', mobs ? fInt(mobs) + ' mob kayıtlı' : 'bütün oturumlar') +
      tile('En iyi spot', best ? esc(best.spot) : '—', best ? '~' + fCoin(best.rate) + '/sa · ' + best.n + ' oturum' : '') + '</div>';
    const tiles = h;
    h = '<div class="card flush"><div class="ch"><div class="ct">Oturumlar</div><div class="grow"></div>' +
      '<button class="btn sm red" data-act="hdel"' + (hSel.size ? '' : ' disabled') + '>Seçilenleri sil' + (hSel.size ? ' (' + hSel.size + ')' : '') + '</button><button class="btn sm ghost" data-act="open" data-v="reports">Raporlar klasörü</button></div>';
    h += ss.length ? '<div style="overflow-x:auto"><table class="t"><thead><tr><th></th><th>Tarih</th><th>Spot</th><th class="r">Süre</th><th class="r">Kazanç</th><th class="r">Saatte</th><th class="r">Saatte · coin</th><th class="r" title="Kesilen mob (coin satırı sayısı) · saatte">Mob</th><th class="r" title="Genie, Magic Hammer ve iksir masrafı">Masraf</th><th class="r">Parti</th><th>Olaylar</th><th></th></tr></thead><tbody>' +
      ss.map(s => '<tr class="' + (hSel.has(s.id) ? 'sel' : '') + '"><td><input type="checkbox" data-act="hsel" data-v="' + s.id + '"' + (hSel.has(s.id) ? ' checked' : '') + ' aria-label="Seç"></td><td class="num">' + dt(s.start) + '</td><td>' + esc(s.spot || '—') +
        '</td><td class="r num">' + dur(s.duration) + '</td><td class="r num gold" style="font-weight:600">' + fCoin(s.value) + '</td><td class="r num">' + fCoin(s.rate) + '</td><td class="r num mut">' + fCoin(s.coin_rate) + '</td><td class="r num">' + (s.mobs ? fInt(s.mobs) + ' <span class="mut">· ' + fInt(s.mob_rate) + '/sa</span>' : '<span class="mut">—</span>') + '</td><td class="r num mut">' + (s.cost_tl ? fTL(s.cost_tl) + ' ₺' : '—') + '</td><td class="r num mut">' + (s.people > 1 ? fCoin(s.value_party) : '—') + '</td><td class="mut">' +
        [s.dead ? s.dead + ' ölüm' : '', s.dc ? s.dc + ' DC' : '', s.valuable ? s.valuable + ' değerli' : ''].filter(Boolean).join(', ') + '</td><td class="r" style="white-space:nowrap">' + (s.has_report ? '<button class="btn sm ghost" data-act="hrep" data-v="' + s.id + '">Rapor</button>' : '') +
        ' <button class="btn sm ghost" data-act="hren" data-v="' + s.id + '">Spot adı</button> <button class="chip' + (s.nf ? ' on' : '') + '" data-act="hflag" data-v="' + s.id + '" aria-pressed="' + !!s.nf + '" title="Toplama filtresi kapalıyken (her şeyi toplayarak) yapılan farm: toplama eşiği önerisi yalnızca bu oturumlardan hesaplanır">Filtresiz</button></td></tr>').join('') + '</tbody></table></div>' : '<div class="empty">Henüz kayıtlı oturum yok. Takibi durdurunca oturum buraya eklenir.</div>';
    const sesCard = h + '</div>';
    h = '<div class="card flush"><div class="ch"><div class="ct">Spot karşılaştırması</div><div class="grow"></div><span class="mut" style="font-size:12.5px">spota tıkla: düşme oranları ve toplama eşiği</span></div>';
    const mx = Math.max(1, ...H.spots.map(s => s.rate));
    h += H.spots.length ? '<table class="t"><thead><tr><th>Spot</th><th class="r">Oturum</th><th class="r">Toplam süre</th><th class="r">Saatte · coin + drop</th><th style="width:26%"></th><th class="r">Saatte · coin</th><th class="r">Mob / sa</th><th class="r">Ölüm</th></tr></thead><tbody>' +
      H.spots.map(s => '<tr class="clk" data-act="spotrate" data-v="' + esc(s.spot) + '" title="Bu spottaki düşme oranlarını göster"><td>' + esc(s.spot) + '</td><td class="r num">' + s.n + '</td><td class="r num">' + dur(s.sec) + '</td><td class="r num gold" style="font-weight:600">' + fCoin(s.rate) + '</td><td><div class="bar xs"><i style="width:' + Math.round(s.rate / mx * 100) + '%;background:var(--gold)"></i></div></td><td class="r num mut">' + fCoin(s.coin_rate) + '</td><td class="r num mut">' + (s.mob_rate ? fInt(s.mob_rate) : '—') + '</td><td class="r num">' + s.dead + '</td></tr>').join('') + '</tbody></table>' : '<div class="empty">Veri yok.</div>';
    put($('#hist'), histMode === 'oturumlar' ? sesCard : tiles + h + '</div>');
  },
  update() {}
};
PAGES.oturumlar = PAGES.gecmis;                           // (5.4) Analiz → Oturumlar: aynı sayfa, oturum tablosu görünümü
// (5.4) Analiz → Toplama eşiği: spot seçilir, öneri sayfada durur (5.3'te Geçmiş'teki spot penceresinden açılıyordu)
PAGES.toplama = {
  enter(el) { el.innerHTML = '<div id="loot"><div class="empty">Yükleniyor…</div></div>'; delete html.loot; this.load(); },
  async load() {
    const my = this.seq = (this.seq || 0) + 1;                // üst üste binen çağrılarda yalnızca sonuncusu çizilir
    try { H = await get('/api/history'); } catch (e) { return; }
    const spots = H.spots.map(x => x.spot);
    if (!spots.includes(lootSpot)) lootSpot = (S && spots.includes(S.spot) ? S.spot : spots[0]) || '';
    const want = lootSpot, body = want ? await lootHtml(want) : '';
    if (my !== this.seq || want !== lootSpot || route !== 'toplama' || !$('#loot')) return;
    put($('#loot'), '<div class="tbar"><select class="in" id="lootsel" aria-label="Spot">' + spots.map(n => '<option' + (n === lootSpot ? ' selected' : '') + '>' + esc(n) + '</option>').join('') +
      '</select><span class="mut" style="font-size:13px">Genie’nin toplama fiyat ayarına yazacağın eşik · yalnızca “Filtresiz” işaretli oturumlardan</span></div>' + (lootSpot ? body : '<div class="empty">Henüz kayıtlı oturum yok.</div>'));
    const sel = $('#lootsel');
    if (sel) sel.onchange = () => { lootSpot = sel.value; this.load(); };
  },
  update() {}
};

// ------------------------------------------------------------------ Ayarlar
// Solda bölüm listesi, sağda yalnızca seçili bölüm. Her bölüm bir ya da birkaç karttan oluşur.
// Alan: [anahtar, etiket, açıklama, tür, seçenekler]. Türler: bool · int · text · pass · sel ·
// multi (çoklu seçim; değer virgülle ayrılmış anahtarlar).
const MINI_FIELDS = [['sure', 'Süre'], ['kazanc', 'Kazanç'], ['tl', 'TL karşılığı'], ['saatte', 'Saatlik ortalama'], ['saatte_tl', 'Saatlik TL'], ['coin', 'Coin'], ['mob', 'Kesilen mob'],
  ['masraf', 'Masraf'], ['net', 'Net kazanç'], ['hedef', 'Hedef'], ['envanter', 'Envanter'], ['parti', 'Parti'], ['can', 'Can'], ['son', 'Son drop']];
const CALL_EVENTS = [['dead', 'Karakter öldü'], ['dc', 'Bağlantı koptu'], ['oyun', 'Oyun kapandı'], ['donma', 'Oyun dondu'], ['envanter', 'Envanter dolu'], ['parti', 'Parti azaldı'], ['can', 'Can düşük'], ['genie', 'Genie kapalı']];
const SET = [
  ['Parti ve spotlar', 'Parti kazancı tahmini ve spot adları', [
    ['Parti ve spotlar', [
      ['party_coin_est', 'Diğer üyelere tahmini coin yaz', 'parti kazancı = herkesin dropu + kişi başı senin kadar coin', 'bool'],
      ['spots', 'Spot listesi', 'virgülle ayır', 'text']]]]],
  ['Uyarılar', 'Ne olunca ses, şerit ve bildirim gelsin', [
    ['Karakter ve oyun', [
      ['alarm_dead', 'Karakter ölünce', 'can 0 görülür görülmez', 'bool'], ['self_hp_enabled', 'Canın düşünce', '', 'bool'], ['self_hp_threshold', 'Kendi can eşiğin (%)', '', 'int'],
      ['alarm_dc', 'Bağlantı kopunca (DC)', '', 'bool'], ['alarm_game', 'Oyun penceresi kapanınca', '', 'bool'],
      ['alarm_freeze', 'Oyun donunca / yanıt vermeyince', '', 'bool'], ['freeze_sec', 'Donma süresi (sn)', 'bu kadar süre yeni görüntü gelmezse', 'int'],
      ['alarm_read', 'Mesaj kutusu izlenemeyince', 'kutu küçük ya da üstü örtülüyken drop ve coin satırları kaçar', 'bool']]],
    ['Parti', [
      ['alarm_party', 'Parti kişi sayısı azalınca', '', 'bool'], ['hp_enabled', 'Parti üyesinin canı düşünce', '', 'bool'], ['hp_threshold', 'Parti can eşiği (%)', '', 'int'],
      ['hp_seconds', 'En az süre (sn)', 'can bu kadar süre düşük kalırsa', 'int']]],
    ['Değerli drop ve Genie', [
      ['valuable_enabled', 'Değerli drop düşünce', '', 'bool'], ['valuable_scope', 'Değerli drop kimin için', '', 'sel', [['all', 'Partide herkes'], ['me', 'Sadece ben']]],
      ['genie_enabled', 'Genie durunca uyar', '', 'bool'], ['genie_minutes', 'Bekleme süresi (dk)', '', 'int'], ['genie_party', 'Parti üyelerinin Genie\'sini de izle', '', 'bool']]]]],
  ['Envanter', 'Doluluk ve altın', [
    ['Envanter ve altın', [
      ['inv_enabled', 'Envanteri izle', 'envanter penceresi oyunda açık kalmalı', 'bool'], ['inv_free', 'Kaç boş slot kalınca uyarsın', '0 = tamamen dolunca', 'int'],
      ['inv_warn_min', 'Dolmadan kaç dk önce haber versin', '0 = kapalı; Telegram\'a bilgi olarak gider', 'int'], ['inv_grade', '+ seviyesini envanterden oku', 'kendi dropun düşünce yeni dolan slotun köşesindeki +N okunur (envanter açıkken; emin değilse dokunmaz)', 'bool'], ['gold_enabled', 'Envanterdeki altını oku', 'net bakiye değişimi', 'bool'],
      ['recon_fix', 'Kaçan coin’i cüzdandan tamamla', 'satırı mesaj kutusundan okunamayan coin, envanterdeki altın artışından eklenir (envanter açıkken)', 'bool']]]]],
  ['Masraf', 'Genie, Magic Hammer ve iksirler', [
    ['Masraf hesabı', [
      ['cost_enabled', 'Masrafı hesapla', 'Canlı sayfasında masraf ve net kazanç görünür', 'bool'],
      ['cash_tl', '1 Cash kaç TL', 'örn. 0,5875', 'text'],
      ['cost_party', 'Parti görünümünde masrafı üye sayısıyla çarp', 'tahmini: her üyenin senin kadar masraf yaptığı varsayılır; masraf yapmayan üyeyi Canlı → Masraf penceresinden işaretle', 'bool']], 'cost'],
    ['Genie', [
      ['cost_genie', 'Genie masrafını say', 'süreden: takip süresi boyunca çalıştığı varsayılır', 'bool'],
      ['genie_cash', '1 paket Genie kaç Cash', '', 'int'], ['genie_hours', '1 paket kaç saat çalışır', '', 'int']]],
    ['Magic Hammer', [
      ['cost_hammer', 'Magic Hammer masrafını say', 'mesaj kutusundaki “Using Magic Hammer” satırlarından', 'bool'],
      ['hammer_cash', '1 paket kaç Cash', '', 'int'], ['hammer_count', '1 pakette kaç adet', '', 'int']]],
    ['İksirler', [
      ['cost_pots', 'Can ve mana potlarını say', '“Using <iksir>” satırlarından; fiyatı Eşyalar’daki birim fiyat', 'bool']], 'pots']]],
  ['Fiyatlar', 'GB / TL ve piyasa fiyatları', [
    ['Piyasa fiyatları (değerli eşyalar)', [
      ['market_api_key', 'API anahtarı', 'Pazar Fiyat API; yalnızca bu bilgisayardaki ayar dosyasında durur', 'pass'],
      ['market_server', 'Sunucu', 'CARNAC (tüm kanallar) ya da CARNAC3 / CARNAC4 / CARNAC5', 'text'],
      ['market_auto', 'Takip sürerken kendiliğinden de güncelle', 'servis fiyatları saatte bir tazeler; sorgu sınırı yok', 'bool'],
      ['market_minutes', 'Kendiliğinden güncelleme aralığı (dk)', 'en az 15', 'int']], 'market'],
    ['GB fiyatı (TL karşılığı)', [
      ['gb_manual', '1 GB kaç TL', 'coin tutarlarının TL karşılığı bununla hesaplanır; boş = TL gösterme', 'text']], 'gb'],
    ['Toplama eşiği önerisi', [
      ['loot_bag', 'Çanta kaç slot dolunca şehre gidersin', 'Analiz → Toplama eşiği bu sayılarla hesaplanır', 'int'],
      ['loot_trip_min', 'Şehir turu kaç dakika', 'gidip satıp dönme süresi', 'int'],
      ['loot_sleep_h', 'Uyurken kaç saat', '', 'int'], ['loot_sleep_n', 'Uyurken en çok kaç slot dolsun', 'bu süre içinde', 'int']]]]],
  ['Telegram', 'Bildirimler, menü ve komutlar', [
    ['Bağlantı', [
      ['tg_enabled', 'Telegram bildirimi', '@BotFather → /newbot → token\'ı yapıştır → Bağlan', 'bool'], ['tg_token', 'Bot token', '', 'text'], ['tg_chat', 'Sohbet no', 'Bağlan kendisi doldurur', 'text']], 'tg'],
    ['Neler gelsin', [
      ['tg_alarm', 'Uyarıları gönder', '', 'bool'], ['tg_valuable', 'Değerli dropları gönder', '', 'bool'], ['tg_photo', 'Ekran görüntüsüyle gönder', '', 'bool'],
      ['tg_hourly', 'Saatlik özet (sessiz)', '', 'bool'],
      ['tg_buttons', 'Bildirimlerin altında düğmeler', 'Görüntü · Durum · Gördüm', 'bool'],
      ['tg_commands', 'Komutlara ve düğmelere yanıt ver', 'yazı kutusundaki Menü (/) düğmesi komutları listeler', 'bool']], 'tgmenu']]],
  ['Telefon araması', 'Kritik uyarıda telefonu çaldır', [
    ['Kritik uyarıda ara', [
      ['call_enabled', 'Kritik uyarıda ara', 'telefon, gelen Telegram araması gibi çalar', 'bool'],
      ['call_user', 'Aranacak hesap (ana hesabın)', '@ad ya da +90… biçiminde numara', 'text'],
      ['call_events', 'Hangi uyarılarda arasın', '', 'multi', CALL_EVENTS],
      ['call_delay', 'Uyarıdan kaç sn sonra arasın', 'bu sürede uyarıyı görürsen arama iptal olur', 'int'],
      ['call_ring_sec', 'Telefon kaç sn çalsın', '10–80', 'int'],
      ['call_retries', 'Açmazsan kaç kez yeniden arasın', 'aralığı açarak: 60, 120, 180, 300 sn', 'int']], 'call'],
    ['İkinci Telegram hesabı (arayan hesap)', [
      ['ub_api_id', 'api_id', 'my.telegram.org → API development tools', 'text'],
      ['ub_api_hash', 'api_hash', 'yalnızca bu bilgisayardaki ayar dosyasında durur', 'pass'],
      ['ub_phone', 'İkinci hattın numarası', 'arayan hesap; +90 5xx … biçiminde', 'text']], 'ub'],
    ['İstek sınırları', [
      ['call_gap', 'İki arama arası en az (sn)', 'en az 30', 'int'],
      ['call_per_hour', 'Saatte en çok arama', '', 'int'],
      ['call_per_day', 'Günde en çok arama', '', 'int']], 'calllim']]],
  ['Pencereler', 'Küçük pencere ve oyun üstü mini pencere', [
    ['Mini pencere (oyun üstü, saydam)', [
      ['mini_start', 'Açılışta mini pencereyi aç', 'oyunun üstünde durur; tıklamaları oyuna geçirir', 'bool'],
      ['overlay_fields', 'Gösterilecek satırlar', '', 'multi', MINI_FIELDS],
      ['overlay_pos', 'Yeri', 'oyun penceresine göre', 'sel', [['sol-ust', 'Sol üst'], ['sol-orta', 'Sol orta'], ['sol-alt', 'Sol alt'], ['sag-ust', 'Sağ üst'], ['sag-orta', 'Sağ orta'], ['sag-alt', 'Sağ alt']]],
      ['overlay_size', 'Yazı boyutu', '', 'sel', [['kucuk', 'Küçük'], ['orta', 'Orta'], ['buyuk', 'Büyük']]],
      ['overlay_alpha', 'Opaklık (%)', '30–100', 'int'],
      ['overlay_game_only', 'Yalnızca oyun öndeyken göster', 'başka pencereye geçince gizlenir', 'bool']], 'mini'],
    ['Küçük pencere (üstte duran özet)', [
      ['kucuk_start', 'Açılışta küçük pencereyi aç', '', 'bool']], 'kucuk']]],
  ['Güncelleme', 'Yeni sürüm ve fiyat listesi', [
    ['Güncelleme', [['update_check', 'Yeni sürümü denetle', 'açılışta ve 6 saatte bir', 'bool'], ['update_auto', 'Otomatik indir ve kur', 'takip çalışmıyorken', 'bool'], ['prices_auto', 'Fiyat listesini güncelle', 'kendi düzenlediklerin korunur', 'bool']], 'upd']]],
  ['Sistem', 'Tepsi, görüntüler ve okuma ayarları', [
    ['Genel', [
      ['tray_enabled', 'Tepsi simgesi', 'pencere kapanınca uygulama tepside sürer', 'bool'], ['autostart', 'Windows açılınca başlat (tepside)', '', 'bool'],
      ['shots_enabled', 'Uyarı anında ekran görüntüsü', '', 'bool'], ['shots_valuable', 'Değerli dropta ekran görüntüsü', '', 'bool']], 'sys'],
    ['Okuma (gelişmiş)', [
      ['auto_follow', 'Taşınan / boyutu değişen kutuları izle', 'parti paneli, envanter ve mesaj kutusu', 'bool'],
      ['capture', 'Görüntü kaynağı', '', 'sel', [['auto', 'Otomatik (önce oyun penceresi)'], ['window', 'Sadece oyun penceresi'], ['screen', 'Sadece ekran']]], ['fps', 'Okuma hızı (kare/sn)', 'yüksek = daha çok işlemci', 'int'],
      ['game_title', 'Oyun penceresi başlığı', 'boş = otomatik (KnightOnline.exe)', 'text']]]]]
];
// Kartların altındaki düğmeler ve açıklamalar
const note = t => '<p class="mut" style="font-size:12.5px;margin:10px 0 0">' + t + '</p>';
const btns = h => '<div style="display:flex;flex-wrap:wrap;gap:8px;margin-top:10px">' + h + '</div>';
const SET_EXTRA = {
  cost: () => note('Genie ve Magic Hammer Cash ile alınır (TL’ye bu kurdan çevrilir); iksirler coin iledir. GB fiyatı biliniyorsa hepsi tek toplamda birleşir ve <b>net kazanç</b> hesaplanır.'),
  pots: () => note('Bilinen iksirler (Water of life / love / grace / favors, Potion of spirit / intelligence / sagacity / wisdom / soul) kendiliğinden sayılır; masrafa girmesi için Eşyalar’da birim fiyatını yaz. Başka bir iksir için Eşyalar’da o eşyayı aç (yoksa “Yeni eşya” ile adını oyundaki gibi ekle), birim fiyatını yaz ve <b>Kullanım</b>: “Can potu” ya da “Mana potu” seç.'),
  gb: () => note('GB fiyatı elle girilir (GB’yi satsan eline geçecek TL). Canlı sayfasındaki TL karosundan da değiştirilebilir.'),
  market: () => btns('<button class="btn sm gold" data-act="mktnow">Şimdi güncelle</button>') + '<div id="mktlbl" class="mut" style="font-size:13px;margin-top:8px"></div>' +
    note('“Değerli” işaretli eşyaların fiyatı <b>Pazar Fiyat API</b>’sinden gelir (test.theai.com.tr). Fiyat: eşyanın varsayılan seviyesinin ilanlarından (silah / zırhta <b>+1</b>, takılarda <b>+0</b>; pazarda + seviyesi olmayan eşyada düz adından), en ucuz 5 satıcının ortancası. Bir dropu başka bir + seviyesiyle işaretlersen o seviyenin fiyatı da sorulur.') +
    note('<b>Sıra:</b> servis fiyatları saatte bir tazeler; tazelenmesi gereken eşya sorulunca istek serviste sıraya girer. Uygulama beklemez: servisin bildirdiği süre kadar sonra yeniden sorar ve ilerlemeyi yukarıdaki satırda gösterir (“12/27 hazır · 15 fiyat sırada”). Servis tazeleyemezse eldeki eski fiyat kullanılır ve Eşyalar’da “eski fiyat” diye işaretlenir.'),
  tg: () => btns('<button class="btn sm" data-act="tgconnect">Bağlan</button><button class="btn sm ghost" data-act="tgtest">Test mesajı</button>') + '<div id="tglbl" class="mut" style="font-size:13px;margin-top:8px"></div>',
  tgmenu: () => btns('<button class="btn sm" data-act="tgmenu">Menüyü Telegram’a gönder</button>') +
    note('Komutları ezberlemen gerekmez: Telegram’da yazı kutusunun yanındaki <b>Menü (/)</b> düğmesi bütün komutları listeler; <b>/menu</b> ise Durum, Görüntü, Değerli droplar, Rapor, Başlat / Duraklat / Durdur düğmelerini gönderir. “Durdur” önce onay ister.'),
  call: () => btns('<button class="btn sm" data-act="calltest">Deneme araması yap</button>') + '<div id="calllbl" class="mut" style="font-size:13px;margin-top:8px"></div>' +
    '<div id="calldet" class="mut" style="font-size:12px;margin-top:6px;white-space:pre-wrap"></div>' +
    note('<b>Arama şu durumlarda iptal olur:</b> uyarı şeridinde “Tamam, gördüm”e basarsan, Telegram bildirimindeki “Gördüm” düğmesine basarsan, uygulama penceresine geçip bir yere tıklarsan ya da uyarı kendiliğinden sona ererse. Aramayı açman ya da reddetmen de “gördüm” sayılır.'),
  ub: () => btns('<button class="btn sm gold" data-act="ublogin">Giriş yap</button><button class="btn sm" data-act="ubcheck">Durumu denetle</button><button class="btn sm ghost" data-act="ublogout">Oturumu kapat</button>') +
    '<div id="ublbl" class="mut" style="font-size:13px;margin-top:8px"></div>' +
    note('<b>Kurulum:</b> 1) İkinci hesabınla <b>my.telegram.org</b>’a gir → “API development tools” → uygulama oluştur; <b>api_id</b> ve <b>api_hash</b> değerlerini buraya yaz. 2) İkinci hattın numarasını yaz ve “Giriş yap”a bas. 3) Telegram’ın ikinci hesaba gönderdiği kodu (varsa iki adımlı şifreyi) açılan pencereye yaz. 4) Üstteki “Aranacak hesap” alanına <b>ana</b> hesabını yaz ve “Deneme araması yap”.') +
    note('İki hesabı birbirinin kişilerine ekle; ana hesapta Telegram → Gizlilik ve Güvenlik → Aramalar ikinci hesaba izin vermeli. Telefon yalnızca çalar, ses iletilmez; uyarının nedeni bot mesajında yazar.') +
    note('<b>Güvenlik:</b> giriş yapınca uygulama klasöründe oluşan <b>ko_arama.session</b> dosyası ikinci hesabın tam anahtarıdır; kimseyle paylaşma. Kullanıcı hesabını otomatikleştirmek Telegram kurallarında gri alandır: bu yüzden ana hesap değil ikinci hat kullanılır ve arama sayısı sınırlı tutulur.'),
  calllim: () => note('Sınır dolduğunda uygulama arama isteği <b>göndermez</b>; arama sırada bekler ve sıra gelince (uyarı hâlâ sürüyorsa ve görmediysen) yapılır. Sınırlar, ikinci hesabın çok sık arama yapıp Telegram’ın dikkatini çekmesini de önler.'),
  mini: () => btns('<button class="btn sm" data-act="minitoggle">Mini pencereyi aç / kapat</button>') +
    note('Kapatmak için bu düğmeyi, üstteki mini düğmesini ya da tepsi menüsünü kullan. Oyun “pencere” ya da “kenarlıksız pencere” kipinde olmalı. Değişiklikler “Ayarları kaydet”ten sonra geçerli olur.'),
  kucuk: () => btns('<button class="btn sm" data-act="kucuktoggle">Küçük pencereyi aç / kapat</button>'),
  upd: () => btns('<button class="btn sm" data-act="updcheck">Şimdi denetle</button><button class="btn sm gold" data-act="updinstall">Güncelle</button>') + '<div id="updlbl" class="mut" style="font-size:13px;margin-top:8px"></div>',
  sys: () => btns('<button class="btn sm ghost" data-act="open" data-v="app">Uygulama klasörü</button><button class="btn sm ghost" data-act="quit">Uygulamayı kapat</button>')
};
const SET_DEP = [['inv_grade', 'inv_enabled', 'Envanteri izle']];   // [bağlı ayar, bağlı olduğu ayar, onun adı]
let CFG = null, setTab = 0;
PAGES.ayarlar = {
  enter(el) { el.innerHTML = '<div id="set"><div class="empty">Yükleniyor…</div></div>'; delete html.set; this.load(); },
  async load() {
    try { CFG = await get('/api/config'); } catch (e) { return; }
    let side = '', main = '';
    SET.forEach(([nav, sub, cards], gi) => {
      side += '<button type="button" data-act="setgo" data-v="' + gi + '"><b>' + nav + '</b><small>' + sub + '</small></button>';
      main += '<section class="setgrp" data-g="' + gi + '"><div class="ct" style="font-size:18px;margin-bottom:10px">' + nav + '</div>';
      for (const [title, fields, extra] of cards) {
        main += '<div class="card" style="margin-bottom:12px"><div class="ct">' + title + '</div>';
        for (const [k, label, noteTxt, type, opts] of fields) {
          const v = CFG[k];
          let w, col = false;
          if (type === 'bool') w = '<button type="button" class="sw' + (v ? ' on' : '') + '" data-k="' + k + '" role="switch" aria-checked="' + !!v + '" aria-label="' + esc(label) + '"></button>';
          else if (type === 'sel') w = '<select class="in" data-k="' + k + '" aria-label="' + esc(label) + '">' + opts.map(([ov, ot]) => '<option value="' + ov + '"' + (ov === v ? ' selected' : '') + '>' + ot + '</option>').join('') + '</select>';
          else if (type === 'multi') {
            const on = String(v || '').split(',').map(x => x.trim());
            col = true;
            w = '<div class="multi" data-multi="' + k + '">' + opts.map(([ov, ot]) => '<button type="button" class="chip' + (on.includes(ov) ? ' on' : '') + '" data-m="' + ov + '" aria-pressed="' + on.includes(ov) + '">' + ot + '</button>').join('') +
              '<input type="hidden" data-k="' + k + '" value="' + esc(v == null ? '' : v) + '"></div>';
          } else w = '<input class="in" data-k="' + k + '" value="' + esc(v == null ? '' : v) + '" style="width:' + (type === 'int' ? '110px;text-align:center' : '230px') + '"' + (type === 'int' ? ' inputmode="numeric"' : '') + (type === 'pass' ? ' data-secret="1"' : '') + ' aria-label="' + esc(label) + '">';
          main += '<div class="fld' + (col ? ' col' : '') + '" data-s="' + esc((label + ' ' + noteTxt + ' ' + title + ' ' + nav).toLocaleLowerCase('tr')) + '"><div class="tx"><b>' + label + '</b>' + (noteTxt ? '<small>' + noteTxt + '</small>' : '') + '</div>' + w + '</div>';
        }
        if (extra && SET_EXTRA[extra]) main += SET_EXTRA[extra]();
        main += '</div>';
      }
      main += '</section>';
    });
    put($('#set'), '<div class="setwrap"><aside class="setside"><input class="in" id="setq" placeholder="Ayarlarda ara" aria-label="Ayarlarda ara">' + side + '</aside><div class="setmain">' + main + '<div class="empty" id="setnone" hidden>Bu aramayla eşleşen ayar yok.</div></div></div>' +
      '<div class="savebar"><span class="mut" id="setmsg">Uyarı ayarları takip sürerken hemen geçerli olur; görüntü kaynağı ve hız bir sonraki Başlat\'ta.</span><div class="grow"></div><button class="btn ghost big" id="setdiscard" data-act="cfgdiscard" disabled>Vazgeç</button><button class="btn gold big" data-act="cfgsave">Ayarları kaydet</button></div>');
    $$('#set .sw').forEach(b => b.onclick = () => { b.classList.toggle('on'); b.setAttribute('aria-checked', b.classList.contains('on')); this.deps(); });
    this.deps();
    $$('#set .multi').forEach(m => m.onclick = e => {           // çoklu seçim: seçili anahtarlar gizli alana yazılır
      const c = e.target.closest('.chip');
      if (!c) return;
      c.classList.toggle('on'); c.setAttribute('aria-pressed', c.classList.contains('on'));
      $('input', m).value = $$('.chip.on', m).map(x => x.dataset.m).join(',');
    });
    $('#setq').oninput = () => this.show();
    this.show();
    this.base = this.collect();                               // kayıtlı hâl: 'kaydedilmemiş değişiklik' buna göre sayılır
    if (setDraft) { this.apply(setDraft); this.deps(); }      // başka sayfaya gidip dönünce taslak yerinde durur
    this.dirty();
  },
  // Taslağı alanlara geri yazar (anahtar, çoklu seçim, metin)
  apply(d) {
    $$('#set [data-k]').forEach(e => {
      const k = e.dataset.k;
      if (!(k in d)) return;
      if (e.classList.contains('sw')) { e.classList.toggle('on', !!d[k]); e.setAttribute('aria-checked', !!d[k]); }
      else { e.value = d[k]; const m = e.closest('.multi'); if (m) { const on = String(d[k] || '').split(','); $$('.chip', m).forEach(c => { c.classList.toggle('on', on.includes(c.dataset.m)); c.setAttribute('aria-pressed', on.includes(c.dataset.m)); }); } }
    });
  },
  // Kaydedilmemiş değişiklik sayısı; alt çubuğu günceller (her turda çağrılır)
  dirty() {
    if (!this.base || !$('#set [data-k]')) return 0;
    const c = this.collect();
    let n = 0;
    for (const k in c) if (String(c[k]) !== String(this.base[k])) n++;
    const m = $('#setmsg'), b = $('#setdiscard');
    if (m) { const t = n ? '⚠ ' + n + ' kaydedilmemiş değişiklik · başka sayfaya gidersen taslak korunur, kaydetmeden uygulanmaz' : 'Uyarı ayarları takip sürerken hemen geçerli olur; görüntü kaynağı ve hız bir sonraki Başlat\'ta.'; if (m.textContent !== t) { m.textContent = t; m.style.color = n ? 'var(--amber)' : ''; } }
    if (b) b.disabled = !n;
    return n;
  },
  rebase() { if ($('#set [data-k]')) this.base = this.collect(); setDraft = null; },
  // Başka bir ayara bağlı anahtar açık, bağlı olduğu kapalıysa satırın altında söyler (SET_DEP): yoksa ayar açık
  // görünür ama çalışmaz ('+ seviyesini envanterden oku' açık, 'Envanteri izle' kapalı: 13.12.2026'da böyle kaçtı).
  deps() {
    for (const [k, p, name] of SET_DEP) {
      const a = $('#set .sw[data-k="' + k + '"]'), b = $('#set .sw[data-k="' + p + '"]');
      if (!a || !b) continue;
      const tx = $('.tx', a.closest('.fld'));
      let w = $('.depw', tx);
      const bad = a.classList.contains('on') && !b.classList.contains('on');
      if (bad && !w) { w = document.createElement('small'); w.className = 'depw'; w.style.color = 'var(--amber)'; tx.appendChild(w); }
      if (w) { w.textContent = bad ? '⚠ “' + name + '” kapalı olduğu için şu an çalışmıyor.' : ''; w.hidden = !bad; w.style.display = bad ? 'block' : 'none'; }
    }
  },
  // Seçili bölümü gösterir; arama kutusu doluysa bütün bölümlerdeki eşleşen satırları
  show() {
    const qe = $('#setq');
    if (!qe) return;
    const q = qe.value.trim().toLocaleLowerCase('tr');
    let any = false;
    $$('#set .fld').forEach(f => { f.style.display = !q || f.dataset.s.includes(q) ? '' : 'none'; });
    $$('#set .setgrp').forEach(g => {
      $$('.card', g).forEach(c => { c.style.display = !q || $$('.fld', c).some(f => f.style.display !== 'none') ? '' : 'none'; });
      const vis = q ? $$('.card', g).some(c => c.style.display !== 'none') : +g.dataset.g === setTab;
      g.style.display = vis ? '' : 'none';
      any = any || vis;
    });
    $$('#set .setside button').forEach(b => b.classList.toggle('on', !q && +b.dataset.v === setTab));
    $('#setnone').hidden = any;
  },
  collect() {
    const c = {};
    $$('#set [data-k]').forEach(e => { c[e.dataset.k] = e.classList.contains('sw') ? e.classList.contains('on') : e.value; });
    return c;
  },
  update() {
    this.dirty();
    const tone = { good: 'var(--green)', warn: 'var(--amber)', amber: 'var(--amber)', gold: 'var(--gold)', muted: 'var(--mut)' };
    const t = $('#tglbl'), u = $('#updlbl'), m = $('#mktlbl'), c = $('#calllbl');
    const mv = $('#set [data-k="gb_manual"]');               // Canlı'daki pencereden değiştiyse alan da güncellensin
    if (mv && S.gb && document.activeElement !== mv && this.man !== S.gb.manual) { if (this.man !== undefined) mv.value = S.gb.manual; this.man = S.gb.manual; }
    if (m && S.market) { m.textContent = S.market.label || ''; m.style.color = tone[S.market.tone] || tone.muted; }
    if (t) { t.textContent = S.tg.label || ''; t.style.color = tone[S.tg.tone] || tone.muted; }
    const ub = $('#ublbl');
    if (ub && S.ub) { ub.textContent = 'Durum: ' + (S.ub.label || ''); ub.style.color = S.ub.state === 'bagli' ? tone.good : (S.ub.state === 'kod' || S.ub.state === 'sifre') ? tone.amber : S.ub.state === 'eksik' ? tone.warn : tone.muted; }
    if (c && S.call) {
      c.textContent = S.call.label || ''; c.style.color = tone[S.call.tone] || tone.muted;
      const cd = $('#calldet');                              // servisin yanıtının tamamı (aramanın sonucu en sonda yazar)
      if (cd) cd.textContent = S.call.detail ? 'Ayrıntı: ' + S.call.detail : '';
    }
    if (u) { u.textContent = 'Kurulu sürüm v' + S.v + ' · ' + S.upd.label + (S.upd.notes ? ' — ' + S.upd.notes : ''); u.style.color = tone[S.upd.tone] || tone.muted; }
  }
};

// ------------------------------------------------------------------ Kurulum (bölgeler)
const RCOL = { log: '#C792EA', chat: '#F2A93B', alert: '#B8C0CC', hud: '#3DD68C', self: '#7BE3A8', party_hp: '#F0555A', inventory: '#5CC8FF', gold: '#E8B84A' };
const LPOS = { hud: 'side', gold: 'lside', self: 'low', inventory: 'low' };   // kutu etiketi: yanda / altta (varsayılan üstte)
let SU = null, REG = null, drag = null, frameN = 0;
PAGES.kurulum = {
  enter(el) {
    el.innerHTML = '<div class="tbar"><div><div class="ct" style="font-size:18px">Bölgeler</div><div class="steps" style="margin-top:6px"><span><b>1</b>Otomatik bul</span><span><b>2</b>Yanlış kutuyu sürükle</span><span><b>3</b>Test et</span><span><b>4</b>Kaydet</span></div></div><div class="grow"></div>' +
      '<button class="btn gold" data-act="scan">Otomatik bul</button><button class="btn ghost" data-act="rtest">Test et</button><button class="btn" data-act="rsave">Kaydet</button></div><div class="mut" id="sumsg" style="margin:-2px 0 12px;font-size:13px"></div>' +
      '<div class="row" style="align-items:flex-start"><div style="flex:2.4 1 560px;min-width:0"><div class="stage" id="stage"><div class="empty">“Otomatik bul”a bas: oyundan bir kare alınır ve bölgeler kendiliğinden işaretlenir.<br>Oyun açık olmalı; envanter penceresi ve (partideysen) parti paneli görünür olsun.</div></div></div>' +
      '<div style="flex:1 1 320px;min-width:0"><div class="rlist" id="rlist"></div><div id="rtest"></div></div></div>';
    REG = null; SU = null; delete html.rlist; delete html.rtest; delete html.sumsg;
    this.load();
  },
  async load(fresh) {
    try { SU = await get('/api/setup'); } catch (e) { return; }
    if (!REG || fresh) { REG = JSON.parse(JSON.stringify(SU.regions)); if (SU.found) Object.assign(REG, JSON.parse(JSON.stringify(SU.found))); }
    this.draw(fresh || !$('#stage img'));
    // sayfa ilk açıldığında oyundan bir kare al (kayıtlı kutular oyunun üstünde görünsün)
    if (!SU.has_frame && !SU.busy && !SU.error && !this.asked) { this.asked = true; if (await act('scan', { detect: false })) { SU.busy = true; SU.testing = false; this.draw(); } }
  },
  draw(newFrame) {
    const st = $('#stage');
    if (!st || !SU) return;
    if (SU.has_frame && (newFrame || !$('#stage img'))) {
      frameN++;
      st.innerHTML = '<img alt="Oyun görüntüsü" src="/api/frame.jpg?k=' + encodeURIComponent(KEY) + '&n=' + frameN + '"><div id="boxes"></div>';
      $('#stage img').onload = () => this.boxes();
    }
    this.boxes();
    const info = SU.info || {};
    let h = '';
    for (const [k, name] of Object.entries(SU.names)) {
      const i = info[k], how = i ? i.how : (SU.found ? '' : 'kayıtlı');
      h += '<div class="r"><span class="sw2" style="border-color:' + RCOL[k] + '"></span><div style="flex:1;min-width:0"><b>' + esc(name.charAt(0).toUpperCase() + name.slice(1)) + '</b><div class="mut" style="font-size:12px">' + esc(i ? i.detail : (REG[k] || []).join(', ')) + '</div></div>' +
        '<span style="font-size:12px;font-weight:600;color:' + (how === 'bulundu' ? 'var(--green)' : how === 'bulunamadı' ? 'var(--amber)' : 'var(--mut)') + '">' + esc(how) + '</span></div>';
    }
    put($('#rlist'), h);
    put($('#sumsg'), SU.error ? '<span class="warn">' + esc(SU.error) + '</span>' : SU.busy ? 'Oyun görüntüsü inceleniyor…' : (SU.found ? 'Bölgeler bulundu. Yanlış olan kutuyu sürükleyerek taşı, köşesinden boyutlandır; sonra “Kaydet”. Bulunamayan bölgede eski kutu durur.' : 'Kayıtlı bölgeler gösteriliyor. Kutuları sürükleyerek düzeltebilir ya da “Otomatik bul” ile yeniden buldurabilirsin.'));
    let t = '';
    if (SU.test) { t = '<div class="ct" style="margin:14px 0 8px">Test sonucu</div>'; for (const r of SU.test) t += '<div class="card" style="margin-bottom:8px;padding:10px 12px"><b>' + esc(r.name) + '</b>' + (r.img ? '<img alt="" src="' + r.img + '" style="display:block;max-width:100%;margin:6px 0;border:1px solid var(--line)">' : '') + '<div class="mut" style="font-size:12px;white-space:pre-wrap">' + esc(r.lines.join('\n')) + '</div></div>'; }
    put($('#rtest'), t);
  },
  boxes() {
    const bx = $('#boxes'), img = $('#stage img');
    if (!bx || !img || !SU.size || !img.clientWidth) return;
    const k = img.clientWidth / SU.size[0];
    let h = SU.busy ? '<div class="scan"></div>' : '';
    for (const key of Object.keys(SU.names)) {
      const b = REG[key];
      if (!b) continue;
      h += '<div class="rbox ' + (LPOS[key] || (b[1] * k < 18 ? 'low' : '')) + '" data-r="' + key + '" style="left:' + b[0] * k + 'px;top:' + b[1] * k + 'px;width:' + (b[2] - b[0]) * k + 'px;height:' + (b[3] - b[1]) * k + 'px;border-color:' + RCOL[key] + ';box-shadow:0 0 12px ' + RCOL[key] + '88">' +
        '<span style="background:' + RCOL[key] + '">' + esc(SU.names[key]) + '</span><i></i></div>';
    }
    bx.innerHTML = h;
  },
  update() {
    // tarama/test bitince sonucu al: tarama yeni kare + yeni kutular getirir, test kutulara dokunmaz
    if (SU && SU.busy && !S.setup_busy) { const t = SU.testing; SU.busy = false; SU.testing = false; this.load(!t); }
    else if (SU && !SU.busy && S.setup_busy) { SU.busy = true; this.draw(); }
  }
};
function dragStart(e) {
  const box = e.target.closest('.rbox');
  if (!box || !SU || !SU.size) return;
  const img = $('#stage img'), k = img.clientWidth / SU.size[0], key = box.dataset.r;
  drag = { key, k, x: e.clientX, y: e.clientY, b: REG[key].slice(), resize: e.target.tagName === 'I' };
  box.setPointerCapture(e.pointerId);
  e.preventDefault();
}
function dragMove(e) {
  if (!drag) return;
  const dx = Math.round((e.clientX - drag.x) / drag.k), dy = Math.round((e.clientY - drag.y) / drag.k), b = drag.b, W = SU.size[0], Hh = SU.size[1];
  let n;
  if (drag.resize) n = [b[0], b[1], Math.min(W, Math.max(b[0] + 20, b[2] + dx)), Math.min(Hh, Math.max(b[1] + 8, b[3] + dy))];
  else { const w = b[2] - b[0], hh = b[3] - b[1], x = Math.min(W - w, Math.max(0, b[0] + dx)), y = Math.min(Hh - hh, Math.max(0, b[1] + dy)); n = [x, y, x + w, y + hh]; }
  REG[drag.key] = n;
  const el = $('.rbox[data-r="' + drag.key + '"]');
  if (el) { el.style.left = n[0] * drag.k + 'px'; el.style.top = n[1] * drag.k + 'px'; el.style.width = (n[2] - n[0]) * drag.k + 'px'; el.style.height = (n[3] - n[1]) * drag.k + 'px'; }
}

// ------------------------------------------------------------------ küçük pencere (üstte duran özet)
function renderSmall() {
  const s = S, x = s.s, el = $('#page');
  document.title = 'KO Takip küçük';
  if (!x) return put(el, '<div class="kp" data-act="show" title="Tıkla: ana pencere"><div class="hd"><span class="dot"></span>KO Takip</div><div class="sub" style="padding-top:10px">Takip çalışmıyor. Tıkla: ana pencere.</div></div>');
  const r = x.rates[mine() ? 'me' : 'party'], a = s.alarm, cls = a ? (a.kind === 'valuable' ? 'valuable' : (a.active ? 'alarm' : '')) : '';
  const head = a && cls ? (a.kind === 'valuable' ? 'Değerli drop' : 'Uyarı') : (s.running ? (s.paused ? 'Duraklatıldı' : 'Canlı') : 'Durdu');
  const col = cls === 'alarm' ? '#fff' : cls === 'valuable' ? 'var(--gold)' : s.running && !s.paused ? 'var(--green)' : 'var(--amber)';
  const inv = x.inv || {}, me = x.me || {}, mb = x.mobs || {}, tl = tlOf(r.total);
  const lastOf = fFilter === 'valuable' ? feedGroups('valuable')[0] : fFilter === 'items' ? feedRows().find(f => f.kind !== 'coin') : feedRows()[0];
  const lastTxt = lastOf ? (fFilter === 'valuable' ? 'Son değerli: ' + lastOf.who + ' → ' + lastOf.item + ' · ' + ago(lastOf.ts) : 'Son: ' + lastOf.who + ' → ' + lastOf.item) : (fFilter === 'valuable' ? 'Henüz değerli drop yok' : 'Henüz drop yok');
  put(el, '<div class="kp ' + cls + '" data-act="show" title="Tıkla: ana pencere"><div class="hd"><span class="dot" style="background:' + col + ';animation:pulse 1.4s infinite"></span><span>' + head + '</span><span class="sp">' + esc(s.spot || '') + '</span></div>' +
    '<div class="mid"><span class="clk">' + hms(s.clock) + '</span><span class="tot">' + fCoin(r.total) + '</span><span class="mut">' + (r.total_h ? '~' + fCoin(r.total_h) + '/sa' : (mine() ? 'kazancın' : 'parti')) + '</span></div>' +
    '<div class="sub">' + (tl != null && r.total > 0 ? '<b class="cyan">≈ ' + fTL(tl) + ' ₺</b> · ' : '') + 'mob <b>' + fInt(mb.n || 0) + '</b> · env <b>' + (inv.seen && inv.visible ? inv.used + '/' + inv.total : '—') + '</b> · parti <b>' + (x.solo ? 'solo' : (x.party_now == null ? '…' : x.party_now + (x.ref ? '/' + x.ref : ''))) +
    '</b> · can <b style="color:' + (x.state.dead || x.state.selfhp ? 'var(--red)' : 'var(--fg)') + '">' + (me.seen && me.hp != null ? '%' + me.hp : '—') + '</b></div>' +
    '<div class="ln" style="color:' + (cls ? 'var(--fg)' : 'var(--mut)') + '">' + esc(a && cls ? a.time + ' · ' + a.text.replace(/^DEĞERLİ DROP:\s*/, '') : lastTxt) + '</div></div>');
}

// ------------------------------------------------------------------ rapor
// Durdurunca açılan pencere (5.2): önce sonuç (kazanç, saatlik hız, net, mob), sonra nereden geldiği, en sonda yalnızca
// dikkat gerektirenler. Metin raporun tamamı 'Bütün ayrıntılar' altında durur (5.1'e kadar pencere yalnızca o metindi).
function repSummary(q) {
  const tlOn = tlOf(1) != null, me = q.me || {}, pa = q.party || {}, mb = q.mobs || {}, c = q.cost, tl = v => (tlOn && v ? ' · ' + tlTxt(v) : '');
  let h = '<div class="mut" style="margin:-6px 0 12px">' + [q.spot ? '<b style="color:var(--fg)">' + esc(q.spot) + '</b>' : '', esc(q.start) + ' – ' + esc(String(q.end).slice(-5)), dur(q.dur) + ' farm'].filter(Boolean).join(' · ') + '</div>';
  h += '<div class="tiles">' +
    tile('Kazancın', fCoin(me.total), tlTxt(me.total) || 'coin + drop', 'main') +
    tile('Saatte', me.total_h ? '~' + fCoin(me.total_h) : '—', me.total_h ? 'sadece coin ~' + fCoin(me.coin_h) : q.dur < 120 ? 'süre 2 dakikadan kısa' : 'kazanç yok') +
    // (fTL eksi tutarı '0' yazar: masraf kazançtan büyükse işaret ayrıca konur — Canlı'daki net karosu gibi)
    (c ? tile('Masraf düşülünce', c.net != null ? (c.net < 0 ? '−' : '') + fCoin(Math.abs(c.net)) : '—', c.net_tl != null ? '≈ ' + (c.net_tl < 0 ? '−' : '') + fTL(Math.abs(c.net_tl)) + ' ₺ net' : 'masraf ≈ ' + fTL(c.tl) + ' ₺') : '') +
    tile('Kesilen mob', mb.n ? fInt(mb.n) : '—', mb.n && mb.per_h ? 'saatte ' + fInt(mb.per_h) : '') +
    (q.gold_net != null ? tile('Altın net', (q.gold_net >= 0 ? '+' : '−') + fCoin(Math.abs(q.gold_net)), 'cüzdandaki değişim') : '') +
    (!q.solo ? tile('Parti toplamı', fCoin(pa.total), pa.total_h ? 'saatte ~' + fCoin(pa.total_h) : '') : '') + '</div>';
  // sol: kazanç nereden geldi
  const mx = Math.max(me.coin || 0, q.top.length ? q.top[0].value : 0, 1), pct = v => me.total > 0 ? ' · %' + Math.round(v / me.total * 100) : '';
  let a = '<div class="ct">Kazanç nereden geldi</div>' +
    // (ikinci karakterim varsa 'coin'im onun tahmini payını da içerir: 'yerden toplanan' ve 'mob başı' o tutarı anlatmaz)
    barRow('Coin <span class="mut">(' + (q.alts && q.alts.length ? 'topladığın ' + fCoin(q.coin_own) + ' + ikinci karakterinin tahmini payı' : 'yerden toplanan' + (mb.coin_per ? ' · mob başı ' + fInt(mb.coin_per) : '')) + ')</span>', '<b style="color:var(--fg);font-weight:600">' + fCoin(me.coin) + '</b>' + pct(me.coin), (me.coin || 0) / mx * 100, 'var(--line2)');
  for (const t of q.top) a += barRow(esc(t.label) + (t.valuable ? ' <span class="tag valuable">' + KIND.valuable + '</span>' : ''),
    t.n + ' adet · <b style="color:var(--fg);font-weight:600">' + fCoin(t.value) + '</b>' + pct(t.value), t.value / mx * 100);
  if (q.top_rest && q.top_rest.n) a += '<div class="mut" style="font-size:12.5px">ve ' + q.top_rest.n + ' eşya daha: ' + fCoin(q.top_rest.value) + '</div>';
  if (!q.top.length) a += '<div class="mut" style="font-size:13px">' + (q.drops ? 'Düşen ' + q.drops + ' eşyanın hiçbirinin fiyatı yok.' : 'Bu oturumda sana drop düşmedi.') + '</div>';
  if (q.track_value) a += '<div class="mut" style="font-size:12.5px;margin-top:6px">Kazanç dışı eşyalar: ' + fCoin(q.track_value) + ' (kazanca katılmadı)</div>';
  // sağ: değerli droplar, parti, masraf
  let b = '';
  if (q.valuable && q.valuable.length) b += '<div class="card"><div class="ct">Değerli droplar <span class="mut" style="font-weight:400">· ' + q.valuable_n + '</span></div>' +
    q.valuable.map(v => '<div class="replist l"><span class="mut num">' + esc(v.t) + '</span><span>' + esc(v.label) + (q.solo || v.me ? '' : ' <span class="mut">· ' + esc(v.who) + '</span>') + '</span></div>').join('') +
    (q.valuable_n > q.valuable.length ? '<div class="mut" style="font-size:12.5px">son ' + q.valuable.length + ' tanesi gösteriliyor</div>' : '') + '</div>';
  if (q.people && q.people.length > 1) {
    const ppl = q.people.slice().sort((x, y) => y.value - x.value), pm = Math.max(ppl[0].value, 1);
    b += '<div class="card"><div class="ct">Parti</div>' + ppl.map(p => barRow(esc(p.who) + (p.me ? ' <span class="mut">(sen)</span>' : ''), (p.n ? p.n + ' eşya · ' : '') + '<b style="color:var(--fg);font-weight:600">' + fCoin(p.value) + '</b>', p.value / pm * 100, p.me ? 'var(--gold)' : 'var(--line2)')).join('') + '</div>';
  }
  if (c && c.rows.length) b += '<div class="card"><div class="ct">Masraf <span class="mut" style="font-weight:400">· ≈ ' + fTL(c.tl) + ' ₺</span></div>' +
    c.rows.map(r => '<div class="replist"><span>' + esc(r.label) + ' <span class="mut">· ' + (r.k === 'genie' ? dur(r.n) : r.n + ' adet') + '</span></span><span class="mut num">' + (r.tl != null ? fTL(r.tl) + ' ₺' : r.coin != null ? fCoin(r.coin) : '—') + '</span></div>').join('') + '</div>';
  h += '<div class="' + (b ? 'g2' : '') + '"><div class="card">' + a + '</div>' + (b ? '<div class="col">' + b + '</div>' : '') + '</div>';
  // dikkat: yalnızca varsa
  const ev = q.events || {}, uyari = (q.warn || []).length || (ev.rows || []).length;
  if (uyari) h += '<div class="card repwarn" style="margin-top:12px"><div class="ct">Dikkat</div>' +
    (ev.rows && ev.rows.length ? '<div class="mut" style="font-size:13px;margin-bottom:6px">Olaylar: ' + esc(ev.text) + '</div>' + ev.rows.map(r => '<div class="replist l"><span class="mut num">' + esc(r[0]) + '</span><span>' + esc(r[1]) + '</span></div>').join('') : '') +
    (q.warn || []).map(t => '<div class="repnote">' + esc(t) + '</div>').join('') + '</div>';
  else h += '<div class="mut" style="font-size:13px;margin-top:12px">Uyarı yok: oturum boyunca kaçan satır ya da sorun görülmedi.</div>';
  return h;
}
async function showReport() {
  let j;
  try { j = await get('/api/report_text'); } catch (e) { return; }
  if (!j.text) return;
  let ozet = '';
  try { ozet = j.sum ? repSummary(j.sum) : ''; } catch (e) { report('rapor özeti', e); }
  modal('<h2>Oturum özeti</h2>' + ozet + '<details class="repraw"' + (ozet ? '' : ' open') + '><summary>Bütün ayrıntılar (metin rapor)</summary><pre id="rep">' + esc(j.text) + '</pre></details>' +
    '<div class="mut" style="font-size:13px;margin:10px 0 14px">Kaydedildi: Raporlar\\' + esc(j.name) + ' (.txt · .html · .csv) · Geçmiş sayfasına eklendi</div>' +
    '<div style="display:flex;flex-wrap:wrap;gap:8px"><button class="btn gold" data-act="close">Tamam</button><button class="btn" id="rep-copy">Metni kopyala</button><button class="btn ghost" data-act="repview">Ayrıntılı rapor</button><button class="btn ghost" data-act="open" data-v="reports">Klasörü aç</button></div>', true);
  $('#rep-copy').onclick = () => { navigator.clipboard.writeText(j.text).then(() => toast('Kopyalandı')); };
  const d = $('#modal .dlg'); if (d) d.scrollTop = 0;      // (pencere açılınca alttaki düğme odaklanır: özet baştan görünsün)
}
// Ayrıntılı (html) rapor uygulamanın İÇİNDE açılır. 4.15'e kadar yeni pencerede açılıyordu: Edge bunu uygulama
// penceresi yerine sekmeli, adres çubuklu normal bir tarayıcı penceresinde açtığı için uygulama görev çubuğunda
// 'Edge' gibi görünüyor, o pencere uygulama kapanınca da açık kalıp çalışmayan bir sayfa gösteriyordu.
function reportView(id) {
  const src = '/api/report?' + (id ? 'id=' + encodeURIComponent(id) + '&' : '') + 'k=' + encodeURIComponent(KEY);
  modal('<div class="repbar"><b>Ayrıntılı rapor</b><span class="grow"></span><button class="btn sm ghost" id="repv-home" title="Görüntüye tıkladıysan rapora döner">Raporun başı</button>' +
    '<button class="btn sm ghost" data-act="open" data-v="reports">Klasörü aç</button><button class="btn sm gold" data-act="close">Kapat</button></div>' +
    '<iframe id="repv" title="Ayrıntılı rapor" src="' + src + '"></iframe>', 'full');
  const f = $('#repv');
  $('#repv-home').onclick = () => { f.src = src; };
  f.onload = () => { try { f.contentDocument.addEventListener('keydown', e => { if (e.key === 'Escape') closeModal(); }); } catch (e) { } };   // Esc, odak raporun içindeyken de kapatsın
}

// ------------------------------------------------------------------ tıklamalar
const ACT = {
  async start() { const r = await act('start'); if (r && !r.ok) toast(r.msg, true); iv = null; },
  async stop() { const r = await act('stop'); if (r) { iv = null; setTimeout(showReport, 300); } },
  async resume() { const r = await act('resume'); if (r && !r.ok) toast(r.msg, true); iv = null; },
  async resume_finish() { const r = await act('resume_finish'); iv = null; if (r && r.ok) setTimeout(showReport, 300); else toast('Oturum raporlanamadı (ayrıntı: hata_kaydi.txt).', true); },
  async resume_drop() { await act('resume_drop'); iv = null; },
  pause: () => act('pause'), ack: () => act('ack'), report: showReport, close: closeModal,
  async scope(v) { scope = v; await act('scope', { scope: v }); render(); },
  dfilter(v) { dFilter = v; PAGES.droplar.update(); },
  // Drop'lar tablosu: başlığa tıkla -> o sütuna göre sırala (sayılar önce büyükten küçüğe, ad önce A'dan Z'ye); bir daha -> ters; üçüncü -> kapalı
  dsort(v) {
    const ilk = v === 'label' ? '+' : '-', ters = ilk === '+' ? '-' : '+';
    dSort = dSort === v + ilk ? v + ters : dSort === v + ters ? '' : v + ilk;
    sLock = Date.now() + 2500; act('drops_sort', { v: dSort }); PAGES.droplar.update();
  }, ifilter(v) { iFilter = v; PAGES.esyalar.draw(); },
  ffilter(v) { fFilter = v; fLock = Date.now() + 2500; act('feed_filter', { v }); render(); },      // 'Son droplar': Tümü / Eşyalar / Değerli
  gbdlg: () => gbDialog(), goto(v) { closeModal(); location.hash = '#/' + v; },
  goal: () => goalDialog(), efilter(v) { eFilter = v; PAGES.olaylar.update(); },
  detail() { detail = !detail; dLock = Date.now() + 2500; act('pref', { k: 'live_detail', v: detail }); render(); },   // Canlı: durum şeridinin ayrıntı kartları
  setgo(v) { setTab = +v; const q = $('#setq'); if (q) q.value = ''; PAGES.ayarlar.show(); $('#page').scrollTop = 0; },      // Ayarlar: bölüm seç
  costdlg: () => costDialog(), spotrate: v => spotRateDialog(v),
  costfree(v, el) { cfLock[v] = { v: !el.checked, t: Date.now() + 2500 }; act('cost_member', { name: v, free: !el.checked }); },      // Masraf penceresi: üye masraf yapıyor / yapmıyor
  tgmenu: async () => { if (await act('tg_menu')) toast('Menü Telegram’a gönderildi'); },
  async calltest() { const c = await act('cfg_save', { cfg: PAGES.ayarlar.collect() }); if (!c) return; CFG = c.cfg; if (PAGES.ayarlar.dirty()) toast('Ayarlardaki değişiklikler de kaydedildi'); PAGES.ayarlar.rebase(); if (await act('call_test')) toast('Deneme araması başlatıldı… sonuç aşağıdaki satırda.'); },
  // İkinci Telegram hesabı: önce ayarlar kaydedilir, sonra giriş kodu istenir; kod / şifre açılan pencereye yazılır
  async ublogin() { const c = await act('cfg_save', { cfg: PAGES.ayarlar.collect() }); if (!c) return; CFG = c.cfg; if (PAGES.ayarlar.dirty()) toast('Ayarlardaki değişiklikler de kaydedildi'); PAGES.ayarlar.rebase(); toast('Telegram’a bağlanılıyor…'); const r = await act('ub_login'); if (r) ubStep(r.ub); },
  async ubcheck() { const c = await act('cfg_save', { cfg: PAGES.ayarlar.collect() }); if (!c) return; CFG = c.cfg; if (PAGES.ayarlar.dirty()) toast('Ayarlardaki değişiklikler de kaydedildi'); PAGES.ayarlar.rebase(); const r = await act('ub_check'); if (r) toast(r.ub.label); },
  async ublogout() { if (confirm('İkinci hesabın bu bilgisayardaki oturumu kapatılsın ve oturum dosyası silinsin mi?')) { const r = await act('ub_logout'); if (r) toast(r.ub.label); } },
  minitoggle: () => act('mini'), kucuktoggle: () => act('kucuk'),
  item: v => itemDialog(v), drop: v => dropDialog(v), person: v => personDialog(v), newitem: () => itemDialog(''),
  shot: v => modal('<img alt="Olay anı" src="/api/shot?f=' + encodeURIComponent(v) + '&k=' + encodeURIComponent(KEY) + '" style="max-width:100%;display:block"><div style="margin-top:12px"><button class="btn gold" data-act="close">Kapat</button></div>', true),
  open: v => act('open', { what: v }),
  hsel(v, el) { el.checked ? hSel.add(v) : hSel.delete(v); PAGES.gecmis.draw(); },
  async hdel() { if (hSel.size && confirm(hSel.size + ' oturum geçmişten silinsin mi? Rapor dosyaları kalır.')) { await act('hist_delete', { ids: Array.from(hSel) }); hSel = new Set(); PAGES.gecmis.load(); } },
  hrep: v => reportView(v), repview: () => reportView(''),
  async hflag(v) { const x = H.sessions.find(s => s.id === v); if (x && await act('hist_flag', { id: v, nf: !x.nf })) PAGES.gecmis.load(); },
  lootdlg: v => lootDialog(v), lootitem: v => itemDialog(v),
  async lootstack(v, el) { if (await act('item_stack', { name: v, on: !!el.dataset.on })) PAGES.toplama.load(); },
  async hren(v) { const cur = (H.sessions.find(s => s.id === v) || {}).spot || '', n = prompt('Spot adı:', cur); if (n != null) { await act('hist_rename', { id: v, spot: n }); PAGES.gecmis.load(); } },
  async cfgsave() { const r = await act('cfg_save', { cfg: PAGES.ayarlar.collect() }); if (r) { CFG = r.cfg; setDraft = null; delete html.set; toast('Ayarlar kaydedildi'); PAGES.ayarlar.load(); } },
  cfgdiscard() { setDraft = null; delete html.set; PAGES.ayarlar.load(); toast('Değişikliklerden vazgeçildi'); },   // (html.set silinmezse aynı HTML yeniden yazılmaz, alanlar eski hâline dönmez)
  tgconnect: () => act('tg_connect', { token: ($('#set [data-k="tg_token"]') || {}).value }), tgtest: () => act('tg_test'),
  updcheck: () => act('upd_check'),
  ocrretry: () => act('ocr_retry'),
  async mktnow() {                                           // Ayarlar'daysa önce formdaki anahtar / sunucu kaydedilir, sonra sorulur
    if (route === 'ayarlar' && $('#set')) { const c = await act('cfg_save', { cfg: PAGES.ayarlar.collect() }); if (!c) return; CFG = c.cfg; if (PAGES.ayarlar.dirty()) toast('Ayarlardaki değişiklikler de kaydedildi'); PAGES.ayarlar.rebase(); }
    const r = await act('market_now'); if (r) toast(r.ok ? 'Piyasa fiyatları soruluyor… ilerleme satırda görünür.' : 'Şu an sorulamıyor (ayrıntı satırda).');
  },
  updinstall() { if (!S.upd.available) return act('upd_check'); if (confirm('KO Takip v' + S.v + ' → v' + S.upd.version + ' güncellensin mi?\n\nUygulama kapanıp yeni sürümle yeniden açılır; ayarların ve verilerin aynen kalır.' + (S.running ? '\n\nTakip sürüyor: rapor kaydedilir, güncellemeden sonra takip kendiliğinden yeniden başlar.' : ''))) act('upd_install'); },
  quit() { if (confirm('KO Takip kapatılsın mı?' + (S.running ? ' Takip durdurulup rapor kaydedilir.' : ''))) act('quit'); },
  async scan() { if (SU && await act('scan', { detect: true })) { SU.busy = true; SU.testing = false; SU.test = null; PAGES.kurulum.draw(); } },
  async rsave() { if (REG && await act('regions_save', { regions: REG })) toast('Bölgeler kaydedildi'); },
  async rtest() { if (SU && REG && await act('test', { regions: REG })) { SU.busy = true; SU.testing = true; PAGES.kurulum.draw(); } },
  show: () => act('show')
};
document.addEventListener('click', e => {
  const el = e.target.closest('[data-act]');
  if (!el) return;
  const f = ACT[el.dataset.act];
  if (f) { if (el.tagName !== 'INPUT') e.preventDefault(); f(el.dataset.v, el); }
});
document.addEventListener('pointerdown', e => { if (e.target.closest('.rbox')) dragStart(e); });
document.addEventListener('pointermove', dragMove);
document.addEventListener('pointerup', () => { drag = null; });
$('#modal').addEventListener('click', e => { if (e.target.id === 'modal') closeModal(); });
document.addEventListener('keydown', e => { if (e.key === 'Escape' && !$('#modal').hidden) closeModal(); });
window.addEventListener('resize', () => { if (route === 'kurulum') PAGES.kurulum.boxes(); });

function setRoute() {
  // (5.4) Ayarlar'dan çıkılırken kaydedilmemiş değişiklikler taslak olarak saklanır (dönünce yerinde durur)
  if (route === 'ayarlar' && $('#set [data-k]') && PAGES.ayarlar.base) setDraft = PAGES.ayarlar.dirty() ? PAGES.ayarlar.collect() : null;
  const r = (location.hash || '').replace(/^#\/?/, '') || 'canli';
  route = PAGES[r] ? r : 'canli';
  if (WIN === 'kucuk') return;
  PAGES[route].enter($('#page'));
  $('#page').scrollTop = 0;                             // yeni sayfa en üstten başlasın (kaydırma kabı ortak)
  if (S) render();
}
window.addEventListener('hashchange', setRoute);
if (WIN === 'kucuk') { document.body.classList.add('kucuk'); document.title = 'KO Takip küçük'; }
else {
  $('#ver').onclick = () => { location.hash = '#/ayarlar'; if (S && S.upd.available) ACT.updinstall(); else act('upd_check'); };
  $('#b-mute').onclick = () => act('mute');
  $('#b-mini').onclick = () => act('mini');             // oyun üstü saydam gösterge
  $('#b-kucuk').onclick = () => act('kucuk');           // üstte duran özet pencere
  $('#b-top').onclick = () => act('topmost', { on: !(S && S.topmost) });
  const spotRates = {};
  let spotRatesAt = 0;
  const commitSpot = async name => { const r = await act('spot', { name }); if (r) { $('#spot').value = r.spot; if (S) { S.spot = r.spot; S.spots = r.spots; } } };
  combo($('#spotbox'), {
    items: () => S ? S.spots : [], cur: () => S ? (S.spot || '') : '', allowNew: true,
    right: n => { const r = spotRates[n]; return r ? '~' + fCoin(r.rate) + '/sa · ' + r.n + ' oturum' : ''; },
    emptyText: 'Henüz spot yok. Bir ad yazıp Enter’a bas.',
    onOpen: async redraw => {                       // spotların geçmiş ortalaması (dakikada en çok bir kez sorulur)
      if (Date.now() - spotRatesAt < 60000) return;
      spotRatesAt = Date.now();
      try { const h = await get('/api/history'); for (const s of h.spots) spotRates[s.spot] = s; redraw(); } catch (e) { /* ortalamasız göster */ }
    },
    pick: commitSpot, onBlur: v => { if (S && v !== (S.spot || '')) commitSpot(v); }
  });
}
setRoute();
poll();
})();
