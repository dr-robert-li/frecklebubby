"""Migration from Huckleberry (optional extra `import`, spec section 13).

The mapping functions are pure: they take the rows of the fork's Pydantic models (`huckleberry_api.firebase_types`)
and return Frecklebubby fields in canonical units. The runner reads the account in a background task and upserts
by `external_id`. The password lives only in the memory of that task: it is not stored, logged or put in the job.

"Keep in sync" stores the sign-in token of the account, encrypted, and reads the last hours or days again on a
schedule. The sync goes one way, from Huckleberry to Frecklebubby. It never changes an entry that was made here or
an imported entry that was edited here. A row that clashes with such an entry goes on the review list (`HbClash`).
"""

import asyncio
import base64
import copy
import hashlib
import json
import logging
import math
import os
import re
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import Any, Protocol
from zoneinfo import ZoneInfo

from cryptography.fernet import Fernet, InvalidToken
from pydantic import ValidationError
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import SessionLocal, utcnow
from ..models import Child, Entry, HbAccount, HbClash, ImportJob
from ..plugins import registry
from ..schemas import DATA_MODELS
from ..services import Conflict, Ctx, Invalid, NotFound, ServiceError, zone
from ..services.children import get_child as family_child
from ..services.entries import snapshot, validate
from ..services.notifications import notify

log = logging.getLogger(__name__)

OZ_ML = 29.5735295625  # US fluid ounce
LB_KG = 0.45359237
FT_CM = 30.48
IN_CM = 2.54
MS_EPOCH = 100_000_000_000  # same threshold as the fork's _MS_EPOCH_THRESHOLD: larger values are milliseconds
# The fork's diaper writer: "App uses: 0.0 = little, 50.0 = medium, 100.0 = big. Other values are no quantity."
QUANTITY = {0: "little", 50: "medium", 100: "big"}
TRACKERS = ("sleep", "feed", "diaper", "health", "pump", "activities")
LABELS = {"sleep": "sleep", "feed": "feeds", "diaper": "nappies", "health": "health", "pump": "pumping",
          "activities": "activities"}
# shortcut: fixed 30-day windows; a row the fork cannot read loses its whole window (named in skipped_reasons).
WINDOW = timedelta(days=30)
MAX_REASONS = 20
# Ranges that real history can pass: a nursing timer left on, a very small preterm baby. Rows that pass only these
# limits are imported as they are. Other out-of-range values (bottle, pump, temperature) are most likely typing
# errors and are skipped with a reason.
LENIENT = {"nursing": {"left_seconds", "right_seconds"}, "growth": {"weight_kg", "height_cm", "head_cm"}}
SIGN_IN_FAILED = "Huckleberry sign-in failed. Check the email and password."
NOT_INSTALLED = ("The Huckleberry import is not installed on this server. "
                 "Install it with: uv sync --extra import. Then start the server again.")


class Skip(Exception):
    """A row that cannot become an entry. The message is the reason."""


class SignInFailed(Exception):
    """Wrong email or password. Has no text, so it cannot carry the password."""


class Stop(Exception):
    """Stops the job with a plain message for the user."""


class NotInstalled(ServiceError):
    status = 501


class Client(Protocol):
    """The part of `huckleberry_api.HuckleberryAPI` the import uses."""

    async def get_user(self) -> Any: ...
    async def get_child(self, child_uid: str) -> Any: ...
    async def list_entries(self, child_uid: str, tracker: str, start_time: datetime, end_time: datetime) -> list: ...


# (email, password, timezone, token=None) -> async context that yields a signed-in Client or raises SignInFailed.
# With a token (from `Client.token`) the sign-in needs no email and no password.
Factory = Callable[..., AbstractAsyncContextManager[Client]]
client_factory: Factory | None = None  # tests set this
_RUNNING: dict[int, asyncio.Task] = {}
_SYNCING: set[int] = set()  # family ids with a sync in progress
NEAR = timedelta(minutes=5)  # a Huckleberry row this near to an entry of the same type made here is the same event
MARGIN = timedelta(hours=1)  # the sync reads this much more than it prunes


# --- pure mapping -----------------------------------------------------------------------------------


def _ts(value: float) -> datetime:
    v = float(value)
    if not math.isfinite(v):
        raise Skip("the time is not a number")
    if v > MS_EPOCH:
        v /= 1000
    return datetime.fromtimestamp(v, UTC).replace(microsecond=0)


