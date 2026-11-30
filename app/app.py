"""Almaty Air — interactive companion to the report.  Run:  streamlit run app/app.py"""
import json
import sys
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import config as C  # noqa: E402

st.set_page_config(page_title="Almaty Air · smog, seasons and weather", page_icon="🌫️", layout="wide")

BANDS = [(15, "≤15 · WHO ok", "#3fb27f"), (35, "15–35", "#e6b84a"), (55, "35–55", "#ec8b3a"),
         (150, "55–150", "#d9483b"), (1e9, ">150", "#8e2c6b")]
INK, MUTED, GRID = "#e8e6e3", "#9aa0a6", "rgba(255,255,255,0.07)"

st.markdown("""
<style>
.block-container {padding-top: 1.6rem; max-width: 1400px;}
.kpi {background: linear-gradient(160deg,#1d2230,#151922); border:1px solid #2a3040; border-radius:14px; padding:14px 18px;}
.kpi .v {font-size:2.0rem; font-weight:700; color:#fff; line-height:1.1}
.kpi .l {font-size:.8rem; color:#9aa0a6; text-transform:uppercase; letter-spacing:.06em}
.kpi .s {font-size:.8rem; color:#c9cdd2}
.note {border-left:3px solid #e6b84a; padding:6px 12px; color:#c9cdd2; background:#1a1d24; border-radius:4px;}
</style>""", unsafe_allow_html=True)


def band(v):
    for hi, name, color in BANDS:
        if v <= hi:
            return name, color
    return BANDS[-1][1], BANDS[-1][2]


def style(fig, h=380):
    fig.update_layout(template="plotly_dark", height=h, margin=dict(l=10, r=10, t=50, b=10),
                      paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                      font=dict(color=INK), legend=dict(orientation="h", y=1.08, x=0))
    fig.update_xaxes(gridcolor=GRID)
    fig.update_yaxes(gridcolor=GRID)
    return fig


def kpi(col, label, value, sub=""):
    col.markdown(f'<div class="kpi"><div class="l">{label}</div><div class="v">{value}</div>'
                 f'<div class="s">{sub}</div></div>', unsafe_allow_html=True)


def note(where, text):
    where.markdown(f'<div class="note">{text}</div>', unsafe_allow_html=True)


@st.cache_data
def load():
    P, R = C.PROCESSED, C.REPORTS
    out = {"hourly": pd.read_csv(P / "analysis_hourly.csv", parse_dates=["date_local"]),
           "daily": pd.read_csv(P / "dashboard_daily.csv", parse_dates=["date_local"]),
           "seasons": pd.read_csv(P / "seasons.csv"),
           "weather": pd.read_csv(P / "daily_weather.csv", parse_dates=["date_local"]),
           "events": pd.read_csv(C.EXTERNAL / "events.csv", parse_dates=["date"])}
    for name, f in [("pred", P / "model_predictions.csv"), ("metrics", R / "model_metrics.csv"),
                    ("imp", R / "feature_importance.csv"), ("log", R / "cleaning_log.csv")]:
        out[name] = pd.read_csv(f) if f.exists() else None
    s = R / "model_summary.json"
    out["summary"] = json.loads(s.read_text()) if s.exists() else None
    return out


@st.cache_resource
def load_model():
    f = C.MODELS / "daily_gbm.joblib"
    return joblib.load(f) if f.exists() else None


try:
    D = load()
except FileNotFoundError:
    st.error("No processed data yet. Run `./run_all.sh` first.")
    st.stop()
hourly, daily, events = D["hourly"], D["daily"], D["events"]

# ---------------- sidebar ----------------
st.sidebar.title("🌫️ Almaty Air")
dmin, dmax = daily.date_local.min().date(), daily.date_local.max().date()
rng = st.sidebar.slider("Period", dmin, dmax, (dmin, dmax), format="YYYY-MM")
only_heat = st.sidebar.toggle("Heating season only", value=False)
st.sidebar.caption("One monitor: US Embassy Almaty (OpenAQ 8876, AirNow, public domain). "
                   "Weather: ERA5 via Open-Meteo. Daily means use ≥18 measured hours. WHO 24-h guideline: 15 µg/m³.")

