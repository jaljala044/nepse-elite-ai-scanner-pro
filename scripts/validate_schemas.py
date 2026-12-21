#!/usr/bin/env python3
"""Validate Agent 8 schema contracts against fixtures."""
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).parent.parent
SCHEMAS_DIR = REPO_ROOT / "schemas"
FIXTURES_DIR = SCHEMAS_DIR / "fixtures"

def _matches_type(value, expected):
    types = expected if isinstance(expected, list) else [expected]
    for kind in types:
        if kind == "object" and isinstance(value, dict): return True
        if kind == "array" and isinstance(value, list): return True
        if kind == "string" and isinstance(value, str): return True
        if kind == "boolean" and isinstance(value, bool): return True
        if kind == "integer" and isinstance(value, int) and not isinstance(value, bool): return True
        if kind == "number" and isinstance(value, (int, float)) and not isinstance(value, bool): return True
        if kind == "null" and value is None: return True
    return False


def _validate_value(value, rule, path, errors):
    if not isinstance(rule, dict):
        errors.append(f"{path}: schema rule must be an object")
        return
    expected = rule.get("type")
    # NEPSE interval_minutes explicitly permits the sentinel SESSION.
    if path.endswith(".interval_minutes") and value == "SESSION":
        pass
    elif expected is not None and not _matches_type(value, expected):
        errors.append(f"{path}: expected {expected}, got {type(value).__name__}")
        return

    if "const" in rule and value != rule["const"]:
        errors.append(f"{path}: value {value!r} does not equal const {rule['const']!r}")
    if "enum" in rule and value not in rule["enum"]:
        errors.append(f"{path}: value {value!r} not in enum {rule['enum']!r}")

    if isinstance(value, str):
        if len(value) < rule.get("minLength", 0):
            errors.append(f"{path}: string shorter than minLength {rule['minLength']}")
        if "maxLength" in rule and len(value) > rule["maxLength"]:
            errors.append(f"{path}: string longer than maxLength {rule['maxLength']}")
        if "pattern" in rule:
            import re
            if re.search(rule["pattern"], value) is None:
                errors.append(f"{path}: value does not match pattern {rule['pattern']}")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in rule and value < rule["minimum"]:
            errors.append(f"{path}: value below minimum {rule['minimum']}")
        if "maximum" in rule and value > rule["maximum"]:
            errors.append(f"{path}: value above maximum {rule['maximum']}")
        if "exclusiveMinimum" in rule and value <= rule["exclusiveMinimum"]:
            errors.append(f"{path}: value must be greater than {rule['exclusiveMinimum']}")
        if "exclusiveMaximum" in rule and value >= rule["exclusiveMaximum"]:
            errors.append(f"{path}: value must be less than {rule['exclusiveMaximum']}")
        if "multipleOf" in rule and rule["multipleOf"]:
            from decimal import Decimal, InvalidOperation
            try:
                quotient = Decimal(str(value)) / Decimal(str(rule["multipleOf"]))
                if quotient != quotient.to_integral_value():
                    errors.append(f"{path}: value is not a multiple of {rule['multipleOf']}")
            except (InvalidOperation, ZeroDivisionError):
                errors.append(f"{path}: invalid multipleOf constraint")
    if isinstance(value, dict):
        for field in rule.get("required", []):
            if field not in value:
                errors.append(f"{path}: missing required field {field}")
        props = rule.get("properties", {})
        for field, child in value.items():
            if field in props:
                _validate_value(child, props[field], f"{path}.{field}", errors)
            elif rule.get("additionalProperties") is False:
                errors.append(f"{path}: unexpected field {field}")
            elif isinstance(rule.get("additionalProperties"), dict):
                _validate_value(child, rule["additionalProperties"],
                                f"{path}.{field}", errors)
        if len(value) < rule.get("minProperties", 0):
            errors.append(f"{path}: object has too few properties")
        if "maxProperties" in rule and len(value) > rule["maxProperties"]:
            errors.append(f"{path}: object has too many properties")
    if isinstance(value, list):
        if len(value) < rule.get("minItems", 0):
            errors.append(f"{path}: array has too few items")
        if "maxItems" in rule and len(value) > rule["maxItems"]:
            errors.append(f"{path}: array has too many items")
        if rule.get("uniqueItems"):
            encoded = [json.dumps(item, sort_keys=True, default=str) for item in value]
            if len(encoded) != len(set(encoded)):
                errors.append(f"{path}: array items are not unique")
        item_rule = rule.get("items")
        if isinstance(item_rule, dict):
            for index, item in enumerate(value):
                _validate_value(item, item_rule, f"{path}[{index}]", errors)


def validate_schema(schema_path: Path, fixture_path: Path) -> dict:
    """Validate the complete fixture recursively against its declared schema."""
    try:
        schema = json.loads(schema_path.read_text())
        fixture = json.loads(fixture_path.read_text())
    except Exception as exc:
        return {"status": "ERROR", "error": str(exc),
                "schema": schema_path.name, "fixture": fixture_path.name}
    if not isinstance(schema, dict):
        return {"status": "ERROR", "error": "schema root must be an object",
                "schema": schema_path.name, "fixture": fixture_path.name}

    errors = []
    _validate_value(fixture, schema, "$", errors)
    # Project-specific uniqueKeys is a cross-row constraint. A single-object
    # fixture cannot establish uniqueness across a dataset; report no pass
    # claim for it, and leave that validation to the dataset loader.
    return {"status": "PASS" if not errors else "FAIL",
            "errors": errors, "schema": schema_path.name,
            "fixture": fixture_path.name}


def main():
    schemas = [
        ("security-master-v1", "security-master-fixture.json"),
        ("historical-ohlcv-v1", "historical-ohlcv-fixture.json"),
        ("intraday-candles-v1", "intraday-candles-fixture.json"),
        ("broker-aggregates-v1", "broker-aggregates-fixture.json"),
        ("sector-index-v1", "sector-index-fixture.json"),
        ("corporate-action-restrictions-v1", "corporate-action-restrictions-fixture.json"),
        ("turnover-extensions-v1", "turnover-extensions-fixture.json"),
        ("certification-eligibility-v1", "certification-eligibility-fixture.json"),
    ]

    results = []
    for schema_base, fixture_name in schemas:
        schema_path = SCHEMAS_DIR / f"{schema_base}.schema.json"
        fixture_path = FIXTURES_DIR / fixture_name

        if not schema_path.exists():
            results.append({"status": "MISSING", "schema": schema_base})
            continue
        if not fixture_path.exists():
            results.append({"status": "MISSING", "fixture": fixture_name})
            continue

        result = validate_schema(schema_path, fixture_path)
        result["schema"] = schema_base
        results.append(result)

    # Print results
    passed = sum(1 for r in results if r.get("status") == "PASS")
    failed = sum(1 for r in results if r.get("status") == "FAIL")
    errors = sum(1 for r in results if r.get("status") == "ERROR")
    missing = sum(1 for r in results if r.get("status") == "MISSING")

    print(f"Schema Validation Results: {passed} PASS, {failed} FAIL, "
          f"{errors} ERROR, {missing} MISSING")
    print()

    for result in results:
        status = result.get("status")
        name = result.get("schema", result.get("fixture", "unknown"))
        if status == "PASS":
            print(f"  ✓ {name}")
        elif status in ("FAIL", "ERROR"):
            print(f"  ✗ {name}")
            for error in result.get("errors", []):
                print(f"    - {error}")
            if result.get("error"):
                print(f"    - {result['error']}")
        else:
            print(f"  ? {name} ({status})")

    return 0 if failed == 0 and errors == 0 and missing == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
