from flask import Flask, jsonify, render_template, request, g
from pathlib import Path
from datetime import datetime, timezone, timedelta, date
from functools import wraps
import json
import random

from game_catalog import ITEMS, SHOP_ITEMS, LOCATIONS, CAT_HEADS, location_for
from save_storage import save_lock, atomic_save

app = Flask(__name__)
SAVE_FILE = Path(__file__).with_name('save_data.json')
TRAVEL_SECONDS = 60
TAIWAN = timezone(timedelta(hours=8))
SCHEMA_VERSION = 2

CAT_POOL = [
    {"id": "orange", "name": "橘橘", "breed": "橘貓", "rarity": "普通", "color": "#e8a15d", "description": "熱情又貪吃，最喜歡曬太陽。"},
    {"id": "tuxedo", "name": "小墨", "breed": "賓士貓", "rarity": "普通", "color": "#45434b", "description": "穿著小西裝，看起來很有精神。"},
    {"id": "gray", "name": "灰灰", "breed": "灰貓", "rarity": "普通", "color": "#9b9aa5", "description": "安靜慢熟，喜歡躲在紙箱裡。"},
    {"id": "calico", "name": "花花", "breed": "三花貓", "rarity": "稀有", "color": "#d58c68", "description": "身上有漂亮的三色花紋。"},
    {"id": "siamese", "name": "可可", "breed": "暹羅貓", "rarity": "稀有", "color": "#b9a18a", "description": "有一雙藍眼睛，聲音細細的。"},
    {"id": "star", "name": "星星", "breed": "星月貓", "rarity": "傳說", "color": "#9b8bd1", "description": "據說只有在星光閃爍時才會出現。"},
]

FRIENDSHIP_REWARDS = {
    'yarn': {**ITEMS['yarn'], 'cost': 2, 'amount': 1, 'description': '消耗 2 點友情點數兌換 1 個毛線球'},
    'can': {**ITEMS['can'], 'cost': 3, 'amount': 1, 'description': '消耗 3 點友情點數兌換 1 個貓罐頭'},
}


def now_utc():
    return datetime.now(timezone.utc)


def now_iso():
    return now_utc().isoformat()


def today_tw():
    return now_utc().astimezone(TAIWAN).date()


def save_path():
    return Path(app.config.get('SAVE_FILE', SAVE_FILE))


def default_save():
    return {
        'coins': 100, 'growth': 0, 'level': 1,
        'inventory': {'fish': 2, 'yarn': 1, 'flower': 0, 'can': 1, 'shell': 0},
        'collection': ['orange'], 'active_cats': ['orange'], 'friendship_points': 0,
        'travel': None, 'postcards': [], 'last_seen': now_iso(),
    }


def sync_checkin_week(data):
    today = today_tw()
    monday = (today - timedelta(days=today.weekday())).isoformat()
    week = data.get('checkin_week')
    if not isinstance(week, dict) or week.get('week_start') != monday:
        dates = []
        # 僅遷移舊版確實記錄的最後簽到日。
        legacy = data.get('last_checkin')
        if isinstance(legacy, str) and monday <= legacy <= today.isoformat():
            try:
                date.fromisoformat(legacy)
                dates.append(legacy)
            except ValueError:
                pass
        week = {'week_start': monday, 'dates': dates,
                'weekly_reward_claimed': False, 'weekly_reward': None}
        data['checkin_week'] = week
    return week


def migrate_save(data):
    base = default_save()
    for key, value in base.items():
        data.setdefault(key, value)
    for key, value in base['inventory'].items():
        data['inventory'].setdefault(key, value)
    if 'orange' not in data['collection']:
        data['collection'].insert(0, 'orange')
    valid = {cat['id'] for cat in CAT_POOL}
    active = data['active_cats'] if isinstance(data['active_cats'], list) else ['orange']
    data['active_cats'] = list(dict.fromkeys(x for x in active if isinstance(x, str)
                                           and x in valid and x in data['collection']))[:3]
    if data.get('schema_version', 0) < SCHEMA_VERSION:
        profiles = data.setdefault('cat_profiles', {})
        profiles.setdefault('orange', {'growth': data['growth'], 'level': data['level']})
        data['schema_version'] = SCHEMA_VERSION
    profiles = data.setdefault('cat_profiles', {})
    for cat_id in data['collection']:
        if cat_id in valid:
            profiles.setdefault(cat_id, {'growth': 0, 'level': 1})
    if data.get('selected_care_cat') not in profiles or data.get('selected_care_cat') not in data['collection']:
        data['selected_care_cat'] = 'orange'
    sync_checkin_week(data)
    travel = data.get('travel')
    if travel:
        if travel.get('cat_id') not in valid or travel.get('cat_id') not in data['collection']:
            travel['cat_id'] = data['active_cats'][0] if data['active_cats'] else 'orange'
        travel.setdefault('cat_name', next(cat['name'] for cat in CAT_POOL if cat['id'] == travel['cat_id']))
    if 'last_travel_result' not in data:
        data['last_travel_result'] = None
        if data['postcards']:
            card = data['postcards'][0]
            encounter = next((cat for cat in CAT_POOL if cat['name'] == card.get('cat_name')), None)
            data['last_travel_result'] = {
                'legacy': True, 'travel_cat_id': None, 'travel_cat_name': None,
                'place': card.get('place'), 'place_id': card.get('place_id'),
                'returned_at': card.get('date'), 'encounter_cat_id': encounter['id'] if encounter else None,
                'encounter_cat_name': card.get('cat_name'), 'is_new': card.get('new_cat'),
                'coins': None, 'rewards': None, 'friendship_points': None, 'message': card.get('message', ''),
            }
    return data


