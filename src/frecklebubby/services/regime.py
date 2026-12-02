"""The day and night plan: one typical 24 hours for a child as a timeline of sleep blocks and feeds. The app
calculates it; the AI model does not make the times.

1. The start point is the child's own logs of the last 14 days. Each time is a median, because one unusual day
   must not move the plan (sleep data has a long tail). With MIN_OWN complete days or more, only the child's own
   values are used. With fewer days they are mixed with the value for the age; with no logs the plan shows typical
   times for the age (the Liu et al. norms file to 24 months, then the published tables in data/sleep_regime.json).
2. Then small steps toward best practice. When the logs are outside a recommended range (too little sleep in 24
   hours), the plan moves ONE small step toward the range and says what it changed.
   The next plan starts from the new logs, so the changes are gradual and follow what the family really does.
3. Feeds. The number of feeds comes from the child's own logs. The plan does not add a feed for a low number of
   feeds: "at least 8 feeds in 24 hours" is a recommended floor for the first 6 weeks only, and it gives a check
   text, not a change. The one feed that the plan adds is in a long time at night with no feed, for a baby younger
   than 4 weeks. Days with many feeds, and feeds close together, are found in the child's own logs (no clock hour
   and no age in the rule) and give a note.

A baby younger than 4 months whose logs show no long night gets a chain of cycles from the usual morning wake: wake,
feed, awake time, sleep, and again, for 24 hours. Each length is the baby's own middle value for that part of the day.
(Blocks at the clock times at which the baby slept most often gave a day that no parent can follow: the times of a
young baby move from day to day, so real sleeps disappeared and the plan showed hours awake at night.) With too few
logs, a baby younger than 12 weeks gets the chain, and an older baby gets naps and a night. From 4 months each child
gets naps and a night.

The night sleeps of the chain have their length by position. The baby's own nights show the usual length and the
usual position of the longest sleep. The night sleep at that position gets that length, and the other night sleeps
get the usual length of the other night sleeps. With too few nights in the logs, the long sleep is the first night
sleep from 30 days, and its length is the published value for the age. This position is the most likely one. It is
not a rule, and the research does not show it as a finding. A baby younger than 30 days has no long sleep by rule.

The plan does not remove night wakings by age and does not add them: the logs decide. The feeding method does not
change a sleep length.

From 2 years the plan takes no side on the nap. It never makes a nap shorter, and it never adds the length of a nap
to the night. The share of the logged days with a nap decides: a nap on most days is in the plan, a nap on some days
is in the plan as a nap for some days, and a nap on few days is not in the plan. It comes back when the logs show it.

All times of the plan are on a grid of 15 minutes. A more exact time is not real for a child.
"""

import json
from datetime import datetime, timedelta
from functools import lru_cache
from statistics import median

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import PACKAGE_DATA
from ..db import utcnow
from ..models import Child, Entry
from . import training
from .children import hm
from .sleep import DAY, _recent, band, nights, norms, p50, sleep_days, wake_range

DAYS = 14
MIN_OWN = 5  # complete days (or nights) from which the child's own median is used alone
MIN_ROWS = 3  # nights with the same number of feeds or wakes that are necessary to give clock times
RHYTHM_DAYS = 84  # 12 weeks: with too few logs, younger babies get the chain and older babies get naps and a night
SPLIT_DAYS = 122  # 4 months: from this age each child gets naps and a night. Younger: the logs decide.
LONG_FIRST_DAYS = 30  # too few nights in the logs: from this age the first night sleep of the chain is the long one
FEEDS = ("nursing", "bottle")
FEED_GAP = 45  # minutes: feeds that start closer together count as one feed
SIDE_GAP = 20  # minutes: the two sides of one feed, for the check of feeds close together
CLOSE_GAP, CLOSE_RUN = 60, 3  # feeds close together: 3 feed starts or more, each 60 minutes or less after the one
# before. This is the convention of the app. No research definition with numbers exists.
NIGHT_LIMIT, NIGHT_LIMIT_DAYS = 300, 28  # the first 4 weeks: no more than about 4 to 5 hours at night with no feed
MANY_FEEDS = (1.5, 3)  # days with many feeds: 1.5 times the child's usual number, and 3 feeds or more above it
FEED_NOTE_DAYS = 183  # the notes on days with many feeds and on feeds close together: younger than 6 months
PARTS = ("night (00:00 to 06:00)", "morning (06:00 to 12:00)", "afternoon (12:00 to 18:00)", "evening (18:00 to 24:00)")
ASK = "Speak to a midwife, health visitor, doctor or nurse when in doubt."
LIU = "liu19"


@lru_cache
def table() -> dict:
    return json.loads((PACKAGE_DATA / "sleep_regime.json").read_text())


def published(months: float) -> dict:
    bands = table()["bands"]
    return next((b for b in bands if b["min_months"] <= months and (b["max_months"] is None or months < b["max_months"])),
                bands[-1])


def pct(xs: list[float], q: float) -> float:
    """Percentile with linear interpolation (q from 0 to 1)."""
    xs = sorted(xs)
    i = q * (len(xs) - 1)
    lo = int(i)
    return xs[lo] + (xs[min(lo + 1, len(xs) - 1)] - xs[lo]) * (i - lo)


def mode(xs: list[int]) -> int:
    return max(sorted(set(xs)), key=xs.count)


def blend(own: list[float], age: float | None) -> dict | None:
    """One value from the child's own samples and the value for the age. The own samples come first."""
    k = len(own)
    if not k and age is None:
        return None
    if k >= MIN_OWN or (k and age is None):
        value, basis = median(own), "own"
    elif k:
        w = k / MIN_OWN
        value, basis = w * median(own) + (1 - w) * age, "mixed"
    else:
        value, basis = age, "age"
    out = {"value": value, "basis": basis, "samples": k}
    if k >= MIN_OWN:  # the child's own usual range: 8 in 10 of the days
        out["low"], out["high"] = pct(own, 0.1), pct(own, 0.9)
    return out


def clock(minutes: float) -> str:
    m = round(minutes / 5) * 5 % DAY
    return f"{m // 60:02d}:{m % 60:02d}"


def hours(minutes: float) -> str:
    h = round(minutes / 6) / 10
    return f"{h:g} hours" if h != 1 else "1 hour"


def dur(minutes: float) -> str:
    return f"{round(minutes / 5) * 5} minutes" if minutes < 90 else hours(minutes)


