/* Общие утилиты: запросы к API, сессии по ролям, форматирование, тосты, модалка. */
'use strict';

const store = {
  get(k, d = null) { try { const v = localStorage.getItem('ff:' + k); return v ? JSON.parse(v) : d; } catch { return d; } },
  set(k, v) { try { localStorage.setItem('ff:' + k, JSON.stringify(v)); } catch { /* приватный режим */ } },
  del(k) { try { localStorage.removeItem('ff:' + k); } catch { } },
};

class ApiError extends Error {
  constructor(status, detail, body) { super(detail); this.status = status; this.body = body; }
}

/* Сессии хранятся отдельно для каждой роли: в одной вкладке браузера можно
   переключаться между кабинетами клиента, ресторана, курьера и админа. */
const Auth = {
  sessions: store.get('sessions', {}),
  demo: null,

  async demoAccounts() {
    if (this.demo !== null) return this.demo;
    try { this.demo = await api('/api/auth/demo-accounts'); } catch { this.demo = []; }
    return this.demo;
  },
  get(role) { return this.sessions[role] || null; },
  save(role, data) { this.sessions[role] = data; store.set('sessions', this.sessions); },
  clear(role) { delete this.sessions[role]; store.set('sessions', this.sessions); },
  clearAll() { this.sessions = {}; store.set('sessions', {}); },

  async login(role, email, password) {
    const data = await api('/api/auth/login', { method: 'POST', body: { email, password } });
    if (data.user.role !== role) throw new ApiError(403, `Этот аккаунт — ${ROLE_LABEL[data.user.role]}, а не ${ROLE_LABEL[role]}`);
    this.save(role, data);
    return data;
  },

  /* Готовая сессия для роли: сохранённая или автоматический вход демо-аккаунтом. */
  async ensure(role, preferEmail) {
    const s = this.get(role);
    if (s && (!preferEmail || s.user.email === preferEmail)) {
      try { await api('/api/auth/me', { role }); return s; } catch { this.clear(role); }
    }
    const demo = await this.demoAccounts();
    const acc = demo.find(a => a.role === role && (!preferEmail || a.email === preferEmail));
    if (!acc) return null;
    return this.login(role, acc.email, acc.password);
  },
};

async function api(path, { method = 'GET', body, role, raw = false } = {}) {
  const headers = {};
  if (body !== undefined) headers['Content-Type'] = 'application/json';
  const s = role ? Auth.get(role) : null;
  if (s) headers.Authorization = 'Bearer ' + s.token;
  const res = await fetch(path, { method, headers, body: body !== undefined ? JSON.stringify(body) : undefined });
  let data = null;
  const text = await res.text();
  try { data = text ? JSON.parse(text) : null; } catch { data = text; }
  if (raw) return { status: res.status, data };
  if (!res.ok) {
    let detail = data && data.detail;
    if (Array.isArray(detail)) detail = detail.map(d => d.msg).join('; ');
    throw new ApiError(res.status, detail || `Ошибка ${res.status}`, data);
  }
  return data;
}

/* --- форматирование --- */
const ROLE_LABEL = { customer: 'клиент', restaurant: 'ресторан', courier: 'курьер', admin: 'администратор', system: 'система' };
const STATUS = {
  created: 'Создан', paid: 'Оплачен', accepted: 'Принят', cooking: 'Готовится', ready: 'Готов',
  courier_assigned: 'Курьер назначен', picked_up: 'У курьера', delivered: 'Доставлен', cancelled: 'Отменён',
};
const STATUS_CHIP = {
  created: '', paid: 'amber', accepted: 'amber', cooking: 'accent', ready: 'accent',
  courier_assigned: 'accent', picked_up: 'accent', delivered: 'green', cancelled: 'red',
};

function money(n) { return (n ?? 0).toLocaleString('ru-RU').replace(/,/g, ' ') + ' ₸'; }
function km(n) { return (n ?? 0).toLocaleString('ru-RU', { maximumFractionDigits: 1 }) + ' км'; }
function hm(iso) {
  if (!iso) return '—';
  return new Date(iso).toLocaleTimeString('ru-RU', { hour: '2-digit', minute: '2-digit', timeZone: 'Asia/Almaty' });
}
function hms(iso) {
  if (!iso) return '—';
  return new Date(iso).toLocaleTimeString('ru-RU', { timeZone: 'Asia/Almaty' });
}
function esc(s) {
  return String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}
function hoursLabel(r) { return r.opens_at === 0 && r.closes_at >= 24 ? 'круглосуточно' : `${String(r.opens_at).padStart(2, '0')}:00–${r.closes_at}:00`; }
function statusChip(st) { return `<span class="chip ${STATUS_CHIP[st] || ''}">${STATUS[st] || st}</span>`; }
function initials(name) { return (name || '?').split(' ').map(w => w[0]).slice(0, 2).join(''); }
function plural(n, one, few, many) {
  const m10 = n % 10, m100 = n % 100;
  if (m10 === 1 && m100 !== 11) return one;
  if (m10 >= 2 && m10 <= 4 && (m100 < 10 || m100 >= 20)) return few;
  return many;
}
function debounce(fn, ms) { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; }
function $(sel, root = document) { return root.querySelector(sel); }
function $$(sel, root = document) { return [...root.querySelectorAll(sel)]; }

/* --- тосты и модалка --- */
function toast(msg, kind = '') {
  const el = document.createElement('div');
  el.className = 'toast ' + kind;
  el.textContent = msg;
  $('#toasts').append(el);
  setTimeout(() => el.remove(), 3800);
}
function showError(e) { toast(e instanceof ApiError ? `${e.status}: ${e.message}` : String(e.message || e), 'error'); }

const Modal = {
  open(html, onMount) {
    $('#modalCard').innerHTML = html;
    $('#modal').classList.remove('hidden');
    if (onMount) onMount($('#modalCard'));
  },
  close() { $('#modal').classList.add('hidden'); $('#modalCard').innerHTML = ''; },
};
document.addEventListener('click', e => { if (e.target.id === 'modal') Modal.close(); });
document.addEventListener('keydown', e => { if (e.key === 'Escape') Modal.close(); });

/* Форма входа, если демо-режим выключен или нужно войти другим аккаунтом */
function loginForm(root, role, onDone) {
  root.innerHTML = `
    <div class="card pad" style="max-width:380px;margin:40px auto">
      <h3 style="margin-bottom:12px">Вход: ${ROLE_LABEL[role]}</h3>
      <form class="stack" id="lf">
        <input class="input" name="email" placeholder="Email" autocomplete="username" required>
        <input class="input" name="password" type="password" placeholder="Пароль" autocomplete="current-password" required>
        <div class="err" id="lfErr"></div>
        <button class="btn btn-primary">Войти</button>
      </form>
    </div>`;
  $('#lf', root).onsubmit = async ev => {
    ev.preventDefault();
    const f = new FormData(ev.target);
    try { await Auth.login(role, f.get('email'), f.get('password')); onDone(); }
    catch (e) { $('#lfErr', root).textContent = e.message; }
  };
}

/* Опрос сервера: один таймер на открытый кабинет */
const Poll = {
  t: null,
  start(fn, ms = 3000) { this.stop(); this.t = setInterval(() => { if (!document.hidden) fn(); }, ms); },
  stop() { if (this.t) clearInterval(this.t); this.t = null; },
};
