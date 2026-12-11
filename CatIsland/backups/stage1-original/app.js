let currentState = null;
let countdownTimer = null;
const $ = (id) => document.getElementById(id);

function showToast(message) {
  const toast = $('toast');
  toast.textContent = message;
  toast.classList.add('show');
  setTimeout(() => toast.classList.remove('show'), 2400);
}

async function api(url, body = null) {
  const options = body === null ? {} : {
    method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)
  };
  const response = await fetch(url, options);
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || '發生錯誤，請再試一次。');
  return result;
}

function render(state) {
  currentState = state;
  $('coins').textContent = state.coins;
  $('collection-progress').textContent = `${state.collection_count} / ${state.collection_total}`;
  $('collection-pill').textContent = `已收集 ${state.collection_count} / ${state.collection_total}`;
  $('level').textContent = `Lv. ${state.level}`;
  $('postcard-count').textContent = `${state.postcards.length} 張`;
  $('fish-count').textContent = state.inventory.fish || 0;
  $('can-count').textContent = state.inventory.can || 0;
  const needed = state.level * 50;
  $('growth-text').textContent = `${state.growth} / ${needed}`;
  $('growth-bar').style.width = `${Math.min(100, state.growth / needed * 100)}%`;
  renderCollection(state.collection);
  renderShop(state.shop, state.inventory);
  renderPostcards(state.postcards);
  renderTravel(state);
}

function renderCollection(cats) {
  $('collection-grid').innerHTML = cats.map(cat => `
    <article class="cat-card ${cat.collected ? '' : 'locked'}">
      <span class="rarity">${cat.collected ? cat.rarity : '尚未遇見'}</span>
      <div class="cat-avatar">${cat.collected ? '🐱' : '❔'}</div>
      <h3>${cat.collected ? cat.name : '神祕貓咪'}</h3>
      <p>${cat.collected ? cat.breed + ' · ' + cat.description : '帶著行李出發，尋找新朋友吧！'}</p>
    </article>`).join('');
}

function renderShop(items, inventory) {
  $('shop-grid').innerHTML = items.map(item => `
    <article class="shop-card"><div class="shop-emoji">${item.emoji}</div><h3>${item.name}</h3>
    <p>${item.description}<br>背包持有：${inventory[item.id] || 0}</p>
    <div class="shop-bottom"><b>🪙 ${item.price}</b><button class="buy-btn" data-buy="${item.id}">購買</button></div></article>`).join('');
}

function renderPostcards(cards) {
  if (!cards.length) {
    $('postcard-grid').innerHTML = '<div class="empty-state">💌 還沒有收到明信片。<br>等貓咪旅行回家，就會有新的旅行回憶喔！</div>';
    return;
  }
  $('postcard-grid').innerHTML = cards.map(card => `
    <article class="postcard"><small>${card.date}</small><h3>寄自 ${card.place}</h3>
    <p>🐾 遇見了 ${card.cat_name}<br>${card.message}</p></article>`).join('');
}

function renderTravel(state) {
  const button = $('travel-button');
  const status = $('travel-status');
  if (state.travel) {
    button.disabled = true;
    button.textContent = '貓咪旅行中…';
    status.textContent = `貓咪正在前往 ${state.travel.place}，還需要 ${state.remaining} 秒。`;
    document.querySelectorAll('input[name="bait"]').forEach(input => input.disabled = true);
  } else {
    button.disabled = false;
    button.textContent = '讓貓咪出發　→';
    status.textContent = '準備好就可以出發囉！';
    document.querySelectorAll('input[name="bait"]').forEach(input => input.disabled = false);
  }
  if (countdownTimer) clearInterval(countdownTimer);
  if (state.travel) {
    countdownTimer = setInterval(async () => {
      try {
        const updated = await api('/api/state');
        render(updated);
        if (!updated.travel && updated.travel_result) {
          showToast(updated.travel_result.message);
        }
      } catch (error) { showToast(error.message); }
    }, 3000);
  }
}

async function refresh() {
  const state = await api('/api/state');
  render(state);
  if (state.travel_result) showToast(state.travel_result.message);
}

document.querySelectorAll('.tab').forEach(button => {
  button.addEventListener('click', () => {
    document.querySelectorAll('.tab').forEach(tab => tab.classList.remove('active'));
    document.querySelectorAll('.panel').forEach(panel => panel.classList.remove('active'));
    button.classList.add('active');
    $('panel-' + button.dataset.tab).classList.add('active');
  });
});

document.addEventListener('click', async (event) => {
  const feedButton = event.target.closest('[data-feed]');
  const buyButton = event.target.closest('[data-buy]');
  try {
    if (feedButton) {
      render(await api('/api/feed', {item: feedButton.dataset.feed}));
      showToast('喵～謝謝你的餵食！');
    }
    if (buyButton) {
      render(await api('/api/shop/buy', {item: buyButton.dataset.buy}));
      showToast('購買成功，已放進背包！');
    }
  } catch (error) { showToast(error.message); }
});

$('travel-button').addEventListener('click', async () => {
  const bait = document.querySelector('input[name="bait"]:checked').value;
  try {
    render(await api('/api/travel', {bait}));
    showToast('貓咪出發旅行囉！');
  } catch (error) { showToast(error.message); }
});

refresh().catch(error => showToast(error.message));
