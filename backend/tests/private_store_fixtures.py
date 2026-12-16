"""Test-only directory setup for private stores."""

import tempfile
from pathlib import Path


def private_temp_directory():
    """Allocate underneath the real system temporary directory.

    macOS can expose the scratch directory through a system symlink. Resolve
    only the fixture's base so test-created links and the database path still
    reach the application unchanged.
    """
    root = Path(tempfile.gettempdir()).resolve(strict=True)
    return tempfile.TemporaryDirectory(dir=root)
