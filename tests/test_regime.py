"""The day and night plan: a timeline of sleep blocks and feeds. The start point is the child's own last 14 days;
then one small step toward best practice when the logs are outside a recommended range."""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from frecklebubby.models import Entry
from frecklebubby.services.children import get_child
from frecklebubby.services.regime import blend, pct, published, regime, table

from .conftest import ctx_for, make_family

BNE = ZoneInfo("Australia/Brisbane")
API = "/api/v1"
NOW = datetime(2026, 11, 16, 10, 0, tzinfo=BNE)


def local(day, h, m=0):
    return datetime(2026, 11, day, h, m, tzinfo=BNE)


def add(s, cid, kind, a, b):
    s.add(Entry(child_id=cid, type=kind, started_at=a, ended_at=b, data={}))


def day(s, cid, d, wake=(6, 0), bed=(19, 0), naps=((8, 0, 60), (11, 30, 60), (15, 0, 45)), feeds=((23, 0), (3, 0))):
    """Day d: the night before it ends at `wake`; naps (hour, minute, length); the night feeds of the night before."""
    add(s, cid, "sleep", local(d - 1, *bed), local(d, *wake))
    for h, m, length in naps:
        add(s, cid, "sleep", local(d, h, m), local(d, h, m) + timedelta(minutes=length))
    for h, m in feeds:
        add(s, cid, "nursing", local(d - 1 if h > 12 else d, h, m), local(d - 1 if h > 12 else d, h, m + 10))


async def child(client, birthdate="2026-06-01"):
    _, cid = await make_family(client, birthdate=birthdate)
    s, ctx = ctx_for("a@example.com")
    return s, get_child(s, ctx, cid), cid


def rows(r, feeds=True):
    return [(x["time"], x["end"], x["kind"]) for x in r["schedule"] if feeds or x["kind"] != "feed"]


def changed(r):
    return [(x["time"], x["kind"], x["change"]) for x in r["schedule"] if x["change"]]


async def test_own_days_give_one_timeline_of_sleep_blocks_and_feeds(client):
    s, c, cid = await child(client)  # about 5.5 months; 13.75 hours of sleep: inside the recommended 12 to 16 hours
    for d in range(6, 17):
        day(s, cid, d)
        for h, m in ((6, 10), (10, 0), (14, 0), (18, 30)):  # the feeds of the day
            add(s, cid, "bottle", local(d, h, m), local(d, h, m + 10))
    s.commit()
    r = regime(s, c, BNE, NOW)
    assert r["mode"] == "clock" and r["basis"] == "own" and r["own_days"] >= 9 and r["naps"] == 3
    assert r["confidence"] == "normal"
    # From the morning, in the order of the clock. The night is one block; the night feeds come after its start.
    assert rows(r) == [
        ("06:15", None, "feed"), ("08:00", "09:00", "nap"), ("10:00", None, "feed"), ("11:30", "12:30", "nap"),
        ("14:00", None, "feed"), ("15:00", "15:45", "nap"), ("18:30", None, "feed"), ("19:00", "06:00", "night"),
        ("23:00", None, "feed"), ("03:00", None, "feed")]
    assert [x["part"] for x in r["schedule"]][-3:] == ["night", "night", "night"]
    assert r["nudges"] == [] and changed(r) == []  # inside the ranges: the plan is the child's own pattern
    facts = {f["key"]: f for f in r["facts"]}
    assert facts["feeds"]["value"] == "2" and facts["feeds_24h"]["value"] == "6"
    assert facts["night_sleep"]["value"] == "11 hours" and facts["total"]["value"] == "13.8 hours"
    assert r["notes"][0]["text"].startswith("The start point of this plan is Ada's own times")
    assert all(1 <= n <= len(r["sources"]) for x in r["notes"] + r["nudges"] for n in x["cites"])


async def test_one_unusual_day_does_not_move_the_plan(client):
    s, c, cid = await child(client)
    for d in range(6, 17):
        day(s, cid, d, wake=(9, 30) if d == 12 else (6, 0),
            naps=((11, 0, 60),) if d == 12 else ((8, 0, 90), (11, 30, 90), (15, 0, 45)), feeds=())
    s.commit()
    r = regime(s, c, BNE, NOW)
    assert rows(r) == [("08:00", "09:30", "nap"), ("11:30", "13:00", "nap"), ("15:00", "15:45", "nap"),
                       ("19:00", "06:00", "night")]


async def test_a_little_too_little_sleep_gets_the_smallest_step_and_follows_the_logs(client):
    s, c, cid = await child(client, birthdate="2026-01-10")  # 10 months: 12 to 16 hours recommended, 10 to 18 can be right
    for d in range(6, 17):  # 9 h at night and 2 naps of 45 minutes: 10.5 hours
        day(s, cid, d, bed=(21, 0), naps=((10, 0, 45), (14, 30, 45)), feeds=())
    s.commit()
    r = regime(s, c, BNE, NOW)
    # Below the recommended range, but 10 hours or more can be right: the smallest step, 15 minutes at bedtime.
    assert rows(r) == [("10:00", "10:45", "nap"), ("14:30", "15:15", "nap"), ("20:45", "06:00", "night")]
    assert changed(r) == [("20:45", "night", "15 minutes earlier than Ada's usual 21:00")]
    text = r["nudges"][0]["text"]
    assert len(r["nudges"]) == 1 and "10.5 hours" in text and "12 to 16 hours" in text and r["nudges"][0]["cites"]
    assert "can also be right for some children" in text and "adds about 15 minutes" in text
    assert {f["key"]: f["value"] for f in r["facts"]}["total"] == "10.5 hours"  # the fact is the logs, not the plan
    assert not any("speak to a doctor or nurse" in n["text"] for n in r["notes"][:2])
    # The family follows: bedtime at 20:45 for a week. The next plan starts there and takes the next step.
    for d in range(10, 17):
        s.query(Entry).filter(Entry.child_id == cid, Entry.started_at == local(d - 1, 21)).update(
            {"started_at": local(d - 1, 20, 45)})
    s.commit()
    r2 = regime(s, c, BNE, NOW)
    assert changed(r2) == [("20:30", "night", "15 minutes earlier than Ada's usual 20:45")]