def _after(start: datetime, seconds: float | None) -> datetime | None:
    return None if seconds is None else start + timedelta(seconds=round(float(seconds)))


def _text(value: Any) -> str | None:
    return (value.strip() or None) if isinstance(value, str) else None


def _join(*parts: str | None) -> str | None:
    return " ".join(p for p in parts if p) or None


def _flags(model: Any) -> list[str]:
    return [k for k, v in model.model_dump(by_alias=True).items() if v] if model is not None else []


def _ml(value: float | None, units: str | None) -> float | None:
    return None if value is None else round(float(value) * (OZ_ML if units == "oz" else 1), 1)


def _qty(value: float | None) -> str | None:
    return None if value is None else QUANTITY.get(float(value))


def weight_kg(value: float | None, units: str | None) -> float | None:
    """`lbs.oz` values are decimal pounds (live app: 14.125 = 14 lb 2 oz). No unit = kg."""
    if value is None:
        return None
    return round(float(value) * (LB_KG if units == "lbs.oz" else 1), 3)


def height_cm(value: float | None, units: str | None) -> float | None:
    """`ft.in` values are decimal feet (live app: 5.3333 = 5 ft 4 in). No unit = cm."""
    if value is None:
        return None
    v = float(value)
    if units == "ft.in":
        # The fork's own log_growth writes inches under "ft.in"; no child is 8 feet tall, so a larger value is inches.
        v *= FT_CM if v <= 8 else IN_CM
    return round(v, 2)


def head_cm(value: float | None, units: str | None) -> float | None:
    """`hin` = inches, `hcm` (or no unit) = cm."""
    if value is None:
        return None
    return round(float(value) * (IN_CM if units == "hin" else 1), 2)


def celsius(value: float, units: str) -> float:
    v = float(value)
    return round((v - 32) * 5 / 9 if units == "F" else v, 2)


def _hhmm(value: Any) -> str | None:
    # shortcut: numeric nightStart/morningCutoff have no documented unit, so they are not imported.
    m = re.fullmatch(r"(\d{1,2}):(\d{2})(:\d{2})?", value.strip()) if isinstance(value, str) else None
    if not m or int(m[1]) > 23 or int(m[2]) > 59:
        return None
    return f"{int(m[1]):02}:{m[2]}"


def _birthdate(value: Any, tz: ZoneInfo) -> date | None:
    try:
        if isinstance(value, str):
            return date.fromisoformat(value.strip()[:10])
        if isinstance(value, int | float):
            return _ts(value).astimezone(tz).date()
    except (ValueError, OverflowError, OSError, Skip):
        pass
    return None


def map_child(doc: Any, nickname: str | None, tz: ZoneInfo) -> dict[str, Any]:
    """FirebaseChildDocument (or None) → child fields. `birthdate` is None when Huckleberry has no usable one."""
    name = (getattr(doc, "childsName", None) or nickname or "").strip()[:100] or "Child"
    birth = _birthdate(getattr(doc, "birthdate", None), tz)
    gender = getattr(doc, "gender", None)
    return {"name": name, "birthdate": min(birth, date.today()) if birth else None,
            "sex": gender if gender in ("F", "M") else None,
            "night_start": _hhmm(getattr(doc, "nightStart", None)),
            "morning_cutoff": _hhmm(getattr(doc, "morningCutoff", None))}


def _entry(type_: str, start: datetime, end: datetime | None, data: dict, notes: str | None) -> dict[str, Any]:
    return {"type": type_, "started_at": start, "ended_at": end,
            "data": {k: v for k, v in data.items() if v is not None}, "notes": notes}


