from flask import Flask, jsonify, render_template, request
from pathlib import Path
from datetime import datetime, timezone
import json
import random

app = Flask(__name__)
SAVE_FILE = Path(__file__).with_name('save_data.json')
TRAVEL_SECONDS = 60  # 開發測試用：旅行 60 秒；正式版可改成 10 * 60

CAT_POOL = [
    {"id": "orange", "name": "橘橘", "breed": "橘貓", "rarity": "普通", "color": "#e8a15d", "description": "熱情又貪吃，最喜歡曬太陽。"},
    {"id": "tuxedo", "name": "小墨", "breed": "賓士貓", "rarity": "普通", "color": "#45434b", "description": "穿著小西裝，看起來很有精神。"},
    {"id": "gray", "name": "灰灰", "breed": "灰貓", "rarity": "普通", "color": "#9b9aa5", "description": "安靜慢熟，喜歡躲在紙箱裡。"},
    {"id": "calico", "name": "花花", "breed": "三花貓", "rarity": "稀有", "color": "#d58c68", "description": "身上有漂亮的三色花紋。"},
    {"id": "siamese", "name": "可可", "breed": "暹羅貓", "rarity": "稀有", "color": "#b9a18a", "description": "有一雙藍眼睛，聲音細細的。"},
    {"id": "star", "name": "星星", "breed": "星月貓", "rarity": "傳說", "color": "#9b8bd1", "description": "據說只有在星光閃爍時才會出現。"},
]

SHOP_ITEMS = [
    {"id": "fish", "name": "小魚乾", "price": 10, "description": "餵食貓咪可增加 10 點成長值。", "emoji": "🐟"},
    {"id": "yarn", "name": "毛線球", "price": 15, "description": "旅行時帶上它，可能吸引愛玩的貓咪。", "emoji": "🧶"},
    {"id": "flower", "name": "小花", "price": 12, "description": "旅行紀念素材。", "emoji": "🌼"},
    {"id": "can", "name": "貓罐頭", "price": 20, "description": "餵食可增加 25 點成長值。", "emoji": "🥫"},
]

FRIENDSHIP_REWARDS = {
    "yarn": {"id": "yarn", "name": "毛線球", "cost": 2, "amount": 1, "emoji": "🧶", "description": "消耗 2 點友情點數兌換 1 個毛線球"},
    "can": {"id": "can", "name": "貓罐頭", "cost": 3, "amount": 1, "emoji": "🥫", "description": "消耗 3 點友情點數兌換 1 個貓罐頭"},
}


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def default_save():
    return {
        "coins": 100,
        "growth": 0,
        "level": 1,
        "inventory": {"fish": 2, "yarn": 1, "flower": 0, "can": 1, "shell": 0},
        "collection": ["orange"],
        "active_cats": ["orange"],
        "friendship_points": 0,
        "travel": None,
        "postcards": [],
        "last_seen": now_iso(),
    }


def load_save():
    if not SAVE_FILE.exists():
        data = default_save()
        save_game(data)
        return data
    try:
        with SAVE_FILE.open('r', encoding='utf-8') as file:
            data = json.load(file)
        # 讓舊版存檔也能補上新欄位
        base = default_save()
        for key, value in base.items():
            data.setdefault(key, value)
        for key, value in base['inventory'].items():
            data['inventory'].setdefault(key, value)
        if 'orange' not in data['collection']:
            data['collection'].insert(0, 'orange')
        data.setdefault('active_cats', ['orange'])
        active_cats = data['active_cats'] if isinstance(data['active_cats'], list) else ['orange']
        collected_ids = set(data['collection'])
        valid_ids = {cat['id'] for cat in CAT_POOL}
        data['active_cats'] = []
        for cat_id in active_cats:
            if isinstance(cat_id, str) and cat_id in collected_ids and cat_id in valid_ids and cat_id not in data['active_cats']:
                data['active_cats'].append(cat_id)
            if len(data['active_cats']) == 3:
                break
        travel = data.get('travel')
        if travel:
            travel_cat = next(
                (cat for cat in CAT_POOL if cat['id'] == travel.get('cat_id') and cat['id'] in collected_ids),
                None,
            )
            if travel_cat is None:
                travel_cat = next(cat for cat in CAT_POOL if cat['id'] == (data['active_cats'][0] if data['active_cats'] else 'orange'))
                travel['cat_id'] = travel_cat['id']
            if not travel.get('cat_name'):
                travel['cat_name'] = travel_cat['name']
        return data
    except (json.JSONDecodeError, OSError):
        return default_save()


