from flask import Flask, jsonify, render_template, request, g, has_request_context
from pathlib import Path
from datetime import datetime, timezone, timedelta, date
from functools import wraps
import json
import os
import random
import re

from game_catalog import (ITEMS, SHOP_ITEMS, LOCATIONS, CAT_HEADS, EVOLUTION_COSTS,
                          TRAVEL_ITEM_DROPS, location_for)
from save_storage import save_lock, atomic_save

app = Flask(__name__)
SAVE_FILE = Path(__file__).with_name('save_data.json')
TRAVEL_SECONDS = 15
TAIWAN = timezone(timedelta(hours=8))
SCHEMA_VERSION = 4

SCENES = {
    'living_room': {'id': 'living_room', 'name': '客廳', 'image': '/static/assets/room_bg.jpg'},
    'bedroom': {'id': 'bedroom', 'name': '房間', 'image': '/static/assets/scenes/room_bedroom.jpg'},
    'garden': {'id': 'garden', 'name': '花園', 'image': '/static/assets/scenes/room_garden.jpg'},
}

EVOLUTIONS = {
    'orange': '暖陽花冠領主',
    'tuxedo': '星夜紳士伯爵',
    'gray': '雲朵夢境精靈',
    'calico': '櫻粉花神使者',
    'siamese': '森林茶會占星師',
    'star': '銀河星願守護神',
}

CAT_ASSET_MAP = {
    'calico': {'normal': 'calico.png', 'walk': 'flower_walk.png', 'evo': 'flower_evo.png', 'evo_walk': 'flower_evo_walk.png'},
}
EVOLUTION_ASSET_NAMES = {
    'orange': 'orange', 'tuxedo': 'tuxedo', 'gray': 'gray',
    'calico': 'flower', 'siamese': 'siamese', 'star': 'star',
}
BALANCE = {
    'pet': {'daily': 10, 'cooldown': 3, 'coins': (1, 3), 'growth': (2, 5), 'intimacy': (1, 2), 'combo': 20},
    'wand': {'daily': 5, 'cooldown': 5, 'coins': (2, 5), 'growth': (4, 8), 'intimacy': (1, 2), 'combo': 20},
    'garden': {'daily': 5, 'cooldown': 10, 'coins': (1, 2, 3, 5)},
    'minigame': {
        'daily': 3,
        'win': {'growth': 0, 'coins': 10, 'intimacy': 2},
        'draw': {'growth': 0, 'coins': 0, 'intimacy': 1},
        'lose': {'growth': 0, 'coins': 0, 'intimacy': 0},
    },
}


