/* «Журнал и API»: история статусов заказа и кнопки, отправляющие разрешённые и запрещённые запросы. */
'use strict';

const Journal = {
  root: null,
  orderId: null,
  log: [],
  flash: null,

  async mount(root) {
    this.root = root;
    root.innerHTML = '<div class="empty">Загрузка…</div>';
    const s = await Auth.ensure('admin');
    if (!s) return loginForm(root, 'admin', () => this.mount(root));
    await this.render();
    Poll.start(() => this.renderHistory(), 4000);
  },

  /* Сессия конкретного демо-аккаунта (например, «чужого» курьера) */
  async as(email) {
    const key = 'j:' + email;
    if (!Auth.get(key)) {
      const acc = (await Auth.demoAccounts()).find(a => a.email === email);
      if (!acc) throw new Error('Демо-аккаунт не найден: ' + email);
      Auth.save(key, await api('/api/auth/login', { method: 'POST', body: { email, password: acc.password } }));
    }
    return key;
  },

  async render() {
    const orders = await api('/api/admin/orders?scope=all', { role: 'admin' });
    if (!this.orderId || !orders.find(o => o.id === this.orderId)) this.orderId = orders[0]?.id ?? null;
    const tables = await api('/api/admin/tables', { role: 'admin' });
    const sys = await api('/api/admin/system', { role: 'admin' });
    this.root.innerHTML = `
      <div class="cabinet-bar"><span class="label">Журнал и API</span><span class="spacer"></span>
        <a class="btn btn-sm" href="/docs" target="_blank">Swagger · /docs ↗</a></div>
      <div class="admin-cols">
        <div class="stack">
          <div class="card pad stack">
            <div class="row"><h3>История заказа</h3><span class="spacer"></span>
              <select class="input" id="jOrder" style="width:auto">${orders.map(o => `
                <option value="${o.id}" ${o.id === this.orderId ? 'selected' : ''}>№${o.id} · ${esc(o.restaurant.name)} · ${STATUS[o.status]}</option>`).join('')}</select></div>
            <div class="term"><span class="prompt">foodflow=#</span> SELECT id, from_status, to_status, result, changed_by_role, created_at
              FROM order_status_history WHERE order_id = <span id="jId">${this.orderId ?? '—'}</span> ORDER BY id;</div>
            <div id="jHist"></div>
          </div>
          <div class="card pad">
            <h3 style="margin-bottom:8px">Ответы сервера</h3>
            <div class="api-log" id="jLog">${this.logHtml()}</div>
          </div>
        </div>
        <div class="stack">
          <div class="card pad stack">
            <h3>Отправить запрос</h3>
            <p class="muted small" style="margin:0">Запрещённый переход отклоняется (409/403), статус не меняется, а попытка остаётся в журнале со значением <b>rejected</b>.</p>
            <button class="btn btn-green" id="jNext">Следующий шаг правильной ролью</button>
            <div class="muted small" style="margin-top:4px">Запрещённые запросы:</div>
            <button class="btn" data-bad="customer-accept">Клиент «принимает» заказ</button>
            <button class="btn" data-bad="customer-paid">Клиент сам ставит «Оплачен»</button>
            <button class="btn" data-bad="foreign-courier">Чужой курьер забирает заказ</button>
            <button class="btn" data-bad="other-restaurant">Другой ресторан принимает заказ</button>
            <button class="btn" data-bad="admin-cancel">Админ отменяет заказ</button>
            <button class="btn" data-bad="skip-to-delivered">Ресторан ставит сразу «Доставлен»</button>
          </div>
          <div class="card pad">
            <div class="term"><span class="prompt">foodflow=#</span> SELECT table_name, COUNT(*) … -- 12 таблиц
              <table style="margin-top:6px">${tables.map(t => `<tr><td>${t.table_name}</td><td style="text-align:right">${t.rows}</td></tr>`).join('')}</table>
              <div class="muted" style="margin-top:6px;color:#b9ab9a">(${tables.length} rows) · блокировка назначения: ${sys.lock_backend} · БД: ${sys.database}</div></div>
          </div>
        </div>
      </div>`;
    $('#jOrder').onchange = e => { this.orderId = +e.target.value; $('#jId').textContent = this.orderId; this.flash = null; this.renderHistory(); };
    $('#jNext').onclick = () => this.next();
    $$('[data-bad]').forEach(b => b.onclick = () => this.bad(b.dataset.bad));
    await this.renderHistory();
  },

  async renderHistory() {
    if (App.tab !== 'journal' || !this.orderId) return;
    const rows = await api(`/api/orders/${this.orderId}/history`, { role: 'admin' });
    const el = $('#jHist');
    if (el) el.innerHTML = historyTable(rows, this.flash) +
      `<div class="muted small" style="margin-top:6px">${rows.filter(r => r.result === 'ok').length} переходов ok ·
        ${rows.filter(r => r.result === 'rejected').length} попыток rejected</div>`;
  },

  logHtml() {
    return this.log.length ? this.log.map(l => `
      <div style="padding:5px 0;border-bottom:1px dashed var(--line)">
        <span class="code" style="color:${l.status < 300 ? 'var(--green)' : 'var(--red)'}">${l.status}</span>
        ${l.method} ${esc(l.path)} <span class="muted">как ${esc(l.who)}</span>
        <div class="muted">${esc(l.detail)}</div></div>`).join('')
      : '<span class="muted">Нажмите кнопку справа</span>';
  },

  async send(who, key, method, path, body) {
    const res = await api(path, { method, role: key, body, raw: true });
    const detail = res.status < 300 ? `→ статус ${STATUS[res.data?.status] || 'ok'}` : (res.data?.detail || '');
    this.log.unshift({ status: res.status, method, path, who, detail });
    this.log = this.log.slice(0, 12);
    $('#jLog').innerHTML = this.logHtml();
    const rows = await api(`/api/orders/${this.orderId}/history`, { role: 'admin' });
    this.flash = rows.length ? rows[rows.length - 1].id : null;
    await this.renderHistory();
    // обновить подпись статуса в списке
    const opt = $(`#jOrder option[value="${this.orderId}"]`);
    const o = await api(`/api/orders/${this.orderId}`, { role: 'admin' });
    if (opt) opt.textContent = `№${o.id} · ${o.restaurant.name} · ${STATUS[o.status]}`;
    return res;
  },

  async ctx() {
    const o = await api(`/api/orders/${this.orderId}`, { role: 'admin' });
    const demo = await Auth.demoAccounts();
    const restEmail = demo.find(a => a.role === 'restaurant' && a.restaurant_id === o.restaurant.id)?.email;
    const otherRest = demo.find(a => a.role === 'restaurant' && a.restaurant_id !== o.restaurant.id)?.email;
    const courierEmail = o.courier ? demo.find(a => a.courier_id === o.courier.id)?.email : null;
    const foreign = demo.find(a => a.role === 'courier' && a.courier_id !== o.courier?.id)?.email;
    const customer = demo.find(a => a.id === o.customer.id)?.email || demo.find(a => a.role === 'customer')?.email;
    return { o, restEmail, otherRest, courierEmail, foreign, customer };
  },

  async next() {
    if (!this.orderId) return;
    try {
      const { o, restEmail, courierEmail, customer } = await this.ctx();
      const tr = to => `/api/orders/${o.id}/transition`;
      const step = {
        created: o.payment_method === 'card'
          ? ['клиент', customer, 'POST', `/api/orders/${o.id}/pay`, { card_number: '4242 4242 4242 4242' }] : null,
        paid: ['ресторан', restEmail, 'POST', tr(), { to_status: 'accepted', cook_minutes: 15 }],
        accepted: ['ресторан', restEmail, 'POST', tr(), { to_status: 'cooking' }],
        cooking: ['ресторан', restEmail, 'POST', tr(), { to_status: 'ready' }],
        ready: ['админ', null, 'POST', `/api/admin/orders/${o.id}/assign`, {}],
        courier_assigned: ['курьер', courierEmail, 'POST', tr(), { to_status: 'picked_up' }],
        picked_up: ['курьер', courierEmail, 'POST', tr(), { to_status: 'delivered' }],
      }[o.status];
      if (!step) return toast('У заказа в этом статусе нет следующего шага', 'error');
      const [who, email, method, path, body] = step;
      const key = email ? await this.as(email) : 'admin';
      await this.send(who + (email ? ` (${email})` : ''), key, method, path, body);
    } catch (e) { showError(e); }
  },

  async bad(kind) {
    if (!this.orderId) return;
    try {
      const { o, restEmail, otherRest, foreign, customer } = await this.ctx();
      const path = `/api/orders/${o.id}/transition`;
      const cases = {
        'customer-accept': ['клиент', customer, { to_status: 'accepted' }],
        'customer-paid': ['клиент', customer, { to_status: 'paid' }],
        'foreign-courier': ['чужой курьер', foreign, { to_status: 'picked_up' }],
        'other-restaurant': ['другой ресторан', otherRest, { to_status: 'accepted', cook_minutes: 15 }],
        'admin-cancel': ['админ', null, { to_status: 'cancelled', reason: 'Проверка из журнала' }],
        'skip-to-delivered': ['ресторан', restEmail, { to_status: 'delivered' }],
      };
      const [who, email, body] = cases[kind];
      const key = email ? await this.as(email) : 'admin';
      await this.send(who + (email ? ` (${email})` : ''), key, 'POST', path, body);
    } catch (e) { showError(e); }
  },
};
