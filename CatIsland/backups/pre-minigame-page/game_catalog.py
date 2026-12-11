"""前後端共用的道具、地點與頭像構圖設定，由 /api/state 提供。"""

ITEMS = {
    'fish': {'id': 'fish', 'name': '小魚乾', 'image': '/static/assets/items/dried_fish.png', 'image_scale': 1.6,
             'price': 10, 'description': '餵食可增加 10 點成長值，也可以準備給貓咪旅行攜帶。'},
    'yarn': {'id': 'yarn', 'name': '毛線球', 'image': '/static/assets/items/yarn_ball.png', 'image_scale': 1.65,
             'price': 15, 'description': '旅行時帶上它，可能吸引愛玩的貓咪。'},
    'flower': {'id': 'flower', 'name': '小花', 'image': '/static/assets/items/flower.png', 'image_scale': 1.32,
               'description': '貓咪旅行帶回來的小花。'},
    'can': {'id': 'can', 'name': '貓罐頭', 'image': '/static/assets/items/can_food.png', 'image_scale': 1.3,
            'price': 20, 'description': '餵食可增加 25 點成長值。'},
    'shell': {'id': 'shell', 'name': '貝殼', 'image': '/static/assets/items/shell.png', 'image_scale': 1.2,
              'description': '來自海邊的旅行紀念素材。'},
}
SHOP_ITEMS = [ITEMS[key] for key in ('fish', 'can', 'yarn')]
EVOLUTION_COSTS = {'flower': 1, 'shell': 1}
TRAVEL_ITEM_DROPS = {
    'marshmallow_beach': {'shell': {'chance': 0.5, 'amount': 1}},
    'shell_town': {'shell': {'chance': 0.5, 'amount': 1}},
}
LOCATIONS = {
    'marshmallow_beach': {'id': 'marshmallow_beach', 'name': '棉花糖海灘', 'image': '/static/assets/locations/marshmallow_beach.png'},
    'shell_town': {'id': 'shell_town', 'name': '貝殼小鎮', 'image': '/static/assets/locations/shell_town.png'},
    'sage_forest_teahouse': {'id': 'sage_forest_teahouse', 'name': '鼠尾草森林樹屋', 'image': '/static/assets/locations/sage_forest_teahouse.png'},
    'sakura_hill': {'id': 'sakura_hill', 'name': '櫻粉花見山丘', 'image': '/static/assets/locations/sakura_hill.png'},
    'misty_blue_lighthouse': {'id': 'misty_blue_lighthouse', 'name': '霧藍星光燈塔', 'image': '/static/assets/locations/misty_blue_lighthouse.png'},
}
# 原圖均為 2752 × 1536；逐張依耳尖、臉頰位置設定 SVG viewBox。
CAT_HEADS = {
    'orange': [700, 180, 800, 800],
    'tuxedo': [620, 155, 810, 810],
    'gray': [610, 145, 810, 810],
    'calico': [610, 155, 810, 810],
    'siamese': [610, 170, 810, 810],
    'star': [640, 205, 810, 810],
}


def location_for(place=None, place_id=None):
    # 舊明信片的實際地名優先，避免顯示與文字不符的風景。
    match = next((value for value in LOCATIONS.values() if value['name'] == place), None)
    if match:
        return match
    if place_id in LOCATIONS:
        return {**LOCATIONS[place_id], 'name': place or LOCATIONS[place_id]['name']}
    return {'id': None, 'name': place or '未知的小島角落', 'image': None}
