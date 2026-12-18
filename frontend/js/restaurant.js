/* Кабинет ресторана: новые заказы с таймером, заказы в работе, стоп-лист, выручка. */
'use strict';

const Partner = {
  root: null,
  sub: 'new',
  email: store.get('partner:email', null),
  timerT: null,

  async mount(root) {
    this.root = root;
    root.innerHTML = '<div class="empty">Загрузка…</div>';
    const s = await Auth.ensure('restaurant', this.email);
    if (!s) return loginForm(root, 'restaurant', () => this.mount(root));
    this.email = s.user.email;
    await this.render();
    Poll.start(() => this.refresh(), 3000);
  },

  async render() {
    const demo = (await Auth.demoAccounts()).filter(a => a.role === 'restaurant');
    const r = await api('/api/partner/restaurant', { role: 'restaurant' });
    this.root.innerHTML = `
      <div class="cabinet-bar">
        <span class="label">Кабинет партнёра</span>
        ${demo.length ? `<select class="input" id="pAcc" style="width:auto">${demo.map(a => `
          <option value="${esc(a.email)}" ${a.email === this.email ? 'selected' : ''}>${esc(a.full_name.replace('Менеджер ', ''))}</option>`).join('')}</select>` : ''}
        <span class="spacer"></span>
        <span class="chip ${r.is_open ? 'green' : 'red'}">${esc(r.open_label)}</span>
        <span class="muted small">${esc(r.address)} · ${hoursLabel(r)}</span>
      </div>
      <div class="stats" id="pStats"></div>
      <div class="subtabs" id="pSub"></div>
      <div id="pBody"></div>`;
    if ($('#pAcc')) $('#pAcc').onchange = e => { this.email = e.target.value; store.set('partner:email', this.email); this.mount(this.root); };
    await this.refresh();
  },

  async refresh() {
    if (App.tab !== 'restaurant') return;
    try {
      const [stats, nw, active] = await Promise.all([
        api('/api/partner/stats', { role: 'restaurant' }),
        api('/api/partner/orders?scope=new', { role: 'restaurant' }),
        api('/api/partner/orders?scope=active', { role: 'restaurant' }),
      ]);
      $('#pStats').innerHTML = [
        ['Заказов сегодня', stats.orders_today], ['В работе', stats.in_progress],
        ['Доставлено', stats.delivered_today], ['Выручка за день', money(stats.revenue_today)],
        ['Отменено', stats.cancelled_today], ['В стоп-листе', stats.stop_list],
      ].map(([k, v]) => `<div class="card stat"><div class="v">${v}</div><div class="k">${k}</div></div>`).join('');
      const tabs = [['new', 'Новые', nw.length], ['active', 'В работе', active.length], ['done', 'Выдано сегодня', 0], ['menu', 'Меню и стоп-лист', 0]];
      $('#pSub').innerHTML = tabs.map(([k, l, n]) => `<button data-s="${k}" class="${this.sub === k ? 'on' : ''}">${l}${n ? `<span class="count">${n}</span>` : ''}</button>`).join('');
      $$('#pSub [data-s]').forEach(b => b.onclick = () => { this.sub = b.dataset.s; this.refresh(); });
      const body = $('#pBody');
      if (this.sub === 'new') this.renderNew(body, nw);
      else if (this.sub === 'active') this.renderActive(body, active);
      else if (this.sub === 'done') this.renderDone(body, await api('/api/partner/orders?scope=done', { role: 'restaurant' }));
      else if (!body.dataset.menu) await this.renderMenu(body);
      if (this.sub !== 'menu') delete body.dataset.menu;
    } catch (e) { if (e.status === 401) { Auth.clear('restaurant'); this.mount(this.root); } }
  },

  orderHead(o) {
    return `
      <div class="row"><b>Заказ №${o.id}</b>${statusChip(o.status)}<span class="spacer"></span>
        <span class="muted small">${hm(o.created_at)}</span></div>
      <ul class="items-list">${o.items.map(i => `<li><span>${esc(i.name)} × ${i.quantity}</span><span class="num">${money(i.sum)}</span></li>`).join('')}</ul>
      <div class="row wrap small">
        <b class="num">${money(o.total)}</b>
        <span class="chip">${o.payment_method === 'card' ? 'Оплачен картой' : 'Наличными курьеру'}</span>
        <span class="chip">${km(o.distance_km)}</span>
        ${o.scheduled_for ? `<span class="chip amber">Ко времени ${hm(o.scheduled_for)}</span>` : ''}
      </div>
      ${o.customer_comment ? `<div class="note">Клиент: ${esc(o.customer_comment)}</div>` : ''}`;
  },

  renderNew(body, list) {
    if (!list.length) { body.innerHTML = '<div class="card empty">Новых заказов нет. Заказ появится здесь сразу после оплаты.</div>'; return; }
    // не перерисовываем, если набор заказов не изменился — чтобы таймер не прыгал
    const key = list.map(o => o.id).join(',');
    if (body.dataset.key === 'new:' + key) return;
    body.dataset.key = 'new:' + key;
    body.innerHTML = `<div class="order-grid">${list.map(o => `
      <div class="card order-card" data-o="${o.id}">
        ${this.orderHead(o)}
        <div class="row"><span class="muted small">Принять или отклонить за</span><span class="spacer"></span>
          <span class="timer" data-deadline="${o.accept_deadline}"></span></div>
        <div class="timerbar"><div data-bar="${o.accept_deadline}"></div></div>
        <div class="muted small">Время готовки:</div>
        <div class="row">${[15, 25, 35].map(m => `<button class="btn btn-green btn-sm" data-accept="${m}">${m} мин</button>`).join('')}
          <span class="spacer"></span><button class="btn btn-danger btn-sm" data-reject>Отклонить</button></div>
      </div>`).join('')}</div>`;
    $$('[data-o]', body).forEach(card => {
      const id = +card.dataset.o;
      $$('[data-accept]', card).forEach(b => b.onclick = () => this.act(`/api/partner/orders/${id}/accept`, { cook_minutes: +b.dataset.accept }, `Заказ №${id} принят`));
      $('[data-reject]', card).onclick = () => {
        const reason = prompt('Причина отказа', 'Нет нужных продуктов');
        if (reason !== null) this.act(`/api/partner/orders/${id}/reject`, { reason }, `Заказ №${id} отклонён`);
      };
    });
    this.tick();
    clearInterval(this.timerT);
    this.timerT = setInterval(() => this.tick(), 1000);
  },

  tick() {
    $$('[data-deadline]').forEach(el => {
      const left = Math.max(0, Math.round((new Date(el.dataset.deadline) - Date.now()) / 1000));
      el.textContent = `${Math.floor(left / 60)}:${String(left % 60).padStart(2, '0')}`;
      el.classList.toggle('low', left <= 30);
    });
    $$('[data-bar]').forEach(el => {
      const left = Math.max(0, (new Date(el.dataset.bar) - Date.now()) / 1000);
      el.style.width = (left / 120 * 100) + '%';
    });
  },

  renderActive(body, list) {
    delete body.dataset.key;
    if (!list.length) { body.innerHTML = '<div class="card empty">Нет заказов в работе</div>'; return; }
    body.innerHTML = `<div class="order-grid">${list.map(o => `
      <div class="card order-card">
        ${this.orderHead(o)}
        <div class="muted small">${o.ready_eta ? `Готов к ${hm(o.ready_eta)}` : ''}${o.cook_minutes ? ` · готовка ${o.cook_minutes} мин` : ''}</div>
        ${o.status === 'accepted' ? `<button class="btn btn-primary" data-start="${o.id}">Начать готовить</button>` : ''}
        ${o.status === 'cooking' ? `<button class="btn btn-green" data-ready="${o.id}">Готов к выдаче</button>` : ''}
        ${o.status === 'ready' ? '<div class="note">Ищем свободного курьера в радиусе 5 км…</div>' : ''}
        ${o.status === 'courier_assigned' ? `<div class="courier-box"><div class="avatar">${esc(initials(o.courier.name))}</div>
          <div><b>${esc(o.courier.name)}</b><div class="muted small">${esc(o.courier.transport)} · едет за заказом</div></div></div>` : ''}
      </div>`).join('')}</div>`;
    $$('[data-start]', body).forEach(b => b.onclick = () => this.act(`/api/partner/orders/${b.dataset.start}/start`, undefined, 'Готовим'));
    $$('[data-ready]', body).forEach(b => b.onclick = () => this.act(`/api/partner/orders/${b.dataset.ready}/ready`, undefined, 'Заказ готов — назначаем курьера'));
  },

  renderDone(body, list) {
    delete body.dataset.key;
    body.innerHTML = list.length ? `<div class="card"><table class="tbl">
      <tr><th>№</th><th>Состав</th><th>Сумма</th><th>Курьер</th><th>Статус</th><th>Время</th></tr>
      ${list.map(o => `<tr><td>${o.id}</td><td class="muted">${o.items.map(i => esc(i.name) + ' × ' + i.quantity).join(', ')}</td>
        <td class="num">${money(o.total)}</td><td>${o.courier ? esc(o.courier.name) : '—'}</td><td>${statusChip(o.status)}</td>
        <td class="muted">${hm(o.created_at)}</td></tr>`).join('')}</table></div>`
      : '<div class="card empty">Сегодня ещё ничего не выдано</div>';
  },

  async renderMenu(body) {
    delete body.dataset.key;
    body.dataset.menu = '1';
    const m = await api('/api/partner/menu', { role: 'restaurant' });
    body.innerHTML = `<div class="card"><table class="tbl">
      <tr><th>Блюдо</th><th>Категория</th><th>Цена</th><th>В наличии</th></tr>
      ${m.items.map(i => `<tr><td><b>${esc(i.name)}</b><div class="muted small">${esc(i.description || '')}</div></td>
        <td class="muted">${esc(i.category || '')}</td><td class="num">${money(i.price)}</td>
        <td><label class="switch"><input type="checkbox" data-item="${i.id}" ${i.is_available ? 'checked' : ''}><span></span></label>
          ${i.is_available ? '' : '<span class="chip red">Стоп-лист</span>'}</td></tr>`).join('')}
    </table></div>
    <p class="muted small">Закончилось блюдо — выключите переключатель, и клиенты не смогут его заказать.</p>`;
    $$('[data-item]', body).forEach(el => el.onchange = async () => {
      try {
        await api(`/api/partner/menu/${el.dataset.item}`, { method: 'PATCH', role: 'restaurant', body: { is_available: el.checked } });
        toast(el.checked ? 'Блюдо снова в продаже' : 'Блюдо в стоп-листе', 'ok');
        delete body.dataset.menu; this.refresh();
      } catch (e) { showError(e); el.checked = !el.checked; }
    });
  },

  async act(path, body, okMsg) {
    try {
      await api(path, { method: 'POST', role: 'restaurant', body: body ?? {} });
      toast(okMsg, 'ok');
      delete $('#pBody').dataset.key;
      this.refresh();
    } catch (e) { showError(e); this.refresh(); }
  },

  unmount() { clearInterval(this.timerT); },
};
