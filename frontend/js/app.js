/* Переключение кабинетов, часы, сброс демо-данных. */
'use strict';

const App = {
  tab: 'client',
  views: { client: Client, restaurant: Partner, courier: CourierCab, admin: Admin, journal: Journal },

  async show(tab) {
    Poll.stop();
    Partner.unmount();
    this.tab = tab;
    store.set('tab', tab);
    $$('#tabs button').forEach(b => b.classList.toggle('active', b.dataset.tab === tab));
    const root = $('#app');
    try { await this.views[tab].mount(root); }
    catch (e) {
      root.innerHTML = `<div class="card empty">Не удалось загрузить кабинет: ${esc(e.message)}<br><br>
        <button class="btn" onclick="App.show('${tab}')">Повторить</button></div>`;
    }
  },
};

$$('#tabs button').forEach(b => b.onclick = () => App.show(b.dataset.tab));

function tickClock() {
  $('#clock').textContent = 'Астана, ' + new Date().toLocaleTimeString('ru-RU', { hour: '2-digit', minute: '2-digit', timeZone: 'Asia/Almaty' });
}
tickClock();
setInterval(tickClock, 15000);

(async () => {
  const demo = await Auth.demoAccounts();
  if (!demo.length) $('#resetBtn').classList.add('hidden');
  $('#resetBtn').onclick = async () => {
    if (!confirm('Пересоздать базу с демо-данными? Все заказы будут удалены.')) return;
    try {
      await Auth.ensure('admin');
      await api('/api/admin/reset-demo', { method: 'POST', role: 'admin' });
      Auth.clearAll(); Auth.demo = null;
      ['client:cart', 'client:promo', 'client:address'].forEach(k => store.del(k));
      Client.cart = null; Client.promo = ''; Client.addressId = null; Client.view = 'catalog';
      Journal.orderId = null; Journal.log = [];
      toast('Данные сброшены', 'ok');
      App.show(App.tab);
    } catch (e) { showError(e); }
  };
  App.show(store.get('tab', 'client'));
})();
