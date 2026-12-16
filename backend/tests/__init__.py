"""Backend test package.

The HTTP suites exercise the local development contract. That contract is now an
explicit opt-in: the mode must name a development environment and the process
must acknowledge unauthenticated development. The test process declares both
once here; tests that verify the fail-closed default override them.
"""
import os

os.environ.setdefault("NEPSE_DEPLOYMENT_MODE", "development")
os.environ.setdefault("NEPSE_ALLOW_UNAUTHENTICATED_DEVELOPMENT", "1")
