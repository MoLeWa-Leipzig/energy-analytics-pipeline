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

"""Real CSV blanks are unknown quality, not clean."""

import csv
import unittest
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd
from numpy.testing import assert_allclose

from src.gold_transformations.domain_tables.ev_charging import build_gold_ev_charging_tables
from src.gold_transformations.domain_tables.peak_analytics.main import build_gold_peak_analytics_tables
from src.gold_transformations.profile_tables.main import build_gold_profile_tables
from support import labels as display
from support.contract_manifest import GOLD_MANIFEST
from support.domain_fixtures import domain_test_paths
from support.gold_fixtures import gold_frame, write_main, write_silver_devices
from support.isolation import tree_snapshot

LABELS = [display.EV_CHARGER, display.HEAT_PUMP, display.COMPRESSOR]


class BlankQualityFlagTests(unittest.TestCase):
    def setUp(self) -> None:
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.root = Path(stack.enter_context(TemporaryDirectory(prefix='energy-pipeline-blank-quality-'))).resolve()
        stack.enter_context(domain_test_paths(self.root))
        five_times = pd.date_range('2025-02-03 12:05', periods=12, freq='5min')
        quarter_times = pd.date_range('2025-02-03 12:15', periods=4, freq='15min')
        write_silver_devices(
            self.root,
            {
                '5min': gold_frame(
                    five_times,
                    power=6000,
                    energy=500,
                    flags=[False, False, None, True, False, False] + [True] * 6,
                ),
                '15min': gold_frame(
                    quarter_times,
                    power=[6000, 999000, 888000, 12000],
                    energy=[1500, 249750, 222000, 3000],
                    resolution='15min',
                    flags=[False, None, True, False],
                ),
            },
        )
        path = write_main(self.root, five_times, power=24, energy=2)
        main = pd.read_csv(path)
        main['imported_power_kw'] = 24
        main.to_csv(path, index=False)
        pv = self.root / 'silver/solar/total_solar_5min.csv'
        pv.parent.mkdir(parents=True)
        gold_frame(five_times, device=display.SOLAR_PV, power=3600, energy=300).to_csv(pv, index=False)
        source = self.root / 'silver/single_consumers/ev_charger/datasets/ev_charger_consumption_15min.csv'
        with source.open(encoding='utf-8', newline='') as stream:
            flags = [row['has_incomplete_input'] for row in csv.DictReader(stream)]
        self.assertEqual(flags, ['False', '', 'True', 'False'])
        self.source_before = tree_snapshot(self.root / 'silver')

    def assert_source_preserved(self) -> None:
        self.assertEqual(tree_snapshot(self.root / 'silver'), self.source_before)

    def test_csv_blank_and_true_flags_do_not_enter_saved_interval_profiles(self) -> None:
        """All three devices retain only the two known-clean quarters."""
        build_gold_profile_tables()
        path = self.root / 'gold/profile_tables/gold_profile_interval.csv'
        result = pd.read_csv(path)
        self.assertEqual(tuple(result), GOLD_MANIFEST['profile_tables/gold_profile_interval.csv'][0])
        for device in LABELS:
            with self.subTest(device=device):
                quarters = result.loc[(result.device == device) & (result.resolution == '15min')].sort_values(
                    'interval_time'
                )
                self.assertEqual(quarters['interval_time'].tolist(), ['12:15', '13:00'])
                self.assertEqual(quarters['n_samples'].tolist(), [1, 1])
                assert_allclose(quarters['avg_power_kw'], [6, 12], rtol=1e-10, atol=1e-9)
                assert_allclose(quarters['avg_energy_kwh'], [1.5, 3], rtol=1e-10, atol=1e-9)
        self.assert_source_preserved()

    def test_csv_blank_splits_events_instead_of_counting_unknown_slot(self) -> None:
        """Blank/true flags split known-clean pairs into two ten-minute events."""
        build_gold_ev_charging_tables()
        relative = 'domain_tables/ev_charging/gold_ev_charging_events.csv'
        events = pd.read_csv(self.root / 'gold' / relative)
        self.assertEqual(tuple(events), GOLD_MANIFEST[relative][0])
        self.assertEqual(
            events['event_id'].tolist(), ['ev_charger_20250203T120500', 'ev_charger_20250203T122500']
        )
        self.assertEqual(events['start_time'].tolist(), ['2025-02-03 12:05:00', '2025-02-03 12:25:00'])
        self.assertEqual(events['end_time'].tolist(), ['2025-02-03 12:10:00', '2025-02-03 12:30:00'])
        assert_allclose(events['duration_min'], [10, 10], rtol=1e-10, atol=1e-9)
        assert_allclose(events['energy_kwh'], [1, 1], rtol=1e-10, atol=1e-9)
        assert_allclose(events['pv_alignment_kwh'], [0.6, 0.6], rtol=1e-10, atol=1e-9)
        self.assertFalse(events['has_missing_pv_data'].any())
        self.assert_source_preserved()

    def test_csv_blank_and_true_flags_do_not_enter_device_contributions(self) -> None:
        """Retain clean device quarters and independent site/PV contributions."""
        build_gold_peak_analytics_tables()
        relative = 'domain_tables/peak_analytics/gold_consumption_peak_classification_by_device_15min.csv'
        result = pd.read_csv(self.root / 'gold' / relative)
        self.assertEqual(tuple(result), GOLD_MANIFEST[relative][0])
        for device in LABELS:
            with self.subTest(device=device):
                rows = result.loc[result.device == device].sort_values('time_local')
                self.assertEqual(rows['time_local'].tolist(), ['2025-02-03 12:15:00', '2025-02-03 13:00:00'])
                assert_allclose(rows['device_kw_avg'], [6, 12], rtol=1e-10, atol=1e-9)
                assert_allclose(rows['total_kw_avg'], [24, 24], rtol=1e-10, atol=1e-9)
        self.assertEqual(
            result['device'].value_counts().to_dict(),
            {display.SITE_TOTAL: 4, display.SOLAR_PV: 4, **dict.fromkeys(LABELS, 2)},
        )
        self.assert_source_preserved()


if __name__ == '__main__':
    unittest.main()
