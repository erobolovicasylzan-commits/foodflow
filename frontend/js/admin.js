/* Панель администратора: обзор дня, заказы, рестораны, курьеры, промокоды. */
'use strict';

const Admin = {
  root: null,
  sub: 'overview',
  orderScope: 'active',

  async mount(root) {
    this.root = root;
    root.innerHTML = '<div class="empty">Загрузка…</div>';
    const s = await Auth.ensure('admin');
    if (!s) return loginForm(root, 'admin', () => this.mount(root));
    root.innerHTML = `
      <div class="cabinet-bar"><span class="label">Администратор</span><span class="spacer"></span>
        <span class="muted">${esc(s.user.full_name)}</span></div>
      <div class="subtabs" id="aSub">${[['overview', 'Обзор дня'], ['orders', 'Заказы'], ['restaurants', 'Рестораны'],
        ['couriers', 'Курьеры'], ['promos', 'Промокоды']].map(([k, l]) => `<button data-s="${k}" class="${this.sub === k ? 'on' : ''}">${l}</button>`).join('')}</div>
      <div id="aBody"></div>`;
    $$('#aSub [data-s]').forEach(b => b.onclick = () => {
      this.sub = b.dataset.s;
      $$('#aSub button').forEach(x => x.classList.toggle('on', x === b));
      this.refresh(true);
    });
    await this.refresh(true);
    Poll.start(() => this.refresh(false), 4000);
  },

  async refresh(force) {
    if (App.tab !== 'admin') return;
    const body = $('#aBody');
    // формы промокодов не перерисовываем по таймеру
    if (!force && this.sub === 'promos') return;
    try {
      await ({ overview: () => this.overview(body), orders: () => this.orders(body), restaurants: () => this.restaurants(body),
        couriers: () => this.couriers(body), promos: () => this.promos(body) })[this.sub]();
    } catch (e) { if (e.status === 401) { Auth.clear('admin'); this.mount(this.root); } }
  },

  async overview(body) {
    const d = await api('/api/admin/dashboard', { role: 'admin' });
    const m = d.metrics;
    const tiles = [
      ['Заказов сегодня', m.orders], ['Оборот', money(m.turnover)], ['Средний чек', money(m.avg_check)],
      ['Среднее время доставки', m.avg_delivery_min != null ? m.avg_delivery_min + ' мин' : '—'],
      ['Курьеров на смене', m.couriers_on_shift], ['Активных заказов', m.active],
      ['Отмены', m.cancelled], ['Отклонённых попыток', m.rejected_attempts],
    ];
    const max = Math.max(1, ...d.by_restaurant.map(r => r.orders));
    body.innerHTML = `
      <div class="stats stats-4">${tiles.map(([k, v]) => `<div class="card stat"><div class="v">${v}</div><div class="k">${k}</div></div>`).join('')}</div>
      <div class="admin-cols">
        <div class="card pad"><h3 style="margin-bottom:12px">Заказы по ресторанам</h3>
          ${d.by_restaurant.length ? `<div class="bars">${d.by_restaurant.map(r => `
            <div class="bar-row"><span>${esc(r.name)}</span><div class="bar-track"><div class="bar-fill" style="width:${r.orders / max * 100}%"></div></div>
              <span class="muted num" style="text-align:right">${r.orders} · ${money(r.revenue)}</span></div>`).join('')}</div>`
          : '<div class="muted">Сегодня заказов ещё не было</div>'}
        </div>
        <div class="card pad"><h3 style="margin-bottom:8px">Лента событий</h3>
          <div class="feed">${d.events.map(e => `
            <div class="feed-row"><span class="muted num">${hm(e.created_at)}</span>
              <span>№${e.order_id} · ${esc(e.restaurant)}: ${e.from_status ? STATUS[e.from_status] + ' → ' : ''}<b>${STATUS[e.to_status]}</b>
                <span class="muted small">(${ROLE_LABEL[e.changed_by_role]})</span></span>
              ${e.result === 'ok' ? '<span class="chip green">ok</span>' : '<span class="chip red">rejected</span>'}</div>`).join('') || '<div class="muted">Событий нет</div>'}
          </div></div>
      </div>`;
  },

  async orders(body) {
    const list = await api(`/api/admin/orders?scope=${this.orderScope}`, { role: 'admin' });
    const canCancel = ['created', 'paid', 'accepted'];
    body.innerHTML = `
      <div class="row" style="margin-bottom:12px"><div class="seg">${[['active', 'Активные'], ['all', 'Все'], ['delivered', 'Доставленные'], ['cancelled', 'Отменённые']]
        .map(([k, l]) => `<button data-sc="${k}" class="${this.orderScope === k ? 'on' : ''}">${l}</button>`).join('')}</div>
        <span class="spacer"></span><span class="muted small">${list.length} ${plural(list.length, 'заказ', 'заказа', 'заказов')}</span></div>
      ${list.length ? `<div class="card" style="overflow:auto"><table class="tbl">
        <tr><th>№</th><th>Ресторан</th><th>Клиент</th><th>Сумма</th><th>Курьер</th><th>Статус</th><th>Создан</th><th></th></tr>
        ${list.map(o => `<tr><td>${o.id}</td><td>${esc(o.restaurant.name)}</td><td>${esc(o.customer.name)}</td>
          <td class="num">${money(o.total)}</td><td>${o.courier ? esc(o.courier.name) + ` <span class="muted small">${o.courier_score}</span>` : '—'}</td>
          <td>${statusChip(o.status)}</td><td class="muted">${hm(o.created_at)}</td>
          <td style="white-space:nowrap"><button class="btn btn-sm" data-log="${o.id}">Журнал</button>
            ${o.status === 'ready' && !o.courier ? `<button class="btn btn-sm" data-assign="${o.id}">Назначить</button>` : ''}
            ${canCancel.includes(o.status) ? `<button class="btn btn-sm btn-danger" data-cancel="${o.id}">Отменить</button>` : ''}</td></tr>`).join('')}
      </table></div>` : '<div class="card empty">Заказов нет</div>'}
      <p class="muted small">Администратор может отменить заказ только до начала готовки.</p>`;
    $$('[data-sc]', body).forEach(b => b.onclick = () => { this.orderScope = b.dataset.sc; this.refresh(true); });
    $$('[data-log]', body).forEach(b => b.onclick = () => this.journal(+b.dataset.log));
    $$('[data-assign]', body).forEach(b => b.onclick = () => this.post(`/api/admin/orders/${b.dataset.assign}/assign`, {}, 'Курьер назначен'));
    $$('[data-cancel]', body).forEach(b => b.onclick = () => {
      const reason = prompt('Причина отмены', 'Отменён администратором');
      if (reason !== null) this.post(`/api/admin/orders/${b.dataset.cancel}/cancel`, { reason }, 'Заказ отменён');
    });
  },

  async journal(id) {
    const o = await api(`/api/orders/${id}`, { role: 'admin' });
    Modal.open(`
      <div class="row"><h3>Журнал заказа №${o.id}</h3><span class="spacer"></span>${statusChip(o.status)}</div>
      <p class="muted small">${esc(o.restaurant.name)} → ${esc(o.address_text)} · ${money(o.total)}</p>
      ${historyTable(o.history)}
      <div class="row" style="margin-top:12px"><span class="spacer"></span><button class="btn" onclick="Modal.close()">Закрыть</button></div>`);
  },

  async restaurants(body) {
    const list = await api('/api/admin/restaurants', { role: 'admin' });
    body.innerHTML = `<div class="card" style="overflow:auto"><table class="tbl">
      <tr><th>Ресторан</th><th>Кухня</th><th>Часы</th><th>Заказов сегодня</th><th>Выручка</th><th>Статус</th><th>Приём заказов</th></tr>
      ${list.map(r => `<tr><td><b>${esc(r.name)}</b> <span class="muted small">★ ${r.rating}</span></td><td>${esc(r.cuisine)}</td>
        <td class="muted">${hoursLabel(r)}</td><td class="num">${r.orders_today}</td><td class="num">${money(r.revenue_today)}</td>
        <td><span class="chip ${r.is_open ? 'green' : 'red'}">${esc(r.open_label)}</span></td>
        <td><div class="seg">${[['open', 'Открыт'], ['paused', 'Пауза'], ['closed', 'Закрыт']].map(([k, l]) =>
          `<button data-r="${r.id}" data-st="${k}" class="${r.state === k ? 'on' : ''}">${l}</button>`).join('')}</div></td></tr>`).join('')}
    </table></div>`;
    $$('[data-st]', body).forEach(b => b.onclick = async () => {
      try { await api(`/api/admin/restaurants/${b.dataset.r}`, { method: 'PATCH', role: 'admin', body: { state: b.dataset.st } }); this.refresh(true); }
      catch (e) { showError(e); }
    });
  },

  async couriers(body) {
    const list = await api('/api/admin/couriers', { role: 'admin' });
    body.innerHTML = `<div class="card" style="overflow:auto"><table class="tbl">
      <tr><th>Курьер</th><th>Транспорт</th><th>Рейтинг</th><th>Сейчас везёт</th><th>Доставок сегодня</th><th>Заработок</th><th>Смена</th></tr>
      ${list.map(c => `<tr><td><b>${esc(c.name)}</b><div class="muted small">${esc(c.phone || '')}</div></td><td>${esc(c.transport)}</td>
        <td>★ ${c.rating.toFixed(1)}</td><td>${c.active_orders} из 2</td><td class="num">${c.deliveries_today}</td>
        <td class="num">${money(c.earnings_today)}</td>
        <td><label class="switch"><input type="checkbox" data-c="${c.id}" ${c.is_on_shift ? 'checked' : ''}><span></span></label></td></tr>`).join('')}
    </table></div>
    <p class="muted small">Назначение: Score = 60 % близость к ресторану + 25 % рейтинг + 15 % свободность; радиус 5 км, не больше 2 заказов.</p>`;
    $$('[data-c]', body).forEach(el => el.onchange = async () => {
      try { await api(`/api/admin/couriers/${el.dataset.c}/shift`, { method: 'PATCH', role: 'admin', body: { on: el.checked } }); }
      catch (e) { showError(e); }
      this.refresh(true);
    });
  },

  async promos(body) {
    const list = await api('/api/admin/promo-codes', { role: 'admin' });
    body.innerHTML = `
      <div class="card" style="overflow:auto"><table class="tbl">
        <tr><th>Код</th><th>Скидка</th><th>Ограничения</th><th>Использован</th><th>Активен</th></tr>
        ${list.map(p => `<tr><td><b>${esc(p.code)}</b><div class="muted small">${esc(p.description || '')}</div></td>
          <td>${p.discount_type === 'percent' ? p.value + ' %' + (p.max_discount ? `, до ${money(p.max_discount)}` : '') : money(p.value)}</td>
          <td class="muted">${p.min_order ? 'от ' + money(p.min_order) : 'без минимума'}</td>
          <td class="num">${p.used_count}${p.usage_limit ? ' / ' + p.usage_limit : ''}</td>
          <td><label class="switch"><input type="checkbox" data-p="${p.id}" ${p.is_active ? 'checked' : ''}><span></span></label></td></tr>`).join('')}
      </table></div>
      <div class="card pad" style="margin-top:16px">
        <h3 style="margin-bottom:10px">Новый промокод</h3>
        <form id="pf" class="row wrap">
          <input class="input" name="code" placeholder="КОД" style="width:140px" required>
          <select class="input" name="discount_type" style="width:auto"><option value="percent">%</option><option value="fixed">₸</option></select>
          <input class="input" name="value" type="number" min="1" placeholder="Размер" style="width:100px" required>
          <input class="input" name="max_discount" type="number" min="1" placeholder="Макс. скидка ₸" style="width:140px">
          <input class="input" name="min_order" type="number" min="0" placeholder="Мин. заказ ₸" style="width:130px">
          <input class="input" name="usage_limit" type="number" min="1" placeholder="Лимит" style="width:100px">
          <input class="input" name="description" placeholder="Описание" style="flex:1;min-width:160px">
          <button class="btn btn-primary">Создать</button>
        </form>
      </div>`;
    $$('[data-p]', body).forEach(el => el.onchange = async () => {
      try { await api(`/api/admin/promo-codes/${el.dataset.p}`, { method: 'PATCH', role: 'admin', body: { is_active: el.checked } }); toast('Сохранено', 'ok'); }
      catch (e) { showError(e); el.checked = !el.checked; }
    });
    $('#pf', body).onsubmit = async ev => {
      ev.preventDefault();
      const f = Object.fromEntries(new FormData(ev.target));
      const num = v => (v === '' ? null : +v);
      try {
        await api('/api/admin/promo-codes', {
          method: 'POST', role: 'admin', body: {
            code: f.code, discount_type: f.discount_type, value: +f.value, max_discount: num(f.max_discount),
            min_order: num(f.min_order) ?? 0, usage_limit: num(f.usage_limit), description: f.description || null,
          },
        });
        toast('Промокод создан', 'ok'); this.refresh(true);
      } catch (e) { showError(e); }
    };
  },

  async post(path, body, okMsg) {
    try { await api(path, { method: 'POST', role: 'admin', body }); toast(okMsg, 'ok'); }
    catch (e) { showError(e); }
    this.refresh(true);
  },
};

/* Таблица истории статусов — общая для админки и журнала */
function historyTable(rows, flashId) {
  return `<div class="term"><table>
    <tr><th>id</th><th>from_status</th><th>to_status</th><th>result</th><th>changed_by_role</th><th>created_at</th><th>note</th></tr>
    ${rows.map(h => `<tr class="${h.id === flashId ? 'flash' : ''}"><td>${h.id}</td><td>${h.from_status ?? 'NULL'}</td><td>${h.to_status}</td>
      <td class="${h.result === 'ok' ? 'ok' : 'rej'}">${h.result}</td><td>${h.changed_by_role}</td><td>${hms(h.created_at)}</td>
      <td style="white-space:normal;color:#b9ab9a">${esc(h.note || '')}</td></tr>`).join('')}
  </table></div>`;
}
