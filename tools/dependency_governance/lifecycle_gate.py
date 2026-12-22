"""Offline exact-version advisory and expiring exception gate.
Input is reviewed evidence, never a claim of comprehensive vulnerability coverage.
"""
import datetime as dt

def evaluate(components, advisories, exceptions, today):
    findings=[]
    for item in advisories:
        for c in components:
            if (c["ecosystem"],c["name"],c["version"])!=(item["ecosystem"],item["name"],item["version"]):
                continue
            key=(item["id"],c["ecosystem"],c["name"],c["version"])
            accepted=False
            for e in exceptions:
                if tuple(e.get(k) for k in ("id","ecosystem","name","version"))!=key:
                    continue
                if e.get("approval_evidence") and e.get("owner") and dt.date.fromisoformat(e["expires"])>=today:
                    accepted=True
            if not accepted:
                findings.append(key)
    return sorted(set(findings))