CAT_POOL = [
    {"id": "orange", "name": "橘橘", "breed": "橘貓", "rarity": "普通", "color": "#e8a15d", "description": "熱情又貪吃，最喜歡曬太陽。", "evo_title": "暖陽花冠領主", "story_title": "小魚乾雷達滿格的美食評論家", "story": "橘橘是島上大名鼎鼎的「美食評論家」，每天醒來最大的煩惱就是「今天下午茶要吃哪一家的魚乾」。別看牠平時一副懶洋洋、只會翻肚皮曬太陽的模樣，只要方圓十公尺內有小魚乾的包裝袋被打開，牠的雷達耳朵就會立刻轉向音源，用百米衝刺的速度準時出現在點心盤前面報到！"},
    {"id": "tuxedo", "name": "小墨", "breed": "賓士貓", "rarity": "普通", "color": "#45434b", "description": "穿著小西裝，看起來很有精神。", "evo_title": "星夜紳士伯爵", "story_title": "其實超不會抓老鼠的優雅紳士", "story": "穿著筆挺白襪子的小墨，平時總是一副高冷總裁的模樣，讓其他貓咪以為牠是什麼深藏不露的武林高手。事實上，牠是個連會動的毛線球都會嚇到原地起跳三公分的小膽鬼！之所以經常在角落擺出酷酷的沉思姿勢，純粹是因為不小心踩到水窪後，正一臉嚴肅地在等腳掌晾乾。"},
    {"id": "gray", "name": "灰灰", "breed": "灰貓", "rarity": "普通", "color": "#9b9aa5", "description": "安靜慢熟，喜歡躲在紙箱裡。", "evo_title": "雲朵夢境精靈", "story_title": "為了研究白雲而發呆的大路癡", "story": "圓滾滾的灰灰是個超級大路癡，平常最喜歡做的事就是把下巴靠在地板上，盯著天上一朵長得很像小魚乾的白雲發呆一整天。有時候牠好不容易下定決心起身散步，卻常常走到一半忘記自己原本要去哪裡，最後乾脆決定：「算了，原地睡個午覺再說吧！」"},
    {"id": "calico", "name": "花花", "breed": "三花貓", "rarity": "稀有", "color": "#d58c68", "description": "身上有漂亮的三色花紋。", "evo_title": "櫻粉花神使者", "story_title": "把落葉當成寶藏的對稱強迫症", "story": "花花每天都在進行一項自認為很偉大的秘密任務——蒐集長得最對稱的落葉與小石子，並整齊排成一排慢慢欣賞。可惜每次剛排好，只要一陣微風吹來就會全被吹散，氣得牠對著空氣揮舞小肉球；不過只要這時有人拿出羽毛逗貓棒在牠眼前晃兩下，牠就會立刻忘記煩惱、開心地轉圈圈！"},
    {"id": "siamese", "name": "可可", "breed": "暹羅貓", "rarity": "稀有", "color": "#b9a18a", "description": "有一雙藍眼睛，聲音細細的。", "evo_title": "森林茶會占星師", "story_title": "偷練「霸氣獅吼」卻破音的傲嬌貓", "story": "可可一直以為自己長了一張酷酷的臉，就應該發出威風凜凜的低沉獅吼聲。為此牠每天躲在家具後面偷偷練習發聲，結果每次開口都變成軟綿綿的「咪嗚～」，氣得牠把臉埋進前爪裡害羞好久。其實牠心裡超喜歡被人摸摸頭，只是每次被誇可愛時都會故意把頭撇向一邊裝不在意。"},
    {"id": "star", "name": "星星", "breed": "星月貓", "rarity": "傳說", "color": "#9b8bd1", "description": "據說只有在星光閃爍時才會出現。", "evo_title": "銀河星願守護神", "story_title": "半夜數星星卻數到睡著的迷糊星使", "story": "額頭上帶著金色彎月印記的星星，自稱是負責巡邏夜空的小小見習生。但牠有個致命弱點——只要數超過十顆星星就會眼皮打架！據說牠曾經在雲端數到第八顆星時不小心打了個大哈欠，直接像顆軟綿綿的棉花糖一樣「噗通」掉下來，從此養成了隨時隨地都能秒睡的神奇技能。"},
]

CAT_TRAVEL_WEIGHTS = {
    'orange': {'weight': 50, 'yarn_weight': 10},
    'tuxedo': {'weight': 50, 'yarn_weight': 10},
    'gray': {'weight': 50, 'yarn_weight': 10},
    'calico': {'weight': 54, 'yarn_weight': 24},
    'siamese': {'weight': 36, 'yarn_weight': 18},
    'star': {'weight': 60, 'yarn_weight': 28},
}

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
    path = Path(app.config.get('SAVE_FILE', SAVE_FILE))
    player_id = request.headers.get('X-Player-Id') if has_request_context() else None
    if player_id and re.fullmatch(r'[A-Za-z0-9_-]{1,64}', player_id):
        return path.parent / 'saves' / f'{player_id}.json'
    return path


def default_save():
    return {
        'coins': 100, 'growth': 0, 'level': 1,
        'inventory': {'fish': 2, 'yarn': 1, 'flower': 0, 'can': 1, 'shell': 0},
        'collection': ['orange'], 'active_cats': ['orange'], 'friendship_points': 0,
        'travel': None, 'postcards': [], 'last_seen': now_iso(),
        'initial_choice_confirmed': True,
        'minigame_daily': {'date': today_tw().strftime('%Y-%m-%d'), 'rps_count': 0, 'box_count': 0},
    }


def sync_minigame_daily(data):
    today = today_tw().strftime('%Y-%m-%d')
    daily = data.get('minigame_daily')
    if not isinstance(daily, dict) or daily.get('date') != today:
        daily = {'date': today, 'rps_count': 0, 'box_count': 0}
        data['minigame_daily'] = daily
    else:
        daily['rps_count'] = max(0, int(daily.get('rps_count', 0)))
        daily['box_count'] = max(0, int(daily.get('box_count', 0)))
    return daily


def fresh_save():
    data = default_save()
    data.update({
        'collection': [], 'active_cats': [], 'selected_care_cat': None,
        'cat_profiles': {}, 'initial_choice_confirmed': False,
    })
    return data


