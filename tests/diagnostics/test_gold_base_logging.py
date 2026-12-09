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

"""Gold console references describe existing files without replacing their analysis."""

import unittest
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd
from numpy.testing import assert_allclose

from src.gold_transformations.base_tables.plain_consumption import _build_gold_plain_device_consumption
from support.gold_fixtures import gold_frame, gold_test_paths


class GoldBaseLoggingTests(unittest.TestCase):
    def setUp(self) -> None:
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.root = Path(stack.enter_context(TemporaryDirectory(prefix='energy-pipeline-gold-logs-'))).resolve()
        stack.enter_context(gold_test_paths(self.root))

    def test_later_plain_write_failure_keeps_only_actual_file_messages(self) -> None:
        source = pd.concat(
            [gold_frame(['2025-01-06 06:05']), gold_frame(['2025-01-06 06:15'], resolution='15min')],
            ignore_index=True,
        )
        destination = self.root / 'plain'
        blocked = destination / 'gold_plain_device_consumption_15min.csv'
        blocked.mkdir(parents=True)
        with self.assertLogs('energy_pipeline.gold', level='DEBUG') as output, self.assertRaises(OSError):
            _build_gold_plain_device_consumption(source, destination)
        messages = [record.getMessage() for record in output.records]
        self.assertIn('Saved 1 rows: gold_plain_device_consumption_5min.csv', messages)
        self.assertFalse(any('plain consumption tables:' in message for message in messages))
        self.assertFalse(any(message.startswith('Saved ') and '15min.csv' in message for message in messages))
        first = pd.read_csv(destination / 'gold_plain_device_consumption_5min.csv')
        assert_allclose(first['energy_wh'], [10], rtol=1e-10, atol=1e-9)
        self.assertTrue(blocked.is_dir())


if __name__ == '__main__':
    unittest.main()