def map_row(tracker: str, row: Any) -> dict[str, Any]:
    """One history row (a fork model) → {type, started_at, ended_at, data, notes}. Raises Skip."""
    start = _ts(row.start)
    notes = _text(getattr(row, "notes", None))
    mode = getattr(row, "mode", None)

    if tracker == "sleep":
        d = row.details
        data = {"start_conditions": _flags(d and d.startSleepCondition),
                "end_conditions": _flags(d and d.endSleepCondition), "locations": _flags(d and d.sleepLocations)}
        return _entry("sleep", start, _after(start, row.duration), data, _text(d and d.notes))

    if tracker == "feed" and mode == "breast":
        left, right = row.leftDuration, row.rightDuration
        data = {"left_seconds": None if left is None else float(left),
                "right_seconds": None if right is None else float(right),
                "last_side": row.lastSide if row.lastSide in ("left", "right") else None}
        return _entry("nursing", start, _after(start, (left or 0) + (right or 0)), data, notes)

    if tracker == "feed" and mode == "bottle":
        if row.amount is None:
            # Frecklebubby needs an amount; 0 ml keeps the feed in the count without adding volume.
            return _entry("bottle", start, None, {"milk_type": row.bottleType, "amount_ml": 0.0},
                          _join(notes, "No amount in Huckleberry."))
        return _entry("bottle", start, None, {"milk_type": row.bottleType, "amount_ml": _ml(row.amount, row.units)},
                      notes)

    if tracker == "feed" and mode == "solids":
        foods = []
        for f in (row.foods or {}).values():
            amount = f.amount if isinstance(f.amount, str) or f.amount is None else f"{f.amount:g}"
            foods.append({"name": (f.created_name.strip() or f.id)[:100], "amount": _text(amount)})
        foods = [{k: v for k, v in f.items() if v is not None} for f in foods]
        reactions = [k for k, v in (row.reactions or {}).items() if v]
        reaction = "ALLERGIC" if "ALLERGIC" in reactions else (reactions[0] if reactions else None)
        if len(reactions) > 1:
            notes = _join(notes, f"Reactions in Huckleberry: {', '.join(reactions)}.")
        if not foods:
            raise Skip("solids with no food")
        return _entry("solids", start, None, {"foods": foods, "reaction": reaction}, notes)

    if tracker == "diaper":
        q = row.quantity
        data = {"mode": row.mode, "pee_amount": _qty(q and q.pee), "poo_amount": _qty(q and q.poo),
                "color": row.color, "consistency": row.consistency, "rash": bool(row.diaperRash)}
        if not row.isPotty:
            return _entry("nappy", start, None, data, notes)
        # Huckleberry can save a potty event without howItHappened; Frecklebubby needs a result.
        data["result"] = row.howItHappened or ("satButDry" if row.mode == "dry" else "wentPotty")
        return _entry("potty", start, None, data, notes)

    if tracker == "health" and mode == "growth":
        data = {"weight_kg": weight_kg(row.weight, row.weightUnits), "height_cm": height_cm(row.height, row.heightUnits),
                "head_cm": head_cm(row.head, row.headUnits)}
        return _entry("growth", start, None, data, notes)

    if tracker == "health" and mode == "medication":
        amount = float(row.amount) or None  # the app stores a blank amount as 0.0
        data = {"name": row.medication_name.strip()[:100], "amount": amount, "unit": row.units if amount else None}
        return _entry("medicine", start, None, data, notes)

    if tracker == "health" and mode == "temperature":
        return _entry("temperature", start, None, {"celsius": celsius(row.amount, row.units)}, notes)

    if tracker == "pump":
        left, right = row.leftAmount, row.rightAmount
        if row.entryMode == "total":
            # The app stores half of a total in each side field; the sides are not real.
            both = None if left is None and right is None else (left or 0) + (right or 0)
            data = {"total_ml": _ml(both, row.units)}
        else:
            data = {"left_ml": _ml(left, row.units), "right_ml": _ml(right, row.units)}
        return _entry("pump", start, _after(start, row.duration), data, notes)

    if tracker == "activities":
        return _entry("activity", start, _after(start, row.duration), {"kind": row.mode}, notes)

    raise Skip(f"unknown {tracker} row")


def check(entry: dict[str, Any], now: datetime) -> dict[str, Any]:
    """Frecklebubby validation with the LENIENT ranges. Returns the data to store. Raises Skip."""
    try:
        return validate(entry["type"], entry["started_at"], entry["ended_at"], entry["data"], entry["notes"], now)
    except Invalid as err:
        if str(err).startswith("data."):
            try:
                DATA_MODELS[entry["type"]].model_validate(entry["data"])
            except ValidationError as verr:
                lenient = LENIENT.get(entry["type"], set())
                if all(e["loc"][0] in lenient and e["type"] in ("less_than_equal", "greater_than_equal")
                       for e in verr.errors()):
                    return entry["data"]
        raise Skip(str(err)) from None


# --- clients ----------------------------------------------------------------------------------------


