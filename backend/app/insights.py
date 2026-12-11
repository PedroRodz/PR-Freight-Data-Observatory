"""
insights.py: the smart agent. Statistical analysis of the filtered flows, returned as structured
findings. Every sentence is produced by a fixed template from numbers in the finding's own
`evidence`, so a reader (or a test) can check any statement against the data. There is no
free-form text generation and nothing here is learned or autonomous.

Methods (see the proposal, Technical Approach):
  * Seasonal-matched comparison: the selected months against the SAME months one year earlier,
    so seasonality does not look like growth.
  * Minimum-volume rule: a partner or port is only reported if its earlier-period trade was large
    enough for a percentage change to mean something.
  * Effect-size ranking: movers are ranked by dollar change, not by percentage change.
  * k-means on standardized partner profiles, with the number of groups chosen by the silhouette
    score, and a cross-check against hierarchical clustering. If the groups are not clear, the agent
    says so instead of inventing them.

Pure functions: no I/O, so tests can feed hand-made flows and recompute every number.
"""

from collections import defaultdict

# ── Thresholds (named, so they can be discussed with the client and changed in one place) ──
MIN_PREVIOUS_VALUE_USD = 5_000_000        # earlier-period trade below this: a % change is not meaningful
MIN_PREVIOUS_SHARE = 0.005                # ...or below 0.5% of the earlier period's total, whichever is larger
MIN_MOVE_PCT = 10.0                       # report a mover only if it changed by at least this much
MIN_MODE_SHIFT_PTS = 3.0                  # report a change in sea/air mix only if it moved this many points
MAX_MOVERS = 3                            # per direction (up / down) and per kind (partners / ports)
MIN_SEASON_MONTHS = 12                    # a peak month needs at least a full year of months
MIN_PARTNERS_FOR_GROUPS = 8
MAX_GROUPS = 6
MIN_SILHOUETTE = 0.25                     # below this the groups are not clear enough to show
MIN_AGREEMENT = 0.5                       # adjusted Rand index vs. hierarchical clustering
SEED = 42

MONTH_NAMES = ["January", "February", "March", "April", "May", "June", "July", "August", "September",
               "October", "November", "December"]


# ── Formatting helpers (used by the templates) ───────────────────────────────
def fmt_usd(v):
    v = float(v)
    if abs(v) >= 1e9:
        return f"${v / 1e9:.1f} billion"
    if abs(v) >= 1e6:
        return f"${v / 1e6:.1f} million"
    return f"${v:,.0f}"


def fmt_change(pct):
    return f"up {pct:.1f}%" if pct >= 0 else f"down {abs(pct):.1f}%"


def window_label(start, end):
    def one(p):
        return f"{MONTH_NAMES[int(p[5:7]) - 1][:3]} {p[:4]}"
    return one(start) if start == end else f"{one(start)} to {one(end)}"


def pct_change(now, before):
    return round(100 * (now - before) / before, 1) if before else None


# ── Aggregation ──────────────────────────────────────────────────────────────
def _totals(flows, key):
    out = defaultdict(float)
    for f in flows:
        out[key(f)] += f["value_usd"]
    return out


def _finding(kind, text, evidence):
    return {"kind": kind, "text": text, "evidence": evidence}


# ── Findings ─────────────────────────────────────────────────────────────────
def headline_finding(now, before, label_now, label_before, noun="Trade"):
    v_now, v_before = sum(f["value_usd"] for f in now), sum(f["value_usd"] for f in before)
    w_now = sum(f["weight_t"] or 0 for f in now)
    w_before = sum(f["weight_t"] or 0 for f in before)
    v_pct, w_pct = pct_change(v_now, v_before), pct_change(w_now, w_before)
    if v_pct is None:
        return None
    text = (f"{noun} value in {label_now} was {fmt_usd(v_now)}, {fmt_change(v_pct)} from {fmt_usd(v_before)} "
            f"in the same months a year earlier ({label_before}).")
    if w_pct is not None:
        text += f" Freight weight was {fmt_change(w_pct)}."
    return _finding("headline", text, {
        "value_usd": v_now, "value_usd_before": v_before, "value_change_pct": v_pct,
        "weight_t": round(w_now, 1), "weight_t_before": round(w_before, 1), "weight_change_pct": w_pct})


