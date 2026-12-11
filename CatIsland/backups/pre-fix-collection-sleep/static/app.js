let currentState = null;
let countdownTimer = null;
let catActionTimer = null;
let catSpriteRequest = 0;
const $ = (id) => document.getElementById(id);
const CAT_SPRITES = {
  orange: {name: '橘橘', file: '/static/assets/cats/orange.png'},
  tuxedo: {name: '小墨', file: '/static/assets/cats/tuxedo.png'},
  gray: {name: '灰灰', file: '/static/assets/cats/gray.png'},
  calico: {name: '花花', file: '/static/assets/cats/calico.png'},
  siamese: {name: '可可', file: '/static/assets/cats/siamese.png'},
  star: {name: '星星', file: '/static/assets/cats/star.png'}
};
let activeCatSprite = CAT_SPRITES.orange;
const CAT_STOPS = [
  {id: 'rug-left', x: 34, bottom: 4},
  {id: 'rug-middle-left', x: 42, bottom: 4},
  {id: 'rug-middle', x: 50, bottom: 4},
  {id: 'rug-middle-right', x: 58, bottom: 4},
  {id: 'rug-right', x: 66, bottom: 4}
];
const INVENTORY_LABELS = {
  fish: '小魚乾', yarn: '毛線球', flower: '小花', can: '貓罐頭', shell: '貝殼'
};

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
  $('resource-fish').textContent = state.inventory.fish || 0;
  $('resource-can').textContent = state.inventory.can || 0;
  $('resource-friendship').textContent = state.friendship_points || 0;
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
  renderInventory(state.inventory);
  renderTravel(state);
}

function renderCollection(cats) {
  $('collection-grid').innerHTML = cats.map(cat => `
    <article class="cat-card ${cat.collected ? 'selectable' : 'locked'}" ${cat.collected ? `data-cat-id="${cat.id}"` : ''}>
      <span class="rarity">${cat.collected ? cat.rarity : '尚未遇見'}</span>
      <div class="cat-avatar">${cat.collected
        ? `<img src="/static/assets/cats/${cat.id}.png" alt="${cat.name}" loading="lazy">`
        : '❔'}</div>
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

function renderInventory(inventory) {
  $('inventory-grid').innerHTML = Object.entries(inventory).map(([item, count]) => `
    <article class="inventory-item"><span class="inventory-mark" aria-hidden="true"></span>
    <span><b>${INVENTORY_LABELS[item] || item}</b><small>背包素材</small></span><strong>${count}</strong></article>`).join('');
}

function setActivePanel(panelName) {
  document.querySelectorAll('.game-panel').forEach(panel => {
    const active = panel.id === `panel-${panelName}`;
    panel.hidden = !active;
    panel.classList.toggle('is-open', active);
    panel.setAttribute('aria-hidden', String(!active));
  });
  document.querySelectorAll('.menu-button').forEach(button => {
    const active = button.dataset.panel === (panelName || 'home');
    button.classList.toggle('is-active', active);
    button.setAttribute('aria-pressed', String(active));
  });
}

function setCatPose(pose) {
  const actor = $('cat-actor');
  const nextPose = ['walk', 'idle', 'sit', 'sleep'].includes(pose) ? pose : 'idle';
  actor.dataset.pose = nextPose;
  const activity = {
    walk: '正在小屋裡走動', idle: '正在小屋裡張望',
    sit: '正在小屋裡休息', sleep: '正在睡覺'
  }[nextPose];
  actor.setAttribute('aria-label', `${activeCatSprite.name}${activity}`);
}

function planNextCatAction(delay = 1200) {
  clearTimeout(catActionTimer);
  catActionTimer = setTimeout(() => {
    const actor = $('cat-actor');
    if (actor.dataset.pose === 'sleep') {
      setCatPose('idle');
      planNextCatAction(2500 + Math.random() * 1500);
      return;
    }

    const currentX = Number.parseFloat(actor.style.left) || 51;
    const availableStops = CAT_STOPS.filter(stop => stop.id !== actor.dataset.stop);
    const destination = availableStops[Math.floor(Math.random() * availableStops.length)];
    const walkDuration = Math.max(1000, Math.min(2800, Math.abs(destination.x - currentX) * 55));
    actor.classList.toggle('facing-left', destination.x < currentX);
    actor.classList.toggle('facing-right', destination.x >= currentX);
    actor.style.transitionDuration = `${walkDuration}ms`;
    setCatPose('walk');
    actor.style.left = `${destination.x}%`;
    const mobileBottom = window.matchMedia('(max-width: 760px)').matches ? 11 : destination.bottom;
    actor.style.bottom = `${mobileBottom}%`;
    actor.dataset.stop = destination.id;

    catActionTimer = setTimeout(() => {
      const roll = Math.random();
      setCatPose(roll < 0.22 ? 'sleep' : roll < 0.58 ? 'sit' : 'idle');
      planNextCatAction(4200 + Math.random() * 6200);
    }, walkDuration);
  }, delay);
}

async function loadCatSprite(catId = 'orange') {
  const cat = CAT_SPRITES[catId];
  if (!cat) throw new Error('找不到這隻貓咪的角色素材。');
  const requestId = ++catSpriteRequest;
  const image = new Image();
  image.className = 'cat-image';
  image.alt = cat.name;
  const imageLoaded = new Promise((resolve, reject) => {
    image.onload = resolve;
    image.onerror = () => reject(new Error(`${cat.name}的角色圖片載入失敗。`));
  });
  image.src = cat.file;
  await imageLoaded;
  if (requestId !== catSpriteRequest) return;

  activeCatSprite = cat;
  $('cat-sprite').replaceChildren(image);
  $('cat-name').textContent = cat.name;
  setCatPose($('cat-actor').dataset.pose);
  planNextCatAction(1800);
}

function reactToFeed() {
  clearTimeout(catActionTimer);
  setCatPose('sit');
  planNextCatAction(4800);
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

document.querySelectorAll('.menu-button').forEach(button => {
  button.addEventListener('click', () => {
    setActivePanel(button.dataset.panel === 'home' ? null : button.dataset.panel);
  });
});

document.querySelectorAll('[data-close]').forEach(button => {
  button.addEventListener('click', () => setActivePanel(null));
});

document.addEventListener('keydown', event => {
  if (event.key === 'Escape') setActivePanel(null);
});

document.addEventListener('click', async (event) => {
  const feedButton = event.target.closest('[data-feed]');
  const buyButton = event.target.closest('[data-buy]');
  const catCard = event.target.closest('[data-cat-id]');
  try {
    if (catCard) await loadCatSprite(catCard.dataset.catId);
    if (feedButton) {
      render(await api('/api/feed', {item: feedButton.dataset.feed}));
      reactToFeed();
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

Promise.all([refresh(), loadCatSprite()]).catch(error => showToast(error.message));
