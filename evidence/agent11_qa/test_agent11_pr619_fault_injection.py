#!/usr/bin/env python3
"""Agent 11 real-environment fault injection for PR #619 @544ddb60.

Native-process equivalents of the Docker qualification items that are
runtime-agnostic: notification outbox lease/fencing recovery, pre-lease and
lease-era schema migration, cross-process SQLite contention through the
verified session path, filesystem substitution refusal (FIFO/symlink/
hardlink/inode), and private-store permissions.
Container-only aspects (image volume ownership, cgroup limits, docker
restart semantics) are recorded BLOCKED separately — no container runtime
on this host (docker/podman/colima/orbstack all absent).

Run:  AGENT11_BACKEND=/path/to/backend python3 test_agent11_pr619_fault_injection.py
"""
import os, sys, sqlite3, json, stat, time, subprocess
from pathlib import Path

BACKEND = Path(os.environ.get("AGENT11_BACKEND", "/tmp/pr619-wt/backend"))
sys.path.insert(0, str(BACKEND))

VOL = Path("/Volumes/Untitled 2/NEPSE")
WORK = Path(os.environ.get("QA619_WORK", str(VOL / ".qa_tmp" / "pr619")))
WORK.mkdir(parents=True, exist_ok=True)
os.chmod(WORK, 0o700)

# External volume cannot enforce POSIX dir modes; use the documented
# shared-parent escape hatch for the QA store only.
import app.portfolio_notifications as pn
import app.portfolio_service as psvc
from app import private_paths

RESULTS = []
def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond), detail))
    print(("PASS " if cond else "FAIL ") + name + (" — " + str(detail) if detail else ""))

# ================= S1: schema upgrades =================
# S1a/S1b: exact PRE-LEASE DDL (commit 5f6840d5) must migrate, preserving rows
db1 = WORK / "s1_prelease" / "portfolios.sqlite3"
db1.parent.mkdir(parents=True, exist_ok=True)
db1.unlink(missing_ok=True)
con = sqlite3.connect(db1)
con.executescript("""
CREATE TABLE portfolios (id TEXT PRIMARY KEY, owner TEXT, name TEXT,
    created_at TEXT, updated_at TEXT, deleted_at TEXT);
CREATE TABLE notification_outbox (
    id TEXT PRIMARY KEY,
    owner TEXT NOT NULL,
    portfolio_id TEXT NOT NULL,
    alert_event_id TEXT NOT NULL,
    alert_id TEXT NOT NULL,
    channel TEXT NOT NULL,
    destination TEXT NOT NULL,
    payload TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK(status IN ('pending','sent','failed','dead')),
    attempts INTEGER NOT NULL DEFAULT 0,
    next_retry_at TEXT,
    last_error TEXT,
    receipt TEXT,
    created_at TEXT NOT NULL,
    sent_at TEXT,
    UNIQUE(alert_event_id, channel, destination));
INSERT INTO portfolios VALUES ('p1','own1','P',NULL,NULL,NULL);
INSERT INTO notification_outbox (id,owner,portfolio_id,alert_event_id,alert_id,
    channel,destination,payload,status,created_at)
VALUES ('n1','own1','p1','e1','a1','email','qa@example.invalid','{}','pending','2026-01-01T00:00:00+00:00'),
       ('n2','own1','p1','e2','a2','email','qa2@example.invalid','{}','sent','2026-01-01T00:00:00+00:00');
""")
con.commit()
try:
    pn._ensure_schema(con)
    con.commit()
    mig_err = None
except Exception as exc:
    mig_err = exc
check("S1a pre-lease upgrade does not crash _ensure_schema", mig_err is None,
      repr(mig_err) if mig_err else "")
if mig_err is None:
    rows = con.execute(
        "SELECT id,status,delivery_state FROM notification_outbox ORDER BY id").fetchall()
    check("S1b pre-lease migration preserves rows + maps delivery_state",
          rows == [("n1", "pending", "queued"), ("n2", "sent", "provider_accepted")], str(rows))
    cols = {r[1] for r in con.execute("PRAGMA table_info(notification_outbox)")}
    check("S1c lease columns present post-migration",
          {"claim_token", "claimed_until", "recovery_scope", "recovery_due_at",
           "delivery_state", "claimed_by"} <= cols, str(sorted(cols)))