def save_game(data):
    data['last_seen'] = now_iso()
    with SAVE_FILE.open('w', encoding='utf-8') as file:
        json.dump(data, file, ensure_ascii=False, indent=2)


def finish_travel_if_ready(data):
    travel = data.get('travel')
    if not travel:
        return None
    started = datetime.fromisoformat(travel['started_at'])
    elapsed = (datetime.now(timezone.utc) - started).total_seconds()
    if elapsed < travel['duration']:
        return None

    # 基礎稀有度：普通 70%、稀有 25%、傳說 5%
    roll = random.random() * 100
    if roll < 70:
        rarity = '普通'
    elif roll < 95:
        rarity = '稀有'
    else:
        rarity = '傳說'

    candidates = [cat for cat in CAT_POOL if cat['rarity'] == rarity]
    # 如果帶毛線球，增加稀有貓咪的抽取機會
    if travel.get('bait') == 'yarn' and rarity == '普通' and random.random() < 0.18:
        candidates = [cat for cat in CAT_POOL if cat['rarity'] == '稀有']
    cat = random.choice(candidates)
    is_new = cat['id'] not in data['collection']
    if is_new:
        data['collection'].append(cat['id'])
        result_text = f"第一次遇見 {cat['name']}！已加入貓咪圖鑑。"
    else:
        data['friendship_points'] += 1
        result_text = f"又遇見 {cat['name']} 了！轉換成 1 點友情點數。"

    rewards = {"fish": 1, "flower": 1}
    for item, amount in rewards.items():
        data['inventory'][item] = data['inventory'].get(item, 0) + amount
    data['coins'] += 15
    postcard = {
        "cat_name": cat['name'],
        "place": travel.get('place', '貓島海邊'),
        "date": datetime.now().strftime('%Y/%m/%d %H:%M'),
        "message": result_text,
        "new_cat": is_new,
    }
    data['postcards'].insert(0, postcard)
    data['postcards'] = data['postcards'][:20]
    data['travel'] = None
    save_game(data)
    return {"cat": cat, "is_new": is_new, "message": result_text, "rewards": rewards, "postcard": postcard}


def growth_stage_info(level):
    if level >= 5:
        return {
            "key": "legend",
            "label": "傳說成貓",
            "badge": "👑 傳說成貓",
            "scale": 1.24,
            "accessory": "皇冠",
        }
    if level >= 2:
        return {
            "key": "adult",
            "label": "活力成貓",
            "badge": "🐾 活力成貓",
            "scale": 1.1,
            "accessory": "小領巾",
        }
    return {
        "key": "kitten",
        "label": "可愛幼貓",
        "badge": "🍼 可愛幼貓",
        "scale": 0.94,
        "accessory": "小星星",
    }


def public_state(data):
    completed = finish_travel_if_ready(data)
    travel = data.get('travel')
    remaining = 0
    if travel:
        started = datetime.fromisoformat(travel['started_at'])
        elapsed = (datetime.now(timezone.utc) - started).total_seconds()
        remaining = max(0, int(travel['duration'] - elapsed))
    cats = []
    for cat in CAT_POOL:
        item = dict(cat)
        item['collected'] = cat['id'] in data['collection']
        if not item['collected']:
            item['status'] = 'locked'
        elif travel and travel.get('cat_id') == cat['id']:
            item['status'] = 'traveling'
        elif cat['id'] in data['active_cats']:
            item['status'] = 'in_room'
        else:
            item['status'] = 'resting'
        cats.append(item)
    return {
        "coins": data['coins'], "growth": data['growth'], "level": data['level'],
        "inventory": data['inventory'], "collection": cats,
        "active_cats": data['active_cats'],
        "collection_count": len(data['collection']), "collection_total": len(CAT_POOL),
        "friendship_points": data['friendship_points'], "travel": travel,
        "remaining": remaining, "postcards": data['postcards'],
        "shop": SHOP_ITEMS, "travel_result": completed,
        "growth_stage": growth_stage_info(data['level']),
        "friendship_rewards": list(FRIENDSHIP_REWARDS.values()),
    }


@app.route('/')
def home():
    return render_template('index.html')


@app.get('/api/state')
def get_state():
    data = load_save()
    state = public_state(data)
    if state['travel_result']:
        save_game(data)
    return jsonify(state)


