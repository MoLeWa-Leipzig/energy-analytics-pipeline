# Electricity use at an industrial site

These Power BI charts present three analyses from the project. They
summarise measurements collected at the site in 2025. The
[synthetic example](../data_example/README.md) uses invented data to
demonstrate the calculations without disclosing the original readings.

## Estimating site demand

While the solar generation and grid import readings showed how much
electricity the site produced and purchased, direct measurements of total
site consumption and solar exports were unavailable.

**So how much electricity did the site actually use?** When grid imports fell
to zero, the site could have used all the solar energy it generated or
exported some of it. Both situations would give the same readings. Simply
adding all solar generation to grid imports would count exported energy
as consumption. With the available readings, **total site consumption and
solar exports could only be estimated**.

The grid meter recorded imports every 15 minutes. The two photovoltaic
(PV) systems reported generation every five minutes. In the
[Silver pipeline](pipelines/silver-main-consumption.md), each quarter-hour's
imported energy was split equally across three five-minute intervals and
matched to the corresponding solar readings. This preserved the measured
energy total but could not capture changes in grid imports within the
quarter-hour.

The method for [estimating site demand](../src/silver_transformations/main_consumption/solar_enrichment.py)
depended on whether the site drew power from the grid.

- **When the site drew power from the grid**, estimated demand equalled
  grid imports plus solar generation, assuming all solar power was used on site.
- **When grid imports fell to zero**, demand was estimated from similar
  periods with grid imports. The estimate was capped at the available
  solar output, with any surplus counted as export.

Suppose the site drew no grid power at noon on a Tuesday. The starting
point was the median demand for other Tuesdays at noon when the site
drew grid power. If there were fewer than ten readings and the Tuesday
was a workday, the comparison was extended to noon on all workdays.
If there were still fewer than ten, the estimate was the median across
all periods with grid imports.

If the site needed grid power mainly on busy Tuesdays, those readings
could overstate demand on a quieter Tuesday. That would assign too much
of the solar generation to on-site use and too little to exports.

The demand estimate showed how much solar power contributed to the site's
electricity supply throughout the day. In Power BI, readings flagged
as interpolated were excluded. Average site demand, grid imports and
solar generation were then calculated for each five-minute slot, with
workdays grouped separately from weekends and public holidays.

The **gap between estimated site demand and grid import** (the two blue
lines) represents the estimated solar power used on site. The dashed
orange line shows total solar generation.

![Average estimated site demand, grid import and solar output by time of day on workdays and on weekends and public holidays.](images/daily-load-profiles.png)

*On workdays, estimated demand stays high around midday while grid imports
fall. On weekends and public holidays, average solar output exceeds
estimated demand around noon, suggesting a surplus available for export.*

## Comparing devices on the same dates

The compressor, heat pump and EV charger were monitored over different
periods, and some sensors had longer gaps and less reliable readings than
others. Comparing averages from different dates could overstate or
understate each device's share of total site consumption. **How could devices
with varying data quality and measurement coverage be compared fairly with
one another and with the site as a whole?**

The Gold tables include partial daily totals and the proportion of each
day covered by meter readings. In the [comparison calendar](pipelines/gold-base-tables.md#downstream-notes),
a date was marked as eligible only if the site and all three devices had
daily totals and passed the [coverage checks](quality_fields.md).

In Power BI, the daily totals were matched to the calendar by date.
The averages for workdays and for weekends and public holidays were
calculated using only the shared dates. This allowed a fair comparison
despite the gaps, although the sample may not reflect year-round
consumption patterns.

![Average daily electricity use on the shared dates. Estimated site consumption averaged 674 kWh on workdays and 88 kWh on weekends and public holidays.](images/device-comparison.png)

*The compressor averaged 197 kWh per workday and almost zero on other days.
The heat pump used nearly as much on weekends and public holidays as on
workdays (24 versus 27 kWh per day).*

## When grid import peaks

**If you wanted to lower network costs by reducing peak grid imports,
which hours would you investigate first?** The average profiles in the
first chart can hide short peaks. The site may draw less power from the
grid during a busy, sunny hour than during a quieter hour before sunrise.

In Gold, 15-minute averages were [classified](../src/gold_transformations/domain_tables/peak_analytics/peak_classification_tables.py)
separately for grid import and site demand. For grid imports, the 90th,
95th and 99th percentiles of the year's readings set the thresholds for
the **elevated**, **high** and **very high** bands, respectively. The
very high band contains roughly the top 1% of readings.

In the Power BI chart, each bar shows the total number of intervals in each
band for that hour of the day. An hour of sustained high imports could
contribute four intervals to the chart.

![Stacked counts of elevated, high and very high grid imports by hour. The tallest bars are at 7, 8 and 10 am.](images/grid-import-peaks.png)

*Very high grid imports were most frequent in the morning. The 8 am bar
includes 71 intervals in this band, more than any other hour.*

The [synthetic example](../data_example/README.md#assess-a-peak-shaving-opportunity)
illustrates how individual device readings can help identify opportunities
to reduce peak grid imports.