def mode_shift_finding(now, before):
    def air_share(flows):
        total = sum(f["value_usd"] for f in flows)
        return 100 * sum(f["value_usd"] for f in flows if f["mode"] == "aerial") / total if total else None
    a_now, a_before = air_share(now), air_share(before)
    if a_now is None or a_before is None:
        return None
    shift = round(a_now - a_before, 1)
    if abs(shift) < MIN_MODE_SHIFT_PTS:
        return None
    direction = "rose" if shift > 0 else "fell"
    return _finding("mode_shift",
                    f"Air's share of trade value {direction} from {a_before:.1f}% to {a_now:.1f}% "
                    f"({abs(shift):.1f} percentage points).",
                    {"air_share_pct": round(a_now, 1), "air_share_pct_before": round(a_before, 1), "shift_pts": shift})


def mover_findings(now, before, key, name_of, noun):
    """Largest rises and falls (in dollars) among entities big enough to compare. Returns findings
    plus the number of entities that were too small to judge, so the report can say so."""
    cur, prev = _totals(now, key), _totals(before, key)
    prev_total = sum(prev.values())
    floor = max(MIN_PREVIOUS_VALUE_USD, MIN_PREVIOUS_SHARE * prev_total)
    rows, too_small = [], 0
    for k in set(cur) | set(prev):
        if prev.get(k, 0) < floor:
            too_small += 1
            continue
        change = cur.get(k, 0) - prev[k]
        pct = pct_change(cur.get(k, 0), prev[k])
        if abs(pct) >= MIN_MOVE_PCT:
            rows.append((k, cur.get(k, 0), prev[k], change, pct))
    ups = sorted((r for r in rows if r[3] > 0), key=lambda r: -r[3])[:MAX_MOVERS]
    downs = sorted((r for r in rows if r[3] < 0), key=lambda r: r[3])[:MAX_MOVERS]
    out = []
    for kind, picked, verb in (("gainer", ups, "grew"), ("decliner", downs, "fell")):
        for k, c, p, change, pct in picked:
            if c == 0:
                out.append(_finding(f"{noun}_{kind}",
                                    f"No trade {'with' if noun == 'partner' else 'through'} {name_of(k)} was recorded in the "
                                    f"selected months, down from {fmt_usd(p)} a year earlier.",
                                    {"id": k, "name": name_of(k), "value_usd": c, "value_usd_before": p,
                                     "change_usd": change, "change_pct": pct}))
                continue
            out.append(_finding(f"{noun}_{kind}",
                                f"Trade with {name_of(k)} {verb} {fmt_usd(abs(change))} ({fmt_change(pct)}), "
                                f"from {fmt_usd(p)} to {fmt_usd(c)}." if noun == "partner" else
                                f"Trade through {name_of(k)} {verb} {fmt_usd(abs(change))} ({fmt_change(pct)}), "
                                f"from {fmt_usd(p)} to {fmt_usd(c)}.",
                                {"id": k, "name": name_of(k), "value_usd": c, "value_usd_before": p,
                                 "change_usd": change, "change_pct": pct}))
    return out, too_small


def concentration_finding(now, name_of):
    cur = _totals(now, lambda f: f["country_iso"])
    total = sum(cur.values())
    if not total or len(cur) < 5:
        return None
    top = sorted(cur.items(), key=lambda kv: -kv[1])[:5]
    share = round(100 * sum(v for _, v in top) / total, 1)
    names = ", ".join(name_of(k) for k, _ in top)
    return _finding("concentration",
                    f"The five largest partners ({names}) account for {share}% of trade value.",
                    {"top5_share_pct": share, "top5": [{"id": k, "name": name_of(k), "value_usd": v} for k, v in top]})


