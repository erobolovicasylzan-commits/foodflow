/* Кабинет клиента: каталог, поиск, меню, корзина, оформление, отслеживание. */
'use strict';

const DISTRICTS = [
  ['Есиль (левый берег)', 51.1010, 71.4176],
  ['Сарыарка (правый берег)', 51.1690, 71.4200],
  ['Алматинский район', 51.1500, 71.4700],
  ['Байконыр', 51.1750, 71.4450],
  ['Нура', 51.0750, 71.4000],
];

const Client = {
  root: null,
  view: 'catalog',
  filters: { cuisine: [], min_rating: null, fast: false, free: false, q: '' },
  addresses: [],
  addressId: store.get('client:address', null),
  cart: store.get('client:cart', null), // {restaurant_id, restaurant_name, items: {id: {name, price, qty}}}
  promo: store.get('client:promo', ''),
  quote: null,
  quoteError: '',
  restaurant: null,
  orderId: null,
  checkout: { when: 'asap', slot: null, method: 'card', card: '4242 4242 4242 4242', comment: '' },

  async mount(root) {
    this.root = root;
    root.innerHTML = '<div class="empty">Загрузка…</div>';
    const s = await Auth.ensure('customer');
    if (!s) return loginForm(root, 'customer', () => this.mount(root));
    await this.loadAddresses();
    this.render();
  },

  async loadAddresses() {
    this.addresses = await api('/api/me/addresses', { role: 'customer' });
    if (!this.addresses.find(a => a.id === this.addressId)) this.addressId = this.addresses[0]?.id ?? null;
  },
  address() { return this.addresses.find(a => a.id === this.addressId) || null; },

  saveCart() { store.set('client:cart', this.cart); store.set('client:promo', this.promo); },
  cartCount() { return this.cart ? Object.values(this.cart.items).reduce((s, i) => s + i.qty, 0) : 0; },
  cartSum() { return this.cart ? Object.values(this.cart.items).reduce((s, i) => s + i.qty * i.price, 0) : 0; },

  go(view, arg) {
    this.view = view;
    if (view === 'order') this.orderId = arg;
    if (view === 'restaurant') this.restaurant = { id: arg };
    Poll.stop();
    this.render();
    window.scrollTo(0, 0);
  },

  /* ---------- общий каркас ---------- */
  render() {
    const s = Auth.get('customer');
    const n = this.cartCount();
    this.root.innerHTML = `
      <div class="cabinet-bar">
        <span class="label">Клиент</span><span class="spacer"></span>
        <span class="muted">${esc(s.user.full_name)}</span>
        <button class="btn btn-ghost btn-sm" id="cLogout">Сменить аккаунт</button>
      </div>
      <div class="card client-head">
        <a href="#" class="brand" id="cHome" style="text-decoration:none;color:inherit">Food<span>Flow</span></a>
        <select class="input" id="cAddr">
          ${this.addresses.map(a => `<option value="${a.id}" ${a.id === this.addressId ? 'selected' : ''}>${esc(a.label)}: ${esc(a.street)}</option>`).join('')}
          <option value="new">+ Новый адрес</option>
        </select>
        <input class="input" id="cSearch" placeholder="Блюдо, кухня или ресторан" value="${esc(this.filters.q)}">
        <button class="btn" id="cOrders">Мои заказы</button>
        <button class="btn ${n ? 'btn-primary' : ''}" id="cCart" ${n ? '' : 'disabled'}>
          ${n ? `Корзина · ${n} · ${money(this.cartSum())}` : 'Корзина пуста'}</button>
      </div>
      <div id="cBody"></div>`;
    $('#cHome').onclick = e => { e.preventDefault(); this.filters.q = ''; this.go('catalog'); };
    $('#cOrders').onclick = () => this.go('orders');
    $('#cCart').onclick = () => this.cart && this.go('restaurant', this.cart.restaurant_id);
    $('#cLogout').onclick = () => { Auth.clear('customer'); loginForm(this.root, 'customer', () => this.mount(this.root)); };
    $('#cAddr').onchange = e => {
      if (e.target.value === 'new') { e.target.value = this.addressId; return this.addressForm(); }
      this.addressId = +e.target.value; store.set('client:address', this.addressId);
      this.renderBody();
    };
    $('#cSearch').oninput = debounce(e => {
      this.filters.q = e.target.value.trim();
      if (this.view !== 'catalog') { this.view = 'catalog'; }
      this.renderBody();
    }, 250);
    this.renderBody();
  },

  renderBody() {
    const body = $('#cBody');
    if (!body) return;
    ({
      catalog: () => this.renderCatalog(body),
      restaurant: () => this.renderRestaurant(body),
      checkout: () => this.renderCheckout(body),
      orders: () => this.renderOrders(body),
      order: () => this.renderOrder(body),
    })[this.view]();
  },

  refreshHeaderCart() {
    const b = $('#cCart');
    if (!b) return;
    const n = this.cartCount();
    b.disabled = !n;
    b.className = 'btn ' + (n ? 'btn-primary' : '');
    b.textContent = n ? `Корзина · ${n} · ${money(this.cartSum())}` : 'Корзина пуста';
  },

  /* ---------- каталог ---------- */
  async renderCatalog(body) {
    const cuisines = await api('/api/cuisines');
    const f = this.filters;
    const a = this.address();
    const qs = new URLSearchParams();
    if (f.q) qs.set('q', f.q);
    f.cuisine.forEach(c => qs.append('cuisine', c));
    if (f.min_rating) qs.set('min_rating', f.min_rating);
    if (f.fast) qs.set('max_minutes', 35);
    if (f.free) qs.set('free_delivery', 'true');
    if (a) { qs.set('lat', a.lat); qs.set('lng', a.lng); }
    const list = await api('/api/restaurants?' + qs);
    body.innerHTML = `
      <div class="client-layout">
        <aside class="filters">
          <div><h4>Кухня</h4>${cuisines.map(c => `
            <label><input type="checkbox" data-c="${esc(c)}" ${f.cuisine.includes(c) ? 'checked' : ''}> ${esc(c)}</label>`).join('')}</div>
          <div><h4>Рейтинг</h4><div class="seg">
            ${[4.5, 4.0].map(r => `<button data-r="${r}" class="${f.min_rating === r ? 'on' : ''}">${r.toFixed(1).replace('.', ',')}+</button>`).join('')}
          </div></div>
          <div><h4>Доставка</h4>
            <label><input type="checkbox" id="fFast" ${f.fast ? 'checked' : ''}> До 35 минут</label>
            <label><input type="checkbox" id="fFree" ${f.free ? 'checked' : ''}> Есть бесплатная доставка</label>
          </div>
        </aside>
        <section>
          <div class="section-title"><h2>${f.q ? `Поиск: «${esc(f.q)}»` : 'Рестораны рядом'}</h2>
            <span class="spacer"></span><span class="muted small">найдено ${list.length}</span></div>
          ${list.length ? `<div class="rest-grid">${list.map(r => this.restCard(r)).join('')}</div>`
            : '<div class="card empty">Ничего не нашлось. Попробуйте другой запрос или снимите фильтры.</div>'}
        </section>
      </div>`;
    $$('[data-c]', body).forEach(el => el.onchange = () => {
      const c = el.dataset.c;
      f.cuisine = el.checked ? [...f.cuisine, c] : f.cuisine.filter(x => x !== c);
      this.renderBody();
    });
    $$('[data-r]', body).forEach(el => el.onclick = () => {
      const r = +el.dataset.r; f.min_rating = f.min_rating === r ? null : r; this.renderBody();
    });
    $('#fFast', body).onchange = e => { f.fast = e.target.checked; this.renderBody(); };
    $('#fFree', body).onchange = e => { f.free = e.target.checked; this.renderBody(); };
    $$('.rest-card', body).forEach(el => el.onclick = () => this.go('restaurant', +el.dataset.id));
  },

  restCard(r) {
    const matched = r.matched_items?.length
      ? `<div class="matched">${r.matched_items.map(m => esc(m.name)).join(', ')}</div>` : '';
    return `
      <div class="card rest-card ${r.is_open ? '' : 'is-closed'}" data-id="${r.id}">
        <div class="cover" style="background:linear-gradient(135deg, ${r.color}, ${r.color}bb)">
          ${r.is_open ? '' : `<div class="closed">${esc(r.open_label)}</div>`}
        </div>
        <div class="body">
          <div class="title"><span>${esc(r.name)}</span><span class="rating">${r.rating.toFixed(1).replace('.', ',')}</span></div>
          <div class="muted small">${esc(r.cuisine)} · от ${money(r.min_order)}${r.distance_km != null ? ' · ' + km(r.distance_km) : ''}</div>
          ${matched}
          <div class="row wrap">
            ${r.is_open ? `<span class="chip">${r.delivery_min}–${r.delivery_max} мин</span>` : '<span class="chip">Закрыто</span>'}
            ${r.free_delivery_from ? `<span class="chip green">Бесплатно от ${money(r.free_delivery_from)}</span>` : ''}
          </div>
        </div>
      </div>`;
  },

  /* ---------- меню ресторана + корзина ---------- */
  async renderRestaurant(body) {
    const a = this.address();
    const r = await api(`/api/restaurants/${this.restaurant.id}` + (a ? `?lat=${a.lat}&lng=${a.lng}` : ''));
    this.restaurant = r;
    body.innerHTML = `
      <button class="btn btn-ghost btn-sm" id="back">← Все рестораны</button>
      <div class="menu-layout" style="margin-top:10px">
        <div>
          <div class="rest-hero" style="background:linear-gradient(135deg, ${r.color}, ${r.color}cc)">
            <h2>${esc(r.name)}</h2>
            <div style="opacity:.9;margin-top:4px">${esc(r.description || '')}</div>
            <div class="row wrap" style="margin-top:10px;opacity:.95">
              <span>★ ${r.rating.toFixed(1).replace('.', ',')}</span><span>·</span><span>${esc(r.cuisine)}</span><span>·</span>
              <span>${r.is_open ? `${r.delivery_min}–${r.delivery_max} мин` : esc(r.open_label)}</span>
              ${r.distance_km != null ? `<span>·</span><span>${km(r.distance_km)}</span>` : ''}
              <span>·</span><span>минимум ${money(r.min_order)}</span>
            </div>
          </div>
          ${r.categories.filter(c => c.items.length).map(c => `
            <div class="menu-cat"><h3>${esc(c.name)}</h3>
              <div class="dish-grid">${c.items.map(m => this.dishCard(m, r)).join('')}</div></div>`).join('')}
        </div>
        <aside class="card cart" id="cartBox"></aside>
      </div>`;
    $('#back', body).onclick = () => this.go('catalog');
    $$('[data-add]', body).forEach(el => el.onclick = () => this.addToCart(r, +el.dataset.add));
    $$('[data-inc]', body).forEach(el => el.onclick = () => this.changeQty(+el.dataset.inc, +1));
    $$('[data-dec]', body).forEach(el => el.onclick = () => this.changeQty(+el.dataset.dec, -1));
    this.renderCart();
  },

  dishCard(m, r) {
    const inCart = this.cart?.restaurant_id === r.id ? this.cart.items[m.id]?.qty : 0;
    const control = !m.is_available ? '<span class="chip red">Нет в наличии</span>'
      : !r.is_open ? '' : inCart
        ? `<div class="qty"><button data-dec="${m.id}">−</button><span>${inCart}</span><button data-inc="${m.id}">+</button></div>`
        : `<button class="btn btn-sm" data-add="${m.id}">Добавить</button>`;
    return `
      <div class="card dish ${m.is_available ? '' : 'off'}">
        <div style="font-weight:600">${esc(m.name)}</div>
        <div class="desc">${esc(m.description || '')}${m.weight_g ? ` · ${m.weight_g} г` : ''}</div>
        <div class="row"><b class="num">${money(m.price)}</b><span class="spacer"></span>${control}</div>
      </div>`;
  },

  addToCart(r, id) {
    const m = r.categories.flatMap(c => c.items).find(x => x.id === id);
    if (this.cart && this.cart.restaurant_id !== r.id && this.cartCount()) {
      if (!confirm(`В корзине блюда из «${this.cart.restaurant_name}». Очистить корзину?`)) return;
      this.cart = null; this.promo = '';
    }
    if (!this.cart) this.cart = { restaurant_id: r.id, restaurant_name: r.name, items: {} };
    this.cart.items[id] = { name: m.name, price: m.price, qty: 1 };
    this.saveCart();
    this.renderBody(); this.refreshHeaderCart();
  },

  changeQty(id, d) {
    const it = this.cart.items[id];
    it.qty += d;
    if (it.qty <= 0) delete this.cart.items[id];
    if (!this.cartCount()) { this.cart = null; }
    this.saveCart();
    this.renderBody(); this.refreshHeaderCart();
  },

  async fetchQuote() {
    this.quote = null; this.quoteError = '';
    if (!this.cart || !this.addressId) return;
    try {
      this.quote = await api('/api/cart/quote', {
        method: 'POST', role: 'customer', body: {
          restaurant_id: this.cart.restaurant_id, address_id: this.addressId, promo_code: this.promo || null,
          items: Object.entries(this.cart.items).map(([id, i]) => ({ menu_item_id: +id, quantity: i.qty })),
        },
      });
    } catch (e) { this.quoteError = e.message; }
  },

  quoteLines(q) {
    return `
      <div class="sum-line"><span>Блюда</span><span class="num">${money(q.items_total)}</span></div>
      ${q.discount ? `<div class="sum-line discount"><span>Промокод ${esc(q.promo_code)}</span><span class="num">−${money(q.discount)}</span></div>` : ''}
      <div class="sum-line"><span>Доставка, ${km(q.distance_km)}${q.is_peak ? ' <span class="chip amber">час пик ×1,5</span>' : ''}</span>
        <span class="num">${q.free_delivery ? `<s class="muted">${money(q.delivery_fee_full)}</s> 0 ₸` : money(q.delivery_fee)}</span></div>
      <div class="sum-line total"><span>Итого</span><span class="num">${money(q.total)}</span></div>`;
  },

  async renderCart() {
    const box = $('#cartBox');
    if (!box) return;
    const r = this.restaurant;
    if (!this.cart || this.cart.restaurant_id !== r.id) {
      box.innerHTML = `<h3>Корзина</h3><p class="muted">Добавьте блюда из меню.${this.cart ? `<br>Сейчас в корзине блюда из «${esc(this.cart.restaurant_name)}».` : ''}</p>`;
      return;
    }
    await this.fetchQuote();
    const q = this.quote;
    box.innerHTML = `
      <h3 style="margin-bottom:10px">Корзина</h3>
      <ul class="items-list">${Object.entries(this.cart.items).map(([id, i]) => `
        <li><span>${esc(i.name)} × ${i.qty}</span><span class="num">${money(i.price * i.qty)}</span></li>`).join('')}</ul>
      <div class="row" style="margin:12px 0">
        <input class="input" id="promo" placeholder="Промокод" value="${esc(this.promo)}">
        <button class="btn btn-sm" id="promoBtn">Применить</button>
      </div>
      ${this.quoteError ? `<div class="err">${esc(this.quoteError)}</div>` : ''}
      ${q ? this.quoteLines(q) : ''}
      <p class="muted small">Доставка = 200 ₸ + 47 ₸ за км, с 18:00 до 21:00 — в 1,5 раза дороже.
        ${r.free_delivery_from ? `Бесплатно от ${money(r.free_delivery_from)}.` : ''}</p>
      <button class="btn btn-primary btn-block" id="toCheckout" ${q && r.is_open ? '' : 'disabled'}>
        ${r.is_open ? 'Оформить заказ' : esc(r.open_label)}</button>
      <button class="btn btn-ghost btn-sm btn-block" id="clearCart" style="margin-top:6px">Очистить корзину</button>`;
    $('#promoBtn', box).onclick = () => { this.promo = $('#promo', box).value.trim().toUpperCase(); this.saveCart(); this.renderCart(); };
    $('#promo', box).onkeydown = e => { if (e.key === 'Enter') $('#promoBtn', box).click(); };
    $('#toCheckout', box).onclick = () => this.go('checkout');
    $('#clearCart', box).onclick = () => { this.cart = null; this.promo = ''; this.saveCart(); this.renderBody(); this.refreshHeaderCart(); };
  },

  /* ---------- оформление ---------- */
  slots() {
    // интервалы по 30 минут, начиная не раньше чем через час, на ближайшие 12 часов
    const out = [];
    const t = new Date(Date.now() + 60 * 60000);
    t.setSeconds(0, 0);
    t.setMinutes(t.getMinutes() < 30 ? 30 : 60);
    for (let i = 0; i < 24; i++) { out.push(new Date(t)); t.setMinutes(t.getMinutes() + 30); }
    return out;
  },

  async renderCheckout(body) {
    if (!this.cart) return this.go('catalog');
    const addrs = await api(`/api/me/addresses?restaurant_id=${this.cart.restaurant_id}`, { role: 'customer' });
    await this.fetchQuote();
    const c = this.checkout;
    const slots = this.slots();
    if (!c.slot) c.slot = slots[0].toISOString();
    body.innerHTML = `
      <button class="btn btn-ghost btn-sm" id="back">← Вернуться к меню</button>
      <div class="menu-layout" style="margin-top:10px">
        <div class="stack">
          <h2>Оформление заказа · ${esc(this.cart.restaurant_name)}</h2>
          <div class="card pad stack">
            <h3>Адрес</h3>
            ${addrs.map(a => `
              <label class="option ${a.id === this.addressId ? 'on' : ''}">
                <input type="radio" name="addr" value="${a.id}" ${a.id === this.addressId ? 'checked' : ''}>
                <div><b>${esc(a.label)}</b> · ${esc(a.street)}${a.apartment ? ', кв. ' + esc(a.apartment) : ''}
                  <div class="muted small">${km(a.distance_km)} до ресторана${a.courier_comment ? ' · ' + esc(a.courier_comment) : ''}</div></div>
              </label>`).join('')}
            <button class="btn btn-sm" id="newAddr" style="align-self:flex-start">+ Новый адрес</button>
          </div>
          <div class="card pad stack">
            <h3>Время</h3>
            <div class="seg"><button data-when="asap" class="${c.when === 'asap' ? 'on' : ''}">Как можно скорее</button>
              <button data-when="slot" class="${c.when === 'slot' ? 'on' : ''}">Ко времени</button></div>
            ${c.when === 'slot' ? `<select class="input" id="slot">${slots.map(s => `
              <option value="${s.toISOString()}" ${s.toISOString() === c.slot ? 'selected' : ''}>
                ${s.toLocaleDateString('ru-RU', { day: 'numeric', month: 'short', timeZone: 'Asia/Almaty' })},
                ${hm(s.toISOString())}–${hm(new Date(s.getTime() + 30 * 60000).toISOString())}</option>`).join('')}</select>` : ''}
          </div>
          <div class="card pad stack">
            <h3>Оплата</h3>
            <label class="option ${c.method === 'card' ? 'on' : ''}"><input type="radio" name="pm" value="card" ${c.method === 'card' ? 'checked' : ''}>
              <div><b>Картой онлайн</b><div class="muted small">Тестовый шлюз, деньги не списываются</div></div></label>
            ${c.method === 'card' ? `<input class="input" id="card" value="${esc(c.card)}" inputmode="numeric">
              <div class="muted small">4242 4242 4242 4242 — успешно, 4000 0000 0000 0002 — отказ банка</div>` : ''}
            <label class="option ${c.method === 'cash' ? 'on' : ''}"><input type="radio" name="pm" value="cash" ${c.method === 'cash' ? 'checked' : ''}>
              <div><b>Наличными курьеру</b></div></label>
          </div>
          <div class="card pad stack">
            <h3>Комментарий ресторану</h3>
            <textarea class="input" id="comment" rows="2" placeholder="Например: без лука">${esc(c.comment)}</textarea>
          </div>
        </div>
        <aside class="card cart">
          <h3 style="margin-bottom:10px">Ваш заказ</h3>
          <ul class="items-list">${(this.quote?.lines || []).map(l => `<li><span>${esc(l.name)} × ${l.quantity}</span><span class="num">${money(l.sum)}</span></li>`).join('')}</ul>
          <div style="margin-top:10px">${this.quote ? this.quoteLines(this.quote) : `<div class="err">${esc(this.quoteError)}</div>`}</div>
          <div class="err" id="placeErr"></div>
          <button class="btn btn-primary btn-block" id="place" style="margin-top:10px" ${this.quote ? '' : 'disabled'}>
            ${c.method === 'card' ? 'Оплатить' : 'Заказать'} ${this.quote ? money(this.quote.total) : ''}</button>
        </aside>
      </div>`;
    $('#back', body).onclick = () => this.go('restaurant', this.cart.restaurant_id);
    $('#newAddr', body).onclick = () => this.addressForm();
    $$('[name=addr]', body).forEach(el => el.onchange = () => {
      this.addressId = +el.value; store.set('client:address', this.addressId); this.render();
    });
    $$('[data-when]', body).forEach(el => el.onclick = () => { c.when = el.dataset.when; this.renderBody(); });
    $$('[name=pm]', body).forEach(el => el.onchange = () => { c.method = el.value; this.renderBody(); });
    if ($('#slot', body)) $('#slot', body).onchange = e => { c.slot = e.target.value; };
    if ($('#card', body)) $('#card', body).oninput = e => { c.card = e.target.value; };
    $('#comment', body).oninput = e => { c.comment = e.target.value; };
    $('#place', body).onclick = () => this.placeOrder();
  },

  async placeOrder() {
    const c = this.checkout;
    const btn = $('#place'); btn.disabled = true;
    try {
      const o = await api('/api/orders', {
        method: 'POST', role: 'customer', body: {
          restaurant_id: this.cart.restaurant_id, address_id: this.addressId,
          items: Object.entries(this.cart.items).map(([id, i]) => ({ menu_item_id: +id, quantity: i.qty })),
          promo_code: this.promo || null, payment_method: c.method,
          card_number: c.method === 'card' ? c.card : null,
          scheduled_for: c.when === 'slot' ? c.slot : null, comment: c.comment || null,
        },
      });
      this.cart = null; this.promo = ''; c.comment = ''; this.saveCart();
      if (o.payment_error) toast('Оплата не прошла: ' + o.payment_error, 'error');
      else toast(`Заказ №${o.id} оформлен`, 'ok');
      this.go('order', o.id);
    } catch (e) {
      $('#placeErr').textContent = e.message; btn.disabled = false;
    }
  },

  addressForm() {
    Modal.open(`
      <h3 style="margin-bottom:12px">Новый адрес</h3>
      <form class="stack" id="af">
        <div class="grid2"><input class="input" name="label" placeholder="Название (Дом, Учёба…)" required>
          <select class="input" name="district">${DISTRICTS.map((d, i) => `<option value="${i}">${d[0]}</option>`).join('')}</select></div>
        <input class="input" name="street" placeholder="Улица и дом" required>
        <div class="grid2"><input class="input" name="apartment" placeholder="Квартира/офис"><input class="input" name="floor" placeholder="Этаж"></div>
        <input class="input" name="courier_comment" placeholder="Комментарий курьеру (код домофона…)">
        <div class="muted small">Расстояние считается по координатам района × 1,3 — платный API карт не используется.</div>
        <div class="err" id="afErr"></div>
        <div class="row"><span class="spacer"></span><button type="button" class="btn" onclick="Modal.close()">Отмена</button>
          <button class="btn btn-primary">Сохранить</button></div>
      </form>`, card => {
      $('#af', card).onsubmit = async ev => {
        ev.preventDefault();
        const f = Object.fromEntries(new FormData(ev.target));
        const d = DISTRICTS[+f.district];
        // небольшой разброс, чтобы адреса одного района не совпадали
        const jitter = () => (Math.random() - .5) * 0.01;
        try {
          const a = await api('/api/me/addresses', {
            method: 'POST', role: 'customer', body: {
              label: f.label, street: f.street, apartment: f.apartment || null, floor: f.floor || null,
              courier_comment: f.courier_comment || null, lat: d[1] + jitter(), lng: d[2] + jitter(),
            },
          });
          Modal.close();
          await this.loadAddresses();
          this.addressId = a.id; store.set('client:address', a.id);
          this.render();
        } catch (e) { $('#afErr', card).textContent = e.message; }
      };
    });
  },

  /* ---------- мои заказы ---------- */
  async renderOrders(body) {
    const list = await api('/api/orders', { role: 'customer' });
    body.innerHTML = `
      <div class="section-title"><h2>Мои заказы</h2></div>
      ${list.length ? `<div class="card"><table class="tbl">
        <tr><th>№</th><th>Ресторан</th><th>Состав</th><th>Сумма</th><th>Статус</th><th>Создан</th></tr>
        ${list.map(o => `<tr style="cursor:pointer" data-o="${o.id}">
          <td>${o.id}</td><td>${esc(o.restaurant.name)}</td>
          <td class="muted">${o.items.map(i => esc(i.name) + ' × ' + i.quantity).join(', ')}</td>
          <td class="num">${money(o.total)}</td><td>${statusChip(o.status)}</td><td class="muted">${hm(o.created_at)}</td></tr>`).join('')}
      </table></div>` : '<div class="card empty">Заказов пока нет</div>'}`;
    $$('[data-o]', body).forEach(el => el.onclick = () => this.go('order', +el.dataset.o));
  },

  /* ---------- отслеживание ---------- */
  async renderOrder(body) {
    let o;
    try { o = await api(`/api/orders/${this.orderId}`, { role: 'customer' }); }
    catch (e) { body.innerHTML = `<div class="card empty">${esc(e.message)}</div>`; return; }
    body.innerHTML = this.trackHtml(o);
    this.bindOrder(body, o);
    if (!['delivered', 'cancelled'].includes(o.status)) {
      Poll.start(async () => {
        if (this.view !== 'order' || App.tab !== 'client') return Poll.stop();
        try {
          const n = await api(`/api/orders/${this.orderId}`, { role: 'customer' });
          if (n.status !== o.status || JSON.stringify(n.timeline) !== JSON.stringify(o.timeline)) {
            o = n; body.innerHTML = this.trackHtml(o); this.bindOrder(body, o);
            if (['delivered', 'cancelled'].includes(o.status)) Poll.stop();
          }
        } catch { /* сеть */ }
      });
    }
  },

  headline(o) {
    const r = o.restaurant.name;
    return {
      created: 'Ожидает оплаты', paid: `Ждём, когда «${r}» примет заказ`, accepted: `«${r}» принял заказ`,
      cooking: `«${r}» готовит ваш заказ`, ready: 'Заказ готов, подбираем курьера',
      courier_assigned: `Курьер ${o.courier?.name || ''} едет в ресторан`, picked_up: 'Курьер везёт ваш заказ',
      delivered: 'Заказ доставлен. Приятного аппетита!', cancelled: 'Заказ отменён',
    }[o.status];
  },

  trackHtml(o) {
    const steps = [['paid', 'Оплачен'], ['accepted', 'Принят'], ['cooking', 'Готовится'], ['ready', 'Готов'],
      ['picked_up', 'В пути'], ['delivered', 'Доставлен']];
    const doneIdx = steps.reduce((acc, [k], i) => (o.timeline[k] ? i : acc), -1);
    const cancelled = o.status === 'cancelled';
    const etaLine = o.status === 'delivered' ? `Доставлен в ${hm(o.delivered_at)}`
      : cancelled ? esc(o.cancel_reason || '')
        : o.delivery_eta ? `Ожидаемое время доставки — ${hm(o.delivery_eta)}`
          : o.scheduled_for ? `Доставка ко времени: ${hm(o.scheduled_for)}` : '';
    const c = o.courier;
    return `
      <div class="row"><button class="btn btn-ghost btn-sm" id="toOrders">← Мои заказы</button><span class="spacer"></span>
        <span class="muted small">${['delivered', 'cancelled'].includes(o.status) ? '' : 'обновляется само'}</span></div>
      <div class="card track-head ${o.status === 'delivered' ? 'done' : ''}" style="margin-top:10px">
        <div class="row"><span class="muted small">ЗАКАЗ №${o.id} · ${esc(o.restaurant.name).toUpperCase()}</span>
          <span class="spacer"></span>${statusChip(o.status)}</div>
        <h2 style="margin-top:8px">${esc(this.headline(o))}</h2>
        ${cancelled ? '' : `<div class="steps">${steps.map(([k, label], i) => `
          <div class="step ${i <= doneIdx ? 'done' : i === doneIdx + 1 ? 'now' : ''}">
            <div class="bar"></div><div class="t">${label}</div><div class="muted small">${hm(o.timeline[k] || (k === 'picked_up' ? null : null))}</div>
          </div>`).join('')}</div>`}
        <div class="muted small">${etaLine}</div>
        ${o.status === 'paid' && o.accept_seconds_left != null ? `<div class="muted small">Ресторан подтверждает заказ… осталось ${o.accept_seconds_left} с</div>` : ''}
        ${c ? `<div class="courier-box"><div class="avatar">${esc(initials(c.name))}</div>
          <div><b>${esc(c.name)}</b><div class="muted small">${esc(c.transport)} · рейтинг ${c.rating.toFixed(1).replace('.', ',')} · Score назначения ${o.courier_score?.toFixed(2).replace('.', ',')}</div></div>
          <span class="spacer"></span><span class="muted">${esc(c.phone || '')}</span></div>` : ''}
        ${o.status === 'created' ? `<div class="row" style="margin-top:12px">
          <input class="input" id="payCard" value="4242 4242 4242 4242" style="max-width:240px">
          <button class="btn btn-primary" id="payBtn">Оплатить ${money(o.total)}</button>
          <button class="btn btn-danger" id="cancelBtn">Отменить</button></div>` : ''}
      </div>
      <div class="menu-layout" style="margin-top:14px">
        <div class="card pad">
          <h3 style="margin-bottom:8px">Состав заказа</h3>
          <ul class="items-list">${o.items.map(i => `<li><span>${esc(i.name)} × ${i.quantity}</span><span class="num">${money(i.sum)}</span></li>`).join('')}</ul>
          <div style="border-top:1px solid var(--line);margin-top:8px;padding-top:6px">
            <div class="sum-line muted"><span>Блюда</span><span class="num">${money(o.items_total)}</span></div>
            ${o.discount ? `<div class="sum-line discount"><span>Промокод ${esc(o.promo_code)}</span><span class="num">−${money(o.discount)}</span></div>` : ''}
            <div class="sum-line muted"><span>Доставка, ${km(o.distance_km)}${o.is_peak ? ' (час пик)' : ''}</span><span class="num">${money(o.delivery_fee)}</span></div>
            <div class="sum-line total"><span>${o.payment_method === 'card' ? (o.status === 'created' ? 'К оплате картой' : 'Оплачено картой') : 'Наличными курьеру'}</span><span class="num">${money(o.total)}</span></div>
          </div>
          ${this.reviewHtml(o)}
        </div>
        <div class="card pad stack">
          <h3>Куда везём</h3>
          <div><b>${esc(o.address_text)}</b></div>
          ${o.courier_comment ? `<div class="note">${esc(o.courier_comment)}</div>` : ''}
          <div class="muted small">${o.scheduled_for ? 'Ко времени: ' + hm(o.scheduled_for) : 'Как можно скорее'}</div>
        </div>
      </div>`;
  },

  reviewHtml(o) {
    if (o.status !== 'delivered') return '';
    if (o.review) return `<div style="margin-top:14px" class="muted">Ваш отзыв: ресторан ${'★'.repeat(o.review.restaurant_rating)}${o.review.courier_rating ? `, курьер ${'★'.repeat(o.review.courier_rating)}` : ''}</div>`;
    return `
      <div style="margin-top:16px" class="stack" id="review">
        <h3>Оцените заказ</h3>
        <div class="row">Ресторан <span class="stars" data-k="restaurant">${[1, 2, 3, 4, 5].map(n => `<button data-v="${n}">★</button>`).join('')}</span></div>
        ${o.courier ? `<div class="row">Курьер <span class="stars" data-k="courier">${[1, 2, 3, 4, 5].map(n => `<button data-v="${n}">★</button>`).join('')}</span></div>` : ''}
        <textarea class="input" id="rvText" rows="2" placeholder="Комментарий (необязательно)"></textarea>
        <button class="btn btn-primary" id="rvSend" style="align-self:flex-start">Отправить отзыв</button>
      </div>`;
  },

  bindOrder(body, o) {
    $('#toOrders', body).onclick = () => this.go('orders');
    if ($('#payBtn', body)) $('#payBtn', body).onclick = async () => {
      try {
        await api(`/api/orders/${o.id}/pay`, { method: 'POST', role: 'customer', body: { card_number: $('#payCard', body).value } });
        toast('Оплачено', 'ok'); this.renderBody();
      } catch (e) { showError(e); }
    };
    if ($('#cancelBtn', body)) $('#cancelBtn', body).onclick = async () => {
      try { await api(`/api/orders/${o.id}/cancel`, { method: 'POST', role: 'customer', body: {} }); this.renderBody(); }
      catch (e) { showError(e); }
    };
    const rating = {};
    $$('.stars', body).forEach(s => $$('button', s).forEach(b => b.onclick = () => {
      rating[s.dataset.k] = +b.dataset.v;
      $$('button', s).forEach(x => x.classList.toggle('on', +x.dataset.v <= +b.dataset.v));
    }));
    if ($('#rvSend', body)) $('#rvSend', body).onclick = async () => {
      if (!rating.restaurant) return toast('Поставьте оценку ресторану', 'error');
      try {
        await api(`/api/orders/${o.id}/review`, {
          method: 'POST', role: 'customer',
          body: { restaurant_rating: rating.restaurant, courier_rating: rating.courier || null, comment: $('#rvText', body).value || null },
        });
        toast('Спасибо за отзыв!', 'ok'); this.renderBody();
      } catch (e) { showError(e); }
    };
  },
};