@asynccontextmanager
async def real_client(email: str, password: str, timezone: str, token: str | None = None) -> AsyncIterator[Client]:
    import aiohttp
    from huckleberry_api import HuckleberryAPI

    async with aiohttp.ClientSession() as web:
        api = HuckleberryAPI(email=email, password=password, timezone=timezone, websession=web)
        try:
            if token:
                saved = json.loads(token)
                api.refresh_token, api.user_uid = saved["refresh"], saved["uid"]
                await api.refresh_session_token()
            else:
                await api.authenticate()
        except aiohttp.ClientResponseError as err:
            if err.status in (400, 401, 403):
                raise SignInFailed from None
            raise
        api.token = json.dumps({"refresh": api.refresh_token, "uid": api.user_uid})
        yield api


def _factory() -> Factory:
    if client_factory is not None:
        return client_factory
    try:
        if os.environ.get("HUCKLEBERRY_FAKE") == "1" and get_settings().auth_mode == "dev":
            from .fake import fake_client

            return fake_client
        import huckleberry_api  # noqa: F401
    except ImportError as err:
        raise NotInstalled(NOT_INSTALLED) from err
    return real_client


def _key_file(family_id: int) -> Path:
    return get_settings().data_dir / "keys" / "huckleberry" / f"{family_id}.key"


def _fernet(family_id: int) -> Fernet:
    """The key for the stored sign-in token of a family: its own key file, made at the first use. "Turn off sync"
    deletes the file. With SYNC_KEY set, that one key is used and there are no files."""
    secret = get_settings().sync_key
    if not secret:
        path = _key_file(family_id)
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            path.touch(mode=0o600)
            path.write_text(Fernet.generate_key().decode())
        secret = path.read_text()
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(secret.encode()).digest()))


# --- jobs -------------------------------------------------------------------------------------------


def _recover(s: Session) -> None:
    """A pending or running job with no task in this process was cut off by a restart: mark it failed."""
    live = [i for i, t in _RUNNING.items() if not t.done()]
    for job in s.scalars(select(ImportJob).where(ImportJob.status.in_(("pending", "running")),
                                                ImportJob.id.not_in(live))):
        job.status, job.error, job.finished_at = "failed", "The server stopped during the import. Start it again.", utcnow()
    s.commit()


async def list_children(family_id: int, email: str, password: str, timezone: str) -> list[dict[str, Any]]:
    """Sign in and return the children of the Huckleberry account, each with the child it is linked to here."""
    factory = _factory()
    zone(timezone)
    try:
        async with factory(email, password, timezone) as hb:
            user = await hb.get_user()
            refs = user.childList if user else []
            names = [map_child(await hb.get_child(r.cid), r.nickname, zone(timezone))["name"] for r in refs]
    except SignInFailed:
        raise Invalid(SIGN_IN_FAILED) from None
    with SessionLocal() as s:
        linked = dict(s.execute(select(Child.external_id, Child.id).where(
            Child.family_id == family_id, Child.external_id.in_([f"hb:child:{r.cid}" for r in refs]))).all())
    return [{"cid": r.cid, "name": n, "child_id": linked.get(f"hb:child:{r.cid}")}
            for r, n in zip(refs, names, strict=True)]


def start_job(s: Session, ctx: Ctx, email: str, password: str, timezone: str, into_child_id: int | None = None,
              children: dict[str, int | None] | None = None, sync: dict[str, Any] | None = None) -> ImportJob:
    """Make a job and start its task. Call from a running event loop. `into_child_id`: put the data of the one
    Huckleberry child into this child of the family; None = each Huckleberry child becomes a new child.
    `children`: {Huckleberry child id: child id or None for a new child}; only these children are imported.
    `sync`: {"cids": [...], "every_hours": n, "lookback_hours": n} keeps these children in sync after the import."""
    factory = _factory()
    zone(timezone)
    targets = [c for c in [into_child_id, *(children or {}).values()] if c is not None]
    if len(set(targets)) != len(targets):
        raise Invalid("Two Huckleberry children cannot go into the same child.")
    for child_id in targets:
        family_child(s, ctx, child_id)  # 404 for a child of another family
    if sync:
        _fernet(ctx.fam.id)  # a key that cannot be made must stop the request, not the end of the import
    _recover(s)
    if ctx.fam.id in _SYNCING or s.scalar(select(ImportJob.id).where(
            ImportJob.family_id == ctx.fam.id, ImportJob.status.in_(("pending", "running")))):
        raise Conflict("An import is already running. Wait until it is done.")
    job = ImportJob(family_id=ctx.fam.id, status="pending",
                    progress={"stage": "Waiting", "children": 0, "entries": {}, "skipped": 0, "skipped_reasons": []})
    s.add(job)
    s.commit()
    _RUNNING[job.id] = asyncio.create_task(run(job.id, ctx.fam.id, ctx.user.id, email, password, timezone, factory,
                                               into_child_id, children, sync))
    return job