lo_, hi_ = pd.Timestamp(rng[0]), pd.Timestamp(rng[1])
d = daily[daily.date_local.between(lo_, hi_)]
h = hourly[hourly.date_local.between(lo_, hi_)]
if only_heat:
    d, h = d[d.heating.astype(bool)], h[h.heating.astype(bool)]
dv = d.dropna(subset=["pm25"])
hv = h[h.flag == "ok"]
if dv.empty:
    st.warning("No data for this selection.")
    st.stop()

# ---------------- header + KPIs ----------------
st.title("Almaty's smog is a heating-season problem — and colder days are the smoggy ones")
st.caption("How do the heating season and the weather drive PM2.5 in central Almaty (2020–2025)? · CSS 330 final project")

worst = dv.loc[dv.pm25.idxmax()]
c = st.columns(5)
kpi(c[0], "Median daily PM2.5", f"{dv.pm25.median():.0f}", "µg/m³")
kpi(c[1], "Days above WHO", f"{(dv.pm25 > C.WHO_24H).mean():.0%}", f"of {len(dv):,} days with a daily mean")
kpi(c[2], "Worst day", f"{worst.pm25:.0f}", f"{worst.date_local:%d %b %Y}")
heat_m = dv[dv.heating.astype(bool)].pm25.median()
off_m = dv[~dv.heating.astype(bool)].pm25.median()
kpi(c[3], "Heating vs off-season", f"×{heat_m / off_m:.1f}" if not only_heat and off_m else "—",
    f"{heat_m:.0f} vs {off_m:.0f} µg/m³" if not only_heat else "turn off the filter")
kpi(c[4], "Hours measured", f"{(h.flag == 'ok').mean():.0%}", "of all hours in the period")
st.write("")

tabs = st.tabs(["📈 Timeline", "🌡️ Weather", "❄️ Seasons", "🤖 Model", "🧹 Data quality"])