def load_save():
    path = save_path()
    if not path.exists():
        return migrate_save(default_save())
    # 損壞存檔停止讀寫，絕不以預設資料覆蓋進度。
    with path.open('r', encoding='utf-8-sig') as file:
        data = json.load(file)
    if not isinstance(data, dict):
        raise ValueError('存檔不是物件')
    return migrate_save(data)


def save_game(data):
    # 舊欄位僅作初始貓咪的相容鏡像。
    data['growth'] = data['cat_profiles']['orange']['growth']
    data['level'] = data['cat_profiles']['orange']['level']
    data['last_seen'] = now_iso()
    atomic_save(save_path(), data)


def finish_travel_if_ready(data):
    travel = data.get('travel')
    if not travel:
        return None
    started = datetime.fromisoformat(travel['started_at'])
    if started.tzinfo is None:
        started = started.replace(tzinfo=timezone.utc)
    if (now_utc() - started).total_seconds() < travel['duration']:
        return None
    roll = random.random() * 100
    rarity = '普通' if roll < 70 else ('稀有' if roll < 95 else '傳說')
    candidates = [cat for cat in CAT_POOL if cat['rarity'] == rarity]
    if travel.get('bait') == 'yarn' and rarity == '普通' and random.random() < 0.18:
        candidates = [cat for cat in CAT_POOL if cat['rarity'] == '稀有']
    cat = random.choice(candidates)
    is_new = cat['id'] not in data['collection']
    if is_new:
        data['collection'].append(cat['id'])
        data['cat_profiles'].setdefault(cat['id'], {'growth': 0, 'level': 1})
        message = f"第一次遇見 {cat['name']}！已加入貓咪圖鑑。"
    else:
        data['friendship_points'] += 1
        message = f"又遇見 {cat['name']} 了！轉換成 1 點友情點數。"
    rewards = {'fish': 1, 'flower': 1}
    for item, amount in rewards.items():
        data['inventory'][item] = data['inventory'].get(item, 0) + amount
    coins = random.choice([5, 10, 15, 20])
    data['coins'] += coins
    returned = now_utc().astimezone(TAIWAN)
    postcard = {
        'cat_name': cat['name'], 'cat_id': cat['id'],
        'place': travel.get('place', '貓島海邊'), 'place_id': travel.get('place_id'),
        'date': returned.strftime('%Y/%m/%d %H:%M'), 'message': message, 'new_cat': is_new,
    }
    data['postcards'].insert(0, postcard)
    result = {
        'legacy': False, 'travel_cat_id': travel['cat_id'], 'travel_cat_name': travel['cat_name'],
        'place': postcard['place'], 'place_id': postcard['place_id'], 'returned_at': returned.isoformat(),
        'encounter_cat_id': cat['id'], 'encounter_cat_name': cat['name'], 'is_new': is_new,
        'coins': coins, 'rewards': rewards, 'friendship_points': 0 if is_new else 1, 'message': message,
    }
    data['last_travel_result'] = result
    data['travel'] = None
    return result


def growth_stage_info(level):
    if level >= 5:
        return {'key': 'legend', 'label': '傳說成貓', 'scale': 1.24}
    if level >= 2:
        return {'key': 'adult', 'label': '活力成貓', 'scale': 1.1}
    return {'key': 'kitten', 'label': '可愛幼貓', 'scale': 0.94}


def checkin_state(data):
    week = sync_checkin_week(data)
    start = date.fromisoformat(week['week_start'])
    return {**week, 'today': today_tw().isoformat(), 'week_end': (start + timedelta(days=6)).isoformat(),
            'checked_today': data.get('last_checkin') == today_tw().isoformat() or today_tw().isoformat() in week['dates'],
            'progress': len(week['dates']), 'daily_reward': {'coins': 20, 'items': {'can': 1}}}