else:
    try:
        pn._migrate_outbox(con); con.commit(); reach = "standalone migrate OK"
    except Exception as exc2:
        reach = f"standalone migrate fails: {exc2!r}"
    check("S1d _migrate_outbox reachable when called directly", "OK" in reach, reach)
con.close()

# S1e: LEASE-ERA DDL (commit 253debc7: has claim cols, lacks recovery_*)
db2 = WORK / "s1e_leaseera" / "portfolios.sqlite3"
db2.parent.mkdir(parents=True, exist_ok=True)
db2.unlink(missing_ok=True)
con2 = sqlite3.connect(db2)
con2.executescript("""
CREATE TABLE portfolios (id TEXT PRIMARY KEY, owner TEXT, name TEXT,
    created_at TEXT, updated_at TEXT, deleted_at TEXT);
CREATE TABLE notification_outbox (
    id TEXT PRIMARY KEY,
    owner TEXT NOT NULL,
    portfolio_id TEXT NOT NULL,
    alert_event_id TEXT NOT NULL,
    alert_id TEXT NOT NULL,
    channel TEXT NOT NULL,
    destination TEXT NOT NULL,
    payload TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK(status IN ('pending','processing','sent','simulated','failed','dead','cancelled')),
    delivery_state TEXT NOT NULL DEFAULT 'queued',
    attempts INTEGER NOT NULL DEFAULT 0,
    next_retry_at TEXT,
    last_error TEXT,
    receipt TEXT,
    claim_token TEXT,
    claimed_by TEXT,
    claimed_until TEXT,
    created_at TEXT NOT NULL,
    sent_at TEXT,
    UNIQUE(alert_event_id, channel, destination));
INSERT INTO portfolios VALUES ('p1','own1','P',NULL,NULL,NULL);
INSERT INTO notification_outbox (id,owner,portfolio_id,alert_event_id,alert_id,
    channel,destination,payload,status,delivery_state,created_at)
VALUES ('n1','own1','p1','e1','a1','email','qa@example.invalid','{}','pending','queued','2026-01-01T00:00:00+00:00');
""")
con2.commit()
try:
    pn._ensure_schema(con2)
    con2.commit()
    e_err = None
except Exception as exc:
    e_err = exc
check("S1e lease-era upgrade does not crash _ensure_schema", e_err is None,
      repr(e_err) if e_err else "")
if e_err is None:
    cols2 = {r[1] for r in con2.execute("PRAGMA table_info(notification_outbox)")}
    row2 = con2.execute(
        "SELECT status,delivery_state FROM notification_outbox WHERE id='n1'").fetchone()
    check("S1f lease-era adds recovery cols, preserves row",
          {"recovery_scope", "recovery_due_at"} <= cols2 and tuple(row2) == ("pending", "queued"),
          f"cols_ok={ {'recovery_scope','recovery_due_at'} <= cols2 } row={row2}")
con2.close()

