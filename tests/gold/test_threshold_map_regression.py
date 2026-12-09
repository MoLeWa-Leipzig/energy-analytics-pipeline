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

"""Explicit threshold maps must cover the devices being analysed."""

import unittest
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd
from pandas.testing import assert_frame_equal

from src.gold_transformations.domain_tables.device_statistics.usage_patterns import (
    _build_gold_utilisation_daily,
    _build_gold_variability_daily,
)
from src.gold_transformations.domain_tables.ev_charging import _build_gold_ev_charging_events
from src.gold_transformations.domain_tables.heat_pump_pv_alignment import _build_gold_hp_pv_alignment_daily
from support import labels as display
from support.domain_fixtures import domain_test_paths
from support.gold_fixtures import gold_frame


class ThresholdMapTests(unittest.TestCase):
    def setUp(self) -> None:
        stack = ExitStack()
        self.addCleanup(stack.close)
        root = Path(stack.enter_context(TemporaryDirectory(prefix='energy-pipeline-threshold-map-')))
        stack.enter_context(domain_test_paths(root))
        self.times = pd.date_range('2025-02-03 12:00', periods=2, freq='5min')

    def test_empty_wrong_device_and_partial_maps_fail_without_suppressing_sessions(self) -> None:
        """Missing threshold names are reported instead of returning zero/partial events."""
        source = gold_frame(self.times, power=6000, energy=500)
        both = pd.concat([source, gold_frame(self.times, device='charger_b', power=12000, energy=1000)])
        for frame, thresholds, missing in [
            (source, {}, display.EV_CHARGER),
            (source, {display.HEAT_PUMP: 0.5}, display.EV_CHARGER),
            (both, {display.EV_CHARGER: 0.5}, 'charger_b'),
        ]:
            with self.subTest(thresholds=thresholds, devices=frame['device'].unique().tolist()):
                before, before_map = frame.copy(deep=True), dict(thresholds)
                with self.assertRaisesRegex(ValueError, f'Missing device thresholds.*{missing}'):
                    _build_gold_ev_charging_events(frame, device_thresholds_kw=thresholds)
                assert_frame_equal(frame, before)
                self.assertEqual(thresholds, before_map)

    def test_missing_threshold_fails_instead_of_hiding_the_outside_pv_peak(self) -> None:
        """Empty settings or settings for another device raise an error for an observed heat-pump peak."""
        hp = gold_frame(self.times, device=display.HEAT_PUMP, power=6000, energy=500)
        pv = gold_frame(self.times, power=0)
        for thresholds in [{}, {display.EV_CHARGER: 0.5}]:
            with self.subTest(thresholds=thresholds):
                before_hp, before_pv, before_map = hp.copy(deep=True), pv.copy(deep=True), dict(thresholds)
                with self.assertRaisesRegex(ValueError, f'Missing device thresholds.*{display.HEAT_PUMP}'):
                    _build_gold_hp_pv_alignment_daily(hp, pv, device_thresholds_kw=thresholds)
                assert_frame_equal(hp, before_hp)
                assert_frame_equal(pv, before_pv)
                self.assertEqual(thresholds, before_map)

    def test_both_statistics_tables_reject_missing_device_thresholds(self) -> None:
        """Both tables require thresholds for observed devices before classifying activity."""
        source = pd.concat(
            [
                gold_frame(self.times, device=label, power=6000, energy=500)
                for label in [display.EV_CHARGER, display.HEAT_PUMP, display.COMPRESSOR]
            ],
            ignore_index=True,
        )
        for builder in [_build_gold_utilisation_daily, _build_gold_variability_daily]:
            for thresholds in [{}, {display.EV_CHARGER: 0.5}]:
                with self.subTest(builder=builder.__name__, thresholds=thresholds):
                    before, before_map = source.copy(deep=True), dict(thresholds)
                    with self.assertRaisesRegex(
                        ValueError, f'Missing device thresholds.*{display.COMPRESSOR}.*{display.HEAT_PUMP}'
                    ):
                        builder(source, device_thresholds_kw=thresholds)
                    assert_frame_equal(source, before)
                    self.assertEqual(thresholds, before_map)


if __name__ == '__main__':
    unittest.main()