def sync_checkin_week(data):
    today = today_tw()
    monday = (today - timedelta(days=today.weekday())).isoformat()
    week = data.get('checkin_week')
    if not isinstance(week, dict) or week.get('week_start') != monday:
        dates = []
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
    if data.get('schema_version', 0) < 3 and data.get('initial_choice_confirmed') is not False and 'orange' not in data['collection']:
        data['collection'].insert(0, 'orange')
    valid = {cat['id'] for cat in CAT_POOL}
    active = data['active_cats'] if isinstance(data['active_cats'], list) else ['orange']
    data['active_cats'] = list(dict.fromkeys(x for x in active if isinstance(x, str)
                                           and x in valid and x in data['collection']))[:3]
    if data.get('schema_version', 0) < 3:
        profiles = data.setdefault('cat_profiles', {})
        profiles.setdefault('orange', {'growth': data['growth'], 'level': data['level']})
    profiles = data.setdefault('cat_profiles', {})
    for profile in profiles.values():
        if isinstance(profile, dict):
            profile['intimacy'] = max(0, min(10, int(profile.get('intimacy', 0))))
    for cat_id in data['collection']:
        if cat_id in valid:
            profile = profiles.setdefault(cat_id, {'growth': 0, 'level': 1})
            profile.setdefault('growth', 0)
            profile.setdefault('level', 1)
            profile['level'] = max(1, min(10, int(profile['level'])))
            profile['growth'] = max(0, int(profile['growth']))
            profile['intimacy'] = max(0, min(10, int(profile.get('intimacy', 0))))
            profile['evolution_unlocked'] = profile.get('evolution_unlocked') is True
            profile.setdefault('form', 'normal')
            if not profile['evolution_unlocked']:
                profile['form'] = 'normal'
    if data.get('selected_care_cat') not in profiles or data.get('selected_care_cat') not in data['collection']:
        data['selected_care_cat'] = data['collection'][0] if data['collection'] else None
    if data.get('initial_choice_confirmed') is None:
        data['initial_choice_confirmed'] = bool(data['collection'])
    if not data['collection']:
        data['initial_choice_confirmed'] = False
    scene_assignments = data.setdefault('scene_assignments', {})
    for cat_id in data['collection']:
        scene_assignments.setdefault(cat_id, 'living_room')
    data['scene_assignments'] = {cat_id: scene for cat_id, scene in scene_assignments.items()
                                 if cat_id in data['collection'] and scene in SCENES}
    for cat_id in data['collection']:
        data['scene_assignments'].setdefault(cat_id, 'living_room')
    today = today_tw().isoformat()
    interactions = data.setdefault('daily_interactions', {})
    if interactions.get('date') != today:
        interactions = {'date': today, 'cats': {}, 'minigame_count': 0}
        data['daily_interactions'] = interactions
    interactions.setdefault('minigame_count', 0)
    cats_daily = interactions.setdefault('cats', {})
    for cat_id in data['collection']:
        entry = cats_daily.setdefault(cat_id, {})
        entry.setdefault('pet', {'count': 0, 'cooldown_until': None})
        entry.setdefault('wand', {'count': 0, 'cooldown_until': None})
        entry.setdefault('combo', {'count': 0, 'last_valid_at': None})
    garden = data.setdefault('garden_walk', {})
    if garden.get('date') != today:
        garden = {'date': today, 'cats': {}}
        data['garden_walk'] = garden
    tasks = data.setdefault('daily_tasks', {})
    if tasks.get('date') != today:
        tasks = {'date': today, 'progress': {}, 'claimed': {}}
        data['daily_tasks'] = tasks
    tasks.setdefault('progress', {})
    tasks.setdefault('claimed', {})
    data['schema_version'] = SCHEMA_VERSION
    sync_minigame_daily(data)
    sync_checkin_week(data)
    travel = data.get('travel')
    if travel:
        if travel.get('cat_id') not in valid or travel.get('cat_id') not in data['collection']:
            travel['cat_id'] = data['active_cats'][0] if data['active_cats'] else 'orange'
        travel.setdefault('cat_name', next(cat['name'] for cat in CAT_POOL if cat['id'] == travel['cat_id']))
        travel['duration'] = TRAVEL_SECONDS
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
        return migrate_save(fresh_save())
    with path.open('r', encoding='utf-8-sig') as file:
        data = json.load(file)
    if not isinstance(data, dict):
        raise ValueError('存檔不是物件')
    return migrate_save(data)


