"""Authenticated CH07 chart preference API with explicit owner deletion."""
from fastapi import APIRouter, Depends, HTTPException, Request, Response
import json
from datetime import datetime, timezone
from pydantic import BaseModel, ConfigDict, Field
import sqlite3

from . import chart_preferences as cp
from .private_accounts import _connect, owner_fingerprint, principal

router = APIRouter()
NO_STORE = {"Cache-Control": "private, no-store, max-age=0", "Pragma": "no-cache"}


def _owner(request: Request):
    try:
        return principal(request)
    except HTTPException as exc:
        raise HTTPException(exc.status_code, exc.detail, headers=NO_STORE) from exc


def _database():
    connection = None
    try:
        connection = _connect()
        cp.initialize(connection)
        return connection
    except (OSError, sqlite3.Error, ValueError) as exc:
        if connection is not None:
            connection.close()
        raise HTTPException(503, "Chart preferences unavailable", headers=NO_STORE) from exc


class PreferenceReplacement(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    expected_revision: int = Field(ge=0, le=cp.MAX_REVISION - 1)
    snapshot: dict


@router.get("/v1/chart-preferences")
def get_chart_preferences(owner: str = Depends(_owner)):
    connection = _database()
    try:
        return Response(
            content=json.dumps({**cp.read(connection, owner), "owner_key": owner_fingerprint(owner)}, separators=(",", ":")),
            media_type="application/json", headers=NO_STORE,
        )
    except (OSError, sqlite3.Error, ValueError, TypeError) as exc:
        raise HTTPException(503, "Chart preferences unavailable", headers=NO_STORE) from exc
    finally:
        connection.close()


@router.put("/v1/chart-preferences")
def put_chart_preferences(payload: PreferenceReplacement, owner: str = Depends(_owner)):
    connection = _database()
    try:
        try:
            result = cp.replace(connection, owner, payload.expected_revision, payload.snapshot)
        except cp.RevisionConflict as exc:
            raise HTTPException(409, {"code": "revision_conflict", "current": exc.current},
                                headers=NO_STORE) from exc
        except ValueError as exc:
            raise HTTPException(422, "Invalid chart preference snapshot", headers=NO_STORE) from exc
        return Response(
            content=json.dumps(result, separators=(",", ":")),
            media_type="application/json", headers=NO_STORE,
        )
    except HTTPException:
        raise
    except (OSError, sqlite3.Error) as exc:
        raise HTTPException(503, "Chart preferences unavailable", headers=NO_STORE) from exc
    finally:
        connection.close()


@router.delete("/v1/chart-preferences", status_code=204)
def delete_chart_preferences(owner: str = Depends(_owner)):
    connection = _database()
    try:
        if connection.in_transaction:
            raise ValueError("Chart preference deletion requires idle connection")
        connection.execute("BEGIN IMMEDIATE")
        current = cp.read(connection, owner)
        if current["revision"] >= cp.MAX_REVISION:
            raise ValueError("Chart preference revision exhausted")
        tombstone = {"schema_version": 1, "settings": cp.factory_settings(), "layouts": []}
        encoded = json.dumps(tombstone, sort_keys=True, separators=(",", ":"))
        next_revision = current["revision"] + 1
        updated_at = datetime.now(timezone.utc).isoformat()
        connection.execute("""
            INSERT INTO chart_preferences(owner, revision, snapshot, updated_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(owner) DO UPDATE SET revision=excluded.revision,
                snapshot=excluded.snapshot, updated_at=excluded.updated_at
        """, (owner, next_revision, encoded, updated_at))
        connection.commit()
        return Response(status_code=204, headers=NO_STORE)
    except (OSError, sqlite3.Error, ValueError) as exc:
        if connection.in_transaction:
            connection.rollback()
        raise HTTPException(503, "Chart preferences unavailable", headers=NO_STORE) from exc
    finally:
        connection.close()
