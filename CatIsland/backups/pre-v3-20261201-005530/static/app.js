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
let actionBusy = false;
let stampDate = null;
let requestQueue = Promise.resolve();
const escapeHTML = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));

function itemIcon(id) {
  const item = currentState?.items[id];
  if (!item) return '<span class="unknown-item">小物</span>';
  return `<span class="item-image" data-item-id="${id}" style="--item-scale:${item.image_scale}"><img src="${item.image}" alt="${item.name}" decoding="async"></span>`;
}

function headAvatar(id, name = '貓咪') {
  const cat = currentState?.collection.find(cat => cat.id === id);
  if (!cat) return `<span class="unknown-head">${escapeHTML(name)}</span>`;
  return `<span class="cat-head" data-head-cat="${id}"><svg viewBox="${cat.head_viewbox.join(' ')}" role="img" aria-label="${cat.name}的頭像"><image href="${cat.image}" width="2752" height="1536"/></svg></span>`;
}

function locationVisual(location) {
  if (location?.image) return `<img class="location-image" src="${location.image}" alt="${escapeHTML(location.name)}的風景" loading="lazy">`;
  return `<div class="location-fallback">${escapeHTML(location?.name || '小島角落')}<small>把旅途的風景，留在心裡</small></div>`;
}

function showToast(message) {
  const toast = $('toast');
  toast.textContent = message;
  toast.classList.add('show');
  setTimeout(() => toast.classList.remove('show'), 2400);
}

function api(url, body = null) {
  const operation = requestQueue.catch(() => {}).then(async () => {
    const options = body === null ? {cache: 'no-store'} : {
      method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)
    };
    const response = await fetch(url, options);
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || '發生錯誤，請再試一次。');
    return result;
  });
  requestQueue = operation;
  return operation;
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
  renderCare(state);
  renderCheckin(state);
  renderLatestTravel(state.last_travel_result);
  document.querySelectorAll('[data-item-icon]').forEach(el => { el.innerHTML = itemIcon(el.dataset.itemIcon); });
  applyGrowthVisuals(state);
  updateControls();
}

function applyGrowthVisuals(state) {
  state.collection.filter(cat => cat.collected).forEach(cat => {
    const sprite = catActors.get(cat.id)?.querySelector('.cat-sprite');
    if (!sprite) return;
    sprite.dataset.stage = cat.growth_stage.key;
    sprite.style.transformOrigin = 'bottom center';
    sprite.style.transform = `scale(${cat.growth_stage.scale})`;
  });
}

function renderCare(state) {
  const selected = state.collection.find(cat => cat.id === state.selected_care_cat);
  $('care-selector').innerHTML = state.collection.filter(cat => cat.collected).map(cat => `
    <button class="care-choice" data-care-cat="${cat.id}" aria-pressed="${cat.id === selected.id}">
      ${headAvatar(cat.id)}<span>${cat.name}</span></button>`).join('');
  $('cat-name').textContent = selected.name;
  $('care-avatar').innerHTML = headAvatar(selected.id);
  $('care-status').textContent = selected.status === 'traveling' ? '外出旅行中，回家後再餵食吧！' : '「喵～今天要陪我玩嗎？」';
  $('growth-stage').textContent = `階段：${selected.growth_stage.label}`;
}

function updateControls() {
  if (!currentState) return;
  const cat = currentState.collection.find(cat => cat.id === currentState.selected_care_cat);
  document.querySelectorAll('[data-feed]').forEach(button => {
    button.disabled = actionBusy || cat.status === 'traveling' || !currentState.inventory[button.dataset.feed];
  });
  document.querySelectorAll('[data-care-cat], [data-buy], [data-redeem], [data-cat-toggle]').forEach(button => {
    button.disabled = actionBusy || (button.hasAttribute('data-cat-toggle') && currentState.collection.find(cat => cat.id === button.dataset.catToggle)?.status === 'traveling');
  });
  $('checkin-today').disabled = actionBusy || currentState.checkin.checked_today;
  $('travel-button').disabled = actionBusy || Boolean(currentState.travel);
}

const PAW_STAMP = `<svg class="paw-stamp" viewBox="0 0 80 80" role="img" aria-label="已簽到的空心貓掌印章" fill="none" stroke="currentColor" stroke-width="2.8" stroke-linecap="round" stroke-linejoin="round">
  <ellipse cx="19" cy="29" rx="7" ry="10" transform="rotate(-25 19 29)"/>
  <ellipse cx="34" cy="19" rx="7" ry="10" transform="rotate(-8 34 19)"/>
  <ellipse cx="51" cy="21" rx="7" ry="10" transform="rotate(15 51 21)"/>
  <ellipse cx="64" cy="34" rx="7" ry="10" transform="rotate(30 64 34)"/>
  <path d="M22 56c0-9 7-12 11-18 4-7 11-7 15 0 4 6 12 10 12 19 0 8-8 12-15 8-4-2-6-2-10 0-7 3-14-1-13-9Z"/></svg>`;

