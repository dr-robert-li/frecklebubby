"""Huckleberry import: jobs, idempotency, isolation, password safety, restart recovery, 501."""

import asyncio
import copy
import json
import logging
import sys
from contextlib import asynccontextmanager
from datetime import timedelta

import pytest

pytest.importorskip("huckleberry_api")

from frecklebubby.config import get_settings  # noqa: E402
from frecklebubby.db import SessionLocal  # noqa: E402
from frecklebubby.importer import fake, huckleberry  # noqa: E402
from frecklebubby.models import Entry, HbAccount, ImportJob, Notification  # noqa: E402

from .conftest import as_user, make_family  # noqa: E402

PASSWORD = "Zq7-very-secret-pw-91"
EXPECTED = {"sleep": 12, "nursing": 12, "bottle": 6, "nappy": 11, "potty": 1, "activity": 6, "pump": 3, "solids": 3,
            "growth": 2, "temperature": 2, "medicine": 2}


@pytest.fixture
def hb(monkeypatch):
    """A fake account whose rows a test can change. Returns the FakeHuckleberry."""
    client = fake.FakeHuckleberry(copy.deepcopy(fake.ROWS))

    @asynccontextmanager
    async def factory(email, password, timezone, token=None):
        if password == fake.WRONG_PASSWORD or token == "bad":
            raise huckleberry.SignInFailed
        yield client

    monkeypatch.setattr(huckleberry, "client_factory", factory)
    return client


async def start(client, h, password=PASSWORD):
    return await client.post("/api/v1/import/huckleberry", headers=h,
                             json={"email": "parent@example.com", "password": password,
                                   "timezone": "Australia/Brisbane"})


async def finish(client, h, job_id):
    for _ in range(500):
        r = await client.get(f"/api/v1/import/jobs/{job_id}", headers=h)
        assert r.status_code == 200, r.text
        if r.json()["status"] in ("done", "failed"):
            return r.json()
        await asyncio.sleep(0.01)
    raise AssertionError("import did not finish")


async def run_import(client, h, password=PASSWORD):
    r = await start(client, h, password)
    assert r.status_code == 202, r.text
    return await finish(client, h, r.json()["job_id"])


def imported_entries():
    with SessionLocal() as s:
        return list(s.query(Entry).filter(Entry.source == "import"))


async def test_import_and_reimport(client, hb):
    h, own_child = await make_family(client)
    job = await run_import(client, h)
    assert job["status"] == "done", job
    assert job["error"] is None
    assert job["progress"]["children"] == 2 and job["progress"]["skipped"] == 0
    assert job["progress"]["entries"] == EXPECTED
    assert job["progress"]["stage"] == "Done"

    kids = (await client.get("/api/v1/children", headers=h)).json()
    assert [k["name"] for k in kids] == ["Ada", "Mia", "Leo"]
    mia, leo = kids[1], kids[2]
    assert (mia["birthdate"], mia["sex"], mia["night_start"], mia["morning_cutoff"]) == ("2026-05-10", "F", "19:30",
                                                                                        "06:30")
    assert (leo["birthdate"], leo["sex"]) == ("2025-01-15", "M")
    leo_entries = (await client.get(f"/api/v1/children/{leo['id']}/entries?type=growth", headers=h)).json()
    assert leo_entries[0]["data"] == {"weight_kg": 11.0, "height_cm": 83.82, "head_cm": 46.99}
    assert leo_entries[0]["source"] == "import"
    assert (await client.get(f"/api/v1/children/{own_child}/entries", headers=h)).json() == []
    assert len(imported_entries()) == 60

    # Second run: same counts, no duplicates.
    again = await run_import(client, h)
    assert again["progress"]["entries"] == EXPECTED and again["progress"]["children"] == 2
    assert len(imported_entries()) == 60
    assert len((await client.get("/api/v1/children", headers=h)).json()) == 3

    # A changed row is updated, a new row is added, a removed row stays.
    bottle = next(e for e in hb.rows["fake-mia"]["feed"] if e.id == "fake-mia-bottle0")  # 120 ml
    bottle.data.amount = 150.0
    new = copy.deepcopy(hb.rows["fake-mia"]["diaper"][0])
    new.id = "batchdoc/row7"  # a row inside a multi container
    hb.rows["fake-mia"]["diaper"].append(new)
    del hb.rows["fake-leo"]["activities"][0]
    third = await run_import(client, h)
    assert third["status"] == "done"
    rows = {e.external_id: e for e in imported_entries()}
    assert len(rows) == 61
    assert rows[f"hb:feed:{bottle.id}"].data["amount_ml"] == 150.0
    assert "hb:diaper:row7" in rows
    assert "hb:activities:fake-leo-act0" in rows

    # Huckleberry moves a row into a container: the id changes, the entry stays one entry.
    bottle.id = f"batchdoc/{bottle.id}"
    await run_import(client, h)
    assert len(imported_entries()) == 61
    bottle.id = bottle.id.split("/")[1]


