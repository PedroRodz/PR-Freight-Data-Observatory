# Smart agent (insights)

`GET /api/v1/insights` returns statistical findings for the current filters. The code is in
`backend/app/insights.py` (the analysis, pure functions) and `backend/app/dao/insights_dao.py`
(runs it on the filtered flows and caches the result).

It is **not** a language model and it learns nothing. Every sentence comes from a fixed template
filled with numbers from the finding's own `evidence`, so any statement can be checked against the
data, and the same filters always give the same answer.

## What it reports

| Finding | How it is found | Rule that keeps it honest |
|---|---|---|
| Headline | Value and weight for the selected months against the **same months one year earlier** | Seasonality is not mistaken for growth |
| Mode shift | Change in air's share of value | Only if it moved 3 points or more |
| Partner and port movers | Largest rises and falls in dollars (top 3 each way) | Ranked by dollars, not percent; the earlier-period trade must be at least $5 million and 0.5% of the total, and the change at least 10%; otherwise it is counted as "too small to judge" |
| Concentration | Share of value held by the five largest partners | Needs 5 partners |
| Seasonality | Busiest and quietest month against the monthly average | Needs 12 months, and a peak at least 5% above average |
| Partner groups | k-means on standardized partner profiles | See below |

## Partner groups

Each partner country is described by four numbers: size (log of value), air share of value, import
share of value, and value per tonne (log). Features are standardized, so dollars do not outweigh
percentages. The number of groups (2 to 6) is chosen by the silhouette score, with a fixed random
seed so the result is repeatable. Groups are shown only if:

- there are at least 8 partners with a recorded weight,
- the silhouette score is at least 0.25 (otherwise the answer is "no clear groups"), and
- k-means agrees with hierarchical (Ward) clustering (adjusted Rand index at least 0.5).

A partner that ends up alone is reported as standing apart, not as a group.
Partners with no recorded weight (value-only trade) are left out because value per tonne is undefined.

## Limits

- It describes what changed, not why. The response says so, and so does the interface.
- Findings use value (dollars), which includes the value-only "other" category.
- With little history (a few years of monthly data) it deliberately avoids forecasting, decomposition
  and change-point detection, which need long series.
- Both sources now cover 2023 to 2025, so a 2025 window compares everything. If a source ever starts later
  than the other, year-over-year findings cover the source that has an earlier year, and the response
  says so in `notes`. A window with no earlier year gets no comparison.
- It reads the flows through the same data layer as every other endpoint, so PostgreSQL and memory
  give identical findings.

## Failure behaviour

The agent is isolated. If it fails, `/insights` returns `503` and the interface shows an error in the
Insights panel only; indicators, map and comparisons keep working. Test it with
`FO_SIMULATE_FAIL=agent`. The first request after startup loads scikit-learn; the service does this
in the background at startup so visitors do not wait.

## Changing the thresholds

They are named constants at the top of `insights.py`. Change them there, then run the tests
(`backend/tests/test_insights.py` checks each rule, including that it does *not* report a partner
that is too small).
