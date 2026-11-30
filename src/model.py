"""Advanced part: does knowing the weather predict daily PM2.5 better than the calendar alone?

Target   : daily mean PM2.5 (measured hours only) at the US Embassy monitor.
Baseline : median PM2.5 of the same calendar month in the training data ("seasonal baseline").
Model    : gradient boosting (HistGradientBoostingRegressor, Poisson loss = it models the mean on the
           original scale, so no log back-transform bias) on daily weather + previous-day weather + calendar.
Protocol : time-based folds, never random.
  1. validation fold (Oct 2023 - Sep 2024): compare a few model options and pick one;
  2. test fold (Oct 2024 - Nov 2025): evaluate the chosen option ONCE;
  3. uncertainty of the improvement: moving-block bootstrap over 7-day blocks (smog episodes last days).
Out: reports/model_metrics.csv, reports/model_selection.md, reports/feature_importance.csv,
     data/processed/model_predictions.csv, models/daily_gbm.joblib
"""
import json

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.inspection import permutation_importance

import config as C

BLH = ["blh_mean", "blh_min", "blh_mean_prev"]
FEATURES = ["temp_mean", "temp_min", "temp_max", "wind_mean", "humidity_mean", "precip_sum", "snow_sum",
            "blh_mean", "blh_min", "temp_mean_prev", "wind_mean_prev", "blh_mean_prev", "precip_sum_prev",
            "dow", "doy_sin", "doy_cos"]
# options compared on the validation fold only
OPTIONS = {
    "all history":            {"years": None, "features": FEATURES},
    "last 2 years":           {"years": 2, "features": FEATURES},
    "all history, no BLH":    {"years": None, "features": [f for f in FEATURES if f not in BLH]},
    "last 2 years, no BLH":   {"years": 2, "features": [f for f in FEATURES if f not in BLH]},
}
RNG = np.random.default_rng(0)


def load():
    d = pd.read_csv(C.PROCESSED / "dashboard_daily.csv", parse_dates=["date_local"])
    d = d[d.location_id == C.STATIONS[0]].dropna(subset=["pm25", "temp_mean"]).sort_values("date_local")
    doy = d.date_local.dt.day_of_year
    d["doy_sin"], d["doy_cos"] = np.sin(2 * np.pi * doy / 365.25), np.cos(2 * np.pi * doy / 365.25)
    return d.reset_index(drop=True)


def new_model():
    return HistGradientBoostingRegressor(loss="poisson", max_iter=300, learning_rate=0.05, max_leaf_nodes=15,
                                         min_samples_leaf=20, l2_regularization=1.0, random_state=0)


def train_rows(d, start, years):
    tr = d[d.date_local < pd.Timestamp(start)]
    if years:
        tr = tr[tr.date_local >= pd.Timestamp(start) - pd.DateOffset(years=years)]
    return tr


def seasonal_baseline(train, test):
    by_month = train.groupby("month").pm25.median()
    return test.month.map(by_month).fillna(train.pm25.median()).to_numpy()


def scores(t, pred_col):
    e = t[pred_col] - t.pm25
    h = t.heating.astype(bool)
    return {"days": len(t), "mae": e.abs().mean(), "mae_heating": e[h].abs().mean(),
            "mae_off": e[~h].abs().mean(), "bias": e.mean(),
            "who_accuracy": ((t[pred_col] > C.WHO_24H) == (t.pm25 > C.WHO_24H)).mean()}


def block_bootstrap_gain(t, block=7, reps=2000):
    """95% CI for mean(|baseline error| - |model error|), resampling 7-day blocks (circular)."""
    g = ((t.baseline - t.pm25).abs() - (t.model - t.pm25).abs()).to_numpy()
    n = len(g)
    k = int(np.ceil(n / block))
    stats = []
    for _ in range(reps):
        starts = RNG.integers(0, n, k)
        idx = (starts[:, None] + np.arange(block)[None, :]).ravel() % n
        stats.append(g[idx[:n]].mean())
    return g.mean(), *np.percentile(stats, [2.5, 97.5])


def run_fold(d, start, end, opt):
    tr = train_rows(d, start, opt["years"])
    te = d[(d.date_local >= pd.Timestamp(start)) & (d.date_local <= pd.Timestamp(end))].copy()
    m = new_model().fit(tr[opt["features"]], tr.pm25)
    te["model"] = m.predict(te[opt["features"]])
    te["baseline"] = seasonal_baseline(tr, te)
    return m, tr, te


