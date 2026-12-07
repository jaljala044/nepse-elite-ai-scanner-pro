#!/usr/bin/env python3
"""Validate Agent 8 schema contracts against fixtures."""
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).parent.parent
SCHEMAS_DIR = REPO_ROOT / "schemas"
FIXTURES_DIR = SCHEMAS_DIR / "fixtures"

def validate_schema(schema_path: Path, fixture_path: Path) -> dict:
    """Validate a fixture against its schema."""
    try:
        schema = json.loads(schema_path.read_text())
        fixture = json.loads(fixture_path.read_text())
    except Exception as exc:
        return {"status": "ERROR", "error": str(exc)}

    errors = []
    required = schema.get("required", [])
    properties = schema.get("properties", {})

    # Check required fields
    for field in required:
        if field not in fixture:
            errors.append(f"Missing required field: {field}")

    # Check field types and constraints
    for field, value in fixture.items():
        if field not in properties:
            errors.append(f"Unexpected field: {field}")
            continue

        prop = properties[field]
        expected_type = prop.get("type")

        # Type checking
        if field == "interval_minutes":
            # Special case: can be integer or "SESSION" string
            if not (isinstance(value, int) or (isinstance(value, str) and value == "SESSION")):
                errors.append(f"Field {field}: expected integer or 'SESSION', got {type(value).__name__}")
        elif expected_type == "string" and not isinstance(value, str):
            errors.append(f"Field {field}: expected string, got {type(value).__name__}")
        elif expected_type == "number" and not isinstance(value, (int, float)):
            errors.append(f"Field {field}: expected number, got {type(value).__name__}")
        elif expected_type == "integer" and not isinstance(value, int):
            errors.append(f"Field {field}: expected integer, got {type(value).__name__}")
        elif expected_type == "object" and not isinstance(value, dict):
            errors.append(f"Field {field}: expected object, got {type(value).__name__}")
        elif expected_type == "array" and not isinstance(value, list):
            errors.append(f"Field {field}: expected array, got {type(value).__name__}")

        # Enum checking
        if "enum" in prop and value not in prop["enum"]:
            errors.append(f"Field {field}: value {value} not in enum {prop['enum']}")

        # Type checking for interval_minutes (can be int or string)
        if field == "interval_minutes" and isinstance(value, str) and value != "SESSION":
            errors.append(f"Field {field}: string value must be 'SESSION', got {value}")

        # Pattern checking (for sha256)
        if "pattern" in prop and isinstance(value, str):
            import re
            if not re.match(prop["pattern"], value):
                errors.append(f"Field {field}: value does not match pattern {prop['pattern']}")

        # MultipleOf checking (for decimals) - use tolerance for floating-point
        if "multipleOf" in prop and isinstance(value, (int, float)):
            tolerance = 0.0001  # Allow for floating-point precision
            if abs(value % prop["multipleOf"]) > tolerance and abs(value % prop["multipleOf"] - prop["multipleOf"]) > tolerance:
                errors.append(f"Field {field}: value {value} not multiple of {prop['multipleOf']}")

    # Check unique keys
    unique_keys = schema.get("uniqueKeys", {})
    for key_name, key_fields in unique_keys.items():
        if all(field in fixture for field in key_fields):
            # This is a single record, so uniqueness is trivially satisfied
            pass

    return {
        "status": "PASS" if not errors else "FAIL",
        "errors": errors,
        "schema": schema_path.name,
        "fixture": fixture_path.name
    }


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
    missing = sum(1 for r in results if r.get("status") == "MISSING")

    print(f"Schema Validation Results: {passed} PASS, {failed} FAIL, {missing} MISSING")
    print()

    for result in results:
        status = result.get("status")
        name = result.get("schema", result.get("fixture", "unknown"))
        if status == "PASS":
            print(f"  ✓ {name}")
        elif status == "FAIL":
            print(f"  ✗ {name}")
            for error in result.get("errors", []):
                print(f"    - {error}")
        else:
            print(f"  ? {name} ({status})")

    return 0 if failed == 0 and missing == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