async def test_import_into_a_child_you_have(client, hb, monkeypatch):
    h, own = await make_family(client)
    body = {"email": "parent@example.com", "password": PASSWORD, "timezone": "Australia/Brisbane", "child_id": own}

    async def go():
        r = await client.post("/api/v1/import/huckleberry", headers=h, json=body)
        assert r.status_code == 202, r.text
        return await finish(client, h, r.json()["job_id"])

    # The fake account has two children: nothing is imported.
    job = await go()
    assert job["status"] == "failed" and "has 2 children" in job["error"] and imported_entries() == []

    # One Huckleberry child: its entries go to the child of the family, which keeps its name. No new child.
    monkeypatch.setattr(fake, "USER", fake.USER.model_copy(update={"childList": fake.USER.childList[:1]}))
    before = (await client.get("/api/v1/me", headers=h)).json()["children"]
    job = await go()
    assert job["status"] == "done" and job["progress"]["children"] == 1, job
    assert (await client.get("/api/v1/me", headers=h)).json()["children"] == before
    assert imported_entries() and {e.child_id for e in imported_entries()} == {own}
    count = len(imported_entries())

    # Again with no choice: the Huckleberry child is found by its link. No new child, no copies.
    assert (await run_import(client, h))["status"] == "done"
    assert len((await client.get("/api/v1/me", headers=h)).json()["children"]) == 1
    assert len(imported_entries()) == count

    # A child of another family is refused.
    h2, _ = await make_family(client, email="other@example.com")
    r = await client.post("/api/v1/import/huckleberry", headers=h2, json=body)
    assert r.status_code == 404


async def test_family_isolation(client, hb):
    ha, _ = await make_family(client, "a@example.com")
    hb_user, _ = await make_family(client, "b@example.com", child="Bo")
    job = await run_import(client, ha)
    assert (await client.get(f"/api/v1/import/jobs/{job['id']}", headers=hb_user)).status_code == 404
    assert [k["name"] for k in (await client.get("/api/v1/children", headers=hb_user)).json()] == ["Bo"]
    # The same Huckleberry account in family B must not touch family A's children.
    other = await run_import(client, hb_user)
    assert other["status"] == "failed"
    assert "already in another family" in other["error"]
    assert [k["name"] for k in (await client.get("/api/v1/children", headers=ha)).json()] == ["Ada", "Mia", "Leo"]
    # No family yet → 409 from the family check.
    assert (await start(client, as_user("c@example.com"))).status_code == 409


async def test_wrong_password(client, hb):
    h, _ = await make_family(client)
    job = await run_import(client, h, fake.WRONG_PASSWORD)
    assert job["status"] == "failed"
    assert job["error"] == "Huckleberry sign-in failed. Check the email and password."
    assert len(imported_entries()) == 0


