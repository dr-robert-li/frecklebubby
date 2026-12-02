"""M13 development data: each item is supported by an exact phrase of a bundled library file."""
import json
from pathlib import Path

import pytest

from frecklebubby.knowledge.ingest import front_matter

DATA = Path(__file__).parents[1] / "src" / "frecklebubby" / "data"
LIB = DATA / "library"
ITEMS = json.loads((DATA / "development.json").read_text(encoding="utf-8"))
FIELDS = ("title", "publisher", "url", "licence", "year", "retrieved")


def text(name):
    return (LIB / f"{name}.md").read_text(encoding="utf-8")


@pytest.mark.parametrize("item", ITEMS, ids=[i["key"] for i in ITEMS])
def test_item(item):
    assert item["domain"] in ("physiological", "behavioural", "activity")
    assert item["phrase"] in text(item["library"])
    if item.get("tip"):
        assert item["tip"] in text(item["tip_library"])
    days = [item[k] for k in ("from_days", "typical_days", "to_days") if item[k] is not None]
    assert days and days == sorted(days) and days[0] >= 0
    assert "should" not in item["text"].lower()
    assert {"title", "publisher", "url"} <= item["source"].keys()


def test_keys_unique():
    keys = [i["key"] for i in ITEMS]
    assert len(keys) == len(set(keys))


def test_corrected_age_phrases():
    body = text("corrected-age-premature")
    assert "until they are 2 years old." in body
    assert "to track development until 2 years of age" in body


@pytest.mark.parametrize("path", sorted(LIB.glob("*.md")), ids=lambda p: p.stem)
def test_front_matter(path):
    meta, body = front_matter(path.read_text(encoding="utf-8"))
    assert all(meta.get(f) for f in FIELDS), [f for f in FIELDS if not meta.get(f)]
    assert body.strip()


# The files of the sleep and feeding review: each phrase is a ruling of the owner.
REVIEW_PHRASES = [
    ("feeding-frequency-cluster-growth-spurts", "It is not a measured norm."),
    ("feeding-frequency-cluster-growth-spurts", "The range between babies was 4 to 13 sessions."),
    ("feeding-frequency-cluster-growth-spurts", "There is no research definition of cluster feeding."),
    ("feeding-frequency-cluster-growth-spurts", "These ages are not found in studies."),
    ("feeding-frequency-cluster-growth-spurts", "more sleep for about 2 days"),
    ("feeding-frequency-cluster-growth-spurts", "a loss of more than 10% of the birth weight"),
    ("feeding-frequency-cluster-growth-spurts", "That is 6 to 8 feeds in 24 hours."),
    ("sleep-by-age-naps-night", "From about 2 months, the night sleep is longer than a nap in the studies."),
    ("sleep-by-age-naps-night", "5.7 hours at 0 to 5 months, with limits of 1.8 to 9.6 hours"),
    ("sleep-by-age-naps-night", "stays at about the same level from 3 to 12 months"),
    ("sleep-by-age-naps-night", "between 4 and 5 years, about 1 in 5 children still nap"),
    ("sleep-by-age-naps-night", "No guidance document gives a maximum length of a nap or a latest time for a nap."),
    ("sleep-by-age-naps-night", "These ranges rest on the consensus of experts."),
    ("sleep-by-age-naps-night", "the time from the usual bedtime to the usual wake time"),
    ("newborn-weight-loss", "are not found in studies"),
]


@pytest.mark.parametrize(("name", "phrase"), REVIEW_PHRASES)
def test_review_phrase_is_in_file(name, phrase):
    assert phrase in text(name)


def test_nap_file_does_not_say_94_percent():
    assert "94%" not in text("sleep-by-age-naps-night")


@pytest.mark.parametrize("path", sorted(LIB.glob("*.md")), ids=lambda p: p.stem)
def test_licence_wording(path):
    meta, body = front_matter(path.read_text(encoding="utf-8"))
    licence = meta["licence"]
    if "best-start-in-life" in meta["url"]:  # all rights reserved: only the app's own words
        assert "all rights reserved" in licence and "own words" in licence
    elif "www.nhs.uk" in meta["url"]:  # the wording that the Open Government Licence asks for stored text
        assert licence.startswith("Contains public sector information licensed under the Open Government Licence v3.0.")
    if meta["publisher"] == "CDC":  # CDC text is kept unchanged; a summary has Frecklebubby as its publisher
        assert licence.startswith("Public domain")
    assert "cluster feed for a few days" not in body  # a sentence of a Best Start in Life page
