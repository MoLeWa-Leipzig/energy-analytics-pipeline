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

"""EV charging sessions and heat-pump and PV energy accounting."""

import unittest
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd
from numpy.testing import assert_allclose
from pandas.testing import assert_frame_equal

from src.gold_transformations.domain_tables.ev_charging import _build_gold_ev_charging_events
from src.gold_transformations.domain_tables.heat_pump_pv_alignment import (
    _build_gold_hp_pv_alignment_daily,
)
from support import labels as display
from support.contract_manifest import GOLD_MANIFEST
from support.domain_fixtures import domain_test_paths
from support.gold_fixtures import gold_frame


class _AlignmentCase(unittest.TestCase):
    def setUp(self) -> None:
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.root = Path(stack.enter_context(TemporaryDirectory(prefix='energy-pipeline-ev-hp-'))).resolve()
        stack.enter_context(domain_test_paths(self.root))


class ChargingEventTests(_AlignmentCase):
    def test_duplicate_solar_timestamps_are_rejected_before_ev_alignment(self) -> None:
        times = pd.date_range('2025-02-03 12:00', periods=2, freq='5min')
        source = gold_frame(times, power=6000, energy=500)
        pv = gold_frame([times[0], times[0]], power=3000)
        with self.assertRaisesRegex(ValueError, 'Duplicate five-minute Solar timestamps'):
            _build_gold_ev_charging_events(source, pv, {display.EV_CHARGER: 0.5})

    def test_two_on_off_blocks_keep_ids_energy_mean_and_known_pv_bounds(self) -> None:
        """Two observed charging blocks have literal totals and minimum(EV,PV) integration."""
        times = pd.date_range('2025-02-03 12:00', periods=6, freq='5min')
        source = gold_frame(times, power=[0, 6000, 6000, 0, 12000, 12000], energy=[0, 500, 500, 0, 1000, 1000])
        pv = gold_frame(times, power=[999000, 3000, 9000, 999000, 0, np.nan])
        before, before_pv = source.copy(deep=True), pv.copy(deep=True)
        result = _build_gold_ev_charging_events(source.iloc[::-1], pv, {display.EV_CHARGER: 0.5})
        self.assertEqual(tuple(result), GOLD_MANIFEST['domain_tables/ev_charging/gold_ev_charging_events.csv'][0])
        self.assertEqual(
            result['event_id'].tolist(), ['ev_charger_20250203T120500', 'ev_charger_20250203T122000']
        )
        self.assertEqual(result['start_time'].tolist(), [times[1], times[4]])
        self.assertEqual(result['end_time'].tolist(), [times[2], times[5]])
        assert_allclose(result['duration_min'], [10, 10], rtol=1e-10, atol=1e-9)
        assert_allclose(result['energy_kwh'], [1, 2], rtol=1e-10, atol=1e-9)
        assert_allclose(result['avg_power_kw'], [6, 12], rtol=1e-10, atol=1e-9)
        assert_allclose(result['pv_alignment_kwh'], [0.75, 0], rtol=1e-10, atol=1e-9)
        self.assertEqual(result['has_missing_pv_data'].tolist(), [False, True])
        assert_frame_equal(source, before)
        assert_frame_equal(pv, before_pv)

    def test_duration_and_energy_minima_are_inclusive_at_supported_slot_boundaries(self) -> None:
        """Charging sessions qualify at the duration and energy minimums."""
        for slots, expected in [(1, 0), (2, 1), (3, 1)]:
            with self.subTest(slots=slots):
                source = gold_frame(pd.date_range('2025-02-03', periods=slots, freq='5min'), power=6000, energy=500)
                result = _build_gold_ev_charging_events(source, device_thresholds_kw={display.EV_CHARGER: 0.5})
                self.assertEqual(len(result), expected)
                if expected:
                    self.assertEqual(result['duration_min'].iloc[0], slots * 5)
        for watts, energy, expected in [(1788, 149, 0), (1800, 150, 1), (1812, 151, 1)]:
            with self.subTest(energy=energy):
                source = gold_frame(pd.date_range('2025-02-03', periods=2, freq='5min'), power=watts, energy=energy)
                result = _build_gold_ev_charging_events(source, device_thresholds_kw={display.EV_CHARGER: 0.5})
                self.assertEqual(len(result), expected)
                if expected:
                    assert_allclose(result['energy_kwh'], [energy * 2 / 1000], rtol=1e-10, atol=1e-9)

    def test_zero_negative_partial_and_absent_pv_have_literal_covered_energy_and_missingness(self) -> None:
        """Clip negative PV, cap known coverage at EV power and retain explicit missing-PV evidence."""
        times = pd.date_range('2025-02-03', periods=5, freq='5min')
        source = gold_frame(times, power=6000, energy=500)
        for values, energy, missing in [
            ([0] * 5, 0, False),
            ([-1000] * 5, 0, False),
            ([-1000, 0, 3000, 9000, np.nan], 0.75, True),
            (None, 0, True),
        ]:
            with self.subTest(values=values):
                pv = None if values is None else gold_frame(times, power=values)
                events = _build_gold_ev_charging_events(source, pv, {display.EV_CHARGER: 0.5})
                self.assertEqual(len(events), 1)
                self.assertEqual(
                    tuple(events), GOLD_MANIFEST['domain_tables/ev_charging/gold_ev_charging_events.csv'][0]
                )
                row = events.iloc[0]
                assert_allclose(row['pv_alignment_kwh'], energy, rtol=1e-10, atol=1e-9)
                self.assertEqual(bool(row['has_missing_pv_data']), missing)
                self.assertEqual(row['energy_kwh'], 2.5)