async def test_much_too_little_sleep_gets_a_larger_step_and_the_doctor_note(client):
    s, c, cid = await child(client, birthdate="2026-01-10")
    for d in range(6, 17):  # 8 h at night and 2 naps of 45 minutes: 9.5 hours, below the 10 hours that can be right
        day(s, cid, d, bed=(22, 0), naps=((10, 0, 45), (14, 30, 45)), feeds=())
    s.commit()
    r = regime(s, c, BNE, NOW)
    # A quarter of the gap of 150 minutes: 40 minutes. On the grid of 15 minutes: bedtime takes 15 and one nap takes
    # 15. Not more than the step, and not the full 150.
    assert rows(r) == [("10:00", "11:00", "nap"), ("14:30", "15:15", "nap"), ("21:45", "06:00", "night")]
    assert "adds about 30 minutes" in r["nudges"][0]["text"] and "can also be right" not in r["nudges"][0]["text"]
    assert any("Fewer than 10 hours" in n["text"] and "speak to a doctor or nurse" in n["text"] for n in r["notes"])


async def test_more_sleep_than_recommended_is_never_cut(client):
    s, c, cid = await child(client, birthdate="2026-01-10")  # 10 months
    for d in range(6, 17):  # 12.5 h at night and 2 naps of 2 hours: 16.5 hours, inside 16 to 18 that can be right
        day(s, cid, d, wake=(7, 0), bed=(18, 30), naps=((9, 0, 120), (13, 0, 120)), feeds=())
    s.commit()
    r = regime(s, c, BNE, NOW)
    assert r["nudges"] == [] and changed(r) == []
    assert any("Up to 18 hours can be right for some children, so the plan makes no change" in n["text"] for n in r["notes"])
    # 19.5 hours: not recommended. Still no cut: check the logs, then a doctor, with the warning signs.
    for d in range(6, 17):
        add(s, cid, "sleep", local(d, 15, 15), local(d, 18, 0))
    s.commit()
    r = regime(s, c, BNE, NOW)
    assert changed(r) == [] and len(r["nudges"]) == 1
    text = r["nudges"][0]["text"]
    assert "more than 18 hours" in text and "does not cut sleep" in text and "timer that was not stopped" in text
    assert "speak to a doctor or nurse" in text and "hard to wake" in text


async def test_from_2_years_a_long_late_nap_with_a_late_night_gets_a_note_and_the_nap_is_not_made_shorter(client):
    s, c, cid = await child(client, birthdate="2024-03-01")  # 2 years 8 months
    for d in range(6, 17):  # nap 13:00 to 15:45, night 21:00 to 06:45: 12.5 hours, inside the range
        day(s, cid, d, wake=(6, 45), bed=(21, 0), naps=((13, 0, 165),), feeds=())
    s.commit()
    r = regime(s, c, BNE, NOW)
    assert rows(r) == [("13:00", "15:45", "nap"), ("21:00", "06:45", "night")] and changed(r) == []
    assert not any(x["optional"] for x in r["schedule"])  # a nap on each day is in the plan as before
    text = r["nudges"][0]["text"]
    assert len(r["nudges"]) == 1 and "a nap of about 2.8 hours that ends at about 15:45" in text
    assert "a night sleep from about 21:00 to about 06:45" in text and "the evidence is of low quality" in text
    assert "one thing to try" in text and "The plan does not change the nap." in text
    # The limits of the app's own trigger are not in the text: they are not research findings and not advice.
    assert not any(w in text for w in ("2 hours", "15:00", "20:30", "10 hours"))
    assert [x["title"][:7] for x in r["sources"] if x["n"] in r["nudges"][0]["cites"]] == ["Napping"]  # Thorpe 2015 only
    # The same nap with an early night: no note.
    s, c, cid = await child3(client, birthdate="2024-03-01", email="d@example.com")
    for d in range(6, 17):
        day(s, cid, d, wake=(6, 45), bed=(19, 30), naps=((13, 0, 135),), feeds=())
    s.commit()
    r = regime(s, c, BNE, NOW)
    assert changed(r) == [] and r["nudges"] == []
    # The number of naps is shown next to the typical number, with no step toward it.
    assert {f["key"]: f["value"] for f in r["facts"]}["naps"] == "1"


async def test_a_late_family_inside_the_range_is_not_changed(client):
    s, c, cid = await child(client)
    for d in range(6, 17):  # bedtime 22:30, wake 09:30, one nap: 12.5 hours, inside 12 to 16 hours
        day(s, cid, d, wake=(9, 30), bed=(22, 30), naps=((12, 0, 90),), feeds=())
    s.commit()
    r = regime(s, c, BNE, NOW)
    assert rows(r) == [("12:00", "13:30", "nap"), ("22:30", "09:30", "night")]
    assert r["nudges"] == [] and changed(r) == []