function renderCheckin(state) {
  const week = state.checkin;
  $('checkin-range').textContent = `${week.week_start.replaceAll('-', '/')} ～ ${week.week_end.replaceAll('-', '/')}`;
  $('checkin-progress').textContent = `${week.progress} / 7`;
  const start = new Date(`${week.week_start}T00:00:00Z`);
  $('checkin-grid').innerHTML = ['一', '二', '三', '四', '五', '六', '日'].map((label, i) => {
    const day = new Date(start.getTime() + i * 86400000).toISOString().slice(0, 10);
    const checked = week.dates.includes(day);
    return `<div class="checkin-day ${day === week.today ? 'is-today' : ''}" data-date="${day}">
      <b>週${label}</b><small>${day.slice(5).replace('-', '/')}</small>
      <div class="stamp-slot ${checked ? 'is-stamped' : ''} ${day === stampDate ? 'stamp-in' : ''}" aria-label="${day} ${checked ? '已簽到' : '尚未簽到'}">${checked ? PAW_STAMP : ''}</div>
      <span>${checked ? '已簽到' : day === week.today ? '今天' : day < week.today ? '留白的一天' : '等你來'}</span></div>`;
  }).join('');
  stampDate = null;
  $('checkin-today').textContent = week.checked_today ? '今日已簽到，明天見' : '蓋下今天的貓掌印章';
  const reward = week.weekly_reward;
  $('weekly-reward').innerHTML = `<b>每週全勤的小禮物</b><p>週一至週日每天簽到，自動獲得隨機商店物品 ×1。</p>${week.weekly_reward_claimed && reward
    ? `<div class="reward-line">${itemIcon(reward.item_id)}<span>已領取：${state.items[reward.item_id].name} ×${reward.amount}</span></div>`
    : '<small>尚未領取，集滿七個貓掌就會放進背包。</small>'}`;
}