def public_state(data):
    travel = data.get('travel')
    remaining = 0
    if travel:
        started = datetime.fromisoformat(travel['started_at'])
        if started.tzinfo is None:
            started = started.replace(tzinfo=timezone.utc)
        remaining = max(0, int(travel['duration'] - (now_utc() - started).total_seconds()))
    cats = []
    for cat in CAT_POOL:
        item = dict(cat)
        item['image'] = f"/static/assets/cats/{cat['id']}.png"
        item['head_viewbox'] = CAT_HEADS[cat['id']]
        item['collected'] = cat['id'] in data['collection']
        profile = data['cat_profiles'].get(cat['id'], {'growth': 0, 'level': 1})
        item.update(profile)
        item['growth_stage'] = growth_stage_info(profile['level'])
        item['status'] = ('locked' if not item['collected'] else
                          'traveling' if travel and travel.get('cat_id') == cat['id'] else
                          'in_room' if cat['id'] in data['active_cats'] else 'resting')
        cats.append(item)
    selected = data['cat_profiles'][data['selected_care_cat']]
    cards = [{**card, 'location': location_for(card.get('place'), card.get('place_id'))} for card in data['postcards']]
    last_result = data['last_travel_result']
    if last_result:
        last_result = {**last_result, 'location': location_for(last_result.get('place'), last_result.get('place_id'))}
    return {
        'coins': data['coins'], **selected, 'growth_stage': growth_stage_info(selected['level']),
        'selected_care_cat': data['selected_care_cat'], 'cat_profiles': data['cat_profiles'],
        'inventory': data['inventory'], 'collection': cats, 'active_cats': data['active_cats'],
        'collection_count': len(data['collection']), 'collection_total': len(CAT_POOL),
        'friendship_points': data['friendship_points'], 'travel': travel, 'remaining': remaining,
        'postcards': cards, 'last_travel_result': last_result, 'travel_result': g.get('completed_travel'),
        'shop': SHOP_ITEMS, 'items': ITEMS, 'locations': LOCATIONS, 'checkin': checkin_state(data),
        'friendship_rewards': list(FRIENDSHIP_REWARDS.values()),
    }


def game_transaction(handler):
    @wraps(handler)
    def wrapped(*args, **kwargs):
        try:
            with save_lock(save_path()):
                data = load_save()
                g.completed_travel = finish_travel_if_ready(data)
                response = handler(data, *args, **kwargs)
                save_game(data)
                return response
        except (OSError, ValueError, KeyError, TypeError):
            app.logger.exception('無法讀寫遊戲存檔')
            return jsonify({'error': '存檔暫時無法讀寫，請保留存檔並稍後重試。'}), 503
    return wrapped


def payload():
    value = request.get_json(silent=True)
    return value if isinstance(value, dict) else {}


def valid_cat(data, cat_id):
    return isinstance(cat_id, str) and cat_id in data['collection'] and cat_id in CAT_HEADS


@app.get('/')
def home():
    return render_template('index.html')


@app.get('/api/state')
@game_transaction
def get_state(data):
    return jsonify(public_state(data))


@app.post('/api/cats/select')
@game_transaction
def select_cat(data):
    cat_id = payload().get('cat_id')
    if not valid_cat(data, cat_id):
        return jsonify({'error': '只能選擇已收集的貓咪喔！'}), 400
    data['selected_care_cat'] = cat_id
    return jsonify(public_state(data))


@app.post('/api/cats/toggle')
@game_transaction
def toggle_cat(data):
    cat_id = payload().get('cat_id')
    if not valid_cat(data, cat_id):
        return jsonify({'error': '尚未收集這隻貓咪，不能召喚到客廳喔！'}), 400
    if data.get('travel') and data['travel'].get('cat_id') == cat_id:
        return jsonify({'error': '這隻貓咪正在旅行中，等牠回家才能回客廳喔！'}), 400
    if cat_id in data['active_cats']:
        data['active_cats'].remove(cat_id)
    else:
        if len(data['active_cats']) >= 3:
            return jsonify({'error': '客廳最多同時讓 3 隻貓咪一起玩喔！'}), 400
        data['active_cats'].append(cat_id)
    return jsonify(public_state(data))