async def test_few_days_mix_with_the_age_and_no_days_use_the_age(client):
    s, c, cid = await child(client)
    r = regime(s, c, BNE, NOW)
    assert r["basis"] == "age" and r["own_days"] == 0 and r["nudges"] == []  # no logs: no step
    kinds = [x["kind"] for x in r["schedule"]]
    assert kinds[-1] == "night" and "nap" in kinds  # typical times for the age
    assert all(x["basis"] == "age" and x["earliest"] is None for x in r["schedule"])
    assert "No complete day of sleep is logged" in r["notes"][0]["text"]
    for d in (15, 16):
        day(s, cid, d, wake=(5, 0))
    s.commit()
    r2 = regime(s, c, BNE, NOW)
    assert r2["basis"] == "mixed" and r2["schedule"][-1]["basis"] == "mixed"
    assert "05:00" < r2["schedule"][-1]["end"] < r["schedule"][-1]["end"]  # between the own time and the age time


async def test_a_child_of_3_years_with_and_without_a_nap(client):
    s, c, cid = await child(client, birthdate="2023-06-01")  # 3.5 years: older than the norms file
    r = regime(s, c, BNE, NOW)
    assert r["basis"] == "age" and r["age_band"] == "3 to 4 years"
    assert [x["kind"] for x in r["schedule"]] == ["nap", "night"]
    assert any("About half of the children of this age still nap" in n["text"] for n in r["notes"])
    # From 3 years the recommended sleep does not say that each child naps.
    assert any("10 to 13 hours. A nap is included if the child has one." in n["text"] for n in r["notes"])
    # The night for the age is from the cohort studies: bedtime to wake time, not measured sleep.
    assert {f["key"]: f["label"] for f in r["facts"]}["night_sleep"] == "Night, bedtime to wake time"
    assert any("It is not measured sleep." in n["text"] for n in r["notes"])
    for d in range(6, 17):  # 11 hours at night: inside 10 to 13 hours. A nap on 1 day only
        day(s, cid, d, wake=(6, 30), bed=(19, 30), naps=((12, 30, 90),) if d == 10 else (), feeds=())
    s.commit()
    r = regime(s, c, BNE, NOW)
    assert rows(r) == [("19:30", "06:30", "night")] and r["naps"] == 0 and r["nudges"] == []
    assert {f["key"]: f["label"] for f in r["facts"]}["night_sleep"] == "Sleep at night"  # the child's own logs


async def test_from_2_years_a_nap_on_some_days_is_a_nap_for_some_days(client):
    s, c, cid = await child(client, birthdate="2023-06-01")  # 3.5 years
    for d in range(6, 17):  # a nap on each second day; 11 hours at night
        day(s, cid, d, wake=(6, 30), bed=(19, 30), naps=((12, 30, 90),) if d % 2 else (), feeds=())
    s.commit()
    r = regime(s, c, BNE, NOW)
    # The nap is at the usual time of the days with a nap. The night is not longer: the nap is not added to it.
    assert rows(r) == [("12:30", "14:00", "nap"), ("19:30", "06:30", "night")] and changed(r) == [] and r["nudges"] == []
    nap = r["schedule"][0]
    assert nap["optional"] and nap["basis"] == "own" and nap["note"] == "About 1.5 hours. On 5 of the last 10 days with logs"
    assert not r["schedule"][1]["optional"]
    note = next(n["text"] for n in r["notes"] if "nap for some days" in n["text"])
    assert "bedtime can be up to 30 minutes earlier" in note and "Do not add the full length of the nap" in note
    assert "does not tell you to stop the nap or to keep it" in note
    # The sleep in 24 hours counts the nap by its share of the days: 11 hours and half of 1.5 hours.
    assert {f["key"]: f["value"] for f in r["facts"]}["total"] == "11.8 hours"


async def test_the_nap_length_for_the_age_stays_in_the_common_range(client):
    s, c, cid = await child(client, birthdate="2023-06-01")  # 3.5 years: about 1 to 2 hours
    for d in (15, 16):  # 2 days only, with a nap of 3 hours: mixed with the value for the age
        day(s, cid, d, wake=(6, 30), bed=(19, 30), naps=((12, 0, 180),), feeds=())
    s.commit()
    r = regime(s, c, BNE, NOW)
    nap = next(x for x in r["schedule"] if x["kind"] == "nap")
    assert nap["basis"] == "mixed" and nap["note"] == "About 2 hours"


async def test_a_day_with_an_awake_time_that_is_not_possible_is_a_rough_guide(client):
    s, c, cid = await child(client, birthdate="2026-07-05")  # 4 months
    for d in range(6, 17):  # only one nap is logged: 7 hours 20 minutes awake after the morning wake
        day(s, cid, d, wake=(5, 40), bed=(19, 10), naps=((13, 0, 80),), feeds=())
    s.commit()
    r = regime(s, c, BNE, NOW)
    assert r["confidence"] == "low" and r["nudges"] == [] and changed(r) == []
    assert "7.2 hours awake with no sleep" in r["notes"][0]["text"] and "not all sleeps are logged" in r["notes"][0]["text"]