# ---------------- timeline ----------------
with tabs[0]:
    city = dv.set_index("date_local").pm25
    city = city.reindex(pd.date_range(city.index.min(), city.index.max(), freq="D"))  # gaps stay empty
    cdf = pd.DataFrame({"date": city.index, "pm25": city.values, "roll": city.rolling(30, min_periods=10).mean().values})
    cdf["color"] = [band(v)[1] if pd.notna(v) else "rgba(0,0,0,0)" for v in cdf.pm25]

    mode = st.radio("Mode", ["🔍 Explore", "▶ Play through time"], horizontal=True, label_visibility="collapsed")
    if mode.startswith("🔍"):
        fig = go.Figure([go.Bar(x=cdf.date, y=cdf.pm25, marker_color=cdf.color, name="daily mean",
                                hovertemplate="%{x|%d %b %Y}<br>%{y:.0f} µg/m³<extra></extra>"),
                         go.Scatter(x=cdf.date, y=cdf.roll, line=dict(color="#fff", width=2), name="30-day mean",
                                    connectgaps=False, hoverinfo="skip")])
        fig.update_xaxes(rangeslider=dict(visible=True, thickness=0.07, bgcolor="#171b24"),
                         rangeselector=dict(bgcolor="#1d2230", activecolor="#ec8b3a", y=1.12, x=0.55, buttons=[
                             dict(count=1, step="month", stepmode="backward", label="1M"),
                             dict(count=6, step="month", stepmode="backward", label="6M"),
                             dict(count=1, step="year", stepmode="backward", label="1Y"),
                             dict(step="all", label="All")]))
        height = 520
    else:
        wk = city.resample("W").mean()
        wdf = pd.DataFrame({"date": wk.index, "pm25": wk.values})
        wdf["color"] = [band(v)[1] if pd.notna(v) else "rgba(0,0,0,0)" for v in wdf.pm25]
        ytop = float(np.nanmax([wdf.pm25.max(), cdf.roll.max()])) * 1.2
        frames = []
        for m in pd.date_range(cdf.date.min(), cdf.date.max() + pd.offsets.MonthEnd(0), freq="ME"):
            mm = cdf[(cdf.date > m - pd.offsets.MonthBegin(1)) & (cdf.date <= m)].pm25.mean()
            txt = (f"<b>{m:%B %Y}</b> · monthly mean {mm:.0f} µg/m³" if pd.notna(mm)
                   else f"<b>{m:%B %Y}</b> · no data (monitor offline)")
            w_, c_ = wdf[wdf.date <= m], cdf[cdf.date <= m]
            frames.append(go.Frame(name=f"{m:%Y-%m}", data=[
                go.Scatter(x=w_.date, y=w_.pm25, mode="markers", marker=dict(color=w_.color, size=7), name="weekly mean"),
                go.Scatter(x=c_.date, y=c_.roll, line=dict(color="#fff", width=2), name="30-day mean",
                           connectgaps=False, hoverinfo="skip"),
                go.Scatter(x=[cdf.date.min()], y=[ytop * 0.95], mode="text", text=[txt], textposition="middle right",
                           textfont=dict(size=17, color=INK), showlegend=False, hoverinfo="skip")]))
        fig = go.Figure(data=frames[0].data, frames=frames)
        fig.update_layout(
            xaxis=dict(range=[cdf.date.min() - pd.Timedelta(days=10), cdf.date.max() + pd.Timedelta(days=10)]),
            yaxis=dict(range=[0, ytop]),
            updatemenus=[dict(type="buttons", direction="left", x=0, y=-0.12, xanchor="left", showactive=False,
                              bgcolor="#1d2230", font=dict(color=INK), buttons=[
                dict(label="▶ Play", method="animate", args=[None, dict(frame=dict(duration=120, redraw=False),
                     transition=dict(duration=0), fromcurrent=True, mode="immediate")]),
                dict(label="⏸ Pause", method="animate", args=[[None], dict(frame=dict(duration=0, redraw=False),
                     mode="immediate")])])],
            sliders=[dict(active=0, x=0.14, y=-0.08, len=0.86, currentvalue=dict(visible=False),
                          font=dict(color=MUTED, size=9), pad=dict(t=10),
                          steps=[dict(label=f.name if f.name.endswith("01") else "", method="animate",
                                      args=[[f.name], dict(frame=dict(duration=0, redraw=False), mode="immediate")])
                                 for f in frames])])
        height = 560
    fig.add_hline(y=C.WHO_24H, line=dict(color="#3fb27f", dash="dot"), annotation_text="WHO 15 (daily)")
    for _, e in events.iterrows():
        if cdf.date.min() <= e.date <= cdf.date.max():
            fig.add_vline(x=e.date, line=dict(color=MUTED, dash="dash"))
            fig.add_annotation(x=e.date, y=1, yref="paper", text=e.event[:40], showarrow=False, textangle=-90,
                               xanchor="right", yanchor="top", font=dict(size=10, color=MUTED))
    st.plotly_chart(style(fig, height).update_layout(yaxis_title="PM2.5, µg/m³", bargap=0), use_container_width=True)
    note(st, "Empty stretches are real gaps: the monitor was offline (e.g. May–Sep 2022). Days with fewer than 18 "
             "measured hours have no daily mean and are left blank, not counted as clean.")

# ---------------- weather ----------------
with tabs[1]:
    hd = dv[dv.heating.astype(bool)]
    a, b = st.columns([3, 2])
    x = a.selectbox("Weather factor (daily, heating season)",
                    ["temp_mean", "blh_mean", "precip_sum", "humidity_mean", "wind_mean"],
                    format_func={"temp_mean": "temperature, °C", "blh_mean": "mixing height, m",
                                 "precip_sum": "precipitation, mm", "humidity_mean": "humidity, %",
                                 "wind_mean": "wind, km/h"}.get)
    fig = px.scatter(hd, x=x, y="pm25", color=hd.season, opacity=.6,
                     labels={"pm25": "daily PM2.5, µg/m³", "color": "season"}, title="Each dot is one day")
    a.plotly_chart(style(fig, 440), use_container_width=True)
    names = {"temp_mean": "temperature", "blh_mean": "mixing height", "precip_sum": "precipitation",
             "humidity_mean": "humidity", "wind_mean": "wind"}
    cr = hd[["pm25"] + list(names)].corr(method="spearman")["pm25"].drop("pm25").rename(index=names).sort_values()
    fig = px.bar(x=cr.values, y=cr.index, orientation="h", title="Spearman correlation with daily PM2.5",
                 labels={"x": "ρ", "y": ""}, color=cr.values, color_continuous_scale="RdBu_r", range_color=[-.7, .7])
    b.plotly_chart(style(fig, 300).update_coloraxes(showscale=False), use_container_width=True)
    note(b, "Colder days and a shallow mixing layer go with more smog. Correlation is not cause, and wind is "
            "a warning: its raw correlation is positive but disappears once temperature is held fixed "
            "(regression in notebook 02).")
    pv = hv.pivot_table(index="hour", columns="month", values="pm25", aggfunc="median")
    fig = px.imshow(pv, color_continuous_scale="Inferno_r", aspect="auto",
                    labels=dict(x="Month", y="Hour (local, as published)", color="µg/m³"),
                    title="Median hourly PM2.5 — hour × month")
    st.plotly_chart(style(fig, 420), use_container_width=True)
    note(st, "The hour-of-day pattern is shown for completeness only: the timing of the published timestamps is "
             "uncertain (notebook 01), so we make no recommendations about specific hours.")

