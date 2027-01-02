"""Prepare the exact two-date BSE correction for separately approved administration.

This is not a provider request, a runtime route, or authorization to write.
Only an explicit caller transaction using migration-admin permissions may
invoke the narrow Market015 function. The immutable evidence is reviewed in
PR #827; old and replacement digests are reconstructed from canonical rows.
"""
from sqlalchemy import text
from .reference_plans import digest, session_row

REVIEWED_PLAN_DIGEST = "f582a232a1272f67430579f0f7f656ee0f22aaf1681cee51ae9fb9f7bd84f29b"
REVIEWED_FETCHED_AT = "2027-01-02T16:59:47+00:00"
DATES = (
    ("2024-11-01", "20241019-1", "18:00", "19:00",
     "7fa8512af8dcad292b01bc0125e17ff42cd11f71e0bb1ef9931a1fb667597a48",
     "ec37d58cfdd6cf6676f40d2d44aad21596abf06720c1bbc50572d88c21f6fbb5"),
    ("2025-10-21", "20250922-21", "13:45", "14:45",
     "0cd9d0cba55d58986fb03634115eb486878e3e9f76ead076a0e4d452f724fe8e",
     "60a12e87ef359e2f8e95ec946a723124178e0edda9840fa7e5c92e797171febd"),
)


def reviewed_bse_muhurat_plan():
    entries = []
    for day, notice, start, end, old_sha, new_sha in DATES:
        old_url = ("https://www.bseindia.com/download/BhavCopy/Equity/BhavCopy_BSE_CM_0_0_0_"
                   + day.replace("-", "") + "_F_0000.CSV")
        new_url = ("https://www.bseindia.com/markets/MarketInfo/DispNewNoticesCirculars.aspx?page="
                   + notice)
        old = session_row("BSE_EQ", day, "open", old_url, [("09:15", "15:30", old_url)])
        new = session_row("BSE_EQ", day, "open", new_url, [(start, end, new_url)])
        if old["evidence_digest"] != old_sha or new["evidence_digest"] != new_sha:
            raise ValueError("Reviewed calendar row digest changed")
        new["source_review"] = {"fetched_at": REVIEWED_FETCHED_AT,
                                "valid_from": day, "valid_through": day}
        entries.append({"old": old, "new": new})
    plan = {"version": 1, "kind": "calendar_supersession",
            "source": "official_exchange_circular", "entries": entries}
    if digest(plan) != REVIEWED_PLAN_DIGEST:
        raise ValueError("Reviewed calendar correction digest changed")
    return plan


def apply_reviewed_bse_muhurat_correction(connection, *, confirmed_plan_digest):
    """Only executes inside an existing explicitly authorized admin transaction.

    The supplied exact digest is not itself owner authorization. The caller must
    obtain that authorization separately and retain the transaction on success.
    No automatic route, process, or service calls this function.
    """
    if confirmed_plan_digest != REVIEWED_PLAN_DIGEST:
        raise ValueError("Reviewed calendar correction digest mismatch")
    reviewed_bse_muhurat_plan()
    if not connection.in_transaction():
        raise ValueError("Calendar correction requires an active transaction")
    state = connection.execute(text("SELECT gb_market.supersede_bse_muhurat_v1(:digest)"),
                               {"digest": confirmed_plan_digest}).scalar_one()
    if state not in ("applied", "already_applied"):
        raise ValueError("Unexpected reviewed calendar correction result")
    return {"state": state, "plan_sha256": confirmed_plan_digest, "reviewed_dates": 2}
