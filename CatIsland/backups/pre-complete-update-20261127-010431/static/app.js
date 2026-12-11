let currentState = null;
let countdownTimer = null;
const catActors = new Map();
const catActionTimers = new Map();
const $ = (id) => document.getElementById(id);
const CAT_SPRITES = {
  orange: {name: '橘橘', file: '/static/assets/cats/orange.png'},
  tuxedo: {name: '小墨', file: '/static/assets/cats/tuxedo.png'},
  gray: {name: '灰灰', file: '/static/assets/cats/gray.png'},
  calico: {name: '花花', file: '/static/assets/cats/calico.png'},
  siamese: {name: '可可', file: '/static/assets/cats/siamese.png'},
  star: {name: '星星', file: '/static/assets/cats/star.png'}
};
const CAT_STOPS = [32, 41, 50, 59, 68].map(x => ({id: `rug-${x}`, x, bottom: 4}));
const CAT_INITIAL_POSITIONS = {
  1: [50],
  2: [43, 57],
  3: [36, 50, 64]
};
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
  renderFriendshipRewards(state.friendship_rewards || [], state.inventory);
  renderPostcards(state.postcards);
  renderInventory(state.inventory);
  renderTravel(state);
  renderCats(state);
  applyGrowthVisuals(state);
}

function applyGrowthVisuals(state) {
  const stage = state.growth_stage;
  if (!stage) return;

  const stageEl = document.getElementById('growth-stage');
  if (stageEl) {
    stageEl.textContent = `階段：${stage.badge} · 配件：${stage.accessory}`;
  }

  const sprites = document.querySelectorAll('#cat-stage .cat-sprite');
  sprites.forEach((sprite) => {
    sprite.dataset.stage = stage.key;
    sprite.style.transformOrigin = 'bottom center';
    sprite.style.transform = `scale(${stage.scale})`;
  });
}

function renderCollection(cats) {
  const statusLabels = {
    in_room: '🐾 在客廳散步',
    resting: '💤 在房間休息',
    traveling: '🧳 外出旅行中'
  };
  const actionLabels = {
    in_room: '回房間休息',
    resting: '來客廳玩',
    traveling: '旅行中（無法召喚）'
  };
  $('collection-grid').innerHTML = cats.map(cat => `
    <article class="cat-card ${cat.collected ? '' : 'locked'}">
      <span class="rarity">${cat.collected ? cat.rarity : '尚未遇見'}</span>
      <div class="cat-avatar">${cat.collected
        ? `<img src="/static/assets/cats/${cat.id}.png" alt="${cat.name}" loading="lazy">`
        : '❔'}</div>
      <h3>${cat.collected ? cat.name : '神祕貓咪'}</h3>
      <p>${cat.collected ? cat.breed + ' · ' + cat.description : '帶著行李出發，尋找新朋友吧！'}</p>
      ${cat.collected ? `<span class="cat-status status-${cat.status}">${statusLabels[cat.status]}</span>
      <button class="cat-toggle-btn" type="button" data-cat-toggle="${cat.id}" ${cat.status === 'traveling' ? 'disabled' : ''}>${actionLabels[cat.status]}</button>` : ''}
    </article>`).join('');
}

function renderShop(items, inventory) {
  $('shop-grid').innerHTML = items.map(item => `
    <article class="shop-card"><div class="shop-emoji">${item.emoji}</div><h3>${item.name}</h3>
    <p>${item.description}<br>背包持有：${inventory[item.id] || 0}</p>
    <div class="shop-bottom"><b>🪙 ${item.price}</b><button class="buy-btn" data-buy="${item.id}">購買</button></div></article>`).join('');
}

