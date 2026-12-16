"""Fail closed on explicit cost proposals; never access credentials or services."""
import argparse
import json
from pathlib import Path
from decimal import Decimal, InvalidOperation

FLAGS=("additional_expenditure_authorized","paid_services_enabled","allow_unknown_cost_services","automatic_package_upgrades","scheduled_monitoring_jobs_authorized","credential_access_authorized","market_data_collection_authorized_by_this_policy","production_ai_enabled","production_buy_enabled")

def check(policy, proposals):
    errors=[key for key in FLAGS if policy.get(key) is not False]
    if type(policy.get("admitted_records")) is not int or policy["admitted_records"] != 0:
        errors.append("admitted_records")
    for item in proposals:
        name=item.get("name","unnamed")
        if item.get("enabled") is False:
            continue
        if item.get("enabled") is not True:
            errors.append(name+": invalid enabled flag")
            continue
        try:
            cost=Decimal(str(item.get("additional_cost")))
            zero=cost.is_finite() and cost==0
        except (InvalidOperation, ValueError):
            zero=False
        if not zero or item.get("cost_status")!="VERIFIED_ZERO" or not item.get("evidence") or item.get("metered") is not False:
            errors.append(name+": unauthorized or unverified cost")
    return errors

def main():
    p=argparse.ArgumentParser()
    p.add_argument("policy",type=Path)
    p.add_argument("proposals",type=Path)
    a=p.parse_args()
    errors=check(json.loads(a.policy.read_text()),json.loads(a.proposals.read_text()))
    print(json.dumps({"errors":errors,"pass":not errors},sort_keys=True))
    raise SystemExit(bool(errors))

if __name__=="__main__":
    main()