@app.post('/api/travel')
@game_transaction
def start_travel(data):
    if data.get('travel'):
        return jsonify({'error': '貓咪還在旅行中，等牠回家再出發吧！'}), 400
    body = payload()
    bait = body.get('bait', 'fish')
    if bait not in ('fish', 'yarn'):
        return jsonify({'error': '請選擇小魚乾或毛線球作為行李。'}), 400
    if data['inventory'].get(bait, 0) < 1:
        return jsonify({'error': '背包裡沒有這個道具了！'}), 400
    cat_id = body.get('cat_id') or (data['active_cats'][0] if data['active_cats'] else 'orange')
    if not valid_cat(data, cat_id):
        return jsonify({'error': '尚未收集這隻貓咪，不能派牠去旅行喔！'}), 400
    location = random.choice(list(LOCATIONS.values()))
    data['inventory'][bait] -= 1
    data['travel'] = {
        'started_at': now_iso(), 'duration': TRAVEL_SECONDS, 'bait': bait,
        'place': location['name'], 'place_id': location['id'], 'cat_id': cat_id,
        'cat_name': next(cat['name'] for cat in CAT_POOL if cat['id'] == cat_id),
    }
    return jsonify(public_state(data))


@app.post('/api/feed')
@game_transaction
def feed_cat(data):
    body = payload()
    cat_id, item = body.get('cat_id'), body.get('item', 'fish')
    if not valid_cat(data, cat_id):
        return jsonify({'error': '請選擇一隻已收集的貓咪。'}), 400
    if data.get('travel') and data['travel']['cat_id'] == cat_id:
        return jsonify({'error': '這隻貓咪正在旅行中，回家後再餵食吧！'}), 400
    values = {'fish': 10, 'can': 25}
    if not isinstance(item, str) or item not in values or data['inventory'].get(item, 0) < 1:
        return jsonify({'error': '沒有這個食物了！'}), 400
    data['inventory'][item] -= 1
    profile = data['cat_profiles'][cat_id]
    profile['growth'] += values[item]
    if profile['growth'] >= profile['level'] * 50:
        profile['growth'] -= profile['level'] * 50
        profile['level'] += 1
    state = public_state(data)
    state['fed_cat_id'] = cat_id
    return jsonify(state)


@app.post('/api/shop/buy')
@game_transaction
def buy_item(data):
    item_id = payload().get('item')
    item = next((item for item in SHOP_ITEMS if item['id'] == item_id), None)
    if not item:
        return jsonify({'error': '找不到這項商品。'}), 404
    if data['coins'] < item['price']:
        return jsonify({'error': '金幣不足，再讓貓咪旅行賺一些吧！'}), 400
    data['coins'] -= item['price']
    data['inventory'][item_id] = data['inventory'].get(item_id, 0) + 1
    return jsonify(public_state(data))


@app.post('/api/friendship/redeem')
@game_transaction
def redeem_friendship(data):
    item_id = payload().get('item')
    reward = FRIENDSHIP_REWARDS.get(item_id) if isinstance(item_id, str) else None
    if not reward:
        return jsonify({'error': '找不到這項兌換獎勵。'}), 404
    if data['friendship_points'] < reward['cost']:
        return jsonify({'error': f"友情點數不足，需要 {reward['cost']} 點喔！"}), 400
    data['friendship_points'] -= reward['cost']
    data['inventory'][item_id] = data['inventory'].get(item_id, 0) + reward['amount']
    state = public_state(data)
    state['redeem_message'] = f"兌換成功！獲得 {reward['name']} x{reward['amount']}。"
    return jsonify(state)


@app.post('/api/checkin')
@game_transaction
def daily_checkin(data):
    week = sync_checkin_week(data)
    today = today_tw().isoformat()
    if data.get('last_checkin') == today or today in week['dates']:
        return jsonify({'error': '今天已經簽到過囉，明天再來領獎勵吧！'}), 400
    body = payload()
    if any(key in body for key in ('date', 'day', 'today')):
        return jsonify({'error': '只能簽到今天，不能提前簽到或補簽。'}), 400
    data['last_checkin'] = today
    week['dates'].append(today)
    data['coins'] += 20
    data['inventory']['can'] = data['inventory'].get('can', 0) + 1
    message = '簽到成功！獲得 20 金幣與 1 個貓罐頭。'
    start = date.fromisoformat(week['week_start'])
    required = {(start + timedelta(days=i)).isoformat() for i in range(7)}
    if required.issubset(week['dates']) and not week['weekly_reward_claimed']:
        reward = random.choice(SHOP_ITEMS)
        data['inventory'][reward['id']] = data['inventory'].get(reward['id'], 0) + 1
        week['weekly_reward_claimed'] = True
        week['weekly_reward'] = {'item_id': reward['id'], 'amount': 1}
        message += f" 本週全勤！另外獲得 {reward['name']} x1。"
    state = public_state(data)
    state['checkin_message'] = message
    return jsonify(state)


if __name__ == '__main__':
    app.run(debug=True)