def main():
    d = load()
    rows, preds = [], []

    # 1. validation: choose the option
    for name, opt in OPTIONS.items():
        _, tr, te = run_fold(d, C.VALID_START, C.VALID_END, opt)
        rows.append({"fold": "validation", "option": name, "model": "seasonal baseline", "train_days": len(tr),
                     **scores(te, "baseline")})
        rows.append({"fold": "validation", "option": name, "model": "gradient boosting", "train_days": len(tr),
                     **scores(te, "model")})
    val = pd.DataFrame(rows)
    gb = val[val.model == "gradient boosting"].set_index("option")
    chosen = gb.mae.idxmin()
    opt = OPTIONS[chosen]
    print(f"chosen on validation: {chosen}")

    # 2. test fold, chosen option, evaluated once
    m, tr, te = run_fold(d, C.TEST_START, C.TEST_END, opt)
    for model, col in [("seasonal baseline", "baseline"), ("gradient boosting", "model")]:
        rows.append({"fold": "test", "option": chosen, "model": model, "train_days": len(tr), **scores(te, col)})
    gain, lo, hi = block_bootstrap_gain(te)
    monthly = te.assign(ym=te.date_local.dt.strftime("%Y-%m")).groupby("ym").apply(
        lambda x: pd.Series({"mae_baseline": (x.baseline - x.pm25).abs().mean(),
                             "mae_model": (x.model - x.pm25).abs().mean(), "days": len(x)}), include_groups=False)
    wins = int((monthly.mae_model < monthly.mae_baseline).sum())

    imp = permutation_importance(m, te[opt["features"]], te.pm25, n_repeats=20, random_state=0,
                                 scoring="neg_mean_absolute_error")
    fi = pd.DataFrame({"feature": opt["features"], "mae_increase": imp.importances_mean,
                       "std": imp.importances_std}).sort_values("mae_increase", ascending=False)

    # validation predictions of the chosen option too (for charts)
    _, _, va = run_fold(d, C.VALID_START, C.VALID_END, opt)
    for fold, t in [("validation", va), ("test", te)]:
        preds.append(t[["date_local", "pm25", "baseline", "model", "heating", "season"]].assign(fold=fold))

    # 3. final model for the app: chosen option, trained on all data up to the snapshot end
    final_tr = train_rows(d, pd.Timestamp(C.END) + pd.Timedelta(days=1), opt["years"])
    final = new_model().fit(final_tr[opt["features"]], final_tr.pm25)
    joblib.dump({"model": final, "features": opt["features"], "option": chosen,
                 "trained": f"{final_tr.date_local.min():%Y-%m-%d}..{final_tr.date_local.max():%Y-%m-%d}"},
                C.MODELS / "daily_gbm.joblib")

    res = pd.DataFrame(rows).round(3)
    res.to_csv(C.REPORTS / "model_metrics.csv", index=False)
    fi.round(3).to_csv(C.REPORTS / "feature_importance.csv", index=False)
    pr = pd.concat(preds)
    pr[["pm25", "baseline", "model"]] = pr[["pm25", "baseline", "model"]].round(2)
    pr.to_csv(C.PROCESSED / "model_predictions.csv", index=False)
    summary = {"chosen_option": chosen, "test_gain_mae": round(gain, 2), "test_gain_ci95": [round(lo, 2), round(hi, 2)],
               "test_months_model_better": f"{wins}/{len(monthly)}"}
    (C.REPORTS / "model_summary.json").write_text(json.dumps(summary, indent=2))

    md = ["# Model: daily PM2.5 from weather vs seasonal baseline", "", "Generated by `src/model.py`.", "",
          "## Validation fold (options compared here)", "", "```", val.round(2).to_string(index=False), "```", "",
          f"Chosen option (lowest validation MAE): **{chosen}**", "",
          "## Test fold (evaluated once)", "", "```", res[res.fold == "test"].round(2).to_string(index=False), "```", "",
          f"Mean MAE gain (baseline - model): **{gain:.2f} µg/m³**, 95% block-bootstrap CI {lo:.2f} to {hi:.2f}.",
          f"Model better in {wins} of {len(monthly)} test months.", "",
          "```", monthly.round(1).to_string(), "```", "",
          "## Permutation importance (test fold)", "", "```", fi.round(2).to_string(index=False), "```"]
    (C.REPORTS / "model_selection.md").write_text("\n".join(md))
    print("\n".join(md[4:]))


if __name__ == "__main__":
    main()
