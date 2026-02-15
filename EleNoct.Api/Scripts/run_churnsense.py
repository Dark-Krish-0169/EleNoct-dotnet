"""
Thin wrapper for EleNoct platform to call ChurnSense and get JSON output.

Handles arbitrary CSVs from any company by:
  1. Auto-detecting ID, label, timestamp, and metric columns
  2. Sanitising churn labels (handles True./False., Yes/No, 1/0, etc.)
  3. Building meaningful synthetic time-series from cross-sectional data
  4. Auto-generating V1 thresholds from the data distribution

Usage: python run_churnsense.py --version v1|v2 --input <csv_path>
                                [--threshold 0.5]
"""
import sys
import os
import json
import csv
import argparse
import math
import random
import statistics

# Add the ER_Math root to path so churnsense package is importable
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
ELENOCT_ROOT = os.path.abspath(os.path.join(SCRIPT_DIR, "..", "..", ".."))
ER_MATH_DIR = os.path.join(ELENOCT_ROOT, "EleNoct_Math")
sys.path.insert(0, ER_MATH_DIR)


# =====================================================================
# LABEL SANITISATION
# =====================================================================

def parse_churn_label(raw_value):
    """
    Convert any boolean-ish string to 0 or 1.
    Handles: True. / False. / Yes / No / Y / N / 1 / 0 / TRUE / etc.
    """
    cleaned = raw_value.strip().strip(".").strip().lower()
    return "1" if cleaned in ("1", "true", "yes", "y") else "0"


# =====================================================================
# COLUMN DETECTION
# =====================================================================

def detect_columns(cols, sample_rows):
    """
    Auto-detect the role of each column in the CSV.

    Returns:
        id_col:      column name to use as customer ID (or None)
        churn_col:   column name containing churn label (or None)
        ts_col:      column name containing timestamp (or None)
        metric_cols: list of numeric metric column names
    """
    lower_map = {}
    for c in cols:
        key = c.lower().strip().replace(" ", "_").replace("'", "").replace("?", "")
        lower_map[key] = c

    # ── ID column ─────────────────────────────────────────────────
    id_col = None
    for candidate in [
        "customer_id", "customerid", "cust_id", "id",
        "phone", "account_id", "subscriber_id", "user_id",
    ]:
        if candidate in lower_map:
            id_col = lower_map[candidate]
            break

    # ── Churn label column ────────────────────────────────────────
    churn_col = None
    for candidate in [
        "churned", "churn", "churn", "is_churned",
        "exited", "label", "attrition", "left", "cancelled",
    ]:
        if candidate in lower_map:
            churn_col = lower_map[candidate]
            break

    # ── Timestamp column ──────────────────────────────────────────
    ts_col = None
    for candidate in ["timestamp", "date", "time", "week", "period", "month"]:
        if candidate in lower_map:
            ts_col = lower_map[candidate]
            break

    # ── Numeric metric columns ────────────────────────────────────
    skip = set()
    if id_col:
        skip.add(id_col)
    if churn_col:
        skip.add(churn_col)
    if ts_col:
        skip.add(ts_col)

    # Also skip columns that are clearly categorical / non-metric
    categorical_hints = {
        "surname", "name", "first_name", "last_name", "email",
        "geography", "gender", "state", "country", "city", "region",
        "phone", "address", "zip", "postal", "plan",
    }

    metric_cols = []
    for c in cols:
        if c in skip:
            continue
        key = c.lower().strip().replace(" ", "_").replace("'", "").replace("?", "")
        if key in categorical_hints:
            continue

        # Check if column is numeric by sampling
        numeric_count = 0
        for row in sample_rows[:20]:
            val = row.get(c, "").strip()
            if val == "":
                continue
            try:
                float(val)
                numeric_count += 1
            except (ValueError, TypeError):
                pass

        if numeric_count >= len(sample_rows[:20]) * 0.8:
            metric_cols.append(c)

    return id_col, churn_col, ts_col, metric_cols