class Age:
    """The values for the age: the norms file (to 24 months), else the published table. The norms file is this
    project's own calculation from the app logs of Liu et al. Its longest sleep at night is the longest LOGGED sleep,
    so the plan does not use it: the longest sleep with no waking comes from the published table."""

    def __init__(self, age_days: int, months: float):
        self.days = age_days
        self.n = norms()
        self.b = band(self.n, age_days) if self.n else None
        self.pub = published(months)
        self.months = months
        self.feed: dict | None = None  # the row of the table "feeding" for the age, set in calculate()
        self.used: list[str] = []

    def cite(self, key: str) -> None:
        if key not in self.used:
            self.used.append(key)

    def liu(self, field: str, key: str | None = None) -> float | None:
        if self.b is None:
            return None
        v = p50(self.n, self.b, field, key)
        if v is not None:
            self.cite(LIU)
        return v

    def value(self, field: str, key: str | None = None) -> float | None:
        v = self.liu(field, key)
        if v is None and (row := self.pub.get(field)) and isinstance(row, dict):
            self.cite(row["cite"])
            return row["mean"]
        return v

    def naps(self) -> int:
        if self.b is not None and (share := self.n["bands"][self.b].get("naps_share")):
            self.cite(LIU)
            return int(max(share, key=share.get))
        return self.pub.get("naps", 1)

    def common(self, field: str, key: str | None = None) -> tuple[float, float, str] | None:
        """The range that is common for the age: (low, high, source key)."""
        row = self.feed if field == "feeds_24h" else self.pub.get(field)
        if isinstance(row, dict) and "low" in row:
            return row["low"], row["high"], row.get("range_cite", row["cite"])
        if self.b is not None and (v := self.n["bands"][self.b].get(field)):
            v = v.get(key) if key else v
            if v:
                return v[0], v[-1], LIU
        return None


def _nights(eps, nts, feeds: list[int], now_min: int) -> list[dict]:
    """One record for each complete night of the last DAYS days. Times are minutes after 00:00 of the evening."""
    out = []
    for d, idx in sorted(nts.items()):
        if d < -DAYS or now_min < (d + 1) * DAY + 8 * 60:  # tonight, or last night before 08:00: not complete
            continue
        start, end = eps[idx[0]][0], eps[idx[-1]][1]
        out.append({
            "day": d, "start": start - d * DAY, "end": end - d * DAY,
            "wakes": [eps[i][1] - d * DAY for i in idx[:-1]],
            "feeds": [f - d * DAY for f in feeds if start + 10 <= f <= end - 10],
            "longest": max(eps[i][1] - eps[i][0] for i in idx),
            "sleep": sum(eps[i][1] - eps[i][0] for i in idx),
        })
    return out


GRID = 15  # minutes: all times of the plan
STEP_MIN, STEP_MAX = 15, 60  # minutes of sleep that one plan adds: a quarter of the gap, inside these limits
BED_STEP = 15  # the most that one plan moves bedtime
NAP_STEP = 15  # the most that one plan makes a nap longer
NAP_DOUBT_MONTHS = 6
# From NAP_END_MONTHS the end of napping is gradual, and a nap can come back. The share of the logged days with a
# nap decides. NAP_MOST or more (about 6 days a week): the nap is in the plan. From NAP_SOME (about 2 days a week)
# to NAP_MOST: the nap is in the plan as a nap for some days. Less: no nap in the plan. No state is stored.
NAP_END_MONTHS = 24
NAP_MOST, NAP_SOME = 0.8, 0.25
NO_NAP_BED = 30  # minutes: the most that bedtime can be earlier on a day with no nap (the note says so; no step)
PART = 6 * 60  # a young baby: the 24 hours from the morning wake, in parts of 6 hours (the evening is not the morning)
MIN_AWAKE = 60  # a young baby: one plan does not make an awake time shorter than this
NEAR = 30  # minutes: a feed this near to a wake (or to the start of a sleep) belongs to it


def q(minutes: float) -> int:
    return round(minutes / GRID) * GRID


