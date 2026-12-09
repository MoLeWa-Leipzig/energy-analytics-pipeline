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

"""Site diagnostics belong in real reports, with concise and truthful console links."""

import logging
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd
from pandas.testing import assert_frame_equal

from src.silver_transformations.main_consumption.io import print_missing_days


class _ReportReferenceObserver(logging.Handler):
    def __init__(self, path: Path) -> None:
        super().__init__()
        self.path = path
        self.contents_at_reference = []

    def emit(self, record: logging.LogRecord) -> None:
        if self.path.name in record.getMessage():
            self.contents_at_reference.append(self.path.read_text() if self.path.is_file() else None)


class SiteLoggingReportTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = TemporaryDirectory(prefix='energy-pipeline-site-reports-')
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()

    def test_calendar_report_keeps_missing_dates_out_of_normal_console(self) -> None:
        source = pd.DataFrame({'stamp': ['2025-01-03 12:00', '2025-01-01 23:00', '2025-01-03 12:00']})
        original = source.copy(deep=True)
        report = self.root / 'calendar.txt'
        observer = _ReportReferenceObserver(report)
        logger = logging.getLogger('energy_pipeline.site.io')
        with self.assertLogs(logger, level='INFO') as output:
            logger.addHandler(observer)
            try:
                self.assertIsNone(print_missing_days(source, ts_col='stamp', report_path=report))
            finally:
                logger.removeHandler(observer)
        expected = (
            'Calendar coverage within the observed timestamp span only\n'
            'Missing 1 calendar day(s) in the source data.\n2025-01-02\n'
        )
        self.assertEqual(report.read_text(), expected)
        self.assertEqual(observer.contents_at_reference, [expected])
        self.assertEqual(
            [record.getMessage() for record in output.records],
            ['Missing 1 calendar day(s) in the source data; details: calendar.txt'],
        )
        self.assertEqual(output.records[0].levelno, logging.WARNING)
        assert_frame_equal(source, original)


if __name__ == '__main__':
    unittest.main()