def seasonality_finding(now, months):
    if len(months) < MIN_SEASON_MONTHS:
        return None
    by_month = _totals(now, lambda f: f["period"])
    if len(by_month) < MIN_SEASON_MONTHS:
        return None
    avg = sum(by_month.values()) / len(by_month)
    peak = max(by_month, key=by_month.get)
    low = min(by_month, key=by_month.get)
    above = round(100 * (by_month[peak] - avg) / avg, 1)
    below = round(100 * (avg - by_month[low]) / avg, 1)
    if above < 5:
        return None
    return _finding("seasonality",
                    f"The busiest month was {MONTH_NAMES[int(peak[5:7]) - 1]} {peak[:4]}, {above}% above the "
                    f"monthly average; the quietest was {MONTH_NAMES[int(low[5:7]) - 1]} {low[:4]}, {below}% below.",
                    {"peak_month": peak, "peak_above_avg_pct": above, "low_month": low, "low_below_avg_pct": below,
                     "monthly_avg_usd": round(avg)})


# ── Partner groups (k-means) ─────────────────────────────────────────────────
def partner_profiles(flows, name_of):
    """One row per partner country: the features the clustering uses. Partners with no recorded
    weight (value-only trade) are left out, because value per tonne is undefined for them."""
    import math
    acc = defaultdict(lambda: {"value": 0.0, "air": 0.0, "imp": 0.0, "wv": 0.0, "w": 0.0})
    for f in flows:
        a = acc[f["country_iso"]]
        a["value"] += f["value_usd"]
        if f["mode"] == "aerial":
            a["air"] += f["value_usd"]
        if f["direction"] == "import":
            a["imp"] += f["value_usd"]
        if f["weight_t"]:
            a["w"] += f["weight_t"]
            a["wv"] += f["value_usd"]
    rows = []
    for iso in sorted(acc):
        a = acc[iso]
        if a["value"] <= 0 or a["w"] <= 0:
            continue
        rows.append({"id": iso, "name": name_of(iso), "value_usd": a["value"],
                     "air_share": a["air"] / a["value"], "import_share": a["imp"] / a["value"],
                     "value_per_t": a["wv"] / a["w"],
                     "features": [math.log10(a["value"]), a["air"] / a["value"], a["imp"] / a["value"],
                                  math.log10(a["wv"] / a["w"])]})
    return rows


