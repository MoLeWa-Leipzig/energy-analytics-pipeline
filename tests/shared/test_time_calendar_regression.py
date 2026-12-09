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

"""Known UTC identity, copy semantics and literal calendar expectations."""

import unittest
from io import StringIO

import pandas as pd

from src.gold_transformations import calendar_columns as calendar
from src.silver_transformations.time_columns import normalise_silver_time_columns
from support import labels as display


class SilverTimeRegressionTests(unittest.TestCase):
    def test_known_autumn_instants_survive_csv_and_utc_join_without_cross_matching(self) -> None:
        source = pd.DataFrame({'time_utc': ['2025-10-26 00:30', '2025-10-26 01:30'], 'power_w': [120.0, 240.0]})
        result = normalise_silver_time_columns(source)
        self.assertEqual(result['time_local'].tolist(), [pd.Timestamp('2025-10-26 02:30')] * 2)
        self.assertEqual(
            result['time_utc'].tolist(), [pd.Timestamp('2025-10-26 00:30'), pd.Timestamp('2025-10-26 01:30')]
        )
        restored = pd.read_csv(StringIO(result.to_csv(index=False)), parse_dates=['time_utc', 'time_local'])
        expected = pd.DataFrame(
            {
                'time_utc': pd.to_datetime(['2025-10-26 00:30', '2025-10-26 01:30']),
                'reference': ['first', 'second'],
            }
        )
        joined = restored.merge(expected, on='time_utc', validate='one_to_one')
        self.assertEqual(joined['power_w'].tolist(), [120.0, 240.0])
        self.assertEqual(joined['reference'].tolist(), ['first', 'second'])
        self.assertEqual(len(joined), 2)


class CalendarRegressionTests(unittest.TestCase):
    def test_all_month_names_and_season_boundaries(self) -> None:
        source = pd.DataFrame({'date': [f'2025-{month:02d}-01' for month in range(1, 13)]})
        result = calendar.add_season_column(calendar.add_month_str(source))
        self.assertEqual(
            result['month_str'].tolist(),
            display.MONTHS,
        )
        self.assertEqual(
            result['season'].tolist(),
            [
                display.WINTER,
                display.WINTER,
                display.SPRING,
                display.SPRING,
                display.SPRING,
                display.SUMMER,
                display.SUMMER,
                display.SUMMER,
                display.AUTUMN,
                display.AUTUMN,
                display.AUTUMN,
                display.WINTER,
            ],
        )
        self.assertEqual(result['season_nr'].tolist(), [1, 1, 2, 2, 2, 3, 3, 3, 4, 4, 4, 1])

    def test_all_weekday_names_and_weekend_classification(self) -> None:
        source = pd.DataFrame({'date': pd.date_range('2025-01-06', periods=7)})
        result = calendar.add_is_day_type_column(calendar.add_weekday_columns(source), holidays=[])
        self.assertEqual(result['weekday'].tolist(), [0, 1, 2, 3, 4, 5, 6])
        self.assertEqual(result['weekday_str'].tolist(), display.WEEKDAYS)
        self.assertEqual(result['day_type'].tolist(), [display.WORKDAY] * 5 + [display.WEEKEND] * 2)
        self.assertNotIn('is_workday', result.columns)

    def test_shift_edges(self) -> None:
        timestamps = pd.to_datetime(
            [
                '2025-01-01 05:59',
                '2025-01-01 06:00',
                '2025-01-01 13:59',
                '2025-01-01 14:00',
                '2025-01-01 21:59',
                '2025-01-01 22:00',
                '2025-01-01 23:59',
                '2025-01-02 00:00',
            ]
        )
        self.assertEqual(
            [calendar.get_shift(hour) for hour in timestamps.hour],
            [
                display.NIGHT_SHIFT,
                display.EARLY_SHIFT,
                display.EARLY_SHIFT,
                display.LATE_SHIFT,
                display.LATE_SHIFT,
                display.NIGHT_SHIFT,
                display.NIGHT_SHIFT,
                display.NIGHT_SHIFT,
            ],
        )


if __name__ == '__main__':
    unittest.main()
