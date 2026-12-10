"""Canonical read-only Screener receipts; hashes bind the actual evaluation inputs."""
from copy import deepcopy
from .research_evidence import canonical


def observation_digest(rows):
    """Hash the exact bounded, ordered observations supplied to the evaluator.

    This identifies the inputs, not completeness or exchange verification.
    """
    if not isinstance(rows,(list,tuple)):raise ValueError("ordered observation sequence required")
    return canonical(rows)[1]


def seal_page(page):
    """Return a fresh page receipt, excluding its own digest from the hash."""
    if not isinstance(page,dict):raise ValueError("invalid research receipt")
    # Freeze nested evaluation inputs before sealing. A later change to a
    # caller-owned list must not mutate an already returned receipt.
    payload = deepcopy({k: v for k, v in page.items() if k != "evidence_sha256"})
    return dict(payload, evidence_sha256=canonical(payload)[1])