def chain(r):
    """Check that a young baby's plan is a day that a parent can follow. Returns the sleeps and the feeds."""
    mins = lambda x: (int(x[:2]) * 60 + int(x[3:]) - 240) % 1440  # noqa: E731  minutes after 04:00
    sleeps = [x for x in r["schedule"] if x["kind"] != "feed"]
    feeds = [x for x in r["schedule"] if x["kind"] == "feed"]
    assert all(int(x[3:]) % 15 == 0 for row in r["schedule"] for x in (row["time"], row["end"]) if x)  # the grid
    if r["schedule"][0]["kind"] == "feed":  # the last sleep ends at the morning wake; the first feed is then, or soon after
        assert 0 <= mins(r["schedule"][0]["time"]) - mins(sleeps[-1]["end"]) <= 30
    for a, b in zip(sleeps, sleeps[1:], strict=False):
        awake = (mins(b["time"]) - mins(a["end"])) % 1440
        assert 15 <= awake <= 240, (a, b)  # no sleeps one on the other, and no awake time that a baby does not have
    # no feed in a sleep, and no two feeds in a row with no sleep between them
    assert not any(mins(b["time"]) < mins(f["time"]) < mins(b["end"]) for b in sleeps for f in feeds)
    kinds = "".join("f" if x["kind"] == "feed" and not x["change"] else "s" if x["kind"] != "feed" else "" for x in r["schedule"])
    assert "ff" not in kinds
    return sleeps, feeds


async def test_a_young_baby_gets_a_chain_of_cycles_and_small_steps(client):
    s, c, cid = await child(client, birthdate="2026-10-07")  # 40 days: no fixed day and night yet
    for d in range(4, 16):  # 8.7 hours of sleep and 7 feeds are logged; nothing between 10:00 and 17:00
        for h, m, length in ((1, 20, 130), (4, 0, 130), (9, 0, 60), (17, 0, 90), (20, 0, 110)):
            add(s, cid, "sleep", local(d, h, m), local(d, h, m) + timedelta(minutes=length))
        for h, m in ((0, 30), (3, 40), (6, 30), (10, 30), (14, 0), (18, 40), (22, 10)):
            add(s, cid, "nursing", local(d, h, m), local(d, h, m + 15))
    s.commit()
    r = regime(s, c, BNE, NOW)
    assert r["mode"] == "rhythm" and r["basis"] == "own" and r["own_days"] == 12
    sleeps, feeds = chain(r)
    # From the usual morning wake (the night sleep ends at 06:10). The 7 hours with no sleep in the logs are not a
    # real awake time: the chain goes on with the baby's usual awake time and usual sleep.
    assert r["schedule"][0]["time"] == "06:30" and r["schedule"][0]["kind"] == "feed" and sleeps[-1]["end"] == "06:15"
    assert len(sleeps) == 7 and sum("10:00" < x["time"] < "17:00" for x in sleeps) >= 2
    # The step for more sleep: ONE sleep starts 15 minutes earlier. No new block at a clock time.
    new = [x for x in sleeps if x["change"]]
    assert len(new) == 1 and "Starts 15 minutes earlier" in new[0]["change"]
    # 7 feeds in the logs are fewer than the floor of 8 for the first 6 weeks: a check text. The plan adds no feed.
    assert not any(x["change"] for x in feeds) and len(feeds) == 7
    assert len(r["nudges"]) == 2 and "14 to 17 hours" in r["nudges"][0]["text"]
    text = r["nudges"][1]["text"]
    assert "about 7 feeds" in text and "At least 8 feeds in 24 hours is a rough guide for the first weeks" in text
    assert "does not add a feed" in text and "wet nappies (about 6 a day from day 5) and weight gain" in text
    assert "More than 10% weight loss, or birth weight not back by 3 weeks: see a health professional" in text
    assert "midwife, health visitor, doctor or nurse" in text and "shows signs of hunger" in text
    assert len(r["nudges"][1]["cites"]) == 5 and all(n["cites"] for n in r["nudges"])
    facts = {f["key"]: f for f in r["facts"]}
    assert facts["feeds_24h"]["value"] == "7" and not facts["feeds_24h"]["outside"]
    assert facts["feeds_24h"]["common"] == "8 to 12 (recommended for the first weeks)"
    assert facts["total"]["label"] == "Sleep logged in 24 hours" and facts["total"]["value"] == "8.7 hours"
    assert any("no fixed day and night yet" in n["text"] and "wake, feed, awake time, sleep" in n["text"] for n in r["notes"])
    # The typical day has more sleep than the middle day of the logs, and the plan says so.
    assert any("typical day of this plan has about" in n["text"] and "8.7 hours" in n["text"] for n in r["notes"])
    # With no logs: a chain with lengths that are typical for the age, and a feed after each wake.
    s2, c2, _ = await child2(client)
    r2 = regime(s2, c2, BNE, NOW)
    assert r2["mode"] == "rhythm" and r2["basis"] == "age" and r2["nudges"] == []
    sleeps2, feeds2 = chain(r2)
    assert len(sleeps2) >= 4 and len(feeds2) == len(sleeps2) and r2["schedule"][0]["time"] == "07:00"


