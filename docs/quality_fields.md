# Data quality fields

Silver and Gold outputs use flags to record missing or interpolated inputs.
Coverage ratios show how many scheduled intervals have usable data. Partial
aggregates can still contain numeric values. A blank flag means its status
is unknown.

## Fields

| Field                        | Where it appears                                                      | Meaning                                                                                                                                                                                    |
|------------------------------|-----------------------------------------------------------------------|--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| `has_incomplete_input`       | Silver devices and solar, Gold consumption and site peaks             | One or more expected inputs were missing or incomplete. Aggregates can retain the values that were available.                                                                              |
| `has_incomplete_total_input` | Gold peak device comparisons                                          | The site-total average for the peak window had incomplete inputs.                                                                                                                          |
| `has_interpolated_input`     | Silver main consumption, Gold site peaks                              | An input was interpolated. Gold carries the flag into the 15-minute peak window.                                                                                                           |
| `is_low_coverage_day`        | Silver devices and main consumption, Gold daily and plain consumption | More than 180 minutes are missing under the applicable daily check. See the coverage rules below.                                                                                          |
| `contains_low_coverage_day`  | Silver weekly and monthly main consumption                            | True if any day is flagged. False if every day was assessed and none were flagged. Otherwise unknown.                                                                                      |
| `energy_coverage_ratio`      | Gold daily consumption by device                                      | Complete five-minute energy slots divided by scheduled slots for the day. Remainder rows use site-total coverage.                                                                          |
| `power_coverage_ratio`       | Gold daily variability and utilisation                                | Complete five-minute power slots divided by scheduled slots for the day.                                                                                                                   |
| `sample_coverage_ratio`      | Gold seasonal-hourly and shift profiles                               | Complete five-minute power slots divided by scheduled slots for the dates counted in `sample_days`.                                                                                        |
| `hp_coverage_ratio`          | Gold daily heat-pump/PV alignment                                     | Complete five-minute heat-pump power slots divided by scheduled slots for the day.                                                                                                         |
| `pv_coverage_ratio`          | Silver solar, Gold daily heat-pump/PV alignment                       | Silver counts complete five-minute energy and power slots in the period. Gold counts available five-minute total-PV power slots for the day. Each count is divided by its scheduled slots. |
| `has_missing_pv_data`        | Gold EV charging events and daily heat-pump/PV alignment              | At least one interval in the event or day has no aligned PV power value.                                                                                                                   |

## Calculation and policy boundaries

- **Complete intervals.** A slot counts as complete when the relevant value is
  present and `has_incomplete_input` is explicitly false.
- **Daily coverage.** Daily ratios use the full scheduled Berlin reporting day.
  In Silver, the device flag counts missing minutes within its generated series.
  The site flag counts missing grid intervals across the scheduled day. Gold
  daily consumption flags a date if Silver flagged it or if more than 180 minutes
  of the full reporting day lack complete five-minute energy slots. When
  Silver has no known flag and the full-day check passes, the Gold flag is
  blank. Remainder rows inherit the site's flag and ratio.
- **Profile coverage.** `sample_days` counts dates with available power at
  valid local times for the device and hour or shift. Suppose the 10:00–11:00
  profile uses readings from Monday and Tuesday. Each date has 12 scheduled
  five-minute slots. If Monday has 12 complete readings and Tuesday has six,
  `sample_days` is 2 and coverage is 18 out of 24 slots (75%). Dates with no
  power readings during that hour are excluded.
- **PV coverage.** A five-minute total requires observations from every expected
  plant. Measured zero counts as present. If Gold finds no matching PV date,
  daily PV coverage is unknown.
- **Daylight saving.** Both occurrences of the repeated autumn hour are combined
  into the same local reporting slots. A regular or autumn reporting day has
  288 five-minute slots (96 quarter-hours), and a spring day has 276 (92). Use
  native measurement timestamps for physical peaks and elapsed durations.

## Implementation references

- [Shared coverage and missing-PV helpers](../src/quality_metrics.py)
- [Device aggregation and logger backfill](../src/silver_transformations/single_consumers/resolution_outputs.py)
- [Solar aggregation and coverage](../src/silver_transformations/solar_plants/aggregation.py)
- [Main-consumption day assessment](../src/silver_transformations/main_consumption/resolution_outputs.py)
- [Gold daily coverage and comparison dates](../src/gold_transformations/base_tables/consumption_daily.py)
- [Peak device comparisons](../src/gold_transformations/domain_tables/peak_analytics/main.py)