# ---------------- seasons ----------------
with tabs[2]:
    s = D["seasons"].copy()
    s["status"] = np.where(~s.finished, "season not finished", np.where(s.coverage < 0.6, "< 60 % of hours measured",
                                                                        "well measured"))
    fig = px.bar(s, x="season", y="median_pm25", color="status", text=s.coverage.map("{:.0%} measured".format),
                 color_discrete_map={"well measured": "#d9483b", "< 60 % of hours measured": "#555b66",
                                     "season not finished": "#3a3f4b"},
                 title="Median PM2.5 per heating season (15 Oct – 15 Apr)", labels={"median_pm25": "µg/m³", "status": ""})
    st.plotly_chart(style(fig, 420), use_container_width=True)
    mon = dv.assign(year=dv.date_local.dt.year, month=dv.date_local.dt.month) \
            .pivot_table(index="year", columns="month", values="pm25", aggfunc="median")
    fig = px.imshow(mon.round(0), text_auto=True, color_continuous_scale="Inferno_r", aspect="auto",
                    title="Median daily PM2.5, year × month (blank = not enough measured days)", labels=dict(color="µg/m³"))
    st.plotly_chart(style(fig, 360), use_container_width=True)
    note(st, "Only 2023/24 and 2024/25 are well measured, and the later winter is not cleaner. Earlier seasons are "
             "patchy, so the data do not support a trend claim in either direction.")

