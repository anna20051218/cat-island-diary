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
          for (const img of root.querySelectorAll('img')) {
            img.loading = 'eager';
            await img.decode();
          }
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

    def test_postcards_all_five_images_moonlight_and_unknown(self):
        self.data['postcards'] = [{'place': place['name'], 'cat_name': '橘橘', 'date': '2026/11/22 10:00', 'message': '原來的回憶', 'new_cat': False} for place in LOCATIONS.values()]
        self.data['postcards'].append({'place': '小小未知島', 'cat_name': '灰灰', 'date': '2026/11/21', 'message': '舊回憶', 'new_cat': True})
        self.write(self.data)
        self.refresh()
        self.panel('postcards')
        expect(self.page.locator('.postcard')).to_have_count(7)
        expect(self.page.locator('.postcard .location-image')).to_have_count(5)
        expect(self.page.locator('.postcard .location-fallback')).to_have_count(2)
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
                         cat_profiles={'orange': {'growth': 0, 'level': 5}, 'gray': {'growth': 0, 'level': 2}, 'tuxedo': {'growth': 0, 'level': 1}})
        self.write(self.data)
        self.refresh()
        self.assertEqual(self.page.locator('.cat-actor').count(), 3)
        for cat, stage in (('orange', 'legend'), ('gray', 'adult'), ('tuxedo', 'kitten')):
            expect(self.page.locator(f'[data-cat-id="{cat}"] .cat-sprite')).to_have_attribute('data-stage', stage)
        self.assertEqual(self.page.locator('.cat-actor').first.locator('img').evaluate('(el) => getComputedStyle(el).animationName'), 'cat-breathe')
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
        expect(other.locator('#checkin-today')).to_be_disabled()
        self.assertEqual(self.read()['coins'], 220)
        self.assertEqual(self.read()['inventory']['can'], 6)
        other.close()

    def test_no_broken_chinese_or_missing_local_assets(self):
        for file in ('app.py', 'game_catalog.py', 'static/app.js', 'templates/index.html'):
            self.assertNotIn('???', (ROOT / file).read_text(encoding='utf-8'))
        for name in ('care', 'travel', 'collection', 'shop', 'postcards', 'backpack'):
            self.panel(name)
            self.wait_images()
            self.assertNotIn('???', self.page.locator(f'#panel-{name}').inner_text())
        for image in [item['image'] for item in ITEMS.values()] + [place['image'] for place in LOCATIONS.values() if place['image']]:
            response = self.context.request.get(self.url + image)
            self.assertEqual(response.status, 200)


if __name__ == '__main__':
    unittest.main()