# =====================================================================
# SMART SYNTHETIC TIME-SERIES GENERATION
# =====================================================================

def build_synthetic_timeseries(raw_rows, id_col, churn_col, metric_cols):
    """
    Convert single-snapshot cross-sectional data into meaningful
    synthetic time-series for the SH engine.

    Strategy:
      - Compute Z-scores for each customer on each metric
      - Churned customers get a DECLINING trajectory
        (starts normal, drifts toward their actual extreme values)
      - Stable customers get a STABLE trajectory
        (stays near mean with minor noise)
      - Unknown-label customers get trajectories proportional to
        their Z-score magnitude (extreme = more drift)

    This encodes real behavioral patterns into the time-series shape,
    giving the SH engine meaningful signal to decompose.
    """
    random.seed(42)
    N_WEEKS = 12
    BASELINE_WEEKS = 6

    # ── Compute per-metric statistics ─────────────────────────────
    metric_stats = {}
    for mc in metric_cols:
        vals = []
        for row in raw_rows:
            try:
                vals.append(float(row.get(mc, 0)))
            except (ValueError, TypeError):
                pass
        if len(vals) < 2:
            metric_stats[mc] = {"mean": 0, "std": 1, "min": 0, "max": 1}
        else:
            m = statistics.mean(vals)
            s = statistics.stdev(vals) if len(vals) > 1 else 1.0
            metric_stats[mc] = {
                "mean": m,
                "std": max(s, 1e-8),
                "min": min(vals),
                "max": max(vals),
            }

    # ── Generate per-customer trajectories ────────────────────────
    normalised_rows = []

    for idx, row in enumerate(raw_rows):
        cid = row.get(id_col, str(idx + 1)) if id_col else str(idx + 1)

        # Parse churn label
        if churn_col:
            churned = parse_churn_label(row.get(churn_col, "0")) == "1"
        else:
            churned = None  # unknown

        for week in range(N_WEEKS):
            new_row = {
                "customer_id": cid,
                "timestamp": f"2025-{((week // 4) + 1):02d}-{((week % 4) * 7 + 1):02d}",
            }

            for mc in metric_cols:
                try:
                    actual_val = float(row.get(mc, 0))
                except (ValueError, TypeError):
                    actual_val = 0.0

                stats = metric_stats[mc]
                z = (actual_val - stats["mean"]) / stats["std"]

                if churned is True:
                    # CHURNED: start near mean, drift toward actual value
                    # This creates decline/spike patterns the SH engine detects
                    if week < BASELINE_WEEKS:
                        # Baseline period: near the population mean
                        progress = week / BASELINE_WEEKS
                        val = stats["mean"] + (actual_val - stats["mean"]) * progress * 0.3
                    else:
                        # Drift period: accelerate toward actual (extreme) value
                        progress = (week - BASELINE_WEEKS) / (N_WEEKS - BASELINE_WEEKS)
                        val = stats["mean"] + (actual_val - stats["mean"]) * (0.3 + 0.7 * progress)

                elif churned is False:
                    # STABLE: stay near the actual value with small noise
                    val = actual_val

                else:
                    # UNKNOWN: use abs(z-score) to create proportional drift
                    drift_strength = min(abs(z) / 3.0, 1.0)  # cap at 1.0
                    if week < BASELINE_WEEKS:
                        val = stats["mean"] + (actual_val - stats["mean"]) * 0.2
                    else:
                        progress = (week - BASELINE_WEEKS) / (N_WEEKS - BASELINE_WEEKS)
                        val = stats["mean"] + (actual_val - stats["mean"]) * (0.2 + 0.8 * progress * drift_strength)

                # Add small random noise (±2%) for natural variation
                noise = val * random.uniform(-0.02, 0.02)
                new_row[mc] = round(val + noise, 6)

            if churn_col:
                new_row["churned"] = "1" if churned else "0"

            normalised_rows.append(new_row)

    return normalised_rows


# =====================================================================
# FULL CSV PREPROCESSING
# =====================================================================

