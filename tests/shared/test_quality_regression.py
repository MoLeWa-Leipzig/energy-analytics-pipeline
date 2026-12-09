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

"""Independent calendar counts, completeness truth tables and strict limits."""

import unittest

import pandas as pd
from pandas.testing import assert_series_equal

from src.quality_metrics import (
    complete_interval_mask,
    exceeds_daily_missing_minutes,
    expected_slots_for_local_date,
    local_day_slots,
)


class QualityRegressionTests(unittest.TestCase):
    def test_5_and_15_minute_normal_and_clock_change_days(self) -> None:
        for date, count5, count15, first_utc in (
            ('2025-03-30', 276, 92, '2025-03-29 23:00'),
            ('2025-03-31', 288, 96, '2025-03-30 22:00'),
            ('2025-10-26', 288, 96, '2025-10-25 22:00'),
        ):
            for interval, expected in ((5, count5), (15, count15)):
                with self.subTest(date=date, interval=interval):
                    slots = local_day_slots(date, interval)
                    self.assertEqual(len(slots), expected)
                    self.assertEqual(expected_slots_for_local_date(date, interval), expected)
                    self.assertEqual(slots[0].tz_convert('UTC'), pd.Timestamp(first_utc, tz='UTC'))
                    self.assertTrue(slots.is_unique)
                    self.assertTrue(slots.is_monotonic_increasing)
                    self.assertEqual(set(slots.date), {pd.Timestamp(date).date()})
                    self.assertTrue(slots.tz_localize(None).is_unique)
                    self.assertEqual(slots[-1].strftime('%H:%M'), '23:55' if interval == 5 else '23:45')

    def test_complete_values_require_explicit_false_flag_and_preserve_zero(self) -> None:
        index = [90, 30, 70, 10, 50, 20]
        values = pd.Series([0.0, 120.0, None, 120.0, 0.0, None], index=index)
        flags = pd.Series([False, True, False, pd.NA, pd.NA, True], index=index, dtype='boolean')
        before_values, before_flags = values.copy(), flags.copy()
        result = complete_interval_mask(values, flags)
        self.assertEqual(result.tolist(), [True, False, False, False, False, False])
        self.assertEqual(result.index.tolist(), index)
        assert_series_equal(values, before_values)
        assert_series_equal(flags, before_flags)
        self.assertEqual(
            complete_interval_mask(pd.Series([], dtype='float64'), pd.Series([], dtype='boolean')).tolist(), []
        )
        # Ordinary bool and object flags use the same explicit-completeness rule.
        for flag_values in ([False, True], [False, None]):
            self.assertEqual(
                complete_interval_mask(pd.Series([0.0, 120.0]), pd.Series(flag_values)).tolist(), [True, False]
            )

    def test_three_hour_threshold_is_strict_on_normal_and_clock_change_days(self) -> None:
        for interval, counts in ((5, [276, 288, 288]), (15, [92, 96, 96])):
            for date, expected in zip(['2025-03-30', '2025-03-31', '2025-10-26'], counts):
                with self.subTest(date=date, interval=interval):
                    at_boundary = expected - 180 // interval
                    dates = pd.Series([date] * 3)
                    valid = pd.Series([expected, at_boundary, at_boundary - 1])
                    self.assertEqual(
                        exceeds_daily_missing_minutes(dates, valid, interval).tolist(), [False, False, True]
                    )


if __name__ == '__main__':
    unittest.main()