async def test_a_young_baby_with_sleeps_at_different_hours_each_day_gets_a_day_with_no_holes(client):
    s, c, cid = await child(client, birthdate="2026-10-07")
    for d in range(4, 16):  # 5 sleeps a day; the day sleeps move by up to 2 hours from day to day
        shift = (d % 4) * 40
        for h, m, length in ((1, 30, 120), (4, 0, 120)):
            add(s, cid, "sleep", local(d, h, m), local(d, h, m) + timedelta(minutes=length))
        for h, length in ((8, 60), (12, 90), (17, 60)):
            add(s, cid, "sleep", local(d, h) + timedelta(minutes=shift), local(d, h) + timedelta(minutes=shift + length))
        for h in (0, 3, 6, 9, 12, 15, 18, 21):  # each feed is logged as two entries: left, then right
            add(s, cid, "nursing", local(d, h, 30), local(d, h, 40))
            add(s, cid, "nursing", local(d, h, 45), local(d, h, 55))
    s.commit()
    r = regime(s, c, BNE, NOW)
    sleeps, feeds = chain(r)
    assert r["mode"] == "rhythm" and sum(x["kind"] == "nap" for x in sleeps) >= 3
    assert {f["key"]: f["value"] for f in r["facts"]}["feeds_24h"] == "8"  # two sides are one feed
    assert not any("feeds in 24 hours" in n["text"] for n in r["nudges"])


async def test_night_sleeps_that_move_from_day_to_day_do_not_give_hours_awake_at_night(client):
    # From the live server (0.10.0): the sleeps of a baby of 7 weeks start at different times each night. The plan
    # put blocks at the clock times with the most sleep, and showed the baby awake from 21:40 to 01:35, a feed at
    # 22:20 that belonged to no wake, and a feed 10 minutes before a sleep two times.
    s, c, cid = await child(client, birthdate="2026-10-07")
    for d in range(3, 16):
        t = local(d, 6, 30) + timedelta(minutes=(d * 37) % 60)  # the morning wake moves by up to 1 hour
        end = t + timedelta(hours=24)
        k = 0
        while t < end - timedelta(hours=2):  # cycles: a feed at the wake, awake, sleep. The lengths change.
            add(s, cid, "nursing", t + timedelta(minutes=5), t + timedelta(minutes=20))
            awake = 60 + (d * 17 + k * 29) % 60 if 6 <= t.hour < 20 else 30 + (d * 13 + k * 7) % 30
            length = 60 + (d * 23 + k * 31) % 90 if 6 <= t.hour < 20 else 110 + (d * 19 + k * 11) % 60
            a = t + timedelta(minutes=awake)
            add(s, cid, "sleep", a, a + timedelta(minutes=length))
            t, k = a + timedelta(minutes=length), k + 1
    s.commit()
    r = regime(s, c, BNE, NOW)
    assert r["mode"] == "rhythm" and r["basis"] == "own" and r["confidence"] == "normal"
    sleeps, feeds = chain(r)
    mins = lambda x: int(x[:2]) * 60 + int(x[3:])  # noqa: E731
    night = [(mins(b["time"]) - mins(a["end"])) % 1440 for a, b in zip(sleeps, sleeps[1:], strict=False) if a["kind"] == "night"]
    assert night and max(night) <= 75  # at night: feed, and sleep again
    # The logs show a feed at each wake, so each feed of the plan is at a wake: the morning wake, or the end of a sleep.
    assert all(f["time"] in {x["end"] for x in sleeps} for f in feeds if not f["change"]) and len(feeds) >= len(sleeps)


async def test_the_floor_of_8_feeds_ends_at_6_weeks_and_the_common_range_follows_the_age_and_the_milk(client):
    # 7 feeds a day in each case. (birthdate, type, content of the bottle) -> (common range, the check text shows)
    cases = [
        ("2026-10-06", "nursing", None, "8 to 12 (recommended for the first weeks)", True),  # 41 days
        ("2026-10-05", "nursing", None, "4 to 13", False),  # 42 days: the measured range of breastfeed sessions
        ("2026-05-10", "nursing", None, None, False),  # 190 days: no range from 6 months
        ("2026-10-18", "bottle", "Formula", "8 to 12 (recommended for the first weeks)", True),  # 29 days
        ("2026-09-10", "bottle", "Formula", "6 to 8", False),  # 67 days
        ("2026-05-10", "bottle", "Formula", "4 to 5", False),  # 190 days
        ("2026-09-10", "bottle", None, "4 to 13", False),  # the content is not logged: the app does not guess formula
    ]
    for i, (born, kind, milk, common, check) in enumerate(cases):
        s, c, cid = await child3(client, birthdate=born, email=f"f{i}@example.com")
        for d in range(4, 16):
            for h, m in ((0, 30), (3, 40), (6, 30), (10, 30), (14, 0), (18, 40), (22, 10)):
                s.add(Entry(child_id=cid, type=kind, started_at=local(d, h, m), ended_at=local(d, h, m + 15),
                            data={"milk_type": milk} if milk else {}))
        s.commit()
        r = regime(s, c, BNE, NOW)
        fact = {f["key"]: f for f in r["facts"]}["feeds_24h"]
        assert (fact["value"], fact["common"], fact["outside"]) == ("7", common, False), born
        assert any("At least 8 feeds in 24 hours is a rough guide" in n["text"] for n in r["nudges"]) == check, born
        feeds = [x for x in r["schedule"] if x["kind"] == "feed"]
        assert feeds and len(feeds) <= 7 and not any(x["change"] for x in feeds), born  # no feed is added


