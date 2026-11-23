/* KO Takip — yeni arayüz (tek dosya, kütüphanesiz). Sunucu: webserver.py; durum ~0,7 sn'de bir /api/state'ten çekilir. */
(() => {
'use strict';
const Q = new URLSearchParams(location.search), KEY = Q.get('k') || '', WIN = Q.get('w') === 'mini' ? 'mini' : 'main';
const $ = (s, el) => (el || document).querySelector(s);
const $$ = (s, el) => Array.from((el || document).querySelectorAll(s));
const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const fInt = n => Math.round(n || 0).toString().replace(/\B(?=(\d{3})+(?!\d))/g, '.');
const fCoin = n => { n = Math.round(n || 0); const a = Math.abs(n); return a >= 1e6 ? (n / 1e6).toFixed(2).replace('.', ',') + 'M' : a >= 1e4 ? Math.round(n / 1000) + 'K' : fInt(n); };
const hms = s => { s = Math.max(0, Math.floor(s || 0)); const p = n => String(n).padStart(2, '0'); return p(Math.floor(s / 3600)) + ':' + p(Math.floor(s % 3600 / 60)) + ':' + p(s % 60); };
const dur = s => { const m = Math.round(s / 60); return m >= 60 ? Math.floor(m / 60) + ' sa ' + (m % 60) + ' dk' : m + ' dk'; };
const dt = t => { const d = new Date(t * 1000), p = n => String(n).padStart(2, '0'); return p(d.getDate()) + '.' + p(d.getMonth() + 1) + ' ' + p(d.getHours()) + ':' + p(d.getMinutes()); };
const KIND = { normal: 'Normal', valuable: 'Değerli', track: 'Kazanç dışı', junk: 'Değersiz', unknown: 'Tanınmayan', coin: 'Coin' };
const TABS = [['canli', 'Canlı'], ['droplar', "Drop'lar"], ['olaylar', 'Olaylar'], ['esyalar', 'Eşyalar'], ['gecmis', 'Geçmiş'], ['ayarlar', 'Ayarlar'], ['kurulum', 'Kurulum']];

let S = null, ITEMS = [], FEED = [], EVENTS = [], lastEv = 0, iv = null, route = '', scope = 'me', seenFeed = 0, unread = 0;
const html = {};                                   // kap -> son yazılan html (aynıysa DOM'a dokunma)
function put(el, h) { if (!el) return; const k = el.id || el.dataset.k; if (html[k] !== h) { html[k] = h; el.innerHTML = h; } }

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
  m.innerHTML = '<div class="dlg' + (wide ? ' wide' : '') + '" role="dialog" aria-modal="true">' + h + '</div>';
  m.hidden = false;
  const f = $('input,select,button', m); if (f) f.focus();
}
function closeModal() { $('#modal').hidden = true; $('#modal').innerHTML = ''; }

// ------------------------------------------------------------------ döngü
let lastOk = 0, fails = 0;
async function poll() {
  let s = null, err = null;
  try { s = await get('/api/state?w=' + WIN + '&ev=' + lastEv + (iv == null ? '' : '&iv=' + iv)); } catch (e) { err = e; }
  if (s) {
    fails = 0; lastOk = Date.now();
    S = s;
    scope = s.scope || 'me';
    if (s.items) { ITEMS = s.items; FEED = s.feed || []; iv = s.s.iv; }
    if (!s.s) { ITEMS = []; FEED = []; iv = null; }
    for (const e of s.events || []) { EVENTS.unshift(e); lastEv = Math.max(lastEv, e.id); if (route !== 'olaylar' && (e.kind === 'alarm' || e.kind === 'warn')) unread++; }
    if (EVENTS.length > 600) EVENTS.length = 600;
    // Çizim hatası bağlantı hatası DEĞİLDİR: ayrı yakalanır, metniyle gösterilir ve uygulamaya bildirilir.
    try { render(); } catch (e) { report('çizim:' + route, e); put($('#foot'), '<span class="bad">Arayüz hatası: ' + esc(e && e.message || e) + ' (arayuz_teshis.txt’ye yazıldı)</span>'); }
  } else if (++fails >= 2 || err.status) connLost(err);
  setTimeout(poll, WIN === 'mini' ? 1000 : 700);
}
function connLost(err) {
  const t = lastOk ? new Date(lastOk).toLocaleTimeString('tr-TR') : '';
  let head = 'BAĞLANTI YOK', msg;
  if (err.status === 403) { head = 'ESKİ PENCERE'; msg = 'Bu pencere uygulamanın önceki açılışından kalmış. Kapat; KO Takip’i yeniden açınca (ya da tepsi simgesine tıklayınca) yeni pencere gelir.'; }
  else if (err.status) msg = 'Uygulama hata verdi (' + err.status + '). Ayrıntı uygulama klasöründeki hata_kaydi.txt dosyasında.';
  else msg = 'KO Takip kapanmış ya da yanıt vermiyor' + (t ? ' (son yanıt ' + t + ')' : '') + '. Ekrandaki sayılar güncellenmiyor. Uygulamayı yeniden aç; bu pencere kapanır, yenisi açılır.';
  document.body.classList.remove('alarm');
  if (WIN === 'mini') return put($('#page'), '<div class="mini"><div class="hd" style="background:#2A1F12;color:#F2D9A8">' + head + '</div><div class="mid mut" style="font-size:12px">' + esc(msg) + '</div></div>');
  put($('#alarm'), '<div class="ban past" role="alert"><div class="t">' + head + '</div><div>' + esc(msg) + '</div></div>');
  put($('#foot'), '<span class="bad">' + esc(msg) + '</span>');
}

function render() {
  if (WIN === 'mini') return renderMini();
  const s = S, x = s.s;
  document.body.classList.toggle('alarm', !!(s.alarm && s.alarm.kind === 'alarm' && s.alarm.active));
  // üst çubuk
  const v = $('#ver');
  v.textContent = s.upd.available ? '⬆ v' + s.upd.version + ' hazır — güncelle' : 'v' + s.v;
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
  $('#b-mini').classList.toggle('on', s.mini);
  // uyarı şeridi
  let ban = '';
  if (s.alarm) {
    const a = s.alarm, cls = a.kind === 'valuable' ? 'valuable' : (a.active ? 'alarm' : 'past');
    ban = '<div class="ban ' + cls + '" role="alert"><div class="t">' + (a.kind === 'valuable' ? 'DEĞERLİ DROP' : (a.active ? 'UYARI' : 'SON UYARI')) + '</div><div>' + esc(a.text.replace(/^DEĞERLİ DROP:\s*/, '')) +
      '</div><div class="sub">' + esc(a.time) + (a.kind !== 'valuable' && !a.active ? ' · şu an normal' : '') + '</div><div class="grow"></div><button class="btn ghost" data-act="ack">Tamam, gördüm</button></div>';
  }
  put($('#alarm'), ban);
  put($('#tabs'), TABS.map(([k, t]) => '<a href="#/' + k + '"' + (k === route ? ' class="on" aria-current="page"' : '') + '>' + t + (k === 'olaylar' && unread ? '<span class="badge">' + unread + '</span>' : '') + '</a>').join(''));
  put($('#foot'), x ? '<span>' + esc(x.dbg) + '</span><span class="last">' + (x.last ? 'son satır: ' + esc(x.last) : '') + '</span>' : '<span>Hazır: Kurulum → Otomatik bul → Başlat</span>');
  try { (PAGES[route] || PAGES.canli).update(); }
  catch (e) { report('sayfa:' + route, e); put($('#foot'), '<span class="bad">Bu sayfa çizilirken hata oluştu: ' + esc(e && e.message || e) + ' (arayuz_teshis.txt’ye yazıldı)</span>'); }
}

// ------------------------------------------------------------------ ortak hesaplar
const mine = () => scope !== 'party';
function people() { return ITEMS.filter(p => !mine() || p.me); }
function topItems() {
  const m = {};
  for (const p of people()) for (const r of p.rows) {
    if (r.kind === 'coin' || r.kind === 'track' || !r.value) continue;
    const o = m[r.label] || (m[r.label] = { n: 0, v: 0 });
    o.n += +r.n || 0; o.v += r.value;
  }
  return Object.entries(m).sort((a, b) => b[1].v - a[1].v).slice(0, 6);
}
const feedRows = () => FEED.filter(f => !mine() || f.who === (S.s && S.s.main));
const scopeSeg = () => '<div class="seg gold" role="group" aria-label="Kimin kazancı"><button data-act="scope" data-v="me" class="' + (mine() ? 'on' : '') + '">Ben</button><button data-act="scope" data-v="party" class="' + (mine() ? '' : 'on') + '">Parti</button></div>';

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
    if (st.isNew) h += '<div class="opt new' + (st.act === st.list.length ? ' act' : '') + '" role="option" data-i="' + st.list.length + '"><span class="nm">“' + esc(val) + '”</span><span class="rt">yeni olarak ekle ↵</span></div>';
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
PAGES.canli = {
  enter(el) { el.innerHTML = '<div id="live"></div>'; delete html.live; },
  update() {
    const s = S, x = s.s, el = $('#live');
    if (!el) return;
    if (!x) {
      return put(el, '<div class="row"><div class="card hud" style="flex:1 1 420px"><div class="lbl">Oturum</div><div class="big clock">00:00:00</div>' +
        '<button class="btn big green" data-act="start">Takibi başlat</button> <a class="btn big ghost" href="#/kurulum">Kurulum</a>' +
        '<p class="mut" style="margin:14px 0 0;max-width:640px">İlk kullanımda Kurulum sayfasında “Otomatik bul” ile bölgeleri buldur, sonra başlat. Oyun açık olmalı; önüne pencere gelebilir ama oyunu simge durumuna küçültme.</p></div></div>');
    }
    const r = x.rates[mine() ? 'me' : 'party'], st = x.state, me = x.me || {};
    const live = s.running ? (s.paused ? ['DURAKLATILDI', 'var(--amber)'] : (x.active.length ? ['UYARI', 'var(--red)'] : ['CANLI', 'var(--green)'])) : ['DURDU', 'var(--mut)'];
    let h = '<div class="row">';
    // oturum
    h += '<div class="card hud" style="flex:1 1 300px"><div class="live"><span class="dot" style="background:' + live[1] + '"></span><span style="color:' + live[1] + '">' + live[0] + '</span><span class="mut">· OTURUM</span></div>' +
      '<div class="big clock">' + hms(s.clock) + '</div><div style="display:flex;flex-wrap:wrap;gap:8px">';
    if (s.running) h += '<button class="btn" data-act="pause">' + (s.paused ? 'Devam et' : 'Duraklat') + '</button><button class="btn red" data-act="stop">Durdur ve rapor al</button>';
    else h += '<button class="btn green" data-act="start">Yeni takip başlat</button>' + (s.report ? '<button class="btn" data-act="report">Raporu göster</button>' : '');
    h += '</div></div>';
    // kazanç
    h += '<div class="card hud" style="flex:1.5 1 400px"><div style="display:flex;align-items:center;gap:12px"><div class="lbl">' + (mine() ? 'Tahmini kazancın' : 'Partinin tahmini kazancı') + '</div><div class="grow"></div>' + scopeSeg() + '</div>' +
      '<div class="big money">' + fInt(r.total) + '</div><div class="rates">' +
      '<div class="rate"><div class="v good">' + (r.total_h ? '~' + fCoin(r.total_h) : '—') + '</div><div class="k">saatte · coin + drop</div></div>' +
      '<div class="rate"><div class="v gold">' + (r.coin_h ? '~' + fCoin(r.coin_h) : '—') + '</div><div class="k">saatte · sadece coin</div></div></div>' +
      '<div style="display:flex;flex-wrap:wrap;gap:8px"><span class="pill"><span class="mut">Coin </span><b>' + fInt(r.coin) + '</b>' + (!mine() && x.est_on ? ' <span class="mut">(diğerleri tahmini)</span>' : '') + '</span>' +
      '<span class="pill"><span class="mut">Drop </span><b>' + fInt(r.items) + '</b></span>';
    if (mine() && x.gold_net != null) h += '<span class="pill"><span class="mut">Altın net </span><b class="' + (x.gold_net >= 0 ? 'good' : 'bad') + '">' + (x.gold_net >= 0 ? '+' : '−') + fInt(Math.abs(x.gold_net)) + '</b></span>';
    if (s.gb && s.gb.on && s.gb.buy && s.gb.coin) {            // kazancın TL karşılığı (GB alış fiyatıyla)
      const tl = v => { v = v / s.gb.coin * s.gb.buy; return v >= 100 ? fInt(v) : v.toFixed(2).replace('.', ','); };
      const rate = fInt(s.gb.buy) + ' TL';
      h += '<span class="pill" title="1 GB = ' + fInt(s.gb.coin) + ' coin · GB alış fiyatı ' + rate + ' (EnUcuzGB)"><span class="mut">TL karşılığı </span>' +
        (r.total > 0 ? '<b class="good">≈ ' + tl(r.total) + ' TL</b>' + (r.total_h ? '<span class="mut"> · saatte ≈ ' + tl(r.total_h) + ' TL</span>' : '') : '<span class="mut">GB ' + rate + '</span>') + '</span>';
    }
    const tv = mine() ? x.track_me : x.track_value;
    if (tv) h += '<span class="pill"><span class="mut">Kazanç dışı </span><b class="cyan">' + fInt(tv) + '</b></span>';
    h += '</div>';
    if (x.bench) h += '<div class="mut" style="margin-top:10px;font-size:13px">' + (x.bench.pct == null ? 'Bu spotun ortalaması ~' + fCoin(x.bench.avg) + '/sa (' + x.bench.n + ' oturum); kıyas 10 dakikadan sonra.' :
      'Bu spotun ortalamasına göre <b class="' + (x.bench.pct >= 0 ? 'good' : 'bad') + '">%' + Math.abs(x.bench.pct) + (x.bench.pct >= 0 ? ' üstünde' : ' altında') + '</b> (ort. ~' + fCoin(x.bench.avg) + '/sa, ' + x.bench.n + ' oturum)') + '</div>';
    h += '</div>';
    // karakter
    const dead = st.dead, hpTxt = me.cur != null && me.max ? me.cur + ' / ' + me.max : (me.hp != null ? '%' + me.hp : '—');
    h += '<div class="card hud" style="flex:1 1 300px"><div style="display:flex;align-items:baseline;gap:8px"><div class="big" style="font-size:26px">' + esc(x.main) + '</div><div class="grow"></div>' +
      '<b class="' + (dead ? 'bad' : (st.selfhp ? 'warn' : 'good')) + '" style="font-size:12px">' + (dead ? 'ÖLDÜ' : (st.selfhp ? 'CAN DÜŞÜK' : 'Hayatta')) + '</b></div>';
    if (me.seen) h += '<div style="margin-top:12px"><div style="display:flex;justify-content:space-between;font-size:12px" class="mut"><span>CAN</span><span class="num" style="color:var(--fg)">' + hpTxt + '</span></div><div class="bar hp"><i style="width:' + (me.hp || 0) + '%"></i></div>' +
      '<div style="display:flex;justify-content:space-between;font-size:12px;margin-top:8px" class="mut"><span>MANA</span><span class="num" style="color:var(--fg)">%' + (me.mp || 0) + '</span></div><div class="bar mp"><i style="width:' + (me.mp || 0) + '%"></i></div></div>';
    else h += '<div class="mut" style="margin-top:12px;font-size:13px">Can/mana barları okunmuyor (Kurulum → Otomatik bul).</div>';
    const con = st.game ? ['Oyun kapalı', 'bad'] : st.frozen ? ['Oyun dondu', 'bad'] : st.dc ? ['Koptu', 'bad'] : ['Bağlı', 'good'];
    let gen = '';
    if (x.genie_on) { const g = x.genie; gen = '<span><b class="' + (!g || g.running == null ? 'mut' : g.running ? 'good' : 'bad') + '">' + (!g || g.running == null ? 'bilinmiyor' : g.running ? 'Açık' : 'KAPALI') + '</b> · Genie</span>'; }
    h += '<div style="display:flex;flex-wrap:wrap;gap:14px;margin-top:12px;font-size:12px" class="mut"><span><b class="' + con[1] + '">' + con[0] + '</b> · bağlantı</span>' + gen + '</div></div></div>';
    // alt sıra
    h += '<div class="row" style="margin-top:14px;align-items:stretch"><div style="flex:1 1 260px;min-width:0;display:flex;flex-direction:column;gap:14px">';
    // parti
    h += '<div class="card"><div style="display:flex;justify-content:space-between;align-items:baseline;margin-bottom:10px"><div class="lbl">Parti</div><div class="big" style="font-size:20px">' +
      (x.solo ? 'Solo' : (x.party_now == null ? '…' : x.party_now + (x.ref ? ' / ' + x.ref : ''))) + '</div></div>';
    if (x.party_hp.length) for (const m of x.party_hp) h += '<div style="margin-bottom:10px"><div style="display:flex;justify-content:space-between;font-size:13px;margin-bottom:3px"><span>' + esc(m.name) + (m.name === x.main ? ' <span class="mut">(sen)</span>' : '') +
      '</span><span class="mut num">%' + m.pct + '</span></div><div class="bar thin"><i style="width:' + m.pct + '%;background:' + (m.low ? 'var(--amber)' : 'var(--red)') + '"></i></div></div>';
    else h += '<div class="mut" style="font-size:13px">' + (x.solo ? 'Partide değilsin.' : 'Parti paneli okunuyor…') + '</div>';
    h += '</div>';
    // envanter
    const inv = x.inv || {};
    h += '<div class="card"><div style="display:flex;justify-content:space-between;align-items:baseline;margin-bottom:10px"><div class="lbl">Envanter</div><div class="big" style="font-size:20px">' + (inv.seen && inv.visible ? inv.used + ' / ' + inv.total : '—') + '</div></div>';
    if (!x.inv_on) h += '<div class="mut" style="font-size:13px">Envanter takibi kapalı.</div>';
    else if (inv.seen && inv.visible) {
      h += '<div class="inv">';
      for (let i = 0; i < inv.total; i++) h += '<i class="' + (i < inv.used ? 'f' : '') + '"></i>';
      const free = inv.total - inv.used;
      h += '</div><div class="mut" style="font-size:12px;margin-top:10px">' + free + ' boş slot' + (inv.eta ? ' · bu hızla ~' + Math.max(1, Math.round(inv.eta / 60)) + ' dk sonra dolar' : '') + '</div>';
    } else h += '<div class="mut" style="font-size:13px">' + (inv.seen ? 'Envanter penceresi kapalı; açılınca okunur.' : 'Envanter penceresini oyunda açık tut.') + '</div>';
    h += '</div></div>';
    // akış
    const fr = feedRows().slice(0, 40), newest = fr.length ? fr[0].ts : 0;
    h += '<div class="card" style="flex:2.2 1 460px;padding:0;display:flex;flex-direction:column"><div style="display:flex;align-items:center;gap:10px;padding:12px 16px;border-bottom:1px solid var(--line)"><div class="lbl">Loot akışı</div><div class="grow"></div>' +
      '<span class="mut" style="font-size:12px">' + (x.drops30 ? 'son 30 dk: ' + x.drops30 + ' drop' : '') + '</span><a href="#/droplar" style="font-size:13px">Kişiye göre tablo</a></div><div class="feed" style="flex:1;overflow:auto;max-height:520px">';
    if (!fr.length) h += '<div class="empty">Henüz drop yok. Coin ve eşya satırları okundukça burada akar.</div>';
    for (const f of fr) h += '<div class="it k-' + f.kind + (f.ts > seenFeed && seenFeed ? ' new' : '') + '"><span class="t num">' + f.t + '</span><span class="pip"></span><span class="nm">' + esc(f.item) + (f.kind === 'unknown' ? ' ?' : '') +
      '</span><span class="who">' + esc(f.who) + '</span><span class="val" style="color:' + (f.kind === 'valuable' ? 'var(--gold)' : f.kind === 'track' ? 'var(--cyan)' : 'inherit') + '">' +
      (f.kind === 'coin' ? '+' + fCoin(f.value) : f.value ? fCoin(f.value) : '—') + '</span></div>';
    seenFeed = Math.max(seenFeed, newest) || 1;
    h += '</div></div>';
    // sağ sütun
    h += '<div style="flex:1 1 260px;min-width:0;display:flex;flex-direction:column;gap:14px"><div class="card"><div class="lbl" style="margin-bottom:10px">Saatlik kazanç <span style="text-transform:none;letter-spacing:0;font-weight:400">· <span style="color:var(--gold)">■</span> coin <span style="color:#8A6D1F">■</span> drop</span></div>';
    const hrs = (x.hourly && x.hourly[mine() ? 'me' : 'party'] || []).slice(-8), mx = Math.max(1, ...hrs.map(a => a[0] + a[1]));
    if (hrs.some(a => a[0] + a[1] > 0)) {
      h += '<div class="hours">';
      const off = (x.hourly[mine() ? 'me' : 'party'] || []).length - hrs.length;
      hrs.forEach((a, i) => { const tot = a[0] + a[1], last = i === hrs.length - 1;
        h += '<div class="h' + (last ? '' : ' past') + '"><div class="num" style="font-size:15px;font-weight:600;color:' + (last ? 'var(--gold)' : '#B8C0CC') + '">' + fCoin(tot) + '</div><div class="col" style="height:' + Math.max(2, Math.round(tot / mx * 84)) + 'px">' +
          '<div class="ci" style="flex:' + a[1] + '"></div><div class="cc" style="flex:' + a[0] + '"></div></div><div class="mut" style="font-size:12px">' + (off + i + 1) + '. sa</div></div>'; });
      h += '</div>';
    } else h += '<div class="mut" style="font-size:13px">Veri biriktikçe saat saat burada görünür.</div>';
    h += '</div><div class="card" style="flex:1"><div class="lbl" style="margin-bottom:10px">En çok kazandıran</div>';
    const top = topItems(), tmx = top.length ? top[0][1].v : 1;
    if (!top.length) h += '<div class="mut" style="font-size:13px">Fiyatı olan drop düşünce burada sıralanır.</div>';
    for (const [n, o] of top) h += '<div style="margin-bottom:10px"><div style="display:flex;justify-content:space-between;font-size:13px;margin-bottom:3px"><span>' + esc(n) + '</span><span class="mut">' + o.n + ' adet · <b style="color:var(--fg)">' + fCoin(o.v) + '</b></span></div><div class="bar xs"><i style="width:' + Math.round(o.v / tmx * 100) + '%;background:var(--gold)"></i></div></div>';
    h += '</div></div></div>';
    put(el, h);
  }
};

// ------------------------------------------------------------------ Drop'lar
let dFilter = 'all', dSearch = '';
PAGES.droplar = {
  enter(el) {
    el.innerHTML = '<div style="display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-bottom:12px"><div id="dchips" style="display:flex;flex-wrap:wrap;gap:8px"></div>' +
      '<input class="in" id="dsearch" placeholder="Eşya veya kişi ara" style="width:220px" aria-label="Ara"><div class="grow"></div><span id="dscope"></span></div><div class="card" style="padding:0"><div id="dtable"></div></div>' +
      '<p class="mut" style="font-size:13px">Bir eşyaya tıkla: fiyat ver, türünü seç (Değerli · Kazanç dışı · Değersiz) ya da yanlış okunmuş adı doğru eşyaya bağla. Kişi adına tıkla: başka bir kişiyle birleştir.</p>';
    $('#dsearch').value = dSearch;
    $('#dsearch').oninput = e => { dSearch = e.target.value; this.update(); };
    delete html.dchips; delete html.dtable; delete html.dscope;
  },
  update() {
    if (!$('#dtable')) return;
    put($('#dscope'), scopeSeg());
    const cnt = { all: 0, valuable: 0, normal: 0, track: 0, unknown: 0 }, q = dSearch.trim().toLowerCase();
    for (const p of people()) for (const r of p.rows) if (r.kind !== 'coin') { cnt.all += +r.n || 0; cnt[r.kind] = (cnt[r.kind] || 0) + (+r.n || 0); }
    put($('#dchips'), [['all', 'Tümü'], ['valuable', 'Değerli'], ['normal', 'Normal'], ['track', 'Kazanç dışı'], ['unknown', 'Tanınmayan']].map(([k, t]) =>
      '<button class="chip' + (dFilter === k ? ' on' : '') + '" data-act="dfilter" data-v="' + k + '">' + t + ' ' + (cnt[k] || 0) + '</button>').join(''));
    let h = '<table class="t"><thead><tr><th>Karakter / drop</th><th class="r">Adet</th><th class="r">Birim</th><th class="r">Toplam</th></tr></thead><tbody>';
    let any = false;
    for (const p of people()) {
      const rows = p.rows.filter(r => (r.kind === 'coin' ? dFilter === 'all' && !q : (dFilter === 'all' || r.kind === dFilter) && (!q || r.label.toLowerCase().includes(q) || p.who.toLowerCase().includes(q))));
      if (!rows.length && (dFilter !== 'all' || q)) continue;
      any = true;
      h += '<tr class="who clk" data-act="person" data-v="' + esc(p.who) + '"><td>' + esc(p.who) + (p.me ? ' <span class="mut">(sen)</span>' : '') + '</td><td class="r mut">' + (p.total ? p.total + ' eşya' : '') + '</td><td></td><td class="r num gold">' + (p.value ? fCoin(p.value) : '') + '</td></tr>';
      for (const r of rows) {
        const coin = r.kind === 'coin';
        h += '<tr class="' + (coin ? '' : 'clk') + '"' + (coin ? '' : ' data-act="item" data-v="' + esc(r.label) + '"') + '><td style="padding-left:28px">' + esc(r.label) +
          (r.kind === 'valuable' || r.kind === 'track' || r.kind === 'unknown' ? ' <span class="tag ' + r.kind + '">' + KIND[r.kind] + '</span>' : '') + '</td><td class="r num">' + (coin ? '' : esc(r.n)) + '</td><td class="r num mut">' + (r.price ? fCoin(r.price) : (coin ? '' : '—')) +
          '</td><td class="r num"' + (r.kind === 'track' ? ' style="color:var(--cyan)" title="Kazanca katılmaz"' : '') + '>' + (r.value ? fCoin(r.value) : '') + '</td></tr>';
      }
    }
    h += '</tbody></table>';
    put($('#dtable'), any ? h : '<div class="empty">' + (S.s ? 'Bu filtrede drop yok.' : 'Takip başlayınca droplar burada kişi kişi listelenir.') + '</div>');
  }
};
function itemDialog(label, fromUnknown) {
  get('/api/items').then(list => {
    const it = list.find(i => i.name === label), known = !!it, kind = it ? it.kind : 'normal';
    modal('<h2>' + (known ? 'Eşyayı düzenle' : 'Eşya listesine ekle') + '</h2><div class="mut" style="margin-bottom:10px">' + (known ? '' : 'Okunan ad: ') + '<b style="color:var(--fg)">' + esc(label) + '</b></div>' +
      '<label class="lbl" for="i-name">Ad</label><input class="in" id="i-name" style="width:100%;margin:4px 0 10px" value="' + esc(label) + '">' +
      '<label class="lbl" for="i-price">Birim fiyat</label><input class="in" id="i-price" style="width:100%;margin:4px 0 2px" placeholder="50000 · 50k · 1.5m" value="' + (it && it.price ? it.price : '') + '">' +
      '<div class="lbl" style="margin-top:10px">Tür</div><div class="seg gold" id="i-kind" style="margin-top:4px">' + ['normal', 'valuable', 'track', 'junk'].map(k => '<button type="button" data-k="' + k + '" class="' + (k === kind ? 'on' : '') + '">' + KIND[k] + '</button>').join('') + '</div>' +
      '<label style="display:flex;align-items:center;gap:8px;margin-top:12px;font-size:13px"><input type="checkbox" id="i-mkt"' + (it && it.mx ? '' : ' checked') + '> Değerliyse fiyatını piyasadan güncelle' +
      (it && it.m && it.m.p ? ' <span class="mut">(son: ' + fInt(it.m.p) + ')</span>' : '') + '</label>' +
      '<p class="mut" style="font-size:13px;margin:8px 0 0">Değerli: düşünce ses + ekran görüntüsü + Telegram. <b>Kazanç dışı</b>: sayılır, adedi ve değeri listede görünür ama kazanca ve saatlik hıza katılmaz. Değersiz: listede hiç görünmez.</p>' +
      (known ? '' : '<div class="lbl" style="margin-top:14px">Ya da: listedeki bir eşyanın yanlış okunuşu</div><div class="combo" id="i-aliasbox" style="margin-top:4px"><input class="in" id="i-alias" style="width:100%" placeholder="Doğru eşyayı seç (boş bırak: yeni eşya)"><div class="menu" role="listbox" hidden></div></div>') +
      '<div style="display:flex;gap:8px;margin-top:16px"><button class="btn gold" id="i-save">Kaydet</button><button class="btn ghost" data-act="close">Vazgeç</button>' + (known ? '<div class="grow"></div><button class="btn ghost" id="i-del">Listeden sil</button>' : '') + '</div>');
    if ($('#i-aliasbox')) combo($('#i-aliasbox'), { items: () => list.map(i => i.name), right: n => { const i = list.find(x => x.name === n); return i && i.price ? fCoin(i.price) : ''; }, pick: () => {}, emptyText: 'Eşleşen eşya yok.' });
    let k = kind;
    $$('#i-kind button').forEach(b => b.onclick = () => { k = b.dataset.k; $$('#i-kind button').forEach(o => o.classList.toggle('on', o === b)); });
    $('#i-save').onclick = async () => {
      const al = $('#i-alias') && $('#i-alias').value.trim();
      const r = al ? await act('item_save', { alias_of: al, alias: label }) : await act('item_save', { name: $('#i-name').value, price: $('#i-price').value, kind: k, old: known ? label : null, alias: known ? null : label, mx: !$('#i-mkt').checked });
      if (r) { closeModal(); toast('Kaydedildi: ' + r.name); iv = null; if (route === 'esyalar') PAGES.esyalar.load(); }
    };
    if ($('#i-del')) $('#i-del').onclick = async () => { if (await act('item_delete', { name: label })) { closeModal(); iv = null; if (route === 'esyalar') PAGES.esyalar.load(); } };
  });
}
function personDialog(who) {
  const others = ITEMS.map(p => p.who).filter(n => n !== who);
  modal('<h2>' + esc(who) + '</h2><p class="mut">Bu ad yanlış okunmuş bir kişiyse dropları doğru kişiye taşınır ve bu yazım bir daha o kişiye bağlanır.</p>' +
    (others.length ? '<label class="lbl" for="p-dst">Bu kişi aslında</label><select class="in" id="p-dst" style="width:100%;margin-top:4px">' + others.map(n => '<option>' + esc(n) + '</option>').join('') + '</select>' : '<p>Birleştirilecek başka kişi yok.</p>') +
    '<div style="display:flex;gap:8px;margin-top:16px">' + (others.length ? '<button class="btn gold" id="p-ok">Birleştir</button>' : '') + '<button class="btn ghost" data-act="close">Vazgeç</button></div>');
  if ($('#p-ok')) $('#p-ok').onclick = async () => { const r = await act('merge', { src: who, dst: $('#p-dst').value }); if (r) { closeModal(); iv = null; toast(r.ok ? 'Birleştirildi' : 'Birleştirilemedi'); } };
}

// ------------------------------------------------------------------ Olaylar
PAGES.olaylar = {
  enter(el) { unread = 0; el.innerHTML = '<div class="card" style="padding:0"><div id="evs"></div></div><p class="mut" style="font-size:13px">Görüntülü olaya tıkla: o anın ekran görüntüsü açılır. <button class="btn sm ghost" data-act="open" data-v="shots">Görüntüler klasörü</button></p>'; delete html.evs; },
  update() {
    unread = 0;
    const col = { alarm: 'var(--red)', warn: 'var(--amber)', valuable: 'var(--gold)', info: 'var(--fg)' };
    put($('#evs'), EVENTS.length ? '<table class="t"><tbody>' + EVENTS.map(e => '<tr' + (e.shot ? ' class="clk" data-act="shot" data-v="' + esc(e.shot) + '"' : '') + '><td class="num mut" style="width:90px">' + e.t + '</td><td style="color:' + (col[e.kind] || col.info) + '">' + esc(e.text) +
      '</td><td class="r mut" style="width:90px">' + (e.shot ? 'görüntü' : '') + '</td></tr>').join('') + '</tbody></table>' : '<div class="empty">Henüz olay yok.</div>');
  }
};

// ------------------------------------------------------------------ Eşyalar
let iFilter = 'all', iSearch = '', iList = [];
// Değerli eşyanın fiyatının altındaki küçük satır: piyasadan ne zaman, kaç ilandan alındı
function mktLine(i) {
  if (i.kind !== 'valuable') return '';
  const st = 'display:block;font:11px/1.3 var(--txt);margin-top:2px';
  if (i.mx) return '<span class="mut" style="' + st + '">elle · piyasadan güncellenmez</span>';
  const m = i.m;
  if (!m) return '<span class="mut" style="' + st + '">piyasa: henüz sorulmadı</span>';
  const hm = new Date(m.t * 1000).toLocaleTimeString('tr-TR', { hour: '2-digit', minute: '2-digit' });
  if (m.err) return '<span class="warn" style="' + st + '">piyasa ' + hm + ': ' + esc(m.err) + '</span>';
  return '<span class="mut" style="' + st + '">piyasa ' + hm + ' · ' + m.n + ' ilan, ' + m.s + ' satıcı · en ucuz ' + fCoin(m.low) + '</span>';
}
PAGES.esyalar = {
  enter(el) {
    el.innerHTML = '<div class="row" style="align-items:flex-start"><div style="flex:2 1 520px;min-width:0"><div style="display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-bottom:12px"><div id="ichips" style="display:flex;flex-wrap:wrap;gap:8px"></div>' +
      '<input class="in" id="isearch" placeholder="Eşya ara" style="width:200px" aria-label="Eşya ara"><div class="grow"></div><button class="btn gold" data-act="newitem">Yeni eşya</button></div><div class="card" style="padding:0"><div id="itable"></div></div></div>' +
      '<div style="flex:1 1 300px;min-width:0"><div class="card"><div class="lbl">Tanınmayan adlar</div><p class="mut" style="font-size:13px;margin:6px 0 10px">Bu oturumda okunan, listede olmayan adlar. Tıkla: yeni eşya yap ya da doğru eşyaya bağla.</p><div id="iunk"></div></div>' +
      '<div class="card" style="margin-top:14px"><div class="lbl">Türler</div><p class="mut" style="font-size:13px;margin:6px 0 0"><b style="color:var(--gold)">Değerli</b>: düşünce uyarır.<br><b style="color:var(--cyan)">Kazanç dışı</b>: sayılır ve değeri görünür, kazanca katılmaz (ör. kendin kullandığın Potion of Soul).<br><b>Değersiz</b>: hiç gösterilmez.</p></div></div></div>';
    $('#isearch').value = iSearch;
    $('#isearch').oninput = e => { iSearch = e.target.value; this.draw(); };
    delete html.ichips; delete html.itable; delete html.iunk;
    this.load();
  },
  async load() { try { iList = await get('/api/items'); this.draw(); } catch (e) { /* bir sonraki turda */ } },
  draw() {
    if (!$('#itable')) return;
    const cnt = { all: iList.length }, q = iSearch.trim().toLowerCase();
    for (const i of iList) cnt[i.kind] = (cnt[i.kind] || 0) + 1;
    put($('#ichips'), [['all', 'Hepsi'], ['valuable', 'Değerli'], ['normal', 'Normal'], ['track', 'Kazanç dışı'], ['junk', 'Değersiz']].map(([k, t]) =>
      '<button class="chip' + (iFilter === k ? ' on' : '') + '" data-act="ifilter" data-v="' + k + '">' + t + ' ' + (cnt[k] || 0) + '</button>').join(''));
    const rows = iList.filter(i => (iFilter === 'all' || i.kind === iFilter) && (!q || i.name.toLowerCase().includes(q)));
    put($('#itable'), rows.length ? '<table class="t"><thead><tr><th>Eşya</th><th>Tür</th><th class="r">Birim fiyat</th></tr></thead><tbody>' + rows.map(i =>
      '<tr class="clk" data-act="item" data-v="' + esc(i.name) + '"><td>' + esc(i.name) + (i.aliases.length ? ' <span class="mut" style="font-size:12px">+' + i.aliases.length + ' yazım</span>' : '') + '</td><td><span class="tag ' + i.kind + '">' + KIND[i.kind] + '</span></td><td class="r num">' + (i.price ? fInt(i.price) : '—') + mktLine(i) + '</td></tr>').join('') + '</tbody></table>' : '<div class="empty">Eşya yok.</div>');
  },
  update() {
    if (S.market && S.market.label !== this.mkt) { this.mkt = S.market.label; this.load(); }      // piyasa fiyatı geldi: listeyi yenile
    const unk = new Set();
    for (const p of ITEMS) for (const r of p.rows) if (r.kind === 'unknown') unk.add(r.label);
    put($('#iunk'), unk.size ? Array.from(unk).sort().map(u => '<button class="chip" style="margin:0 6px 6px 0;color:var(--amber)" data-act="item" data-v="' + esc(u) + '">' + esc(u) + '</button>').join('') : '<span class="mut" style="font-size:13px">Tanınmayan ad yok.</span>');
  }
};

// ------------------------------------------------------------------ Geçmiş
let H = null, hSel = new Set();
PAGES.gecmis = {
  enter(el) { el.innerHTML = '<div id="hist"><div class="empty">Yükleniyor…</div></div>'; delete html.hist; hSel = new Set(); this.load(); },
  async load() { try { H = await get('/api/history'); this.draw(); } catch (e) { /* sonra */ } },
  draw() {
    if (!$('#hist') || !H) return;
    let h = '<div class="card" style="padding:0"><div style="display:flex;align-items:center;gap:10px;padding:12px 16px;border-bottom:1px solid var(--line)"><div class="lbl">Oturumlar</div><div class="grow"></div>' +
      '<button class="btn sm red" data-act="hdel"' + (hSel.size ? '' : ' disabled') + '>Seçilenleri sil' + (hSel.size ? ' (' + hSel.size + ')' : '') + '</button><button class="btn sm ghost" data-act="open" data-v="reports">Raporlar klasörü</button></div>';
    h += H.sessions.length ? '<div style="overflow-x:auto"><table class="t"><thead><tr><th></th><th>Tarih</th><th>Spot</th><th class="r">Süre</th><th class="r">Kazanç</th><th class="r">Saatte · coin + drop</th><th class="r">Saatte · coin</th><th class="r">Parti</th><th>Olaylar</th><th></th></tr></thead><tbody>' +
      H.sessions.map(s => '<tr class="' + (hSel.has(s.id) ? 'sel' : '') + '"><td><input type="checkbox" data-act="hsel" data-v="' + s.id + '"' + (hSel.has(s.id) ? ' checked' : '') + ' aria-label="Seç"></td><td class="num">' + dt(s.start) + '</td><td>' + esc(s.spot || '—') +
        '</td><td class="r num">' + dur(s.duration) + '</td><td class="r num gold">' + fCoin(s.value) + '</td><td class="r num">' + fCoin(s.rate) + '</td><td class="r num mut">' + fCoin(s.coin_rate) + '</td><td class="r num mut">' + (s.people > 1 ? fCoin(s.value_party) : '—') + '</td><td class="mut">' +
        [s.dead ? s.dead + ' ölüm' : '', s.dc ? s.dc + ' DC' : '', s.valuable ? s.valuable + ' değerli' : ''].filter(Boolean).join(', ') + '</td><td class="r">' + (s.has_report ? '<button class="btn sm ghost" data-act="hrep" data-v="' + s.id + '">Rapor</button>' : '') +
        ' <button class="btn sm ghost" data-act="hren" data-v="' + s.id + '">Spot adı</button></td></tr>').join('') + '</tbody></table></div>' : '<div class="empty">Henüz kayıtlı oturum yok. Takibi durdurunca oturum buraya eklenir.</div>';
    h += '</div><div class="card" style="padding:0;margin-top:14px"><div style="padding:12px 16px;border-bottom:1px solid var(--line)" class="lbl">Spot karşılaştırması</div>';
    const mx = Math.max(1, ...H.spots.map(s => s.rate));
    h += H.spots.length ? '<table class="t"><thead><tr><th>Spot</th><th class="r">Oturum</th><th class="r">Toplam süre</th><th class="r">Saatte · coin + drop</th><th style="width:28%"></th><th class="r">Saatte · coin</th><th class="r">Ölüm</th></tr></thead><tbody>' +
      H.spots.map(s => '<tr><td>' + esc(s.spot) + '</td><td class="r num">' + s.n + '</td><td class="r num">' + dur(s.sec) + '</td><td class="r num gold">' + fCoin(s.rate) + '</td><td><div class="bar xs"><i style="width:' + Math.round(s.rate / mx * 100) + '%;background:var(--gold)"></i></div></td><td class="r num mut">' + fCoin(s.coin_rate) + '</td><td class="r num">' + s.dead + '</td></tr>').join('') + '</tbody></table>' : '<div class="empty">Veri yok.</div>';
    put($('#hist'), h + '</div>');
  },
  update() {}
};

// ------------------------------------------------------------------ Ayarlar
const SET = [
  ['Karakter ve parti', [
    ['main_name', 'Karakter adı', 'boş = sol üstten okunur', 'text'], ['party_source', 'Parti kişi sayısı nereden okunsun', 'Parti paneli önerilir; War Board gerekmez', 'sel', [['panel', 'Parti paneli'], ['board', 'Party War Board (eski)']]],
    ['party_members', 'Parti üyeleri', 'virgülle ayır; bozuk okunan adlar bunlara bağlanır', 'text'], ['party_coin_est', 'Diğer üyelere tahmini coin yaz', 'parti kazancı = herkesin dropu + kişi başı senin kadar coin', 'bool'],
    ['ref_party', 'Normal parti sayısı', '0 = otomatik', 'int'], ['spots', 'Spot listesi', 'virgülle ayır', 'text']]],
  ['Uyarılar', [
    ['alarm_dead', 'Karakter ölünce', 'can 0 görülür görülmez', 'bool'], ['alarm_dc', 'Bağlantı kopunca (DC)', '', 'bool'], ['alarm_game', 'Oyun penceresi kapanınca', '', 'bool'],
    ['alarm_freeze', 'Oyun donunca / yanıt vermeyince', '', 'bool'], ['freeze_sec', 'Donma süresi (sn)', 'bu kadar süre yeni görüntü gelmezse', 'int'], ['alarm_party', 'Parti kişi sayısı azalınca', '', 'bool'],
    ['self_hp_enabled', 'Canın düşünce', '', 'bool'], ['self_hp_threshold', 'Kendi can eşiğin (%)', '', 'int'],
    ['hp_enabled', 'Parti üyesinin canı düşünce', '', 'bool'], ['hp_threshold', 'Parti can eşiği (%)', '', 'int'], ['hp_seconds', 'En az süre (sn)', 'can bu kadar süre düşük kalırsa', 'int'], ['hp_members', 'Sadece şu üyeler', 'virgülle, boş = herkes', 'text'],
    ['valuable_enabled', 'Değerli drop düşünce', '', 'bool'], ['valuable_scope', 'Değerli drop kimin için', '', 'sel', [['all', 'Partide herkes'], ['me', 'Sadece ben']]]]],
  ['Envanter ve altın', [
    ['inv_enabled', 'Envanteri izle', 'envanter penceresi oyunda açık kalmalı', 'bool'], ['inv_free', 'Kaç boş slot kalınca uyarsın', '0 = tamamen dolunca', 'int'],
    ['inv_warn_min', 'Dolmadan kaç dk önce haber versin', '0 = kapalı; Telegram\'a bilgi olarak gider', 'int'], ['gold_enabled', 'Envanterdeki altını oku', 'net bakiye değişimi', 'bool']]],
  ['Genie', [['genie_enabled', 'Genie durunca uyar', '', 'bool'], ['genie_minutes', 'Bekleme süresi (dk)', '', 'int'], ['genie_party', 'Parti üyelerinin Genie\'sini de izle', '', 'bool']]],
  ['Telegram', [
    ['tg_enabled', 'Telegram bildirimi', '@BotFather → /newbot → token\'ı yapıştır → Bağlan', 'bool'], ['tg_token', 'Bot token', '', 'text'], ['tg_chat', 'Sohbet no', 'Bağlan kendisi doldurur', 'text'],
    ['tg_alarm', 'Uyarıları gönder', '', 'bool'], ['tg_valuable', 'Değerli dropları gönder', '', 'bool'], ['tg_photo', 'Ekran görüntüsüyle gönder', '', 'bool'],
    ['tg_hourly', 'Saatlik özet (sessiz)', '', 'bool'], ['tg_commands', 'Komutlara yanıt ver', '/durum /goruntu /rapor /baslat /duraklat /durdur /guncelle', 'bool']]],
  ['Zamanlayıcı', [['sched_start', 'Otomatik başlat', 'SS:DD, boş = kapalı', 'text'], ['sched_stop', 'Otomatik durdur', 'SS:DD, boş = kapalı', 'text'], ['stop_after_h', 'Şu kadar saat sonra durdur', '0 = kapalı', 'int']]],
  ['Piyasa fiyatları', [
    ['market_server', 'Sunucu', 'ilanların arandığı sunucu grubu', 'text'],
    ['market_auto', 'Takip sürerken kendiliğinden de güncelle', 'kapalı önerilir: site istekleri sınırlıyor', 'bool'],
    ['market_minutes', 'Kendiliğinden güncelleme aralığı (dk)', 'en az 15', 'int']]],
  ['GB fiyatı (TL karşılığı)', [
    ['gb_enabled', 'Kazancın TL karşılığını göster', 'EnUcuzGB Fiyat Geçmişi API v1 ile; takip sürerken aralıkla sorulur', 'bool'],
    ['gb_api_key', 'API anahtarı', 'yalnızca bu bilgisayardaki ayar dosyasında durur', 'pass'],
    ['gb_game', 'Oyun kodu', 'knight · rise · risemobile', 'text'],
    ['gb_server', 'Sunucu kodu', 'API’deki kod (örn. server1); boşken “Şimdi çek” gelen sunucuları listeler', 'text'],
    ['gb_source', 'Kaynak', 'boş = gelen kaynakların en iyisi', 'text'],
    ['gb_minutes', 'Kaç dakikada bir', 'en az 10; API sınırının çok altında', 'int'],
    ['gb_coin', '1 GB kaç coin', 'API fiyatı 1 GB içindir', 'int']]],
  ['Güncelleme', [['update_check', 'Yeni sürümü denetle', 'açılışta ve 6 saatte bir', 'bool'], ['update_auto', 'Otomatik indir ve kur', 'takip çalışmıyorken', 'bool'], ['prices_auto', 'Fiyat listesini güncelle', 'kendi düzenlediklerin korunur', 'bool'], ['update_repo', 'Depo adresi', '', 'text']]],
  ['Sistem', [
    ['ui', 'Arayüz', 'klasik seçilirse bir sonraki açılışta eski pencere gelir', 'sel', [['yeni', 'Yeni arayüz'], ['klasik', 'Klasik arayüz']]], ['mini_start', 'Açılışta mini pencereyi de aç', '', 'bool'],
    ['tray_enabled', 'Tepsi simgesi', 'pencere kapanınca uygulama tepside sürer', 'bool'], ['autostart', 'Windows açılınca başlat (tepside)', '', 'bool'], ['auto_follow', 'Taşınan pencereyi izle', 'parti paneli / envanter oyunda taşınırsa bölgeyi yeniden bul', 'bool'],
    ['shots_enabled', 'Uyarı anında ekran görüntüsü', '', 'bool'], ['shots_valuable', 'Değerli dropta ekran görüntüsü', '', 'bool'], ['status_file', 'Canlı durum dosyası (durum.json)', '', 'bool'],
    ['capture', 'Görüntü kaynağı', '', 'sel', [['auto', 'Otomatik (önce oyun penceresi)'], ['window', 'Sadece oyun penceresi'], ['screen', 'Sadece ekran']]], ['fps', 'Okuma hızı (kare/sn)', 'yüksek = daha çok işlemci', 'int'],
    ['game_title', 'Oyun penceresi başlığı', 'boş = otomatik (KnightOnline.exe)', 'text'], ['save_lines', 'Okunan satırları dosyaya yaz', 'teşhis', 'bool'], ['debug_record', 'Teşhis kaydı', 'ilk 5 dk mesaj kutusu kareleri (~80 MB)', 'bool']]]
];
let CFG = null;
PAGES.ayarlar = {
  enter(el) { el.innerHTML = '<div id="set"><div class="empty">Yükleniyor…</div></div>'; delete html.set; this.load(); },
  async load() {
    try { CFG = await get('/api/config'); } catch (e) { return; }
    let h = '<div class="form">';
    for (const [title, fields] of SET) {
      h += '<div class="card"><div class="lbl">' + title + '</div>';
      for (const [k, label, note, type, opts] of fields) {
        const v = CFG[k];
        let w;
        if (type === 'bool') w = '<button type="button" class="sw' + (v ? ' on' : '') + '" data-k="' + k + '" role="switch" aria-checked="' + !!v + '" aria-label="' + esc(label) + '"></button>';
        else if (type === 'sel') w = '<select class="in" data-k="' + k + '" aria-label="' + esc(label) + '">' + opts.map(([ov, ot]) => '<option value="' + ov + '"' + (ov === v ? ' selected' : '') + '>' + ot + '</option>').join('') + '</select>';
        else w = '<input class="in" data-k="' + k + '" value="' + esc(v == null ? '' : v) + '" style="width:' + (type === 'int' ? '110px;text-align:center' : '230px') + '"' + (type === 'int' ? ' inputmode="numeric"' : '') + (type === 'pass' ? ' data-secret="1"' : '') + ' aria-label="' + esc(label) + '">';
        h += '<div class="fld"><div class="tx"><b>' + label + '</b>' + (note ? '<small>' + note + '</small>' : '') + '</div>' + w + '</div>';
      }
      if (title === 'Telegram') h += '<div style="display:flex;gap:8px;margin-top:10px"><button class="btn sm" data-act="tgconnect">Bağlan</button><button class="btn sm ghost" data-act="tgtest">Test mesajı</button></div><div id="tglbl" class="mut" style="font-size:13px;margin-top:8px"></div>';
      if (title.startsWith('GB fiyatı')) h += '<div style="display:flex;gap:8px;margin-top:10px"><button class="btn sm" data-act="gbnow">Şimdi çek</button></div><div id="gblbl" class="mut" style="font-size:13px;margin-top:8px"></div>' +
        '<p class="mut" style="font-size:12px;margin:8px 0 0">TL karşılığı, sitelerin GB <b>alış</b> fiyatlarının en yükseğiyle hesaplanır (GB’yi satsan eline geçecek en iyi fiyat). Anahtarı ve sunucuyu girip “Ayarları kaydet”e bas, sonra “Şimdi çek”.</p>';
      if (title === 'Piyasa fiyatları') h += '<div style="display:flex;gap:8px;margin-top:10px"><button class="btn sm gold" data-act="mktnow">Şimdi güncelle</button></div><div id="mktlbl" class="mut" style="font-size:13px;margin-top:8px"></div>' +
        '<p class="mut" style="font-size:12px;margin:8px 0 0">Fiyatlar yalnızca bu düğmeye bastığında sorulur. Fiyat: adı birebir aynı ilanlardan, en ucuz 5 satıcının ortancası. Bir eşyayı dışarıda tutmak için Eşyalar’da eşyayı aç ve “piyasadan güncelle”yi kapat.</p>';
      if (title === 'Güncelleme') h += '<div style="display:flex;gap:8px;margin-top:10px"><button class="btn sm" data-act="updcheck">Şimdi denetle</button><button class="btn sm gold" data-act="updinstall">Güncelle</button></div><div id="updlbl" class="mut" style="font-size:13px;margin-top:8px"></div>';
      if (title === 'Sistem') h += '<div style="display:flex;gap:8px;margin-top:10px"><button class="btn sm ghost" data-act="open" data-v="app">Uygulama klasörü</button><button class="btn sm ghost" data-act="quit">Uygulamayı kapat</button></div>';
      h += '</div>';
    }
    h += '</div><div class="savebar"><span class="mut" id="setmsg">Uyarı ayarları takip sürerken hemen geçerli olur; görüntü kaynağı ve hız bir sonraki Başlat\'ta.</span><div class="grow"></div><button class="btn gold big" data-act="cfgsave">Ayarları kaydet</button></div>';
    put($('#set'), h);
    $$('#set .sw').forEach(b => b.onclick = () => { b.classList.toggle('on'); b.setAttribute('aria-checked', b.classList.contains('on')); });
  },
  collect() {
    const c = {};
    $$('#set [data-k]').forEach(e => { c[e.dataset.k] = e.classList.contains('sw') ? e.classList.contains('on') : e.value; });
    return c;
  },
  update() {
    const tone = { good: 'var(--green)', warn: 'var(--amber)', amber: 'var(--amber)', gold: 'var(--gold)', muted: 'var(--mut)' };
    const t = $('#tglbl'), u = $('#updlbl'), m = $('#mktlbl'), g = $('#gblbl');
    if (g && S.gb) {
      g.textContent = S.gb.label || ''; g.style.color = tone[S.gb.tone] || tone.muted;
      const sv = $('#set [data-k="gb_server"]');             // tek sunucu geldiyse uygulama kodu kendisi yazar
      if (sv && !sv.value && S.gb.server && document.activeElement !== sv) sv.value = S.gb.server;
    }
    if (m && S.market) { m.textContent = S.market.label || ''; m.style.color = tone[S.market.tone] || tone.muted; }
    if (t) { t.textContent = S.tg.label || ''; t.style.color = tone[S.tg.tone] || tone.muted; }
    if (u) { u.textContent = 'Kurulu sürüm v' + S.v + ' · ' + S.upd.label + (S.upd.notes ? ' — ' + S.upd.notes : ''); u.style.color = tone[S.upd.tone] || tone.muted; }
  }
};

// ------------------------------------------------------------------ Kurulum (bölgeler)
const RCOL = { log: '#C792EA', chat: '#F2A93B', alert: '#B8C0CC', hud: '#3DD68C', self: '#7BE3A8', party_hp: '#F0555A', inventory: '#5CC8FF', gold: '#E8B84A', board: '#8E9AAE' };
const LPOS = { hud: 'side', gold: 'lside', self: 'low', inventory: 'low' };   // kutu etiketi: yanda / altta (varsayılan üstte)
let SU = null, REG = null, drag = null, frameN = 0;
PAGES.kurulum = {
  enter(el) {
    el.innerHTML = '<div style="display:flex;flex-wrap:wrap;gap:10px;align-items:center;margin-bottom:12px"><div><div class="big" style="font-size:28px">Bölgeler</div><div class="mut" id="sumsg" style="max-width:760px"></div></div><div class="grow"></div>' +
      '<button class="btn gold big" data-act="scan">Otomatik bul</button><button class="btn big" data-act="rsave">Kaydet</button><button class="btn big ghost" data-act="rtest">Test et</button></div>' +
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
    if (!SU.names.board) h += '<div class="r" style="border-style:dashed"><span class="sw2" style="border-color:#3A4558"></span><div style="flex:1" class="mut"><b style="text-decoration:line-through">Party War Board</b><div style="font-size:12px">Gerekmiyor: kişi sayısı ve canlar parti panelinden okunuyor. Pencereyi oyunda kapatabilirsin.</div></div></div>';
    put($('#rlist'), h);
    put($('#sumsg'), SU.error ? '<span class="warn">' + esc(SU.error) + '</span>' : SU.busy ? 'Oyun görüntüsü inceleniyor…' : (SU.found ? 'Bölgeler bulundu. Yanlış olan kutuyu sürükleyerek taşı, köşesinden boyutlandır; sonra “Kaydet”. Bulunamayan bölgede eski kutu durur.' : 'Kayıtlı bölgeler gösteriliyor. Kutuları sürükleyerek düzeltebilir ya da “Otomatik bul” ile yeniden buldurabilirsin.'));
    let t = '';
    if (SU.test) { t = '<div class="lbl" style="margin:14px 0 8px">Test sonucu</div>'; for (const r of SU.test) t += '<div class="card" style="margin-bottom:8px;padding:10px 12px"><b>' + esc(r.name) + '</b>' + (r.img ? '<img alt="" src="' + r.img + '" style="display:block;max-width:100%;margin:6px 0;border:1px solid var(--line)">' : '') + '<div class="mut" style="font-size:12px;white-space:pre-wrap">' + esc(r.lines.join('\n')) + '</div></div>'; }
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

// ------------------------------------------------------------------ mini pencere
function renderMini() {
  const s = S, x = s.s, el = $('#page');
  document.title = 'KO Takip mini';
  if (!x) return put(el, '<div class="mini" data-act="show"><div class="hd"><span class="dot"></span>KO TAKİP</div><div class="mid mut">Takip çalışmıyor. Tıkla: ana pencere.</div></div>');
  const r = x.rates[mine() ? 'me' : 'party'], a = s.alarm, cls = a ? (a.kind === 'valuable' ? 'valuable' : (a.active ? 'alarm' : '')) : '';
  const head = a && cls ? (a.kind === 'valuable' ? 'DEĞERLİ DROP' : 'UYARI') : (s.running ? (s.paused ? 'DURAKLATILDI' : 'CANLI') : 'DURDU');
  const col = cls === 'alarm' ? '#fff' : cls === 'valuable' ? 'var(--gold)' : s.running && !s.paused ? 'var(--green)' : 'var(--amber)';
  const inv = x.inv || {}, me = x.me || {}, last = feedRows()[0];
  put(el, '<div class="mini ' + cls + '" data-act="show" title="Tıkla: ana pencere"><div class="hd"><span class="dot" style="background:' + col + ';animation:pulse 1.4s infinite"></span><span>' + head + '</span><div class="grow"></div><span style="font-weight:400;letter-spacing:0">' + esc(s.spot || '') + '</span></div>' +
    '<div class="mid"><div class="big" style="font-size:44px">' + hms(s.clock) + '</div><div><div class="big gold" style="font-size:24px">' + fCoin(r.total) + '</div><div class="mut" style="font-size:11px">' + (r.total_h ? '~' + fCoin(r.total_h) + '/sa · coin ~' + fCoin(r.coin_h) : (mine() ? 'kazancın' : 'parti')) + '</div></div></div>' +
    '<div style="display:flex;gap:12px;padding:0 12px 8px;font-size:12px" class="mut"><span>Envanter <b style="color:var(--fg)">' + (inv.seen && inv.visible ? inv.used + '/' + inv.total : '—') + '</b></span><span>Parti <b style="color:var(--fg)">' + (x.solo ? 'solo' : (x.party_now == null ? '…' : x.party_now + (x.ref ? '/' + x.ref : ''))) +
    '</b></span><span>Can <b style="color:' + (x.state.dead || x.state.selfhp ? 'var(--red)' : 'var(--fg)') + '">' + (me.seen && me.hp != null ? '%' + me.hp : '—') + '</b></span></div>' +
    '<div class="ln" style="color:' + (cls ? 'inherit' : 'var(--mut)') + '">' + esc(a && cls ? a.time + ' · ' + a.text.replace(/^DEĞERLİ DROP:\s*/, '') : (last ? 'Son: ' + last.who + ' → ' + last.item : 'Henüz drop yok')) + '</div></div>');
}

// ------------------------------------------------------------------ rapor
async function showReport() {
  let j;
  try { j = await get('/api/report_text'); } catch (e) { return; }
  if (!j.text) return;
  modal('<h2>Oturum raporu</h2><pre id="rep">' + esc(j.text) + '</pre><div class="mut" style="font-size:13px;margin:8px 0 14px">Kaydedildi: Raporlar\\' + esc(j.name) + ' (.txt · .html · .csv) · Geçmiş sayfasına eklendi</div>' +
    '<div style="display:flex;flex-wrap:wrap;gap:8px"><button class="btn gold" data-act="close">Tamam</button><button class="btn" id="rep-copy">Kopyala</button><a class="btn ghost" target="_blank" rel="noopener" href="/api/report?k=' + encodeURIComponent(KEY) + '">Ayrıntılı rapor</a><button class="btn ghost" data-act="open" data-v="reports">Klasörü aç</button></div>', true);
  $('#rep-copy').onclick = () => { navigator.clipboard.writeText(j.text).then(() => toast('Kopyalandı')); };
}

// ------------------------------------------------------------------ tıklamalar
const ACT = {
  async start() { const r = await act('start'); if (r && !r.ok) toast(r.msg, true); iv = null; },
  async stop() { const r = await act('stop'); if (r) { iv = null; setTimeout(showReport, 300); } },
  pause: () => act('pause'), ack: () => act('ack'), report: showReport, close: closeModal,
  async scope(v) { scope = v; await act('scope', { scope: v }); render(); },
  dfilter(v) { dFilter = v; PAGES.droplar.update(); }, ifilter(v) { iFilter = v; PAGES.esyalar.draw(); },
  item: v => itemDialog(v), person: v => personDialog(v), newitem: () => itemDialog(''),
  shot: v => modal('<img alt="Olay anı" src="/api/shot?f=' + encodeURIComponent(v) + '&k=' + encodeURIComponent(KEY) + '" style="max-width:100%;display:block"><div style="margin-top:12px"><button class="btn gold" data-act="close">Kapat</button></div>', true),
  open: v => act('open', { what: v }),
  hsel(v, el) { el.checked ? hSel.add(v) : hSel.delete(v); PAGES.gecmis.draw(); },
  async hdel() { if (hSel.size && confirm(hSel.size + ' oturum geçmişten silinsin mi? Rapor dosyaları kalır.')) { await act('hist_delete', { ids: Array.from(hSel) }); hSel = new Set(); PAGES.gecmis.load(); } },
  hrep: v => window.open('/api/report?id=' + encodeURIComponent(v) + '&k=' + encodeURIComponent(KEY), '_blank'),
  async hren(v) { const cur = (H.sessions.find(s => s.id === v) || {}).spot || '', n = prompt('Spot adı:', cur); if (n != null) { await act('hist_rename', { id: v, spot: n }); PAGES.gecmis.load(); } },
  async cfgsave() { const r = await act('cfg_save', { cfg: PAGES.ayarlar.collect() }); if (r) { CFG = r.cfg; toast('Ayarlar kaydedildi'); PAGES.ayarlar.load(); } },
  tgconnect: () => act('tg_connect', { token: ($('#set [data-k="tg_token"]') || {}).value }), tgtest: () => act('tg_test'),
  updcheck: () => act('upd_check'),
  async gbnow() {                                            // önce formdaki anahtar/sunucu kaydedilir, sonra sorulur
    const c = await act('cfg_save', { cfg: PAGES.ayarlar.collect() }); if (!c) return; CFG = c.cfg;
    const r = await act('gb_now'); if (r) toast(r.ok ? 'GB fiyatı soruluyor… sonuç aşağıdaki satırda.' : 'Şu an sorulamıyor (ayrıntı aşağıdaki satırda).');
  },
  async mktnow() { const r = await act('market_now'); if (r) toast(r.ok ? 'Piyasa fiyatları soruluyor…' : 'Şu an sorulamıyor (zaten soruluyor ya da değerli eşya yok).'); },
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
  const r = (location.hash || '').replace(/^#\/?/, '') || 'canli';
  route = PAGES[r] ? r : 'canli';
  if (WIN === 'mini') return;
  PAGES[route].enter($('#page'));
  if (S) render();
}
window.addEventListener('hashchange', setRoute);
if (WIN === 'mini') { document.body.classList.add('mini'); document.title = 'KO Takip mini'; }
else {
  $('#ver').onclick = () => { location.hash = '#/ayarlar'; if (S && S.upd.available) ACT.updinstall(); else act('upd_check'); };
  $('#b-mute').onclick = () => act('mute');
  $('#b-mini').onclick = () => act('mini');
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