def get_job(s: Session, ctx: Ctx, job_id: int) -> ImportJob:
    _recover(s)
    job = s.get(ImportJob, job_id)
    if job is None or job.family_id != ctx.fam.id:
        raise NotFound("Import not found.")
    return job


def _save(job_id: int, **fields: Any) -> None:
    with SessionLocal() as s:
        job = s.get(ImportJob, job_id)
        for key, value in fields.items():
            setattr(job, key, copy.deepcopy(value))
        s.commit()


def _upsert_child(family_id: int, cid: str, fields: dict[str, Any], into: int | None = None) -> int:
    """The child for one Huckleberry child. `into`: link the Huckleberry child to this child and keep its profile."""
    ext = f"hb:child:{cid}"
    with SessionLocal() as s:
        child = s.scalar(select(Child).where(Child.external_id == ext))
        if child is not None and child.family_id != family_id:
            raise Stop("A child in this Huckleberry account is already in another family. Nothing more was imported.")
        if into is not None:
            if child is not None and child.id != into:
                raise Stop(f"This Huckleberry child is already imported as the child {child.name}. Nothing was "
                           "imported. Run the import for that child.")
            if child is None:
                child = s.get(Child, into)
                if child.external_id:
                    raise Stop(f"{child.name} already has the data of another Huckleberry child. Nothing was "
                               "imported.")
                child.external_id = ext
                s.commit()
            return child.id
        if child is None:
            child = Child(family_id=family_id, external_id=ext, birthdate=fields["birthdate"] or date.today())
            s.add(child)
        for key, value in fields.items():
            if value is not None:
                setattr(child, key, value)
        s.commit()
        return child.id


def _fill(entry: Entry, theirs: dict[str, Any]) -> None:
    entry.type, entry.data, entry.notes = theirs["type"], theirs["data"], theirs["notes"]
    entry.started_at = datetime.fromisoformat(theirs["started_at"])
    entry.ended_at = theirs["ended_at"] and datetime.fromisoformat(theirs["ended_at"])
    entry.source, entry.imported = "import", None


def _store(family_id: int, child_id: int, user_id: int, tracker: str, rows: list, now: datetime, progress: dict,
           prune_from: datetime | None = None) -> None:
    """Upsert the rows of one tracker. An entry made here, or an imported entry edited here, is never changed: a
    row that clashes with one goes on the review list. `prune_from` (sync only): delete the imported entries from
    this time on that are not in `rows` and were not edited here."""
    with SessionLocal() as s:
        seen = set()
        for hist in rows:
            # Huckleberry moves a row into a container after some days: the id changes from "row" to "container/row"
            row = hist.id.rsplit("/", 1)[-1]
            ext = f"hb:{tracker}:{row}"
            seen.add(row)
            try:
                e = map_row(tracker, hist.data)
                data = check(e, now)
            except (Skip, ValueError, OverflowError, OSError, TypeError, AttributeError) as err:
                _skip(progress, f"{LABELS[tracker]} {hist.id}: {err or type(err).__name__}")
                continue
            theirs = snapshot(e["started_at"], e["ended_at"], data, e["notes"]) | {"type": e["type"]}
            entry = s.scalars(select(Entry).where(or_(
                Entry.external_id == ext, Entry.external_id.like(f"hb:{tracker}:%/{row}")))).first()
            clash = s.scalar(select(HbClash).where(HbClash.external_id == ext))
            if entry is not None and entry.child_id != child_id:
                _skip(progress, f"{LABELS[tracker]} {hist.id}: already imported for another child")
                continue
            if entry is None and clash is None:
                mine = s.scalars(select(Entry).where(
                    Entry.child_id == child_id, Entry.type == e["type"], Entry.source != "import",
                    Entry.started_at.between(e["started_at"] - NEAR, e["started_at"] + NEAR))).first()
                if mine is not None:
                    clash = HbClash(family_id=family_id, child_id=child_id, external_id=ext, kind="double",
                                    entry_id=mine.id)
            elif entry is not None and entry.imported is not None and clash is None and (
                    theirs != entry.imported | {"type": entry.type}):
                clash = HbClash(family_id=family_id, child_id=child_id, external_id=ext, kind="edited",
                                entry_id=entry.id)
            if clash is not None and clash.id is None:
                s.add(clash)
                progress["review"] = progress.get("review", 0) + 1
            if clash is not None and clash.decision is None:
                clash.theirs = theirs
            if clash is not None or (entry is not None and entry.imported is not None):
                continue  # the entry here stays as it is
            if entry is None:
                entry = Entry(child_id=child_id, external_id=ext, created_by=user_id)
                s.add(entry)
            _fill(entry, theirs)
            progress["entries"][e["type"]] = progress["entries"].get(e["type"], 0) + 1
        if prune_from is not None:
            # ponytail: a row whose start was moved out of the window in Huckleberry is deleted here and not read
            # again. Read by change time if the library can do that.
            for entry in s.scalars(select(Entry).where(
                    Entry.child_id == child_id, Entry.source == "import", Entry.imported.is_(None),
                    Entry.external_id.like(f"hb:{tracker}:%"), Entry.started_at >= prune_from)):
                if entry.external_id.rsplit(":", 1)[-1].rsplit("/", 1)[-1] not in seen:
                    s.delete(entry)
                    progress["deleted"] = progress.get("deleted", 0) + 1
        s.commit()