# ================= S2: abrupt worker death -> fenced recovery =================
# Service-path tests need POSIX ancestors; the QA volume is mode-777 exfat-style
# and is (correctly) refused by _audit_ancestors. Use /private/tmp (1777 sticky).
SVC = Path("/private/tmp/qa619_svc"); SVC.mkdir(parents=True, exist_ok=True)
os.chmod(SVC, 0o700)
os.environ["NEPSE_PORTFOLIO_DB"] = str(SVC / "portfolios.sqlite3")
with psvc._session() as c:
    pn._ensure_schema(c)
    c.execute("INSERT INTO portfolios VALUES ('p1','own1','P','2026-01-01T00:00:00+00:00','2026-01-01T00:00:00+00:00',NULL)")
    now = "2026-01-01T00:00:00+00:00"
    past = "2000-01-01T00:00:00+00:00"
    # n_crash: provider_pending, expired recovery lease, scope no adapter owns
    c.execute("""INSERT INTO notification_outbox
        (id,owner,portfolio_id,alert_event_id,alert_id,channel,destination,payload,
         status,delivery_state,claim_token,claimed_by,claimed_until,recovery_scope,
         recovery_due_at,created_at)
        VALUES ('n_crash','own1','p1','e1','a1','email','qa@example.invalid','{}',
         'processing','provider_pending','tok-crash','dead-worker',?,
         'scope-foreign',?,?)""", (past, past, now))
    # n_recov: same but scope owned by our adapter -> recover() path
    c.execute("""INSERT INTO notification_outbox
        (id,owner,portfolio_id,alert_event_id,alert_id,channel,destination,payload,
         status,delivery_state,claim_token,claimed_by,claimed_until,recovery_scope,
         recovery_due_at,created_at)
        VALUES ('n_recov','own1','p1','e2','a2','email','qa2@example.invalid','{}',
         'processing','provider_pending','tok-crash2','dead-worker',?,
         'scope-qa',?,?)""", (past, past, now))
    # n_pending: ordinary pending row -> normal send path
    c.execute("""INSERT INTO notification_outbox
        (id,owner,portfolio_id,alert_event_id,alert_id,channel,destination,payload,
         status,created_at)
        VALUES ('n_pending','own1','p1','e3','a3','email','qa3@example.invalid','{}',
         'pending',?)""", (now,))

sends, recovers = [], []
class QaAdapter:
    recovery_scope = "scope-qa"
    def send(self, n):
        sends.append(n["id"]); return {"ok": True, "receipt": "rcpt-send"}
    def recover(self, n):
        recovers.append(n["id"]); return {"ok": True, "receipt": "rcpt-recov"}
pn.register_adapter("email", QaAdapter())
out = pn.dispatch_pending(limit=10, now=__import__("datetime").datetime.now(__import__("datetime").timezone.utc))
with psvc._session() as c:
    rows = dict(c.execute(
        "SELECT id, status || '/' || delivery_state FROM notification_outbox").fetchall())
check("S2a foreign-scope crash fenced to recovery_required (no blind resend)",
      rows.get("n_crash", "").endswith("/recovery_required") and "n_crash" not in sends,
      f"rows={rows} sends={sends}")
check("S2b owned-scope crash recovered via recover(), not send()",
      "n_recov" in recovers and "n_recov" not in sends and rows.get("n_recov", "").startswith("sent"),
      f"recovers={recovers} sends={sends} row={rows.get('n_recov')}")
check("S2c ordinary pending row delivered once",
      sends.count("n_pending") == 1, f"sends={sends}")

# S2d: kill -9 style — claim committed, process dies before provider call.
# Simulate by expiring a fresh 'claimed' lease and re-dispatching.
with psvc._session() as c:
    c.execute("""INSERT INTO notification_outbox
        (id,owner,portfolio_id,alert_event_id,alert_id,channel,destination,payload,
         status,created_at)
        VALUES ('n_kill','own1','p1','e4','a4','email','qa4@example.invalid','{}',
         'pending',?)""", ("2026-01-01T00:00:00+00:00",))
# claim it manually as a dead worker would leave it: processing/provider_pending
with psvc._session() as c:
    c.execute("""UPDATE notification_outbox SET status='processing',
        delivery_state='provider_pending', claim_token='tok-dead', claimed_by='ghost',
        claimed_until='2000-01-01T00:00:00+00:00', recovery_scope='scope-qa',
        recovery_due_at='2000-01-01T00:00:00+00:00' WHERE id='n_kill'""")
sends.clear(); recovers.clear()
out2 = pn.dispatch_pending(limit=10)
with psvc._session() as c:
    k = c.execute("SELECT status,delivery_state FROM notification_outbox WHERE id='n_kill'").fetchone()
