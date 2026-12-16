let currentState = null;
let countdownTimer = null;
const catActors = new Map();
const catMotionStates = new Map();
const $ = (id) => document.getElementById(id);
const CAT_SPRITES = {
  orange: {name: '橘橘', file: '/static/assets/cats/orange.png'},
  tuxedo: {name: '小墨', file: '/static/assets/cats/tuxedo.png'},
  gray: {name: '灰灰', file: '/static/assets/cats/gray.png'},
  calico: {name: '花花', file: '/static/assets/cats/calico.png'},
  siamese: {name: '可可', file: '/static/assets/cats/siamese.png'},
  star: {name: '星星', file: '/static/assets/cats/star.png'}
};
let actionBusy = false;
let stampDate = null;
let requestQueue = Promise.resolve();
let selectedScene = 'living_room';
let interactionMode = 'normal';
let touchDragState = null;
let touchDragIcon = null;
let suppressModeClick = false;
let suppressModeClickTimer = null;
let movementFrame = null;
let movementVisible = true;
let lastMovementFrameTime = 0;
let musicPlayer = null;
let petPlayer = null;
let purrTimer = null;
let cursorImage = null;
let cursorPointer = null;
let cursorOnStage = false;
let pendingEvolutionCat = null;
const BOX_CLOSED_SRC = '/static/assets/ui/box.png';
const BOX_OPEN_SRC = '/static/assets/ui/box_open.png';
let movePopoverCatId = null;
let boxResetTimer = null;
let minigameBusy = false;
const PLAYER_ID_KEY = 'cat_island_player_id';
function createPlayerId() {
  if (typeof crypto.randomUUID === 'function') return crypto.randomUUID();
  const bytes = new Uint8Array(16);
  crypto.getRandomValues(bytes);
  bytes[6] = (bytes[6] & 0x0f) | 0x40;
  bytes[8] = (bytes[8] & 0x3f) | 0x80;
  const hex = Array.from(bytes, value => value.toString(16).padStart(2, '0')).join('');
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
}
let playerId = localStorage.getItem(PLAYER_ID_KEY);
if (!playerId) {
  playerId = createPlayerId();
  localStorage.setItem(PLAYER_ID_KEY, playerId);
}
let soundEnabled = localStorage.getItem('cat-island-sound') !== 'off';
let musicEnabled = localStorage.getItem('cat-island-music') !== 'off';
const escapeHTML = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));

function itemIcon(id) {
  const item = currentState?.items[id];
  if (!item) return '<span class="unknown-item">小物</span>';
  return `<span class="item-image" data-item-id="${id}" style="--item-scale:${item.image_scale}"><img src="${item.image}" alt="${item.name}" decoding="async"></span>`;
}