def _skip(progress: dict, reason: str) -> None:
    progress["skipped"] += 1
    if len(progress["skipped_reasons"]) < MAX_REASONS:
        progress["skipped_reasons"].append(reason)


async def _read(hb: Client, cid: str, tracker: str, first: datetime, now: datetime, progress: dict) -> tuple[list, bool]:
    """The rows of one tracker from `first` to tomorrow, and False if a part could not be read."""
    rows, a, complete = [], first, True
    while a < now + timedelta(days=1):
        b = a + WINDOW
        try:
            rows += await hb.list_entries(cid, tracker, a, b)
        except ValidationError:
            complete = False
            _skip(progress, f"{LABELS[tracker]} from {a.date()} to {b.date()}: Huckleberry sent rows "
                            "this version cannot read")
        a = b
    return rows, complete


async def run(job_id: int, family_id: int, user_id: int, email: str, password: str, timezone: str,
              factory: Factory, into: int | None = None, children: dict[str, int | None] | None = None,
              sync: dict[str, Any] | None = None) -> None:
    progress = {"stage": "Signing in to Huckleberry", "children": 0, "entries": {}, "skipped": 0,
                "skipped_reasons": [], "review": 0}
    try:
        await asyncio.to_thread(_save, job_id, status="running", progress=progress)
        tz, now = zone(timezone), utcnow()
        linked: dict[str, int] = {}
        async with factory(email, password, timezone) as hb:
            user = await hb.get_user()
            refs = user.childList if user else []
            if into is not None and len(refs) != 1:
                raise Stop(f"This Huckleberry account has {len(refs)} children. The import can put only one "
                           "Huckleberry child into a child you have. Nothing was imported. Import into new children.")
            if children is not None:
                refs = [r for r in refs if r.cid in children]
            for ref in refs:
                fields = map_child(await hb.get_child(ref.cid), ref.nickname, tz)
                child_id = await asyncio.to_thread(_upsert_child, family_id, ref.cid, fields,
                                                   children[ref.cid] if children is not None else into)
                linked[ref.cid] = child_id
                progress["children"] += 1
                # A year before birth also finds pumping in pregnancy; no birthdate = 5 years back.
                first = (datetime.combine(fields["birthdate"] - timedelta(days=365), time(), UTC)
                         if fields["birthdate"] else now - timedelta(days=5 * 365))
                for tracker in TRACKERS:
                    progress["stage"] = f"Reading {LABELS[tracker]} for {fields['name']}"
                    await asyncio.to_thread(_save, job_id, progress=progress)
                    rows, _ = await _read(hb, ref.cid, tracker, first, now, progress)
                    await asyncio.to_thread(_store, family_id, child_id, user_id, tracker, rows, now, progress)
            if sync:
                await asyncio.to_thread(_save_account, family_id, user_id, hb.token, timezone, sync,
                                        {c: linked[c] for c in sync["cids"] if c in linked})
        progress["stage"] = "Done"
        await asyncio.to_thread(_save, job_id, status="done", progress=progress, finished_at=utcnow())
    except Exception as err:
        if isinstance(err, SignInFailed):
            message = SIGN_IN_FAILED
        elif isinstance(err, Stop):
            message = str(err)
        else:
            message = "The import stopped because of an error. Try again later."
            log.error("Huckleberry import %s failed: %s: %s", job_id, type(err).__name__,
                      str(err).replace(password, "***") if password else err)
        await asyncio.to_thread(_save, job_id, status="failed", progress=progress, error=message,
                                finished_at=utcnow())
    finally:
        _RUNNING.pop(job_id, None)