def regime(s: Session, child: Child, tz, now: datetime | None = None) -> dict:
    """The plan for a child of the app: read the logs of the last days, then calculate."""
    now = now or utcnow()
    local = now.astimezone(tz)
    eps, _ = _recent(s, child, tz, now, DAYS + 2)
    origin = datetime.combine(local.date(), datetime.min.time())
    logged = s.execute(
        select(Entry.started_at, Entry.type, Entry.data).where(
            Entry.child_id == child.id, Entry.type.in_(FEEDS),
            Entry.started_at >= now - timedelta(days=DAYS + 2)).order_by(Entry.started_at)).all()
    feeds = [int((t.astimezone(tz).replace(tzinfo=None) - origin).total_seconds() // 60) for t, _, _ in logged]
    # Mostly formula: more than half of the logged feeds are bottles of formula. A bottle with no content logged
    # does not count: the app does not guess.
    formula = 2 * sum(1 for _, k, d in logged if k == "bottle" and (d or {}).get("milk_type") == "Formula") > len(logged)
    night0, night1 = (h.hour * 60 + h.minute for h in (hm(child.night_start), hm(child.morning_cutoff)))
    # Sleep training (an option, off by default): the plan takes no step at bedtime; bedtime fading sets bedtime.
    t = training.current(s, child)
    active = t is not None and t.status == "active"
    return calculate(child.name, (local.date() - child.birthdate).days, eps, feeds, local.hour * 60 + local.minute,
                     night0, night1, hold_bedtime=active,
                     bedtime=t.state.get("bedtime") if active and t.method == "fading" else None, formula=formula)


def _merge(starts: list[int], gap: int) -> list[int]:
    """Feed starts with the starts that are `gap` minutes or less after the one before left out."""
    out: list[int] = []
    for m in starts:
        if not out or m - out[-1] > gap:
            out.append(m)
    return out


def _runs(starts: list[float]) -> list[list[float]]:
    """The groups of feeds close together: CLOSE_RUN starts or more, each CLOSE_GAP minutes or less after the one before."""
    runs: list[list[float]] = [[]]
    for m in starts:
        if runs[-1] and m - runs[-1][-1] > CLOSE_GAP:
            runs.append([])
        runs[-1].append(m)
    return [r for r in runs if len(r) >= CLOSE_RUN]


def calculate(name: str, age_days: int, eps: list[list[int]], feed_starts: list[int], now_min: int,
              night0: int = 19 * 60, night1: int = 7 * 60, hold_bedtime: bool = False,
              bedtime: float | None = None, steps: bool = True, formula: bool = False) -> dict:
    """The plan from plain data, with no database (training/sleep replays it on the research data).
    eps: merged sleep episodes [start, end] in local minutes from today 00:00 (the past is negative), in time order.
    feed_starts: the same clock, in time order. night0, night1: night start and morning start of the profile.
    steps=False gives the start point only (the child's own pattern), with no step toward best practice.
    formula: the logs show that the child is mostly fed with bottles of formula."""
    months = age_days / 30.4375
    age = Age(age_days, months)
    age.feed = next((r for r in table()["feeding"]["formula" if formula else "breast"] if age_days < r["max_days"]), None)
    nts = nights(eps, age.n["night_gap_minutes"] if age.n else 70)
    days = [d for d in sleep_days(eps, nts) if d["day"] >= -DAYS]
    feeds = _merge(feed_starts, FEED_GAP)  # the second side, or a top-up, is the same feed
    recs = _nights(eps, nts, feeds, now_min)
    facts: list[dict] = []
    notes: list[dict] = []
    fact = lambda *args, **kw: _fact(facts, age, *args, **kw)  # noqa: E731
    num = lambda x: f"{x:.1f}".rstrip("0").rstrip(".")  # noqa: E731

    spans = [r["end"] - r["start"] for r in recs]
    # A long night for a young baby: a night of 8 hours or more with one sleep of 5 hours or more in it. (A night of
    # short sleeps with a feed between each two is the rhythm of a young baby, not a night block.)
    # Younger than SPLIT_DAYS the logs decide. With too few nights in the logs, the age decides at RHYTHM_DAYS.
    enough = len(spans) >= MIN_ROWS
    long_night = enough and median(spans) >= 8 * 60 and median(r["longest"] for r in recs) >= 5 * 60
    rhythm = age_days < SPLIT_DAYS and not long_night and (enough or age_days < RHYTHM_DAYS)
    if rhythm:
        blocks, own_days, begin, own_total, chain_feeds = _young(age, eps, feeds, night0, night1, facts, months)
        young = age_days < RHYTHM_DAYS
        head = (f"{name} is a young baby with no fixed day and night yet." if young else
                f"{name}'s logs do not show a long night yet: the longest sleep of a usual night is about "
                f"{hours(median(r['longest'] for r in recs))}.")
        long_ = next((b["long"] for b in blocks if b["long"]), None)
        notes.append({"text": f"{head} The plan is one typical day from "
                              f"{name}'s usual morning wake: wake, feed, awake time, sleep, and again. Each length is "
                              f"{name}'s usual value for that part of the day. "
                              + (f"At night, the longest sleep is at the position that it most often has in {name}'s "
                                 "logs. " if long_ == "own" else "")
                              + f"Follow {name}'s signs first: the times are a guide."
                      if own_days >= MIN_ROWS and blocks and blocks[0]["basis"] == "own" else
                      f"{head} Too few days are logged, so the lengths "
                      "of the awake times and the sleeps are typical for the age.", "cites": ["wong22"] if young else []})
        if long_ == "age":
            notes.append({"text": "Too few nights are logged to show which sleep of the night is the longest. The plan "
                                  "shows the first sleep of the night as the longest one. This is a start point, not a "
                                  f"rule. When more nights are logged, the plan uses the position in {name}'s logs.",
                          "cites": []})
    else:
        blocks, own_days, begin, own_total = _older(name, age, days, recs, months, night0, night1, facts, notes)
    basis = "own" if own_days >= MIN_OWN else "mixed" if own_days else "age"
    if basis == "own" and not rhythm:
        notes.insert(0, {"text": f"The start point of this plan is {name}'s own times from {own_days} of the last {DAYS} "
                                 "days. Each time is the middle value, so one unusual day does not change the plan.",
                         "cites": []})
    elif basis == "mixed":
        notes.insert(0, {"text": f"Only {own_days} complete day{'s' if own_days > 1 else ''} of sleep "
                                 f"{'are' if own_days > 1 else 'is'} logged in the last {DAYS} days. The plan mixes "
                                 f"{name}'s times with typical times for the age. From {MIN_OWN} days, it starts from "
                                 f"{name}'s times only.", "cites": []})
    elif basis == "age":
        notes.insert(0, {"text": f"No complete day of sleep is logged in the last {DAYS} days. This plan shows typical "
                                 f"times for the age. Log the sleep, and the plan will start from {name}'s own times.",
                         "cites": []})

    # --- feeds: the usual times of the day and of the night, in the same timeline ---------------------------------------
    feed_rows, feed_count, per_day = _feeds(age, feeds, begin)
    if rhythm:  # the feeds of the chain: each one belongs to a wake or to a sleep
        feed_rows = chain_feeds
    # A young baby: the night of the plan is from the night time of the profile to the morning wake of the chain.
    in_night = lambda m: any(b["kind"] == "night" and b["start"] <= m < b["end"] for b in blocks) if not rhythm else (  # noqa: E731
        (m - begin) % DAY >= (night0 - begin) % DAY)
    night_feeds = blend([len(r["feeds"]) for r in recs], (age.pub.get("night_feeds") or {}).get("p50")) if not rhythm else \
        blend([sum(1 for f in feeds if d * DAY + night0 <= f < (d + 1) * DAY + night1) for d in range(-DAYS, -1)
               if any(d * DAY <= f < (d + 2) * DAY for f in feeds)], None)
    if feed_count:  # the common range is a recommendation or one cohort: the fact is never flagged as outside
        fact("feeds_24h", "Feeds in 24 hours", feed_count, "feeds_24h", num, count=True, flag=False)
        if age.feed and age.feed.get("floor"):
            facts[-1]["common"] += " (recommended for the first weeks)"
    fact("feeds", "Feeds at night", night_feeds, "night_feeds", num, count=True)
    if not feed_rows and months < 12:
        notes.append({"text": "Log the feeds, and the plan will show their usual times in the day and in the night.",
                      "cites": []})

    # --- does the plan fit the logs? ------------------------------------------------------------------------------------
    # The calculator knows two patterns: naps and a night, and (a young baby) sleeps round the clock. When the logs
    # do not fit, the plan must say so and take no steps. A confident wrong plan is worse than a rough guide.
    doubts = _doubts(rhythm, blocks, days, eps, own_days, own_total, months)
    if doubts:
        notes.insert(0, {"text": f"{name}'s logs do not show one regular pattern that the app can use: {doubts[0]} "
                                 "Read this plan as a rough guide. It takes no steps until the pattern is clearer.",
                         "cites": []})

    # --- small steps toward best practice ----------------------------------------------------------------------------
    nudges: list[dict] = []
    caveats: list[dict] = []
    bands = table()["sleep_bands"]
    b = next(x for x in bands["bands"] if x["min_months"] <= months and (x["max_months"] is None or months < x["max_months"]))
    words = f"{b['rec_low']} to {b['rec_high']} hours"
    band_cites = b.get("cites") or [bands["cite"]]
    if rhythm and own_total is not None and basis != "age":
        # The chain is one typical day. Its sleep can be more than the middle day of the logs: on some days an awake
        # time is much longer, or a sleep is not logged. The steps start from the day that the plan shows.
        logs, own_total = own_total, sum(x["end"] - x["start"] for x in blocks)
        if own_total - logs > 60:
            notes.append({"text": f"The typical day of this plan has about {hours(own_total)} of sleep. {name}'s logs show "
                                  f"about {hours(logs)} on a middle day. On some days the awake times are longer, or "
                                  "a sleep is not logged.", "cites": []})
    if own_total is not None and basis != "age":
        says = (f"The typical day of this plan has about {hours(own_total)} of sleep." if rhythm else
                f"{name}'s logs show about {hours(own_total)} of sleep in 24 hours.")
        if (doubts or not steps) and own_total <= b["ok_high"] * 60:
            pass  # a rough guide: no steps. The check for very long sleep below is not a step, so it stays.
        elif own_total < b["rec_low"] * 60:
            # Too little sleep: a step up. Inside the "may be appropriate" band the step is the smallest one.
            inside = own_total >= b["ok_low"] * 60
            gap = b["rec_low"] * 60 - own_total
            step = STEP_MIN if inside else min(max(round(gap / 4 / 5) * 5, STEP_MIN), STEP_MAX)
            added = _more_sleep(blocks, step, rhythm, age, name, begin, hold_bedtime)
            if added:
                nudges.append({
                    "text": f"{says} The recommended range for this age is {words}. "
                            + (f"{b['ok_low']} hours or more can also be right for some children, so the step is small. "
                               if inside else "")
                            + f"This plan adds about {dur(added)} of sleep. The plan changes in small steps. When "
                              f"{name}'s logs follow, the next plan takes the next step.", "cites": list(band_cites)})
                caveats.append({"text": f"The app counts only the sleep that is logged. If {name} sleeps at times that "
                                        "are not logged, log them, and the plan needs fewer changes."
                                        + ("" if inside else f" Fewer than {b['ok_low']} hours of sleep in 24 hours is "
                                           "not recommended for this age. If the logs are complete, speak to a doctor "
                                           "or nurse."), "cites": [] if inside else list(band_cites)})
        elif own_total > b["ok_high"] * 60:
            # Much more sleep than recommended. No source says to cut the sleep of a healthy child: check, not cut.
            nudges.append({
                "text": f"{says} This is more than {b['ok_high']} hours, which is not recommended for this age. The plan "
                        f"does not cut sleep. First check the logs: a sleep timer that was not stopped gives too many "
                        f"hours. If the logs are right, speak to a doctor or nurse. Long sleep can be a sign of illness. "
                        f"See a doctor soon if {name} is hard to wake, is floppy, does not feed well, has fewer wet "
                        "nappies, or has yellow skin.", "cites": list(band_cites)})
        elif own_total > b["rec_high"] * 60:
            notes.append({"text": f"{says} This is more than the recommended range of {words}. Up to {b['ok_high']} "
                                  "hours can be right for some children, so the plan makes no change. Speak to a doctor "
                                  "or nurse if you are worried.", "cites": list(band_cites)})
    # From about 2 years: a long or late nap with a late or short night gets one check. The limits are the app's own
    # trigger, not a research finding: the source gives a direction only. The plan never makes a nap shorter.
    lim = table()["nap_limit"]
    naps_ = [x for x in blocks if x["kind"] == "nap"]
    night_ = next((x for x in blocks if x["kind"] == "night"), None)
    if steps and not doubts and not rhythm and basis != "age" and months >= lim["from_months"] and naps_ and night_:
        nap = naps_[-1]
        long_, late = nap["end"] - nap["start"] > lim["max_minutes"], nap["end"] > lim["latest_end"]
        usual_start = night_.get("usual", night_["start"])
        suffers = usual_start > lim["late_night_start"] or night_["end"] - usual_start < lim["short_night"]
        if (long_ or late) and suffers and not nap.get("change"):
            nudges.append({
                "text": f"{name}'s logs show a nap of about {dur(nap['end'] - nap['start'])} that ends at about "
                        f"{clock(nap['end'])}, and a night sleep from about {clock(usual_start)} to about "
                        f"{clock(night_['end'])}. After about 2 years, a nap can go with a later and shorter night sleep. "
                        "This comes from a review of studies, and the evidence is of low quality. If the late night is a "
                        "problem for your family, an earlier or shorter nap is one thing to try. The plan does not "
                        "change the nap.", "cites": list(lim["cites"])})
    # --- feeds: checks from the child's own logs -----------------------------------------------------------------------
    # A low number of feeds gives a check text and no change: no source tells a parent to add one feed. The signs of
    # enough milk are nappies and weight, not the number of feeds.
    own_feeds = list(per_day.values())
    if age.feed and age.feed.get("floor") and own_feeds and median(own_feeds) < age.feed["low"]:
        nudges.append({
            "text": f"{name}'s logs show about {num(median(own_feeds))} feeds in 24 hours. At least {age.feed['low']} "
                    "feeds in 24 hours is a rough guide for the first weeks. The plan does not add a feed. The signs of "
                    "enough milk are wet nappies (about 6 a day from day 5) and weight gain. Feed sooner when "
                    f"{name} shows signs of hunger. More than 10% weight loss, or birth weight not back by 3 weeks: "
                    f"see a health professional. {ASK}",
            "cites": ["nhs_first_days", *([] if formula else ["aap_breastfeed"]), age.feed["cite"], "nhs_enough_milk",
                      "nice_ng75"]})
    if steps and not doubts and own_feeds and age_days < NIGHT_LIMIT_DAYS:
        # The one feed that the plan adds. It stays in the sleep block: the parent wakes the baby.
        late = [g for g in _gaps(feed_rows) if g[1] - g[0] > NIGHT_LIMIT and in_night((g[0] + g[1]) / 2)]
        feed_rows += [{"at": (a + b) / 2, "basis": "own", "wake": True,
                       "change": f"New in this plan. Wake {name} for this feed if {name} is asleep."} for a, b in late]
        if late:
            nudges.append({"text": "In the first weeks, do not let more than about 4 to 5 hours pass at night without a "
                                   f"feed. This plan adds a feed in each longer time at night. Wake {name} for this "
                                   f"feed if {name} is asleep.", "cites": ["aap_breastfeed", "aap_formula"]})
    if age_days < FEED_NOTE_DAYS:
        # Days with many feeds: the last 2 complete days against the child's own usual number of the days before.
        last, before = [per_day.get(d, 0) for d in (-1, -2)], [n for d, n in per_day.items() if d < -2]
        if len(before) >= MIN_ROWS and min(last) >= max(MANY_FEEDS[0] * median(before), median(before) + MANY_FEEDS[1]):
            notes.append({
                "text": f"{name}'s logs show about {num(sum(last) / 2)} feeds a day in the last 2 days. The usual number "
                        f"in the days before is {num(median(before))}. Days with many feeds are common and normal in the "
                        "first 3 to 4 months. The plan keeps the usual day. Check the wet nappies and the weight. "
                        + ASK, "cites": ["nhs_cluster", "cdc_feeds"]})
        # Feeds close together, on half of the days with logged feeds or more.
        close = [r[0] for r in _runs(_merge(feed_starts, SIDE_GAP)) if -DAYS <= r[0] // DAY < 0]
        logged = {m // DAY for m in feed_starts if -DAYS <= m // DAY < 0}
        on = {m // DAY for m in close}
        if len(logged) >= MIN_ROWS and 2 * len(on) >= len(logged):
            notes.append({
                "text": f"On {len(on)} of the {len(logged)} days with logged feeds, {name} had {CLOSE_RUN} feeds or more "
                        f"close together: each feed started {CLOSE_GAP} minutes or less after the feed before. In "
                        f"{name}'s logs this is most often in the {PARTS[mode([m % DAY // 360 for m in close])]}. Feeds "
                        "close together are common in the first weeks and months. The plan shows one feed for each "
                        + ("cycle of awake time and sleep." if rhythm else "group of feeds close together: the first one."),
                "cites": ["cdc_feeds"]})
            if not rhythm:  # the chain of a young baby has one feed for each cycle already
                later = {m for r in _runs(sorted(f["at"] for f in feed_rows)) for m in r[1:]}
                feed_rows = [f for f in feed_rows if f["at"] not in later]

    night_block = next((x for x in blocks if x["kind"] == "night"), None)
    if bedtime is not None and night_block and not rhythm:
        night_block.setdefault("usual", night_block["start"])
        night_block["start"] = bedtime
        night_block["change"] = (f"Sleep training (bedtime fading): bedtime tonight. {name} usually falls asleep at "
                                 f"about {clock(night_block['usual'])}.")

    # No feed is in a sleep of the day: a parent cannot do that. A feed that the app placed (typical for the age, or
    # new in this plan) moves to the end of the block. The child's own usual feed time moves to the nearer end of a
    # nap, and stays as it is in the night block. The feed of the night limit stays in its sleep block: the parent
    # wakes the baby for it.
    for f in feed_rows:
        f["at"] = q(f["at"])
        for b in blocks:
            at = (f["at"] - b["start"]) % DAY + b["start"]
            if not b["start"] < at < b["end"] or f.get("wake"):
                continue
            if f["basis"] != "own" or f["change"] or rhythm:
                if rhythm or b["kind"] != "night":
                    f["at"] = b["end"]
            elif b["kind"] != "night":  # the child's own feed time in a nap: to the nearer end of the nap
                f["at"] = b["start"] - GRID if at - b["start"] < b["end"] - at else b["end"]
    # two feeds at one time, or 15 minutes apart, are one feed
    feed_rows = [f for i, f in enumerate(feed_rows) if all(GRID < (f["at"] - g["at"]) % DAY < DAY - GRID for g in feed_rows[:i])]

    # --- the timeline: from the morning, sleep blocks and feeds in the order of the clock ------------------------------
    for f in feed_rows:
        f["part"] = "night" if in_night(f["at"]) else "day"
    rows = sorted([_block_row(b, name) for b in blocks] + [_feed_row(f) for f in feed_rows],
                  key=lambda r: ((r.pop("at") - begin) % DAY, r["kind"] != "feed"))  # at one time: the feed, then the sleep
    return _finish(age, months, caveats + notes, {
        "mode": "rhythm" if rhythm else "clock", "basis": basis, "own_days": own_days, "own_nights": len(recs),
        "naps": sum(1 for b in blocks if b["kind"] != "night"), "schedule": rows, "facts": facts, "nudges": nudges,
        "confidence": "low" if doubts else "normal", "training": hold_bedtime,
        "usual_bedtime": night_block and night_block["basis"] != "age" and night_block.get("usual", night_block["start"])
        or None})


def _doubts(rhythm: bool, blocks: list[dict], days: list[dict], eps, own_days: int, own_total: float | None,
            months: float) -> list[str]:
    """Reasons for which the plan does not fit the logs. Empty: the plan fits."""
    out = []
    logged = sum(1 for e in eps if e[0] >= -DAYS * DAY)
    if rhythm:
        planned = sum(b["end"] - b["start"] for b in blocks)
        if own_days >= MIN_ROWS and own_total is not None and abs(planned - own_total) > 180:
            out.append("the sleep times are very different from day to day.")
        return out
    if not own_days and logged >= 6:
        out.append("the app does not find a night sleep in them. It looks for the main sleep between 19:00 and 07:00.")
    counts = [d["naps"] for d in days]
    # Below 6 months a different number of naps each day is normal (a third of the plans at 0 to 3 months in the
    # replay on the research data), so it is not a doubt there.
    if months >= NAP_DOUBT_MONTHS and len(counts) >= 4 and max(counts.count(c) for c in set(counts)) / len(counts) < 0.4:
        out.append("the number of naps is very different from day to day.")
    night = blocks[-1]["end"] - blocks[-1]["start"]
    if own_days and not 6 * 60 <= night <= 15 * 60:
        out.append(f"the night sleep in the logs is about {hours(night)} long.")
    # A baby: an awake time of two times the upper limit for the age is not a real day. Sleeps are missing in the
    # logs. (From 1 year, some families log the night only, and the plan is still of use for bedtime.)
    awake = max(b["start"] - a for a, b in zip([blocks[-1]["end"] - DAY] + [b["end"] for b in blocks], blocks, strict=False))
    if own_days and months < 12 and awake > 2 * wake_range(months)[1]:
        out.append(f"they show about {hours(awake)} awake with no sleep, which is very long for this age. "
                   "Possibly not all sleeps are logged.")
    return out


def _older(name: str, age: Age, days, recs, months, night0, night1, facts, notes) -> tuple[list[dict], int, float, float | None]:
    """A child with a day and a night: naps and one night block, from the child's own medians."""
    fact = lambda *args, **kw: _fact(facts, age, *args, **kw)  # noqa: E731
    num = lambda x: f"{x:.1f}".rstrip("0").rstrip(".")  # noqa: E731
    counts = [d["naps"] for d in days]
    recent = [d["naps"] for d in days if d["day"] >= -7]
    k = mode(recent) if len(recent) >= 4 else mode(counts) if len(counts) >= 3 else age.naps()
    # From 2 years the nap days of the logs decide. The plan does not tell a family to stop a nap or to keep it.
    on = sum(1 for c in counts if c)
    share = on / len(counts) if months >= NAP_END_MONTHS and len(counts) >= 4 else 1
    if share < NAP_SOME:
        k = 0
    elif share < NAP_MOST:  # a nap for some days: the usual nap of the days with a nap
        k = mode([c for c in counts if c])
    kdays = [d for d in days if d["naps"] == k]
    # No value for the age (a child older than the data): the times in the child's profile.
    wake = blend([d["ends"][0] - d["day"] * DAY for d in days], age.value("wake") or night1)
    bed = blend([d["bedtime"] for d in days], age.value("bedtime") or night0)
    lo, hi = wake_range(months)
    blocks, t = [], wake["value"]
    for i in range(k):
        key = str(min(i + 1, 4))
        ww = blend([d["starts"][i] - d["ends"][i] for d in kdays], age.liu("ww", key) or (lo + hi) / 2)
        length = blend([d["durations"][i] for d in kdays], age.value("nap_minutes", key) or 60)
        common = age.pub.get("nap_minutes") or {}
        if length["basis"] != "own" and "low" in common:  # the value for the age stays in the range that is common
            length["value"] = min(max(length["value"], common["low"]), common["high"])
        at = t + ww["value"]
        if at + length["value"] > bed["value"] - 30:  # no room before bedtime
            break
        own_starts = [d["starts"][i] - d["day"] * DAY for d in kdays]
        b = {"start": at, "end": at + length["value"], "kind": "nap", "label": f"Nap time {i + 1}" if k > 1 else "Nap time",
             "basis": ww["basis"]}
        if share < NAP_MOST:
            b.update(optional=True, share=share, days=f"On {on} of the last {len(counts)} days with logs")
        if len(own_starts) >= MIN_OWN:
            b["low"], b["high"] = pct(own_starts, 0.1), pct(own_starts, 0.9)
        blocks.append(b)
        t = b["end"]
    night = {"start": bed["value"], "end": wake["value"] + DAY, "kind": "night", "label": "Night sleep",
             "basis": bed["basis"] if bed["basis"] == wake["basis"] else "mixed"}
    if "low" in bed:
        night["low"], night["high"] = bed["low"], bed["high"]
    blocks.append(night)
    for b in blocks:  # the grid; a nap keeps 30 minutes or more
        b["start"] = q(b["start"])
        b["end"] = max(q(b["end"]), b["start"] + 2 * GRID)

    wakes_age = age.pub.get("night_wakes")
    if wakes_age:
        age.cite(wakes_age["cite"])
    wakes = blend([len(r["wakes"]) for r in recs], wakes_age and wakes_age["p50"])
    night_sleep = blend([r["sleep"] for r in recs], age.value("night_sleep"))
    # A nap for some days counts by its share of the days.
    day_sleep = sum((b["end"] - b["start"]) * b.get("share", 1) for b in blocks[:-1])
    own_total = None
    if night_sleep:
        total = {**night_sleep, "value": night_sleep["value"] + day_sleep}
        total.pop("low", None)
        own_total = total["value"]
        fact("total", "Sleep in 24 hours", total, "total", hours)
        # The night for the age from the cohort studies is the time from bedtime to wake time, not measured sleep.
        cohort = age.b is None and night_sleep["basis"] != "own" and "night_sleep" in age.pub
        fact("night_sleep", "Night, bedtime to wake time" if cohort and night_sleep["basis"] == "age" else "Sleep at night",
             night_sleep, "night_sleep", hours)
        if cohort:
            notes.append({"text": "The typical night for the age in this plan is the time from bedtime to wake time. "
                                  "It is not measured sleep.", "cites": [age.pub["night_sleep"]["cite"]]})
    # The value for the age is the longest sleep with no waking of a cohort study. The child's value is the longest
    # LOGGED sleep, and short wakings are often not logged: the fact is not flagged as outside the range.
    fact("longest", "Longest sleep at night",
         blend([r["longest"] for r in recs], (age.pub.get("longest_night") or {}).get("mean")), "longest_night", hours,
         flag=False)
    fact("wakes", "Wakes at night", wakes, "night_wakes", num, count=True)
    if counts:  # the typical number only describes children of this age: no step toward it
        fact("naps", "Sleeps in the day", blend(counts, None), "naps", num, count=True, flag=False)

    if any(b.get("optional") for b in blocks):
        notes.append({"text": f"{name} had a nap on {on} of the last {len(counts)} days with logs. The plan shows the nap "
                              f"as a nap for some days, at {name}'s usual nap time. The plan follows the logs: it does not "
                              "tell you to stop the nap or to keep it. On a day with no nap, bedtime can be up to "
                              f"{NO_NAP_BED} minutes earlier. Do not add the full length of the nap to the night. In one "
                              f"small study, the night after a day with no nap was about {NO_NAP_BED} minutes longer.",
                      "cites": ["lassonde16"]})
    elif len(counts) >= 4 and counts.count(k) / len(counts) < 0.7:
        other = mode([c for c in counts if c != k])
        notes.append({"text": f"{name} had {_naps(k)} on {counts.count(k)} of {len(counts)} days and {_naps(other)} on "
                              f"{counts.count(other)}. The number of naps is changing. This plan shows a day with "
                              f"{_naps(k)}.", "cites": []})
    if any(f["outside"] for f in facts):
        notes.append({"text": "A value outside the range that is common for the age is not a problem by itself. "
                              "Children differ a lot. Speak to a doctor or nurse if you are worried.", "cites": []})
    if bed.get("high") is not None and bed["high"] - bed["low"] > 90 and months >= 12:
        notes.append({"text": f"Bedtime moved by more than 90 minutes between days ({clock(bed['low'])} to "
                              f"{clock(bed['high'])}). A regular bedtime can help.", "cites": ["okely17"]})
    return blocks, len(days), wake["value"] - 30, own_total


def _young(age: Age, eps, feeds: list[int], night0: int, night1: int, facts,
           months: float) -> tuple[list[dict], int, float, float | None, list[dict]]:
    """A young baby: one typical 24 hours as a chain of cycles from the usual morning wake. A cycle is an awake time and
    then a sleep. The lengths are the baby's own middle values for that part of the day (with too few days: for the
    day and for the night, mixed with the values for the age). The chain cannot have an awake time that the baby does
    not have, and each feed belongs to a wake or to a sleep. A night sleep has its length by its position in the
    night: see the text at the top of this file."""
    fact = lambda *args, **kw: _fact(facts, age, *args, **kw)  # noqa: E731
    at_night = lambda m: (m % DAY >= night0 or m % DAY < night1) if night0 > night1 else night0 <= m % DAY < night1  # noqa: E731
    eps = [e for e in eps if e[1] > -DAYS * DAY and e[0] < 0]
    logged = sorted({e[0] // DAY for e in eps if -DAYS <= e[0] // DAY < 0})
    gaps = [(a[1], b[0] - a[1]) for a, b in zip(eps, eps[1:], strict=False) if 10 <= b[0] - a[1] <= 240]  # longer: not logged
    # With no norms file: the wake-window table, and plain lengths for a young baby.
    typical = age.liu("ww", "1") or sum(wake_range(age.months)) / 2
    awake = blend([g for _, g in gaps], typical)
    night_awake = blend([g for t, g in gaps if at_night(t)], min(typical, 45))
    day_awake = blend([g for t, g in gaps if not at_night(t)], typical)
    day_len = blend([e[1] - e[0] for e in eps if not at_night(e[0])], age.liu("nap_minutes", "1") or 60)
    # No separate night by an age rule: with no logs, a sleep at night has the typical length of a sleep in the day.
    night_len = blend([e[1] - e[0] for e in eps if at_night(e[0])], age.liu("nap_minutes", "1") or 60)
    fact("awake", "Awake time between sleeps", awake, "ww", dur, sub="1")
    fact("day_sleep", "Length of a sleep in the day", day_len, "nap_minutes", dur, sub="1")
    fact("night_stretch", "Length of a sleep at night", night_len, None, dur)
    total = blend([sum(min(e[1], (d + 1) * DAY) - max(e[0], d * DAY) for e in eps if e[1] > d * DAY and e[0] < (d + 1) * DAY)
                   for d in logged], None)
    fact("total", "Sleep logged in 24 hours", total, "total", hours, flag=False)

    # The usual morning wake: the end of the last sleep that started before the morning time of the profile.
    mornings = []
    for d in logged + [0]:
        last = [e[1] for e in eps if e[0] < d * DAY + night1 and d * DAY + 4 * 60 <= e[1] <= d * DAY + night1 + 180]
        if last:
            mornings.append(last[-1] - d * DAY)
    wake = q(blend(mornings, night1)["value"])
    part = lambda m: int((m - wake) % DAY // PART)  # noqa: E731

    def usual(samples: list[tuple[float, float]], m: float, day: dict, night: dict) -> float:
        own = [v for t, v in samples if part(t) == part(m)]
        if len(logged) >= MIN_OWN and len(own) >= MIN_OWN:
            return median(own)
        return (night if at_night(m) else day)["value"]

    # The night of the plan: from the night time of the profile to the morning wake. The complete nights of the logs
    # with 2 sleeps or more show the longest sleep of the night: its usual length and its usual position.
    in_night = lambda m: (m - wake) % DAY >= (night0 - wake) % DAY  # noqa: E731
    by_night: dict[int, list[float]] = {}
    for e in eps:
        if in_night(e[0]) and -DAYS <= (d := (e[0] - wake) // DAY) < -1:  # the last night can have sleeps of today
            by_night.setdefault(d, []).append(e[1] - e[0])
    broken = [v for v in by_night.values() if len(v) > 1]
    own_pos = len(broken) >= MIN_ROWS
    pos = mode([v.index(max(v)) for v in broken]) if own_pos else 0 if age.days >= LONG_FIRST_DAYS else None
    other = blend([x for v in broken for i, x in enumerate(v) if i != v.index(max(v))], night_len["value"])
    long_ = blend([max(v) for v in broken], age.pub["longest_night"]["mean"])
    long_["value"] = max(long_["value"], other["value"])
    if pos is not None or broken:  # the value for the age is the longest sleep with no waking of a cohort study
        fact("longest", "Longest sleep at night", long_, "longest_night", hours, flag=False)

    lengths = [(e[0], e[1] - e[0]) for e in eps]

    def build(scale: float) -> tuple[list[tuple[float, float, int | None]], float]:
        """The cycles (awake time, sleep, position in the night or None in the day), and the factor for all lengths
        with which the chain ends at the next morning wake (some percent longer or shorter)."""
        cycles, t, k = [], float(wake), 0
        while len(cycles) < 24:
            a = max(usual(gaps, t, day_awake, night_awake), 20)
            i = k if in_night(q(wake + (t + a - wake) * scale)) else None
            sl = max(usual(lengths, t + a, day_len, night_len) if i is None else (long_ if i == pos else other)["value"], 20)
            if cycles and wake + DAY - t < (a + sl) / 2:  # the rest of the 24 hours is nearer to no cycle than to one more
                break
            cycles.append((a, sl, i))
            t, k = t + a + sl, k + (i is not None)
        return cycles, DAY / (t - wake)

    # A sleep is a night sleep by its time in the plan, and that time needs the factor. So: two times.
    cycles, scale = build(build(1)[1])
    basis = "own" if len(logged) >= MIN_ROWS else "mixed" if logged else "age"
    blocks, t = [], float(wake)
    for a, sl, i in cycles:
        start, t = q(t + a * scale), t + (a + sl) * scale
        blocks.append({"start": start, "end": max(q(t), start + GRID), "basis": basis, "kind": "nap" if i is None else "night",
                       "long": i is not None and i == pos and ("own" if own_pos else "age")})
    blocks[-1]["end"] = wake + DAY
    for kind, word in (("nap", "Nap time"), ("night", "Night sleep")):  # the names tell the day from the night
        same = [b for b in blocks if b["kind"] == kind]
        for i, b in enumerate(same, 1):
            b["label"] = f"{word} {i}" if len(same) > 1 else word
    return blocks, len(logged), wake - 1, total and total["value"], _chain_feeds(age, eps, feeds, blocks, wake, months)


def _chain_feeds(age: Age, eps, feeds: list[int], blocks: list[dict], wake: int, months: float) -> list[dict]:
    """The feeds of the chain, in the way that the baby's logs show: after a wake, or before a sleep, or (no clear
    connection to the sleeps) at the baby's usual time between two feeds. No logs: a feed after each wake."""
    row = lambda at, basis="own": {"at": at, "basis": basis, "change": None}  # noqa: E731
    feeds = [f for f in feeds if -DAYS * DAY <= f < 0]
    wakes = [wake] + [b["end"] for b in blocks[:-1]]
    if not feeds:
        return [row(w, "age") for w in wakes] if months < 12 else []
    after = [min(x) for e in eps if (x := [max(f - e[1], 0) for f in feeds if -10 <= f - e[1] <= NEAR])]
    before = [min(x) for e in eps if (x := [e[0] - f for f in feeds if 0 < e[0] - f <= NEAR])]
    if eps and len(after) >= len(eps) / 2:
        return [row(w + q(median(after))) for w in wakes]
    if eps and len(before) >= len(eps) / 2:
        return [row(b["start"] - max(q(median(before)), GRID)) for b in blocks]
    every = median([b - a for a, b in zip(feeds, feeds[1:], strict=False) if b - a <= 360] or [180])
    return [row(wake + i * every) for i in range(int(DAY // every))]  # a feed in a sleep moves to the wake after it


def _more_sleep(blocks: list[dict], step: int, rhythm: bool, age: Age, name: str, begin: float,
                hold_bedtime: bool = False) -> int:
    """Add about `step` minutes of sleep to the plan, in the way that fits the age. Returns the minutes added."""
    if rhythm:
        # A young baby: the sleep after the longest awake time starts a little earlier (the two longest, for a
        # large step). A new sleep block at a fixed clock time is not a thing that a parent can do.
        gaps = sorted(((b["start"] - a, b) for a, b in zip([blocks[-1]["end"] - DAY] + [x["end"] for x in blocks], blocks,
                                                            strict=False)), key=lambda x: -x[0])
        added = 0
        for gap, b in gaps[:2]:
            if added >= step or gap - GRID < MIN_AWAKE:
                break
            b["change"] = (f"Starts {GRID} minutes earlier than {name}'s usual {clock(b['start'])}. Offer the sleep at "
                           "the first signs that your baby is tired.")
            b["start"] -= GRID
            added += GRID
        return added
    night, naps = blocks[-1], blocks[:-1]
    earlier = 0 if hold_bedtime else min(BED_STEP, step)  # sleep training runs: bedtime is not for the plan
    if naps and night["start"] - earlier < naps[-1]["end"] + 60:
        earlier = 0
    added = earlier
    if earlier:
        night["change"] = f"{earlier} minutes earlier than {name}'s usual {clock(night['start'])}"
        night["usual"] = night["start"]
        night["start"] -= earlier
    rest = step - earlier
    for b in naps:
        more = NAP_STEP
        nxt = min(x["start"] for x in blocks if x["start"] > b["start"])
        if rest >= more and not b.get("optional") and b["end"] + more <= nxt - 60:
            b["change"] = f"{more} minutes longer than {name}'s usual {dur(b['end'] - b['start'])}. Do not wake {name}."
            b["end"] += more
            added += more
            rest -= more
    return added


def _feeds(age: Age, feeds: list[int], begin: float) -> tuple[list[dict], dict | None, dict[int, int]]:
    """The usual feed times of one 24 hours that starts at `begin`, the number of feeds in 24 hours, and the number
    of feeds of each logged day (-1 is the last complete 24 hours)."""
    windows: dict[int, list[float]] = {}
    for f in feeds:
        d = int((f - begin) // DAY)
        if -DAYS <= d < 0:  # complete 24 hours only
            windows.setdefault(d, []).append(f - d * DAY)
    counts = [len(v) for v in windows.values()]
    # The number for the age is for the time with too few logs. From 6 weeks a breastfed baby has none: the logs decide.
    feeds_age = age.feed if age.feed and "p50" in age.feed else None
    count = blend(counts, feeds_age and feeds_age["p50"])
    if feeds_age:
        age.cite(feeds_age["cite"])
    times: list[float] = []
    basis = "own"
    if len(counts) >= MIN_ROWS:
        k = mode(counts)
        same = [v for v in windows.values() if len(v) == k]
        if len(same) >= MIN_ROWS:  # the days with the most common number of feeds, by position
            times = [median(v[i] for v in same) for i in range(k)]
        else:  # no usual number: the usual first feed, then the usual time between feeds
            k = round(median(counts))
            first = median(v[0] for v in windows.values())
            times = [first + i * (DAY / k) for i in range(k)]
    elif feeds_age:  # too few logs, a young baby: the typical number for the age, at the same distance
        k, basis = round(count["value"]), count["basis"]
        times = [begin + 30 + i * (DAY / k) for i in range(k)]
    return [{"at": t, "basis": basis, "change": None} for t in times], count, {d: len(v) for d, v in windows.items()}


def _gaps(rows: list[dict]) -> list[tuple[float, float]]:
    at = sorted(r["at"] for r in rows)
    return list(zip(at, at[1:] + [at[0] + DAY], strict=True)) if at else []


def _block_row(b: dict, name: str) -> dict:
    if "low" in b:
        b["low"], b["high"] = q(b["low"]), q(b["high"])
    usual = "low" in b and clock(b["low"]) != clock(b["high"])
    return {"at": b["start"], "time": clock(b["start"]), "end": clock(b["end"]), "kind": b["kind"], "label": b["label"],
            "part": "night" if b["kind"] == "night" else "day", "basis": b["basis"],
            "earliest": clock(b["low"]) if usual else None, "latest": clock(b["high"]) if usual else None,
            "change": b.get("change"), "optional": bool(b.get("optional")),
            "note": f"About {dur(b['end'] - b['start'])}" + (f". {b['days']}" if b.get("optional") else "")}


def _feed_row(f: dict) -> dict:
    return {"at": f["at"], "time": clock(f["at"]), "end": None, "kind": "feed", "label": "Feed", "part": f["part"],
            "basis": f["basis"], "earliest": None, "latest": None, "change": f["change"], "optional": False, "note": None}


def _fact(facts: list, age: Age, key: str, label: str, v: dict | None, field: str | None, fmt, count: bool = False,
          sub: str | None = None, flag: bool = True) -> None:
    """One number of the child, with the child's own usual range and the range that is common for the age."""
    if v is None:
        return
    c = age.common(field, sub) if field else None
    if c:
        age.cite(c[2])
    usual = None
    if "low" in v and fmt(v["low"]) != fmt(v["high"]):
        usual = f"{fmt(v['low'])} to {fmt(v['high'])}"
    value = v["value"]
    facts.append({"key": key, "label": label, "basis": v["basis"], "samples": v["samples"],
                  "value": fmt(round(value) if count and v["basis"] == "own" else value), "usual": usual,
                  "common": f"{fmt(c[0])} to {fmt(c[1])}" if c else None,
                  "outside": bool(flag and c and v["basis"] == "own" and not c[0] <= value <= c[1])})


def _finish(age: Age, months: float, notes: list[dict], out: dict) -> dict:
    """The rules for the age, and a number for each source that the plan used."""
    bands = table()["sleep_bands"]
    b = next(x for x in bands["bands"] if x["min_months"] <= months and (x["max_months"] is None or months < x["max_months"]))
    notes.append({"text": f"Recommended sleep in 24 hours for this age: {b['rec_low']} to {b['rec_high']} hours. "
                          + ("A nap is included if the child has one. " if months >= 36 else "Naps are included. ")
                          + f"{b['ok_low']} to {b['ok_high']} hours can be right for some children.",
                  "cites": list(b.get("cites") or [bands["cite"]])})
    notes += [{"text": x["text"], "cites": list(x["cites"])} for x in age.pub["notes"]]
    both = out["nudges"] + notes
    for x in both:
        for key in x["cites"]:
            age.cite(key)
    src = table()["sources"]
    sources = [{"n": i + 1, "kind": "link", **{a: b for a, b in src[key].items() if b}} for i, key in enumerate(age.used)]
    for x in both:
        x["cites"] = [age.used.index(key) + 1 for key in x["cites"]]
        if c := x.pop("citation", None):
            n = next((y["n"] for y in sources if y.get("url") == c["url"]), None)
            if n is None:
                n = len(sources) + 1
                sources.append({"n": n, "kind": "link", **c})
            x["cites"] = [n]
    return {"age_band": age.pub["label"], "days": DAYS, **out, "notes": notes, "sources": sources}


def _naps(k: int) -> str:
    return "no nap" if k == 0 else "1 nap" if k == 1 else f"{k} naps"