function headAvatar(id, name = '貓咪') {
  const cat = currentState?.collection.find(cat => cat.id === id);
  if (!cat) return `<span class="unknown-head">${escapeHTML(name)}</span>`;
  return `<span class="cat-head" data-head-cat="${id}"><svg viewBox="${cat.head_viewbox.join(' ')}" role="img" aria-label="${cat.name}的頭像"><image href="${cat.current_image || cat.image}" width="2752" height="1536"/></svg></span>`;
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
    const options = body === null ? {
      cache: 'no-store', headers: {'X-Player-Id': playerId}
    } : {
      method: 'POST', headers: {'Content-Type': 'application/json', 'X-Player-Id': playerId}, body: JSON.stringify(body)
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
  renderInitialChoice(state);
  renderDailyTasks(state.daily_tasks);
  renderIntimacy(state);
  renderMinigame(state);
  setupScene(state);
  setupAudioControls();
  document.querySelectorAll('[data-item-icon]').forEach(el => { el.innerHTML = itemIcon(el.dataset.itemIcon); });
  applyGrowthVisuals(state);
  updateControls();
}

function renderInitialChoice(state) {
  const modal = $('initial-modal');
  modal.hidden = Boolean(state.initial_choice_confirmed);
  if (!state.initial_choice_confirmed) {
    const descriptions = {
      orange: '熱情又貪吃，最喜歡曬太陽。',
      tuxedo: '穿著小西裝，看起來很有精神。',
    };
    $('initial-cat-grid').innerHTML = ['orange','tuxedo'].map(id => {
      const cat = state.collection.find(c => c.id === id);
      const name = ({orange:'橘橘',tuxedo:'小墨'})[id];
      return `<button class="initial-cat-card" type="button" data-initial-cat="${id}">
        <img src="/static/assets/cats/${id}.png" alt="${name}">
        <b>${name}</b><p>${descriptions[id]}</p></button>`;
    }).join('');
  }
}

function renderDailyTasks(tasks) {
  if (!tasks) return;
  const illustrations = {
    pet: {src: '/static/assets/tasks/task_petting.png', alt: '溫柔陪伴'},
    feed: {src: '/static/assets/tasks/task_feeding.png', alt: '美味時光'},
    garden: {src: '/static/assets/tasks/task_garden.png', alt: '花園探險'},
    wand: {src: '/static/assets/tasks/task_play.png', alt: '一起去玩'},
  };
  $('daily-task-grid').innerHTML = tasks.items.map(task => {
    const done = task.progress >= task.target;
    const label = task.claimed ? '已領取' : done ? '領取獎勵' : `進度 ${task.progress} / ${task.target}`;
    const illustration = illustrations[task.id];
    return `<article class="daily-task-card daily-task" data-task="${task.id}">
      <div class="task-info-left"><h3>${task.name}</h3><p>${task.description}</p><p>獎勵：${task.reward} 金幣</p>
        <button class="small-btn" type="button" data-task-claim="${task.id}" ${task.claimed || !done ? 'disabled' : ''}>${label}</button>
      </div>${illustration ? `<img src="${illustration.src}" class="task-illustration" alt="${illustration.alt}">` : ''}</article>`;
  }).join('');
}

function renderIntimacy(state) {
  const cat = state.collection.find(c => c.id === state.selected_care_cat);
  const storyUnlock = $('intimacy-story-unlock');
  if (!cat) {
    $('intimacy-title').textContent = '初次見面';
    $('intimacy-value').textContent = '0 / 10 親密度';
    $('intimacy-bar').style.width = '0%';
    storyUnlock.hidden = true;
    return;
  }
  $('intimacy-title').textContent = cat.intimacy_title;
  $('intimacy-value').textContent = `${cat.intimacy} / 10 親密度`;
  const width = Math.min(100, cat.intimacy / 10 * 100);
  $('intimacy-bar').style.width = `${width}%`;
  storyUnlock.hidden = cat.intimacy < 10;
}

function setupScene(state) {
  if (!state) return;
  const scene = selectedScene || 'living_room';
  const room = $('room-scene');
  const image = state.scenes[scene].image;
  const background = room.querySelector('.room-illustration');
  if (background.getAttribute('src') !== image) background.src = image;
  room.querySelector('.scene-caption b').textContent = state.scenes[scene].name;
  document.querySelectorAll('[data-scene]').forEach(button => button.setAttribute('aria-pressed', String(button.dataset.scene === scene)));
  const gardenCat = state.collection.find(cat => cat.collected && cat.scene === 'garden' &&
    !(state.travel && state.travel.cat_id === cat.id));
  $('garden-walk-btn').hidden = scene !== 'garden' || !gardenCat;
  if (gardenCat) $('garden-walk-btn').dataset.catId = gardenCat.id;
}

function setupAudioControls() {
  const music = $('music-toggle');
  const sound = $('sound-toggle');
  music.textContent = '音樂';
  sound.textContent = '音效';
  music.setAttribute('aria-label', `背景音樂${musicEnabled ? '開啟' : '關閉'}`);
  sound.setAttribute('aria-label', `音效${soundEnabled ? '開啟' : '關閉'}`);
  music.setAttribute('aria-pressed', String(musicEnabled));
  sound.setAttribute('aria-pressed', String(soundEnabled));
}

function updateModeCursor() {
  document.documentElement.dataset.cursorMode = interactionMode;
  document.querySelectorAll('[data-mode]').forEach(button => {
    button.setAttribute('aria-pressed', String(button.dataset.mode === interactionMode));
  });
  if (interactionMode !== 'normal' && !cursorImage) {
    cursorImage = document.createElement('img');
    cursorImage.className = 'custom-pointer';
    cursorImage.alt = '';
    cursorImage.setAttribute('aria-hidden', 'true');
    document.body.append(cursorImage);
  }
  if (cursorImage && interactionMode !== 'normal') {
    const cursorFile = interactionMode === 'pet' ? 'pet_hand_64.png' : 'cat_wand_64.png';
    const cursorSrc = `/static/assets/ui/cursors/${cursorFile}`;
    if (cursorImage.getAttribute('src') !== cursorSrc) cursorImage.src = cursorSrc;
  }
  if (interactionMode === 'normal') {
    hideCustomCursor();
  } else if (cursorOnStage && cursorPointer) {
    showCustomCursor();
  }
}

function canShowStageCursor() {
  return interactionMode !== 'normal' &&
    matchMedia('(pointer: fine)').matches &&
    !document.hidden &&
    !document.querySelector('.modal-backdrop:not([hidden])') &&
    !document.querySelector('.game-panel:not([hidden])');
}

function showCustomCursor() {
  if (!canShowStageCursor() || !cursorImage || !cursorPointer || !cursorOnStage) return;
  const file = interactionMode === 'pet' ? 'pet_hand_64.png' : 'cat_wand_64.png';
  const src = `/static/assets/ui/cursors/${file}`;
  if (cursorImage.getAttribute('src') !== src) cursorImage.src = src;
  cursorImage.style.transform = `translate3d(${cursorPointer.x - 8}px, ${cursorPointer.y - 8}px, 0)`;
  cursorImage.classList.add('is-visible');
  $('cat-stage').classList.add('custom-cursor-active');
}

function hideCustomCursor() {
  cursorOnStage = false;
  cursorPointer = null;
  $('cat-stage').classList.remove('custom-cursor-active');
  cursorImage?.classList.remove('is-visible');
}

function updateStageCursor(event) {
  if (event.pointerType !== 'mouse' || !matchMedia('(pointer: fine)').matches) {
    hideCustomCursor();
    return;
  }
  cursorOnStage = true;
  cursorPointer = {x: event.clientX, y: event.clientY};
  showCustomCursor();
}

const cursorStage = $('cat-stage');
cursorStage.addEventListener('pointerenter', updateStageCursor);
cursorStage.addEventListener('pointermove', updateStageCursor);
cursorStage.addEventListener('pointerleave', hideCustomCursor);
window.addEventListener('blur', hideCustomCursor);
document.documentElement.addEventListener('pointerleave', hideCustomCursor);
document.addEventListener('visibilitychange', () => {
  if (document.hidden) hideCustomCursor();
});
const cursorModalObserver = new MutationObserver(() => {
  if (document.querySelector('.modal-backdrop:not([hidden])')) hideCustomCursor();
});
document.querySelectorAll('.modal-backdrop').forEach(modal => {
  cursorModalObserver.observe(modal, {attributes: true, attributeFilter: ['hidden']});
});

function applyGrowthVisuals(state) {
  state.collection.filter(cat => cat.collected).forEach(cat => {
    const sprite = catActors.get(cat.id)?.querySelector('.cat-sprite');
    if (!sprite) return;
    sprite.dataset.stage = cat.growth_stage.key;
    sprite.style.transform = '';
  });
}

function renderCare(state) {
  const selected = state.collection.find(cat => cat.id === state.selected_care_cat);
  const evolutionHint = $('growth-evolution-hint');
  if (!selected) {
    $('care-selector').innerHTML = '';
    $('cat-name').textContent = '尚未選擇';
    $('care-avatar').innerHTML = '';
    $('cat-evo-title').hidden = true;
    $('care-status').textContent = '請先選擇第一隻貓咪夥伴。';
    $('growth-stage').textContent = '階段：等待認識';
    evolutionHint.hidden = true;
    return;
  }
  $('care-selector').innerHTML = state.collection.filter(cat => cat.collected).map(cat => `
    <button class="care-choice" data-care-cat="${cat.id}" aria-pressed="${cat.id === selected.id}">
      ${headAvatar(cat.id)}<span>${cat.name}</span></button>`).join('');
  $('cat-name').textContent = selected.name;
  $('cat-evo-title').textContent = `✦ ${selected.evo_title} ✦`;
  $('cat-evo-title').hidden = !selected.evolution_unlocked || selected.form !== 'evolved';
  $('care-avatar').innerHTML = headAvatar(selected.id);
  $('care-status').textContent = selected.status === 'traveling' ? '外出旅行中，回家後再餵食吧！' : '「喵～今天要陪我玩嗎？」';
  $('growth-stage').textContent = `階段：${selected.growth_stage.label}`;
  evolutionHint.textContent = selected.evolution_unlocked
    ? '已解鎖進化形態，可前往圖鑑切換外觀！'
    : '已達成貓階段，可前往圖鑑進行進化！';
  evolutionHint.hidden = selected.level < 3;
  const sceneSelect = $('care-scene-select');
  sceneSelect.dataset.sceneSelect = selected.id;
  sceneSelect.value = selected.scene;
  sceneSelect.disabled = selected.status === 'traveling';
}

function updateControls() {
  if (!currentState) return;
  const cat = currentState.collection.find(cat => cat.id === currentState.selected_care_cat);
  document.querySelectorAll('[data-feed]').forEach(button => {
    button.disabled = actionBusy || !cat || cat.status === 'traveling' || !currentState.inventory[button.dataset.feed];
  });
  document.querySelectorAll('[data-care-cat], [data-buy], [data-redeem], [data-cat-toggle]').forEach(button => {
    button.disabled = actionBusy || (button.hasAttribute('data-cat-toggle') && currentState.collection.find(cat => cat.id === button.dataset.catToggle)?.status === 'traveling');
  });
  $('checkin-today').disabled = actionBusy || currentState.checkin.checked_today;
  $('travel-button').disabled = actionBusy || Boolean(currentState.travel);
  updateMinigameControls();
}

function getMinigameCounts(state = currentState) {
  const mg = state?.minigame_daily || {};
  const limit = Number.isFinite(mg.limit) ? mg.limit : 3;
  const rpsRemaining = Number.isFinite(mg.rps_remaining)
    ? mg.rps_remaining
    : Math.max(0, limit - Number(mg.rps_count || 0));
  const boxRemaining = Number.isFinite(mg.box_remaining)
    ? mg.box_remaining
    : Math.max(0, limit - Number(mg.box_count || 0));
  return {limit, rpsRemaining, boxRemaining};
}

function resetBoxVisuals() {
  if (boxResetTimer) {
    clearTimeout(boxResetTimer);
    boxResetTimer = null;
  }
  document.querySelectorAll('#minigame-box-choices .box-choice-btn').forEach(btn => {
    btn.classList.remove('is-opening');
    const img = btn.querySelector('img');
    if (img && img.getAttribute('src') !== BOX_CLOSED_SRC) {
      img.src = BOX_CLOSED_SRC;
    }
  });
}

function updateMinigameControls() {
  if (!currentState) return;
  const {rpsRemaining, boxRemaining} = getMinigameCounts(currentState);
  document.querySelectorAll('#minigame-rps-choices [data-game-slot="rps"]').forEach(slot => {
    slot.classList.toggle('is-exhausted', rpsRemaining <= 0);
  });
  document.querySelectorAll('#minigame-rps-choices [data-minigame="rps"]').forEach(button => {
    button.disabled = actionBusy || minigameBusy || rpsRemaining <= 0;
  });
  document.querySelectorAll('#minigame-box-choices [data-game-slot="box"]').forEach(slot => {
    slot.classList.toggle('is-exhausted', boxRemaining <= 0);
  });
  document.querySelectorAll('#minigame-box-choices [data-minigame="treasure"]').forEach(button => {
    button.disabled = actionBusy || minigameBusy || boxRemaining <= 0;
  });
}

function renderMinigame(state) {
  const {limit, rpsRemaining, boxRemaining} = getMinigameCounts(state);
  const rpsBadge = $('rps-remaining');
  const boxBadge = $('box-remaining');
  if (rpsBadge) {
    rpsBadge.textContent = `今日剩餘次數：${rpsRemaining} / ${limit} 次`;
    rpsBadge.classList.toggle('is-empty', rpsRemaining <= 0);
  }
  if (boxBadge) {
    boxBadge.textContent = `今日剩餘次數：${boxRemaining} / ${limit} 次`;
    boxBadge.classList.toggle('is-empty', boxRemaining <= 0);
  }
  updateMinigameControls();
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
    const isToday = day === week.today;
    return `<div class="checkin-day ${isToday ? 'is-today' : ''}" data-date="${day}">
      <b>週${label}</b><span class="checkin-day-marker ${isToday ? 'is-today' : ''}" ${isToday ? '' : 'aria-hidden="true"'}>${isToday ? '今天' : ''}</span>
      <div class="stamp-slot ${checked ? 'is-stamped' : ''} ${day === stampDate ? 'stamp-in' : ''}" aria-label="${day} ${checked ? '已簽到' : '尚未簽到'}">${checked ? PAW_STAMP : ''}</div>
      <small class="checkin-date">${day.slice(5).replace('-', '/')}</small></div>`;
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
  $('collection-grid').innerHTML = cats.map(cat => `
    <article class="cat-card ${cat.collected ? '' : 'locked'}">
      <span class="rarity">${cat.collected ? cat.rarity : '尚未遇見'}</span>
      <div class="cat-avatar ${cat.form === 'evolved' ? 'evolved' : ''}">${cat.collected
        ? `<img src="${cat.current_image}" alt="${cat.name}" loading="lazy">`
        : `<img class="cat-silhouette" src="${cat.silhouette_image}" alt="未收集貓咪剪影" loading="lazy">`}</div>
      <h3>${cat.collected ? cat.name : '？？？'}</h3>
      ${cat.collected && cat.evolution_unlocked && cat.form === 'evolved' ? `<small class="evo-title">✦ ${cat.evo_title} ✦</small>` : ''}
      ${cat.collected ? `<span class="cat-level-badge">Lv.${cat.level}：${cat.growth_stage.label}</span>` : ''}
      <p>${cat.collected ? cat.breed + ' · ' + cat.description : '帶著行李出發，尋找新朋友吧！'}</p>
      ${cat.collected ? (cat.evolution_unlocked
        ? `<button class="cat-toggle-btn" type="button" data-form="${cat.id}" data-form-value="${cat.form === 'evolved' ? 'normal' : 'evolved'}">${cat.form === 'evolved' ? '切換普通形態' : '切換進化形態'}</button>`
        : `<small class="evolution-requirement">進化條件：Lv.3・小花 1 朵・貝殼 1 個（持有 ${currentState.inventory.flower || 0}／1 朵、${currentState.inventory.shell || 0}／1 個）</small>
        <button class="cat-toggle-btn" type="button" data-evolve="${cat.id}" ${cat.level < 3 || (currentState.inventory.flower || 0) < 1 || (currentState.inventory.shell || 0) < 1 ? 'disabled' : ''}>進化</button>`) : ''}
      ${cat.collected ? (cat.intimacy >= 10
        ? `<button class="cat-toggle-btn" type="button" data-story-cat="${cat.id}">小故事</button>`
        : `<small class="story-locked">親密度 10 解鎖小故事（目前 ${cat.intimacy}/10）</small>`) : ''}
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
  const usageLabels = {
    can: '照顧素材',
    fish: '照顧&旅行素材',
    flower: '進化素材',
    shell: '進化素材',
    yarn: '旅行素材',
  };
  $('inventory-grid').innerHTML = Object.entries(inventory).map(([item, count]) => `
    <article class="inventory-item">${itemIcon(item)}
    <span><b>${escapeHTML(currentState.items[item]?.name || '未知小物')}</b><small>${usageLabels[item] || '背包素材'}</small></span><strong>${count}</strong></article>`).join('');
}

function closeCatMovePopover() {
  const popover = $('cat-move-popover');
  if (!popover) return;
  popover.hidden = true;
  movePopoverCatId = null;
}

function showCatMovePopover(cat, actor) {
  const popover = $('cat-move-popover');
  const scene = $('room-scene');
  const scenes = ['living_room', 'bedroom', 'garden']
    .map(id => currentState.scenes?.[id])
    .filter(Boolean);
  popover.innerHTML = `
    <strong class="cat-move-title">移動【${escapeHTML(cat.name)}】到：</strong>
    <div class="cat-move-options">${scenes.map(target => {
      const current = target.id === cat.scene;
      return `<button type="button" class="cat-move-option" data-move-scene="${target.id}"
        aria-pressed="${current}" ${current ? 'disabled' : ''}>${escapeHTML(target.name)}${current ? '（目前所在）' : ''}</button>`;
    }).join('')}</div>`;
  movePopoverCatId = cat.id;
  popover.hidden = false;

  const sceneRect = scene.getBoundingClientRect();
  const actorRect = actor.getBoundingClientRect();
  const margin = 12;
  const leftLimit = Math.max(margin, sceneRect.width - popover.offsetWidth - margin);
  const left = Math.max(margin, Math.min(
    actorRect.left + actorRect.width / 2 - sceneRect.left - popover.offsetWidth / 2,
    leftLimit
  ));
  let top = actorRect.top - sceneRect.top - popover.offsetHeight - margin;
  if (top < margin) top = actorRect.bottom - sceneRect.top + margin;
  const topLimit = Math.max(margin, sceneRect.height - popover.offsetHeight - margin);
  top = Math.max(margin, Math.min(top, topLimit));
  popover.style.left = `${left}px`;
  popover.style.top = `${top}px`;
}

function setActivePanel(panelName) {
  closeCatMovePopover();
  hideCustomCursor();
  document.querySelectorAll('.game-panel').forEach(panel => {
    const active = panel.id === `panel-${panelName}`;
    panel.hidden = !active;
    panel.classList.toggle('is-open', active);
    panel.setAttribute('aria-hidden', String(!active));
  });
  document.querySelectorAll('.menu-button').forEach(button => {
    const active = Boolean(panelName) && button.dataset.panel === panelName;
    button.classList.toggle('is-active', active);
    button.setAttribute('aria-pressed', String(active));
  });
  const minigameBtn = $('minigame-btn');
  if (minigameBtn) {
    const active = panelName === 'minigame';
    minigameBtn.classList.toggle('is-active', active);
    minigameBtn.setAttribute('aria-pressed', String(active));
  }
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
    status.textContent = `旅行剩餘 ${state.remaining} 秒`;
    document.querySelectorAll('input[name="bait"]').forEach(input => input.disabled = true);
  } else {
    button.disabled = collectedCats.length === 0;
    button.textContent = '讓貓咪出發 →';
    status.textContent = '旅行時間為 10 秒';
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
    }, 1000);
  }
}

function createCatActor(catId) {
  const catState = currentState?.collection.find(cat => cat.id === catId);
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
  image.src = catState?.current_image || cat.file;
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
  const stateCat = currentState?.collection.find(item => item.id === actor.dataset.catId);
  const nextPose = pose === 'walk' ? 'walk' : 'idle';
  actor.dataset.pose = nextPose;
  actor.setAttribute('aria-label', `${cat.name}${nextPose === 'walk' ? '正在小屋裡走動' : '正在小屋裡張望'}`);
  const image = actor.querySelector('.cat-image');
  if (image && stateCat) {
    image.src = nextPose === 'walk'
      ? (stateCat.form === 'evolved' ? stateCat.evolution_walk_image : stateCat.walk_image)
      : stateCat.current_image;
  }
}

function sceneMovementBounds(scene, stage) {
  const isMobile = window.matchMedia('(max-width: 768px)').matches;
  const actorWidth = Math.min(isMobile ? 260 : 300,
    Math.max(180, stage.width * (isMobile ? .46 : .22)));
  const horizontalMargin = Math.min(stage.width / 2, actorWidth / 2 + 8) / stage.width * 100;
  const controlRects = isMobile
    ? []
    : Array.from(document.querySelectorAll('.audio-controls, .scene-toolbar, .interaction-toolbar'))
      .map(control => control.getBoundingClientRect())
      .filter(rect => rect.width > 0 && rect.height > 0);
  const minBottomPixels = isMobile
    ? Math.max(14, stage.bottom - document.querySelector('.interaction-toolbar').getBoundingClientRect().top + 14)
    : controlRects.length
      ? Math.max(14, stage.bottom - Math.min(...controlRects.map(rect => rect.top)) + 12)
      : 14;
  const minBottom = minBottomPixels / stage.height * 100;
  const baseBounds = scene === 'garden'
    ? {minX: 6, maxX: 50, maxBottom: 18}
    : {minX: 12, maxX: 88, maxBottom: 13};
  return {
    minX: Math.max(baseBounds.minX, horizontalMargin),
    maxX: Math.min(baseBounds.maxX, 100 - horizontalMargin),
    minBottom,
    maxBottom: Math.max(baseBounds.maxBottom, minBottom),
  };
}

function constrainCatMotion(motion, cat, stage) {
  const bounds = sceneMovementBounds(cat.scene, stage);
  motion.x = Math.min(bounds.maxX, Math.max(bounds.minX, motion.x));
  motion.bottom = Math.min(bounds.maxBottom, Math.max(bounds.minBottom, motion.bottom));
  if (motion.targetX !== null) {
    motion.targetX = Math.min(bounds.maxX, Math.max(bounds.minX, motion.targetX));
    motion.targetBottom = Math.min(bounds.maxBottom, Math.max(bounds.minBottom, motion.targetBottom));
  }
}

function createCatMotion(cat, now, occupied, stage) {
  const bounds = sceneMovementBounds(cat.scene, stage);
  let x = bounds.minX + Math.random() * (bounds.maxX - bounds.minX);
  let bottom = bounds.minBottom + Math.random() * (bounds.maxBottom - bounds.minBottom);
  for (let attempt = 0; attempt < 30 && occupied.some(point =>
    Math.abs(point.x - x) < 14 && Math.abs(point.bottom - bottom) < 5); attempt++) {
    x = bounds.minX + Math.random() * (bounds.maxX - bounds.minX);
    bottom = bounds.minBottom + Math.random() * (bounds.maxBottom - bounds.minBottom);
  }
  occupied.push({x, bottom});
  return {
    scene: cat.scene, x, bottom, targetX: null, targetBottom: null,
    speed: 65 + Math.random() * 55, pose: 'idle',
    nextActionAt: now + 250 + Math.random() * 650,
    nextSpriteAt: now, walkFrame: 0,
  };
}

function ensureCatMotion(cat, now, occupiedByScene, stage) {
  const occupied = occupiedByScene.get(cat.scene) || [];
  occupiedByScene.set(cat.scene, occupied);
  let motion = catMotionStates.get(cat.id);
  if (motion && motion.scene === cat.scene) {
    occupied.push({x: motion.x, bottom: motion.bottom});
    return motion;
  }
  if (!motion || motion.scene !== cat.scene) {
    motion = createCatMotion(cat, now, occupied, stage);
    catMotionStates.set(cat.id, motion);
  }
  return motion;
}

function beginCatWalk(cat, motion, now, stage) {
  const bounds = sceneMovementBounds(cat.scene, stage);
  const otherCats = Array.from(catMotionStates.entries())
    .filter(([id, other]) => id !== cat.id && other.scene === cat.scene);
  let target = null;
  let fallback = null;
  for (let attempt = 0; attempt < 16; attempt++) {
    const targetX = bounds.minX + Math.random() * (bounds.maxX - bounds.minX);
    const targetBottom = bounds.minBottom + Math.random() * (bounds.maxBottom - bounds.minBottom);
    const crowded = otherCats.some(([, other]) => {
      const otherX = other.targetX ?? other.x;
      const otherBottom = other.targetBottom ?? other.bottom;
      return Math.abs(otherX - targetX) < 12 && Math.abs(otherBottom - targetBottom) < 4;
    });
    if (crowded) continue;
    const distance = Math.hypot(
      (targetX - motion.x) * stage.width / 100,
      (targetBottom - motion.bottom) * stage.height / 100,
    );
    if (!fallback || distance > fallback.distance) {
      fallback = {x: targetX, bottom: targetBottom, distance};
    }
    if (distance >= 45) {
      target = fallback;
      break;
    }
  }
  target = target || fallback;
  if (!target) {
    motion.nextActionAt = now + 350;
    return;
  }
  motion.targetX = target.x;
  motion.targetBottom = target.bottom;
  motion.pose = 'walk';
  motion.walkFrame = 0;
  motion.nextSpriteAt = now + 380;
}

function syncCatActor(cat, motion, actor) {
  actor.style.left = `${motion.x}%`;
  actor.style.bottom = `${motion.bottom}%`;
  actor.style.zIndex = String(Math.round(100 - motion.bottom));
  actor.classList.toggle('facing-left', motion.targetX === null || motion.targetX <= motion.x);
  actor.classList.toggle('facing-right', motion.targetX !== null && motion.targetX > motion.x);
  if (actor.dataset.pose !== motion.pose) setCatPose(actor, motion.pose);
  const image = actor.querySelector('.cat-image');
  const nextImage = motion.pose === 'walk' && motion.walkFrame
    ? (cat.form === 'evolved' ? cat.evolution_walk_image : cat.walk_image)
    : cat.current_image;
  if (image.getAttribute('src') !== nextImage) image.src = nextImage;
}

function updateCatMotion(now, delta) {
  const stage = $('cat-stage').getBoundingClientRect();
  if (!stage.width || !stage.height) return;
  for (const cat of currentState.collection) {
    if (!cat.collected) continue;
    const motion = catMotionStates.get(cat.id);
    if (!motion) continue;
    constrainCatMotion(motion, cat, stage);
    if (motion.pose === 'idle' && now >= motion.nextActionAt) {
      beginCatWalk(cat, motion, now, stage);
    }
    if (motion.pose === 'walk' && motion.targetX !== null && stage.width && stage.height) {
      const dx = (motion.targetX - motion.x) * stage.width / 100;
      const dy = (motion.targetBottom - motion.bottom) * stage.height / 100;
      const distance = Math.hypot(dx, dy);
      const step = motion.speed * delta / 1000;
      if (distance <= step || distance === 0) {
        motion.x = motion.targetX;
        motion.bottom = motion.targetBottom;
        motion.targetX = null;
        motion.targetBottom = null;
        motion.pose = 'idle';
        motion.walkFrame = 0;
        motion.nextActionAt = now + 650 + Math.random() * 1500;
      } else {
        const ratio = step / distance;
        motion.x += dx * ratio / stage.width * 100;
        motion.bottom += dy * ratio / stage.height * 100;
      }
      if (motion.pose === 'walk' && now >= motion.nextSpriteAt) {
        motion.walkFrame = motion.walkFrame ? 0 : 1;
        motion.nextSpriteAt = now + 380;
      }
    }
    const actor = catActors.get(cat.id);
    if (actor?.isConnected) syncCatActor(cat, motion, actor);
  }
}

function movementFrameTick(now) {
  movementFrame = null;
  if (!movementVisible || document.hidden) return;
  const delta = lastMovementFrameTime ? Math.min(50, now - lastMovementFrameTime) : 16;
  lastMovementFrameTime = now;
  try {
    updateCatMotion(now, delta);
  } finally {
    if (movementVisible && !document.hidden && !movementFrame) {
      movementFrame = requestAnimationFrame(movementFrameTick);
    }
  }
}

function startMovementLoop() {
  if (movementFrame || !movementVisible || document.hidden) return;
  lastMovementFrameTime = 0;
  window.__movementLoopStartCount = (window.__movementLoopStartCount || 0) + 1;
  movementFrame = requestAnimationFrame(movementFrameTick);
}

function stopMovementLoop() {
  if (movementFrame) cancelAnimationFrame(movementFrame);
  movementFrame = null;
  lastMovementFrameTime = 0;
}

function renderCats(state) {
  const stage = $('cat-stage');
  const stageRect = stage.getBoundingClientRect();
  const visibleCats = state.collection
    .filter(cat => cat.collected && cat.scene === selectedScene)
    .filter(cat => !state.travel || state.travel.cat_id !== cat.id);
  const visibleIds = new Set(visibleCats.map(cat => cat.id));
  const occupiedByScene = new Map();
  state.collection.filter(cat => cat.collected).forEach(cat => {
    const motion = ensureCatMotion(cat, performance.now(), occupiedByScene, stageRect);
    constrainCatMotion(motion, cat, stageRect);
  });
  stage.dataset.count = String(visibleCats.length);

  for (const [catId, actor] of catActors) {
    if (!visibleIds.has(catId)) {
      catActors.delete(catId);
      actor.remove();
    }
  }

  visibleCats.forEach(cat => {
    let actor = catActors.get(cat.id);
    if (!actor) {
      actor = createCatActor(cat.id);
      stage.append(actor);
      catActors.set(cat.id, actor);
    }
    syncCatActor(cat, catMotionStates.get(cat.id), actor);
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
  preloadCatImages(state);
  startMovementLoop();
}

function preloadCatImages(state) {
  state.collection.filter(cat => cat.collected).forEach(cat => {
    [cat.image, cat.current_image, cat.walk_image, cat.evolution_walk_image, cat.evolution_image].filter(Boolean).forEach(src => {
      const image = new Image();
      image.src = src;
    });
  });
}

function reactToInteraction(catId, mode, result) {
  if (!result) return;
  const actor = catActors.get(catId);
  if (actor) {
    actor.classList.remove('mode-react','wand-react');
    void actor.offsetWidth;
    actor.classList.add(mode === 'pet' ? 'mode-react' : 'wand-react');
    const bubble = document.createElement('span');
    bubble.className = 'speech-bubble';
    bubble.textContent = mode === 'pet' ? '呼嚕呼嚕～好舒服！' : '好好玩！我還要追！';
    bubble.style.left = '50%';
    bubble.style.top = '-8%';
    actor.append(bubble);
    setTimeout(() => bubble.remove(), 2200);
    for (let i = 0; i < 4; i++) {
      const heart = document.createElement('span');
      heart.className = 'heart-pop';
      heart.textContent = mode === 'pet' ? '♥' : '✦';
      heart.style.left = `${42 + i * 6}%`;
      heart.style.top = '30%';
      actor.append(heart);
      setTimeout(() => heart.remove(), 900);
    }
  }
  if (soundEnabled) {
    stopPurrAndMeow();
    const level = currentState.collection.find(c => c.id === catId)?.level || 1;
    const meow = level >= 2 ? '/static/assets/audio/meow_adult.mp3' : '/static/assets/audio/meow_kitten.mp3';
    const src = mode === 'pet' && Math.random() < 0.5 ? '/static/assets/audio/purr.mp3' : meow;
    petPlayer = new Audio(src);
    const player = petPlayer;
    player.play().catch(() => {});
    if (src.endsWith('purr.mp3')) purrTimer = setTimeout(() => {
      if (petPlayer === player) {
        player.pause();
        petPlayer = null;
      }
      purrTimer = null;
    }, 2000);
  }
  const intimacyMessage = result.intimacy_message
    || (result.intimacy_gain > 0 ? `親密度 +${result.intimacy_gain}` : '親密度已滿 10/10');
  if (result.combo_triggered) showToast(`Combo 3/3！額外獲得 5 金幣與 5 成長值；${intimacyMessage}`);
  else showToast(`${mode === 'pet' ? '撫摸' : '逗貓棒'}成功：金幣 +${result.coins}、成長 +${result.growth}、${intimacyMessage}`);
}

async function interactWithCat(catId, mode) {
  const state = await api('/api/cats/interact', {cat_id: catId, mode});
  render(state);
  reactToInteraction(catId, mode, state.interaction_result);
}

function reactToFeed(catId) {
  const actor = catActors.get(catId);
  if (actor) {
    const motion = catMotionStates.get(catId);
    if (motion) {
      motion.pose = 'idle';
      motion.targetX = null;
      motion.targetBottom = null;
      motion.walkFrame = 0;
      motion.nextActionAt = performance.now() + 4800;
    }
    setCatPose(actor, 'idle');
    actor.classList.remove('just-fed');
    void actor.offsetWidth;
    actor.classList.add('just-fed');
    setTimeout(() => actor.classList.remove('just-fed'), 900);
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
    setActivePanel(button.dataset.panel);
  });
});

document.querySelectorAll('[data-close]').forEach(button => {
  button.addEventListener('click', () => setActivePanel(null));
});

document.addEventListener('keydown', event => {
  if (event.key === 'Escape') {
    if (!$('story-modal').hidden) $('story-modal').hidden = true;
    else setActivePanel(null);
  }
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
  const storyButton = event.target.closest('[data-story-cat]');
  if (storyButton) {
    event.stopPropagation();
    const cat = currentState?.collection.find(item => item.id === storyButton.dataset.storyCat);
    if (!cat || cat.intimacy < 10) return;
    $('story-cat-avatar').innerHTML = headAvatar(cat.id, cat.name);
    $('story-cat-name').textContent = cat.name;
    $('story-cat-evo-title').textContent = `✦ ${cat.evo_title} ✦`;
    $('story-cat-evo-title').hidden = cat.form !== 'evolved';
    $('story-title').textContent = cat.story_title;
    $('story-content').textContent = cat.story;
    $('story-modal').hidden = false;
    return;
  }

  const button = event.target.closest('[data-feed], [data-buy], [data-redeem], [data-cat-toggle], [data-care-cat], [data-evolve], [data-form], [data-task-claim], [data-initial-cat]');
  if (!button || button.disabled) return;
  runAction(async () => {
    if (button.hasAttribute('data-initial-cat')) {
      render(await api('/api/initial/select', {cat_id: button.dataset.initialCat}));
      showToast('已選擇你的第一位貓咪夥伴！');
    } else if (button.hasAttribute('data-evolve')) {
      const cat = currentState.collection.find(item => item.id === button.dataset.evolve);
      pendingEvolutionCat = button.dataset.evolve;
      $('evolution-description').textContent =
        `等級需求：Lv.3\n小花：${currentState.inventory.flower || 0}／1\n貝殼：${currentState.inventory.shell || 0}／1\n確定要讓${cat.name}進化嗎？`;
      $('evolution-modal').hidden = false;
    } else if (button.hasAttribute('data-form')) {
      render(await api('/api/cats/form', {cat_id: button.dataset.form, form: button.dataset.formValue}));
    } else if (button.hasAttribute('data-task-claim')) {
      const state = await api('/api/tasks/claim', {task_id: button.dataset.taskClaim});
      render(state);
      showToast(state.task_claim_message);
    } else if (button.hasAttribute('data-care-cat')) {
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

$('story-close-btn').addEventListener('click', () => { $('story-modal').hidden = true; });
$('story-modal').addEventListener('click', event => {
  if (event.target === event.currentTarget) $('story-modal').hidden = true;
});

$('travel-button').addEventListener('click', () => runAction(async () => {
  const bait = document.querySelector('input[name="bait"]:checked').value;
  render(await api('/api/travel', {bait, cat_id: $('travel-cat-select').value}));
  showToast('貓咪出發旅行囉！');
}));

$('evolution-cancel').addEventListener('click', () => {
  pendingEvolutionCat = null;
  $('evolution-modal').hidden = true;
});
$('evolution-confirm').addEventListener('click', () => runAction(async () => {
  if (!pendingEvolutionCat) return;
  const catId = pendingEvolutionCat;
  const state = await api('/api/cats/evolve', {cat_id: catId});
  pendingEvolutionCat = null;
  $('evolution-modal').hidden = true;
  render(state);
  showToast('進化完成！已消耗小花 1 朵與貝殼 1 個。');
}));

$('checkin-btn').addEventListener('click', () => {
  setActivePanel('checkin');
  refresh().catch(error => showToast(error.message));
});
$('minigame-btn')?.addEventListener('click', () => {
  setActivePanel('minigame');
  refresh().catch(error => showToast(error.message));
});
new Image().src = BOX_OPEN_SRC;

document.addEventListener('click', event => {
  const slot = event.target.closest('.minigame-choice-slot');
  if (!slot) return;
  const gameSlot = slot.dataset.gameSlot;
  const button = slot.querySelector('[data-minigame]');
  if (!button) return;

  const {rpsRemaining, boxRemaining} = getMinigameCounts(currentState);
  const remaining = gameSlot === 'rps' ? rpsRemaining : boxRemaining;
  const resultEl = gameSlot === 'rps' ? $('rps-result') : $('box-result');

  if (remaining <= 0) {
    const limitMsg = '今日次數已達上限，明天再來挑戰吧！';
    if (resultEl) resultEl.textContent = limitMsg;
    showToast(limitMsg);
    return;
  }
  if (button.disabled || actionBusy || minigameBusy) return;

  const gameType = button.dataset.minigame;
  const choice = gameType === 'rps' ? button.dataset.choice : Number(button.dataset.choice);
  const availableCats = currentState
    ? currentState.collection.filter(cat => cat.collected && cat.status !== 'traveling')
    : [];
  const careCat = availableCats.find(cat => cat.id === currentState?.selected_care_cat);
  const livingRoomCats = availableCats.filter(cat => cat.scene === 'living_room');
  const activeCat = careCat ||
    livingRoomCats[Math.floor(Math.random() * livingRoomCats.length)] ||
    availableCats[0];
  if (!activeCat) {
    const msg = '目前沒有可以一起玩的貓咪，等旅行中的夥伴回家吧！';
    if (resultEl) resultEl.textContent = msg;
    showToast(msg);
    return;
  }

  if (gameType === 'treasure') {
    resetBoxVisuals();
    button.classList.add('is-opening');
    const img = button.querySelector('img');
    if (img) img.src = BOX_OPEN_SRC;
  }

  minigameBusy = true;
  updateMinigameControls();
  (async () => {
    try {
      const state = await api('/api/cats/minigame', {cat_id: activeCat.id, game: gameType, choice});
      render(state);
      const message = state.minigame_result?.message || '小遊戲完成！';
      if (resultEl) resultEl.textContent = message;
      showToast(message);
      if (gameType === 'treasure') {
        boxResetTimer = setTimeout(() => {
          resetBoxVisuals();
        }, 1800);
      }
    } catch (error) {
      if (resultEl) resultEl.textContent = error.message;
      showToast(error.message);
      if (gameType === 'treasure') {
        resetBoxVisuals();
      }
    } finally {
      minigameBusy = false;
      updateMinigameControls();
    }
  })();
});
document.querySelectorAll('[data-scene]').forEach(button => button.addEventListener('click', () => {
  closeCatMovePopover();
  selectedScene = button.dataset.scene;
  setupScene(currentState);
  renderCats(currentState);
}));

document.querySelectorAll('[data-mode]').forEach(button => button.addEventListener('click', event => {
  if (suppressModeClick) {
    suppressModeClick = false;
    clearTimeout(suppressModeClickTimer);
    suppressModeClickTimer = null;
    event.preventDefault();
    return;
  }
  closeCatMovePopover();
  interactionMode = interactionMode === button.dataset.mode ? 'normal' : button.dataset.mode;
  updateModeCursor();
}));

function endTouchDrag(pointerId) {
  if (!touchDragState || (pointerId !== undefined && touchDragState.pointerId !== pointerId)) return;
  const wasDragging = touchDragState.dragging;
  touchDragState = null;
  touchDragIcon?.remove();
  touchDragIcon = null;
  if (wasDragging) {
    suppressModeClick = true;
    clearTimeout(suppressModeClickTimer);
    suppressModeClickTimer = setTimeout(() => {
      suppressModeClick = false;
      suppressModeClickTimer = null;
    }, 500);
  }
}

function updateTouchDragTarget(state, x, y) {
  const actor = document.elementFromPoint(x, y)?.closest('.cat-actor');
  const catId = actor?.dataset.catId;
  if (!catId || state.interactedCats.has(catId)) {
    state.contact = null;
    return;
  }
  if (!state.contact || state.contact.catId !== catId) {
    state.contact = {catId, lastX: x, minX: x, maxX: x, direction: 0, directionChanges: 0};
    return;
  }

  const contact = state.contact;
  const delta = x - contact.lastX;
  const direction = Math.abs(delta) >= 4 ? Math.sign(delta) : 0;
  if (direction) {
    if (contact.direction && direction !== contact.direction) contact.directionChanges += 1;
    contact.direction = direction;
  }
  contact.minX = Math.min(contact.minX, x);
  contact.maxX = Math.max(contact.maxX, x);
  contact.lastX = x;

  if (contact.directionChanges && contact.maxX - contact.minX >= 24) {
    state.interactedCats.add(catId);
    runAction(() => interactWithCat(catId, state.mode));
  }
}

const interactionToolbar = document.querySelector('.interaction-toolbar');
interactionToolbar.addEventListener('pointerdown', event => {
  const button = event.target.closest('button[data-mode]');
  if (!button || event.button !== 0 || !matchMedia('(max-width: 768px)').matches) return;
  touchDragState = {
    button, pointerId: event.pointerId, mode: button.dataset.mode,
    startX: event.clientX, startY: event.clientY, dragging: false,
    contact: null, interactedCats: new Set(),
  };
  button.setPointerCapture(event.pointerId);
});
document.addEventListener('pointermove', event => {
  const state = touchDragState;
  if (!state || event.pointerId !== state.pointerId) return;
  if (!state.dragging && Math.hypot(event.clientX - state.startX, event.clientY - state.startY) >= 8) {
    state.dragging = true;
    suppressModeClick = true;
    touchDragIcon = document.createElement('img');
    touchDragIcon.className = 'touch-drag-tool';
    touchDragIcon.src = `/static/assets/ui/cursors/${state.mode === 'pet' ? 'pet_hand_64.png' : 'cat_wand_64.png'}`;
    touchDragIcon.alt = '';
    touchDragIcon.setAttribute('aria-hidden', 'true');
    document.body.append(touchDragIcon);
  }
  if (!state.dragging) return;
  if (event.cancelable) event.preventDefault();
  touchDragIcon.style.transform = `translate3d(${event.clientX - 28}px, ${event.clientY - 28}px, 0)`;
  updateTouchDragTarget(state, event.clientX, event.clientY);
}, {passive: false});
document.addEventListener('pointerup', event => endTouchDrag(event.pointerId));
document.addEventListener('pointercancel', event => endTouchDrag(event.pointerId));
window.addEventListener('blur', () => endTouchDrag());

document.addEventListener('change', event => {
  const select = event.target.closest('[data-scene-select]');
  if (!select) return;
  closeCatMovePopover();
  runAction(async () => {
    render(await api('/api/cats/scene', {cat_id: select.dataset.sceneSelect, scene: select.value}));
  });
});

$('cat-stage').addEventListener('click', event => {
  const actor = event.target.closest('.cat-actor');
  if (!actor) return;
  event.stopPropagation();
  const targetCat = currentState.collection.find(cat => cat.id === actor.dataset.catId);
  if (interactionMode === 'normal') {
    if (targetCat) showCatMovePopover(targetCat, actor);
    return;
  }
  closeCatMovePopover();
  const mode = interactionMode === 'pet' ? 'pet' : 'wand';
  runAction(async () => {
    await interactWithCat(actor.dataset.catId, mode);
  });
});

$('cat-move-popover').addEventListener('click', event => {
  const button = event.target.closest('[data-move-scene]');
  if (!button || button.disabled || !movePopoverCatId) return;
  event.stopPropagation();
  const cat = currentState.collection.find(item => item.id === movePopoverCatId);
  if (!cat) {
    closeCatMovePopover();
    return;
  }
  const catName = cat.name;
  const sceneId = button.dataset.moveScene;
  const sceneName = currentState.scenes[sceneId]?.name || button.textContent.trim();
  closeCatMovePopover();
  runAction(async () => {
    const state = await api('/api/cats/scene', {cat_id: cat.id, scene: sceneId});
    render(state);
    showToast(`已將【${catName}】移動到${sceneName}！`);
  });
});

document.addEventListener('click', event => {
  if (event.target.closest('#cat-move-popover, .cat-actor')) return;
  closeCatMovePopover();
});
window.addEventListener('resize', closeCatMovePopover);
function constrainCatsToStage() {
  if (!currentState) return;
  const stage = $('cat-stage').getBoundingClientRect();
  if (!stage.width || !stage.height) return;
  for (const cat of currentState.collection) {
    const motion = catMotionStates.get(cat.id);
    if (!motion) continue;
    constrainCatMotion(motion, cat, stage);
  }
  renderCats(currentState);
}
const scheduleCatBounds = () => window.requestAnimationFrame(constrainCatsToStage);
window.addEventListener('resize', () => {
  setupAudioControls();
  scheduleCatBounds();
});
window.matchMedia('(max-width: 768px)').addEventListener('change', scheduleCatBounds);
new ResizeObserver(scheduleCatBounds).observe($('cat-stage'));

$('garden-walk-btn').addEventListener('click', () => runAction(async () => {
  const state = await api('/api/cats/garden-walk', {cat_id: $('garden-walk-btn').dataset.catId});
  render(state);
  showToast(state.garden_result ? `花園散步找到 ${state.garden_result.coins} 金幣！` : '散步完成');
}));

function startBgm() {
  if (!musicEnabled) return;
  if (!musicPlayer) {
    musicPlayer = new Audio('/static/assets/audio/bgm.mp3');
    musicPlayer.loop = true;
  }
  musicPlayer.play().catch(() => {});
}
function stopPurrAndMeow() {
  if (purrTimer) { clearTimeout(purrTimer); purrTimer = null; }
  if (petPlayer) { petPlayer.pause(); petPlayer.currentTime = 0; petPlayer = null; }
}
$('music-toggle').addEventListener('click', () => {
  musicEnabled = !musicEnabled;
  localStorage.setItem('cat-island-music', musicEnabled ? 'on' : 'off');
  if (musicEnabled) startBgm(); else if (musicPlayer) musicPlayer.pause();
  setupAudioControls();
});
$('sound-toggle').addEventListener('click', () => {
  soundEnabled = !soundEnabled;
  localStorage.setItem('cat-island-sound', soundEnabled ? 'on' : 'off');
  if (!soundEnabled) stopPurrAndMeow();
  setupAudioControls();
});
['pointerdown','keydown','touchstart'].forEach(type => window.addEventListener(type, startBgm, {once: true, passive: true}));

$('reset-game-btn').addEventListener('click', () => { $('reset-modal').hidden = false; });
$('reset-cancel').addEventListener('click', () => { $('reset-modal').hidden = true; });
$('reset-confirm').addEventListener('click', () => runAction(async () => {
  const state = await api('/api/game/reset', {confirm: 'RESET'});
  ['cat-island-music','cat-island-sound'].forEach(key => localStorage.removeItem(key));
  if (countdownTimer) clearInterval(countdownTimer);
  catMotionStates.clear();
  stopMovementLoop();
  selectedScene = 'living_room';
  resetBoxVisuals();
  if ($('rps-result')) $('rps-result').textContent = '';
  if ($('box-result')) $('box-result').textContent = '';
  $('reset-modal').hidden = true;
  render(state);
  showToast('遊戲已重製，可以重新選擇第一隻貓咪。');
}));

$('checkin-today').addEventListener('click', () => runAction(async () => {
  const data = await api('/api/checkin', {});
  stampDate = data.checkin.today;
  render(data);
  showToast(data.checkin_message);
}));

// 多分頁返回與台灣午夜換日時同步後端狀態。
window.addEventListener('focus', () => refresh().catch(error => showToast(error.message)));
document.addEventListener('visibilitychange', () => {
  if (!document.hidden) {
    movementVisible = true;
    startMovementLoop();
    refresh().catch(error => showToast(error.message));
  } else {
    movementVisible = false;
    stopMovementLoop();
  }
});
setInterval(() => {
  if (!document.hidden && !actionBusy) refresh().catch(error => showToast(error.message));
}, 30000);
setInterval(() => {
  if (document.hidden || !currentState || document.querySelector('.speech-bubble')) return;
  const visible = Array.from(catActors.values()).filter(actor => actor.isConnected);
  if (!visible.length || Math.random() > 0.45) return;
  const actor = visible[Math.floor(Math.random() * visible.length)];
  const phrases = ['喵～','今天陽光好舒服！','想吃小魚乾～','要陪我玩嗎？','呼嚕呼嚕……','這裡真適合睡午覺。'];
  const bubble = document.createElement('span');
  bubble.className = 'speech-bubble';
  bubble.textContent = phrases[Math.floor(Math.random() * phrases.length)];
  bubble.style.left = '50%';
  bubble.style.top = '-4%';
  actor.append(bubble);
  setTimeout(() => bubble.remove(), 2800);
}, 9000);
refresh().catch(error => showToast(error.message));
