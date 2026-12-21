# Screen recording archive preservation receipt

**Recorded:** 2026-12-07  
**Status:** Copy completed and checksum match reported; permanent/off-device backup not yet independently confirmed.

## Asset

- Filename: `2669DBCB-881E-4E95-9B44-4808E3CE2369.mov`
- Approximate transfer size reported by rsync: **75.83 GB** (Finder/ls display: **71 GB**)
- Original path: `/Users/mac/Library/ScreenRecordings/2669DBCB-881E-4E95-9B44-4808E3CE2369.mov`
- Archive path: `/Volumes/Untitled 2/Personal_Archive/ScreenRecordings/2669DBCB-881E-4E95-9B44-4808E3CE2369.mov`
- Archive medium: external volume mounted as `/Volumes/Untitled 2`

## Integrity verification

The user-provided macOS Terminal transcript reports:

- `rsync -ah --progress` completed with `75.83G 100%`.
- SHA-256 was calculated independently for the source and destination using `shasum -a 256`.
- Source SHA-256: `4a4738707a25e069a4d9173c7f8ce707f5695c7a78fbdcf839d5eb25e5ce3242`
- Archive SHA-256: `4a4738707a25e069a4d9173c7f8ce707f5695c7a78fbdcf839d5eb25e5ce3242`
- Result reported by the terminal: **ARCHIVE VERIFIED SUCCESSFULLY**.

This receipt records the command output supplied by the project owner. The repository did not independently read either local file or recalculate the checksum.

## Preservation controls and limitations

1. Keep the original and external-drive copy unchanged until a separate independent backup is made and verified.
2. Safely eject the external drive before disconnecting it; reconnect it before any future checksum recheck.
3. Recheck the destination SHA-256 after any future copy or migration. It must equal the value above.
4. The external-drive copy is a verified second copy, but it is **not** evidence of permanent cloud/object-storage publication or disaster recovery.
5. Do not upload this 75.83 GB recording into the normal Git repository. Keep the binary in archive storage and retain this small text receipt in Git. GitHub blocks ordinary Git files above 100 MiB; Git LFS or external object storage is required for large binaries.

## Relationship to the recovery ZIP

This recording is a separately identified screen-recording archive. This receipt does **not** claim that the previously requested recovery ZIP has been located, permanently published, or checksum-verified after publication. Track that ZIP as a separate deliverable.

## Evidence source

Project owner supplied the macOS Terminal output showing file paths, `rsync` completion, source and destination SHA-256 values, and the successful equality check on 2026-12-07.


## Evidence traceability status

- **Classification:** owner-reported local terminal evidence; not independently repository-verified.
- **Retrievable transcript reference:** not currently available in this repository or connected evidence workspace.
- **What is preserved here:** source and destination paths, reported transfer size, matching SHA-256, and the owner's stated verification result.
- **What is not preserved:** the original terminal transcript bytes, command output file, timestamped screenshot, or an independently retrievable archive receipt.
- **Disposition:** the checksum claim remains owner-reported. This PR does not claim independent re-verification. The CodeRabbit traceability finding remains open until the original terminal transcript (or an independently retrievable signed evidence artifact) is attached to the project evidence store and linked here. The external volume itself is not accessible to this GitHub-only execution context.
