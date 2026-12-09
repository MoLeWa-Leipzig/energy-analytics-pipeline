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

"""Profile coverage and valid empty outputs."""

import unittest
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd

from src.gold_transformations.profile_tables.main import build_gold_profile_tables
from support.contract_manifest import GOLD_MANIFEST
from support.gold_fixtures import gold_frame, gold_test_paths, write_main, write_silver_devices
from support.isolation import tree_snapshot


class EmptyIntervalProfileTests(unittest.TestCase):
    def setUp(self) -> None:
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.root = Path(stack.enter_context(TemporaryDirectory(prefix='energy-pipeline-empty-profile-'))).resolve()
        stack.enter_context(gold_test_paths(self.root))

    def test_real_empty_silver_files_allow_full_profile_runner_and_replay(self) -> None:
        """Real header-only Silver CSVs produce all five empty Gold profile files."""
        write_silver_devices(self.root, {'5min': gold_frame([]), '15min': gold_frame([], resolution='15min')})
        write_main(self.root, [], power=[], energy=[], interpolation=[])
        silver_before = tree_snapshot(self.root / 'silver')
        build_gold_profile_tables()
        expected = {relative for relative in GOLD_MANIFEST if relative.startswith('profile_tables/')}
        gold = self.root / 'gold'
        actual = {path.relative_to(gold).as_posix() for path in gold.rglob('*.csv')}
        self.assertEqual(actual, expected)
        for relative in expected:
            frame = pd.read_csv(gold / relative)
            self.assertTrue(frame.empty, relative)
            self.assertEqual(tuple(frame), GOLD_MANIFEST[relative][0])
        output_before = tree_snapshot(gold)
        build_gold_profile_tables()
        self.assertEqual(tree_snapshot(gold), output_before)
        self.assertEqual(tree_snapshot(self.root / 'silver'), silver_before)


if __name__ == '__main__':
    unittest.main()