function renderFriendshipRewards(rewards, inventory) {
  const grid = $('friendship-grid');
  if (!grid) return;
  grid.innerHTML = rewards.map(item => `
    <article class="shop-card"><div class="shop-emoji">${item.emoji}</div><h3>${item.name}</h3>
    <p>${item.description}<br>背包持有：${inventory[item.id] || 0}</p>
    <div class="shop-bottom"><b>⭐ ${item.cost} 點</b><button class="buy-btn" data-redeem="${item.id}">兌換</button></div></article>`).join('');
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

function renderTravel(state) {
  const button = $('travel-button');
  const status = $('travel-status');
  const catSelect = $('travel-cat-select');
  const collectedCats = state.collection.filter(cat => cat.collected);
  const selectedCat = collectedCats.find(cat => cat.id === catSelect.value);
  const preferredCat = selectedCat || collectedCats.find(cat => state.active_cats.includes(cat.id)) || collectedCats[0];
  catSelect.innerHTML = collectedCats.map(cat => `<option value="${cat.id}">${cat.name}</option>`).join('');
  catSelect.value = preferredCat ? preferredCat.id : '';
  catSelect.disabled = Boolean(state.travel) || collectedCats.length === 0;
  if (state.travel) {
    button.disabled = true;
    button.textContent = '貓咪旅行中…';
    status.textContent = `${state.travel.cat_name || '貓咪'}正在前往 ${state.travel.place}，還需要 ${state.remaining} 秒。`;
    document.querySelectorAll('input[name="bait"]').forEach(input => input.disabled = true);
  } else {
    button.disabled = collectedCats.length === 0;
    button.textContent = '讓貓咪出發 →';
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

function createCatActor(catId) {
  const cat = CAT_SPRITES[catId];
  if (!cat) throw new Error('找不到這隻貓咪的角色素材。');
  const actor = document.createElement('div');
  actor.className = 'cat-actor facing-left';
  actor.dataset.catId = catId;
  actor.dataset.pose = 'idle';
  actor.setAttribute('role', 'img');
  actor.setAttribute('aria-label', `${cat.name}正在小屋裡張望`);

  const sprite = document.createElement('div');
  sprite.className = 'cat-sprite';
  const image = document.createElement('img');
  image.className = 'cat-image';
  image.src = cat.file;
  image.alt = cat.name;
  image.onerror = () => showToast(`${cat.name}的角色圖片載入失敗。`);
  sprite.append(image);

  const shadow = document.createElement('span');
  shadow.className = 'cat-shadow';
  actor.append(sprite, shadow);
  return actor;
}

function setCatPose(actor, pose) {
  const cat = CAT_SPRITES[actor.dataset.catId];
  const nextPose = pose === 'walk' ? 'walk' : 'idle';
  actor.dataset.pose = nextPose;
  actor.setAttribute('aria-label', `${cat.name}${nextPose === 'walk' ? '正在小屋裡走動' : '正在小屋裡張望'}`);
}

function scheduleCatAction(catId, delay = 1200) {
  clearTimeout(catActionTimers.get(catId));
  const timer = setTimeout(() => {
    catActionTimers.delete(catId);
    const actor = catActors.get(catId);
    if (!actor || !actor.isConnected) return;

    const occupiedStops = new Set(Array.from(catActors.values())
      .filter(other => other !== actor)
      .map(other => other.dataset.targetStop || other.dataset.stop));
    const availableStops = CAT_STOPS.filter(stop =>
      stop.id !== actor.dataset.stop && !occupiedStops.has(stop.id)
    );
    if (availableStops.length === 0) {
      setCatPose(actor, 'idle');
      scheduleCatAction(catId, 1200 + Math.random() * 1200);
      return;
    }

    const currentX = Number.parseFloat(actor.style.left) || 50;
    const destination = availableStops[Math.floor(Math.random() * availableStops.length)];
    const walkDuration = Math.max(1000, Math.min(2800, Math.abs(destination.x - currentX) * 55));
    actor.classList.toggle('facing-left', destination.x < currentX);
    actor.classList.toggle('facing-right', destination.x >= currentX);
    actor.style.transitionDuration = `${walkDuration}ms`;
    setCatPose(actor, 'walk');
    actor.style.left = `${destination.x}%`;
    actor.style.bottom = `${destination.bottom}%`;
    actor.dataset.targetStop = destination.id;

    const arrivalTimer = setTimeout(() => {
      catActionTimers.delete(catId);
      if (catActors.get(catId) !== actor) return;
      actor.dataset.stop = destination.id;
      delete actor.dataset.targetStop;
      setCatPose(actor, 'idle');
      scheduleCatAction(catId, 3200 + Math.random() * 4800);
    }, walkDuration);
    catActionTimers.set(catId, arrivalTimer);
  }, delay);
  catActionTimers.set(catId, timer);
}

function renderCats(state) {
  const stage = $('cat-stage');
  const visibleCats = state.active_cats.filter(id => !state.travel || state.travel.cat_id !== id);
  const visibleIds = new Set(visibleCats);
  stage.dataset.count = String(visibleCats.length);

  for (const [catId, actor] of catActors) {
    if (!visibleIds.has(catId)) {
      clearTimeout(catActionTimers.get(catId));
      catActionTimers.delete(catId);
      catActors.delete(catId);
      actor.remove();
    }
  }

  const initialPositions = CAT_INITIAL_POSITIONS[visibleCats.length] || [];
  visibleCats.forEach((catId, index) => {
    if (catActors.has(catId)) return;
    const actor = createCatActor(catId);
    const initialX = initialPositions[index] ?? CAT_STOPS[index].x;
    actor.style.left = `${initialX}%`;
    actor.style.bottom = '4%';
    actor.dataset.stop = `initial-${initialX}`;
    stage.append(actor);
    catActors.set(catId, actor);
    scheduleCatAction(catId, 1400 + index * 700);
  });

  const caption = document.querySelector('.scene-caption small');
  document.querySelector('.scene-caption').classList.toggle('is-empty', visibleCats.length === 0);
  if (visibleCats.length === 0) {
    caption.textContent = state.travel
      ? '貓咪出門旅行中，客廳靜悄悄的…'
      : '貓咪們都在房間裡休息～';
  } else if (state.travel) {
    caption.textContent = '有夥伴出門旅行，其他貓咪在客廳散步～';
  } else {
    caption.textContent = '午後的陽光剛剛好';
  }
}

function reactToFeed() {
  for (const [catId, actor] of catActors) {
    clearTimeout(catActionTimers.get(catId));
    setCatPose(actor, 'idle');
    scheduleCatAction(catId, 4800);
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
  const redeemButton = event.target.closest('[data-redeem]');
  const catToggle = event.target.closest('[data-cat-toggle]');
  try {
    if (catToggle) {
      render(await api('/api/cats/toggle', {cat_id: catToggle.dataset.catToggle}));
      showToast('已更新貓咪的客廳安排！');
    }
    if (feedButton) {
      render(await api('/api/feed', {item: feedButton.dataset.feed}));
      reactToFeed();
      showToast('喵～謝謝你的餵食！');
    }
    if (buyButton) {
      render(await api('/api/shop/buy', {item: buyButton.dataset.buy}));
      showToast('購買成功，已放進背包！');
    }
    if (redeemButton) {
      const data = await api('/api/friendship/redeem', {item: redeemButton.dataset.redeem});
      render(data);
      showToast(data.redeem_message || '兌換成功！');
    }
  } catch (error) { showToast(error.message); }
});

$('travel-button').addEventListener('click', async () => {
  const bait = document.querySelector('input[name="bait"]:checked').value;
  try {
    render(await api('/api/travel', {bait, cat_id: $('travel-cat-select').value}));
    showToast('貓咪出發旅行囉！');
  } catch (error) { showToast(error.message); }
});

const checkinBtn = document.getElementById('checkin-btn');
if (checkinBtn) {
  checkinBtn.addEventListener('click', async () => {
    try {
      const data = await api('/api/checkin', {});
      render(data);
      showToast(data.checkin_message || '簽到成功！');
    } catch (error) {
      showToast(error.message);
    }
  });
}

refresh().catch(error => showToast(error.message));