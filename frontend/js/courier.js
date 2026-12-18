/* Мобильный кабинет курьера: смена, назначенные заказы, маршрут, заработок. */
'use strict';

const CourierCab = {
  root: null,
  email: store.get('courier:email', null),
  showHistory: false,
  lastKey: '',

  async mount(root) {
    this.root = root;
    root.innerHTML = '<div class="empty">Загрузка…</div>';
    const s = await Auth.ensure('courier', this.email);
    if (!s) return loginForm(root, 'courier', () => this.mount(root));
    this.email = s.user.email;
    this.lastKey = '';
    await this.refresh();
    Poll.start(() => this.refresh(), 3000);
  },

  route(fromLat, fromLng, toLat, toLng) {
    return `https://www.openstreetmap.org/directions?engine=fossgis_osrm_bike&route=${fromLat},${fromLng};${toLat},${toLng}`;
  },

  async refresh() {
    if (App.tab !== 'courier') return;
    let me, hist = [];
    try {
      me = await api('/api/courier/me', { role: 'courier' });
      if (this.showHistory) hist = await api('/api/courier/history', { role: 'courier' });
    } catch (e) { if (e.status === 401) { Auth.clear('courier'); return this.mount(this.root); } return; }
    const key = JSON.stringify([me, hist.length, this.showHistory]);
    if (key === this.lastKey) return;
    this.lastKey = key;
    const demo = (await Auth.demoAccounts()).filter(a => a.role === 'courier');
    const c = me.courier;
    this.root.innerHTML = `
      <div class="cabinet-bar" style="max-width:400px;margin:0 auto 16px">
        <span class="label">Курьер</span><span class="spacer"></span>
        ${demo.length ? `<select class="input" id="kAcc" style="width:auto">${demo.map(a => `
          <option value="${esc(a.email)}" ${a.email === this.email ? 'selected' : ''}>${esc(a.full_name)}</option>`).join('')}</select>` : ''}
      </div>
      <div class="phone"><div class="phone-screen">
        <div class="row"><div class="avatar">${esc(initials(c.name))}</div>
          <div><b>${esc(c.name)}</b><div class="muted small">${esc(c.transport)} · ★ ${c.rating.toFixed(1).replace('.', ',')}</div></div>
          <span class="spacer"></span>
          <label class="switch" title="Смена"><input type="checkbox" id="kShift" ${c.is_on_shift ? 'checked' : ''}><span></span></label>
        </div>
        <div class="grid2">
          <div class="card stat"><div class="v">${me.today.deliveries}</div><div class="k">доставок сегодня</div></div>
          <div class="card stat"><div class="v">${money(me.today.earnings)}</div><div class="k">заработано</div></div>
        </div>
        ${!c.is_on_shift ? `<div class="card shift-banner"><h3>Не на смене</h3>
            <p class="muted">Заказы не назначаются. Включите смену, чтобы система начала подбирать вам заказы.</p>
            <button class="btn btn-primary big-btn btn-block" id="kStart">Выйти на смену</button></div>`
          : !me.active_orders.length ? `<div class="card shift-banner"><h3>Ждём заказ</h3>
            <p class="muted">Система назначит заказ сама — по близости, рейтингу и загрузке. Максимум 2 заказа одновременно.</p></div>`
            : `<div class="muted small">На руках: ${me.active_orders.length} из 2</div>`}
        ${me.active_orders.map(o => this.orderCard(o, c)).join('')}
        <button class="btn btn-ghost" id="kHist">${this.showHistory ? 'Скрыть историю' : 'История доставок'}</button>
        ${this.showHistory ? (hist.length ? `<div class="card">${hist.map(o => `
          <div class="row" style="padding:10px 12px;border-bottom:1px solid var(--line)">
            <div><b>№${o.id}</b> · ${esc(o.restaurant.name)}<div class="muted small">${hm(o.delivered_at)} · ${km(o.distance_km)}</div></div>
            <span class="spacer"></span><b class="num">+${money(o.courier_earning)}</b></div>`).join('')}</div>`
          : '<div class="muted small">Пока нет доставок</div>') : ''}
      </div></div>`;
    if ($('#kAcc')) $('#kAcc').onchange = e => { this.email = e.target.value; store.set('courier:email', this.email); Poll.stop(); this.mount(this.root); };
    const setShift = async on => {
      try { await api('/api/courier/shift', { method: 'POST', role: 'courier', body: { on } }); toast(on ? 'Смена начата' : 'Смена закончена', 'ok'); }
      catch (e) { showError(e); }
      this.lastKey = ''; this.refresh();
    };
    $('#kShift').onchange = e => setShift(e.target.checked);
    if ($('#kStart')) $('#kStart').onclick = () => setShift(true);
    $('#kHist').onclick = () => { this.showHistory = !this.showHistory; this.lastKey = ''; this.refresh(); };
    $$('[data-pick]').forEach(b => b.onclick = () => this.act(`/api/courier/orders/${b.dataset.pick}/pickup`, 'Заказ у вас — везите клиенту'));
    $$('[data-done]').forEach(b => b.onclick = () => this.act(`/api/courier/orders/${b.dataset.done}/deliver`, 'Доставлено!'));
  },

  orderCard(o, c) {
    const toClient = o.status === 'picked_up';
    const from = toClient ? [o.restaurant.lat, o.restaurant.lng] : [c.lat, c.lng];
    const to = toClient ? [o.address_lat, o.address_lng] : [o.restaurant.lat, o.restaurant.lng];
    return `
      <div class="card order-card">
        <div class="row"><b>№${o.id}</b>${statusChip(o.status)}<span class="spacer"></span><b class="num">+${money(o.courier_earning)}</b></div>
        <div class="stack" style="gap:6px">
          <div style="${toClient ? 'opacity:.55' : ''}"><span class="muted small">ЗАБРАТЬ</span><br><b>${esc(o.restaurant.name)}</b> · ${esc(o.restaurant.address)}</div>
          <div style="${toClient ? '' : 'opacity:.75'}"><span class="muted small">ОТВЕЗТИ · ${km(o.distance_km)}</span><br><b>${esc(o.address_text)}</b>
            <div class="muted small">${esc(o.customer.name)} · ${esc(o.customer.phone || '')}</div></div>
          ${o.courier_comment ? `<div class="note">${esc(o.courier_comment)}</div>` : ''}
          <div class="small muted">${o.items_count} ${plural(o.items_count, 'позиция', 'позиции', 'позиций')} ·
            ${o.payment_method === 'cash' ? `<b style="color:var(--amber)">взять наличными ${money(o.total)}</b>` : 'оплачено картой'}
            ${o.delivery_eta ? ` · доставить к ${hm(o.delivery_eta)}` : ''}</div>
        </div>
        <a class="btn btn-sm" target="_blank" rel="noopener" href="${this.route(...from, ...to)}">Маршрут ${toClient ? 'к клиенту' : 'в ресторан'} ↗</a>
        ${toClient ? `<button class="btn btn-green big-btn" data-done="${o.id}">Доставлен</button>`
          : `<button class="btn btn-primary big-btn" data-pick="${o.id}">Забрал заказ</button>`}
      </div>`;
  },

  async act(path, okMsg) {
    try { await api(path, { method: 'POST', role: 'courier', body: {} }); toast(okMsg, 'ok'); }
    catch (e) { showError(e); }
    this.lastKey = ''; this.refresh();
  },
};
