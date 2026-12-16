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
        fields = line.split("\t", 5)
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
# Capture producer output before parsing so dpkg-query failures cannot be
# hidden by a successful downstream while loop.
packages="$(dpkg-query -W -f='""" + fmt + """')"
test -n "$packages"
tmp="$(mktemp)"
sorted="$(mktemp)"
trap 'rm -f "$tmp" "$sorted"' EXIT HUP INT TERM
while IFS="$(printf '\\t')" read -r package version architecture; do
  test -n "$package" && test -n "$version" && test -n "$architecture"
  base="${package%%:*}"
  copyright="/usr/share/doc/$base/copyright"
  if [ -f "$copyright" ]; then
    sha_line="$(sha256sum "$copyright")"
    sha="${sha_line%% *}"
    awk '/^License:/{sub(/^License:[[:space:]]*/, ""); print}' "$copyright" > "$tmp"
    sort -u "$tmp" > "$sorted"
    licenses="$(paste -sd ';' "$sorted")"
    if [ -z "$licenses" ]; then licenses=UNKNOWN; fi
    printf '%s\\t%s\\t%s\\t%s\\t%s\\t%s\\n' "$package" "$version" "$architecture" "$copyright" "$sha" "$licenses"
  else
    printf '%s\\t%s\\t%s\\t%s\\t%s\\t%s\\n' "$package" "$version" "$architecture" "" "" "UNKNOWN"
  fi
done <<EOF
$packages
EOF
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
    parser.add_argument("--image", action="append", default=[])
    parser.add_argument("--dockerfile", action="append", default=[])
    args = parser.parse_args()
    images = list(args.image)
    for filename in args.dockerfile:
        for number, line in enumerate(open(filename, encoding="utf-8"), 1):
            match = re.match(r"^\\s*FROM\\s+(?:--platform=\\S+\\s+)?(\\S+)", line, re.I)
            if match and match.group(1).lower() != "scratch":
                image = match.group(1)
                if "@sha256:" not in image:
                    parser.error(f"Unpinned Dockerfile image: {filename}:{number}")
                images.append(image)
    if not images:
        parser.error("at least one --image or --dockerfile is required")
    print(json.dumps(build(sorted(set(images))), sort_keys=True, indent=2))