class HeatPumpAlignmentTests(_AlignmentCase):
    def test_partition_threshold_equality_partial_quality_and_energy_reconcile(self) -> None:
        """Heat-pump energy is split by the solar threshold, with a separate total for missing solar data."""
        times = pd.date_range('2025-02-03 12:00', periods=4, freq='5min')
        hp = gold_frame(
            times,
            device=display.HEAT_PUMP,
            power=[1200, 2400, 3600, 4800],
            energy=[100, 200, 300, 400],
            flags=pd.array([False, True, pd.NA, False], dtype='boolean'),
        )
        pv = gold_frame(times, device=display.SOLAR_PV, power=[99, 100, 101, np.nan])
        before, before_pv = hp.copy(deep=True), pv.copy(deep=True)
        row = _build_gold_hp_pv_alignment_daily(hp, pv, device_thresholds_kw={display.HEAT_PUMP: 0.5}).iloc[0]
        assert_allclose(
            row[
                ['hp_daily_kwh', 'hp_kwh_during_pv', 'hp_kwh_outside_pv', 'hp_kwh_pv_unknown', 'hp_alignment_ratio']
            ].astype(float),
            [1, 0.5, 0.1, 0.4, 0.5],
            rtol=1e-10,
            atol=1e-9,
        )
        self.assertEqual(row['hp_peak_outside_pv_kw'], 1.2)
        assert_allclose(row['pv_daily_kwh'], 0.025, rtol=1e-10, atol=1e-9)
        assert_allclose(
            row[['hp_coverage_ratio', 'pv_coverage_ratio']].astype(float), [2 / 288, 3 / 288], rtol=0, atol=1e-12
        )
        self.assertTrue(row['has_missing_pv_data'])
        custom = _build_gold_hp_pv_alignment_daily(
            hp, pv, pv_threshold_kw=0.2, device_thresholds_kw={display.HEAT_PUMP: 0.5}
        ).iloc[0]
        assert_allclose(
            custom[['hp_kwh_during_pv', 'hp_kwh_outside_pv', 'hp_kwh_pv_unknown']].astype(float),
            [0, 0.6, 0.4],
            rtol=1e-10,
            atol=1e-9,
        )
        assert_frame_equal(hp, before)
        assert_frame_equal(pv, before_pv)

    def test_zero_hp_energy_has_undefined_ratio_and_no_inactive_outside_peak(self) -> None:
        """Measured zero remains present, but zero-denominator alignment and inactive outside peak are undefined."""
        hp = gold_frame(
            pd.date_range('2025-02-03 00:05', periods=2, freq='5min'), device=display.HEAT_PUMP, power=0, energy=0
        )
        pv = gold_frame(hp['time_local'], power=0, energy=0)
        row = _build_gold_hp_pv_alignment_daily(hp, pv, device_thresholds_kw={display.HEAT_PUMP: 0.5}).iloc[0]
        self.assertEqual(row['hp_daily_kwh'], 0)
        self.assertEqual(row['pv_daily_kwh'], 0)
        self.assertTrue(pd.isna(row['hp_alignment_ratio']))
        self.assertTrue(pd.isna(row['hp_peak_outside_pv_kw']))
        self.assertFalse(row['has_missing_pv_data'])
        assert_allclose(
            row[['hp_coverage_ratio', 'pv_coverage_ratio']].astype(float), [2 / 288, 2 / 288], rtol=0, atol=1e-12
        )


if __name__ == '__main__':
    unittest.main()