async def test_in_the_first_4_weeks_a_night_of_more_than_5_hours_with_no_feed_gets_a_feed_in_the_sleep_block(client):
    async def plan(born, email):
        s, c, cid = await child3(client, birthdate=born, email=email)
        for d in range(4, 16):  # a sleep from 23:00 to 05:00, and no feed from 22:40 to 05:10
            for h, m, length in ((23, 0, 360), (8, 0, 120), (12, 0, 120), (16, 20, 100), (19, 30, 120)):
                add(s, cid, "sleep", local(d, h, m), local(d, h, m) + timedelta(minutes=length))
            for h, m in ((5, 10), (7, 30), (10, 10), (11, 50), (14, 10), (16, 10), (18, 10), (22, 40)):
                add(s, cid, "nursing", local(d, h, m), local(d, h, m) + timedelta(minutes=10))
        s.commit()
        return regime(s, c, BNE, NOW)
    r = await plan("2026-10-27", "n1@example.com")  # 20 days
    # The feed is in the middle of the long time, inside the sleep block. No later step moves it or removes it.
    assert [(x["time"], x["kind"], x["change"]) for x in r["schedule"] if x["kind"] == "feed" and x["change"]] == [
        ("02:00", "feed", "New in this plan. Wake Ada for this feed if Ada is asleep.")]
    assert rows(r)[-2:] == [("23:30", "05:00", "night"), ("02:00", None, "feed")]  # the long sleep of the chain
    assert "about 4 to 5 hours" in r["nudges"][-1]["text"] and "Wake Ada" in r["nudges"][-1]["text"]
    assert [x["title"] for x in r["sources"] if x["n"] in r["nudges"][-1]["cites"]][0] == "How Often to Breastfeed"
    # 4.5 hours with no feed (18:10 to 22:40) is not longer than the limit: one new feed only. See above.
    # The same logs at 28 days: the rule does not apply.
    r = await plan("2026-10-19", "n2@example.com")
    assert not any(x["change"] for x in r["schedule"] if x["kind"] == "feed")
    assert not any("4 to 5 hours pass" in n["text"] for n in r["nudges"])


async def test_days_with_many_feeds_give_a_note_and_the_plan_keeps_the_usual_day(client):
    s, c, cid = await child(client)  # about 5.5 months
    for d in range(6, 17):
        day(s, cid, d)
        for h, m in ((6, 10), (10, 0), (14, 0), (18, 30)):
            add(s, cid, "bottle", local(d, h, m), local(d, h, m + 10))
    s.commit()
    usual = regime(s, c, BNE, NOW)
    assert not any("feeds a day in the last 2 days" in n["text"] or "close together" in n["text"] for n in usual["notes"])
    for d in (14, 15):  # the last 2 complete days: 10 feeds, not 6
        for h, m in ((7, 30), (9, 5), (12, 45), (16, 30)):
            add(s, cid, "bottle", local(d, h, m), local(d, h, m + 10))
    s.commit()
    r = regime(s, c, BNE, NOW)
    note = next(n for n in r["notes"] if "feeds a day in the last 2 days" in n["text"])
    assert "about 10 feeds a day" in note["text"] and "The usual number in the days before is 6." in note["text"]
    assert "common and normal in the first 3 to 4 months" in note["text"] and "The plan keeps the usual day" in note["text"]
    assert "wet nappies and the weight" in note["text"] and "doctor or nurse when in doubt" in note["text"] and note["cites"]
    assert "spurt" not in note["text"]
    assert r["schedule"] == usual["schedule"] and r["nudges"] == []  # the typical day did not change
    assert {f["key"]: f["value"] for f in r["facts"]}["feeds_24h"] == "6"


async def test_feeds_close_together_on_half_of_the_days_give_a_note_with_the_part_of_the_day(client):
    s, c, cid = await child(client)
    for d in range(6, 17):
        day(s, cid, d)
        # 10:00 and 10:15 are the two sides of one feed, so the morning has 2 feed starts: not close together.
        # The afternoon has 3 feed starts with 50 minutes between them.
        for h, m in ((6, 10), (10, 0), (10, 15), (10, 55), (16, 0), (16, 50), (17, 40)):
            add(s, cid, "nursing", local(d, h, m), local(d, h, m) + timedelta(minutes=10))
    s.commit()
    r = regime(s, c, BNE, NOW)
    note = next(n for n in r["notes"] if "close together" in n["text"])
    assert "On 10 of the 11 days with logged feeds, Ada had 3 feeds or more close together" in note["text"]
    assert "most often in the afternoon (12:00 to 18:00)" in note["text"] and "morning" not in note["text"]
    assert "one feed for each group of feeds close together: the first one" in note["text"] and note["cites"]
    assert [x["time"] for x in r["schedule"] if x["kind"] == "feed"] == [
        "06:15", "10:00", "11:00", "16:00", "23:00", "03:00"]
    assert {f["key"]: f["value"] for f in r["facts"]}["feeds_24h"] == "8"  # the fact is the logs, not the plan
    # The same logs for a child of 10 months: no note. The check is for a child younger than 6 months.
    s, c, cid = await child3(client)
    for d in range(6, 17):
        day(s, cid, d)
        for h, m in ((6, 10), (16, 0), (16, 50), (17, 40)):
            add(s, cid, "nursing", local(d, h, m), local(d, h, m) + timedelta(minutes=10))
    s.commit()
    assert not any("close together" in n["text"] for n in regime(s, c, BNE, NOW)["notes"])


