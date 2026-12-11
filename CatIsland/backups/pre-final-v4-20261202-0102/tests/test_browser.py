"""啟動真正的 Flask HTTP 伺服器與 Chromium；只使用暫存存檔與可控時間。"""
import copy
from datetime import datetime, timedelta, timezone
import hashlib
import json
import logging
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from playwright.sync_api import sync_playwright, expect
from werkzeug.serving import make_server

import app as game
from game_catalog import ITEMS, LOCATIONS
from save_storage import save_lock, atomic_save

ROOT = Path(__file__).resolve().parents[1]
ARTIFACTS = ROOT / 'artifacts'


class BrowserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        ARTIFACTS.mkdir(exist_ok=True)
        cls.production_hash = hashlib.sha256((ROOT / 'save_data.json').read_bytes()).hexdigest()
        cls.temp = tempfile.TemporaryDirectory()
        cls.path = Path(cls.temp.name) / 'browser-save.json'
        game.app.config.update(TESTING=True, SAVE_FILE=cls.path)
        cls.clock = datetime(2026, 11, 23, 4, tzinfo=timezone.utc)
        cls.clock_patch = patch.object(game, 'now_utc', side_effect=lambda: cls.clock)
        cls.clock_patch.start()
        logging.getLogger('werkzeug').setLevel(logging.ERROR)
        cls.server = make_server('127.0.0.1', 0, game.app, threaded=True)
        cls.url = f'http://127.0.0.1:{cls.server.server_port}'
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.playwright = sync_playwright().start()
        cls.browser = cls.playwright.chromium.launch()

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.playwright.stop()
        cls.server.shutdown()
        cls.thread.join(5)
        cls.clock_patch.stop()
        game.app.config.pop('SAVE_FILE', None)
        cls.temp.cleanup()
        assert hashlib.sha256((ROOT / 'save_data.json').read_bytes()).hexdigest() == cls.production_hash

    def setUp(self):
        type(self).clock = datetime(2026, 11, 23, 4, tzinfo=timezone.utc)
        self.data = game.default_save()
        self.data.update(coins=200, collection=['orange', 'gray', 'tuxedo'],
                         active_cats=['orange', 'gray', 'tuxedo'], friendship_points=5)
        self.data['inventory'].update(fish=10, can=5, flower=5, yarn=3, shell=2)
        self.write(self.data)
        self.context = self.browser.new_context(viewport={'width': 1440, 'height': 900})
        # 原專案使用 Google Fonts；本機驗收以系統字型完成，避免外部網路干擾。
        self.context.route('https://fonts.googleapis.com/**', lambda route: route.fulfill(status=200, content_type='text/css', body=''))
        self.errors = []
        self.bad_responses = []
        self.page = self.context.new_page()
        self.page.on('pageerror', lambda error: self.errors.append(str(error)))
        self.page.on('console', lambda msg: self.errors.append(msg.text) if msg.type == 'error' else None)
        self.page.on('response', lambda response: self.bad_responses.append((response.status, response.url)) if response.status >= 400 else None)
        self.open()

    def tearDown(self):
        errors, responses = self.errors[:], self.bad_responses[:]
        self.context.close()
        self.assertEqual(errors, [], '瀏覽器 Console 或 JavaScript 錯誤')
        self.assertEqual(responses, [], 'HTTP 失敗回應')

    def write(self, data):
        with save_lock(self.path):
            atomic_save(self.path, data)

    def read(self):
        with save_lock(self.path):
            return json.loads(self.path.read_text(encoding='utf-8'))

    def open(self):
        self.page.goto(self.url)
        self.page.wait_for_function('currentState !== null')

    def panel(self, name):
        self.page.locator(f'[data-panel="{name}"]').click()
        expect(self.page.locator(f'#panel-{name}')).to_be_visible()

    def refresh(self):
        self.page.evaluate('refresh()')

    def wait_images(self, scope='.game-layout'):
        self.page.locator(scope).evaluate("""async root => {
          const sources = [...root.querySelectorAll('img')]
            .map(img => img.currentSrc || img.src)
            .filter(Boolean);
          await Promise.all(sources.map(src => {
            const probe = new Image();
            probe.src = src;
            return probe.decode();
          }));
        }""")

    def test_checkin_stamp_button_and_reload(self):
        self.page.locator('#checkin-btn').click()
        expect(self.page.locator('#panel-checkin')).to_be_visible()
        expect(self.page.locator('.checkin-day')).to_have_count(7)
        expect(self.page.locator('.paw-stamp')).to_have_count(0)
        self.page.locator('#checkin-today').click()
        expect(self.page.locator('#checkin-today')).to_be_disabled()
        expect(self.page.locator('.paw-stamp')).to_have_count(1)
        self.assertEqual(self.page.locator('.paw-stamp').get_attribute('fill'), 'none')
        self.assertEqual(self.page.locator('.paw-stamp path').evaluate('(el) => getComputedStyle(el).fill'), 'none')
        expect(self.page.locator('#checkin-progress')).to_have_text('1 / 7')
        self.assertEqual(self.read()['coins'], 220)
        self.page.locator('.paw-stamp').evaluate('async el => { await Promise.all(el.getAnimations().map(a => a.finished)); }')
        self.page.screenshot(path=str(ARTIFACTS / 'desktop-checkin.png'))
        self.open()
        self.page.locator('#checkin-btn').click()
        expect(self.page.locator('.paw-stamp')).to_have_count(1)
        expect(self.page.locator('#checkin-today')).to_be_disabled()

    def test_seventh_day_displays_actual_weekly_reward(self):
        for offset in range(6):
            type(self).clock = datetime(2026, 11, 23 + offset, 4, tzinfo=timezone.utc)
            response = self.context.request.post(self.url + '/api/checkin', data={})
            self.assertEqual(response.status, 200)
        type(self).clock += timedelta(days=1)
        self.refresh()
        self.page.locator('#checkin-btn').click()
        self.page.locator('#checkin-today').click()
        expect(self.page.locator('#checkin-progress')).to_have_text('7 / 7')
        reward = self.read()['checkin_week']['weekly_reward']
        self.assertIn(reward['item_id'], ('fish', 'yarn', 'can'))
        expect(self.page.locator('#weekly-reward')).to_contain_text('已領取')
        expect(self.page.locator('#weekly-reward img')).to_have_attribute('src', ITEMS[reward['item_id']]['image'])
        self.page.locator('.stamp-in .paw-stamp').evaluate('async el => { await Promise.all(el.getAnimations().map(a => a.finished)); }')
        self.page.screenshot(path=str(ARTIFACTS / 'desktop-weekly-reward.png'))

    def test_care_switch_feed_only_selected_and_room_unchanged(self):
        self.panel('care')
        self.page.locator('[data-care-cat="gray"]').click()
        expect(self.page.locator('#cat-name')).to_have_text('灰灰')
        expect(self.page.locator('[data-care-cat="gray"]')).to_have_attribute('aria-pressed', 'true')
        expect(self.page.locator('#care-avatar image')).to_have_attribute('href', '/static/assets/cats/gray.png')
        self.page.locator('[data-feed="can"]').click()
        expect(self.page.locator('#growth-text')).to_have_text('25 / 50')
        self.assertEqual(self.read()['cat_profiles']['orange']['growth'], 0)
        self.assertEqual(self.read()['active_cats'], ['orange', 'gray', 'tuxedo'])
        self.assertEqual(self.page.locator('.cat-actor.just-fed').evaluate_all('(els) => els.map(el => el.dataset.catId)'), ['gray'])
        self.assertNotRegex(self.page.locator('#panel-care').inner_text(), '配件|皇冠|領巾|小星星')
        self.assertEqual(self.page.locator('[data-care-cat="star"]').count(), 0)
        self.page.screenshot(path=str(ARTIFACTS / 'desktop-care.png'))
        self.open()
        self.panel('care')
        expect(self.page.locator('#cat-name')).to_have_text('灰灰')
        expect(self.page.locator('#growth-text')).to_have_text('25 / 50')

    def test_travel_live_timer_latest_result_and_reload(self):
        self.panel('travel')
        expect(self.page.locator('#latest-travel-result')).to_contain_text('第一次回家')
        self.page.locator('#travel-cat-select').select_option('gray')
        self.page.locator('#travel-button').click()
        expect(self.page.locator('#travel-button')).to_be_disabled()
        expect(self.page.locator('#travel-status')).to_contain_text('灰灰')
        self.assertEqual(self.page.locator('.cat-actor[data-cat-id="gray"]').count(), 0)
        self.panel('care')
        self.page.locator('[data-care-cat="gray"]').click()
        expect(self.page.locator('[data-feed="fish"]')).to_be_disabled()
        expect(self.page.locator('#care-status')).to_contain_text('旅行中')
        type(self).clock += timedelta(seconds=60)
        # 等前端原有三秒輪詢，證明旅行完成會自動更新。
        expect(self.page.locator('[data-feed="fish"]')).to_be_enabled(timeout=8000)
        self.panel('travel')
        expect(self.page.locator('#latest-travel-result')).to_contain_text('出發夥伴：灰灰')
        result = copy.deepcopy(self.read()['last_travel_result'])
        expect(self.page.locator('#latest-travel-result')).to_contain_text(f"金幣 ＋{result['coins']}")
        self.assertIn(result['coins'], (5, 10, 15, 20))
        self.page.screenshot(path=str(ARTIFACTS / 'desktop-travel-result.png'))
        self.open()
        self.panel('travel')
        expect(self.page.locator('#latest-travel-result')).to_contain_text(f"金幣 ＋{result['coins']}")
        self.page.locator('#travel-button').click()
        expect(self.page.locator('#travel-button')).to_be_disabled()
        self.assertEqual(self.read()['last_travel_result'], result)

    def test_item_images_shop_backpack_care_and_travel(self):
        self.panel('shop')
        expect(self.page.locator('#shop-grid [data-item-id="flower"]')).to_have_count(0)
        for item in ('fish', 'yarn', 'can'):
            expect(self.page.locator(f'#shop-grid [data-item-id="{item}"] img')).to_have_attribute('src', ITEMS[item]['image'])
        self.page.locator('[data-buy="fish"]').click()
        expect(self.page.locator('#coins')).to_have_text('190')
        self.page.locator('[data-redeem="yarn"]').click()
        expect(self.page.locator('#resource-friendship')).to_have_text('3')
        self.panel('backpack')
        for item in ITEMS.values():
            expect(self.page.locator(f'#inventory-grid [data-item-id="{item["id"]}"] img')).to_have_attribute('src', item['image'])
        self.wait_images()
        self.page.screenshot(path=str(ARTIFACTS / 'desktop-backpack.png'))
        self.panel('care')
        for item in ('fish', 'can'):
            expect(self.page.locator(f'#panel-care [data-item-id="{item}"] img')).to_have_attribute('src', ITEMS[item]['image'])
        self.panel('travel')
        for item in ('fish', 'yarn'):
            expect(self.page.locator(f'#panel-travel .choice [data-item-id="{item}"] img')).to_have_attribute('src', ITEMS[item]['image'])

    def test_postcards_five_destination_images_and_unknown(self):
        self.data['postcards'] = [{'place': place['name'], 'cat_name': '橘橘', 'date': '2026/11/22 10:00', 'message': '原來的回憶', 'new_cat': False} for place in LOCATIONS.values()]
        self.data['postcards'].append({'place': '小小未知島', 'cat_name': '灰灰', 'date': '2026/11/21', 'message': '舊回憶', 'new_cat': True})
        self.write(self.data)
        self.refresh()
        self.panel('postcards')
        expect(self.page.locator('.postcard')).to_have_count(6)
        expect(self.page.locator('.postcard .location-image')).to_have_count(5)
        expect(self.page.locator('.postcard .location-fallback')).to_have_count(1)
        self.wait_images()
        for index, place in enumerate(LOCATIONS.values()):
            if place['image']:
                expect(self.page.locator('.postcard').nth(index).locator('.location-image')).to_have_attribute('src', place['image'])
        self.page.screenshot(path=str(ARTIFACTS / 'desktop-postcards.png'))
        self.assertEqual(self.read()['postcards'], self.data['postcards'])

    def test_six_head_portraits_are_cropped_and_match(self):
        self.data['collection'] = [cat['id'] for cat in game.CAT_POOL]
        self.write(self.data)
        self.refresh()
        self.panel('care')
        expect(self.page.locator('.care-choice')).to_have_count(6)
        for cat in game.CAT_POOL:
            avatar = self.page.locator(f'[data-care-cat="{cat["id"]}"] svg')
            self.assertLess(int(avatar.get_attribute('viewBox').split()[2]), 1000)
            expect(avatar.locator('image')).to_have_attribute('href', f'/static/assets/cats/{cat["id"]}.png')
        self.page.screenshot(path=str(ARTIFACTS / 'six-cat-heads.png'))

    def test_room_animation_and_individual_growth_scales(self):
        self.data.update(schema_version=2, selected_care_cat='orange',
                         cat_profiles={'orange': {'growth': 0, 'level': 5}, 'gray': {'growth': 0, 'level': 3}, 'tuxedo': {'growth': 0, 'level': 1}})
        self.write(self.data)
        self.refresh()
        self.assertEqual(self.page.locator('.cat-actor').count(), 3)
        for cat, stage in (('orange', 'adult'), ('gray', 'adult'), ('tuxedo', 'kitten')):
            expect(self.page.locator(f'[data-cat-id="{cat}"] .cat-sprite')).to_have_attribute('data-stage', stage)
        expect(self.page.locator('[data-cat-id="orange"] .cat-image')).to_have_attribute('src', '/static/assets/cats/orange.png')
        self.assertEqual(len(set(self.page.locator('.cat-actor').evaluate_all('(els) => els.map(el => getComputedStyle(el).width)'))), 1)
        animation = self.page.locator('.cat-actor').first.locator('img').evaluate('(el) => getComputedStyle(el).animationName')
        self.assertIn(animation, ('cat-waddle', 'cat-breathe'))
        self.page.wait_for_function("document.querySelector('.cat-actor[data-pose=walk]') !== null", timeout=7000)
        self.page.screenshot(path=str(ARTIFACTS / 'desktop-room.png'))

    def test_mobile_portrait_and_landscape_panels_operable(self):
        for width, height in ((390, 844), (320, 568), (844, 390)):
            with self.subTest(viewport=(width, height)):
                self.page.set_viewport_size({'width': width, 'height': height})
                for name in ('care', 'travel', 'collection', 'shop', 'postcards', 'backpack'):
                    self.panel(name)
                    panel = self.page.locator(f'#panel-{name}')
                    self.assertFalse(panel.evaluate('(el) => el.scrollWidth > el.clientWidth + 1'), name)
                    panel_box = panel.bounding_box()
                    self.assertGreaterEqual(panel_box['x'], 0)
                    self.assertLessEqual(panel_box['x'] + panel_box['width'], width + 1)
                    self.assertGreaterEqual(panel_box['y'], 0)
                    self.assertLessEqual(panel_box['y'] + panel_box['height'], height + 1)
                self.page.locator('#checkin-btn').click()
                expect(self.page.locator('#panel-checkin')).to_be_visible()
                self.assertFalse(self.page.locator('#panel-checkin').evaluate('(el) => el.scrollWidth > el.clientWidth + 1'))
                self.page.locator('#checkin-today').scroll_into_view_if_needed()
                self.page.screenshot(path=str(ARTIFACTS / f'mobile-{width}x{height}.png'))
                self.page.locator('#panel-checkin [data-close]').click()
                expect(self.page.locator('#panel-checkin')).to_be_hidden()
                self.assertFalse(self.page.evaluate('document.documentElement.scrollWidth > innerWidth'))

    def test_multiple_tabs_only_one_daily_reward(self):
        other = self.context.new_page()
        other.goto(self.url)
        other.wait_for_function('currentState !== null')
        self.page.locator('#checkin-btn').click()
        other.locator('#checkin-btn').click()
        self.page.locator('#checkin-today').click()
        expect(self.page.locator('#checkin-today')).to_be_disabled()
        # 另一分頁先同步後再操作，不會獲得第二份。
        other.evaluate('refresh()')
        other.wait_for_function('currentState.checkin.checked_today')
        expect(other.locator('#checkin-today')).to_be_disabled()
        self.assertEqual(self.read()['coins'], 220)
        self.assertEqual(self.read()['inventory']['can'], 6)
        other.close()

    def test_initial_selection_reset_and_v3_assets(self):
        fresh = game.fresh_save()
        fresh['schema_version'] = 3
        self.write(fresh)
        self.open()
        expect(self.page.locator('#initial-modal')).to_be_visible()
        expect(self.page.locator('.initial-cat-card')).to_have_count(2)
        self.page.screenshot(path=str(ARTIFACTS / 'initial-selection-v3.png'))
        self.assertEqual(self.context.request.post(self.url + '/api/initial/select', data=json.dumps({'cat_id': 'calico'}),
                                                   headers={'Content-Type': 'application/json'}).status, 400)
        self.page.locator('[data-initial-cat="orange"]').click()
        expect(self.page.locator('#initial-modal')).to_be_hidden()
        self.assertEqual(self.read()['collection'], ['orange'])
        self.page.locator('#reset-game-btn').click()
        expect(self.page.locator('#reset-modal')).to_be_visible()
        self.page.locator('#reset-cancel').click()
        expect(self.page.locator('#reset-modal')).to_be_hidden()
        self.assertEqual(self.read()['collection'], ['orange'])
        self.page.locator('#reset-game-btn').click()
        self.page.locator('#reset-confirm').click()
        expect(self.page.locator('#initial-modal')).to_be_visible()
        self.assertEqual(self.read()['collection'], [])
        paths = [
            '/static/assets/audio/bgm.mp3','/static/assets/audio/meow_kitten.mp3','/static/assets/audio/meow_adult.mp3','/static/assets/audio/purr.mp3',
            '/static/assets/logo/logo_icon.png','/static/assets/logo/logo_title.png','/static/assets/ui/pet_hand.png','/static/assets/ui/cat_wand.png',
            '/static/assets/scenes/room_bedroom.jpg','/static/assets/scenes/room_garden.jpg'
        ]
        for path in paths:
            self.assertEqual(self.context.request.get(self.url + path).status, 200)

    def test_scene_evolution_interaction_and_daily_task_ui(self):
        self.data['cat_profiles'] = {}
        self.data['cat_profiles']['orange'] = {'growth': 20, 'level': 5, 'intimacy': 70,
                                               'evolution_unlocked': False, 'form': 'normal'}
        self.write(self.data)
        self.refresh()
        self.page.locator('[data-scene="garden"]').click()
        expect(self.page.locator('.room-illustration')).to_have_attribute('src', '/static/assets/scenes/room_garden.jpg')
        self.page.screenshot(path=str(ARTIFACTS / 'scene-evolution-v3.png'))
        self.panel('collection')
        self.data['inventory']['flower'] = 10
        self.write(self.data)
        self.refresh()
        expect(self.page.locator('[data-evolve="orange"]')).to_be_visible()
        self.page.locator('[data-evolve="orange"]').click()
        expect(self.page.locator('#evolution-modal')).to_be_visible()
        expect(self.page.locator('#evolution-description')).to_contain_text('小花 10 朵')
        with self.page.expect_response(lambda response: response.url.endswith('/api/cats/evolve')) as response:
            self.page.locator('#evolution-confirm').click()
        self.assertEqual(response.value.status, 200, response.value.text())
        self.page.wait_for_function("currentState.cat_profiles.orange.evolution_unlocked")
        self.assertEqual(self.read()['inventory']['flower'], 0,
                         self.page.evaluate('JSON.stringify({flowers: currentState.inventory.flower, profile: currentState.cat_profiles.orange, error: document.querySelector("#toast").textContent})'))
        expect(self.page.locator('[data-form="orange"]')).to_be_visible()
        self.page.locator('[data-scene="living_room"]').click()
        expect(self.page.locator('[data-cat-id="orange"] .cat-image')).to_have_attribute('src', '/static/assets/cats/normalized/orange_evo_normalized.png')
        self.page.locator('[data-form="orange"]').click()
        expect(self.page.locator('[data-form="orange"]')).to_be_visible()
        expect(self.page.locator('[data-mode="normal"]')).to_have_count(0)
        self.panel('daily')
        expect(self.page.locator('#daily-task-grid .daily-task')).to_have_count(4)

    def test_collection_select_levels_and_exclusive_per_cat_modes(self):
        self.data['cat_profiles'] = {
            'orange': {'growth': 0, 'level': 1},
            'gray': {'growth': 0, 'level': 3},
            'tuxedo': {'growth': 0, 'level': 2},
        }
        self.write(self.data)
        self.refresh()
        self.panel('collection')
        orange = self.page.locator('.cat-card').filter(has_text='橘橘')
        expect(orange.locator('.cat-level-badge')).to_have_text('Lv. 1')
        expect(orange.locator('[data-scene-select]')).to_have_count(1)
        expect(orange.locator('[data-cat-toggle]')).to_have_count(0)
        self.page.locator('#panel-collection [data-close]').click()
        self.assertEqual(self.page.evaluate("currentState.collection.find(cat => cat.id === 'orange').level"), 1)
        self.page.locator('[data-mode="wand"]').click()
        self.page.mouse.move(900, 600)
        cursor = self.page.locator('.custom-pointer')
        expect(cursor).to_be_visible()
        self.assertTrue(cursor.get_attribute('src').endswith('/cat_wand_64.png'))
        self.assertEqual(cursor.evaluate('(el) => el.naturalWidth'), 64)
        position = cursor.bounding_box()
        self.assertAlmostEqual(position['x'], 892, delta=2)
        self.assertAlmostEqual(position['y'], 592, delta=2)
        self.page.mouse.move(150, 500)
        position = cursor.bounding_box()
        self.assertAlmostEqual(position['x'], 142, delta=2)
        self.assertAlmostEqual(position['y'], 492, delta=2)
        self.page.screenshot(path=str(ARTIFACTS / 'custom-cursor-desktop.png'))
        self.assertEqual(self.page.locator('[data-mode="wand"]').evaluate('(el) => getComputedStyle(el).cursor'), 'pointer')
        self.assertEqual(self.page.locator('.room-illustration').evaluate('(el) => getComputedStyle(el).cursor'), 'auto')
        self.assertEqual(self.page.locator('.cat-actor img').first.evaluate('(el) => getComputedStyle(el).cursor'), 'none')
        self.assertEqual(cursor.evaluate('(el) => getComputedStyle(el).pointerEvents'), 'none')
        expect(self.page.locator('#cat-stage')).to_have_class('cat-stage custom-cursor-active')
        orange_box = self.page.locator('.cat-actor[data-cat-id="orange"]').bounding_box()
        self.page.mouse.click(orange_box['x'] + orange_box['width'] / 2,
                              orange_box['y'] + orange_box['height'] / 2)
        expect(self.page.locator('#toast')).to_contain_text('Lv.3')
        self.assertEqual(self.read()['daily_interactions']['cats']['orange']['wand']['count'], 0)
        self.page.locator('[data-mode="pet"]').click()
        expect(self.page.locator('[data-mode="pet"]')).to_have_attribute('aria-pressed', 'true')
        expect(self.page.locator('[data-mode="wand"]')).to_have_attribute('aria-pressed', 'false')
        self.page.mouse.move(700, 400)
        expect(cursor).to_be_visible()
        self.assertTrue(cursor.get_attribute('src').endswith('/pet_hand_64.png'))
        self.page.locator('[data-mode="pet"]').click()
        expect(cursor).to_be_hidden()
        expect(self.page.locator('[data-mode="pet"]')).to_have_attribute('aria-pressed', 'false')
        self.page.locator('[data-mode="pet"]').click()
        self.page.mouse.move(700, 400)
        expect(cursor).to_be_visible()
        self.assertTrue(cursor.get_attribute('src').endswith('/pet_hand_64.png'))
        self.page.locator('#music-toggle').click()
        expect(self.page.locator('#music-toggle')).to_have_attribute('aria-pressed', 'false')
        self.page.locator('.cat-actor[data-cat-id="orange"]').dispatch_event('click')
        expect(self.page.locator('#toast')).to_contain_text('撫摸成功')
        self.assertEqual(self.read()['daily_interactions']['cats']['orange']['pet']['count'], 1,
                         self.page.evaluate('JSON.stringify({mode: interactionMode, state: currentState.daily_interactions})'))
        self.page.locator('[data-scene="garden"]').click()
        self.assertEqual(self.page.locator('[data-scene="garden"]').get_attribute('aria-pressed'), 'true')
        self.page.locator('[data-mode="wand"]').click()
        expect(self.page.locator('[data-mode="wand"]')).to_have_attribute('aria-pressed', 'true')
        expect(self.page.locator('[data-mode="pet"]')).to_have_attribute('aria-pressed', 'false')
        self.page.locator('[data-scene="living_room"]').click()
        self.assertEqual(self.page.locator('[data-scene="living_room"]').get_attribute('aria-pressed'), 'true')
        self.page.locator('.cat-actor[data-cat-id="gray"]').dispatch_event('click')
        expect(self.page.locator('#toast')).to_contain_text('逗貓棒成功')
        self.assertEqual(self.read()['daily_interactions']['cats']['gray']['wand']['count'], 1)

    def test_stage_scoped_cursor_free_mode_switching_and_unlocked_controls(self):
        self.data['cat_profiles'] = {
            'orange': {'growth': 0, 'level': 1},
            'gray': {'growth': 0, 'level': 3},
            'tuxedo': {'growth': 0, 'level': 2},
        }
        self.data['scene_assignments'] = {
            'orange': 'garden', 'gray': 'garden', 'tuxedo': 'living_room',
        }
        self.write(self.data)
        self.refresh()
        self.page.locator('[data-scene="garden"]').click()
        cursor = self.page.locator('.custom-pointer')
        self.assertEqual(cursor.count(), 0)
        self.page.locator('[data-mode="pet"]').click()
        self.assertEqual(self.page.locator('[data-mode="pet"]').get_attribute('aria-pressed'), 'true')
        self.page.mouse.move(700, 400)
        expect(cursor).to_be_visible()
        self.assertTrue(cursor.get_attribute('src').endswith('/pet_hand_64.png'))
        self.assertEqual(self.page.locator('#cat-stage').evaluate('(el) => getComputedStyle(el).cursor'), 'none')
        self.page.screenshot(path=str(ARTIFACTS / 'cursor-pet-on-stage.png'))
        self.page.locator('.cat-actor[data-cat-id="orange"]').dispatch_event('click')
        expect(self.page.locator('#toast')).to_contain_text('撫摸成功')
        self.assertEqual(self.read()['daily_interactions']['cats']['orange']['pet']['count'], 1)

        self.page.locator('[data-mode="wand"]').click()
        expect(self.page.locator('[data-mode="wand"]')).to_have_attribute('aria-pressed', 'true')
        self.page.mouse.move(700, 400)
        expect(cursor).to_be_visible()
        self.assertTrue(cursor.get_attribute('src').endswith('/cat_wand_64.png'))
        self.page.screenshot(path=str(ARTIFACTS / 'cursor-wand-on-stage.png'))
        self.page.locator('.cat-actor[data-cat-id="orange"]').dispatch_event('click')
        expect(self.page.locator('#toast')).to_contain_text('Lv.3')
        self.assertEqual(self.read()['daily_interactions']['cats']['orange']['wand']['count'], 0)
        gray_box = self.page.locator('.cat-actor[data-cat-id="gray"]').bounding_box()
        self.page.mouse.click(gray_box['x'] + gray_box['width'] / 2,
                              gray_box['y'] + gray_box['height'] / 2)
        expect(self.page.locator('#toast')).to_contain_text('逗貓棒成功')
        self.assertEqual(self.read()['daily_interactions']['cats']['gray']['wand']['count'], 1)

        transitions = ['pet', 'wand'] * 5
        for mode in transitions:
            button = self.page.locator(f'[data-mode="{mode}"]')
            button.click()
            expect(button).to_have_attribute('aria-pressed', 'true')
            other = 'wand' if mode == 'pet' else 'pet'
            expect(self.page.locator(f'[data-mode="{other}"]')).to_have_attribute('aria-pressed', 'false')
            self.page.mouse.move(700, 400)
            expect(cursor).to_be_visible()
            expected = 'pet_hand_64.png' if mode == 'pet' else 'cat_wand_64.png'
            self.assertTrue(cursor.get_attribute('src').endswith(expected))
            self.assertEqual(self.page.locator('.custom-pointer').count(), 1)
            button.hover()
            expect(cursor).to_be_hidden()
            self.assertEqual(button.evaluate('(el) => getComputedStyle(el).cursor'), 'pointer')
        self.page.locator('[data-mode="wand"]').click()
        expect(self.page.locator('[data-mode="wand"]')).to_have_attribute('aria-pressed', 'false')

        self.page.locator('[data-mode="wand"]').click()
        self.page.mouse.move(700, 400)
        expect(cursor).to_be_visible()
        for panel_name in ('care', 'travel', 'collection', 'shop', 'postcards', 'backpack', 'daily'):
            self.page.locator(f'[data-panel="{panel_name}"]').click()
            expect(self.page.locator(f'#panel-{panel_name}')).to_be_visible()
            expect(cursor).to_be_hidden()
            self.assertEqual(self.page.locator(f'[data-panel="{panel_name}"]').evaluate('(el) => getComputedStyle(el).cursor'), 'pointer')
            self.page.locator('[data-panel="home"]').click()
            expect(self.page.locator(f'#panel-{panel_name}')).to_be_hidden()
            self.assertEqual(self.page.locator('[data-mode="wand"]').get_attribute('aria-pressed'), 'true')
        self.page.locator('#checkin-btn').click()
        expect(self.page.locator('#panel-checkin')).to_be_visible()
        expect(cursor).to_be_hidden()
        self.page.locator('[data-panel="home"]').click()
        self.page.screenshot(path=str(ARTIFACTS / 'cursor-normal-on-menu.png'))
        self.assertEqual(self.page.locator('[data-mode="wand"]').get_attribute('aria-pressed'), 'true')
        self.page.mouse.move(700, 400)
        expect(cursor).to_be_visible()
        self.assertTrue(cursor.get_attribute('src').endswith('/cat_wand_64.png'))

        for scene in ('living_room', 'bedroom', 'garden', 'living_room', 'garden'):
            self.page.locator(f'[data-scene="{scene}"]').click()
            self.assertEqual(self.page.locator(f'[data-scene="{scene}"]').get_attribute('aria-pressed'), 'true')
            self.assertEqual(self.page.locator('[data-mode="wand"]').get_attribute('aria-pressed'), 'true')
        expect(self.page.locator('#garden-walk-btn')).to_be_visible()
        self.page.locator('#garden-walk-btn').click()
        expect(self.page.locator('#toast')).to_contain_text('散步')

        self.page.locator('#reset-game-btn').click()
        expect(self.page.locator('#reset-modal')).to_be_visible()
        expect(cursor).to_be_hidden()
        self.page.screenshot(path=str(ARTIFACTS / 'cursor-hidden-with-modal.png'))
        self.page.locator('#reset-cancel').click()
        self.page.mouse.move(700, 400)
        expect(cursor).to_be_visible()
        self.page.mouse.move(-5, -5)
        expect(cursor).to_be_hidden()

        before = self.read()['daily_interactions']['cats']['orange']['pet']['count']
        world = self.page.locator('.world').bounding_box()
        self.page.mouse.click(world['x'] + world['width'] * .5, world['y'] + world['height'] * .35)
        self.assertEqual(self.read()['daily_interactions']['cats']['orange']['pet']['count'], before)
        self.assertEqual(self.page.locator('.custom-pointer').count(), 1)

    def test_scene_changes_keep_independent_cat_walkers_running(self):
        self.data['collection'] = ['orange', 'gray', 'tuxedo', 'calico', 'siamese', 'star']
        self.data['active_cats'] = ['orange', 'tuxedo']
        self.data['scene_assignments'] = {
            'orange': 'living_room', 'tuxedo': 'living_room',
            'gray': 'bedroom', 'calico': 'bedroom',
            'siamese': 'garden', 'star': 'garden',
        }
        self.data['cat_profiles'] = {
            cat_id: {'growth': 0, 'level': 3, 'evolution_unlocked': False, 'form': 'normal'}
            for cat_id in self.data['collection']
        }
        self.write(self.data)
        self.refresh()
        initial_loop_count = self.page.evaluate('window.__movementLoopStartCount')
        coordinate_log = []
        for scene, cat_ids in (
            ('living_room', {'orange', 'tuxedo'}),
            ('bedroom', {'gray', 'calico'}),
            ('garden', {'siamese', 'star'}),
            ('living_room', {'orange', 'tuxedo'}),
            ('garden', {'siamese', 'star'}),
        ):
            self.page.locator(f'[data-scene="{scene}"]').click()
            actors = self.page.locator('.cat-actor')
            self.assertEqual(set(actors.evaluate_all('(els) => els.map(el => el.dataset.catId)')), cat_ids)
            before = actors.evaluate_all('(els) => els.map(el => Number.parseFloat(el.style.left))')
            self.page.wait_for_timeout(1500)
            after = actors.evaluate_all('(els) => els.map(el => Number.parseFloat(el.style.left))')
            self.assertTrue(all(abs(a - b) > .05 for a, b in zip(before, after)), (scene, before, after))
            coordinate_log.append({'scene': scene, 'cat_ids': sorted(cat_ids), 'before_percent': before, 'after_percent': after})
            if scene == 'garden':
                self.assertTrue(all(position <= 50 for position in after))
            self.assertEqual(self.page.evaluate('window.__movementLoopStartCount'), initial_loop_count)
        (ARTIFACTS / 'scene-coordinate-verification.json').write_text(
            json.dumps(coordinate_log, ensure_ascii=False, indent=2), encoding='utf-8')
        self.page.screenshot(path=str(ARTIFACTS / 'scene-walking-desktop.png'))

    def test_title_logo_preserves_aspect_ratio_and_scales_on_mobile(self):
        logo = self.page.locator('.caption-logo')
        natural = logo.evaluate('(el) => ({width: el.naturalWidth, height: el.naturalHeight})')
        self.assertEqual((natural['width'], natural['height']), (2752, 1536))
        desktop = logo.bounding_box()
        self.assertGreaterEqual(desktop['width'], 160)
        self.assertAlmostEqual(desktop['height'] / desktop['width'], 1536 / 2752, delta=.02)
        self.page.set_viewport_size({'width': 390, 'height': 844})
        mobile = logo.bounding_box()
        self.assertGreaterEqual(mobile['width'], 100)
        self.assertLess(mobile['width'], desktop['width'])
        self.assertAlmostEqual(mobile['height'] / mobile['width'], 1536 / 2752, delta=.02)
        self.page.screenshot(path=str(ARTIFACTS / 'logo-mobile.png'))

    def test_locked_silhouette_has_no_question_mark_overlay_and_collection_scene_label(self):
        self.panel('collection')
        locked = self.page.locator('.cat-card.locked').first
        expect(locked.locator('.cat-avatar .cat-silhouette')).to_be_visible()
        expect(locked.locator('.cat-avatar span')).to_have_count(0)
        expect(locked.locator('h3')).to_have_text('？？？')
        expect(self.page.locator('.scene-assign span').first).to_have_text('移動貓咪')
        for text in ('在花園散步', '在客廳散步', '在房間休息'):
            self.assertNotIn(text, self.page.locator('#panel-collection').inner_text())

    def test_mobile_touch_interaction_does_not_show_mouse_overlay(self):
        mobile = self.browser.new_context(
            viewport={'width': 390, 'height': 844}, is_mobile=True, has_touch=True
        )
        try:
            page = mobile.new_page()
            page.goto(self.url)
            page.wait_for_function('currentState !== null')
            button = page.locator('[data-mode="pet"]')
            box = button.bounding_box()
            page.touchscreen.tap(box['x'] + box['width'] / 2, box['y'] + box['height'] / 2)
            self.assertEqual(page.locator('html').get_attribute('data-cursor-mode'), 'pet')
            self.assertFalse(page.locator('.custom-pointer').evaluate('(el) => el.classList.contains("is-visible")'))
            page.screenshot(path=str(ARTIFACTS / 'mobile-touch-mode.png'))
        finally:
            mobile.close()

    def test_no_broken_chinese_or_missing_local_assets(self):
        for file in ('app.py', 'game_catalog.py', 'static/app.js', 'templates/index.html'):
            text = (ROOT / file).read_text(encoding='utf-8')
            self.assertTrue(text)
        for name in ('care', 'travel', 'collection', 'shop', 'postcards', 'backpack'):
            self.panel(name)
            self.wait_images()
            if name != 'collection':
                self.assertNotIn('???', self.page.locator(f'#panel-{name}').inner_text())
        locked = self.page.locator('.cat-card.locked')
        expect(locked).to_have_count(3)
        expect(locked.locator('h3')).to_have_text(['？？？', '？？？', '？？？'])
        self.assertIn('grayscale(1)', locked.locator('.cat-silhouette').first.evaluate('(el) => getComputedStyle(el).filter'))
        collection_text = self.page.locator('#panel-collection').inner_text()
        for hidden_name in ('花花', '可可', '星星'):
            self.assertNotIn(hidden_name, collection_text)
        for image in [item['image'] for item in ITEMS.values()] + [place['image'] for place in LOCATIONS.values() if place['image']]:
            response = self.context.request.get(self.url + image)
            self.assertEqual(response.status, 200)


if __name__ == '__main__':
    unittest.main()
