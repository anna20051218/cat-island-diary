import json
import multiprocessing
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from save_storage import atomic_save, save_lock


def increment_worker(path, count):
    path = Path(path)
    for _ in range(count):
        with save_lock(path):
            data = json.loads(path.read_text(encoding='utf-8'))
            data['counter'] += 1
            atomic_save(path, data)


class StorageTests(unittest.TestCase):
    def test_windows_sharing_conflict_retries_without_deleting_save(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'save.json'
            atomic_save(path, {'coins': 10})
            error = PermissionError('sharing conflict')
            error.winerror = 32
            import save_storage
            replace = save_storage.os.replace
            attempts = []
            def temporarily_busy(source, target):
                attempts.append(1)
                self.assertEqual(json.loads(path.read_text()), {'coins': 10})
                if len(attempts) < 3:
                    raise error
                replace(source, target)
            with patch('save_storage.os.replace', side_effect=temporarily_busy):
                atomic_save(path, {'coins': 20})
            self.assertEqual(len(attempts), 3)
            self.assertEqual(json.loads(path.read_text()), {'coins': 20})

    def test_independent_processes_do_not_lose_updates(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'save.json'
            atomic_save(path, {'counter': 0})
            context = multiprocessing.get_context('spawn')
            workers = [context.Process(target=increment_worker, args=(str(path), 20)) for _ in range(4)]
            for worker in workers:
                worker.start()
            for worker in workers:
                worker.join(30)
                if worker.is_alive():
                    worker.terminate()
                    worker.join()
                self.assertEqual(worker.exitcode, 0)
            self.assertEqual(json.loads(path.read_text())['counter'], 80)

    def test_interrupted_atomic_save_keeps_previous_file(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'save.json'
            atomic_save(path, {'coins': 10})
            with patch('save_storage.os.replace', side_effect=OSError('interrupted')):
                with self.assertRaises(OSError):
                    atomic_save(path, {'coins': 20})
            self.assertEqual(json.loads(path.read_text()), {'coins': 10})
            self.assertEqual(list(Path(folder).glob('*.tmp')), [])
