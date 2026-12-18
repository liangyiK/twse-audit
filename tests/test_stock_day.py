"""Offline STOCK_DAY conversion tests; all market values are invented."""

import csv
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from twse_audit.cli import convert_main


ROOT = Path(__file__).resolve().parents[1]
FIELDS = ['日期', '成交股數', '成交金額', '開盤價', '最高價', '最低價',
          '收盤價', '漲跌價差', '成交筆數', '註記']
ROW = [' 99/01/04 ', '1,234', '999', '30.00', '33.000', '29.0', '32.00', '+2', '7', '']
HEADER = b'date,symbol,open,high,low,close,volume\n'
DAILY = b'2010-01-04,0050,30.00,33.000,29.0,32.00,1234\n'


class StockDayTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.output = self.directory / 'daily.csv'

    def source(self, name='source.dat', *, encoding='cp950', symbol='0050',
               rows=None, fields=None, title=None, stat='OK', json_file=False):
        path = self.directory / name
        title = title if title is not None else f'99年01月 {symbol} 虛構基金    各日成交資訊'
        fields = FIELDS if fields is None else fields
        rows = [ROW] if rows is None else rows
        if json_file:
            content = json.dumps(dict(stat=stat, title=title, fields=fields, data=rows),
                                 ensure_ascii=False)
            encoding = 'utf-8-sig'
        else:
            buffer = io.StringIO(newline='')
            writer = csv.writer(buffer, lineterminator='\r\n', quoting=csv.QUOTE_ALL)
            writer.writerow([title])
            writer.writerow([*fields, ''])
            for row in rows:
                writer.writerow([*row, ''])
            writer.writerow(['說明:'])
            writer.writerow(['虛構說明，不應當作行情'])
            content = buffer.getvalue()
        path.write_bytes(content.encode(encoding))
        return path

    def run_cli(self, *arguments):
        environment = os.environ.copy()
        environment['PYTHONPATH'] = str(ROOT / 'src')
        return subprocess.run([sys.executable, '-X', 'utf8', '-m', 'twse_audit',
                               *map(str, arguments)], cwd=self.directory,
                              env=environment, capture_output=True)

    def test_csv_encodings_and_json_detected_by_content(self):
        for encoding, json_file in [('cp950', False), ('utf-8', False),
                                    ('utf-8-sig', False), ('utf-8', True)]:
            with self.subTest(encoding=encoding, json_file=json_file):
                path = self.source(encoding=encoding, json_file=json_file)
                run = self.run_cli('convert', path)
                self.assertEqual(run.returncode, 0, run.stderr)
                self.assertEqual(run.stdout, HEADER + DAILY)
                self.assertEqual(run.stderr, b'')

    def test_old_fields_reordered_and_alphanumeric_symbols(self):
        for symbol in ['00632R', '2881A']:
            with self.subTest(symbol=symbol):
                path = self.source(symbol=symbol, fields=list(reversed(FIELDS[:-1])),
                                   rows=[list(reversed(ROW[:-1]))])
                run = self.run_cli('convert', path)
                self.assertEqual(run.returncode, 0, run.stderr)
                self.assertEqual(run.stdout, HEADER + DAILY.replace(b'0050', symbol.encode()))

    def test_title_trailing_empty_columns(self):
        path = self.source(encoding='utf-8')
        content = path.read_bytes().replace(b'\r\n', b',\r\n', 1)
        path.write_bytes(content)
        run = self.run_cli('convert', path)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(run.stdout, HEADER + DAILY)

    def test_no_trade_warns_and_skips(self):
        row = ROW.copy()
        row[0] = '99/01/05'
        row[3:7] = ['--'] * 4
        run = self.run_cli('convert', self.source(rows=[ROW, row]))
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(run.stdout, HEADER + DAILY)
        self.assertIn('0050', run.stderr.decode('utf-8'))
        self.assertIn('2010-01-05', run.stderr.decode('utf-8'))

    def test_deduplicate_sort_and_glob(self):
        first = self.source('b.dat', symbol='00632R')
        second = self.source('a.dat')
        run = self.run_cli('convert', '*.dat', first, '--output', self.output)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(run.stdout, b'')
        self.assertEqual(self.output.read_bytes(), HEADER + DAILY + DAILY.replace(b'0050', b'00632R'))
        run = self.run_cli('convert', '?.dat')
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(run.stdout, self.output.read_bytes())
        self.assertTrue(second.exists())

    def assert_failure(self, paths, *messages):
        self.output.write_bytes(b'existing output\n')
        run = self.run_cli('convert', *paths, '--output', self.output)
        self.assertEqual(run.returncode, 2, run.stderr)
        self.assertEqual(run.stdout, b'')
        error = run.stderr.decode('utf-8')
        self.assertNotIn('Traceback', error)
        for message in messages:
            self.assertIn(str(message), error)
        self.assertEqual(self.output.read_bytes(), b'existing output\n')
        self.assertEqual(list(self.directory.glob('.twse_audit_*')), [])
        self.output.unlink()
        run = self.run_cli('convert', *paths, '--output', self.output)
        self.assertEqual(run.returncode, 2, run.stderr)
        self.assertFalse(self.output.exists())

    def test_conflict_names_both_files(self):
        first = self.source('first.dat')
        row = ROW.copy()
        row[6] = '31.00'
        second = self.source('second.dat', rows=[row])
        self.assert_failure([first, second], first, second)

    def test_bad_inputs_preserve_output(self):
        cases = [dict(title='not a title'), dict(fields=FIELDS[1:]),
                 dict(json_file=True, stat='no data')]
        for index, value in [(0, '99/02/04'), (0, 'bad date'), (3, 'bad'),
                             (3, 'NaN'), (1, 'bad'), (1, '1.5')]:
            row = ROW.copy()
            row[index] = value
            cases.append(dict(rows=[row]))
        cases.append(dict(rows=[ROW[:3]]))
        for case in cases:
            with self.subTest(case=case):
                path = self.source(**case)
                self.assert_failure([path], path)
                if 'rows' in case:
                    run = self.run_cli('convert', path)
                    self.assertIn(':3:', run.stderr.decode('utf-8'))

    def test_unmatched_glob_and_missing_file(self):
        self.assert_failure(['absent*.csv'], 'absent*.csv')
        self.assert_failure(['absent.csv'], 'absent.csv')

    def test_output_cannot_be_input_or_glob_match(self):
        path = self.source()
        original = path.read_bytes()
        for argument in [path, '*.dat']:
            run = self.run_cli('convert', argument, '--output', path)
            self.assertEqual(run.returncode, 2, run.stderr)
            self.assertEqual(path.read_bytes(), original)

    def test_convert_output_is_audit_input(self):
        run = self.run_cli('convert', self.source(), '--output', self.output)
        self.assertEqual(run.returncode, 0, run.stderr)
        calendar = self.directory / 'calendar.csv'
        calendar.write_text('date,status,source\n2010-01-04,open,synthetic\n', encoding='utf-8')
        run = self.run_cli('--csv', self.output, '--calendar', calendar,
                           '--start', '2010-01-04', '--end', '2010-01-04')
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(json.loads(run.stdout)['issues'], [])

    def test_ohlc_validity_left_to_audit(self):
        row = ROW.copy()
        row[4] = '1.00'
        run = self.run_cli('convert', self.source(rows=[row]))
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn(b',1.00,', run.stdout)

    def test_json_invalid_structure_and_row_diagnostics(self):
        path = self.source(json_file=True)
        original = json.loads(path.read_text(encoding='utf-8-sig'))
        bad_row = ROW.copy()
        bad_row[3] = 'not a number'
        for changes in [dict(fields=None), dict(data=None), dict(title=None),
                        dict(fields=FIELDS + ['日期']), dict(data=[None]),
                        dict(data=[bad_row]), dict(data=[[123] * len(FIELDS)])]:
            with self.subTest(changes=changes):
                path.write_text(json.dumps({**original, **changes}), encoding='utf-8')
                self.assert_failure([path], path)
                if isinstance(changes.get('data'), list):
                    run = self.run_cli('convert', path)
                    self.assertIn('data[1]', run.stderr.decode('utf-8'))
        for content in ['{bad json', '[]', '']:
            with self.subTest(content=content):
                path.write_text(content, encoding='utf-8')
                self.assert_failure([path], path)

    def test_three_digit_year_and_price_commas(self):
        row = ROW.copy()
        row[0] = '107/12/03'
        row[3:7] = ['1,030.00', '1,033.000', '1,029.0', '1,032.00']
        run = self.run_cli('convert', self.source(
            title='107年12月 0050 虛構基金    各日成交資訊', rows=[row]))
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(run.stdout, HEADER +
                         b'2018-12-03,0050,1030.00,1033.000,1029.0,1032.00,1234\n')

    def test_empty_no_trade_output_and_partial_price_marker(self):
        row = ROW.copy()
        row[3] = '--'
        run = self.run_cli('convert', self.source(rows=[row]))
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(run.stdout, HEADER)
        self.assertIn(b'0050', run.stderr)
        self.assertIn(b'2010-01-04', run.stderr)

    def test_failed_replace_preserves_output_and_cleans_temp(self):
        path = self.source()
        self.output.write_bytes(b'existing output\n')
        with patch('twse_audit.cli.Path.replace', side_effect=OSError('synthetic failure')):
            with patch('sys.stderr', io.StringIO()) as error:
                code = convert_main([str(path), '--output', str(self.output)])
        self.assertEqual(code, 2)
        self.assertIn('synthetic failure', error.getvalue())
        self.assertEqual(self.output.read_bytes(), b'existing output\n')
        self.assertEqual(list(self.directory.glob('.twse_audit_*')), [])


if __name__ == '__main__':
    unittest.main()
