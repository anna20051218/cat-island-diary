import copy
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import tempfile
import subprocess
import sys
import unittest
from unittest.mock import patch

import app as game
from game_catalog import ITEMS, LOCATIONS, SHOP_ITEMS, TRAVEL_ITEM_DROPS, location_for

ROOT = Path(__file__).resolve().parents[1]


class GameTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / 'save.json'
        game.app.config.update(TESTING=True, SAVE_FILE=self.path)
        self.clock = datetime(2026, 11, 23, 4, tzinfo=timezone.utc)  # 週一中午 UTC+8
        self.mock_clock = patch.object(game, 'now_utc', side_effect=lambda: self.clock)
        self.mock_clock.start()
        self.client = game.app.test_client()
        self.seed = game.default_save()
        self.write(self.seed)

    def tearDown(self):
        self.mock_clock.stop()
        game.app.config.pop('SAVE_FILE', None)
        self.temp.cleanup()

    def write(self, data):
        self.path.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')

    def read(self):
        return json.loads(self.path.read_text(encoding='utf-8'))

    def state(self):
        response = self.client.get('/api/state')
        self.assertEqual(response.status_code, 200)
        return response.json

    def post(self, url, **body):
        return self.client.post(url, json=body)

    def start(self, cat='orange', bait='fish'):
        response = self.post('/api/travel', cat_id=cat, bait=bait)
        self.assertEqual(response.status_code, 200)
        return response.json

    def finish(self):
        self.clock += timedelta(seconds=game.TRAVEL_SECONDS)
        return self.state()

    def test_ten_new_assets_decode_and_http(self):
        from PIL import Image
        images = [item['image'] for item in ITEMS.values()] + [x['image'] for x in LOCATIONS.values() if x['image']]
        self.assertEqual(len(images), 10)
        for image in images:
            with self.subTest(image=image):
                with Image.open(ROOT / image.lstrip('/')) as im:
                    im.load()
                    self.assertEqual(im.mode, 'RGBA')
                response = self.client.get(image)
                self.assertEqual(response.status_code, 200)
                response.close()

    def test_item_scaling_keeps_entire_visible_body_inside_frame(self):
        from PIL import Image
        for item in ITEMS.values():
            with self.subTest(item=item['id']), Image.open(ROOT / item['image'].lstrip('/')) as im:
                x1, y1, x2, y2 = im.getbbox()
                for value, dimension in ((x1, im.width), (x2, im.width), (y1, im.height), (y2, im.height)):
                    visible_coordinate = .5 + (value / dimension - .5) * item['image_scale']
                    self.assertGreaterEqual(visible_coordinate, 0)
                    self.assertLessEqual(visible_coordinate, 1)

    def test_shop_uses_shared_catalog_without_flower(self):
        state = self.state()
        self.assertEqual([x['id'] for x in state['shop']], ['fish', 'can', 'yarn'])
        self.assertIn('旅行', state['items']['fish']['description'])
        for item in state['shop'] + state['friendship_rewards']:
            self.assertEqual(item['image'], state['items'][item['id']]['image'])

    def test_player_ids_use_independent_save_files(self):
        player_a = game.app.test_client()
        player_b = game.app.test_client()
        player_a.get('/api/state', headers={'X-Player-Id': 'player-a'})
        response = player_a.post('/api/checkin', headers={'X-Player-Id': 'player-a'}, json={})
        self.assertEqual(response.status_code, 200)

        state_a = player_a.get('/api/state', headers={'X-Player-Id': 'player-a'}).json
        state_b = player_b.get('/api/state', headers={'X-Player-Id': 'player-b'}).json
        self.assertEqual(state_a['coins'], 120)
        self.assertEqual(state_b['coins'], 100)
        self.assertTrue((self.path.parent / 'saves' / 'player-a.json').exists())
        self.assertTrue((self.path.parent / 'saves' / 'player-b.json').exists())
        self.assertEqual(self.read()['coins'], 100)

    def test_cat_stories_are_exposed_and_intimacy_uses_ten_point_ranks(self):
        state = self.state()
        self.assertEqual(len(state['collection']), 6)
        for cat in state['collection']:
            with self.subTest(cat=cat['id']):
                self.assertTrue(cat['story_title'])
                self.assertTrue(cat['story'])

        for intimacy, title in ((0, '初次見面'), (2, '初次見面'), (3, '熟悉夥伴'),
                                (6, '熟悉夥伴'), (7, '黏人摯友'), (9, '黏人摯友'),
                                (10, '靈魂羈絆（滿）')):
            with self.subTest(intimacy=intimacy):
                self.assertEqual(game.intimacy_title(intimacy), title)
                progress = game.intimacy_progress(intimacy)
                self.assertEqual((progress['current'], progress['target'], progress['progress']),
                                 (intimacy, 10, intimacy))

    def test_buy_flower_rejected_and_inventory_preserved(self):
        self.seed['inventory']['flower'] = 5
        self.write(self.seed)
        response = self.post('/api/shop/buy', item='flower')
        self.assertEqual(response.status_code, 404)
        self.assertEqual(self.state()['inventory']['flower'], 5)
        self.assertEqual(self.state()['coins'], 100)

    def test_other_shop_items_buy(self):
        for item in SHOP_ITEMS:
            before = self.state()
            response = self.post('/api/shop/buy', item=item['id'])
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json['coins'], before['coins'] - item['price'])
            self.assertEqual(response.json['inventory'][item['id']], before['inventory'][item['id']] + 1)

    def test_shop_insufficient_coins(self):
        self.seed['coins'] = 0
        self.write(self.seed)
        self.assertEqual(self.post('/api/shop/buy', item='can').status_code, 400)
        self.assertEqual(self.state()['inventory']['can'], 1)

    def test_friendship_exchange_and_insufficient(self):
        self.seed['friendship_points'] = 5
        self.write(self.seed)
        for item in ('yarn', 'can'):
            self.assertEqual(self.post('/api/friendship/redeem', item=item).status_code, 200)
        state = self.state()
        self.assertEqual(state['friendship_points'], 0)
        self.assertEqual(state['inventory']['yarn'], 2)
        self.assertEqual(state['inventory']['can'], 2)
        self.assertEqual(self.post('/api/friendship/redeem', item='can').status_code, 400)

    def test_daily_original_rewards_and_duplicate(self):
        state = self.post('/api/checkin').json
        self.assertEqual((state['coins'], state['inventory']['can']), (120, 2))
        self.assertEqual(state['checkin']['dates'], ['2026-11-23'])
        self.assertTrue(state['checkin']['checked_today'])
        for _ in range(4):
            self.assertEqual(self.post('/api/checkin').status_code, 400)
        self.assertEqual(self.state()['coins'], 120)

    def test_weekly_reward_once_and_saved(self):
        for day in range(7):
            self.clock = datetime(2026, 11, 23 + day, 4, tzinfo=timezone.utc)
            response = self.post('/api/checkin')
            self.assertEqual(response.status_code, 200)
        state = response.json
        self.assertTrue(state['checkin']['weekly_reward_claimed'])
        self.assertEqual(state['checkin']['progress'], 7)
        reward = state['checkin']['weekly_reward']
        self.assertIn(reward['item_id'], ['fish', 'yarn', 'can'])
        self.assertEqual(reward['amount'], 1)
        inventory = copy.deepcopy(state['inventory'])
        self.assertEqual(self.post('/api/checkin').status_code, 400)
        self.assertEqual(self.state()['inventory'], inventory)
        self.assertEqual(self.read()['checkin_week']['weekly_reward'], reward)
        self.assertEqual(sum(inventory.values()) - sum(self.seed['inventory'].values()), 8)

    def test_weekly_pool_all_shop_items_no_flower(self):
        for expected in SHOP_ITEMS:
            self.write(self.seed)
            for day in range(7):
                self.clock = datetime(2026, 11, 23 + day, 4, tzinfo=timezone.utc)
                with patch.object(game.random, 'choice', return_value=expected) as choose:
                    state = self.post('/api/checkin').json
                if day == 6:
                    self.assertEqual(choose.call_args.args[0], SHOP_ITEMS)
                    self.assertNotIn('flower', [x['id'] for x in choose.call_args.args[0]])
                    self.assertEqual(state['checkin']['weekly_reward']['item_id'], expected['id'])

    def test_monday_resets_week_preserves_rewards(self):
        self.post('/api/checkin')
        self.clock += timedelta(days=7)
        state = self.state()
        self.assertEqual(state['checkin']['week_start'], '2026-11-30')
        self.assertEqual(state['checkin']['dates'], [])
        self.assertFalse(state['checkin']['weekly_reward_claimed'])
        self.assertFalse(state['checkin']['checked_today'])
        self.assertEqual(state['coins'], 120)
        self.assertEqual(self.post('/api/checkin').status_code, 200)

    def test_new_week_can_earn_another_attendance_reward(self):
        for day in range(14):
            self.clock = datetime(2026, 11, 23, 4, tzinfo=timezone.utc) + timedelta(days=day)
            state = self.post('/api/checkin').json
        self.assertEqual(state['checkin']['progress'], 7)
        self.assertTrue(state['checkin']['weekly_reward_claimed'])
        self.assertEqual(sum(state['inventory'].values()) - sum(self.seed['inventory'].values()), 16)

    def test_missing_day_no_attendance_reward(self):
        for day in (0, 1, 3, 4, 5, 6):
            self.clock = datetime(2026, 11, 23 + day, 4, tzinfo=timezone.utc)
            state = self.post('/api/checkin').json
        self.assertEqual(state['checkin']['progress'], 6)
        self.assertFalse(state['checkin']['weekly_reward_claimed'])

    def test_no_future_or_makeup_checkin(self):
        for day in ('2026-11-22', '2026-11-24'):
            self.assertEqual(self.post('/api/checkin', date=day).status_code, 400)
        self.assertEqual(self.state()['checkin']['progress'], 0)

    def test_taiwan_midnight(self):
        self.clock = datetime(2026, 11, 23, 15, 59, 59, tzinfo=timezone.utc)
        self.assertEqual(self.post('/api/checkin').json['checkin']['today'], '2026-11-23')
        self.clock += timedelta(seconds=1)
        self.assertEqual(self.post('/api/checkin').json['checkin']['today'], '2026-11-24')
        self.assertEqual(self.state()['checkin']['progress'], 2)

    def test_legacy_today_cannot_claim_again(self):
        self.seed['last_checkin'] = '2026-11-23'
        self.write(self.seed)
        self.assertEqual(self.post('/api/checkin').status_code, 400)
        self.assertEqual(self.state()['checkin']['dates'], ['2026-11-23'])
        self.assertEqual(self.state()['coins'], 100)

    def test_legacy_only_known_date_migrates(self):
        self.clock += timedelta(days=4)
        self.seed['last_checkin'] = '2026-11-25'
        self.write(self.seed)
        self.assertEqual(self.state()['checkin']['dates'], ['2026-11-25'])
        self.seed['last_checkin'] = '2026-11-22'
        self.write(self.seed)
        self.assertEqual(self.state()['checkin']['dates'], [])

    def test_concurrent_checkin_only_one_reward(self):
        def claim(_):
            with game.app.test_client() as client:
                return client.post('/api/checkin', json={}).status_code
        with ThreadPoolExecutor(max_workers=12) as executor:
            codes = list(executor.map(claim, range(24)))
        self.assertEqual(codes.count(200), 1)
        self.assertEqual(codes.count(400), 23)
        self.assertEqual(self.state()['coins'], 120)

    def test_concurrent_seventh_checkin_attendance_once(self):
        for day in range(6):
            self.clock = datetime(2026, 11, 23 + day, 4, tzinfo=timezone.utc)
            self.post('/api/checkin')
        self.clock += timedelta(days=1)
        def claim(_):
            with game.app.test_client() as client:
                return client.post('/api/checkin', json={}).status_code
        with ThreadPoolExecutor(max_workers=8) as executor:
            codes = list(executor.map(claim, range(16)))
        self.assertEqual(codes.count(200), 1)
        self.assertEqual(sum(self.state()['inventory'].values()) - sum(self.seed['inventory'].values()), 8)

    def test_growth_migration_once_starter_only(self):
        self.seed.update(growth=50, level=2, collection=['orange', 'gray', 'tuxedo'])
        self.write(self.seed)
        state = self.state()
        self.assertEqual((state['cat_profiles']['orange']['growth'], state['cat_profiles']['orange']['level']), (50, 2))
        self.assertEqual((state['cat_profiles']['gray']['growth'], state['cat_profiles']['gray']['level']), (0, 1))
        self.post('/api/feed', cat_id='orange', item='fish')
        data = self.read()
        data['growth'] = 999
        self.write(data)
        self.assertEqual(self.state()['cat_profiles']['orange']['growth'], 60)

    def test_select_persists_and_does_not_change_room(self):
        self.seed['collection'].append('gray')
        self.write(self.seed)
        state = self.post('/api/cats/select', cat_id='gray').json
        self.assertEqual(state['selected_care_cat'], 'gray')
        self.assertEqual(state['active_cats'], ['orange'])
        self.assertEqual(self.state()['selected_care_cat'], 'gray')

    def test_uncollected_selection_and_feed_rejected(self):
        for url in ('/api/cats/select', '/api/feed'):
            self.assertEqual(self.post(url, cat_id='star', item='fish').status_code, 400)
        self.assertEqual(self.post('/api/feed', item='fish').status_code, 400)
        self.assertEqual(self.state()['inventory']['fish'], 2)

    def test_independent_growth_and_shared_inventory(self):
        self.seed['collection'].append('gray')
        self.write(self.seed)
        state = self.post('/api/feed', cat_id='gray', item='can').json
        self.assertEqual(state['cat_profiles']['gray']['growth'], 25)
        self.assertEqual(state['cat_profiles']['orange']['growth'], 0)
        self.assertEqual(state['inventory']['can'], 0)
        self.assertEqual(state['fed_cat_id'], 'gray')
        self.assertEqual(self.post('/api/feed', cat_id='gray', item='can').status_code, 400)

    def test_original_growth_level_threshold_and_visuals(self):
        self.seed['growth'] = 40
        self.write(self.seed)
        state = self.post('/api/feed', cat_id='orange', item='fish').json
        self.assertEqual((state['cat_profiles']['orange']['growth'], state['cat_profiles']['orange']['level']), (0, 2))
        self.assertEqual(state['collection'][0]['growth_stage']['scale'], 1)
        self.assertEqual(state['collection'][0]['growth_stage']['key'], 'kitten')
        self.assertEqual(game.growth_stage_info(5)['scale'], 1)
        self.assertNotIn('accessory', state['growth_stage'])

    def test_traveling_cat_viewable_not_feedable(self):
        self.seed['collection'].append('gray')
        self.write(self.seed)
        self.start()
        self.assertEqual(self.post('/api/cats/select', cat_id='orange').status_code, 200)
        self.assertEqual(self.post('/api/feed', cat_id='orange', item='fish').status_code, 400)
        self.assertEqual(self.post('/api/feed', cat_id='gray', item='fish').status_code, 200)

    def test_all_cats_have_specific_head_crop_and_readable_image(self):
        state = self.state()
        for cat in state['collection']:
            with self.subTest(cat=cat['id']):
                x, y, w, h = cat['head_viewbox']
                self.assertLess(w, 1000)
                self.assertLess(h, 1000)
                self.assertGreater(x, 0)
                response = self.client.get(cat['image'])
                self.assertEqual(response.status_code, 200)
                response.close()

    def test_only_five_requested_destinations_are_available(self):
        self.assertEqual(len(LOCATIONS), 5)
        self.assertEqual({x['name'] for x in LOCATIONS.values()}, {
            '鼠尾草森林樹屋', '櫻粉花見山丘', '霧藍星光燈塔', '棉花糖海灘', '貝殼小鎮'
        })
        for destination in LOCATIONS.values():
            self.write(self.seed)
            with patch.object(game.random, 'choice', return_value=destination) as choice:
                state = self.start()
            self.assertEqual(choice.call_args.args[0], list(LOCATIONS.values()))
            self.assertEqual(state['travel']['place'], destination['name'])

    def test_travel_coins_only_four_values_and_actual_delta(self):
        original_choice = game.random.choice
        seen = set()
        for expected in (5, 10, 15, 20):
            self.write(self.seed)
            self.start()
            self.clock += timedelta(seconds=60)
            def choose(values):
                if values == [5, 10, 15, 20]:
                    return expected
                return original_choice(values)
            with patch.object(game.random, 'choice', side_effect=choose):
                state = self.state()
            self.assertEqual(state['coins'] - self.seed['coins'], expected)
            self.assertEqual(state['last_travel_result']['coins'], expected)
            self.assertGreaterEqual(state['inventory']['flower'] + state['inventory']['shell'], 1)
            seen.add(state['last_travel_result']['coins'])
        self.assertEqual(seen, {5, 10, 15, 20})

    def test_travel_timer_10_seconds(self):
        state = self.start()
        self.assertEqual(state['remaining'], 10)
        self.clock += timedelta(seconds=9)
        self.assertIsNotNone(self.state()['travel'])
        self.clock += timedelta(seconds=1)
        self.assertIsNone(self.state()['travel'])

    def test_new_collection_initializes_profile(self):
        self.start()
        with patch.object(game.random, 'choices', return_value=[game.CAT_POOL[-1]]):
            state = self.finish()
        self.assertTrue(state['last_travel_result']['is_new'])
        self.assertEqual(state['last_travel_result']['encounter_cat_id'], 'star')
        self.assertEqual((state['cat_profiles']['star']['growth'], state['cat_profiles']['star']['level']), (0, 1))

    def test_travel_uses_exact_per_cat_weights_for_each_bait(self):
        expected_weights = {
            'fish': [50, 50, 50, 54, 36, 60],
            'yarn': [10, 10, 10, 24, 18, 28],
        }
        for bait, weights in expected_weights.items():
            with self.subTest(bait=bait):
                self.write(copy.deepcopy(self.seed))
                self.start(bait=bait)
                self.clock += timedelta(seconds=game.TRAVEL_SECONDS)
                with patch.object(game.random, 'choices', return_value=[game.CAT_POOL[-1]]) as weighted_choice:
                    state = self.state()
                self.assertEqual(weighted_choice.call_args.args, (game.CAT_POOL,))
                self.assertEqual(weighted_choice.call_args.kwargs, {'weights': weights, 'k': 1})
                self.assertEqual(state['travel_result']['encounter_cat_id'], 'star')
        self.assertEqual(sum(expected_weights['fish']), 300)
        self.assertEqual(sum(expected_weights['yarn']), 100)

    def test_repeat_encounter_friendship_and_materials(self):
        self.start()
        with patch.object(game.random, 'random', return_value=.1), \
                patch.object(game.random, 'choice', side_effect=lambda xs: xs[0]), \
                patch.object(game.random, 'choices', return_value=[game.CAT_POOL[0]]):
            state = self.finish()
        self.assertFalse(state['last_travel_result']['is_new'])
        self.assertEqual(state['friendship_points'], 1)
        material_count = state['inventory']['flower'] + state['inventory']['shell']
        expected_count = 2 if state['last_travel_result']['place_id'] in TRAVEL_ITEM_DROPS else 1
        self.assertEqual(material_count, expected_count)
        expected = {'fish': 1, 'flower': expected_count}
        self.assertEqual(state['last_travel_result']['rewards'], expected)

    def test_travel_guarantees_equal_chance_evolution_materials(self):
        destination = LOCATIONS['sage_forest_teahouse']
        for material in ('flower', 'shell'):
            with self.subTest(material=material):
                self.write(copy.deepcopy(self.seed))

                def choose(values):
                    if values == list(LOCATIONS.values()):
                        return destination
                    if values == ('flower', 'shell'):
                        return material
                    if values == [5, 10, 15, 20]:
                        return 5
                    return values[0]

                with patch.object(game.random, 'choice', side_effect=choose):
                    self.start()
                    self.clock += timedelta(seconds=game.TRAVEL_SECONDS)
                    state = self.state()
                result = state['last_travel_result']
                self.assertEqual(result['place_id'], destination['id'])
                expected_rewards = {'fish': 1, material: 1}
                self.assertEqual(result['rewards'], expected_rewards)
                self.assertEqual(state['travel_result']['rewards'], expected_rewards)
                self.assertEqual(state['inventory'][material], 1)
                other_material = 'shell' if material == 'flower' else 'flower'
                self.assertEqual(state['inventory'][other_material], 0)

    def test_bonus_evolution_drops_roll_each_material_independently(self):
        destination = LOCATIONS['marshmallow_beach']
        material_choices = iter(('flower', 'shell'))

        def choose(values):
            if values == list(LOCATIONS.values()):
                return destination
            if values == ('flower', 'shell'):
                return next(material_choices)
            if values == [5, 10, 15, 20]:
                return 5
            return values[0]

        with patch.object(game.random, 'choice', side_effect=choose):
            self.start()
            self.clock += timedelta(seconds=game.TRAVEL_SECONDS)
            with patch.object(game.random, 'random', return_value=.25):
                state = self.state()
        expected_rewards = {'fish': 1, 'flower': 1, 'shell': 1}
        self.assertEqual(state['last_travel_result']['rewards'], expected_rewards)
        self.assertEqual(state['travel_result']['rewards'], expected_rewards)
        self.assertEqual((state['inventory']['flower'], state['inventory']['shell']), (1, 1))

    def test_travel_bonus_material_is_location_scoped_and_settled_once(self):
        bonus_places = tuple(TRAVEL_ITEM_DROPS)
        for place_id, destination in LOCATIONS.items():
            for roll, expected_extra in ((.49, 1 if place_id in bonus_places else 0),
                                          (.5, 0), (.99, 0)):
                self.write(copy.deepcopy(self.seed))
                with patch.object(game.random, 'choice', return_value=destination):
                    self.start()
                self.clock += timedelta(seconds=game.TRAVEL_SECONDS)

                def choose(values):
                    if values == ('flower', 'shell'):
                        return 'shell'
                    return values[0]

                with patch.object(game.random, 'choice', side_effect=choose), \
                        patch.object(game.random, 'random', return_value=roll):
                    state = self.state()
                result = state['last_travel_result']
                self.assertEqual(result['place_id'], place_id)
                expected_count = 1 + expected_extra
                self.assertEqual(result['rewards'].get('flower', 0) + result['rewards'].get('shell', 0), expected_count)
                self.assertEqual(state['inventory']['flower'] + state['inventory']['shell'], expected_count)
                original_result = copy.deepcopy(result)
                for _ in range(3):
                    repeated = self.state()
                    self.assertEqual(repeated['last_travel_result'], original_result)
                    self.assertEqual(repeated['inventory']['flower'] + repeated['inventory']['shell'], expected_count)

    def test_concurrent_beach_completion_awards_materials_once(self):
        destination = LOCATIONS['marshmallow_beach']
        with patch.object(game.random, 'choice', return_value=destination):
            self.start()
        self.clock += timedelta(seconds=game.TRAVEL_SECONDS)

        def choose(values):
            if values == ('flower', 'shell'):
                return 'shell'
            if values == [5, 10, 15, 20]:
                return 5
            return values[0]

        with patch.object(game.random, 'random', return_value=.25), \
                patch.object(game.random, 'choice', side_effect=choose):
            def settle(_):
                with game.app.test_client() as client:
                    return client.get('/api/state').json
            with ThreadPoolExecutor(max_workers=8) as executor:
                states = list(executor.map(settle, range(16)))
        self.assertEqual(sum(bool(state['travel_result']) for state in states), 1)
        self.assertEqual(self.state()['inventory']['shell'], 2)
        self.assertEqual(self.state()['inventory']['flower'], 0)

    def test_repeat_read_never_reissues_travel_rewards(self):
        self.start()
        state = self.finish()
        for _ in range(6):
            next_state = self.state()
            for key in ('coins', 'inventory', 'friendship_points', 'postcards', 'last_travel_result'):
                self.assertEqual(next_state[key], state[key])
            self.assertIsNone(next_state['travel_result'])

    def test_concurrent_travel_completion_rewards_once(self):
        self.start()
        self.clock += timedelta(seconds=60)
        def get(_):
            with game.app.test_client() as client:
                return client.get('/api/state').json
        with ThreadPoolExecutor(max_workers=12) as executor:
            states = list(executor.map(get, range(24)))
        self.assertEqual(sum(bool(x['travel_result']) for x in states), 1)
        self.assertEqual(len(self.state()['postcards']), 1)
        self.assertGreaterEqual(self.state()['inventory']['flower'] + self.state()['inventory']['shell'], 1)

    def test_latest_result_persists_during_next_trip_then_replaced(self):
        self.start()
        first = self.finish()['last_travel_result']
        self.assertEqual(self.start()['last_travel_result'], first)
        self.assertEqual(self.state()['last_travel_result'], first)
        second = self.finish()['last_travel_result']
        self.assertNotEqual(second['returned_at'], first['returned_at'])
        self.assertEqual(self.read()['last_travel_result']['returned_at'], second['returned_at'])
        self.assertEqual(len(self.state()['postcards']), 2)

    def test_no_history_empty_result(self):
        self.assertIsNone(self.state()['last_travel_result'])

    def test_legacy_latest_partial_never_invents_rewards(self):
        card = {'place': '貝殼小鎮', 'cat_name': '灰灰', 'date': '2026/11/20 09:00', 'message': '回家了', 'new_cat': True}
        self.seed['postcards'] = [card]
        self.write(self.seed)
        result = self.state()['last_travel_result']
        for key in ('coins', 'rewards', 'friendship_points', 'travel_cat_name'):
            self.assertIsNone(result[key])
        self.assertTrue(result['legacy'])
        self.assertEqual(self.read()['postcards'][0], card)

    def test_all_postcard_locations_and_legacy_name_matching(self):
        self.seed['postcards'] = [{'place': value['name'], 'cat_name': '橘橘', 'date': '舊日期', 'message': '舊文字'} for value in LOCATIONS.values()]
        self.seed['postcards'].append({'place': '不知名角落', 'cat_name': '橘橘', 'date': '舊日期', 'message': '舊文字'})
        self.write(self.seed)
        state = self.state()
        for card in state['postcards']:
            self.assertEqual(card['location'], location_for(card['place']))
        self.assertIsNone(state['postcards'][-1]['location']['image'])
        self.assertEqual(self.read()['postcards'], self.seed['postcards'])

    def test_new_destinations_produce_matching_postcards_and_results(self):
        for destination in LOCATIONS.values():
            self.write(self.seed)
            with patch.object(game.random, 'choice', return_value=destination):
                self.start()
            state = self.finish()
            self.assertEqual(state['postcards'][0]['location'], destination)
            self.assertEqual(state['last_travel_result']['location'], destination)

    def test_postcard_history_not_truncated(self):
        self.seed['postcards'] = [{'place': '月光森林', 'cat_name': '橘橘', 'date': str(i), 'message': '回憶'} for i in range(24)]
        self.write(self.seed)
        self.start()
        state = self.finish()
        self.assertEqual(len(state['postcards']), 25)
        self.assertEqual(self.read()['postcards'][1:], self.seed['postcards'])

    def test_room_toggle_limit_and_travel_restriction(self):
        self.seed['collection'] = ['orange', 'gray', 'tuxedo', 'star']
        self.write(self.seed)
        for cat in ('gray', 'tuxedo'):
            self.assertEqual(self.post('/api/cats/toggle', cat_id=cat).status_code, 200)
        self.assertEqual(self.post('/api/cats/toggle', cat_id='star').status_code, 400)
        self.start()
        self.assertEqual(self.post('/api/cats/toggle', cat_id='orange').status_code, 400)
        self.assertEqual(self.post('/api/cats/toggle', cat_id='gray').status_code, 200)

    def test_active_legacy_travel_survives_migration(self):
        self.seed['travel'] = {'started_at': self.clock.isoformat(), 'duration': 60, 'bait': 'fish', 'place': '月光森林'}
        self.write(self.seed)
        state = self.state()
        self.assertEqual(state['travel']['cat_id'], 'orange')
        self.assertEqual(state['travel']['duration'], 10)
        self.assertEqual(state['remaining'], 10)
        self.assertEqual(self.finish()['last_travel_result']['place'], '月光森林')

    def test_real_legacy_save_copy_preserves_every_progress_field(self):
        original = (ROOT / 'save_data.json').read_bytes()
        digest = hashlib.sha256(original).hexdigest()
        legacy = json.loads(original)
        self.write(legacy)
        self.state()
        migrated = self.read()
        for key in ('coins', 'inventory', 'collection', 'active_cats', 'friendship_points', 'travel', 'postcards', 'last_checkin'):
            self.assertEqual(migrated[key], legacy[key])
        self.assertEqual((migrated['cat_profiles']['orange']['growth'], migrated['cat_profiles']['orange']['level']),
                         (legacy['growth'], legacy['level']))
        self.state()
        self.assertEqual(self.read()['cat_profiles'], migrated['cat_profiles'])
        self.assertEqual(hashlib.sha256((ROOT / 'save_data.json').read_bytes()).hexdigest(), digest)

    def test_real_process_restarts_preserve_profiles_selection_and_result(self):
        self.seed['collection'].append('gray')
        self.write(self.seed)
        self.post('/api/cats/select', cat_id='gray')
        self.post('/api/feed', cat_id='gray', item='can')
        self.post('/api/checkin')
        self.start()
        baseline = self.finish()
        code = '''
import sys, json
from datetime import datetime
import app as game
game.app.config['SAVE_FILE'] = sys.argv[1]
game.now_utc = lambda: datetime.fromisoformat(sys.argv[2])
response = game.app.test_client().get('/api/state')
assert response.status_code == 200
print(json.dumps(response.json))
'''
        for _ in range(2):
            process = subprocess.run([sys.executable, '-c', code, str(self.path), self.clock.isoformat()],
                                     cwd=ROOT, capture_output=True, text=True, timeout=20)
            self.assertEqual(process.returncode, 0, process.stderr)
            state = json.loads(process.stdout)
            for key in ('cat_profiles', 'selected_care_cat', 'last_travel_result', 'coins', 'inventory', 'postcards', 'checkin'):
                self.assertEqual(state[key], baseline[key])
            self.assertIsNone(state['travel_result'])

    def test_corrupt_save_fail_closed_preserves_bytes(self):
        self.path.write_text('{broken', encoding='utf-8')
        with self.assertLogs(game.app.logger, level='ERROR'):
            self.assertEqual(self.client.get('/api/state').status_code, 503)
        self.assertEqual(self.path.read_text(), '{broken')

    def test_failed_atomic_write_never_commits_rewards(self):
        before = self.path.read_bytes()
        with patch('save_storage.os.replace', side_effect=OSError('test failure')), self.assertLogs(game.app.logger, level='ERROR'):
            self.assertEqual(self.post('/api/checkin').status_code, 503)
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(self.post('/api/checkin').json['coins'], 120)

    def test_invalid_payloads_fail_without_mutation(self):
        for url in ('/api/feed', '/api/cats/select', '/api/cats/toggle', '/api/shop/buy'):
            response = self.client.post(url, json=[])
            self.assertIn(response.status_code, (400, 404))
        self.assertEqual(self.state()['coins'], 100)


    def test_v3_asset_manifest_and_calico_mapping(self):
        required = [
            'static/assets/audio/bgm.mp3','static/assets/audio/meow_kitten.mp3','static/assets/audio/meow_adult.mp3','static/assets/audio/purr.mp3',
            'static/assets/logo/logo_icon.png','static/assets/logo/logo_title.png','static/assets/ui/pet_hand.png','static/assets/ui/cat_wand.png',
            'static/assets/room_bg.jpg','static/assets/scenes/room_bedroom.jpg','static/assets/scenes/room_garden.jpg',
        ]
        for cat_id in ('orange','tuxedo','gray','calico','siamese','star'):
            for suffix in ('png','walk.png','evo.png','evo_walk.png'):
                prefix = 'flower' if cat_id == 'calico' and suffix != 'png' else cat_id
                if cat_id == 'calico' and suffix == 'png':
                    name = 'calico.png'
                else:
                    name = f'{prefix}_{suffix}' if suffix != 'png' else f'{prefix}.png'
                required.append(f'static/assets/cats/{name}')
        for rel in required:
            self.assertTrue((ROOT / rel).is_file(), rel)
        self.assertEqual(self.post('/api/cats/scene', cat_id='orange', scene='garden').status_code, 200)
        state = self.state()
        self.assertEqual(state['scene_assignments']['orange'], 'garden')

    def test_initial_selection_is_one_time_and_reset_returns_fresh_state(self):
        fresh = game.fresh_save()
        fresh['schema_version'] = 3
        self.write(fresh)
        state = self.state()
        self.assertFalse(state['initial_choice_confirmed'])
        self.assertEqual(self.post('/api/initial/select', cat_id='calico').status_code, 400)
        selected = self.post('/api/initial/select', cat_id='tuxedo')
        self.assertEqual(selected.status_code, 200)
        selected_state = selected.json
        self.assertTrue(selected_state['initial_choice_confirmed'])
        self.assertEqual(selected_state['collection_count'], 1)
        self.assertEqual(selected_state['collection'][1]['id'], 'tuxedo')
        self.assertEqual(selected_state['scene_assignments'], {'tuxedo': 'living_room'})
        self.assertEqual(self.post('/api/initial/select', cat_id='orange').status_code, 400)
        reset = self.post('/api/game/reset', confirm='RESET')
        self.assertEqual(reset.status_code, 200)
        self.assertFalse(reset.json['initial_choice_confirmed'])
        self.assertEqual(reset.json['coins'], 100)
        self.assertEqual(reset.json['collection_count'], 0)
        self.assertEqual(self.post('/api/game/reset', confirm='NO').status_code, 400)

    def test_scene_assignment_evolution_and_form_preserve_profile(self):
        state = self.state()
        self.assertEqual(self.post('/api/cats/scene', cat_id='orange', scene='garden').status_code, 200)
        self.assertEqual(self.post('/api/cats/evolve', cat_id='orange').status_code, 400)
        self.seed['cat_profiles'] = {}
        self.seed['cat_profiles']['orange'] = {'growth': 20, 'level': 5, 'intimacy': 75,
                                               'evolution_unlocked': False, 'form': 'normal'}
        self.seed['inventory']['flower'] = 1
        self.seed['inventory']['shell'] = 1
        self.write(self.seed)
        evolved = self.post('/api/cats/evolve', cat_id='orange')
        self.assertEqual(evolved.status_code, 200)
        self.assertTrue(evolved.json['cat_profiles']['orange']['evolution_unlocked'])
        self.assertEqual(evolved.json['cat_profiles']['orange']['form'], 'evolved')
        self.assertEqual(evolved.json['inventory']['flower'], 0)
        self.assertEqual(evolved.json['inventory']['shell'], 0)
        normal = self.post('/api/cats/form', cat_id='orange', form='normal')
        self.assertEqual(normal.status_code, 200)
        profile = normal.json['cat_profiles']['orange']
        self.assertEqual(profile['level'], 5)
        self.assertEqual(profile['growth'], 20)
        self.assertEqual(profile['intimacy'], 10)
        self.assertEqual(normal.json['scene_assignments']['orange'], 'living_room')
        self.assertEqual(self.post('/api/cats/evolve', cat_id='star').status_code, 400)

    def test_pet_and_wand_cooldown_limit_combo_and_intimacy(self):
        self.seed['cat_profiles'] = {}
        self.seed['cat_profiles']['orange'] = {'growth': 0, 'level': 5, 'intimacy': 0,
                                               'evolution_unlocked': False, 'form': 'normal'}
        self.write(self.seed)
        coins_before = self.state()['coins']
        with patch.object(game.random, 'choice', side_effect=[1, 2, 1]):
            first = self.post('/api/cats/interact', cat_id='orange', mode='pet')
            self.assertEqual(first.status_code, 200)
            self.assertEqual(first.json['interaction_result']['intimacy_gain'], 1)
            self.assertEqual(first.json['interaction_result']['intimacy_message'], '親密度 +1')
            self.assertEqual(self.post('/api/cats/interact', cat_id='orange', mode='pet').status_code, 429)
            second = self.post('/api/cats/interact', cat_id='orange', mode='wand')
            self.assertEqual(second.status_code, 200)
            self.assertEqual(second.json['interaction_result']['intimacy_gain'], 2)
            self.clock += timedelta(seconds=5)
            result = self.post('/api/cats/interact', cat_id='orange', mode='pet')
        self.assertEqual(result.status_code, 200)
        profile = result.json['cat_profiles']['orange']
        self.assertEqual(profile['intimacy'], 4)
        self.assertEqual(result.json['interaction_result']['intimacy_gain'], 1)
        self.assertTrue(result.json['interaction_result']['combo_triggered'])
        self.assertGreater(result.json['coins'], coins_before)

    def test_interaction_intimacy_is_capped_at_ten(self):
        self.seed['cat_profiles'] = {'orange': {'growth': 0, 'level': 5, 'intimacy': 9,
                                                'evolution_unlocked': False, 'form': 'normal'}}
        self.write(self.seed)

        with patch.object(game.random, 'choice', return_value=2):
            result = self.post('/api/cats/interact', cat_id='orange', mode='pet')

        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json['cat_profiles']['orange']['intimacy'], 10)
        self.assertEqual(result.json['interaction_result']['intimacy_gain'], 1)
        self.assertEqual(result.json['interaction_result']['intimacy_message'], '親密度 +1')

    def test_interaction_at_full_intimacy_reports_no_gain(self):
        self.seed['cat_profiles'] = {'orange': {'growth': 0, 'level': 5, 'intimacy': 10,
                                                'evolution_unlocked': False, 'form': 'normal'}}
        self.write(self.seed)

        with patch.object(game.random, 'choice', return_value=2):
            result = self.post('/api/cats/interact', cat_id='orange', mode='wand')

        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json['cat_profiles']['orange']['intimacy'], 10)
        self.assertEqual(result.json['interaction_result']['intimacy_gain'], 0)
        self.assertEqual(result.json['interaction_result']['intimacy_message'], '親密度已滿 10/10')

    def test_wand_available_at_level_one_and_travel_blocks_interaction(self):
        self.seed['cat_profiles'] = {}
        self.seed['cat_profiles']['orange'] = {'growth': 0, 'level': 1, 'intimacy': 0,
                                               'evolution_unlocked': False, 'form': 'normal'}
        self.write(self.seed)
        with patch.object(game.random, 'choice', return_value=2):
            result = self.post('/api/cats/interact', cat_id='orange', mode='wand')
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json['interaction_result']['intimacy_gain'], 2)
        self.assertGreater(result.json['cat_profiles']['orange']['growth'], 0)
        self.seed['daily_interactions'] = {'date': game.today_tw().isoformat(), 'cats': {}}
        self.seed['travel'] = None
        self.start()
        self.assertEqual(self.post('/api/cats/interact', cat_id='orange', mode='pet').status_code, 400)

    def test_level_three_keeps_normal_art_until_evolved_and_level_is_capped_at_ten(self):
        self.seed['collection'] = ['orange']
        self.seed['cat_profiles'] = {'orange': {'growth': 0, 'level': 3}}
        self.write(self.seed)
        cat = self.state()['collection'][0]
        self.assertEqual(cat['growth_stage']['label'], '成貓')
        self.assertEqual(cat['current_image'], '/static/assets/cats/orange.png')
        self.seed['cat_profiles']['orange'] = {'growth': 445, 'level': 9}
        self.seed['inventory']['can'] = 3
        self.write(self.seed)
        state = self.post('/api/feed', cat_id='orange', item='can').json
        self.assertEqual(state['cat_profiles']['orange']['level'], 10)
        self.seed['cat_profiles']['orange'] = {'growth': 0, 'level': 10}
        self.write(self.seed)
        state = self.post('/api/feed', cat_id='orange', item='can').json
        self.assertEqual(state['cat_profiles']['orange']['level'], 10)
        self.assertEqual(state['cat_profiles']['orange']['growth'], 0)

    def test_garden_walk_daily_limit_cooldown_and_scene_rule(self):
        self.seed['scene_assignments'] = {'orange': 'living_room'}
        self.write(self.seed)
        self.assertEqual(self.post('/api/cats/garden-walk', cat_id='orange').status_code, 400)
        self.seed['scene_assignments'] = {'orange': 'garden'}
        self.write(self.seed)
        first = self.post('/api/cats/garden-walk', cat_id='orange')
        self.assertEqual(first.status_code, 200)
        self.assertIn(first.json['garden_result']['coins'], (1, 2, 3, 5))
        self.assertEqual(self.post('/api/cats/garden-walk', cat_id='orange').status_code, 429)
        self.clock += timedelta(seconds=10)
        self.assertEqual(self.post('/api/cats/garden-walk', cat_id='orange').status_code, 200)
        for _ in range(3):
            self.clock += timedelta(seconds=10)
            self.post('/api/cats/garden-walk', cat_id='orange')
        self.clock += timedelta(seconds=10)
        self.assertEqual(self.post('/api/cats/garden-walk', cat_id='orange').status_code, 400)

    def test_daily_tasks_progress_claim_and_cross_day_reset(self):
        state = self.post('/api/feed', cat_id='orange', item='fish')
        self.assertEqual(state.status_code, 200)
        tasks = state.json['daily_tasks']['items']
        feed = next(task for task in tasks if task['id'] == 'feed')
        self.assertEqual(feed['progress'], 1)
        claim = self.post('/api/tasks/claim', task_id='feed')
        self.assertEqual(claim.status_code, 200)
        self.assertEqual(claim.json['coins'], 105)
        self.assertEqual(self.post('/api/tasks/claim', task_id='feed').status_code, 400)
        self.clock += timedelta(days=1)
        reset = self.state()
        feed = next(task for task in reset['daily_tasks']['items'] if task['id'] == 'feed')
        self.assertEqual(feed['progress'], 0)
        self.assertFalse(feed['claimed'])

    def test_wand_daily_task_progress_and_claim_at_level_one(self):
        self.seed['cat_profiles'] = {'orange': {'growth': 0, 'level': 1, 'intimacy': 0}}
        self.write(self.seed)

        task = next(item for item in self.state()['daily_tasks']['items'] if item['id'] == 'wand')
        self.assertEqual(task['progress'], 0)
        self.assertNotIn('locked', task)

        for expected_progress in (1, 2):
            self.clock += timedelta(seconds=5)
            result = self.post('/api/cats/interact', cat_id='orange', mode='wand')
            self.assertEqual(result.status_code, 200)
            task = next(item for item in result.json['daily_tasks']['items'] if item['id'] == 'wand')
            self.assertEqual(task['progress'], expected_progress)

        coins_before = result.json['coins']
        claim = self.post('/api/tasks/claim', task_id='wand')
        self.assertEqual(claim.status_code, 200)
        self.assertEqual(claim.json['coins'], coins_before + 10)
        task = next(item for item in claim.json['daily_tasks']['items'] if item['id'] == 'wand')
        self.assertTrue(task['claimed'])
        self.assertEqual(self.post('/api/tasks/claim', task_id='wand').status_code, 400)

    def test_migration_is_idempotent_and_preserves_new_fields(self):
        data = self.seed
        data.update(schema_version=2, collection=['orange','gray'], active_cats=['orange','gray'])
        data['cat_profiles'] = {'orange': {'growth': 10, 'level': 5, 'intimacy': 123,
                                           'evolution_unlocked': True, 'form': 'evolved'},
                                'gray': {'growth': 0, 'level': 2}}
        self.write(data)
        first = self.state()
        self.assertEqual(first['schema_version'], 4)
        self.assertTrue(first['cat_profiles']['orange']['evolution_unlocked'])
        self.assertEqual(first['cat_profiles']['orange']['form'], 'evolved')
        self.assertEqual(first['cat_profiles']['orange']['intimacy'], 10)
        second = self.state()
        self.assertEqual(second['cat_profiles'], first['cat_profiles'])
        self.assertEqual(second['scene_assignments'], first['scene_assignments'])

    def test_evolution_requires_level_three_flower_and_shell_once(self):
        self.seed['cat_profiles'] = {}
        self.seed['cat_profiles']['orange'] = {'growth': 10, 'level': 2, 'intimacy': 17,
                                               'evolution_unlocked': False, 'form': 'normal'}
        self.seed['inventory']['flower'] = 1
        self.seed['inventory']['shell'] = 1
        self.write(self.seed)
        self.assertEqual(self.post('/api/cats/evolve', cat_id='orange').status_code, 400)
        self.seed['cat_profiles']['orange']['level'] = 3
        self.seed['inventory']['flower'] = 0
        self.write(self.seed)
        self.assertEqual(self.post('/api/cats/evolve', cat_id='orange').status_code, 400)
        self.seed['inventory']['flower'] = 1
        self.seed['inventory']['shell'] = 0
        self.write(self.seed)
        self.assertEqual(self.post('/api/cats/evolve', cat_id='orange').status_code, 400)
        self.seed['inventory']['shell'] = 1
        self.write(self.seed)
        state = self.post('/api/cats/evolve', cat_id='orange').json
        self.assertEqual(state['inventory']['flower'], 0)
        self.assertEqual(state['inventory']['shell'], 0)
        self.assertEqual(state['evolution_result']['items_spent'], {'flower': 1, 'shell': 1})
        self.assertEqual(state['collection'][0]['current_image'], state['collection'][0]['evolution_image'])
        self.assertEqual(self.post('/api/cats/evolve', cat_id='orange').status_code, 400)
        self.assertEqual(self.state()['inventory']['flower'], 0)
        self.assertEqual(self.state()['inventory']['shell'], 0)
        self.assertEqual((self.state()['cat_profiles']['orange']['level'],
                          self.state()['cat_profiles']['orange']['growth'],
                          self.state()['cat_profiles']['orange']['intimacy']), (3, 10, 10))

    def test_old_level_three_profile_does_not_gain_evolution(self):
        self.seed.update(schema_version=3, collection=['orange'],
                         cat_profiles={'orange': {'growth': 20, 'level': 3}})
        self.write(self.seed)
        cat = self.state()['collection'][0]
        self.assertFalse(cat['evolution_unlocked'])
        self.assertEqual(cat['form'], 'normal')
        self.assertEqual(cat['current_image'], '/static/assets/cats/orange.png')

    def test_explicit_legacy_evolution_and_collected_calico_are_preserved(self):
        self.seed.update(schema_version=3, collection=['orange', 'calico'],
                         cat_profiles={
                             'orange': {'growth': 50, 'level': 3, 'evolution_unlocked': True, 'form': 'evolved'},
                             'calico': {'growth': 0, 'level': 1},
                         })
        self.write(self.seed)
        state = self.state()
        orange = next(cat for cat in state['collection'] if cat['id'] == 'orange')
        self.assertTrue(orange['evolution_unlocked'])
        self.assertEqual(orange['form'], 'evolved')
        self.assertEqual(orange['current_image'], orange['evolution_image'])
        self.assertIn('calico', [cat['id'] for cat in state['collection'] if cat['collected']])

    def test_all_six_evolution_assets_are_served_from_normalized_pair(self):
        from PIL import Image
        self.seed['collection'] = [cat['id'] for cat in game.CAT_POOL]
        self.seed['cat_profiles'] = {
            cat['id']: {'growth': 0, 'level': 3, 'evolution_unlocked': False, 'form': 'normal'}
            for cat in game.CAT_POOL
        }
        self.seed['inventory']['flower'] = 6
        self.seed['inventory']['shell'] = 6
        self.write(self.seed)
        for cat in game.CAT_POOL:
            response = self.post('/api/cats/evolve', cat_id=cat['id'])
            self.assertEqual(response.status_code, 200)
            current = next(item for item in response.json['collection'] if item['id'] == cat['id'])
            self.assertIn('/normalized/', current['evolution_image'])
            for key in ('evolution_image', 'evolution_walk_image'):
                asset = current[key]
                result = self.client.get(asset)
                self.assertEqual(result.status_code, 200)
                result.close()
            idle_path = ROOT / current['evolution_image'].lstrip('/')
            walk_path = ROOT / current['evolution_walk_image'].lstrip('/')
            with Image.open(idle_path) as idle, Image.open(walk_path) as walking:
                self.assertEqual(idle.getchannel('A').getbbox()[1::2],
                                 walking.getchannel('A').getbbox()[1::2])
                self.assertEqual(idle.getchannel('A').getbbox()[3], walking.getchannel('A').getbbox()[3])
        self.assertEqual(self.state()['inventory']['flower'], 0)
        self.assertEqual(self.state()['inventory']['shell'], 0)

    def test_concurrent_evolution_spends_flowers_once(self):
        self.seed['cat_profiles'] = {'orange': {'growth': 0, 'level': 3}}
        self.seed['inventory']['flower'] = 1
        self.seed['inventory']['shell'] = 1
        self.write(self.seed)
        def evolve(_):
            with game.app.test_client() as client:
                return client.post('/api/cats/evolve', json={'cat_id': 'orange'}).status_code
        with ThreadPoolExecutor(max_workers=8) as executor:
            statuses = list(executor.map(evolve, range(16)))
        self.assertEqual(statuses.count(200), 1)
        self.assertEqual(statuses.count(400), 15)
        self.assertEqual(self.state()['inventory']['flower'], 0)
        self.assertEqual(self.state()['inventory']['shell'], 0)

    def test_cat_silhouette_derivatives_are_solid_monochrome_pngs(self):
        from PIL import Image
        for cat_id in ('orange', 'tuxedo', 'gray', 'calico', 'siamese', 'star'):
            path = ROOT / 'static' / 'assets' / 'cats' / 'silhouettes' / f'{cat_id}.png'
            with self.subTest(cat=cat_id), Image.open(path) as image:
                image.load()
                self.assertEqual(image.mode, 'RGBA')
                self.assertEqual(image.size, (2752, 1536))
                self.assertEqual(image.getchannel('R').getextrema(), (124, 124))
                self.assertEqual(image.getchannel('G').getextrema(), (124, 124))
                self.assertEqual(image.getchannel('B').getextrema(), (124, 124))
                alpha = image.getchannel('A')
                self.assertEqual(alpha.getextrema()[1], 255)
                self.assertGreater(alpha.histogram()[255], 900_000)
            response = self.client.get(f'/static/assets/cats/silhouettes/{cat_id}.png')
            self.assertEqual(response.status_code, 200)
            response.close()

    def test_custom_cursor_derivatives_are_transparent_64_pixel_pngs(self):
        from PIL import Image
        for name in ('pet_hand_64.png', 'cat_wand_64.png'):
            path = ROOT / 'static' / 'assets' / 'ui' / 'cursors' / name
            with Image.open(path) as cursor:
                cursor.load()
                self.assertEqual(cursor.size, (64, 64))
                self.assertEqual(cursor.mode, 'RGBA')
                self.assertIsNotNone(cursor.getchannel('A').getbbox())
            response = self.client.get('/static/assets/ui/cursors/' + name)
            self.assertEqual(response.status_code, 200)
            response.close()

    def test_minigame_box_assets_exist_and_are_transparent_pngs(self):
        from PIL import Image
        for name in ('box.png', 'box_open.png'):
            path = ROOT / 'static' / 'assets' / 'ui' / name
            self.assertTrue(path.is_file(), name)
            with Image.open(path) as img:
                img.load()
                self.assertEqual(img.mode, 'RGBA')
                self.assertIsNotNone(img.getchannel('A').getbbox())
            response = self.client.get('/static/assets/ui/' + name)
            self.assertEqual(response.status_code, 200)
            response.close()

    def test_rps_rewards_only_pay_coins_and_intimacy_when_won_or_drawn(self):
        initial = self.state()
        with patch.object(game.random, 'choice', return_value='scissors'):
            win = self.post('/api/cats/minigame', cat_id='orange', game='rps', choice='rock')
        self.assertEqual(win.status_code, 200)
        self.assertEqual(win.json['coins'], initial['coins'] + 10)
        self.assertEqual(win.json['growth'], initial['growth'])
        self.assertEqual(win.json['cat_profiles']['orange']['intimacy'], 2)
        self.assertEqual(win.json['minigame_result']['item'], None)

        with patch.object(game.random, 'choice', return_value='rock'):
            draw = self.post('/api/cats/minigame', cat_id='orange', game='rps', choice='rock')
        self.assertEqual(draw.status_code, 200)
        self.assertEqual(draw.json['coins'], win.json['coins'])
        self.assertEqual(draw.json['growth'], win.json['growth'])
        self.assertEqual(draw.json['cat_profiles']['orange']['intimacy'], 3)

        with patch.object(game.random, 'choice', return_value='rock'):
            lose = self.post('/api/cats/minigame', cat_id='orange', game='rps', choice='scissors')
        self.assertEqual(lose.status_code, 200)
        self.assertEqual(lose.json['coins'], draw.json['coins'])
        self.assertEqual(lose.json['growth'], draw.json['growth'])
        self.assertEqual(lose.json['cat_profiles']['orange']['intimacy'], 3)
        self.assertIn('可惜輸了，這次沒有獲得獎勵～', lose.json['minigame_result']['message'])

    def test_treasure_box_has_one_in_three_item_chance_and_no_empty_reward(self):
        initial = self.state()
        with patch.object(game.random, 'random', return_value=0.2), \
                patch.object(game.random, 'choice', return_value='shell') as choose_item:
            found = self.post('/api/cats/minigame', cat_id='orange', game='treasure', choice=0)
        self.assertEqual(found.status_code, 200)
        self.assertEqual(found.json['inventory']['shell'], initial['inventory']['shell'] + 1)
        self.assertEqual(found.json['coins'], initial['coins'])
        self.assertEqual(found.json['growth'], initial['growth'])
        self.assertEqual(found.json['cat_profiles']['orange']['intimacy'], 0)
        self.assertEqual(found.json['minigame_result']['message'], '恭喜在紙箱裡發現了【貝殼】x1！')
        choose_item.assert_called_once_with(tuple(ITEMS))

        with patch.object(game.random, 'random', return_value=0.9):
            empty = self.post('/api/cats/minigame', cat_id='orange', game='treasure', choice=1)
        self.assertEqual(empty.status_code, 200)
        self.assertEqual(empty.json['inventory'], found.json['inventory'])
        self.assertEqual(empty.json['coins'], found.json['coins'])
        self.assertEqual(empty.json['growth'], found.json['growth'])
        self.assertEqual(empty.json['cat_profiles']['orange']['intimacy'], 0)
        self.assertEqual(empty.json['minigame_result']['item'], None)
        self.assertEqual(empty.json['minigame_result']['message'], '打開紙箱一看⋯⋯裡面空空如也，什麼都沒有！')

    def test_rps_intimacy_reward_is_capped_at_ten(self):
        self.state()
        data = self.read()
        data['cat_profiles']['orange']['intimacy'] = 9
        self.write(data)

        with patch.object(game.random, 'choice', return_value='scissors'):
            win = self.post('/api/cats/minigame', cat_id='orange', game='rps', choice='rock')

        self.assertEqual(win.status_code, 200)
        self.assertEqual(win.json['cat_profiles']['orange']['intimacy'], 10)
        self.assertEqual(win.json['minigame_result']['intimacy'], 1)

    def test_minigame_daily_limits_independent_and_cross_day_reset(self):
        initial = self.state()
        self.assertEqual(initial['minigame_daily'], {
            'date': '2026-11-23',
            'rps_count': 0,
            'box_count': 0,
            'limit': 3,
            'rps_remaining': 3,
            'box_remaining': 3,
        })

        for i in range(3):
            res = self.post('/api/cats/minigame', cat_id='orange', game='rps', choice='rock')
            self.assertEqual(res.status_code, 200)
            self.assertEqual(res.json['minigame_daily']['rps_count'], i + 1)
            self.assertEqual(res.json['minigame_daily']['rps_remaining'], 2 - i)
            self.assertEqual(res.json['minigame_daily']['box_count'], 0)
            self.assertEqual(res.json['minigame_daily']['box_remaining'], 3)

        coins_before = self.state()['coins']
        blocked_rps = self.post('/api/cats/minigame', cat_id='orange', game='rps', choice='paper')
        self.assertEqual(blocked_rps.status_code, 400)
        self.assertEqual(blocked_rps.json['error'], '今日遊玩次數已用完，明天再來玩吧！')
        self.assertEqual(self.state()['coins'], coins_before)

        for i in range(3):
            res = self.post('/api/cats/minigame', cat_id='orange', game='treasure', choice=i)
            self.assertEqual(res.status_code, 200)
            self.assertEqual(res.json['minigame_daily']['box_count'], i + 1)
            self.assertEqual(res.json['minigame_daily']['box_remaining'], 2 - i)

        coins_before = self.state()['coins']
        blocked_box = self.post('/api/cats/minigame', cat_id='orange', game='treasure', choice=0)
        self.assertEqual(blocked_box.status_code, 400)
        self.assertEqual(blocked_box.json['error'], '今日遊玩次數已用完，明天再來玩吧！')
        self.assertEqual(self.state()['coins'], coins_before)

        self.clock += timedelta(days=1)
        reset_state = self.state()
        self.assertEqual(reset_state['minigame_daily'], {
            'date': '2026-11-24',
            'rps_count': 0,
            'box_count': 0,
            'limit': 3,
            'rps_remaining': 3,
            'box_remaining': 3,
        })
        saved = self.read()
        self.assertEqual(saved['minigame_daily'], {
            'date': '2026-11-24',
            'rps_count': 0,
            'box_count': 0,
        })
        self.assertEqual(self.post('/api/cats/minigame', cat_id='orange', game='rps', choice='scissors').status_code, 200)
        self.assertEqual(self.post('/api/cats/minigame', cat_id='orange', game='treasure', choice=1).status_code, 200)


if __name__ == '__main__':
    unittest.main()