async def test_one_job_per_family(client, monkeypatch):
    gate = asyncio.Event()

    @asynccontextmanager
    async def slow(email, password, timezone):
        await gate.wait()
        yield fake.FakeHuckleberry()

    monkeypatch.setattr(huckleberry, "client_factory", slow)
    h, _ = await make_family(client)
    first = await start(client, h)
    assert first.status_code == 202
    second = await start(client, h)
    assert second.status_code == 409
    assert second.json()["detail"] == "An import is already running. Wait until it is done."
    gate.set()
    assert (await finish(client, h, first.json()["job_id"]))["status"] == "done"
    third = await start(client, h)  # free again
    assert third.status_code == 202
    assert (await finish(client, h, third.json()["job_id"]))["status"] == "done"


async def test_password_never_stored_or_logged(client, hb, monkeypatch, caplog, tmp_path):
    caplog.set_level(logging.DEBUG)
    h, _ = await make_family(client)
    job = await run_import(client, h)
    assert job["status"] == "done"

    # A failure whose text holds the password is logged with the password hidden.
    @asynccontextmanager
    async def broken(email, password, timezone):
        raise RuntimeError(f"bad request with {password}")
        yield

    monkeypatch.setattr(huckleberry, "client_factory", broken)
    failed = await run_import(client, h)
    assert failed["status"] == "failed"
    assert failed["error"] == "The import stopped because of an error. Try again later."
    assert "bad request with ***" in caplog.text

    assert PASSWORD not in json.dumps(job) + json.dumps(failed)
    assert PASSWORD not in caplog.text
    with SessionLocal() as s:
        for j in s.query(ImportJob):
            assert PASSWORD not in json.dumps([j.progress, j.error, j.status])
        s.commit()
    for f in tmp_path.iterdir():
        if f.is_file() and f.name.startswith("frecklebubby.db"):
            assert PASSWORD.encode() not in f.read_bytes(), f.name


async def test_restart_marks_running_job_failed(client, hb):
    h, _ = await make_family(client)
    me = (await client.get("/api/v1/me", headers=h)).json()
    with SessionLocal() as s:
        s.add(ImportJob(family_id=me["family"]["id"], status="running", progress={"stage": "Reading sleep for Mia"}))
        s.commit()
        job_id = s.query(ImportJob).one().id
    r = await client.get(f"/api/v1/import/jobs/{job_id}", headers=h)
    assert r.json()["status"] == "failed"
    assert r.json()["error"] == "The server stopped during the import. Start it again."
    assert (await run_import(client, h))["status"] == "done"


async def test_501_without_the_extra(client, monkeypatch):
    monkeypatch.setattr(huckleberry, "client_factory", None)
    monkeypatch.delenv("HUCKLEBERRY_FAKE", raising=False)
    monkeypatch.setitem(sys.modules, "huckleberry_api", None)  # import fails as if not installed
    h, _ = await make_family(client)
    r = await start(client, h)
    assert r.status_code == 501
    assert "uv sync --extra import" in r.json()["detail"]
    with SessionLocal() as s:
        assert s.query(ImportJob).count() == 0


async def test_fake_switch_only_in_dev(client, monkeypatch):
    monkeypatch.setattr(huckleberry, "client_factory", None)
    monkeypatch.setenv("HUCKLEBERRY_FAKE", "1")
    h, _ = await make_family(client)
    job = await run_import(client, h)
    assert job["status"] == "done" and job["progress"]["entries"] == EXPECTED
    assert huckleberry._factory() is fake.fake_client
    monkeypatch.setenv("AUTH_MODE", "clerk")
    get_settings.cache_clear()
    assert huckleberry._factory() is huckleberry.real_client


async def test_bad_input(client, hb):
    h, _ = await make_family(client)
    r = await client.post("/api/v1/import/huckleberry", headers=h,
                          json={"email": "x@example.com", "password": PASSWORD, "timezone": "Mars/Base"})
    assert r.status_code == 422 and PASSWORD not in r.text
    r = await client.post("/api/v1/import/huckleberry", headers=h,
                          json={"email": "not-an-email", "password": PASSWORD, "timezone": "UTC"})
    assert r.status_code == 422 and PASSWORD not in r.text


