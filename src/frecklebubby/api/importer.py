"""Huckleberry import routes."""

from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy.orm import Session

from ..auth import get_ctx, upload_limit
from ..db import get_session
from ..importer import huckleberry
from ..schemas import Email
from ..services import Ctx

router = APIRouter(tags=["import"])


class ChildMap(BaseModel):
    cid: str = Field(description="The Huckleberry child id.")
    child_id: int | None = Field(None, description="The child here that gets the data. Empty = a new child.")
    sync: bool = Field(False, description="Keep this child in sync after the import.")


class ImportIn(BaseModel):
    email: Email
    password: Annotated[str, StringConstraints(min_length=1, max_length=500)]
    timezone: str
    child_id: int | None = Field(None, description=(
        "Put the data into this child of your family. Only for a Huckleberry account with one child. The child "
        "keeps its name and birth date. Empty = each Huckleberry child becomes a new child."))


    children: list[ChildMap] | None = Field(None, description=(
        "Select the Huckleberry children and where each one goes. Read the list with POST "
        "/import/huckleberry/children. Empty = all children."))
    every_hours: int = Field(1, ge=1, le=24, description="Keep in sync: time between two syncs.")
    lookback_hours: int = Field(72, ge=24, le=168, description=(
        "Keep in sync: each sync reads this many hours again. An imported entry in this time that is gone from "
        "Huckleberry is deleted here, if you did not edit it here."))


class SignIn(BaseModel):
    email: Email
    password: Annotated[str, StringConstraints(min_length=1, max_length=500)]
    timezone: str


class HbChild(BaseModel):
    cid: str
    name: str
    child_id: int | None = Field(description="The child here that already has the data of this Huckleberry child.")


class SyncIn(BaseModel):
    every_hours: int | None = Field(None, ge=1, le=24)
    lookback_hours: int | None = Field(None, ge=24, le=168)


class SyncOut(BaseModel):
    enabled: bool
    review: int = Field(description="Number of pairs on the review list.")
    every_hours: int | None = None
    lookback_hours: int | None = None
    last_run_at: datetime | None = None
    error: str | None = Field(None, description="Set = the sync is stopped. Sign in again to start it again.")
    children: list[int] = []


class ClashOut(BaseModel):
    id: int
    kind: Literal["double", "edited", "deleted"] = Field(description=(
        "double: the same event is in the two apps. edited: Huckleberry changed a row after you edited its entry "
        "here. deleted (only in the left-out list): an imported entry that you deleted here."))
    child_id: int
    mine: dict[str, Any] | None
    theirs: dict[str, Any]


class DecideIn(BaseModel):
    decision: Literal["mine", "theirs", "both", "restore"]
    ids: list[int] | None = Field(None, description="Empty = all pairs on the list. Necessary for restore.")


class ImportStarted(BaseModel):
    job_id: int


class JobOut(BaseModel):
    id: int
    status: Literal["pending", "running", "done", "failed"]
    progress: dict[str, Any]
    error: str | None


@router.post("/import/huckleberry", response_model=ImportStarted, status_code=202, description=(
    "Copy children and entries from Huckleberry. The import runs in the background; read its progress with "
    "GET /import/jobs/{id}. You can do the import again: it adds new entries and updates changed entries. "
    "It does not delete entries. An entry that you made or edited in Frecklebubby is not changed: a Huckleberry row "
    "that clashes with it goes on the review list. The password is used for this import only. It is not stored. "
    "With keep in sync, a sign-in token is stored, encrypted."),
    dependencies=[Depends(upload_limit)])
async def start_import(body: ImportIn, ctx: Ctx = Depends(get_ctx), s: Session = Depends(get_session)):
    # async route: the job task needs the running event loop.
    kids = body.children
    sync = {"cids": [k.cid for k in kids if k.sync], "every_hours": body.every_hours,
            "lookback_hours": body.lookback_hours} if kids and any(k.sync for k in kids) else None
    return {"job_id": huckleberry.start_job(s, ctx, body.email, body.password, body.timezone, body.child_id,
                                             {k.cid: k.child_id for k in kids} if kids is not None else None,
                                             sync).id}


@router.post("/import/huckleberry/children", response_model=list[HbChild], description=(
    "Sign in to Huckleberry and list the children of the account. Nothing is imported and nothing is stored."),
    dependencies=[Depends(upload_limit)])
async def hb_children(body: SignIn, ctx: Ctx = Depends(get_ctx)):
    return await huckleberry.list_children(ctx.fam.id, body.email, body.password, body.timezone)


@router.get("/import/huckleberry/sync", response_model=SyncOut, description="State of keep in sync.")
def get_sync(ctx: Ctx = Depends(get_ctx), s: Session = Depends(get_session)):
    return huckleberry.get_sync(s, ctx)


@router.patch("/import/huckleberry/sync", response_model=SyncOut, description=(
    "Change how often the sync runs and how far it looks back."))
def set_sync(body: SyncIn, ctx: Ctx = Depends(get_ctx), s: Session = Depends(get_session)):
    return huckleberry.set_sync(s, ctx, body.every_hours, body.lookback_hours)


@router.delete("/import/huckleberry/sync", status_code=204, description=(
    "Turn keep in sync off. The stored sign-in token is deleted. The entries stay."))
def stop_sync(ctx: Ctx = Depends(get_ctx), s: Session = Depends(get_session)):
    huckleberry.stop_sync(s, ctx)


@router.get("/import/huckleberry/review", response_model=list[ClashOut], description=(
    "Huckleberry rows that were not imported because they clash with an entry here. `left_out=true`: the rows that "
    "stay out, because you kept your entry or deleted the imported entry here."))
def review(left_out: bool = False, ctx: Ctx = Depends(get_ctx), s: Session = Depends(get_session)):
    return huckleberry.list_clashes(s, ctx, left_out)


@router.post("/import/huckleberry/review", status_code=204, description=(
    "Decide pairs of the review list. mine: the entry here stays. theirs: the Huckleberry values replace it. "
    "both: the two entries stay. restore: bring back entries of the left-out list (`ids`)."))
def decide(body: DecideIn, ctx: Ctx = Depends(get_ctx), s: Session = Depends(get_session)):
    if body.decision == "restore":
        huckleberry.restore(s, ctx, body.ids or [])
    else:
        huckleberry.decide(s, ctx, body.decision, body.ids)


@router.get("/import/jobs/{job_id}", response_model=JobOut, description=(
    "Progress of an import. `progress.skipped_reasons` lists the first 20 skipped rows and why."))
def get_job(job_id: int, ctx: Ctx = Depends(get_ctx), s: Session = Depends(get_session)):
    return huckleberry.get_job(s, ctx, job_id)
