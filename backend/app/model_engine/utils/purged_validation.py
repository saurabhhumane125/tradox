"""Chronological panel splits using the timestamp when each label becomes known."""
import numpy as np


def purged_holdout_indices(timestamps, label_end_timestamps, val_frac=0.15):
    if not 0 < val_frac < 1:
        raise ValueError("val_frac must be between zero and one")
    ts = np.asarray(timestamps, dtype="datetime64[us]")
    end = np.asarray(label_end_timestamps, dtype="datetime64[us]")
    if ts.shape != end.shape or ts.ndim != 1 or np.isnat(ts).any() or np.isnat(end).any():
        raise ValueError("Complete, aligned timestamp and label maturity metadata required")
    if np.any(end < ts):
        raise ValueError("A label cannot mature before its feature timestamp")
    dates = np.unique(ts)
    if len(dates) < 2:
        raise ValueError("At least two distinct timestamps required")
    cut = min(len(dates) - 1, max(1, int(len(dates) * (1 - val_frac))))
    boundary = dates[cut]
    # Group every stock at the same timestamp, and purge all overlapping labels.
    train = np.flatnonzero((ts < boundary) & (end < boundary))
    valid = np.flatnonzero(ts >= boundary)
    if not len(train) or not len(valid):
        raise ValueError("Insufficient history after label-overlap purge")
    return train, valid