async def test_keep_in_sync(client, hb):
    h, own = await make_family(client)
    sign_in = {"email": "parent@example.com", "password": PASSWORD, "timezone": "Australia/Brisbane"}
    kids = (await client.post("/api/v1/import/huckleberry/children", headers=h, json=sign_in)).json()
    assert kids == [{"cid": "fake-mia", "name": "Mia", "child_id": None},
                    {"cid": "fake-leo", "name": "Leo", "child_id": None}]
    assert (await client.get("/api/v1/import/huckleberry/sync", headers=h)).json()["enabled"] is False

    # Only Mia, into the child of the family, with sync each 2 hours over the last 24 hours.
    r = await client.post("/api/v1/import/huckleberry", headers=h, json=sign_in | {
        "children": [{"cid": "fake-mia", "child_id": own, "sync": True}], "every_hours": 2, "lookback_hours": 24})
    job = await finish(client, h, r.json()["job_id"])
    assert job["status"] == "done" and job["progress"]["children"] == 1, job
    assert {e.child_id for e in imported_entries()} == {own}
    state = (await client.get("/api/v1/import/huckleberry/sync", headers=h)).json()
    assert (state["enabled"], state["every_hours"], state["lookback_hours"], state["children"]) == (True, 2, 24, [own])
    with SessionLocal() as s:
        account = s.query(HbAccount).one()
        assert "fake-token" not in account.token and PASSWORD not in account.token  # encrypted, and no password
    count = len(imported_entries())
    key = huckleberry._key_file(account.family_id)
    assert key.exists() and key.stat().st_mode & 0o777 == 0o600

    mia = hb.rows["fake-mia"]
    nap, night = (next(e for e in mia["sleep"] if e.id == f"fake-mia-{k}") for k in ("nap0", "night0"))  # 3 h, 14 h ago
    old = next(e for e in mia["sleep"] if e.id == "fake-mia-nap2")  # 51 hours ago: not in the window

    def entry(row):
        return next(e for e in imported_entries() if e.external_id == f"hb:sleep:{row.id}")

    # Here: edit the night, delete a nappy, and log a bottle. In Huckleberry: change the night, delete two naps,
    # and log the same bottle 2 minutes later.
    r = await client.patch(f"/api/v1/entries/{entry(night).id}", headers=h, json={"notes": "Mine"})
    assert r.status_code == 200, r.text
    nappy = mia["diaper"][0]
    gone = next(e for e in imported_entries() if e.external_id == f"hb:diaper:{nappy.id}")
    assert (await client.delete(f"/api/v1/entries/{gone.id}", headers=h)).status_code == 204
    bottle = copy.deepcopy(next(e for e in mia["feed"] if e.id == "fake-mia-bottle0"))
    bottle.id, bottle.data.start = "new-bottle", fake.NOW.timestamp() - 3600
    r = await client.post(f"/api/v1/children/{own}/entries", headers=h, json={
        "type": "bottle", "started_at": (fake.NOW - timedelta(minutes=62)).isoformat(), "data": {"amount_ml": 90}})
    assert r.status_code == 201, r.text
    local = r.json()["id"]
    night.data.duration = 9 * 3600
    mia["feed"].append(bottle)
    mia["sleep"].remove(nap)
    mia["sleep"].remove(old)

    await huckleberry.sync_account(account.id)
    ext = {e.external_id for e in imported_entries()}
    assert f"hb:sleep:{nap.id}" not in ext  # gone from Huckleberry, in the window: deleted here
    assert f"hb:sleep:{old.id}" in ext  # gone from Huckleberry, older than the window: stays
    assert f"hb:diaper:{nappy.id}" not in ext and "hb:feed:new-bottle" not in ext  # not brought back; not doubled
    assert entry(night).notes == "Mine" and len(imported_entries()) == count - 2
    review = (await client.get("/api/v1/import/huckleberry/review", headers=h)).json()
    assert sorted((c["kind"], c["mine"]["type"]) for c in review) == [("double", "bottle"), ("edited", "sleep")]
    with SessionLocal() as s:
        assert [n.title for n in s.query(Notification)] == ["Huckleberry entries need review"]

    # A second sync asks nothing new. Then: Huckleberry wins for the night, and the two bottles stay.
    await huckleberry.sync_account(account.id)
    assert len((await client.get("/api/v1/import/huckleberry/review", headers=h)).json()) == 2
    h2, _ = await make_family(client, email="other@example.com")  # another family cannot decide these pairs
    await client.post("/api/v1/import/huckleberry/review", headers=h2, json={"decision": "theirs"})
    assert (await client.get("/api/v1/import/huckleberry/review", headers=h2)).json() == []
    assert len((await client.get("/api/v1/import/huckleberry/review", headers=h)).json()) == 2
    for c in review:
        r = await client.post("/api/v1/import/huckleberry/review", headers=h, json={
            "decision": "theirs" if c["kind"] == "edited" else "both", "ids": [c["id"]]})
        assert r.status_code == 204, r.text
    assert (await client.get("/api/v1/import/huckleberry/review", headers=h)).json() == []
    assert entry(night).notes != "Mine" and entry(night).imported is None
    assert "hb:feed:new-bottle" in {e.external_id for e in imported_entries()}
    assert (await client.get(f"/api/v1/entries/{local}", headers=h)).status_code == 200

    # The deleted nappy is on the left-out list with its values, and comes back when asked.
    left = (await client.get("/api/v1/import/huckleberry/review?left_out=true", headers=h)).json()
    assert [(c["kind"], c["theirs"]["type"], c["mine"]) for c in left] == [("deleted", "nappy", None)]
    r = await client.post("/api/v1/import/huckleberry/review", headers=h2, json={"decision": "restore", "ids": [left[0]["id"]]})
    assert f"hb:diaper:{nappy.id}" not in {e.external_id for e in imported_entries()}  # not by another family
    r = await client.post("/api/v1/import/huckleberry/review", headers=h, json={"decision": "restore", "ids": [left[0]["id"]]})
    assert r.status_code == 204 and f"hb:diaper:{nappy.id}" in {e.external_id for e in imported_entries()}
    await huckleberry.sync_account(account.id)
    assert len(imported_entries()) == count  # the two deleted naps are gone; the bottle and the nappy are back

    # Deleted again: it goes back on the left-out list, and the next sync does not bring it back.
    back = next(e for e in imported_entries() if e.external_id == f"hb:diaper:{nappy.id}")
    assert (await client.delete(f"/api/v1/entries/{back.id}", headers=h)).status_code == 204
    await huckleberry.sync_account(account.id)
    assert f"hb:diaper:{nappy.id}" not in {e.external_id for e in imported_entries()}
    assert len((await client.get("/api/v1/import/huckleberry/review?left_out=true", headers=h)).json()) == 1

    # A token that Huckleberry refuses stops the sync and tells the family. Off deletes the token.
    with SessionLocal() as s:
        s.query(HbAccount).one().token = huckleberry._fernet(account.family_id).encrypt(b"bad").decode()
        s.commit()
    await huckleberry.sync_account(account.id)
    assert "stopped" in (await client.get("/api/v1/import/huckleberry/sync", headers=h)).json()["error"]
    await huckleberry.sync_due()  # a stopped sync does not run
    assert (await client.delete("/api/v1/import/huckleberry/sync", headers=h)).status_code == 204
    with SessionLocal() as s:
        assert s.query(HbAccount).count() == 0
    assert key.exists() is False  # off also deletes the key of the family
