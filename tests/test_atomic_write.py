import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from excel_clinic_import import write


class AtomicWriteTests(unittest.TestCase):
    def test_temporary_lock_retries_without_losing_data(self):
        with tempfile.TemporaryDirectory() as d:
            target = Path(d) / 'state.json'
            write(target, {'old': True})
            original = Path.replace
            attempts = []
            def replace(source, destination):
                attempts.append(source)
                if len(attempts) < 3:
                    self.assertEqual(json.loads(target.read_text()), {'old': True})
                    raise PermissionError('locked')
                return original(source, destination)
            with patch.object(Path, 'replace', replace), patch('excel_clinic_import.time.sleep'):
                write(target, {'new': 'данные'})
            self.assertEqual(json.loads(target.read_text(encoding='utf-8')), {'new': 'данные'})
            self.assertEqual(len(attempts), 3)
            self.assertEqual(list(Path(d).glob('*.tmp')), [])

    def test_persistent_lock_preserves_old_and_recoverable_new(self):
        with tempfile.TemporaryDirectory() as d:
            target = Path(d) / 'state.json'
            write(target, {'old': True})
            with patch.object(Path, 'replace', side_effect=PermissionError('locked')), patch('excel_clinic_import.time.sleep'):
                with self.assertRaises(PermissionError):
                    write(target, {'new': True})
            self.assertEqual(json.loads(target.read_text()), {'old': True})
            temp = list(Path(d).glob('*.tmp'))
            self.assertEqual(len(temp), 1)
            self.assertEqual(json.loads(temp[0].read_text()), {'new': True})