def save_game(data):
    if 'orange' in data['cat_profiles']:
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
    cats = CAT_POOL
    weight_key = 'yarn_weight' if travel.get('bait') == 'yarn' else 'weight'
    weights = [CAT_TRAVEL_WEIGHTS[cat['id']][weight_key] for cat in cats]
    cat = random.choices(cats, weights=weights, k=1)[0]
    is_new = cat['id'] not in data['collection']
    if is_new:
        data['collection'].append(cat['id'])
        data['cat_profiles'].setdefault(cat['id'], {'growth': 0, 'level': 1, 'intimacy': 0,
                                                    'evolution_unlocked': False, 'form': 'normal'})
        data['scene_assignments'].setdefault(cat['id'], 'living_room')
        message = f"第一次遇見 {cat['name']}！已加入貓咪圖鑑。"
    else:
        data['friendship_points'] += 1
        message = f"又遇見 {cat['name']} 了！轉換成 1 點友情點數。"
    rewards = {'fish': 1}
    data['inventory']['fish'] = data['inventory'].get('fish', 0) + 1
    material = random.choice(('flower', 'shell'))
    rewards[material] = rewards.get(material, 0) + 1
    data['inventory'][material] = data['inventory'].get(material, 0) + 1
    for item_id, drop in TRAVEL_ITEM_DROPS.get(travel.get('place_id'), {}).items():
        if random.random() < drop['chance']:
            amount = drop['amount']
            for _ in range(amount):
                reward_item = random.choice(('flower', 'shell')) if item_id in ('flower', 'shell') else item_id
                rewards[reward_item] = rewards.get(reward_item, 0) + 1
                data['inventory'][reward_item] = data['inventory'].get(reward_item, 0) + 1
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
    if level >= 3:
        return {'key': 'adult', 'label': '成貓', 'scale': 1}
    return {'key': 'kitten', 'label': '幼貓', 'scale': 1}


def add_growth(profile, amount):
    if profile['level'] >= 10:
        profile['level'] = 10
        profile['growth'] = 0
        return
    profile['growth'] += amount
    while profile['level'] < 10 and profile['growth'] >= profile['level'] * 50:
        profile['growth'] -= profile['level'] * 50
        profile['level'] += 1
    if profile['level'] >= 10:
        profile['growth'] = 0


def intimacy_title(value):
    value = max(0, min(10, int(value)))
    if value >= 10:
        return '靈魂羈絆（滿）'
    if value >= 7:
        return '黏人摯友'
    if value >= 3:
        return '熟悉夥伴'
    return '初次見面'


def intimacy_progress(value):
    value = max(0, min(10, int(value)))
    return {'current': value, 'next': 10, 'target': 10, 'progress': value,
            'label': intimacy_title(value)}


def checkin_state(data):
    week = sync_checkin_week(data)
    start = date.fromisoformat(week['week_start'])
    return {**week, 'today': today_tw().isoformat(), 'week_end': (start + timedelta(days=6)).isoformat(),
            'checked_today': data.get('last_checkin') == today_tw().isoformat() or today_tw().isoformat() in week['dates'],
            'progress': len(week['dates']), 'daily_reward': {'coins': 20, 'items': {'can': 1}}}