def _group_name(members):
    air = sorted(m["air_share"] for m in members)[len(members) // 2]
    imp = sorted(m["import_share"] for m in members)[len(members) // 2]
    mode = "mostly air" if air >= 0.5 else ("mostly sea" if air <= 0.1 else "mixed sea and air")
    direction = "mostly imports" if imp >= 0.7 else ("mostly exports" if imp <= 0.3 else "balanced imports and exports")
    return mode, direction


def partner_groups(flows, name_of):
    """Group partners with similar trade profiles. Returns (finding or None, status string)."""
    import numpy as np
    from sklearn.cluster import AgglomerativeClustering, KMeans
    from sklearn.metrics import adjusted_rand_score, silhouette_score

    rows = partner_profiles(flows, name_of)
    n = len(rows)
    if n < MIN_PARTNERS_FOR_GROUPS:
        return None, f"too few partners ({n}) to group; at least {MIN_PARTNERS_FOR_GROUPS} are needed"
    x = np.array([r["features"] for r in rows])
    std = x.std(axis=0)
    std[std == 0] = 1.0
    z = (x - x.mean(axis=0)) / std                     # standardize: dollars must not outweigh percentages

    best = None
    for k in range(2, min(MAX_GROUPS, n - 1) + 1):
        labels = KMeans(n_clusters=k, n_init=10, random_state=SEED).fit_predict(z)
        if len(set(labels)) < k:
            continue
        score = silhouette_score(z, labels)
        if best is None or score > best[0]:
            best = (score, k, labels)
    if best is None or best[0] < MIN_SILHOUETTE:
        score = None if best is None else round(float(best[0]), 2)
        return None, f"no clear groups (best silhouette score {score}, needs {MIN_SILHOUETTE})"

    score, k, labels = best
    agreement = float(adjusted_rand_score(labels, AgglomerativeClustering(n_clusters=k, linkage="ward").fit_predict(z)))
    if agreement < MIN_AGREEMENT:
        return None, f"weak structure (k-means and hierarchical clustering disagree, agreement {agreement:.2f})"

    total_value = sum(r["value_usd"] for r in rows)
    groups, outliers = [], []
    for g in range(k):
        members = [r for r, lab in zip(rows, labels) if lab == g]
        if len(members) == 1:
            outliers.append(members[0])
            continue
        members.sort(key=lambda r: -r["value_usd"])
        mode, direction = _group_name(members)
        groups.append({"partners": len(members), "value_share_pct": round(100 * sum(m["value_usd"] for m in members) / total_value, 1),
                       "mode_mix": mode, "direction_mix": direction,
                       "median_value_per_t": round(sorted(m["value_per_t"] for m in members)[len(members) // 2]),
                       "examples": [m["name"] for m in members[:3]],
                       "members": [m["id"] for m in members]})
    groups.sort(key=lambda g: -g["value_share_pct"])
    for i, g in enumerate(groups, 1):
        g["label"] = f"Group {i}"
        g["text"] = (f"Group {i}: {g['partners']} partners, {g['value_share_pct']}% of value, {g['mode_mix']}, "
                     f"{g['direction_mix']}, median ${g['median_value_per_t']:,} per tonne (for example {', '.join(g['examples'])}).")
    return _finding("partner_groups",
                    f"The {n} trading partners fall into {len(groups)} groups with similar trade profiles"
                    + (f", plus {len(outliers)} that stand apart ({', '.join(o['name'] for o in outliers)})" if outliers else "")
                    + ".",
                    {"k": k, "silhouette": round(float(score), 2), "agreement_with_hierarchical": round(agreement, 2),
                     "partners": n, "groups": groups,
                     "stand_alone": [{"id": o["id"], "name": o["name"], "value_usd": o["value_usd"]} for o in outliers]}), "ok"


# ── Entry point ──────────────────────────────────────────────────────────────
def analyze(now, before, *, start, end, months_now, partner_name, port_name, compare_partners=True,
            compare_ports=True, comparison_note=None, now_compare=None, compare_noun="Trade"):
    """now / before: flows for the selected window and the same window one year earlier (before=None
    when no comparison is possible). now_compare: the part of `now` that has a year-earlier counterpart,
    when only some sources do (e.g. foreign trade but not mainland). Returns
    {"findings": [...], "notes": [...], "groups_status": str}."""
    cmp_now = now if now_compare is None else now_compare
    findings, notes = [], []
    label_now = window_label(start, end)

    if not now:
        return {"findings": [], "notes": ["No trade matches the current filters, so there is nothing to analyze."],
                "groups_status": "no data"}

    if before:
        label_before = window_label(*_shift(start, end))
        for f in (headline_finding(cmp_now, before, label_now, label_before, compare_noun), mode_shift_finding(cmp_now, before)):
            if f:
                findings.append(f)
        if compare_partners:
            f, small = mover_findings(cmp_now, before, lambda x: x["country_iso"], partner_name, "partner")
            findings += f
            if small:
                notes.append(f"{small} partners were too small in the earlier period to judge a change "
                             f"(under {fmt_usd(MIN_PREVIOUS_VALUE_USD)} or 0.5% of trade).")
        if compare_ports:
            f, _ = mover_findings(cmp_now, before, lambda x: x["port_id"], port_name, "port")
            findings += f
    else:
        notes.append(comparison_note or "No data exists for the same months a year earlier, so no year-over-year comparison is shown.")

    if compare_partners:
        c = concentration_finding(now, partner_name)
        if c:
            findings.append(c)
    s = seasonality_finding(now, months_now)
    if s:
        findings.append(s)

    groups_status = "not applicable (a single partner is selected)"
    if compare_partners:
        res = partner_groups(now, partner_name)
        if res[0] is not None:
            findings.append(res[0])
            groups_status = "ok"
        else:
            groups_status = res[1]
    return {"findings": findings, "notes": notes, "groups_status": groups_status}


def _shift(start, end):
    def back(p):
        return f"{int(p[:4]) - 1}-{p[5:7]}"
    return back(start), back(end)