async def test_a_young_baby_with_a_long_night_gets_naps_and_a_night(client):
    s, c, cid = await child(client, birthdate="2026-09-07")  # 10 weeks, and the logs show a night of 10 hours
    for d in range(6, 17):
        day(s, cid, d, bed=(20, 0), naps=((8, 0, 90), (11, 0, 90), (14, 0, 90), (17, 0, 45)))
    s.commit()
    r = regime(s, c, BNE, NOW)
    assert r["mode"] == "clock" and rows(r, feeds=False)[0] == ("08:00", "09:30", "nap")
    assert rows(r, feeds=False)[-1][2] == "night"


def night_hours(r, kind="night"):
    """The lengths of the night sleeps of a plan (or of the naps), in hours."""
    mins = lambda x: int(x[:2]) * 60 + int(x[3:])  # noqa: E731
    return [(mins(x["end"]) - mins(x["time"])) % 1440 / 60 for x in r["schedule"] if x["kind"] == kind]


async def test_the_longest_night_sleep_of_the_chain_is_at_its_usual_position_in_the_logs(client):
    s, c, cid = await child(client, birthdate="2026-10-07")  # 40 days
    for d in range(4, 16):  # 4 night sleeps: the second one is 2 hours 40 minutes, the others are 2 hours
        for h, m, length in ((1, 30, 120), (4, 0, 120), (8, 0, 60), (11, 0, 75), (14, 0, 60), (17, 0, 45), (19, 30, 120),
                             (22, 15, 160)):
            add(s, cid, "sleep", local(d, h, m), local(d, h, m) + timedelta(minutes=length))
    s.commit()
    r = regime(s, c, BNE, NOW)
    assert r["mode"] == "rhythm" and r["basis"] == "own" and r["confidence"] == "normal"
    sleeps, _ = chain(r)
    night = night_hours(r)
    assert len(night) == 4 and night[1] == max(night) and night[1] >= 2.5 and max(night[:1] + night[2:]) <= 2.25
    assert max(night_hours(r, "nap")) <= night[1] - 1  # clearly longer than each sleep of the day
    assert sleeps[-1]["end"] == "06:00"  # the chain ends at the morning wake
    fact = {f["key"]: f for f in r["facts"]}["longest"]
    assert (fact["value"], fact["basis"], fact["common"], fact["outside"]) == ("2.7 hours", "own", "3.2 hours to 6.8 hours", False)
    assert any("the longest sleep is at the position that it most often has in Ada's logs" in n["text"] for n in r["notes"])
    assert not any("first sleep of the night" in n["text"] for n in r["notes"])


async def test_with_few_logs_the_first_night_sleep_is_the_long_one_from_30_days_and_no_sleep_is_long_before(client):
    s, c, _ = await child(client, birthdate="2026-10-12")  # 35 days, no logs
    r = regime(s, c, BNE, NOW)
    assert r["mode"] == "rhythm" and r["basis"] == "age"
    chain(r)
    night = night_hours(r)
    assert night[0] >= 4.5 and max(night[1:]) <= 2  # the published value for the age, then sleeps as in the day
    fact = {f["key"]: f for f in r["facts"]}["longest"]  # the value for the age shows with its range
    assert (fact["value"], fact["basis"], fact["common"]) == ("5 hours", "age", "3.2 hours to 6.8 hours")
    assert any(x["title"].startswith("Sleep and sleep ecology") for x in r["sources"])  # Sadeh 2009
    note = next(n["text"] for n in r["notes"] if "first sleep of the night" in n["text"])
    assert "This is a start point, not a rule." in note
    s, c, _ = await child3(client, birthdate="2026-11-02")  # 14 days, no logs: no long sleep by rule
    r = regime(s, c, BNE, NOW)
    assert r["mode"] == "rhythm"
    chain(r)
    night = night_hours(r)
    assert len(night) >= 3 and max(night) - min(night) <= 0.25
    assert "longest" not in {f["key"] for f in r["facts"]}
    assert not any("first sleep of the night" in n["text"] for n in r["notes"])


async def test_from_12_weeks_to_4_months_the_logs_decide_between_the_chain_and_naps_with_a_night(client):
    s, c, cid = await child(client, birthdate="2026-08-10")  # 14 weeks. The night has 3 sleeps of 3 hours or less
    for d in range(4, 16):
        for h, m, length in ((2, 45, 180), (8, 0, 60), (11, 0, 75), (14, 30, 60), (17, 0, 30), (19, 30, 150), (23, 0, 180)):
            add(s, cid, "sleep", local(d, h, m), local(d, h, m) + timedelta(minutes=length))
    s.commit()
    r = regime(s, c, BNE, NOW)
    assert r["mode"] == "rhythm" and r["basis"] == "own"
    chain(r)
    night = night_hours(r)
    assert len(night) == 3 and night[1] == max(night) and max(night_hours(r, "nap")) <= 1.25
    note = next(n["text"] for n in r["notes"] if "wake, feed, awake time, sleep" in n["text"])
    assert note.startswith("Ada's logs do not show a long night yet: the longest sleep of a usual night is about 3 hours.")
    assert "no fixed day and night" not in note
    s, c, cid = await child3(client, birthdate="2026-08-10")  # 14 weeks, and the logs show a night of 10 hours
    for d in range(6, 17):
        day(s, cid, d, bed=(20, 0), naps=((8, 0, 90), (11, 0, 90), (14, 0, 90), (17, 0, 45)))
    s.commit()
    r = regime(s, c, BNE, NOW)
    assert r["mode"] == "clock" and rows(r, feeds=False)[-1] == ("20:00", "06:00", "night")
    # 14 weeks with no logs: naps and a night. (Younger than 12 weeks with no logs: the chain, see above.)
    s, c, _ = await child3(client, birthdate="2026-08-10", email="d@example.com")
    assert regime(s, c, BNE, NOW)["mode"] == "clock"
    # 4 months and the same broken nights: naps and a night. From this age the plan has a set day and night.
    s, c, cid = await child3(client, birthdate="2026-07-10", email="e@example.com")
    for d in range(4, 16):
        for h, m, length in ((2, 45, 180), (8, 0, 60), (11, 0, 75), (14, 30, 60), (17, 0, 30), (19, 30, 150), (23, 0, 180)):
            add(s, cid, "sleep", local(d, h, m), local(d, h, m) + timedelta(minutes=length))
    s.commit()
    assert regime(s, c, BNE, NOW)["mode"] == "clock"