# ---------------- model ----------------
with tabs[3]:
    pr, mt, imp, sm = D["pred"], D["metrics"], D["imp"], D["summary"]
    if pr is None or mt is None:
        st.info("Run `python src/model.py`.")
    else:
        t = mt[mt.fold == "test"].set_index("model")
        a, b, c3, d4 = st.columns(4)
        kpi(a, "Daily error, model", f"{t.loc['gradient boosting', 'mae']:.1f}",
            f"seasonal baseline {t.loc['seasonal baseline', 'mae']:.1f} µg/m³")
        kpi(b, "Heating-season error", f"{t.loc['gradient boosting', 'mae_heating']:.1f}",
            f"baseline {t.loc['seasonal baseline', 'mae_heating']:.1f} µg/m³")
        kpi(c3, "Gain, 95% interval", f"{sm['test_gain_mae']:+.1f}",
            f"{sm['test_gain_ci95'][0]:+.1f} … {sm['test_gain_ci95'][1]:+.1f} µg/m³ (7-day blocks)")
        kpi(d4, "Months model better", sm["test_months_model_better"], "test period Oct 2024 – Nov 2025")
        st.write("")
        tp = pr[pr.fold == "test"].copy()
        tp["date_local"] = pd.to_datetime(tp.date_local)
        fig = go.Figure()
        fig.add_scatter(x=tp.date_local, y=tp.pm25, name="measured", line=dict(color="#e8e6e3", width=1.6))
        fig.add_scatter(x=tp.date_local, y=tp.model, name="model (weather)", line=dict(color="#ec8b3a", width=2))
        fig.add_scatter(x=tp.date_local, y=tp.baseline, name="seasonal baseline", line=dict(color="#7cc4ff", width=1.4, dash="dot"))
        fig.add_hline(y=C.WHO_24H, line=dict(color="#3fb27f", dash="dot"))
        st.plotly_chart(style(fig, 420).update_layout(
            title="Test period — never used for training or for choosing the model", yaxis_title="daily PM2.5, µg/m³"),
            use_container_width=True)
        note(st, "The model is better in most months, but the 95% interval of the gain includes zero: with ~13 months "
                 "of test data the improvement is modest and not statistically conclusive.")
        a, b = st.columns(2)
        if imp is not None:
            ii = imp.sort_values("mae_increase")
            fig = px.bar(ii, x="mae_increase", y="feature", orientation="h", error_x="std",
                         title="What the model relies on (permutation importance, test)",
                         labels={"mae_increase": "MAE increase when shuffled, µg/m³", "feature": ""},
                         color_discrete_sequence=["#ec8b3a"])
            a.plotly_chart(style(fig, 460), use_container_width=True)
        mdl = load_model()
        with b:
            st.subheader("What if? Expected PM2.5 for a day's weather")
            if mdl is None:
                st.info("Run `python src/model.py` to train the model.")
            else:
                month = st.select_slider("Month", options=list(range(1, 13)), value=1,
                                         format_func=lambda m: pd.Timestamp(2025, m, 1).strftime("%B"))
                tmean = st.slider("Mean temperature today, °C", -25, 35, -5)
                tprev = st.slider("Mean temperature yesterday, °C", -25, 35, -5)
                wind = st.slider("Mean wind, km/h", 1, 15, 5)
                prec = st.slider("Precipitation today, mm", 0, 20, 0)
                ref = D["weather"]
                same = ref[ref.date_local.dt.month == month]
                doy = pd.Timestamp(2025, month, 15).day_of_year
                row = {"temp_mean": tmean, "temp_min": tmean - (same.temp_mean - same.temp_min).median(),
                       "temp_max": tmean + (same.temp_max - same.temp_mean).median(), "wind_mean": wind,
                       "humidity_mean": same.humidity_mean.median(), "precip_sum": prec, "snow_sum": 0.0,
                       "temp_mean_prev": tprev, "wind_mean_prev": wind, "precip_sum_prev": 0.0, "dow": 2,
                       "doy_sin": np.sin(2 * np.pi * doy / 365.25), "doy_cos": np.cos(2 * np.pi * doy / 365.25),
                       "blh_mean": np.nan, "blh_min": np.nan, "blh_mean_prev": np.nan}
                X = pd.DataFrame([{f: row[f] for f in mdl["features"]}])
                yhat = float(mdl["model"].predict(X)[0])
                name, color = band(yhat)
                st.markdown(f'<div class="kpi" style="border-color:{color}"><div class="l">expected daily PM2.5</div>'
                            f'<div class="v" style="color:{color}">{yhat:.0f} µg/m³</div><div class="s">{name} · '
                            f'model trained {mdl["trained"]}</div></div>', unsafe_allow_html=True)
                st.caption("Humidity and min/max temperature are filled with typical values for the month. "
                           f"Average error on unseen days: {t.loc['gradient boosting', 'mae']:.0f} µg/m³ overall, "
                           f"{t.loc['gradient boosting', 'mae_heating']:.0f} µg/m³ in the heating season. "
                           "This is an estimate from weather, not a forecast.")

# ---------------- data quality ----------------
with tabs[4]:
    a, b = st.columns([2, 3])
    fl = h.flag.value_counts()
    fig = px.pie(values=fl.values, names=fl.index, hole=0.55, title="Hours by cleaning flag", color=fl.index,
                 color_discrete_map={"ok": "#3fb27f", "missing": "#555b66", "interpolated": "#e6b84a",
                                     "removed_spike": "#d9483b", "removed_stuck": "#8e2c6b"})
    a.plotly_chart(style(fig, 360), use_container_width=True)
    covm = h.assign(y=h.date_local.dt.year, m=h.date_local.dt.month, ok=h.flag == "ok") \
            .pivot_table(index="y", columns="m", values="ok", aggfunc="mean")
    fig = px.imshow(covm, color_continuous_scale=["#1b1e26", "#3fb27f"], zmin=0, zmax=1, text_auto=".0%",
                    aspect="auto", title="Share of hours actually measured", labels=dict(color=""))
    b.plotly_chart(style(fig, 360), use_container_width=True)
    if D["log"] is not None:
        st.subheader("Cleaning log")
        st.dataframe(D["log"], hide_index=True, use_container_width=True)