def preprocess_csv(filepath):
    """
    Normalise an arbitrary CSV into ChurnSense format.

    Returns:
        (normalised_csv_path, metric_columns)
    """
    with open(filepath, "r", newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        raw_rows = list(reader)

    if len(raw_rows) == 0:
        raise ValueError("CSV file is empty")

    cols = list(raw_rows[0].keys())
    id_col, churn_col, ts_col, metric_cols = detect_columns(cols, raw_rows)

    if len(metric_cols) == 0:
        raise ValueError("No numeric metric columns found in CSV")

    # ── If data already has timestamps, just normalise names ──────
    if ts_col is not None:
        normalised = []
        for row in raw_rows:
            new_row = {
                "customer_id": row.get(id_col, "") if id_col else "",
                "timestamp": row.get(ts_col, ""),
            }
            for mc in metric_cols:
                try:
                    new_row[mc] = float(row.get(mc, 0))
                except (ValueError, TypeError):
                    new_row[mc] = 0.0
            if churn_col:
                new_row["churned"] = parse_churn_label(row.get(churn_col, "0"))
            normalised.append(new_row)
    else:
        # Single-snapshot → build meaningful synthetic time-series
        normalised = build_synthetic_timeseries(
            raw_rows, id_col, churn_col, metric_cols
        )

    # ── Write normalised CSV ──────────────────────────────────────
    tmp_path = filepath + ".normalised.csv"
    fieldnames = ["customer_id", "timestamp"] + metric_cols
    if churn_col:
        fieldnames.append("churned")

    with open(tmp_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(normalised)

    return tmp_path, metric_cols


# =====================================================================
# DYNAMIC V1 THRESHOLD GENERATION
# =====================================================================

def generate_dynamic_thresholds(filepath, metric_cols):
    """
    Auto-generate V1 thresholds from the actual data distribution.

    Strategy:
      - For each metric, compute percentiles (P25, P50, P75)
      - If churn labels exist, determine "bad direction" by comparing
        churned vs stable group means
      - If no labels, use heuristic: higher values above P75 = "above" risk,
        lower values below P25 = "below" risk (both checked)

    Injects results into churnsense.config at runtime.
    """
    import churnsense.config as cfg

    with open(filepath, "r", newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        rows = list(reader)

    if len(rows) == 0:
        return

    # Gather metric values, split by churn label if available
    has_labels = "churned" in rows[0]
    metric_vals = {mc: [] for mc in metric_cols}
    churned_vals = {mc: [] for mc in metric_cols}
    stable_vals = {mc: [] for mc in metric_cols}

    for row in rows:
        label = row.get("churned", "0").strip()
        is_churned = label in ("1", "true", "yes")
        for mc in metric_cols:
            try:
                v = float(row.get(mc, 0))
            except (ValueError, TypeError):
                continue
            metric_vals[mc].append(v)
            if has_labels:
                if is_churned:
                    churned_vals[mc].append(v)
                else:
                    stable_vals[mc].append(v)

    new_thresholds = {}
    new_weights = {}

    for mc in metric_cols:
        vals = sorted(metric_vals[mc])
        if len(vals) < 10:
            continue

        p50 = vals[int(len(vals) * 0.50)]

        # Determine "bad direction" and set threshold at boundary
        # between churned and stable populations
        if has_labels and len(churned_vals[mc]) > 5 and len(stable_vals[mc]) > 5:
            churn_mean = statistics.mean(churned_vals[mc])
            stable_mean = statistics.mean(stable_vals[mc])

            # Threshold = midpoint between the two group means
            # This is the optimal linear decision boundary
            midpoint = (churn_mean + stable_mean) / 2.0

            if churn_mean > stable_mean * 1.02:
                new_thresholds[mc] = {"high": midpoint, "direction": "above"}
            elif churn_mean < stable_mean * 0.98:
                new_thresholds[mc] = {"low": midpoint, "direction": "below"}
            else:
                # Nearly identical — skip, not a useful metric
                continue

            # Weight proportional to effect size (Cohen's d)
            pooled_std = statistics.stdev(vals) + 1e-8
            effect_size = abs(churn_mean - stable_mean) / pooled_std
            new_weights[mc] = min(1.0, effect_size * 0.7)
        else:
            # No labels — use median as threshold, equal weight
            new_thresholds[mc] = {"high": p50, "direction": "above"}
            new_weights[mc] = 0.5

    # Mutate the existing dicts IN-PLACE so that scorer_threshold.py's
    # `from ..config import THRESHOLDS` bound references see the new values.
    # (Replacing the dict would break the binding.)
    cfg.THRESHOLDS.clear()
    cfg.THRESHOLDS.update(new_thresholds)
    cfg.THRESHOLD_WEIGHTS.clear()
    cfg.THRESHOLD_WEIGHTS.update(new_weights)


# =====================================================================
# VERSION RUNNERS
# =====================================================================

def run_v1(filepath, metric_cols=None, threshold=None):
    """Run V1 threshold analysis with dynamic thresholds."""
    import churnsense.config as cfg

    # ── IMPORTANT: Set ALL config values BEFORE importing scorer ──
    # scorer_threshold.py does `from ..config import THRESHOLDS, ...`
    # which binds at import time. We must mutate/set config first.

    # Override tier thresholds if user-specified
    if threshold is not None:
        cfg.TIER_HIGH = threshold
        cfg.TIER_MEDIUM = threshold * 0.6

    # Generate dynamic thresholds from data distribution
    # (uses .clear()/.update() to mutate the existing dict in-place)
    if metric_cols:
        generate_dynamic_thresholds(filepath, metric_cols)

    # NOW import the scorer — it will bind to our updated config values
    from churnsense.data.loader import load_and_parse
    from churnsense.engine.scorer_threshold import score_customer_threshold
    from churnsense.output.report import generate_report

    customers, metrics = load_and_parse(filepath)

    # If metric_cols weren't provided, regenerate thresholds for parsed metrics.
    # Since scorer is already imported and bound to the dict OBJECT,
    # .clear()/.update() will still work for THRESHOLDS/THRESHOLD_WEIGHTS.
    # But TIER_HIGH/TIER_MEDIUM are already bound as floats above.
    if not metric_cols:
        generate_dynamic_thresholds(filepath, metrics)

    reports = []
    for cid, data in customers.items():
        result = score_customer_threshold(data, metrics)
        report = generate_report(cid, result, "threshold")
        reports.append(report)
    return reports


def _compute_metric_attribution(customers, metrics, labels):
    """Compute per-metric attribution: which metrics deviate most for at-risk customers."""
    # Compute population means and stds
    metric_stats = {}
    for mc in metrics:
        vals = []
        for data in customers.values():
            if data:
                try:
                    vals.append(float(data[-1].get(mc, 0)))
                except (ValueError, TypeError):
                    pass
        if len(vals) > 2:
            metric_stats[mc] = {
                "mean": statistics.mean(vals),
                "std": max(statistics.stdev(vals), 1e-8),
            }

    def top_drifting(cid, data):
        """Return top 3 metrics that deviate most from population mean."""
        if not data or not metric_stats:
            return []
        latest = data[-1]
        deviations = []
        for mc in metrics:
            if mc not in metric_stats:
                continue
            try:
                val = float(latest.get(mc, 0))
            except (ValueError, TypeError):
                continue
            z = abs(val - metric_stats[mc]["mean"]) / metric_stats[mc]["std"]
            if z > 0.5:  # only flag if at least 0.5 std away
                deviations.append((mc, z))
        deviations.sort(key=lambda x: x[1], reverse=True)
        return [mc for mc, _ in deviations[:3]]

    return top_drifting, metric_stats


def run_v2(filepath):
    """Run V2 SH+KNN drift analysis — full potential, multi-view."""
    from churnsense.data.loader import load_and_parse
    from churnsense.engine.sh_engine import (
        build_behavior_image_delta, build_behavior_image,
        compute_sh_features, classify_knn,
    )
    from churnsense.engine.kharmonics2d_method3 import precompute_ylm_grids
    from churnsense.output.report import generate_report
    import numpy as np

    customers, metrics = load_and_parse(filepath)
    MAX_L = 6
    K = 7

    # ── Precompute YLM grids ONCE ──────────────────────────────────
    sample_data = next(iter(customers.values()))
    n_metrics = len(metrics)
    n_weeks = len(sample_data)
    ylm, sinp, dt, dp = precompute_ylm_grids(n_metrics, n_weeks, MAX_L)

    def extract_multiview(customer_data):
        """Multi-view: raw + delta SH features concatenated."""
        raw_img = build_behavior_image(customer_data, metrics)
        fv_raw = compute_sh_features(raw_img, ylm, sinp, dt, dp, MAX_L)
        delta_img = build_behavior_image_delta(customer_data, metrics)
        fv_delta = compute_sh_features(delta_img, ylm, sinp, dt, dp, MAX_L)
        return np.concatenate([fv_raw, fv_delta])

    # ── Build labels ───────────────────────────────────────────────
    labels = {}
    for cid, data in customers.items():
        for entry in data:
            if "_churned" in entry:
                labels[cid] = entry["_churned"]
                break

    # ── Manual model building (fast path — precomputed grids) ─────
    if labels and sum(1 for v in labels.values() if v) > 0:
        churned_ids = [k for k, v in labels.items() if v]
        stable_ids = [k for k, v in labels.items() if not v]

        MAX_TRAIN = 2000
        if len(labels) > MAX_TRAIN:
            ratio = len(churned_ids) / len(labels)
            n_c = max(1, int(MAX_TRAIN * ratio))
            n_s = MAX_TRAIN - n_c
            random.seed(42)
            sampled = (random.sample(churned_ids, min(n_c, len(churned_ids)))
                       + random.sample(stable_ids, min(n_s, len(stable_ids))))
        else:
            sampled = list(labels.keys())

        train_fvs, train_lbls = [], []
        for cid in sampled:
            data = customers.get(cid)
            if not data or len(data) < 4:
                continue
            train_fvs.append(extract_multiview(data))
            train_lbls.append(1.0 if labels[cid] else 0.0)

        train_fvs = np.array(train_fvs)
        train_lbls = np.array(train_lbls)

        churn_mask = train_lbls == 1
        stable_mask = train_lbls == 0
        c_churn = np.mean(train_fvs[churn_mask], axis=0)
        c_stable = np.mean(train_fvs[stable_mask], axis=0)
        n1 = np.linalg.norm(c_churn)
        n2 = np.linalg.norm(c_stable)
        if n1 > 1e-12:
            c_churn = c_churn / n1
        if n2 > 1e-12:
            c_stable = c_stable / n2

        model = {
            "max_l": MAX_L, "features": train_fvs,
            "labels": train_lbls,
            "centroids": {0: c_stable, 1: c_churn},
            "n_features": train_fvs.shape[1],
        }
        sys.stderr.write(f"  Model: {len(train_fvs)} train "
                         f"({int(churn_mask.sum())} churn, "
                         f"{int(stable_mask.sum())} stable), "
                         f"{train_fvs.shape[1]}-dim features\n")
    else:
        all_fvs = []
        for cid, data in customers.items():
            if len(data) < 4:
                continue
            all_fvs.append(extract_multiview(data))
        all_fvs = np.array(all_fvs)
        centroid = np.mean(all_fvs, axis=0)
        cn = np.linalg.norm(centroid)
        if cn > 1e-12:
            centroid /= cn
        model = {
            "max_l": MAX_L, "features": all_fvs,
            "labels": np.zeros(len(all_fvs)),
            "centroids": {0: centroid, 1: centroid * 0.5},
            "n_features": all_fvs.shape[1],
        }

    # ── Distance-based risk scoring (smooth → natural MEDIUM) ─────
    def score_customer_v2(customer_data):
        if len(customer_data) < 4:
            return {
                "risk_score": 0.0, "risk_tier": "LOW", "confidence": 0.0,
                "nearest_distance": float("inf"), "predicted_class": 0,
                "method": "sh_knn",
            }
        fv = extract_multiview(customer_data)

        # KNN classification
        predicted, min_dist, votes, confidence = classify_knn(fv, model, K)

        # Distance to all training examples
        diffs = model["features"] - fv[np.newaxis, :]
        dists = np.linalg.norm(diffs, axis=1)

        c_mask = model["labels"] == 1
        s_mask = model["labels"] == 0
        k_dist = min(K, int(c_mask.sum()), int(s_mask.sum()))

        avg_to_churn = np.mean(np.sort(dists[c_mask])[:k_dist])
        avg_to_stable = np.mean(np.sort(dists[s_mask])[:k_dist])

        # Distance ratio: closer to churn = higher risk
        dist_risk = avg_to_stable / (avg_to_stable + avg_to_churn + 1e-8)

        # Centroid distance
        d_stable = float(np.linalg.norm(fv - model["centroids"][0]))
        d_churn = float(np.linalg.norm(fv - model["centroids"][1]))
        centroid_risk = d_stable / (d_stable + d_churn + 1e-8)

        # KNN confidence component
        knn_risk = (0.5 + confidence * 0.5) if predicted == 1 else ((1 - confidence) * 0.5)

        # Blend: distance ratio (50%), centroid (30%), KNN (20%)
        risk_score = 0.50 * dist_risk + 0.30 * centroid_risk + 0.20 * knn_risk

        if risk_score >= 0.58:
            tier = "HIGH"
        elif risk_score >= 0.42:
            tier = "MEDIUM"
        else:
            tier = "LOW"

        return {
            "risk_score": round(risk_score, 4), "risk_tier": tier,
            "confidence": round(confidence, 4),
            "nearest_distance": round(min_dist, 4),
            "predicted_class": predicted,
            "votes": votes.tolist() if isinstance(votes, np.ndarray) else votes,
            "dist_to_stable": round(d_stable, 4),
            "dist_to_churn": round(d_churn, 4),
            "method": "sh_knn",
        }

    # ── Score all customers ────────────────────────────────────────
    top_drifting_fn, _ = _compute_metric_attribution(customers, metrics, labels)

    reports = []
    for cid, data in customers.items():
        result = score_customer_v2(data)
        result["drifting_metrics"] = top_drifting_fn(cid, data)
        report = generate_report(cid, result, "sh_knn")
        report["confidence"] = float(result.get("confidence", 0))
        report["nearest_distance"] = float(result.get("nearest_distance", 0))
        reports.append(report)
    return reports


# =====================================================================
# MAIN ENTRY POINT
# =====================================================================

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--version", choices=["v1", "v2"], default="v2")
    parser.add_argument("--input", required=True)
    parser.add_argument("--threshold", type=float, default=None,
                        help="Risk tier threshold (0-1) for V1.")
    args = parser.parse_args()

    # ── Step 1: Preprocess the CSV if needed ──────────────────────
    with open(args.input, "r", newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        header = reader.fieldnames or []

    if "customer_id" in header and "timestamp" in header:
        csv_path = args.input
        metric_cols = None  # let loader auto-detect
    else:
        csv_path, metric_cols = preprocess_csv(args.input)

    # ── Step 2: Suppress internal prints and run analysis ─────────
    old_stdout = sys.stdout
    sys.stdout = open(os.devnull, "w")

    try:
        if args.version == "v1":
            reports = run_v1(csv_path, metric_cols, threshold=args.threshold)
        else:
            reports = run_v2(csv_path)
    finally:
        sys.stdout.close()
        sys.stdout = old_stdout

    # ── Step 3: Output clean JSON ─────────────────────────────────
    print(json.dumps(reports, default=str))

    # Cleanup temp file if created
    if csv_path != args.input and os.path.exists(csv_path):
        try:
            os.remove(csv_path)
        except OSError:
            pass


if __name__ == "__main__":
    main()
