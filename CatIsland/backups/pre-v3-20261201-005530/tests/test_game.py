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
from game_catalog import ITEMS, LOCATIONS, SHOP_ITEMS, location_for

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
        self.clock += timedelta(seconds=60)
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
        self.assertEqual([x['id'] for x in state['shop']], ['fish', 'yarn', 'can'])
        for item in state['shop'] + state['friendship_rewards']:
            self.assertEqual(item['image'], state['items'][item['id']]['image'])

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
        self.assertEqual(state['cat_profiles']['orange'], {'growth': 50, 'level': 2})
        self.assertEqual(state['cat_profiles']['gray'], {'growth': 0, 'level': 1})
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
        self.assertEqual(state['cat_profiles']['orange'], {'growth': 0, 'level': 2})
        self.assertEqual(state['collection'][0]['growth_stage']['scale'], 1.1)
        self.assertEqual(game.growth_stage_info(5)['scale'], 1.24)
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

    def test_all_six_destinations_equal_choice_pool(self):
        self.assertEqual(len(LOCATIONS), 6)
        self.assertTrue({'棉花糖海灘', '貝殼小鎮', '月光森林'}.issubset({x['name'] for x in LOCATIONS.values()}))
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
            self.assertEqual(state['inventory']['flower'], 1)
            seen.add(state['last_travel_result']['coins'])
        self.assertEqual(seen, {5, 10, 15, 20})

    def test_travel_timer_original_duration(self):
        state = self.start()
        self.assertEqual(state['remaining'], 60)
        self.clock += timedelta(seconds=59)
        self.assertIsNotNone(self.state()['travel'])
        self.clock += timedelta(seconds=1)
        self.assertIsNone(self.state()['travel'])

    def test_new_collection_initializes_profile(self):
        self.start()
        with patch.object(game.random, 'random', return_value=.99):
            state = self.finish()
        self.assertTrue(state['last_travel_result']['is_new'])
        self.assertEqual(state['last_travel_result']['encounter_cat_id'], 'star')
        self.assertEqual(state['cat_profiles']['star'], {'growth': 0, 'level': 1})

    def test_rarity_thresholds_and_yarn_bonus_preserved(self):
        for roll, expected in ((.0, '普通'), (.699, '普通'), (.70, '稀有'), (.949, '稀有'), (.95, '傳說')):
            self.write(self.seed)
            self.start()
            with patch.object(game.random, 'random', return_value=roll):
                state = self.finish()
            cat_id = state['last_travel_result']['encounter_cat_id']
            self.assertEqual(next(cat for cat in game.CAT_POOL if cat['id'] == cat_id)['rarity'], expected)
        self.write(self.seed)
        self.start(bait='yarn')
        with patch.object(game.random, 'random', side_effect=[.1, .17]):
            state = self.finish()
        cat_id = state['last_travel_result']['encounter_cat_id']
        self.assertEqual(next(cat for cat in game.CAT_POOL if cat['id'] == cat_id)['rarity'], '稀有')

    def test_repeat_encounter_friendship_and_materials(self):
        self.start()
        with patch.object(game.random, 'random', return_value=.1), patch.object(game.random, 'choice', side_effect=lambda xs: xs[0]):
            state = self.finish()
        self.assertFalse(state['last_travel_result']['is_new'])
        self.assertEqual(state['friendship_points'], 1)
        self.assertEqual(state['inventory']['flower'], 1)
        self.assertEqual(state['last_travel_result']['rewards'], {'fish': 1, 'flower': 1})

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
        self.assertEqual(self.state()['inventory']['flower'], 1)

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
        self.assertEqual(state['remaining'], 60)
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
        self.assertEqual(migrated['cat_profiles']['orange'], {'growth': legacy['growth'], 'level': legacy['level']})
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


if __name__ == '__main__':
    unittest.main()