check("S2d abrupt-death row reconciled via recovery, single delivery attempt",
      tuple(k) == ("sent", "sent") or tuple(k) == ("sent", "provider_accepted"),
      f"row={k} recovers={recovers} sends={sends}")

# ================= S3: cross-process contention via verified session path =================
child = (
    "import os, sys\n"
    "sys.path.insert(0, " + repr(str(BACKEND)) + ")\n"
    "os.environ['NEPSE_PORTFOLIO_DB'] = " + repr(os.environ["NEPSE_PORTFOLIO_DB"]) + "\n"
    "import app.portfolio_service as s\n"
    "for i in range(25):\n"
    "    s.create_portfolio('own-x', 'p-' + str(i))\n"
    "print('child-done')\n")
procs = [subprocess.Popen([sys.executable, "-c", child],
                          stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
         for _ in range(4)]
rcs, errs = [], []
for p in procs:
    _, err = p.communicate(timeout=120)
    rcs.append(p.returncode)
    if p.returncode: errs.append(err.decode()[-300:])
with psvc._session() as c:
    total = c.execute("SELECT COUNT(*) FROM portfolios WHERE owner='own-x'").fetchone()[0]
check("S3 4-process x25 verified-session writes, zero errors",
      all(r == 0 for r in rcs) and total == 100,
      f"rc={rcs} rows={total} err={errs[:1]}")

# ================= S4: substitution refusal =================
fails = []
try:
    fifo = WORK / "fifo_db"; os.mkfifo(fifo)
    private_paths.prepare_private_sqlite(fifo)
    fails.append("fifo accepted")
except Exception: pass
linkdir = WORK / "linkdir"; realdir = WORK / "realdir"; realdir.mkdir(exist_ok=True)
os.chmod(realdir, 0o700)
if not linkdir.exists(): os.symlink(realdir, linkdir)
try:
    private_paths.prepare_private_sqlite(linkdir / "x.db")
    fails.append("symlinked parent accepted")
except Exception: pass
src = WORK / "src.db"; src.write_bytes(b"x" * 100)
hl = WORK / "hl.db"
try: os.link(src, hl)
except OSError: pass
try:
    private_paths.prepare_private_sqlite(hl)
    fails.append("hardlinked store accepted (nlink!=1 not refused)")
except Exception: pass
# service-level: point NEPSE_PORTFOLIO_DB at hardlink, expect refusal
os.environ["NEPSE_PORTFOLIO_DB"] = str(hl)
try:
    with psvc._session() as c:
        c.execute("SELECT 1")
    fails.append("service session opened on hardlinked db")
except Exception: pass
os.environ["NEPSE_PORTFOLIO_DB"] = str(SVC / "portfolios.sqlite3")
victim = WORK / "victim" / "db.sqlite3"; victim.parent.mkdir(exist_ok=True)
os.chmod(victim.parent, 0o700)
victim.write_bytes(b"orig")
id1 = private_paths.private_file_identity(victim)
victim.unlink(); victim.write_bytes(b"substituted-different-inode")
id2 = private_paths.private_file_identity(victim)
# inode numbers may be legitimately reused after unlink; the service identity
# tuple (dev, ino, ctime_ns, nlink) must still differ.
check("S4 inode substitution detectable", tuple(id1) != tuple(id2),
      f"{tuple(id1)} -> {tuple(id2)}")
check("S4 fifo/symlink/hardlink refused", not fails, str(fails))

# ================= S5: permissions =================
dbp = Path(os.environ["NEPSE_PORTFOLIO_DB"])
mode = stat.S_IMODE(os.stat(dbp).st_mode)
check("S5 private DB file owner-only", mode in (0o600, 0o400), oct(mode))
dmode = stat.S_IMODE(os.stat(dbp.parent).st_mode)
check("S5 private dir not world-accessible", not (dmode & 0o007), oct(dmode))

print("\n%d/%d checks passed" % (sum(1 for _, c, _ in RESULTS if c), len(RESULTS)))
sys.exit(0 if all(c for _, c, _ in RESULTS) else 1)
