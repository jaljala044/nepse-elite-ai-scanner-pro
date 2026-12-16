"""Read-only license-file inventory for immutable Debian-based container images."""
import argparse
import hashlib
import json
import re
import subprocess


def parse_inventory(raw: str) -> dict:
    packages = []
    for number, line in enumerate(raw.splitlines(), 1):
        if not line:
            continue
        fields = line.split("\\t", 5)
        if len(fields) != 6:
            raise ValueError(f"malformed package inventory line {number}")
        package, version, architecture, copyright_path, digest, licenses = fields
        if not package or not version or not architecture:
            raise ValueError(f"incomplete package identity on line {number}")
        if digest and not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise ValueError(f"invalid copyright SHA-256 on line {number}")
        packages.append({
            "package": package, "version": version, "architecture": architecture,
            "copyright_path": copyright_path or None,
            "copyright_sha256": digest or None,
            "license_expressions": licenses or "UNKNOWN",
            "copyright_status": "HASHED" if digest else "MISSING",
        })
    packages.sort(key=lambda x: (x["package"], x["version"], x["architecture"]))
    return {
        "package_count": len(packages),
        "copyright_hashed": sum(p["copyright_status"] == "HASHED" for p in packages),
        "copyright_missing": sum(p["copyright_status"] == "MISSING" for p in packages),
        "license_unknown": sum(p["license_expressions"] == "UNKNOWN" for p in packages),
        "packages": packages,
    }


def scan_image(image: str) -> dict:
    if "@sha256:" not in image:
        raise ValueError("image reference must be pinned by digest")
    digest = image.rsplit("@sha256:", 1)[1]
    if not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise ValueError("invalid image digest")
    fmt = "$" + "{binary:Package}\\t" + "$" + "{Version}\\t" + "$" + "{Architecture}\\n"
    script = """
set -eu
dpkg-query -W -f='""" + fmt + """' |
while IFS="$(printf '\\t')" read -r package version architecture; do
  base="$(printf '%s' "$package" | cut -d: -f1)"
  copyright="/usr/share/doc/$base/copyright"
  if [ -f "$copyright" ]; then
    sha="$(sha256sum "$copyright" | cut -d' ' -f1)"
    licenses="$(awk '/^License:/{sub(/^License:[[:space:]]*/, ""); print}' "$copyright" | sort -u | paste -sd ';' -)"
    if [ -z "$licenses" ]; then licenses=UNKNOWN; fi
    printf '%s\\t%s\\t%s\\t%s\\t%s\\t%s\\n' "$package" "$version" "$architecture" "$copyright" "$sha" "$licenses"
  else
    printf '%s\\t%s\\t%s\\t%s\\t%s\\t%s\\n' "$package" "$version" "$architecture" "" "" "UNKNOWN"
  fi
done
"""
    completed = subprocess.run(
        ["docker", "run", "--rm", "--entrypoint", "sh", image, "-c", script],
        check=True, capture_output=True, text=True, timeout=300)
    parsed = parse_inventory(completed.stdout)
    raw_hash = hashlib.sha256(completed.stdout.encode()).hexdigest()
    return {"image": image, "image_digest": digest,
            "inventory_sha256": raw_hash, **parsed}


def build(images: list[str]) -> dict:
    if len(images) != len(set(images)):
        raise ValueError("duplicate image reference")
    return {
        "schema": "nepse-debian-image-license-inventory/1",
        "method": "dpkg-query package list plus SHA-256 of /usr/share/doc/<package>/copyright",
        "images": [scan_image(image) for image in images],
        "limitations": [
            "Debian License fields and copyright hashes are evidence, not a legal opinion.",
            "Packages without copyright files or License fields remain UNKNOWN.",
            "Inventory covers only the exact image digests scanned."
        ]
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--image", action="append", required=True)
    args = parser.parse_args()
    print(json.dumps(build(args.image), sort_keys=True, indent=2))