function renderLatestTravel(result) {
  if (!result) {
    $('latest-travel-result').innerHTML = '<div class="empty-state">行李裡裝滿了期待。<br>等貓咪第一次回家，就把旅途的小收穫記在這裡。</div>';
    return;
  }
  const returned = result.legacy ? result.returned_at : new Date(result.returned_at).toLocaleString('zh-TW', {timeZone: 'Asia/Taipei', hour12: false});
  const rewards = result.rewards ? Object.entries(result.rewards).map(([id, amount]) => `<div class="reward-line">${itemIcon(id)}<span>${escapeHTML(currentState.items[id]?.name || '旅行小物')} ×${amount}</span></div>`).join('') : '<p>舊日誌未記錄物品獎勵。</p>';
  $('latest-travel-result').innerHTML = `${locationVisual(result.location)}
    <h3>${escapeHTML(result.location.name)}</h3>
    <p>出發夥伴：${escapeHTML(result.travel_cat_name || '舊日誌未記錄')}<br>返回時間：${escapeHTML(returned)}</p>
    <div class="encounter">${headAvatar(result.encounter_cat_id, result.encounter_cat_name)}<span>遇見 ${escapeHTML(result.encounter_cat_name)}<small>${result.is_new === true ? '新收集的夥伴！' : result.is_new === false ? '熟悉的好朋友' : '舊日誌未記錄收集狀態'}</small></span></div>
    <p>${result.coins === null ? '舊日誌未記錄金幣獎勵。' : `金幣 ＋${result.coins}`}${result.friendship_points ? ` · 友情點數 ＋${result.friendship_points}` : ''}</p>
    <div class="travel-rewards">${rewards}</div>`;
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
    <article class="shop-card">${itemIcon(item.id)}<h3>${item.name}</h3>
    <p>${item.description}<br>背包持有：${inventory[item.id] || 0}</p>
    <div class="shop-bottom"><b>🪙 ${item.price}</b><button class="buy-btn" data-buy="${item.id}">購買</button></div></article>`).join('');
}

function renderFriendshipRewards(rewards, inventory) {
  const grid = $('friendship-grid');
  if (!grid) return;
  grid.innerHTML = rewards.map(item => `
    <article class="shop-card">${itemIcon(item.id)}<h3>${item.name}</h3>
    <p>${item.description}<br>背包持有：${inventory[item.id] || 0}</p>
    <div class="shop-bottom"><b>⭐ ${item.cost} 點</b><button class="buy-btn" data-redeem="${item.id}">兌換</button></div></article>`).join('');
}

function renderPostcards(cards) {
  if (!cards.length) {
    $('postcard-grid').innerHTML = '<div class="empty-state">還沒有收到明信片。<br>等貓咪旅行回家，就會有新的旅行回憶喔！</div>';
    return;
  }
  $('postcard-grid').innerHTML = cards.map(card => {
    const catId = card.cat_id || currentState.collection.find(cat => cat.name === card.cat_name)?.id;
    return `<article class="postcard">${locationVisual(card.location)}<small>${escapeHTML(card.date)}</small><h3>寄自 ${escapeHTML(card.place)}</h3>
      <div class="encounter">${headAvatar(catId, card.cat_name)}<span>遇見了 ${escapeHTML(card.cat_name)}</span></div><p>🐾 ${escapeHTML(card.message)}</p></article>`;
  }).join('');
}

function renderInventory(inventory) {
  $('inventory-grid').innerHTML = Object.entries(inventory).map(([item, count]) => `
    <article class="inventory-item">${itemIcon(item)}
    <span><b>${escapeHTML(currentState.items[item]?.name || '未知小物')}</b><small>背包素材</small></span><strong>${count}</strong></article>`).join('');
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

function reactToFeed(catId) {
  const actor = catActors.get(catId);
  if (actor) {
    clearTimeout(catActionTimers.get(catId));
    setCatPose(actor, 'idle');
    actor.classList.remove('just-fed');
    void actor.offsetWidth;
    actor.classList.add('just-fed');
    setTimeout(() => actor.classList.remove('just-fed'), 900);
    scheduleCatAction(catId, 4800);
  }
  if (currentState.selected_care_cat === catId) {
    $('care-avatar').classList.remove('just-fed');
    void $('care-avatar').offsetWidth;
    $('care-avatar').classList.add('just-fed');
    setTimeout(() => $('care-avatar').classList.remove('just-fed'), 900);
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

async function runAction(action) {
  if (actionBusy) return;
  actionBusy = true;
  updateControls();
  try { await action(); }
  catch (error) { showToast(error.message); }
  finally { actionBusy = false; updateControls(); }
}

document.addEventListener('click', event => {
  const button = event.target.closest('[data-feed], [data-buy], [data-redeem], [data-cat-toggle], [data-care-cat]');
  if (!button || button.disabled) return;
  runAction(async () => {
    if (button.hasAttribute('data-care-cat')) {
      render(await api('/api/cats/select', {cat_id: button.dataset.careCat}));
    } else if (button.hasAttribute('data-cat-toggle')) {
      render(await api('/api/cats/toggle', {cat_id: button.dataset.catToggle}));
      showToast('已更新貓咪的客廳安排！');
    } else if (button.hasAttribute('data-feed')) {
      const catId = currentState.selected_care_cat;
      const state = await api('/api/feed', {item: button.dataset.feed, cat_id: catId});
      render(state);
      reactToFeed(state.fed_cat_id);
      showToast('喵～謝謝你的餵食！');
    } else if (button.hasAttribute('data-buy')) {
      render(await api('/api/shop/buy', {item: button.dataset.buy}));
      showToast('購買成功，已放進背包！');
    } else if (button.hasAttribute('data-redeem')) {
      const state = await api('/api/friendship/redeem', {item: button.dataset.redeem});
      render(state);
      showToast(state.redeem_message);
    }
  });
});

$('travel-button').addEventListener('click', () => runAction(async () => {
  const bait = document.querySelector('input[name="bait"]:checked').value;
  render(await api('/api/travel', {bait, cat_id: $('travel-cat-select').value}));
  showToast('貓咪出發旅行囉！');
}));

$('checkin-btn').addEventListener('click', () => {
  setActivePanel('checkin');
  refresh().catch(error => showToast(error.message));
});
$('checkin-today').addEventListener('click', () => runAction(async () => {
  const data = await api('/api/checkin', {});
  stampDate = data.checkin.today;
  render(data);
  showToast(data.checkin_message);
}));

// 多分頁返回與台灣午夜換日時同步後端狀態。
window.addEventListener('focus', () => refresh().catch(error => showToast(error.message)));
document.addEventListener('visibilitychange', () => {
  if (!document.hidden) refresh().catch(error => showToast(error.message));
});
setInterval(() => {
  if (!document.hidden && !actionBusy) refresh().catch(error => showToast(error.message));
}, 30000);
refresh().catch(error => showToast(error.message));
