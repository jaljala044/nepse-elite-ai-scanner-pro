"""Account-scoped, revision-checked chart display preferences."""
import json
import hashlib
import math
import re
from contextlib import closing
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request
from .private_accounts import principal, _connect

router = APIRouter(prefix="/v1/account/chart-preferences", tags=["private-chart"])
PERIODS = set("ema9 ema21 ema200 ema55 ema20 ema50 sma50 bands rsi rsi-smoothing atr rvol macd-fast macd-slow macd-signal".split())
COLORS = set("ema9 ema21 ema200 ema55 ema20 ema50 sma50 bands".split())
VISIBILITY = {"chart-" + x for x in "price-markers ema9 ema21 ema200 ema55 ema20 ema50 sma50 bands rsi macd atr rvol obv mfi adx supertrend psar swings levels profile".split()}
SCALARS = {"version", "periods", "colors", "visibility", "bandMultiplier", "rsiSmoothing", "psarStep", "psarMax", "lineWidth", "lineStyle", "lineOpacity", "panelHeight"}
MAX_BODY = 65536


def number(value, low, high):
    return type(value) in (int, float) and low <= value <= high and math.isfinite(value)


def valid_settings(s):
    if type(s) is not dict or set(s) != SCALARS or type(s["version"]) is not int or s["version"] != 1:
        return False
    p, c, v = s["periods"], s["colors"], s["visibility"]
    if any(type(x) is not dict for x in (p, c, v)):
        return False
    return (
        set(p) == PERIODS and all(type(x) is int and 1 <= x <= 1000 for x in p.values())
        and p["macd-fast"] < p["macd-slow"]
        and set(c) == COLORS and all(isinstance(x, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", x) for x in c.values())
        and set(v) == VISIBILITY and all(type(x) is bool for x in v.values())
        and number(s["bandMultiplier"], .1, 10)
        and s["rsiSmoothing"] in ("SMMA", "SMA", "EMA", "WMA", "VWMA")
        and number(s["psarStep"], .001, 1)
        and number(s["psarMax"], s["psarStep"], 1)
        and number(s["lineWidth"], .5, 5)
        and s["lineStyle"] in ("solid", "dashed", "dotted")
        and number(s["lineOpacity"], .1, 1)
        and type(s["panelHeight"]) is int and 100 <= s["panelHeight"] <= 250
    )


def valid_layouts(entries):
    if type(entries) is not list or len(entries) > 20:
        return False
    ids, names = set(), set()
    for e in entries:
        if type(e) is not dict or set(e) != {"id", "name", "layout"}:
            return False
        i, n, x = e["id"], e["name"], e["layout"]
        if not isinstance(i, str) or not i.strip() or len(i) > 128 or not isinstance(n, str) or not n.strip() or len(n) > 40:
            return False
        if i in ids or n in names:
            return False
        ids.add(i)
        names.add(n)
        if type(x) is not dict or set(x) != {"version","frame","count","periods","colors","checks","smoothing","multiplier","step","max","width","opacity","height","style"}:
            return False
        if x["frame"] not in ("daily","weekly","monthly") or type(x["count"]) is not int or not 20 <= x["count"] <= 200 or type(x["checks"]) is not dict:
            return False
        if not valid_settings({"version":x["version"],"periods":x["periods"],"colors":x["colors"],
            "visibility":{"chart-"+k:v for k,v in x["checks"].items()},"bandMultiplier":x["multiplier"],
            "rsiSmoothing":x["smoothing"],"psarStep":x["step"],"psarMax":x["max"],"lineWidth":x["width"],
            "lineOpacity":x["opacity"],"panelHeight":x["height"],"lineStyle":x["style"]}):
            return False
    return True


def scope(owner):
    return hashlib.sha256(("chart-preferences:" + owner).encode()).hexdigest()


def connection():
    c = _connect()
    try:
        c.execute("CREATE TABLE IF NOT EXISTS chart_preferences (owner TEXT PRIMARY KEY, revision TEXT NOT NULL, settings TEXT NOT NULL)")
        c.commit()
        return c
    except BaseException:
        c.close()
        raise


def current(c, owner):
    row = c.execute("SELECT revision, settings FROM chart_preferences WHERE owner=?", (owner,)).fetchone()
    data = json.loads(row[1]) if row else None
    return {"account_scope": scope(owner), "revision": row[0] if row else None,
            "settings": data["settings"] if data else None, "layouts": data["layouts"] if data else []}


def replace(owner, expected, settings, layouts):
    with closing(connection()) as c, c:
        c.execute("BEGIN IMMEDIATE")
        prior = current(c, owner)
        if prior["revision"] != expected:
            raise HTTPException(409, "Chart preferences changed; retrieve latest before retrying")
        if settings is None:
            c.execute("DELETE FROM chart_preferences WHERE owner=?", (owner,))
            return {"account_scope": scope(owner), "revision": None, "settings": None, "layouts": []}
        revision = uuid4().hex
        c.execute("INSERT INTO chart_preferences VALUES (?, ?, ?) ON CONFLICT(owner) DO UPDATE SET revision=excluded.revision, settings=excluded.settings",
                  (owner, revision, json.dumps({"settings": settings, "layouts": layouts}, allow_nan=False, separators=(",", ":"))))
        return {"account_scope": scope(owner), "revision": revision, "settings": settings, "layouts": layouts}


def unique_keys(pairs):
    result = {}
    for k, v in pairs:
        if k in result:
            raise ValueError("duplicate JSON key")
        result[k] = v
    return result


async def read_payload(request, *, delete=False):
    if request.headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
        raise HTTPException(415, "JSON required")
    # Reject cross-origin browser writes even when the proxy uses browser credentials.
    if request.headers.get("sec-fetch-site") not in (None, "same-origin", "none"):
        raise HTTPException(403, "Cross-origin write denied")
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > MAX_BODY:
            raise HTTPException(413, "Chart settings too large")
        raw.extend(chunk)
    try:
        obj = json.loads(raw, object_pairs_hook=unique_keys)
        if type(obj) is not dict or set(obj) != ({"revision", "account_scope"} if delete else {"revision", "account_scope", "settings", "layouts"}):
            raise ValueError()
        rev = obj["revision"]
        if rev is not None and (type(rev) is not str or not re.fullmatch(r"[0-9a-f]{32}", rev)):
            raise ValueError()
        if not delete and (not valid_settings(obj["settings"]) or not valid_layouts(obj["layouts"])):
            raise ValueError()
    except (ValueError, TypeError, RecursionError, OverflowError):
        raise HTTPException(422, "Invalid chart preference payload")
    return obj


@router.get("")
def get_preferences(owner: str = Depends(principal)):
    with closing(connection()) as c:
        return current(c, owner)


@router.put("")
async def put_preferences(request: Request, owner: str = Depends(principal)):
    from starlette.concurrency import run_in_threadpool
    obj = await read_payload(request)
    if obj["account_scope"] != scope(owner):
        raise HTTPException(409, "Account changed")
    return await run_in_threadpool(replace, owner, obj["revision"], obj["settings"], obj["layouts"])


@router.delete("")
async def delete_preferences(request: Request, owner: str = Depends(principal)):
    from starlette.concurrency import run_in_threadpool
    obj = await read_payload(request, delete=True)
    if obj["account_scope"] != scope(owner):
        raise HTTPException(409, "Account changed")
    return await run_in_threadpool(replace, owner, obj["revision"], None, [])
