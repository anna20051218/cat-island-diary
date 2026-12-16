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
        cls.player_id = 'browser-test'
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
        self.path = type(self).path.parent / 'saves' / f'{type(self).player_id}.json'
        self.data = game.default_save()
        self.data.update(coins=200, collection=['orange', 'gray', 'tuxedo'],
                         active_cats=['orange', 'gray', 'tuxedo'], friendship_points=5)
        self.data['inventory'].update(fish=10, can=5, flower=5, yarn=3, shell=2)
        self.write(self.data)
        context_options = {'viewport': {'width': 1440, 'height': 900}}
        if self._testMethodName == 'test_scene_animation_full_acceptance_v4':
            video_dir = ARTIFACTS / 'scene-animation-after-v4'
            video_dir.mkdir(parents=True, exist_ok=True)
            context_options['record_video_dir'] = str(video_dir)
        if self._testMethodName in (
            'test_mobile_hud_controls_fit_and_respond_to_touch',
            'test_mobile_navigation_popups_and_cat_bounds',
            'test_mobile_weekly_checkin_hud_and_fixed_audio_labels',
            'test_mobile_dragging_interaction_buttons_onto_cats',
            'test_mobile_minigame_three_columns_and_floating_panel_close',
        ):
            context_options.update(is_mobile=True, has_touch=True)
        if self._testMethodName == 'test_mobile_hud_controls_fit_and_respond_to_touch':
            context_options['viewport'] = {'width': 320, 'height': 568}
        if self._testMethodName == 'test_mobile_dragging_interaction_buttons_onto_cats':
            context_options['viewport'] = {'width': 375, 'height': 844}
        self.context = self.browser.new_context(**context_options)
        self.context.add_init_script(
            "if (location.origin !== 'null') localStorage.setItem('cat_island_player_id', 'browser-test');"
        )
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
            response = self.context.request.post(
                self.url + '/api/checkin', data={},
                headers={'X-Player-Id': type(self).player_id},
            )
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

    def test_interaction_toast_and_growth_evolution_hint(self):
        self.data['selected_care_cat'] = 'orange'
        self.data['cat_profiles'] = {
            'orange': {'growth': 0, 'level': 2, 'intimacy': 8,
                       'evolution_unlocked': False, 'form': 'normal'},
        }
        self.write(self.data)
        self.refresh()
        self.panel('care')
        hint = self.page.locator('#growth-evolution-hint')
        expect(hint).to_be_hidden()

        self.page.locator('[data-mode="pet"]').click()
        actor = self.page.locator('.cat-actor[data-cat-id="orange"]')
        with patch.object(game.random, 'choice', return_value=2):
            actor.click()
            expect(self.page.locator('#toast')).to_contain_text('親密度 +2')
        expect(self.page.locator('#intimacy-value')).to_have_text('10 / 10 親密度')

        self.data['cat_profiles']['orange']['level'] = 3
        self.data['cat_profiles']['orange']['intimacy'] = 10
        self.write(self.data)
        self.refresh()
        expect(hint).to_be_visible()
        expect(hint).to_have_text('已達成貓階段，可前往圖鑑進行進化！')

        self.data['cat_profiles']['orange']['evolution_unlocked'] = True
        self.data['cat_profiles']['orange']['form'] = 'evolved'
        self.write(self.data)
        self.refresh()
        expect(hint).to_have_text('已解鎖進化形態，可前往圖鑑切換外觀！')

        self.data['cat_profiles']['orange']['intimacy'] = 10
        self.write(self.data)
        self.open()
        self.panel('care')
        self.page.locator('[data-mode="pet"]').click()
        actor = self.page.locator('.cat-actor[data-cat-id="orange"]')
        with patch.object(game.random, 'choice', return_value=2):
            actor.click()
            expect(self.page.locator('#toast')).to_contain_text('親密度已滿 10/10')

    def test_travel_live_timer_latest_result_and_reload(self):
        if self.page.locator('#initial-modal').is_visible():
            self.page.locator('[data-initial-cat="orange"]').click()
            expect(self.page.locator('#initial-modal')).to_be_hidden()

        self.panel('travel')
        expect(self.page.locator('#latest-travel-result')).to_contain_text('第一次回家')
        self.page.locator('#travel-button').click()
        expect(self.page.locator('#travel-button')).to_be_disabled()
        expect(self.page.locator('#travel-status')).to_have_text('旅行剩餘 10 秒')
        self.assertEqual(self.page.locator('.cat-actor[data-cat-id="orange"]').count(), 0)
        self.panel('care')
        self.page.locator('[data-care-cat="orange"]').click()
        expect(self.page.locator('[data-feed="fish"]')).to_be_disabled()
        expect(self.page.locator('#care-status')).to_contain_text('旅行中')
        type(self).clock += timedelta(seconds=game.TRAVEL_SECONDS - 1)
        expect(self.page.locator('#travel-status')).to_have_text('旅行剩餘 1 秒', timeout=4000)
        type(self).clock += timedelta(seconds=1)
        # 等前端輪詢，證明十秒後旅行完成會自動更新。
        expect(self.page.locator('[data-feed="fish"]')).to_be_enabled(timeout=8000)
        self.panel('travel')
        expect(self.page.locator('#latest-travel-result')).to_contain_text('出發夥伴：橘橘')
        expect(self.page.locator('#travel-status')).to_have_text('旅行時間為 10 秒')
        result = self.page.evaluate('currentState.last_travel_result')
        expect(self.page.locator('#latest-travel-result')).to_contain_text(f"金幣 ＋{result['coins']}")
        self.assertIn(result['coins'], (5, 10, 15, 20))
        self.page.screenshot(path=str(ARTIFACTS / 'desktop-travel-result.png'))
        self.open()
        self.panel('travel')
        expect(self.page.locator('#latest-travel-result')).to_contain_text(f"金幣 ＋{result['coins']}")
        self.page.locator('#travel-button').click()
        expect(self.page.locator('#travel-button')).to_be_disabled()
        self.assertEqual(self.page.evaluate('currentState.last_travel_result'), result)

    def test_beach_shell_is_saved_and_displayed_in_travel_result(self):
        destination = LOCATIONS['marshmallow_beach']
        self.panel('travel')
        with patch.object(game.random, 'choice', return_value=destination):
            self.page.locator('#travel-button').click()
            self.page.wait_for_function('currentState.travel !== null')
        with patch.object(game.random, 'random', return_value=.25):
            type(self).clock += timedelta(seconds=game.TRAVEL_SECONDS)
            self.refresh()
            self.page.wait_for_function('currentState.travel === null')
        expect(self.page.locator('#latest-travel-result .travel-rewards')).to_contain_text('貝殼 ×1')
        self.assertEqual(self.read()['inventory']['shell'], self.data['inventory']['shell'] + 1)
        self.page.locator('[data-panel="backpack"]').click()
        expect(self.page.locator('#panel-backpack')).to_contain_text('貝殼')
        expect(self.page.locator('#panel-backpack')).to_contain_text('3')
        before = self.read()['inventory']['shell']
        self.refresh()
        self.assertEqual(self.read()['inventory']['shell'], before)
        self.page.screenshot(path=str(ARTIFACTS / 'travel-shell-result-v4.png'))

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
        cards = self.page.locator('.initial-cat-card').evaluate_all(
            '(els) => els.map(el => { const r = el.getBoundingClientRect(); return {x:r.x,width:r.width}; })')
        self.assertAlmostEqual(cards[0]['width'], cards[1]['width'], delta=1)
        grid = self.page.locator('.initial-cat-grid').bounding_box()
        modal = self.page.locator('#initial-modal .choice-modal').bounding_box()
        self.assertAlmostEqual(grid['x'] + grid['width'] / 2,
                               modal['x'] + modal['width'] / 2, delta=2)
        self.assertEqual(self.page.locator('.initial-cat-grid').evaluate(
            '(el) => getComputedStyle(el).gridTemplateColumns.split(" ").length'), 2)
        self.page.screenshot(path=str(ARTIFACTS / 'initial-selection-v4-desktop.png'))
        self.page.set_viewport_size({'width': 390, 'height': 844})
        mobile_cards = self.page.locator('.initial-cat-card').evaluate_all(
            '(els) => els.map(el => { const r = el.getBoundingClientRect(); return {x:r.x,width:r.width}; })')
        mobile_grid = self.page.locator('.initial-cat-grid').bounding_box()
        mobile_modal = self.page.locator('#initial-modal .choice-modal').bounding_box()
        self.assertAlmostEqual(mobile_cards[0]['width'], mobile_cards[1]['width'], delta=1)
        self.assertAlmostEqual(mobile_grid['x'] + mobile_grid['width'] / 2,
                               mobile_modal['x'] + mobile_modal['width'] / 2, delta=2)
        self.assertEqual(self.page.locator('.initial-cat-grid').evaluate(
            '(el) => getComputedStyle(el).gridTemplateColumns.split(" ").length'), 2)
        self.page.screenshot(path=str(ARTIFACTS / 'initial-selection-v4-mobile.png'))
        self.page.set_viewport_size({'width': 1440, 'height': 900})
        self.assertEqual(self.context.request.post(self.url + '/api/initial/select', data=json.dumps({'cat_id': 'calico'}),
                                                   headers={'Content-Type': 'application/json'}).status, 400)
        self.page.locator('[data-initial-cat="orange"]').click()
        expect(self.page.locator('#initial-modal')).to_be_hidden()
        self.assertEqual(self.read()['collection'], ['orange'])
        logo = self.page.locator('.caption-logo').bounding_box()
        reset = self.page.locator('#reset-game-btn').bounding_box()
        self.assertGreaterEqual(reset['y'], logo['y'] + logo['height'])
        self.assertEqual(self.page.locator('#reset-game-btn').evaluate(
            '(el) => getComputedStyle(el).position'), 'static')
        self.page.screenshot(path=str(ARTIFACTS / 'reset-layout-v4-desktop.png'))
        self.page.set_viewport_size({'width': 390, 'height': 844})
        mobile_logo = self.page.locator('.caption-logo').bounding_box()
        mobile_reset = self.page.locator('#reset-game-btn').bounding_box()
        self.assertGreaterEqual(mobile_reset['y'], mobile_logo['y'] + mobile_logo['height'])
        self.assertEqual(self.page.locator('#reset-game-btn').evaluate(
            '(el) => getComputedStyle(el).position'), 'static')
        self.page.screenshot(path=str(ARTIFACTS / 'reset-layout-v4-mobile.png'))
        self.page.set_viewport_size({'width': 1440, 'height': 900})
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
        self.data['inventory']['flower'] = 1
        self.data['inventory']['shell'] = 1
        self.write(self.data)
        self.refresh()
        expect(self.page.locator('[data-evolve="orange"]')).to_be_visible()
        self.page.locator('[data-evolve="orange"]').click()
        expect(self.page.locator('#evolution-modal')).to_be_visible()
        expect(self.page.locator('#evolution-description')).to_contain_text('等級需求：Lv.3')
        expect(self.page.locator('#evolution-description')).to_contain_text('小花：1／1')
        expect(self.page.locator('#evolution-description')).to_contain_text('貝殼：1／1')
        self.assertEqual(self.page.locator('[data-evolve="orange"]').inner_text(), '進化')
        with self.page.expect_response(lambda response: response.url.endswith('/api/cats/evolve')) as response:
            self.page.locator('#evolution-confirm').click()
        self.assertEqual(response.value.status, 200, response.value.text())
        self.page.wait_for_function("currentState.cat_profiles.orange.evolution_unlocked")
        self.assertEqual(self.read()['inventory']['flower'], 0)
        self.assertEqual(self.read()['inventory']['shell'], 0,
                         self.page.evaluate('JSON.stringify({shells: currentState.inventory.shell, profile: currentState.cat_profiles.orange, error: document.querySelector("#toast").textContent})'))
        expect(self.page.locator('[data-form="orange"]')).to_be_visible()
        self.page.locator('[data-scene="living_room"]').click()
        expect(self.page.locator('[data-cat-id="orange"] .cat-image')).to_have_attribute('src', '/static/assets/cats/normalized/orange_evo_normalized.png')
        self.page.locator('[data-form="orange"]').click()
        expect(self.page.locator('[data-form="orange"]')).to_be_visible()
        expect(self.page.locator('[data-mode="normal"]')).to_have_count(0)
        self.panel('daily')
        expect(self.page.locator('#daily-task-grid .daily-task')).to_have_count(4)
        illustrations = self.page.locator('#daily-task-grid .task-illustration')
        self.assertEqual(illustrations.evaluate_all('(images) => images.map(image => image.getAttribute("src"))'), [
            '/static/assets/tasks/task_petting.png',
            '/static/assets/tasks/task_feeding.png',
            '/static/assets/tasks/task_garden.png',
            '/static/assets/tasks/task_play.png',
        ])
        self.assertTrue(illustrations.evaluate_all('(images) => images.every(image => image.complete && image.naturalWidth > 0)'))
        self.assertEqual(self.page.locator('#daily-task-grid .daily-task').first.evaluate(
            '(card) => getComputedStyle(card).display'), 'flex')

    def test_wand_daily_task_is_unlocked_at_level_one(self):
        self.data['cat_profiles'] = {'orange': {'growth': 0, 'level': 1, 'intimacy': 0}}
        self.write(self.data)
        self.refresh()
        self.panel('daily')

        task = self.page.locator('[data-task="wand"]')
        expect(task).to_be_visible()
        self.assertNotIn('locked', task.get_attribute('class').split())
        expect(task.locator('[data-task-claim="wand"]')).to_have_text('進度 0 / 2')
        self.assertEqual(task.evaluate('(card) => getComputedStyle(card).opacity'), '1')

    def test_mobile_hud_controls_fit_and_respond_to_touch(self):
        def tap(selector):
            self.page.locator(selector).tap()

        self.page.set_viewport_size({'width': 320, 'height': 568})
        if self.page.locator('#initial-modal').is_visible():
            tap('[data-initial-cat="orange"]')
            expect(self.page.locator('#initial-modal')).to_be_hidden()
        boxes = self.page.evaluate("""() => {
          const selectors = ['.scene-caption', '.resource-hud', '.scene-toolbar',
            '.interaction-toolbar', '.audio-controls', '.minigame-entry-btn', '.side-rail'];
          const boxes = Object.fromEntries(selectors.map(selector => {
            const rect = document.querySelector(selector).getBoundingClientRect();
            return [selector, {x: rect.x, y: rect.y, right: rect.right, bottom: rect.bottom,
              width: rect.width, height: rect.height}];
          }));
          const stage = document.querySelector('#cat-stage').getBoundingClientRect();
          boxes.stage = {x: stage.x, y: stage.y, width: stage.width, height: stage.height};
          boxes.bounds = sceneMovementBounds(currentState.collection[0].scene, stage);
          boxes.cats = [...document.querySelectorAll('.cat-actor')].map(cat => {
            const rect = cat.getBoundingClientRect();
            return {id: cat.dataset.catId, x: rect.x, y: rect.y, right: rect.right, bottom: rect.bottom,
              style: cat.style.cssText, motion: catMotionStates.get(cat.dataset.catId)};
          });
          return boxes;
        }""")
        for selector in ('.scene-caption', '.resource-hud', '.scene-toolbar',
                         '.interaction-toolbar', '.audio-controls', '.minigame-entry-btn'):
            self.assertGreaterEqual(boxes[selector]['x'], 0, selector)
            self.assertLessEqual(boxes[selector]['right'], 320, selector)
        self.assertAlmostEqual(boxes['.scene-caption']['y'], boxes['.resource-hud']['y'], delta=2)
        self.assertFalse(
            boxes['.scene-caption']['x'] < boxes['.resource-hud']['right'] and
            boxes['.resource-hud']['x'] < boxes['.scene-caption']['right'])
        self.assertGreaterEqual(boxes['.scene-toolbar']['y'], boxes['.minigame-entry-btn']['bottom'])
        self.assertLess(boxes['.audio-controls']['bottom'], boxes['.side-rail']['y'])
        controls = [boxes[selector] for selector in
                    ('.scene-toolbar', '.interaction-toolbar', '.audio-controls')]
        for index, control_box in enumerate(controls):
            for other_box in controls[index + 1:]:
                self.assertFalse(
                    control_box['x'] < other_box['right'] and other_box['x'] < control_box['right'] and
                    control_box['y'] < other_box['bottom'] and other_box['y'] < control_box['bottom'])
            for cat_box in boxes['cats']:
                self.assertFalse(
                    control_box['x'] < cat_box['right'] and cat_box['x'] < control_box['right'] and
                    control_box['y'] < cat_box['bottom'] and cat_box['y'] < control_box['bottom'],
                    (control_box, cat_box, boxes['stage'], boxes['bounds']))
        for cat_box in boxes['cats']:
            self.assertLessEqual(cat_box['bottom'], boxes['.interaction-toolbar']['y'] - 10,
                                 (cat_box, boxes['.interaction-toolbar'], boxes['stage']))

        tap('[data-scene="garden"]')
        expect(self.page.locator('[data-scene="garden"]')).to_have_attribute('aria-pressed', 'true')
        tap('[data-mode="wand"]')
        expect(self.page.locator('[data-mode="wand"]')).to_have_attribute('aria-pressed', 'true')
        tap('#music-toggle')
        expect(self.page.locator('#music-toggle')).to_have_attribute('aria-pressed', 'false')
        tap('#sound-toggle')
        expect(self.page.locator('#sound-toggle')).to_have_attribute('aria-pressed', 'false')
        tap('#checkin-btn')
        expect(self.page.locator('#panel-checkin')).to_be_visible()
        tap('#panel-checkin [data-close]')
        expect(self.page.locator('#panel-checkin')).to_be_hidden()
        tap('#minigame-btn')
        expect(self.page.locator('#panel-minigame')).to_be_visible()

    def test_mobile_navigation_popups_and_cat_bounds(self):
        self.data['collection'] = ['orange']
        self.data['active_cats'] = ['orange']
        self.data['scene_assignments'] = {'orange': 'living_room'}
        self.data['cat_profiles'] = {'orange': {'growth': 0, 'level': 1}}
        self.write(self.data)
        self.refresh()
        if self.page.locator('#initial-modal').is_visible():
            self.page.locator('[data-initial-cat="orange"]').click()
            expect(self.page.locator('#initial-modal')).to_be_hidden()

        menu = self.page.locator('.side-menu .menu-button')
        expect(menu).to_have_count(8)
        self.assertEqual(menu.locator('span').all_text_contents(),
                         ['小屋', '照顧', '旅行', '圖鑑', '商店', '明信片', '背包', '小目標'])

        self.page.set_viewport_size({'width': 1280, 'height': 720})
        rail_box = self.page.locator('.side-rail').bounding_box()
        world_box = self.page.locator('.world').bounding_box()
        self.assertEqual(rail_box['x'], 0)
        self.assertEqual(rail_box['width'], 94)
        self.assertEqual(rail_box['height'], 720)
        self.assertAlmostEqual(world_box['x'], rail_box['x'] + rail_box['width'])
        self.assertEqual(world_box['height'], 720)
        desktop_boxes = [button.bounding_box() for button in menu.all()]
        self.assertTrue(all(rail_box['y'] <= box['y'] and
                            box['y'] + box['height'] <= rail_box['y'] + rail_box['height']
                            for box in desktop_boxes))
        desktop_actor = self.page.locator('.cat-actor').first.bounding_box()
        desktop_control_top = self.page.locator(
            '.audio-controls, .scene-toolbar, .interaction-toolbar').evaluate_all(
                '(els) => Math.min(...els.map(el => el.getBoundingClientRect().top))')
        self.assertLessEqual(desktop_actor['y'] + desktop_actor['height'],
                             desktop_control_top - 10)
        self.assertLessEqual(max(box['width'] for box in desktop_boxes) -
                             min(box['width'] for box in desktop_boxes), 1)
        expect(self.page.locator('[data-panel="home"]')).to_be_visible()
        self.page.locator('[data-panel="care"]').click()
        expect(self.page.locator('#panel-care')).to_be_visible()
        self.page.locator('[data-panel="home"]').click()
        expect(self.page.locator('#panel-care')).to_be_hidden()
        expect(self.page.locator('[data-panel="home"]')).to_have_attribute('aria-pressed', 'true')

        self.assertEqual(self.page.locator('.scene-toolbar').evaluate(
            '(el) => getComputedStyle(el).bottom'), '18px')
        self.assertEqual(self.page.locator('.interaction-toolbar').evaluate(
            '(el) => getComputedStyle(el).bottom'), '18px')
        self.assertEqual(self.page.locator('.audio-controls').evaluate(
            '(el) => getComputedStyle(el).bottom'), '18px')

        for width in (375, 390):
            self.page.set_viewport_size({'width': width, 'height': 844})
            mobile_menu = self.page.locator('.side-menu .menu-button:visible')
            expect(mobile_menu).to_have_count(7)
            self.assertEqual(mobile_menu.locator('span').all_text_contents(),
                             ['照顧', '旅行', '圖鑑', '商店', '明信片', '背包', '小目標'])
            button_boxes = [button.bounding_box() for button in mobile_menu.all()]
            self.assertTrue(all(box['x'] >= 0 and box['x'] + box['width'] <= width
                                for box in button_boxes), (width, button_boxes))
            self.assertLessEqual(max(box['width'] for box in button_boxes) -
                                 min(box['width'] for box in button_boxes), 1)
            self.assertTrue(all(button.evaluate(
                '(el) => getComputedStyle(el.querySelector("span")).whiteSpace') == 'nowrap'
                for button in mobile_menu.all()))
            self.assertFalse(self.page.evaluate('document.documentElement.scrollWidth > innerWidth'))

            for name in ('care', 'travel', 'collection', 'shop', 'postcards', 'backpack', 'daily'):
                self.page.locator(f'[data-panel="{name}"]').tap()
                panel = self.page.locator(f'#panel-{name}')
                expect(panel).to_be_visible()
                self.assertFalse(panel.evaluate('(el) => el.scrollWidth > el.clientWidth + 1'), name)
                self.assertGreaterEqual(panel.bounding_box()['x'], 0, name)
                self.assertLessEqual(panel.bounding_box()['x'] + panel.bounding_box()['width'], width, name)
                if name in ('collection', 'shop'):
                    grid = panel.locator('.collection-grid') if name == 'collection' else panel.locator('#shop-grid')
                    self.assertEqual(len(grid.evaluate('(el) => getComputedStyle(el).gridTemplateColumns.split(" ")')), 3)
                    for card in panel.locator('.cat-card, .shop-card').all():
                        self.assertFalse(card.evaluate(
                            '(el) => [...el.querySelectorAll("button")].some(button => button.scrollWidth > button.clientWidth + 1)'))
                if name == 'daily':
                    grid = panel.locator('.daily-task-grid')
                    self.assertEqual(len(grid.evaluate('(el) => getComputedStyle(el).gridTemplateColumns.split(" ")')), 2)
                    self.assertEqual(panel.locator('.daily-task').first.evaluate(
                        '(el) => getComputedStyle(el).flexDirection'), 'column-reverse')
            self.assertFalse(self.page.evaluate('document.documentElement.scrollWidth > innerWidth'))

            for scene in ('living_room', 'bedroom', 'garden'):
                self.page.evaluate("""async scene => {
                  const state = await api('/api/cats/scene', {cat_id: 'orange', scene});
                  render(state);
                }""", scene)
                self.page.wait_for_function(
                    f"currentState.scene_assignments.orange === '{scene}'")
                self.page.locator(f'[data-scene="{scene}"]').tap()
                expect(self.page.locator(f'[data-scene="{scene}"]')).to_have_attribute('aria-pressed', 'true')
                actors = self.page.locator('.cat-actor')
                expect(actors).to_have_count(1)
                actor_box = actors.first.bounding_box()
                stage_box = self.page.locator('#cat-stage').bounding_box()
                toolbar_box = self.page.locator('.interaction-toolbar').bounding_box()
                rail_box = self.page.locator('.side-rail').bounding_box()
                self.assertGreaterEqual(actor_box['x'], stage_box['x'])
                self.assertLessEqual(actor_box['x'] + actor_box['width'], stage_box['x'] + stage_box['width'])
                self.assertLessEqual(actor_box['y'] + actor_box['height'], toolbar_box['y'] - 10)
                self.assertLess(toolbar_box['y'], rail_box['y'])

    def test_mobile_weekly_checkin_hud_and_fixed_audio_labels(self):
        if self.page.locator('#initial-modal').is_visible():
            self.page.locator('[data-initial-cat="orange"]').tap()
            expect(self.page.locator('#initial-modal')).to_be_hidden()

        expect(self.page.locator('#music-toggle')).to_have_text('音樂')
        expect(self.page.locator('#sound-toggle')).to_have_text('音效')

        for width in (375, 390):
            self.page.set_viewport_size({'width': width, 'height': 844})
            hud = self.page.locator('.resource-hud')
            caption = self.page.locator('.scene-caption')
            hud_box = hud.bounding_box()
            caption_box = caption.bounding_box()
            self.assertLessEqual(hud_box['x'] + hud_box['width'], width)
            self.assertLessEqual(caption_box['x'] + caption_box['width'], hud_box['x'])
            self.assertAlmostEqual(hud_box['width'], width - 126, delta=1)
            self.assertFalse(self.page.evaluate('document.documentElement.scrollWidth > innerWidth'))

            checkin_button = self.page.locator('#checkin-btn').bounding_box()
            minigame_button = self.page.locator('#minigame-btn').bounding_box()
            self.assertAlmostEqual(checkin_button['width'], minigame_button['width'], delta=1)
            self.assertAlmostEqual(checkin_button['height'], minigame_button['height'], delta=1)
            self.assertAlmostEqual(checkin_button['x'] + checkin_button['width'],
                                   minigame_button['x'] + minigame_button['width'], delta=1)
            self.assertAlmostEqual(checkin_button['height'], 28, delta=1)

            music = self.page.locator('#music-toggle')
            sound = self.page.locator('#sound-toggle')
            self.assertEqual(music.bounding_box()['height'], 28)
            self.assertEqual(sound.bounding_box()['height'], 28)
            expect(music).to_have_text('音樂')
            expect(sound).to_have_text('音效')
            enabled_background = music.evaluate('(el) => getComputedStyle(el).backgroundColor')
            music.tap()
            expect(music).to_have_attribute('aria-pressed', 'false')
            expect(music).to_have_text('音樂')
            disabled_background = music.evaluate('(el) => getComputedStyle(el).backgroundColor')
            self.assertNotEqual(enabled_background, disabled_background)
            music.tap()
            expect(music).to_have_attribute('aria-pressed', 'true')
            sound_enabled_background = sound.evaluate(
                '(el) => getComputedStyle(el).backgroundColor')
            sound.tap()
            expect(sound).to_have_attribute('aria-pressed', 'false')
            expect(sound).to_have_text('音效')
            self.assertNotEqual(sound_enabled_background,
                                sound.evaluate('(el) => getComputedStyle(el).backgroundColor'))
            sound.tap()
            expect(sound).to_have_attribute('aria-pressed', 'true')

            self.page.locator('#checkin-btn').tap()
            panel = self.page.locator('#panel-checkin')
            expect(panel).to_be_visible()
            grid = self.page.locator('#checkin-grid')
            self.assertEqual(len(grid.evaluate(
                '(el) => getComputedStyle(el).gridTemplateColumns.split(" ")')), 7)
            self.assertFalse(grid.evaluate('(el) => el.scrollWidth > el.clientWidth + 1'))
            self.assertFalse(panel.evaluate('(el) => el.scrollWidth > el.clientWidth + 1'))
            days = self.page.locator('.checkin-day')
            expect(days).to_have_count(7)
            expect(days.first).to_be_visible()
            today = panel.locator('.checkin-day.is-today')
            expect(today.locator('.checkin-day-marker')).to_have_text('今天')
            self.assertRegex(today.locator('.checkin-date').inner_text(), r'^\d{2}/\d{2}$')
            self.assertNotRegex(panel.locator('#checkin-grid').inner_text(),
                                r'留白的一天|等你來|已簽到|今天\s*(?:</span>)?$')
            boxes = days.evaluate_all(
                '(els) => els.map(el => { const rect = el.getBoundingClientRect(); return {width: rect.width, height: rect.height}; })')
            self.assertTrue(all(box['width'] > 0 and box['height'] > 0 for box in boxes), boxes)
            self.assertLessEqual(max(box['width'] for box in boxes) -
                                 min(box['width'] for box in boxes), 1)
            self.assertLessEqual(max(box['height'] for box in boxes) -
                                 min(box['height'] for box in boxes), 1)
            for day in days.all():
                self.assertFalse(day.evaluate('(el) => el.scrollWidth > el.clientWidth + 1'))
                self.assertLessEqual(day.locator('b').evaluate(
                    '(el) => el.getBoundingClientRect().height'), 16)
                self.assertLessEqual(day.locator('.checkin-date').evaluate(
                    '(el) => el.getBoundingClientRect().height'), 16)
                self.assertLessEqual(day.locator('span').evaluate(
                    '(el) => el.getBoundingClientRect().height'), 24)
                self.assertLess(
                    day.locator('.checkin-day-marker').bounding_box()['y'],
                    day.locator('.stamp-slot').bounding_box()['y'])
                self.assertLess(
                    day.locator('.stamp-slot').bounding_box()['y'] +
                    day.locator('.stamp-slot').bounding_box()['height'],
                    day.locator('.checkin-date').bounding_box()['y'])
                stamp = day.locator('.stamp-slot').bounding_box()
                self.assertGreaterEqual(stamp['width'], 26)
                self.assertLessEqual(stamp['width'], 32)
                self.assertAlmostEqual(stamp['width'], stamp['height'], delta=1)
            panel.locator('[data-close]').tap()
            expect(panel).to_be_hidden()

    def test_collection_select_levels_and_exclusive_per_cat_modes(self):
        self.data['cat_profiles'] = {
            'orange': {'growth': 0, 'level': 1},
            'gray': {'growth': 0, 'level': 3},
            'tuxedo': {'growth': 0, 'level': 2},
        }
        self.data['scene_assignments'] = {
            'orange': 'living_room', 'gray': 'garden', 'tuxedo': 'living_room',
        }
        self.write(self.data)
        self.refresh()
        self.panel('collection')
        orange = self.page.locator('.cat-card').filter(has_text='橘橘')
        expect(orange.locator('.cat-level-badge')).to_have_text('Lv.1：幼貓')
        expect(self.page.locator('#panel-collection [data-scene-select]')).to_have_count(0)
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
        self.page.locator('.cat-actor[data-cat-id="orange"]').dispatch_event('click')
        expect(self.page.locator('#toast')).to_contain_text('逗貓棒成功')
        self.assertEqual(self.read()['daily_interactions']['cats']['orange']['wand']['count'], 1)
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
        self.assertEqual(self.page.evaluate("currentState.scene_assignments.gray"), 'garden')
        self.page.locator('[data-scene="garden"]').click()
        self.assertIn('gray', self.page.locator('.cat-actor').evaluate_all(
            '(els) => els.map(el => el.dataset.catId)'))
        self.page.locator('.cat-actor[data-cat-id="gray"]').dispatch_event('click')
        expect(self.page.locator('#toast')).to_contain_text('逗貓棒成功')
        self.page.wait_for_function(
            "currentState.daily_interactions.cats.gray.wand.count === 1")
        self.assertEqual(self.read()['daily_interactions']['cats']['gray']['wand']['count'], 1)

    def test_collection_story_unlock_and_reading_modal(self):
        self.data['cat_profiles'] = {
            'orange': {'growth': 0, 'level': 3, 'intimacy': 9,
                       'evolution_unlocked': True, 'form': 'evolved'},
        }
        self.write(self.data)
        self.refresh()
        self.panel('collection')

        orange = self.page.locator('.cat-card').filter(has_text='橘橘')
        expect(orange.locator('.story-locked')).to_have_text('親密度 10 解鎖小故事（目前 9/10）')
        expect(orange.locator('[data-story-cat]')).to_have_count(0)

        self.data['cat_profiles']['orange']['intimacy'] = 10
        self.write(self.data)
        self.refresh()
        story_button = orange.locator('[data-story-cat="orange"]')
        expect(story_button).to_be_visible()
        expect(story_button).to_have_text('小故事')
        expect(story_button).to_have_class('cat-toggle-btn')
        story_button.click()
        expect(self.page.locator('#story-modal')).to_be_visible()
        expect(self.page.locator('#story-cat-name')).to_have_text('橘橘')
        expect(self.page.locator('#story-cat-evo-title')).to_have_text('✦ 暖陽花冠領主 ✦')
        expect(self.page.locator('#story-cat-evo-title')).to_be_visible()
        expect(self.page.locator('#story-title')).to_have_text(game.CAT_POOL[0]['story_title'])
        expect(self.page.locator('#story-content')).to_have_text(game.CAT_POOL[0]['story'])
        self.assertTrue(self.page.locator('#story-cat-avatar image').get_attribute('href').endswith(
            '/static/assets/cats/normalized/orange_evo_normalized.png'))

        self.page.locator('#story-close-btn').click()
        expect(self.page.locator('#story-modal')).to_be_hidden()
        story_button.click()
        self.page.locator('#story-modal').click(position={'x': 1400, 'y': 10})
        expect(self.page.locator('#story-modal')).to_be_hidden()

    def test_cat_move_popover_moves_cat_and_closes_on_scene_or_blank_click(self):
        actor = self.page.locator('.cat-actor[data-cat-id="orange"]')
        self.assertEqual(actor.evaluate('(el) => getComputedStyle(el).cursor'), 'pointer')
        actor.click()
        popover = self.page.locator('#cat-move-popover')
        expect(popover).to_be_visible()
        expect(popover.locator('.cat-move-title')).to_have_text('移動【橘橘】到：')
        expect(popover.locator('[data-move-scene]')).to_have_count(3)
        self.assertEqual(popover.locator('[data-move-scene]').all_text_contents(),
                         ['客廳（目前所在）', '房間', '花園'])
        self.assertEqual(popover.locator('.cat-move-options').evaluate(
            '(options) => getComputedStyle(options).flexDirection'), 'column')
        expect(popover.locator('[data-move-scene="living_room"]')).to_be_disabled()
        expect(popover.locator('[data-move-scene="living_room"]')).to_have_text('客廳（目前所在）')

        popover.locator('[data-move-scene="bedroom"]').click()
        self.page.wait_for_function(
            "currentState.collection.find(cat => cat.id === 'orange').scene === 'bedroom'")
        self.assertEqual(self.read()['scene_assignments']['orange'], 'bedroom')
        expect(self.page.locator('[data-scene="living_room"]')).to_have_attribute('aria-pressed', 'true')
        expect(self.page.locator('[data-scene="bedroom"]')).to_have_attribute('aria-pressed', 'false')
        expect(self.page.locator('.cat-actor[data-cat-id="orange"]')).not_to_be_visible()
        expect(self.page.locator('#toast')).to_contain_text('已將【橘橘】移動到房間！')
        expect(popover).to_be_hidden()

        self.page.locator('[data-scene="bedroom"]').click()
        expect(self.page.locator('.cat-actor[data-cat-id="orange"]')).to_be_visible()
        actor = self.page.locator('.cat-actor[data-cat-id="orange"]')
        actor.click()
        expect(popover).to_be_visible()
        self.page.locator('#cat-stage').dispatch_event('click')
        expect(popover).to_be_hidden()

        actor.click()
        expect(popover).to_be_visible()
        self.page.locator('[data-scene="garden"]').click()
        expect(popover).to_be_hidden()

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
        expect(self.page.locator('#toast')).to_contain_text('逗貓棒成功')
        self.assertEqual(self.read()['daily_interactions']['cats']['orange']['wand']['count'], 1)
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
            self.page.locator(f'#panel-{panel_name} [data-close]').click()
            expect(self.page.locator(f'#panel-{panel_name}')).to_be_hidden()
            self.assertEqual(self.page.locator('[data-mode="wand"]').get_attribute('aria-pressed'), 'true')
        self.page.locator('#checkin-btn').click()
        expect(self.page.locator('#panel-checkin')).to_be_visible()
        expect(cursor).to_be_hidden()
        self.page.locator('#panel-checkin [data-close]').click()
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

    def test_scene_animation_full_acceptance_v4(self):
        cat_ids = ['orange', 'gray', 'tuxedo', 'calico', 'siamese', 'star']
        scene_cats = {
            'living_room': ['orange', 'gray'],
            'bedroom': ['tuxedo', 'calico'],
            'garden': ['siamese', 'star'],
        }
        scene_order = tuple(scene_cats)
        self.data['collection'] = cat_ids
        self.data['active_cats'] = cat_ids
        self.data['scene_assignments'] = {
            cat_id: scene for scene, group in scene_cats.items() for cat_id in group
        }
        self.data['cat_profiles'] = {
            cat_id: {'growth': 0, 'level': 3, 'evolution_unlocked': index % 2 == 0,
                     'form': 'evolved' if index % 2 == 0 else 'normal'}
            for index, cat_id in enumerate(cat_ids)
        }
        self.data['selected_care_cat'] = 'orange'
        self.write(self.data)
        self.refresh()
        trace = {'phase': 'after-v4-real-browser-acceptance', 'desktop': {}, 'mobile': {},
                 'console_errors': self.errors}
        trace_path = ARTIFACTS / 'scene-animation-v4-coordinate-log.json'

        def save_trace():
            trace_path.write_text(json.dumps(trace, ensure_ascii=False, indent=2), encoding='utf-8')

        def sample_actors(page):
            return page.locator('.cat-actor').evaluate_all("""actors => actors.map(actor => {
              const image = actor.querySelector('.cat-image');
              const rect = image.getBoundingClientRect();
              return {id: actor.dataset.catId, x: rect.x, y: rect.y,
                width: rect.width, height: rect.height, left: Number.parseFloat(actor.style.left),
                bottom: Number.parseFloat(actor.style.bottom), pose: actor.dataset.pose,
                source: image.currentSrc.split('/').pop()};
            })""")

        def observe_scene(page, scene, seconds, mobile=False):
            button = page.locator(f'[data-scene="{scene}"]')
            rect = button.bounding_box()
            if mobile:
                page.touchscreen.tap(rect['x'] + rect['width'] / 2, rect['y'] + rect['height'] / 2)
            else:
                page.mouse.click(rect['x'] + rect['width'] / 2, rect['y'] + rect['height'] / 2)
            expect(button).to_have_attribute('aria-pressed', 'true')
            expected_ids = set(page.evaluate("""scene => currentState.collection
              .filter(cat => cat.collected && cat.scene === scene &&
                !(currentState.travel && currentState.travel.cat_id === cat.id))
              .map(cat => cat.id)""", scene))
            expect(page.locator('.cat-actor')).to_have_count(len(expected_ids))
            samples = []
            intervals = int(seconds * 2)
            for index in range(intervals + 1):
                samples.append(sample_actors(page))
                if index < intervals:
                    page.wait_for_timeout(500)
            by_cat = {cat_id: [next(item for item in frame if item['id'] == cat_id)
                               for frame in samples]
                      for cat_id in expected_ids}
            metrics = {}
            stage = page.locator('#cat-stage').bounding_box()
            for cat_id, values in by_cat.items():
                distance = sum(((values[i]['x'] - values[i - 1]['x']) ** 2 +
                                (values[i]['y'] - values[i - 1]['y']) ** 2) ** .5
                               for i in range(1, len(values)))
                stationary_run = longest_stationary(values)
                walk_sources = sorted({value['source'] for value in values if '_walk' in value['source']})
                metrics[cat_id] = {
                    'start': {'x': values[0]['x'], 'y': values[0]['y']},
                    'end': {'x': values[-1]['x'], 'y': values[-1]['y']},
                    'path_px': round(distance, 2),
                    'x_range_px': round(max(v['x'] for v in values) - min(v['x'] for v in values), 2),
                    'y_range_px': round(max(v['y'] for v in values) - min(v['y'] for v in values), 2),
                    'max_stationary_samples': stationary_run,
                    'walk_frames': sum('_walk' in v['source'] for v in values),
                    'walk_sources': walk_sources,
                    'form': 'evolved' if 'normalized' in values[0]['source'] else 'normal',
                }
                self.assertGreater(metrics[cat_id]['path_px'], 180, (scene, metrics[cat_id]))
                self.assertGreaterEqual(metrics[cat_id]['y_range_px'], 3, (scene, metrics[cat_id]))
                self.assertLessEqual(stationary_run, 8, (scene, cat_id, stationary_run))
                self.assertTrue(walk_sources, (scene, cat_id, metrics[cat_id]))
                if scene == 'garden':
                    self.assertTrue(all(v['y'] + v['height'] > stage['y'] + stage['height'] / 2
                                        for v in values), (scene, cat_id, metrics[cat_id]))
            self.assertEqual({value['id'] for value in samples[-1]}, expected_ids)
            return {'samples': samples, 'metrics': metrics}

        def longest_stationary(values):
            longest = current = 0
            previous = None
            for value in values:
                position = (round(value['left'], 3), round(value['bottom'], 3))
                if position == previous:
                    current += 1
                else:
                    longest = max(longest, current)
                    current = 1
                    previous = position
            return max(longest, current)

        loop_count = self.page.evaluate('window.__movementLoopStartCount')
        for scene in scene_order:
            trace['desktop'][scene] = observe_scene(self.page, scene, 15)
            self.page.screenshot(path=str(ARTIFACTS / f'animation-v4-desktop-{scene}.png'))
        self.assertEqual(self.page.evaluate('window.__movementLoopStartCount'), loop_count)

        for _ in range(10):
            for scene in scene_order:
                self.page.locator(f'[data-scene="{scene}"]').click()
        self.page.wait_for_timeout(800)
        self.assertEqual(self.page.evaluate('window.__movementLoopStartCount'), loop_count)
        quick_switch = sample_actors(self.page)
        self.page.wait_for_timeout(2000)
        quick_switch_after = sample_actors(self.page)
        self.assertTrue(any(
            abs(next(cat for cat in quick_switch if cat['id'] == item['id'])['x'] - item['x']) > 2
            or abs(next(cat for cat in quick_switch if cat['id'] == item['id'])['y'] - item['y']) > 2
            for item in quick_switch_after))

        self.panel('care')
        select = self.page.locator('#care-scene-select')
        for cat_id in cat_ids:
            self.page.locator(f'[data-care-cat="{cat_id}"]').click()
            self.page.wait_for_function(f"currentState.selected_care_cat === '{cat_id}'")
            select.select_option('living_room')
            self.page.wait_for_function(
                f"currentState.scene_assignments['{cat_id}'] === 'living_room'")
        self.assertEqual(set(self.read()['scene_assignments'].values()), {'living_room'})
        self.page.locator('#panel-care [data-close]').click()
        self.page.locator('[data-scene="living_room"]').click()
        all_same = []
        for index in range(31):
            all_same.append(sample_actors(self.page))
            if index < 30:
                self.page.wait_for_timeout(500)
        same_scene_metrics = {}
        for cat_id in cat_ids:
            values = [next(item for item in frame if item['id'] == cat_id) for frame in all_same]
            distance = sum(((values[i]['x'] - values[i-1]['x']) ** 2 +
                            (values[i]['y'] - values[i-1]['y']) ** 2) ** .5
                           for i in range(1, len(values)))
            same_scene_metrics[cat_id] = {
                'path_px': round(distance, 2),
                'walk_frames': sum('_walk' in item['source'] for item in values),
                'start': [values[0]['x'], values[0]['y']],
                'end': [values[-1]['x'], values[-1]['y']],
            }
            self.assertGreater(distance, 180, (cat_id, same_scene_metrics[cat_id]))
            self.assertGreater(same_scene_metrics[cat_id]['walk_frames'], 0, cat_id)
        starting_y = [round(next(item for item in all_same[0] if item['id'] == cat_id)['bottom'], 2)
                      for cat_id in cat_ids]
        self.assertGreaterEqual(len(set(starting_y)), 5, starting_y)
        trace['desktop']['six_cats_same_scene'] = {'metrics': same_scene_metrics, 'start_bottom': starting_y}
        self.page.screenshot(path=str(ARTIFACTS / 'animation-v4-desktop-six-cats-same-scene.png'))

        panel_motion = []
        for panel in ('collection', 'care', 'collection', 'care', 'collection'):
            self.page.locator(f'[data-panel="{panel}"]').click()
            before = sample_actors(self.page)
            self.page.wait_for_timeout(1600)
            after = sample_actors(self.page)
            changed = sum(
                abs(next(item for item in before if item['id'] == cat_id)['x'] -
                    next(item for item in after if item['id'] == cat_id)['x']) > 2
                or abs(next(item for item in before if item['id'] == cat_id)['y'] -
                        next(item for item in after if item['id'] == cat_id)['y']) > 2
                for cat_id in cat_ids)
            self.assertGreater(changed, 0, (panel, before, after))
            panel_motion.append({'panel': panel, 'cats_with_coordinate_change': changed})
            self.page.locator(f'#panel-{panel} [data-close]').click()
        trace['desktop']['page_panels'] = panel_motion

        self.panel('care')
        self.page.locator('[data-care-cat="tuxedo"]').click()
        self.page.wait_for_function("currentState.selected_care_cat === 'tuxedo'")
        self.page.locator('#care-scene-select').select_option('bedroom')
        self.page.wait_for_function("currentState.scene_assignments.tuxedo === 'bedroom'")
        self.assertEqual(self.read()['scene_assignments']['tuxedo'], 'bedroom')
        self.page.locator('#panel-care [data-close]').click()
        self.page.locator('[data-scene="bedroom"]').click()
        observe_scene(self.page, 'bedroom', 15)
        self.assertEqual(self.read()['scene_assignments']['orange'], 'living_room')

        self.page.locator('[data-mode="pet"]').click()
        self.page.locator('[data-scene="garden"]').click()
        self.page.locator('[data-mode="wand"]').click()
        self.page.locator('[data-scene="living_room"]').click()
        self.assertEqual(self.page.locator('[data-mode="wand"]').get_attribute('aria-pressed'), 'true')
        self.assertEqual(self.page.evaluate('window.__movementLoopStartCount'), loop_count)
        self.page.locator('[data-mode="wand"]').click()

        self.page.locator('[data-scene="living_room"]').click()
        self.panel('travel')
        self.page.locator('#travel-cat-select').select_option('orange')
        self.page.locator('#travel-button').click()
        self.page.wait_for_function('currentState.travel !== null')
        self.assertFalse(self.page.locator('.cat-actor[data-cat-id="orange"]').count())
        type(self).clock += timedelta(seconds=game.TRAVEL_SECONDS)
        self.refresh()
        self.page.wait_for_function('currentState.travel === null')
        self.page.locator('#panel-travel [data-close]').click()
        self.page.locator('[data-scene="living_room"]').click()
        returned_samples = [sample_actors(self.page)]
        for _ in range(16):
            self.page.wait_for_timeout(500)
            returned_samples.append(sample_actors(self.page))
        orange_values = [next(item for item in frame if item['id'] == 'orange') for frame in returned_samples]
        returned_distance = sum(((orange_values[i]['x'] - orange_values[i-1]['x']) ** 2 +
                                 (orange_values[i]['y'] - orange_values[i-1]['y']) ** 2) ** .5
                                for i in range(1, len(orange_values)))
        self.assertGreater(returned_distance, 40, orange_values)
        self.page.reload()
        self.page.wait_for_function('currentState !== null')
        self.assertEqual(self.page.evaluate('window.__movementLoopStartCount'), 1)
        refresh_samples = [sample_actors(self.page)]
        for _ in range(16):
            self.page.wait_for_timeout(500)
            refresh_samples.append(sample_actors(self.page))
        orange_values = [next(item for item in frame if item['id'] == 'orange') for frame in refresh_samples]
        refresh_distance = sum(((orange_values[i]['x'] - orange_values[i-1]['x']) ** 2 +
                                (orange_values[i]['y'] - orange_values[i-1]['y']) ** 2) ** .5
                               for i in range(1, len(orange_values)))
        self.assertGreater(refresh_distance, 40, orange_values)
        trace['desktop']['post_travel_path_px'] = round(returned_distance, 2)
        trace['desktop']['post_reload_path_px'] = round(refresh_distance, 2)
        trace['desktop']['console_errors'] = list(self.errors)
        self.page.screenshot(path=str(ARTIFACTS / 'animation-v4-desktop-after-reload.png'))
        save_trace()

        mobile_dir = ARTIFACTS / 'scene-animation-mobile-v4'
        mobile_dir.mkdir(parents=True, exist_ok=True)
        mobile = self.browser.new_context(
            viewport={'width': 390, 'height': 844}, is_mobile=True, has_touch=True,
            record_video_dir=str(mobile_dir),
        )
        mobile.add_init_script(
            "if (location.origin !== 'null') localStorage.setItem('cat_island_player_id', 'browser-test');"
        )
        try:
            mobile.route('https://fonts.googleapis.com/**',
                         lambda route: route.fulfill(status=200, content_type='text/css', body=''))
            mobile_errors = []
            mobile_bad_responses = []
            page = mobile.new_page()
            page.on('pageerror', lambda error: mobile_errors.append(str(error)))
            page.on('console', lambda msg: mobile_errors.append(msg.text) if msg.type == 'error' else None)
            page.on('response', lambda response: mobile_bad_responses.append((response.status, response.url))
                    if response.status >= 400 else None)
            page.goto(self.url)
            page.wait_for_function('currentState !== null')
            trace['mobile']['viewport'] = '390x844'
            page.locator('[data-panel="care"]').click()
            mobile_scene_select = page.locator('#care-scene-select')
            for scene, group in scene_cats.items():
                for cat_id in group:
                    page.locator(f'[data-care-cat="{cat_id}"]').click()
                    page.wait_for_function(f"currentState.selected_care_cat === '{cat_id}'")
                    mobile_scene_select.select_option(scene)
                    page.wait_for_function(
                        f"currentState.scene_assignments['{cat_id}'] === '{scene}'")
            page.locator('#panel-care [data-close]').click()
            for scene in scene_order:
                trace['mobile'][scene] = observe_scene(page, scene, 15, mobile=True)
                page.screenshot(path=str(ARTIFACTS / f'animation-v4-mobile-{scene}.png'))
                save_trace()
            for _ in range(10):
                for scene in scene_order:
                    rect = page.locator(f'[data-scene="{scene}"]').bounding_box()
                    page.touchscreen.tap(rect['x'] + rect['width'] / 2, rect['y'] + rect['height'] / 2)
            page.wait_for_timeout(1000)
            expected_mobile_ids = set(page.evaluate("""scene => currentState.collection
              .filter(cat => cat.collected && cat.scene === scene &&
                !(currentState.travel && currentState.travel.cat_id === cat.id))
              .map(cat => cat.id)""", scene_order[-1]))
            self.assertEqual(
                set(page.locator('.cat-actor').evaluate_all('(els) => els.map(el => el.dataset.catId)')),
                expected_mobile_ids)
            self.assertEqual(page.evaluate('window.__movementLoopStartCount'), 1)
            mobile_before = sample_actors(page)
            page.wait_for_timeout(2000)
            mobile_after = sample_actors(page)
            mobile_cat_ids = {item['id'] for item in mobile_before}
            self.assertTrue(any(
                abs(next(item for item in mobile_before if item['id'] == cat_id)['x'] -
                    next(item for item in mobile_after if item['id'] == cat_id)['x']) > 2
                or abs(next(item for item in mobile_before if item['id'] == cat_id)['y'] -
                        next(item for item in mobile_after if item['id'] == cat_id)['y']) > 2
                for cat_id in mobile_cat_ids))
            trace['mobile']['console_errors'] = mobile_errors
            trace['mobile']['http_errors'] = mobile_bad_responses
            self.assertEqual(mobile_errors, [])
            self.assertEqual(mobile_bad_responses, [])
        finally:
            mobile.close()

        save_trace()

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

    def test_locked_silhouette_is_flat_gray_and_collection_has_no_scene_control(self):
        self.data['collection'] = ['orange']
        self.data['active_cats'] = ['orange']
        self.data['scene_assignments'] = {'orange': 'living_room'}
        self.data['cat_profiles'] = {'orange': {'growth': 0, 'level': 1}}
        self.write(self.data)
        self.refresh()
        self.panel('collection')
        locked = self.page.locator('.cat-card.locked')
        expect(locked).to_have_count(5)
        expect(locked.locator('.cat-avatar .cat-silhouette')).to_have_count(5)
        expect(locked.locator('h3')).to_have_text(['？？？'] * 5)
        self.assertEqual(self.page.locator('#panel-collection [data-scene-select]').count(), 0)
        self.assertNotIn('移動貓咪', self.page.locator('#panel-collection').inner_text())
        self.assertTrue(all(image['src'].endswith(f'/silhouettes/{cat_id}.png')
                           for image, cat_id in zip(
                               locked.locator('.cat-silhouette').evaluate_all(
                                   '(els) => els.map(el => ({src:el.getAttribute("src"),opacity:getComputedStyle(el).opacity}))'),
                               ('tuxedo', 'gray', 'calico', 'siamese', 'star'))))
        for image in locked.locator('.cat-silhouette').all():
            self.assertEqual(image.evaluate('(el) => getComputedStyle(el).opacity'), '1')
            self.assertEqual(image.evaluate('(el) => getComputedStyle(el).filter'), 'none')
        for index, cat_id in enumerate(('tuxedo', 'gray', 'calico', 'siamese', 'star')):
            image = locked.locator('.cat-silhouette').nth(index)
            image.scroll_into_view_if_needed()
            image.evaluate("el => el.decode()")
            locked.nth(index).screenshot(path=str(ARTIFACTS / f'collection-silhouette-{cat_id}-v4.png'))
        self.page.screenshot(path=str(ARTIFACTS / 'collection-solid-silhouettes-v4.png'))

    def test_care_scene_assignment_tracks_selected_cat_and_persists(self):
        self.data['collection'] = ['orange', 'gray', 'tuxedo']
        self.data['scene_assignments'] = {
            'orange': 'living_room', 'gray': 'bedroom', 'tuxedo': 'garden',
        }
        self.data['cat_profiles'] = {cat: {'growth': 0, 'level': 3} for cat in self.data['collection']}
        self.data['selected_care_cat'] = 'orange'
        self.write(self.data)
        self.refresh()
        self.panel('care')
        select = self.page.locator('#care-scene-select')
        self.assertEqual(select.input_value(), 'living_room')
        expect(self.page.locator('#panel-collection [data-scene-select]')).to_have_count(0)
        self.page.locator('[data-care-cat="gray"]').click()
        expect(select).to_have_value('bedroom')
        select.select_option('garden')
        self.page.wait_for_function("currentState.scene_assignments.gray === 'garden'")
        self.assertEqual(self.read()['scene_assignments'],
                         {'orange': 'living_room', 'gray': 'garden', 'tuxedo': 'garden'})
        self.open()
        self.panel('care')
        expect(self.page.locator('#care-scene-select')).to_have_value('garden')
        self.page.screenshot(path=str(ARTIFACTS / 'care-scene-assignment-v4.png'))

    def test_evolved_collection_art_fits_all_six_cards(self):
        cat_ids = [cat['id'] for cat in game.CAT_POOL]
        self.data['collection'] = cat_ids
        self.data['cat_profiles'] = {
            cat_id: {'growth': 0, 'level': 3, 'evolution_unlocked': True, 'form': 'evolved'}
            for cat_id in cat_ids
        }
        self.write(self.data)
        self.refresh()
        self.panel('collection')
        self.wait_images('#panel-collection')
        for cat_id in cat_ids:
            card = self.page.locator(f'.cat-card:has(img[alt="{next(cat["name"] for cat in game.CAT_POOL if cat["id"] == cat_id)}"])')
            avatar = card.locator('.cat-avatar')
            image = avatar.locator('img')
            bounds = self.page.evaluate("""([container, image]) => {
              const c=container.getBoundingClientRect(), i=image.getBoundingClientRect();
              return {container:{x:c.x,y:c.y,right:c.right,bottom:c.bottom},
                image:{x:i.x,y:i.y,right:i.right,bottom:i.bottom},
                objectFit:getComputedStyle(image).objectFit,
                overflow:getComputedStyle(container).overflow};
            }""", [avatar.element_handle(), image.element_handle()])
            self.assertEqual(bounds['objectFit'], 'contain', cat_id)
            self.assertEqual(bounds['overflow'], 'visible', cat_id)
            self.assertGreaterEqual(bounds['image']['x'], bounds['container']['x'] - 1, cat_id)
            self.assertLessEqual(bounds['image']['right'], bounds['container']['right'] + 1, cat_id)
            self.assertGreaterEqual(bounds['image']['y'], bounds['container']['y'] - 1, cat_id)
            self.assertLessEqual(bounds['image']['bottom'], bounds['container']['bottom'] + 1, cat_id)
            image.scroll_into_view_if_needed()
            card.screenshot(path=str(ARTIFACTS / f'collection-evolved-{cat_id}-v4.png'))

    def test_mobile_touch_interaction_does_not_show_mouse_overlay(self):
        mobile = self.browser.new_context(
            viewport={'width': 390, 'height': 844}, is_mobile=True, has_touch=True
        )
        mobile.add_init_script(
            "if (location.origin !== 'null') localStorage.setItem('cat_island_player_id', 'browser-test');"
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

    def test_mobile_dragging_interaction_buttons_onto_cats(self):
        if self.page.locator('#initial-modal').is_visible():
            self.page.locator('[data-initial-cat="orange"]').tap()
            expect(self.page.locator('#initial-modal')).to_be_hidden()

        actor = self.page.locator('.cat-actor[data-cat-id="orange"]')
        expect(actor).to_be_visible()
        self.assertEqual(self.page.locator('[data-mode="pet"] .interaction-icon').evaluate(
            '(el) => el.naturalWidth'), 64)
        self.assertEqual(self.page.locator('[data-mode="wand"] .interaction-icon').evaluate(
            '(el) => el.naturalWidth'), 64)
        cdp = self.context.new_cdp_session(self.page)

        def dispatch_touch(event_type, x=None, y=None):
            points = [] if event_type == 'touchEnd' else [
                {'x': x, 'y': y, 'id': 1, 'radiusX': 1, 'radiusY': 1, 'force': 1},
            ]
            cdp.send('Input.dispatchTouchEvent', {
                'type': event_type,
                'touchPoints': points,
            })

        for mode in ('pet', 'wand'):
            button = self.page.locator(f'[data-mode="{mode}"]')
            self.assertEqual(button.evaluate('(el) => getComputedStyle(el).touchAction'), 'none')
            before_count = self.page.evaluate(
                f"currentState.daily_interactions.cats.orange?.{mode}?.count || 0")
            before_progress = self.page.evaluate(
                f"currentState.daily_tasks.items.find(task => task.id === '{mode}').progress")
            actor_box = actor.bounding_box()
            button_box = button.bounding_box()
            y = actor_box['y'] + actor_box['height'] / 2
            start_x = button_box['x'] + button_box['width'] / 2
            start_y = button_box['y'] + button_box['height'] / 2
            dispatch_touch('touchStart', start_x, start_y)
            for step in range(1, 6):
                ratio = step / 5
                dispatch_touch('touchMove',
                               start_x + (actor_box['x'] + 18 - start_x) * ratio,
                               start_y + (y - start_y) * ratio)
            tool = self.page.locator('.touch-drag-tool')
            expect(tool).to_be_visible()
            self.assertEqual(tool.evaluate('(el) => getComputedStyle(el).pointerEvents'), 'none')
            for step in range(1, 9):
                dispatch_touch('touchMove', actor_box['x'] + 18 +
                               (actor_box['width'] - 36) * step / 8, y)
            for step in range(1, 9):
                dispatch_touch('touchMove', actor_box['x'] + actor_box['width'] - 18 -
                               (actor_box['width'] - 36) * step / 8, y)
            dispatch_touch('touchEnd')

            self.page.wait_for_function(
                f"(currentState.daily_interactions.cats.orange?.{mode}?.count || 0) > {before_count}")
            self.assertGreater(
                self.page.evaluate(
                    f"currentState.daily_tasks.items.find(task => task.id === '{mode}').progress"),
                before_progress)
            expect(button).to_have_attribute('aria-pressed', 'false')
            expect(tool).to_have_count(0)
            if mode == 'pet':
                self.page.wait_for_timeout(850)

    def test_mobile_minigame_three_columns_and_floating_panel_close(self):
        if self.page.locator('#initial-modal').is_visible():
            self.page.locator('[data-initial-cat="orange"]').tap()
            expect(self.page.locator('#initial-modal')).to_be_hidden()

        for width in (375, 390):
            self.page.set_viewport_size({'width': width, 'height': 844})
            self.panel('minigame')
            panel = self.page.locator('#panel-minigame')
            panel_body = panel.locator('.panel-body')
            self.assertEqual(panel_body.evaluate(
                '(el) => getComputedStyle(el).paddingRight'), '16px')
            self.assertEqual(panel_body.evaluate(
                '(el) => getComputedStyle(el).scrollbarWidth'), 'thin')
            self.assertEqual(panel_body.evaluate(
                '(el) => getComputedStyle(el, "::-webkit-scrollbar").width'), '4px')
            close = panel.locator('[data-close]')
            close_style = close.evaluate("""el => {
              const style = getComputedStyle(el);
              return {width: style.width, height: style.height, minWidth: style.minWidth,
                padding: style.padding, display: style.display, alignItems: style.alignItems,
                justifyContent: style.justifyContent, lineHeight: style.lineHeight};
            }""")
            self.assertEqual(close_style, {
                'width': '34px', 'height': '34px', 'minWidth': '34px', 'padding': '0px',
                'display': 'flex', 'alignItems': 'center', 'justifyContent': 'center',
                'lineHeight': '24px',
            })
            for selector in ('.minigame-rps-grid', '.minigame-box-grid'):
                grid = panel.locator(selector)
                self.assertEqual(len(grid.evaluate(
                    '(el) => getComputedStyle(el).gridTemplateColumns.split(" ")')), 3)
                self.assertFalse(grid.evaluate('(el) => el.scrollWidth > el.clientWidth + 1'))
                rows = grid.evaluate(
                    '(el) => [...el.children].map(child => child.getBoundingClientRect().top)')
                self.assertLessEqual(max(rows) - min(rows), 1, selector)
            panel.locator('[data-close]').tap()
            expect(panel).to_be_hidden()

            self.panel('daily')
            panel = self.page.locator('#panel-daily')
            body = panel.locator('.panel-body')
            panel.evaluate('el => { el.style.maxHeight = "200px"; }')
            body.evaluate('el => { el.scrollTop = 150; }')
            first_close_box = panel.locator('[data-close]').bounding_box()
            first_heading_box = panel.locator('.panel-heading').bounding_box()
            body.evaluate('el => { el.scrollTop = el.scrollHeight; }')
            panel_box = panel.bounding_box()
            close_box = panel.locator('[data-close]').bounding_box()
            heading_box = panel.locator('.panel-heading').bounding_box()
            self.assertGreater(body.evaluate('(el) => el.scrollTop'), 0)
            self.assertEqual(panel.evaluate('(el) => el.scrollTop'), 0)
            self.assertGreaterEqual(close_box['y'], panel_box['y'])
            self.assertLessEqual(close_box['y'], panel_box['y'] + 20)
            self.assertAlmostEqual(close_box['y'], first_close_box['y'], delta=1)
            self.assertLess(heading_box['y'], first_heading_box['y'])
            self.assertGreater(close_box['x'], panel_box['x'] + panel_box['width'] / 2)
            self.assertAlmostEqual(close_box['x'] + close_box['width'],
                                   panel_box['x'] + panel_box['width'] - 14, delta=1)
            panel.locator('[data-close]').tap()
            expect(panel).to_be_hidden()

    def test_desktop_panel_heading_scrolls_with_floating_close(self):
        if self.page.locator('#initial-modal').is_visible():
            self.page.locator('[data-initial-cat="orange"]').click()
            expect(self.page.locator('#initial-modal')).to_be_hidden()

        self.panel('daily')
        panel = self.page.locator('#panel-daily')
        body = panel.locator('.panel-body')
        self.assertEqual(body.evaluate(
            '(el) => getComputedStyle(el).paddingRight'), '20px')
        self.assertEqual(body.evaluate(
            '(el) => getComputedStyle(el).scrollbarWidth'), 'thin')
        self.assertEqual(body.evaluate(
            '(el) => getComputedStyle(el, "::-webkit-scrollbar").width'), '4px')
        panel.evaluate('el => { el.style.maxHeight = "220px"; }')
        body.evaluate('el => { el.scrollTop = 150; }')
        close_before = panel.locator('[data-close]').bounding_box()
        heading_before = panel.locator('.panel-heading').bounding_box()
        body.evaluate('el => { el.scrollTop = el.scrollHeight; }')
        close_after = panel.locator('[data-close]').bounding_box()
        heading_after = panel.locator('.panel-heading').bounding_box()
        panel_box = panel.bounding_box()
        self.assertGreater(body.evaluate('(el) => el.scrollTop'), 0)
        self.assertAlmostEqual(close_before['y'], close_after['y'], delta=1)
        self.assertLess(heading_after['y'], heading_before['y'])
        self.assertAlmostEqual(close_after['x'] + close_after['width'],
                               panel_box['x'] + panel_box['width'] - 14, delta=1)
        panel.locator('[data-close]').click()
        expect(panel).to_be_hidden()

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
        self.assertTrue(locked.locator('.cat-silhouette').first.get_attribute('src').endswith('.png'))
        collection_text = self.page.locator('#panel-collection').inner_text()
        for hidden_name in ('花花', '可可', '星星'):
            self.assertNotIn(hidden_name, collection_text)
        for image in [item['image'] for item in ITEMS.values()] + [place['image'] for place in LOCATIONS.values() if place['image']]:
            response = self.context.request.get(self.url + image)
            self.assertEqual(response.status, 200)

    def test_minigame_standalone_panel_visuals_and_daily_limits(self):
        if self.page.locator('#initial-modal').is_visible():
            self.page.locator('[data-initial-cat="orange"]').click()
            expect(self.page.locator('#initial-modal')).to_be_hidden()

        checkin_box = self.page.locator('#checkin-btn').bounding_box()
        minigame_btn = self.page.locator('#minigame-btn')
        expect(minigame_btn).to_be_visible()
        self.assertEqual(minigame_btn.get_attribute('data-panel'), 'minigame')
        mg_box = minigame_btn.bounding_box()
        self.assertGreater(mg_box['y'], checkin_box['y'] + checkin_box['height'] - 1)
        self.assertAlmostEqual(mg_box['x'] + mg_box['width'], checkin_box['x'] + checkin_box['width'], delta=4)

        self.panel('care')
        self.assertEqual(self.page.locator('#panel-care #open-rps-btn').count(), 0)
        self.assertEqual(self.page.locator('#panel-care #open-treasure-btn').count(), 0)
        self.page.locator('#panel-care [data-close]').click()

        self.panel('minigame')
        expect(self.page.locator('#rps-remaining')).to_have_text('今日剩餘次數：3 / 3 次')
        expect(self.page.locator('#box-remaining')).to_have_text('今日剩餘次數：3 / 3 次')

        emoji_font = self.page.locator('.rps-emoji').first.evaluate('(el) => Number.parseFloat(getComputedStyle(el).fontSize)')
        self.assertGreaterEqual(emoji_font, 51)

        boxes = self.page.locator('.box-choice-btn')
        expect(boxes).to_have_count(3)
        for i in range(3):
            btn = boxes.nth(i)
            styles = btn.evaluate('''el => {
              const s = getComputedStyle(el);
              return {bg: s.backgroundColor, bw: s.borderTopWidth, shadow: s.boxShadow, pad: s.paddingTop, text: el.innerText.trim()};
            }''')
            self.assertEqual(styles['bg'], 'rgba(0, 0, 0, 0)')
            self.assertEqual(styles['bw'], '0px')
            self.assertEqual(styles['shadow'], 'none')
            self.assertEqual(styles['pad'], '0px')
            self.assertEqual(styles['text'], '')
            self.assertTrue(btn.locator('img').get_attribute('src').endswith('/static/assets/ui/box.png'))

        self.wait_images('#panel-minigame')
        self.page.screenshot(path=str(ARTIFACTS / 'minigame-desktop.png'))

        first_box = boxes.first
        first_box.click()
        expect(first_box.locator('img')).to_have_attribute('src', '/static/assets/ui/box_open.png')
        expect(self.page.locator('#box-remaining')).to_have_text('今日剩餘次數：2 / 3 次')
        expect(self.page.locator('#box-result')).not_to_be_empty()
        self.page.screenshot(path=str(ARTIFACTS / 'minigame-box-open.png'))
        expect(first_box.locator('img')).to_have_attribute('src', '/static/assets/ui/box.png', timeout=4000)

        for move in ('scissors', 'rock', 'paper'):
            self.page.locator(f'[data-minigame="rps"][data-choice="{move}"]').click()
        expect(self.page.locator('#rps-remaining')).to_have_text('今日剩餘次數：0 / 3 次')
        expect(self.page.locator('[data-minigame="rps"]').first).to_be_disabled()
        expect(self.page.locator('#box-remaining')).to_have_text('今日剩餘次數：2 / 3 次')
        expect(boxes.first).to_be_enabled()

        self.page.locator('[data-game-slot="rps"]').first.click()
        expect(self.page.locator('#rps-result')).to_contain_text('今日次數已達上限，明天再來挑戰吧！')

        for idx in (1, 2):
            boxes.nth(idx).click()
            self.page.wait_for_timeout(1900)
        expect(self.page.locator('#box-remaining')).to_have_text('今日剩餘次數：0 / 3 次')
        expect(boxes.first).to_be_disabled()
        self.page.locator('[data-game-slot="box"]').first.click()
        expect(self.page.locator('#box-result')).to_contain_text('今日次數已達上限，明天再來挑戰吧！')

        for width, height in ((390, 844), (320, 568), (844, 390)):
            with self.subTest(viewport=(width, height)):
                self.page.set_viewport_size({'width': width, 'height': height})
                panel = self.page.locator('#panel-minigame')
                self.assertFalse(panel.evaluate('(el) => el.scrollWidth > el.clientWidth + 1'), (width, height))
                self.assertFalse(self.page.evaluate('document.documentElement.scrollWidth > innerWidth'))
        self.page.locator('#panel-minigame [data-close]').click()
        self.page.set_viewport_size({'width': 320, 'height': 568})
        caption_box = self.page.locator('.scene-caption').bounding_box()
        mobile_mg_box = self.page.locator('#minigame-btn').bounding_box()
        self.assertLess(caption_box['x'] + caption_box['width'], mobile_mg_box['x'] + 2)


if __name__ == '__main__':
    unittest.main()
