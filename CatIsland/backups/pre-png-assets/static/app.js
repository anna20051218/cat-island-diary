let currentState = null;
let countdownTimer = null;
let catActionTimer = null;
let catBlinkTimer = null;
const $ = (id) => document.getElementById(id);
const CAT_SPRITES = {
  orange: {name: '小橘', file: '/static/assets/cats/orange.svg?v=2', viewBox: '0 0 220 160'}
};
const CAT_POSES = ['walk', 'idle', 'sit', 'sleep'];
const CAT_COMMON_PARTS = ['tail', 'body', 'head', 'eye-open', 'eye-closed'];
const CAT_WALK_LEGS = ['leg-front-left', 'leg-front-right', 'leg-back-left', 'leg-back-right'];
let activeCatSprite = CAT_SPRITES.orange;
const CAT_STOPS = [
  {id: 'rug-left', x: 40, bottom: 7},
  {id: 'rug-middle-left', x: 47, bottom: 7},
  {id: 'rug-middle', x: 55, bottom: 7},
  {id: 'rug-middle-right', x: 62, bottom: 7},
  {id: 'rug-right', x: 69, bottom: 7}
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
  const nextPose = CAT_POSES.includes(pose) ? pose : 'idle';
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
    const currentX = Number.parseFloat(actor.style.left) || 51;
    const availableStops = CAT_STOPS.filter(stop => stop.id !== actor.dataset.stop);
    const destination = availableStops[Math.floor(Math.random() * availableStops.length)];
    actor.classList.toggle('facing-left', destination.x < currentX);
    actor.classList.toggle('facing-right', destination.x >= currentX);
    setCatPose('walk');
    actor.style.left = `${destination.x}%`;
    actor.style.bottom = `${destination.bottom}%`;
    actor.dataset.stop = destination.id;

    const walkDuration = 2900 + Math.random() * 600;
    catActionTimer = setTimeout(() => {
      const roll = Math.random();
      setCatPose(roll < 0.22 ? 'sleep' : roll < 0.58 ? 'sit' : 'idle');
      planNextCatAction(4200 + Math.random() * 6200);
    }, walkDuration);
  }, delay);
}

async function loadCatSprite(catId = 'orange') {
  const cat = CAT_SPRITES[catId] || CAT_SPRITES.orange;
  activeCatSprite = cat;
  const response = await fetch(cat.file);
  if (!response.ok) throw new Error('貓咪角色素材載入失敗。');
  const parsed = new DOMParser().parseFromString(await response.text(), 'image/svg+xml');
  const svg = parsed.documentElement;
  const poses = new Set(Array.from(svg.querySelectorAll('[data-pose]'), pose => pose.dataset.pose));
  const hasRig = CAT_POSES.every(pose => {
    const group = svg.querySelector(`[data-pose="${pose}"]`);
    return group && CAT_COMMON_PARTS.every(part => group.querySelector(`[data-part="${part}"]`));
  });
  const hasWalkLegs = CAT_WALK_LEGS.every(part =>
    svg.querySelector(`[data-pose="walk"] [data-part="${part}"]`)
  );
  if (svg.localName !== 'svg' || parsed.querySelector('parsererror') ||
      svg.getAttribute('viewBox') !== cat.viewBox || !hasRig || !hasWalkLegs ||
      !CAT_POSES.every(pose => poses.has(pose))) {
    throw new Error('貓咪角色素材格式不符合共用動畫規格。');
  }
  $('cat-sprite').replaceChildren(document.importNode(svg, true));
  $('cat-name').textContent = cat.name;
  planNextCatAction(1800);
  planCatBlink();
}

function planCatBlink() {
  clearTimeout(catBlinkTimer);
  catBlinkTimer = setTimeout(() => {
    const actor = $('cat-actor');
    actor.classList.add('is-blinking');
    setTimeout(() => actor.classList.remove('is-blinking'), 170);
    planCatBlink();
  }, 2200 + Math.random() * 3600);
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
  try {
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
