import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch
import pandas as pd
from scrape_khnp import DATA_COLUMNS, compare, parse_page, previous_file, write_snapshot, main


def snapshot(day, rows):
    return pd.DataFrame([(*row, day) for row in rows], columns=DATA_COLUMNS)


class TestKHNP(unittest.TestCase):
    def test_parse(self):
        html = '''<div class="table-type01"><table>
        <tr><td>고리 1호기</td><td>2026.12.01. ~ 2026.12.20.</td></tr>
        <tr><td>고리2호기</td><td>없습니다</td></tr></table></div>'''
        rows = parse_page(html, '2026-12-20')
        self.assertEqual(rows[0]['unit_name'], '고리1호기')
        self.assertEqual(rows[0]['end_date'], '2026.12.20')
        self.assertIsNone(rows[1]['start_date'])
        with self.assertRaises(ValueError):
            parse_page('<html></html>', '2026-12-20')
        with self.assertRaises(ValueError):
            parse_page(html.replace('2026.12.20.', 'unknown'), '2026-12-20')

    def test_comparison_and_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            old = snapshot('2026-12-18', [
                ('고리1호기', '2026.12.10', '2026.12.20'),
                ('고리2호기', None, None),
                ('고리3호기', None, None),
                ('고리4호기', '2026.12.10', '2026.12.20'),
                ('한빛1호기', None, None),
            ])
            current = snapshot('2026-12-20', [
                ('고리 1호기', '2026.12.08', '2026.12.23'),
                ('고리2호기', None, None),
                ('고리3호기', '2026.12.21', '2026.12.31'),
                ('고리4호기', None, None),
                ('한빛2호기', None, None),
            ])
            first = write_snapshot(folder, date(2026,12,18), old)
            with pd.ExcelFile(first) as workbook:
                self.assertEqual(workbook.sheet_names, ['data'])
            (folder / 'KHNP_maintenance_20261221.xlsx').touch()
            (folder / 'KHNP_maintenance_20261299.xlsx').touch()
            second = write_snapshot(folder, date(2026,12,20), current)
            with pd.ExcelFile(second) as workbook:
                self.assertEqual(workbook.sheet_names, ['data', 'comparison'])
            self.assertEqual(previous_file(folder, date(2026,12,20)), first)
            result = pd.read_excel(second, sheet_name='comparison').set_index('unit_name')
            self.assertEqual(result.loc['고리1호기','total_days_changed'], 5)
            self.assertFalse(result.loc['고리2호기','has_changed'])
            self.assertEqual(result.loc['고리3호기','change_type'], 'maintenance_added')
            self.assertTrue(pd.isna(result.loc['고리3호기','total_days_changed']))
            self.assertEqual(result.loc['고리4호기','change_type'], 'maintenance_removed')
            self.assertEqual(result.loc['한빛1호기','change_type'], 'reactor_missing')
            self.assertEqual(result.loc['한빛2호기','change_type'], 'reactor_added')
            # A same-day rerun still compares with December 18, not itself.
            self.assertEqual(write_snapshot(folder, date(2026,12,20), current), second)
            self.assertEqual(pd.read_excel(second, sheet_name='comparison').set_index('unit_name').loc['고리1호기','total_days_changed'],5)

    def test_failed_page_never_writes(self):
        with patch('scrape_khnp.scrape_khnp_page', side_effect=RuntimeError('page unavailable')), patch('scrape_khnp.write_snapshot') as write:
            with self.assertRaises(RuntimeError):
                main()
            write.assert_not_called()

    def test_duplicate_reactors_fail(self):
        df = snapshot('2026-12-20', [('고리1호기', None, None), ('고리1호기', '2026.12.21', '2026.12.31')])
        with self.assertRaises(ValueError):
            compare(df, df)


if __name__ == '__main__':
    unittest.main()