async def test_the_values_for_the_age_of_the_longest_sleep_and_the_night_wakes_show_with_a_range(client):
    # No logs. (birthdate) -> (longest sleep with no waking, its range, wakes at night, their range)
    cases = [("2026-06-01", "7.1 hours", "4.6 hours to 9.5 hours", "1", "0 to 3"),  # 5.5 months
             ("2026-01-10", "7.8 hours", "5.2 hours to 10.6 hours", "1", "0 to 3")]  # 10 months
    for i, (born, longest, long_range, wakes, wake_range) in enumerate(cases):
        s, c, _ = await child3(client, birthdate=born, email=f"w{i}@example.com")
        r = regime(s, c, BNE, NOW)
        facts = {f["key"]: f for f in r["facts"]}
        assert (facts["longest"]["value"], facts["longest"]["common"]) == (longest, long_range), born
        assert (facts["wakes"]["value"], facts["wakes"]["common"]) == (wakes, wake_range), born
        titles = [x["title"] for x in r["sources"]]
        assert any(t.startswith("Normal sleep patterns in infants and children") for t in titles), born  # Galland 2012
        assert any(t.startswith("Sleep and sleep ecology") for t in titles), born  # Sadeh 2009
        assert not any("Finnish" in n["text"] or "birth cohorts" in t for n in r["notes"] for t in titles), born
    # The norms file is this project's own calculation, and the source row says so.
    assert table()["sources"]["liu19"]["title"].startswith("This project's own calculation from the app logs of Liu et al.")


async def test_logs_that_fit_no_known_pattern_give_a_rough_guide_and_no_steps(client):
    # A family on night shifts: the child sleeps in the day. The app finds no night, and it must say so.
    s, c, cid = await child(client, birthdate="2026-01-10")
    for d in range(4, 16):
        add(s, cid, "sleep", local(d, 8), local(d, 15))
        add(s, cid, "sleep", local(d, 17), local(d, 18))
    s.commit()
    r = regime(s, c, BNE, NOW)
    assert r["confidence"] == "low" and r["nudges"] == [] and not any(x["change"] for x in r["schedule"])
    assert "do not show one regular pattern" in r["notes"][0]["text"] and "night sleep" in r["notes"][0]["text"]
    # A different number of naps each day: also a rough guide.
    s, c, cid = await child3(client)
    for d in range(4, 16):
        day(s, cid, d, bed=(21, 30), naps=[(9 + 2 * i, 0, 30) for i in range(d % 5)], feeds=())
    s.commit()
    r = regime(s, c, BNE, NOW)
    assert r["confidence"] == "low" and r["nudges"] == [] and "number of naps" in r["notes"][0]["text"]
    # The same days for a baby of 4 months: a changing number of naps is normal there. Not a rough guide.
    s, c, cid = await child3(client, birthdate="2026-07-10", email="e@example.com")
    for d in range(4, 16):
        day(s, cid, d, bed=(21, 30), naps=[(9 + 2 * i, 0, 30) for i in range(d % 5)], feeds=())
    s.commit()
    r = regime(s, c, BNE, NOW)
    assert r["confidence"] == "normal" and any("The number of naps is changing" in n["text"] for n in r["notes"])


async def child3(client, birthdate="2026-01-10", email="c@example.com"):
    _, cid = await make_family(client, email=email, birthdate=birthdate)
    s, ctx = ctx_for(email)
    return s, get_child(s, ctx, cid), cid


async def child2(client):
    _, cid = await make_family(client, email="b@example.com", birthdate="2026-10-07")
    s, ctx = ctx_for("b@example.com")
    return s, get_child(s, ctx, cid), cid


async def test_the_route_and_the_helpers(client):
    h, cid = await make_family(client)
    r = await client.get(f"{API}/children/{cid}/sleep/regime", headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["basis"] == "age" and body["schedule"][-1]["kind"] == "night" and body["sources"] and body["nudges"] == []
    assert pct([1, 2, 3, 4, 5], 0.5) == 3 and pct([0, 10], 0.1) == 1
    assert blend([], None) is None and blend([], 7)["basis"] == "age"
    assert blend([10, 10], 20) == {"value": 16, "basis": "mixed", "samples": 2}
    assert blend([1, 1, 1, 1, 50], 20)["value"] == 1  # 5 days: own median only, the tail does not count
    # The number of naps for the age with no norms file: 3 to 5 months, 2 from 6 to 11 months, 1 from 12 months.
    assert [published(m).get("naps", 1) for m in (2, 5, 8, 14, 30)] == [3, 3, 2, 1, 1]