def public_daily_tasks(data):
    tasks = data['daily_tasks']
    progress = tasks.setdefault('progress', {})
    claimed = tasks.setdefault('claimed', {})
    has_level_5 = any(cat_id in data['collection'] and
                      data['cat_profiles'].get(cat_id, {}).get('level', 1) >= 3
                      for cat_id in data['collection'])
    definitions = [
        {'id': 'pet', 'name': '溫柔陪伴', 'target': 3, 'reward': 5, 'description': '成功撫摸貓咪 3 次'},
        {'id': 'feed', 'name': '美味時光', 'target': 1, 'reward': 5, 'description': '成功餵食 1 次'},
        {'id': 'garden', 'name': '花園探險', 'target': 2, 'reward': 5, 'description': '成功散步撿幣 2 次'},
        {'id': 'wand', 'name': '一起去玩', 'target': 2, 'reward': 10, 'description': '成功逗貓棒互動 2 次', 'locked': not has_level_5},
    ]
    return {
        'date': tasks['date'],
        'items': [
            {**item, 'progress': int(progress.get(item['id'], 0)), 'claimed': bool(claimed.get(item['id'], False))}
            for item in definitions
        ],
    }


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
        cat_id = cat['id']
        item = dict(cat)
        profile = data['cat_profiles'].get(cat['id'], {'growth': 0, 'level': 1, 'intimacy': 0,
                                                       'evolution_unlocked': False, 'form': 'normal'})
        mapping = CAT_ASSET_MAP.get(cat['id'])
        if cat['id'] == 'calico':
            normal_file = 'calico.png'
        else:
            normal_file = f"{cat['id']}.png"
        walk_file = mapping['walk'] if mapping else f"{cat['id']}_walk.png"
        evo_asset = EVOLUTION_ASSET_NAMES[cat['id']]
        evo_file = f"normalized/{evo_asset}_evo_normalized.png"
        evo_walk_file = f"normalized/{evo_asset}_evo_walk_normalized.png"
        form = profile.get('form', 'normal') if profile.get('evolution_unlocked') else 'normal'
        item['image'] = f"/static/assets/cats/{normal_file}"
        item['form'] = form
        item['evolution_name'] = EVOLUTIONS[cat['id']]
        item['evolution_unlocked'] = bool(profile.get('evolution_unlocked'))
        item['evolution_image'] = f"/static/assets/cats/{evo_file}"
        item['walk_image'] = f"/static/assets/cats/{walk_file}"
        item['evolution_walk_image'] = f"/static/assets/cats/{evo_walk_file}"
        item['current_image'] = f"/static/assets/cats/{evo_file if form == 'evolved' else normal_file}"
        item['silhouette_image'] = f"/static/assets/cats/silhouettes/{cat_id}.png"
        item['head_viewbox'] = CAT_HEADS[cat['id']]
        item['collected'] = cat['id'] in data['collection']
        item.update(profile)
        item['form'] = form
        item['evo_title'] = cat['evo_title']
        item['growth_stage'] = growth_stage_info(profile['level'])
        item['scene'] = data['scene_assignments'].get(cat['id'], 'living_room')
        intimacy = int(profile.get('intimacy', 0))
        item['intimacy'] = intimacy
        item['intimacy_title'] = intimacy_title(intimacy)
        item['intimacy_progress'] = intimacy_progress(intimacy)
        item['status'] = ('locked' if not item['collected'] else
                          'traveling' if travel and travel.get('cat_id') == cat['id'] else
                          'in_room' if item['scene'] == 'living_room' else
                          'in_bedroom' if item['scene'] == 'bedroom' else 'in_garden')
        cats.append(item)
    selected = data['cat_profiles'][data['selected_care_cat']] if data.get('selected_care_cat') in data['cat_profiles'] else {'growth': 0, 'level': 1, 'intimacy': 0}
    cards = [{**card, 'location': location_for(card.get('place'), card.get('place_id'))} for card in data['postcards']]
    last_result = data['last_travel_result']
    if last_result:
        last_result = {**last_result, 'location': location_for(last_result.get('place'), last_result.get('place_id'))}
    minigame_daily = sync_minigame_daily(data)
    minigame_limit = BALANCE['minigame']['daily']
    return {
        'schema_version': data['schema_version'],
        'coins': data['coins'], **selected, 'growth_stage': growth_stage_info(selected['level']),
        'selected_care_cat': data['selected_care_cat'], 'cat_profiles': data['cat_profiles'],
        'inventory': data['inventory'], 'collection': cats, 'active_cats': data['active_cats'],
        'scene_assignments': data['scene_assignments'], 'scenes': SCENES,
        'initial_choice_confirmed': data['initial_choice_confirmed'],
        'daily_interactions': data['daily_interactions'], 'garden_walk': data['garden_walk'],
        'minigame_daily': {
            'date': minigame_daily['date'],
            'rps_count': minigame_daily['rps_count'],
            'box_count': minigame_daily['box_count'],
            'limit': minigame_limit,
            'rps_remaining': max(0, minigame_limit - minigame_daily['rps_count']),
            'box_remaining': max(0, minigame_limit - minigame_daily['box_count']),
        },
        'daily_tasks': public_daily_tasks(data),
        'balance': BALANCE,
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


@app.post('/api/initial/select')
@game_transaction
def select_initial_cat(data):
    if data.get('initial_choice_confirmed'):
        return jsonify({'error': '初始貓咪已經選擇完成，不能重複領取。'}), 400
    cat_id = payload().get('cat_id')
    if cat_id not in ('orange', 'tuxedo'):
        return jsonify({'error': '初始貓咪只能選擇橘橘或小墨。'}), 400
    data['collection'] = [cat_id]
    data['active_cats'] = [cat_id]
    data['selected_care_cat'] = cat_id
    data['scene_assignments'] = {cat_id: 'living_room'}
    data['cat_profiles'] = {cat_id: {'growth': 0, 'level': 1, 'intimacy': 0,
                                     'evolution_unlocked': False, 'form': 'normal'}}
    data['initial_choice_confirmed'] = True
    migrate_save(data)
    return jsonify(public_state(data))


@app.post('/api/game/reset')
@game_transaction
def reset_game(data):
    if payload().get('confirm') != 'RESET':
        return jsonify({'error': '請確認重製遊戲。'}), 400
    reset = fresh_save()
    data.clear()
    data.update(reset)
    migrate_save(data)
    return jsonify(public_state(data))


@app.post('/api/cats/scene')
@game_transaction
def assign_cat_scene(data):
    cat_id = payload().get('cat_id')
    scene_id = payload().get('scene')
    if cat_id not in data['collection']:
        return jsonify({'error': '尚未收集這隻貓咪。'}), 400
    if scene_id not in SCENES:
        return jsonify({'error': '找不到這個場景。'}), 400
    if data.get('travel') and data['travel'].get('cat_id') == cat_id:
        return jsonify({'error': '旅行中的貓咪不能更改場景配置。'}), 400
    data['scene_assignments'][cat_id] = scene_id
    data['active_cats'] = [cid for cid in data['collection'] if data['scene_assignments'].get(cid) == 'living_room']
    return jsonify(public_state(data))


@app.post('/api/cats/evolve')
@game_transaction
def evolve_cat(data):
    cat_id = payload().get('cat_id')
    if cat_id not in data['collection']:
        return jsonify({'error': '尚未收集這隻貓咪，不能進化。'}), 400
    profile = data['cat_profiles'][cat_id]
    if profile['evolution_unlocked']:
        return jsonify({'error': '這隻貓咪已經解鎖進化，不需要再次消耗小花。'}), 400
    if profile['level'] < 3:
        return jsonify({'error': '需要達到 Lv.3 才能進化。'}), 400
    missing = [ITEMS[item_id]['name'] for item_id, amount in EVOLUTION_COSTS.items()
               if data['inventory'].get(item_id, 0) < amount]
    if missing:
        return jsonify({'error': f'進化需要小花 1 朵與貝殼 1 個，目前缺少：{"、".join(missing)}。'}), 400
    for item_id, amount in EVOLUTION_COSTS.items():
        data['inventory'][item_id] -= amount
    profile['evolution_unlocked'] = True
    profile['form'] = 'evolved'
    state = public_state(data)
    state['evolution_result'] = {'cat_id': cat_id, 'items_spent': dict(EVOLUTION_COSTS)}
    return jsonify(state)


@app.post('/api/cats/form')
@game_transaction
def switch_cat_form(data):
    cat_id = payload().get('cat_id')
    form = payload().get('form')
    if cat_id not in data['collection']:
        return jsonify({'error': '尚未收集這隻貓咪。'}), 400
    profile = data['cat_profiles'][cat_id]
    if not profile.get('evolution_unlocked'):
        return jsonify({'error': '尚未解鎖進化形態。'}), 400
    if form not in ('normal', 'evolved'):
        return jsonify({'error': '找不到這個形態。'}), 400
    profile['form'] = form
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
        data['scene_assignments'][cat_id] = 'bedroom'
    else:
        if len(data['active_cats']) >= 3:
            return jsonify({'error': '客廳最多同時讓 3 隻貓咪一起玩喔！'}), 400
        data['active_cats'].append(cat_id)
        data['scene_assignments'][cat_id] = 'living_room'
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
    add_growth(profile, values[item])
    progress = data['daily_tasks'].setdefault('progress', {})
    progress['feed'] = min(1, int(progress.get('feed', 0)) + 1)
    state = public_state(data)
    state['fed_cat_id'] = cat_id
    return jsonify(state)


def cooldown_active(cooldown_until):
    if not cooldown_until:
        return False
    return now_utc() < datetime.fromisoformat(cooldown_until)


@app.post('/api/cats/interact')
@game_transaction
def interact_cat(data):
    cat_id = payload().get('cat_id')
    mode = payload().get('mode')
    if cat_id not in data['collection']:
        return jsonify({'error': '尚未收集這隻貓咪。'}), 400
    if mode not in ('pet', 'wand'):
        return jsonify({'error': '請選擇撫摸或逗貓棒互動。'}), 400
    if data.get('travel') and data['travel'].get('cat_id') == cat_id:
        return jsonify({'error': '旅行中的貓咪不能互動。'}), 400
    profile = data['cat_profiles'][cat_id]
    balance = BALANCE['wand'] if mode == 'wand' else BALANCE['pet']
    cats_daily = data['daily_interactions']['cats']
    record = cats_daily.setdefault(cat_id, {})
    mode_record = record.setdefault(mode, {'count': 0, 'cooldown_until': None})
    cooldown_until = mode_record.get('cooldown_until')
    if cooldown_until:
        cooldown_time = datetime.fromisoformat(cooldown_until)
        if cooldown_time.tzinfo is None:
            cooldown_time = cooldown_time.replace(tzinfo=timezone.utc)
        remaining = max(0, int((cooldown_time - now_utc()).total_seconds()))
        if remaining > 0:
            return jsonify({'error': f'正在冷卻中，還需要 {remaining} 秒。', 'remaining_cooldown': remaining}), 429
    if mode_record['count'] >= balance['daily']:
        return jsonify({'error': '今天的互動次數已經用完囉！'}), 400

    coin_min, coin_max = balance['coins']
    growth_min, growth_max = balance['growth']
    coins = random.randint(coin_min, coin_max)
    growth = random.randint(growth_min, growth_max)
    current_intimacy = int(profile.get('intimacy', 0))
    requested_intimacy = random.choice(balance['intimacy'])
    profile['intimacy'] = min(10, current_intimacy + requested_intimacy)
    intimacy_gain = profile['intimacy'] - current_intimacy
    add_growth(profile, growth)
    data['coins'] += coins
    mode_record['count'] += 1
    mode_record['cooldown_until'] = (now_utc() + timedelta(seconds=balance['cooldown'])).isoformat()

    combo = record.setdefault('combo', {'count': 0, 'last_valid_at': None})
    last_valid = combo.get('last_valid_at')
    combo_valid = True
    if last_valid:
        last_time = datetime.fromisoformat(last_valid)
        if last_time.tzinfo is None:
            last_time = last_time.replace(tzinfo=timezone.utc)
        combo_valid = (now_utc() - last_time).total_seconds() <= 20
    combo['count'] = combo['count'] + 1 if combo_valid else 1
    combo['last_valid_at'] = now_utc().isoformat()
    combo_triggered = combo['count'] >= 3
    combo_bonus = {'coins': 0, 'growth': 0}
    if combo_triggered:
        data['coins'] += 5
        add_growth(profile, 5)
        combo['count'] = 0
        combo['last_valid_at'] = None
        combo_bonus = {'coins': 5, 'growth': 5}

    task_progress = data['daily_tasks'].setdefault('progress', {})
    key = 'pet' if mode == 'pet' else 'wand'
    task_progress[key] = int(task_progress.get(key, 0)) + 1
    state = public_state(data)
    state['interaction_result'] = {
        'cat_id': cat_id, 'mode': mode, 'coins': coins + combo_bonus['coins'],
        'growth': growth + combo_bonus['growth'], 'combo': combo['count'],
        'combo_triggered': combo_triggered, 'intimacy_gain': intimacy_gain,
        'intimacy_message': f'親密度 +{intimacy_gain}' if intimacy_gain else '親密度已滿 10/10',
    }
    return jsonify(state)


@app.post('/api/cats/garden-walk')
@game_transaction
def garden_walk(data):
    cat_id = payload().get('cat_id')
    if cat_id not in data['collection']:
        return jsonify({'error': '尚未收集這隻貓咪。'}), 400
    if data['scene_assignments'].get(cat_id) != 'garden':
        return jsonify({'error': '只有在花園的貓咪可以散步撿幣。'}), 400
    if data.get('travel') and data['travel'].get('cat_id') == cat_id:
        return jsonify({'error': '旅行中的貓咪不能參加花園散步。'}), 400
    record = data['garden_walk']['cats'].setdefault(cat_id, {'count': 0, 'cooldown_until': None})
    if cooldown_active(record.get('cooldown_until')):
        until = datetime.fromisoformat(record['cooldown_until'])
        remaining = max(0, int((until - now_utc()).total_seconds()))
        return jsonify({'error': f'散步冷卻中，還需要 {remaining} 秒。', 'remaining_cooldown': remaining}), 429
    if record['count'] >= BALANCE['garden']['daily']:
        return jsonify({'error': '今天的花園撿幣次數已經用完囉！'}), 400
    coins = random.choice(BALANCE['garden']['coins'])
    data['coins'] += coins
    record['count'] += 1
    record['cooldown_until'] = (now_utc() + timedelta(seconds=BALANCE['garden']['cooldown'])).isoformat()
    progress = data['daily_tasks'].setdefault('progress', {})
    progress['garden'] = int(progress.get('garden', 0)) + 1
    state = public_state(data)
    state['garden_result'] = {'cat_id': cat_id, 'coins': coins}
    return jsonify(state)


@app.post('/api/cats/minigame')
@game_transaction
def play_cat_minigame(data):
    body = payload()
    cat_id = body.get('cat_id')
    game_type = body.get('game')
    choice = body.get('choice')

    if not valid_cat(data, cat_id):
        return jsonify({'error': '請選擇一隻已收集的貓咪一起玩！'}), 400
    if data.get('travel') and data['travel'].get('cat_id') == cat_id:
        return jsonify({'error': '這隻貓咪正在旅行中，等牠回家再一起玩吧！'}), 400

    interactions = data['daily_interactions']
    minigame_daily = sync_minigame_daily(data)
    daily_limit = BALANCE['minigame']['daily']

    if game_type == 'rps':
        count_key = 'rps_count'
    elif game_type in ('treasure', 'box'):
        count_key = 'box_count'
    else:
        return jsonify({'error': '不支援的小遊戲類型。'}), 400

    if int(minigame_daily.get(count_key, 0)) >= daily_limit:
        return jsonify({'error': '今日遊玩次數已用完，明天再來玩吧！'}), 400

    cat_name = next(cat['name'] for cat in CAT_POOL if cat['id'] == cat_id)
    cat_choice = None
    outcome = 'lose'

    if game_type == 'rps':
        valid_moves = ('rock', 'paper', 'scissors')
        move_names = {'rock': '石頭 ✊', 'paper': '布 🖐️', 'scissors': '剪刀 ✌️'}
        if choice not in valid_moves:
            return jsonify({'error': '請選擇石頭、布或剪刀！'}), 400
        cat_choice = random.choice(valid_moves)
        if choice == cat_choice:
            outcome = 'draw'
        elif (
            (choice == 'rock' and cat_choice == 'scissors')
            or (choice == 'paper' and cat_choice == 'rock')
            or (choice == 'scissors' and cat_choice == 'paper')
        ):
            outcome = 'win'
        else:
            outcome = 'lose'
        detail_msg = f"你出了{move_names[choice]}，{cat_name}出了{move_names[cat_choice]}！"

    else:
        if choice not in (0, 1, 2):
            return jsonify({'error': '請從 3 個紙箱中選擇一個（0、1 或 2）！'}), 400
        outcome = 'win' if random.random() < 1 / 3 else 'lose'

    profile = data['cat_profiles'][cat_id]
    growth = coins = intimacy = 0
    won_item = None
    if game_type == 'rps':
        reward_cfg = BALANCE['minigame'][outcome]
        growth = reward_cfg['growth']
        coins = reward_cfg['coins']
        intimacy = reward_cfg['intimacy']
        if growth:
            add_growth(profile, growth)
        data['coins'] += coins
        intimacy = min(intimacy, max(0, 10 - int(profile.get('intimacy', 0))))
        profile['intimacy'] = min(10, int(profile.get('intimacy', 0)) + intimacy)
    elif outcome == 'win':
        item_id = random.choice(tuple(ITEMS))
        data['inventory'][item_id] = data['inventory'].get(item_id, 0) + 1
        won_item = {'id': item_id, 'name': ITEMS[item_id]['name'], 'amount': 1}

    minigame_daily[count_key] = int(minigame_daily.get(count_key, 0)) + 1
    interactions['minigame_count'] = int(interactions.get('minigame_count', 0)) + 1

    if game_type == 'rps':
        if outcome == 'win':
            message = f"{detail_msg}贏了！獲得金幣 +{coins}、親密度 +{intimacy}。"
        elif outcome == 'draw':
            message = f"{detail_msg}平手！獲得親密度 +{intimacy}。"
        else:
            message = f"{detail_msg}可惜輸了，這次沒有獲得獎勵～"
    elif won_item:
        message = f"恭喜在紙箱裡發現了【{won_item['name']}】x1！"
    else:
        message = "打開紙箱一看⋯⋯裡面空空如也，什麼都沒有！"

    state = public_state(data)
    state['minigame_result'] = {
        'cat_id': cat_id,
        'cat_name': cat_name,
        'game': game_type,
        'player_choice': choice,
        'cat_choice': cat_choice,
        'outcome': outcome,
        'growth': growth,
        'coins': coins,
        'intimacy': intimacy,
        'item': won_item,
        'message': message,
    }
    return jsonify(state)


@app.post('/api/tasks/claim')
@game_transaction
def claim_daily_task(data):
    task_id = payload().get('task_id')
    tasks = data['daily_tasks']
    definitions = {'pet': (3, 5), 'feed': (1, 5), 'garden': (2, 5), 'wand': (2, 10)}
    if task_id not in definitions:
        return jsonify({'error': '找不到這個每日小目標。'}), 400
    if task_id == 'wand':
        has_level_5 = any(cat_id in data['collection'] and data['cat_profiles'][cat_id]['level'] >= 3
                          for cat_id in data['collection'])
        if not has_level_5:
            return jsonify({'error': '尚未擁有 Lv.3 以上的貓咪。'}), 400
    target, reward = definitions[task_id]
    progress = int(tasks.setdefault('progress', {}).get(task_id, 0))
    claimed = tasks.setdefault('claimed', {})
    if claimed.get(task_id):
        return jsonify({'error': '這個每日小目標獎勵已領取。'}), 400
    if progress < target:
        return jsonify({'error': '每日小目標尚未完成。'}), 400
    claimed[task_id] = True
    data['coins'] += reward
    state = public_state(data)
    state['task_claim_message'] = f'領取成功！獲得 {reward} 金幣。'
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
    app.run(host='0.0.0.0', port=int(os.environ.get('PORT', 5000)), debug=True)