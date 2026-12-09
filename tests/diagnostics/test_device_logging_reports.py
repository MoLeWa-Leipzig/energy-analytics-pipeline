# Copyright 2026 Universität Leipzig
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Device reports preserve existing analysis while keeping normal console output brief."""

import logging
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd
from numpy.testing import assert_allclose

from src.silver_transformations.single_consumers.main import _device_analysis_report, run_single_consumers_pipeline
from support.consumer_fixtures import FINAL_COLUMNS, write_device_smoke


class _ReferenceObserver(logging.Handler):
    def __init__(self, path: Path) -> None:
        super().__init__()
        self.path = path
        self.contents = []

    def emit(self, record: logging.LogRecord) -> None:
        if self.path.name in record.getMessage():
            self.contents.append(self.path.read_text() if self.path.is_file() else None)


class DeviceLoggingReportTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = TemporaryDirectory(prefix='energy-pipeline-device-reports-')
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.bronze = self.root / 'bronze'
        self.silver = self.root / 'silver'

    def test_phase_and_gap_statistics_are_saved_before_console_reference(self) -> None:
        write_device_smoke(self.bronze, 'ev_charger')
        report = self.silver / 'ev_charger/raw_inventory/ev_charger_analysis.txt'
        observer = _ReferenceObserver(report)
        logger = logging.getLogger('energy_pipeline.devices')
        with self.assertLogs(logger, level='INFO') as output:
            logger.addHandler(observer)
            try:
                self.assertIsNone(run_single_consumers_pipeline(str(self.bronze), str(self.silver)))
            finally:
                logger.removeHandler(observer)
        text = report.read_text()
        self.assertEqual(observer.contents, [text])
        for phase, mean in [('a', -100), ('b', 200), ('c', 300)]:
            section = text.split(f'Summary for root.egy_watt_{phase}:\n', 1)[1].split('\n\n', 1)[0]
            values = {
                parts[0]: float(parts[1])
                for line in section.splitlines()
                if len(parts := line.split()) == 2 and parts[0] in {'count', 'mean', 'min', 'max'}
            }
            self.assertEqual(values['count'], 60)
            assert_allclose([values['mean'], values['min'], values['max']], [mean] * 3, rtol=1e-10, atol=1e-9)
        section = text.split('Summary statistics:\n', 1)[1].split('[time_gaps] Most common', 1)[0]
        values = {
            parts[0]: float(parts[1])
            for line in section.splitlines()
            if len(parts := line.split()) == 2
            and parts[0] in {'n_rows', 'n_gaps', 'min_gap_s', 'max_gap_s', 'nominal_step_s', 'share_nominal'}
        }
        self.assertEqual(
            values,
            {
                'n_rows': 60.0,
                'n_gaps': 59.0,
                'min_gap_s': 30.0,
                'max_gap_s': 30.0,
                'nominal_step_s': 30.0,
                'share_nominal': 1.0,
            },
        )
        self.assertIn('Largest detected gaps:', text)
        self.assertRegex(text, r'\(20\.0,\s*30\.0\]\s+59')
        console = '\n'.join(record.getMessage() for record in output.records)
        for detail in ('Summary for', 'Summary statistics:', 'Gap histogram:', '-> power_w='):
            self.assertNotIn(detail, console)
        self.assertNotIn(str(self.root), console + text)
        final = pd.read_csv(self.silver / 'ev_charger/datasets/ev_charger_consumption_5min.csv')
        self.assertEqual(final.columns.tolist(), FINAL_COLUMNS)
        assert_allclose(final['power_w'], [600] * 6, rtol=1e-10, atol=1e-9)
        assert_allclose(final['energy_wh'], [50] * 6, rtol=1e-10, atol=1e-9)

    def test_report_write_error_is_visible_and_has_no_saved_reference(self) -> None:
        blocked = self.root / 'blocked'
        blocked.write_text('invented sentinel', encoding='utf-8')
        report = blocked / 'analysis.txt'
        analysis = logging.getLogger('energy_pipeline.devices.analysis')
        before = (tuple(analysis.handlers), analysis.level, analysis.propagate)
        observer = _ReferenceObserver(report)
        logger = logging.getLogger('energy_pipeline.devices')
        logger.addHandler(observer)
        level = logger.level
        logger.setLevel(logging.INFO)
        try:
            with self.assertRaises(OSError):
                with _device_analysis_report(report, 'invented'):
                    analysis.debug('Existing analysis detail')
        finally:
            logger.removeHandler(observer)
            logger.setLevel(level)
        self.assertEqual(observer.contents, [])
        self.assertEqual((tuple(analysis.handlers), analysis.level, analysis.propagate), before)
        self.assertEqual(blocked.read_text(), 'invented sentinel')


if __name__ == '__main__':
    unittest.main()
