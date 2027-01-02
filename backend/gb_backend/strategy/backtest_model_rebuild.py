"""Internal reconstruction of a verified central model snapshot.

This is not a source-freshness authority or a public/cache admission route.
The caller must independently obtain current source receipt and owner/revision/
engine binding, and keep publication guarded against later source changes.
"""
from hashlib import sha256
from pathlib import Path

from .backtest_model_archive import CompressedOptionPrices
from .backtest_model_snapshot import (
    ModelSnapshot, encode_model_snapshot,
    read_snapshot_spot, iter_snapshot_series,
)


def rebuild_verified_model(engine, manifest, fetch_frame, *, current_witness,
                           expected_model_sha256, max_rows, max_series,
                           max_payload_bytes):
    """Read verified immutable frames through a trusted current-witness callback.

    current_witness must return independently verified (receipt, binding),
    not values copied from the artifact. The exact witnesses are checked
    before frame reads and again after reconstruction. The caller still
    owns final admission/publication and any subsequent freshness check.
    Explicit budgets are limits for this internal reconstruction, not public
    historical admission changes or measured total process memory.
    """
    if (type(manifest) is not ModelSnapshot or not callable(fetch_frame) or
            not callable(current_witness) or
            any(type(n) is not int or n < 1 for n in (max_rows,max_series,max_payload_bytes)) or
            type(expected_model_sha256) is not str or len(expected_model_sha256) != 64 or
            any(ch not in "0123456789abcdef" for ch in expected_model_sha256)):
        raise ValueError("invalid verified model rebuild scope")

    def witness():
        value=current_witness()
        if type(value) is not tuple or len(value)!=2:
            raise ValueError("invalid authoritative current snapshot witness")
        receipt,binding=value
        if type(receipt) is not dict or type(binding) is not dict:
            raise ValueError("invalid authoritative current snapshot witness")
        # Same executable engine SHA used by the existing job-report receipt.
        try:
            actual_engine=sha256(Path(engine.__file__).read_bytes()).hexdigest()
        except (OSError,TypeError,AttributeError):
            raise ValueError("engine identity unavailable") from None
        if binding.get("engine_sha256")!=actual_engine:
            raise ValueError("snapshot engine identity changed")
        # Public codec validates exact canonical witness bytes, not Python's
        # looser numeric/dict equality. No frame allocation at this step.
        envelope=encode_model_snapshot(manifest,receipt,binding)
        return receipt,binding,envelope

    receipt,binding,envelope=witness()
    if (manifest.model_sha256!=expected_model_sha256 or
            receipt["option_rows"]>max_rows or receipt["option_contracts"]>max_series or
            manifest.payload_bytes>max_payload_bytes):
        raise ValueError("snapshot rebuild digest or budget mismatch")
    # Both streaming readers validate the complete manifest and each
    # decoded frame (packed/raw digests, typed shape and reviewed days).
    # Do not independently reread the frozen frames here: reconstruct from
    # those same verified arrays and hash the completed engine model below.
    # The standalone frozen-publication verifier remains independent.
    model=engine.Data()
    model._bars,model._cache={},{}
    (model.t,model.o,model.h,model.l,model.c,model.v)=read_snapshot_spot(
        manifest,receipt,binding,fetch_frame)
    model.opt_liq,model.opt_contract_lot,model.strikes={},{},{}
    model.exp_lot,model.exp_range=dict(manifest.expiry_lots),{}

    def prices():
        for series,parts in iter_snapshot_series(manifest,receipt,binding,fetch_frame):
            expiry=series.key[0]
            lo,hi=int(parts[0][0]),int(parts[0][-1])
            previous=model.exp_range.get(expiry,(lo,hi))
            model.exp_range[expiry]=(min(lo,previous[0]),max(hi,previous[1]))
            model.opt_liq[series.key]=(parts[5],parts[6],1)
            model.opt_contract_lot[series.key]=series.lot
            yield series.key,parts[:5]

    # Identical existing compressed price mapping and derived data setup.
    model.opt=CompressedOptionPrices(prices())
    if tuple(sorted(model.exp_range.items()))!=manifest.expiry_ranges:
        raise ValueError("snapshot expiry witness mismatch")
    engine._spot_finish(model,lambda *args:None,view=True)
    model.base=1
    engine._opt_finish(model,lambda *args:None)
    if engine.replay_dataset_digest(model)!=expected_model_sha256:
        raise ValueError("rebuilt engine model differs from verified snapshot")
    _,_,current=witness()
    if current!=envelope:
        raise ValueError("snapshot source or revision changed during rebuild")
    return model