# --- keep in sync -----------------------------------------------------------------------------------


def _save_account(family_id: int, user_id: int, token: str, timezone: str, sync: dict[str, Any],
                  children: dict[str, int]) -> None:
    with SessionLocal() as s:
        account = s.scalar(select(HbAccount).where(HbAccount.family_id == family_id)) or HbAccount(family_id=family_id)
        account.user_id, account.token, account.timezone = user_id, _fernet(family_id).encrypt(token.encode()).decode(), timezone
        account.children, account.error, account.last_run_at = children, None, utcnow()
        account.every_hours, account.lookback_hours = sync["every_hours"], sync["lookback_hours"]
        s.add(account)
        s.commit()


def get_sync(s: Session, ctx: Ctx) -> dict[str, Any]:
    account = s.scalar(select(HbAccount).where(HbAccount.family_id == ctx.fam.id))
    review = len(list_clashes(s, ctx))
    if account is None:
        return {"enabled": False, "review": review}
    return {"enabled": True, "review": review, "every_hours": account.every_hours,
            "lookback_hours": account.lookback_hours, "last_run_at": account.last_run_at, "error": account.error,
            "children": sorted(account.children.values())}


def set_sync(s: Session, ctx: Ctx, every_hours: int | None, lookback_hours: int | None) -> dict[str, Any]:
    account = s.scalar(select(HbAccount).where(HbAccount.family_id == ctx.fam.id))
    if account is None:
        raise NotFound("Keep in sync is off.")
    account.every_hours = every_hours or account.every_hours
    account.lookback_hours = lookback_hours or account.lookback_hours
    s.commit()
    return get_sync(s, ctx)


def stop_sync(s: Session, ctx: Ctx) -> None:
    """Turn the sync off: delete the stored sign-in token and the key of the family."""
    account = s.scalar(select(HbAccount).where(HbAccount.family_id == ctx.fam.id))
    if account is not None:
        s.delete(account)
        s.commit()
    _key_file(ctx.fam.id).unlink(missing_ok=True)


async def sync_due() -> None:
    """Run the sync of each family whose time has come. One after the other."""
    now = utcnow()
    with SessionLocal() as s:
        due = [a.id for a in s.scalars(select(HbAccount).where(HbAccount.error.is_(None)))
               if a.last_run_at is None or a.last_run_at + timedelta(hours=a.every_hours) <= now]
    for account_id in due:
        await sync_account(account_id)


async def sync_account(account_id: int) -> None:
    with SessionLocal() as s:
        account = s.get(HbAccount, account_id)
        if account is None or account.family_id in _SYNCING or s.scalar(select(ImportJob.id).where(
                ImportJob.family_id == account.family_id, ImportJob.status.in_(("pending", "running")))):
            return
    family_id, now = account.family_id, utcnow()
    first = now - timedelta(hours=account.lookback_hours)
    progress: dict[str, Any] = {"entries": {}, "skipped": 0, "skipped_reasons": [], "review": 0}
    error, token = None, None
    _SYNCING.add(family_id)
    try:
        saved = _fernet(family_id).decrypt(account.token.encode()).decode()
        async with _factory()("", "", account.timezone, saved) as hb:
            token = hb.token
            for cid, child_id in account.children.items():
                read = [(t, *await _read(hb, cid, t, first - MARGIN, now, progress)) for t in TRACKERS]
                # No row at all in the window is more likely a fault than a child with no entries: delete nothing.
                some = any(rows for _, rows, _ in read)
                for tracker, rows, complete in read:
                    await asyncio.to_thread(_store, family_id, child_id, account.user_id, tracker, rows, now,
                                            progress, first if some and complete else None)
    except (SignInFailed, InvalidToken):  # InvalidToken: the key of the stored token is gone
        error = "Huckleberry sign-in failed. The sync is stopped. Sign in again on the import page to start it again."
    except Exception as err:  # the next run tries again
        log.error("Huckleberry sync of family %s failed: %s: %s", family_id, type(err).__name__, err)
    finally:
        _SYNCING.discard(family_id)
    await asyncio.to_thread(_after_sync, account_id, now, token, error, progress["review"])