@app.post('/api/cats/toggle')
def toggle_cat():
    data = load_save()
    payload = request.get_json(silent=True)
    cat_id = payload.get('cat_id') if isinstance(payload, dict) else None
    if cat_id not in data['collection'] or not any(cat['id'] == cat_id for cat in CAT_POOL):
        return jsonify({"error": "尚未收集這隻貓咪，不能召喚到客廳喔！"}), 400
    travel = data.get('travel')
    if travel and travel.get('cat_id') == cat_id:
        return jsonify({"error": "這隻貓咪正在旅行中，等牠回家才能回客廳喔！"}), 400
    if cat_id in data['active_cats']:
        data['active_cats'].remove(cat_id)
    else:
        if len(data['active_cats']) >= 3:
            return jsonify({"error": "客廳最多同時讓 3 隻貓咪一起玩喔！"}), 400
        data['active_cats'].append(cat_id)
    save_game(data)
    return jsonify(public_state(data))


@app.post('/api/travel')
def start_travel():
    data = load_save()
    if data.get('travel'):
        return jsonify({"error": "貓咪還在旅行中，等牠回家再出發吧！"}), 400
    payload = request.get_json(silent=True)
    payload = payload if isinstance(payload, dict) else {}
    bait = payload.get('bait', 'fish')
    if bait not in ('fish', 'yarn'):
        bait = 'fish'
    if data['inventory'].get(bait, 0) < 1:
        return jsonify({"error": "背包裡沒有這個道具了！"}), 400
    cat_id = payload.get('cat_id') or (data['active_cats'][0] if data['active_cats'] else 'orange')
    if cat_id not in data['collection'] or not any(cat['id'] == cat_id for cat in CAT_POOL):
        return jsonify({"error": "尚未收集這隻貓咪，不能派牠去旅行喔！"}), 400
    cat_name = next(cat['name'] for cat in CAT_POOL if cat['id'] == cat_id)
    data['inventory'][bait] -= 1
    data['travel'] = {
        "started_at": now_iso(), "duration": TRAVEL_SECONDS,
        "bait": bait, "place": random.choice(['棉花糖海灘', '月光森林', '貝殼小鎮']),
        "cat_id": cat_id, "cat_name": cat_name,
    }
    save_game(data)
    return jsonify(public_state(data))


@app.post('/api/feed')
def feed_cat():
    data = load_save()
    item = (request.json or {}).get('item', 'fish')
    values = {'fish': 10, 'can': 25}
    if item not in values or data['inventory'].get(item, 0) < 1:
        return jsonify({"error": "沒有這個食物了！"}), 400
    data['inventory'][item] -= 1
    data['growth'] += values[item]
    if data['growth'] >= data['level'] * 50:
        data['growth'] -= data['level'] * 50
        data['level'] += 1
    save_game(data)
    return jsonify(public_state(data))


@app.post('/api/shop/buy')
def buy_item():
    data = load_save()
    item_id = (request.json or {}).get('item')
    item = next((x for x in SHOP_ITEMS if x['id'] == item_id), None)
    if not item:
        return jsonify({"error": "找不到這項商品。"}), 404
    if data['coins'] < item['price']:
        return jsonify({"error": "金幣不足，再讓貓咪旅行賺一些吧！"}), 400
    data['coins'] -= item['price']
    data['inventory'][item_id] = data['inventory'].get(item_id, 0) + 1
    save_game(data)
    return jsonify(public_state(data))


@app.post('/api/friendship/redeem')
def redeem_friendship():
    data = load_save()
    item_id = (request.json or {}).get('item')
    reward = FRIENDSHIP_REWARDS.get(item_id)
    if not reward:
        return jsonify({"error": "找不到這項兌換獎勵。"}), 404
    if data.get('friendship_points', 0) < reward['cost']:
        return jsonify({"error": f"友情點數不足，需要 {reward['cost']} 點喔！"}), 400
    data['friendship_points'] -= reward['cost']
    data['inventory'][item_id] = data['inventory'].get(item_id, 0) + reward['amount']
    save_game(data)
    state = public_state(data)
    state['redeem_message'] = f"兌換成功！獲得 {reward['name']} x{reward['amount']}。"
    return jsonify(state)


@app.post('/api/checkin')
def daily_checkin():
    data = load_save()
    today = datetime.now().strftime('%Y-%m-%d')
    if data.get('last_checkin') == today:
        return jsonify({"error": "今天已經簽到過囉，明天再來領獎勵吧！"}), 400
    data['last_checkin'] = today
    data['coins'] += 20
    data['inventory']['can'] = data['inventory'].get('can', 0) + 1
    save_game(data)
    state = public_state(data)
    state['checkin_message'] = "簽到成功！獲得 20 金幣與 1 個貓罐頭。"
    return jsonify(state)


if __name__ == '__main__':
    app.run(debug=True)