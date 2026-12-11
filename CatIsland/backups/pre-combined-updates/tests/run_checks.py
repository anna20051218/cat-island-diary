"""完整驗收入口：結果與正式存檔／原始素材的 SHA-256 查核皆寫入 artifacts。"""
from datetime import datetime, timezone, timedelta
import hashlib
import json
from pathlib import Path
import sys
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    artifacts = ROOT / 'artifacts'
    artifacts.mkdir(exist_ok=True)
    production_before = digest(ROOT / 'save_data.json')
    assets_before = {str(p.relative_to(ROOT)): digest(p) for p in (ROOT / 'static/assets').rglob('*') if p.is_file()}
    backups = sorted((ROOT / 'backups').glob('pre-final-v4-*'))
    manifest_path = None
    if backups:
        manifest_path = backups[-1] / 'SHA256_MANIFEST.txt'
    backups = backups or sorted((ROOT / 'backups').glob('pre-cursor-mode-fix-*'))
    if not backups:
        backups = sorted((ROOT / 'backups').glob('pre-final-fix-*'))
    if not backups:
        backups = sorted((ROOT / 'backups').glob('pre-complete-update-*'))
    backup = backups[-1]
    if manifest_path is None:
        manifest_path = backup / 'sha256.json'
    if manifest_path.name == 'SHA256_MANIFEST.txt':
        manifest = {}
        for line in manifest_path.read_text(encoding='utf-8-sig').splitlines():
            value, name = line.split('  ', 1)
            manifest[name.replace('\\', '/')] = value
    else:
        manifest = {key.replace('\\', '/'): value for key, value in json.loads(manifest_path.read_text(encoding='utf-8-sig')).items()}
    backup_unchanged = all(digest(backup / name).lower() == value.lower() for name, value in manifest.items())
    assert backup_unchanged, '修改前備份內容不符合原始雜湊'
    suite = unittest.defaultTestLoader.loadTestsFromNames(['tests.test_game', 'tests.test_storage', 'tests.test_browser'])
    started = time.monotonic()
    with (artifacts / 'test-results.txt').open('w', encoding='utf-8') as log:
        result = unittest.TextTestRunner(stream=log, verbosity=2).run(suite)
    production_after = digest(ROOT / 'save_data.json')
    assets_after = {str(p.relative_to(ROOT)): digest(p) for p in (ROOT / 'static/assets').rglob('*') if p.is_file()}
    preservation = {
        'production_save_unchanged': production_before == production_after,
        'production_save_before_sha256': production_before,
        'production_save_sha256': production_after,
        'historical_backup_save_sha256': digest(backup / 'save_data.json'),
        'historical_backup_save_matches_current_before_tests': digest(backup / 'save_data.json') == production_before,
        'assets_unchanged_during_tests': assets_before == assets_after,
        'all_original_static_files_unchanged': all(digest(ROOT / path).lower() == value.lower() for path, value in manifest.items()
                                                   if path.startswith('static') and path not in ('static/app.js', 'static/game.css')),
        'backup_manifest_verified': backup_unchanged,
        'backup': str(backup.relative_to(ROOT)),
    }
    summary = {
        'finished_at_taiwan': datetime.now(timezone(timedelta(hours=8))).isoformat(),
        'total': result.testsRun,
        'passed': result.testsRun - len(result.failures) - len(result.errors) - len(result.skipped),
        'failures': len(result.failures), 'errors': len(result.errors), 'skipped': len(result.skipped),
        'duration_seconds': round(time.monotonic() - started, 2), 'preservation': preservation,
        'browser': 'Playwright Chromium / 真實 Flask HTTP / 獨立暫存存檔',
        'viewports': ['1440x900', '390x844', '320x568', '844x390'],
    }
    (artifacts / 'test-summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    if not result.wasSuccessful():
        print((artifacts / 'test-results.txt').read_text(encoding='utf-8'))
    required_preservation_checks = (
        'production_save_unchanged', 'assets_unchanged_during_tests',
        'all_original_static_files_unchanged', 'backup_manifest_verified',
    )
    success = result.wasSuccessful() and all(preservation[key] for key in required_preservation_checks)
    return 0 if success else 1


if __name__ == '__main__':
    sys.exit(main())