def _after_sync(account_id: int, now: datetime, token: str | None, error: str | None, review: int) -> None:
    with SessionLocal() as s:
        account = s.get(HbAccount, account_id)
        if account is None:  # turned off during the run
            return
        account.last_run_at, account.error = now, error
        if token:
            account.token = _fernet(account.family_id).encrypt(token.encode()).decode()
        s.commit()
        day = now.date().isoformat()
        if error:
            notify(s, account.family_id, None, "huckleberry", "Huckleberry sync stopped", error,
                   f"hb-signin:{account.family_id}:{day}")
        elif review:
            n = s.scalar(select(func.count()).select_from(HbClash).where(
                HbClash.family_id == account.family_id, HbClash.decision.is_(None)))
            notify(s, account.family_id, None, "huckleberry", "Huckleberry entries need review",
                   f"{n} {'entry' if n == 1 else 'entries'} from Huckleberry clash with entries here. "
                   "Look at them in Settings, Import from Huckleberry.", f"hb-review:{account.family_id}:{day}")


# --- review list ------------------------------------------------------------------------------------


def list_clashes(s: Session, ctx: Ctx, left_out: bool = False) -> list[dict[str, Any]]:
    """The review list. `left_out`: the Huckleberry entries that stay out, because you kept yours or deleted
    the entry here."""
    out = []
    for clash in s.scalars(select(HbClash).where(
            HbClash.family_id == ctx.fam.id, HbClash.decision == "mine" if left_out else HbClash.decision.is_(None))
            .order_by(HbClash.id.desc() if left_out else HbClash.id)):
        mine = clash.entry_id and s.get(Entry, clash.entry_id)
        out.append({"id": clash.id, "kind": clash.kind, "child_id": clash.child_id, "theirs": clash.theirs,
                    "mine": mine and snapshot(mine.started_at, mine.ended_at, mine.data, mine.notes) | {"type": mine.type}})
    return out


def restore(s: Session, ctx: Ctx, ids: list[int]) -> None:
    """Bring back Huckleberry entries that were left out. An entry of yours stays next to it."""
    for clash in s.scalars(select(HbClash).where(HbClash.family_id == ctx.fam.id, HbClash.decision == "mine",
                                                 HbClash.id.in_(ids))).all():
        new = Entry(child_id=clash.child_id, external_id=clash.external_id, created_by=ctx.user.id)
        _fill(new, clash.theirs)
        s.add(new)
        s.delete(clash)
    s.commit()


def decide(s: Session, ctx: Ctx, decision: str, ids: list[int] | None = None) -> None:
    """Close pairs of the review list (`ids`; None = all). "mine": the entry here stays and the Huckleberry row
    stays out. "theirs": the Huckleberry values replace the entry here. "both": the two entries stay (for an
    entry that was edited here, this is the same as "mine")."""
    query = select(HbClash).where(HbClash.family_id == ctx.fam.id, HbClash.decision.is_(None))
    if ids is not None:
        query = query.where(HbClash.id.in_(ids))
    for clash in s.scalars(query).all():
        mine = s.get(Entry, clash.entry_id)
        if clash.kind == "edited":
            if decision == "theirs":
                _fill(mine, clash.theirs)
            else:
                mine.imported = {k: v for k, v in clash.theirs.items() if k != "type"}  # ask again at the next change
            s.delete(clash)
        elif decision == "mine":
            clash.decision = "mine"
        else:
            new = Entry(child_id=clash.child_id, external_id=clash.external_id, created_by=ctx.user.id)
            _fill(new, clash.theirs)
            s.add(new)
            s.delete(clash)
            if decision == "theirs":
                s.flush()  # the pair goes before the entry it points to
                s.delete(mine)
                registry.emit("entry_deleted", entry=mine)
    s.commit()
