import base64
import glob
import html
import os
import textwrap

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from ask_the_data import render_ask_the_data

# ───────────────────────── Paths ─────────────────────────
BASE = r"C:\NYC 311 Service Request"
MODEL_DIR = os.path.join(BASE, "Python", "Modeled_Tables")
BG_PATH = os.path.join(BASE, "Python", "Picture2.jpg")      # hero banner image
APP_BG_PATH = os.path.join(BASE, "Python", "bg.jpg")       # full-page background image

SAMPLE_ROWS = 100_000      # Fast mode sample size
DEFAULT_VIEW_H = 940       # usable browser height in px (adjust from the sidebar slider)

st.set_page_config(page_title="NYC 311 Dashboard", layout="wide",
                   initial_sidebar_state="collapsed")

DAY_ORDER = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]

# Time-of-day periods, based on the hour the request was CREATED (0-23).
# One definition used everywhere (classification in load(), chart labels, notes):
#   Morning   05:00-11:59   Afternoon 12:00-16:59
#   Evening   17:00-20:59   Night     21:00-04:59  (wraps past midnight)
PART_BOUNDS = {"Morning": (5, 11), "Afternoon": (12, 16), "Evening": (17, 20)}
PART_ORDER = ["Morning (5–11)", "Afternoon (12–16)", "Evening (17–20)", "Night (21–4)"]  # chronological
PART_RANGE = {"Morning (5–11)": "05:00–11:59", "Afternoon (12–16)": "12:00–16:59",
              "Evening (17–20)": "17:00–20:59", "Night (21–4)": "21:00–04:59"}
PART_DEF_TEXT = " · ".join(f"{p.split(' (')[0]} {PART_RANGE[p]}" for p in PART_ORDER)

H = 220          # current chart height – set per page in the app section at the bottom
EXCL0 = False    # set from the sidebar: drop 00:00 timestamps in the Time Patterns page
BOROUGH_JUNK = ["Unknown", "Unspecified"]

# ───────────────────────── Theme (orange palette) ─────────────────────────
# theme surfaces (Abyssal Anchorfish Blue / Blue Fantastic)
# theme surfaces (Abyssal Anchorfish Blue / Blue Fantastic) 
BG, CARD = "#1B2632", "#2C3B4D"

C1, C2, C3, C4, C5 =  "#A35139", "#D4825A" , "#FFB162", "#C9C1B1", "#EEE9DF"
ORANGE, PINK, PURPLE = C1, C2, C3      # legacy names
SEQ = ["#A35139", "#D4825A","#FFB162",  "#EEE9DF", "#C9C1B1"]
SCALE = ["#EEE9DF", "#FFB162","#E1691E" , "#A35139"]
MAP_SCALE = ["#A35139", "#D4825A","#FFB162",  "#EEE9DF", "#C9C1B1"]
STATUS_MAP = {"Closed": "#C9C1B1", "Open": "#FFB162", "Pending": "#D4825A",
              "Assigned": "#A35139", "Started": "#EEE9DF", "In Progress": "#8a96ab"}
SERIF = "Playfair Display, Georgia, serif"

# categorical palette (rank 1 = primary colour). Used for location types and resolution
# categories so the same category keeps the same colour in every chart of a page.
# same family as pages 1-2 (SEQ)
CAT_PALETTE = [ "#A35139", "#D4825A","#FFB162", "#C9C1B1", "#EEE9DF"]
# pie palette: biggest slice = darkest, then lighter with rank
PIE_SEQ = ["#A35139", "#E1691E", "#FFB162", "#C9C1B1", "#EEE9DF", "#F7F3EC"]
OTHER_COLOR = "#8a96ab"                      # neutral grey-blue for "Other"
MUTED_BAR = "rgba(201,193,177,.55)"          # #C9C1B1 at 55% opacity
PART_COLORS = {"Morning (5–11)": "#A35139", "Afternoon (12–16)": "#E1691E",
               "Evening (17–20)": "#EEE9DF" , "Night (21–4)": "#FFB162"}

def img_to_css_url(path, fallback):
    if not path:
        return fallback
    ext = os.path.splitext(path)[1].lower().lstrip(".")
    mime = "image/png" if ext == "png" else "image/webp" if ext == "webp" else "image/jpeg"
    try:
        with open(path, "rb") as f:
            b64 = base64.b64encode(f.read()).decode()
        return f"url(data:{mime};base64,{b64})"
    except Exception:
        return fallback


def set_style(hero_path, app_bg_path=None):
    hero_img = img_to_css_url(hero_path, "linear-gradient(135deg,#1a1040,#3a1f5a)")
    app_img = img_to_css_url(app_bg_path, hero_img)

    st.markdown(f"""
    <style>
    @import url('https://fonts.googleapis.com/css2?family=Playfair+Display:wght@600;800&display=swap');

    .stApp {{
        background-image:
            linear-gradient(180deg, rgba(10,15,31,0.50) 0%, rgba(10,15,31,0.30) 100%),
            {app_img};
        background-size: cover;
        background-position: center center;
        background-repeat: no-repeat;
        background-attachment: fixed;
    }}

    header[data-testid="stHeader"] {{background:transparent; height:0;}}
    #MainMenu, footer {{visibility:hidden;}}
    .block-container {{padding:0.5rem 1rem 0.2rem 1rem; max-width:100%;}}
    div[data-testid="stVerticalBlock"] {{gap:0.45rem;}}
    div[data-testid="stMarkdownContainer"] p {{margin:0;}}
    div[data-testid="stMarkdownContainer"], .stMarkdown {{margin-bottom:0 !important;}}
    div[data-testid="stMarkdownContainer"] > *:last-child {{margin-bottom:0 !important;}}
    div[data-testid="stToolbar"], .stDeployButton {{display:none !important;}}
    .stApp .stMarkdown p {{color:#fff;}}

    /* hero banner */
    .hero {{padding:0 4px 8px 4px; background:none !important; border:none !important;
            box-shadow:none !important; border-radius:0 !important;}}
    .hero .t1 {{font-family:{SERIF}; font-size:3.2rem; font-weight:800; color:#f6efe6;
               line-height:1.05; display:inline-block;}}
    .hero .t1 span {{background:linear-gradient(90deg,{C1},{C2},{C3});
                    -webkit-background-clip:text; background-clip:text; color:transparent;}}
    .hero .t2 {{letter-spacing:.24em; font-size:1.3rem; color:#fff; display:inline-block;
               margin-left:18px;}}
    .hero .t3 {{letter-spacing:.16em; font-size:.95rem; color:#e9dfd6; margin-top:2px;}}

    /* nav */
    div[role="radiogroup"] {{display:flex; flex-direction:row; justify-content:center;
             gap:15px; padding:6px 0 10px 0;}}
    div[role="radiogroup"] label {{background:rgba(20,27,52,.78);
             backdrop-filter: blur(6px);
             border:1px solid rgba(255,126,38,.55); border-radius:10px;
             padding:8px 20px; cursor:pointer;}}
    div[role="radiogroup"] label p {{font-size:1rem !important; color:#fff !important;}}

    /* charts as cards */
    div[data-testid="stPlotlyChart"] {{background:rgba(14,20,40,.82);
             backdrop-filter: blur(6px);
             border-radius:12px; padding:2px; border:1px solid rgba(255,126,38,.22);}}

    /* KPI cards */
    .kpi {{display:flex; align-items:center; gap:10px; border-radius:12px; padding:6px 12px;
           border:1px solid rgba(255,255,255,.14); height:66px; margin-bottom:6px;
           backdrop-filter: blur(6px);}}
    .kpi .ic {{width:38px; height:38px; min-width:38px; border-radius:50%; display:flex;
              align-items:center; justify-content:center; font-size:1.2rem;
              background:rgba(255,255,255,.18);}}
    .kpi .l {{font-family:{SERIF}; font-size:.95rem; color:#fff; line-height:1.1;}}
    .kpi .v {{font-size:1.45rem; font-weight:700; color:#fff; line-height:1.15;}}
    .kpi .s {{font-size:.72rem; font-weight:400; color:#e6d3c3;}}
    .k1 {{background:linear-gradient(135deg,rgba(255,88,15,.65),rgba(14,20,40,.88));}}
    .k2 {{background:linear-gradient(135deg,rgba(255,126,38,.60),rgba(14,20,40,.88));}}
    .k3 {{background:linear-gradient(135deg,rgba(255,156,89,.55),rgba(14,20,40,.88));}}
    .k4 {{background:linear-gradient(135deg,rgba(255,164,114,.50),rgba(14,20,40,.88));}}
    .k5 {{background:linear-gradient(135deg,rgba(255,201,157,.45),rgba(14,20,40,.88));}}

    /* insight cards (compact strip) */
    .ins {{background:rgba(14,20,40,.82); backdrop-filter:blur(6px); border-radius:12px;
           border:1px solid rgba(255,126,38,.28); border-left:4px solid {C1};
           padding:7px 12px; height:84px; margin-bottom:6px; overflow:hidden;}}
    .ins .l {{font-family:{SERIF}; font-size:.82rem; color:{C5}; line-height:1.1;}}
    .ins .v {{font-size:1rem; font-weight:700; color:#fff; line-height:1.3;
             white-space:nowrap; overflow:hidden; text-overflow:ellipsis;}}
    .ins .s {{font-size:.74rem; color:#e6d3c3; line-height:1.25;}}

    /* insight panel (side card) */
    .panel {{background:rgba(14,20,40,.82); backdrop-filter:blur(6px); border-radius:12px;
             border:1px solid rgba(255,126,38,.28); padding:10px 14px; overflow:auto;}}
    .panel .pt {{font-family:{SERIF}; font-size:1rem; color:{C5}; margin-bottom:2px;}}
    .panel ul {{margin:6px 0 6px 16px; padding:0;}}
    .panel li {{color:#f3e9df; font-size:.84rem; margin-bottom:6px; line-height:1.3;}}
    .panel li b {{color:#fff;}}
    .panel .nt {{color:#cdb8a6; font-size:.72rem; line-height:1.3; margin-top:4px;
                border-top:1px solid rgba(255,255,255,.12); padding-top:4px;}}

    /* filters */
    div[data-testid="stMultiSelect"] label p {{color:#e9dfd6 !important; font-size:.85rem;}}
    div[data-baseweb="select"] > div {{background:rgba(24,32,60,.85) !important; min-height:38px;
             border:1px solid rgba(255,255,255,.16) !important; border-radius:8px;}}
    div[data-baseweb="select"] span, div[data-baseweb="select"] input,
    div[data-baseweb="select"] div {{color:#fff !important; font-size:.9rem;}}
    span[data-baseweb="tag"] {{background:{C1} !important;}}
    div[data-baseweb="popover"] ul {{background:#1B1440 !important;}}
    div[data-baseweb="popover"] li {{color:#fff !important;}}
    div[data-baseweb="popover"] li:hover {{background:#5a2a14 !important;}}
    </style>""", unsafe_allow_html=True)


def hero():
    st.markdown("""
    <div class="hero">
      <div class="t1">NYC <span>311</span></div>
      <div class="t2">SERVICE REQUEST ANALYTICS</div>
      <div class="t3">2024 &nbsp;|&nbsp; Citywide Service Performance</div>
    </div>""", unsafe_allow_html=True)


def sty(fig, h=None, title=None, sub=None, legend=True):
    h = h or H
    t = None
    if title:
        txt = title
        if sub:
            txt += f" <span style='font-size:11px;color:#d9c3b0'>· {sub}</span>"
        t = dict(text=txt, font=dict(size=16, family=SERIF), x=0.02, y=0.97, yanchor="top")
    fig.update_layout(
        template="plotly_dark", height=h, colorway=SEQ,
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        margin=dict(l=8, r=8, t=36 if title else 6, b=54 if legend else 6),
        font=dict(size=13, color="#fff"), title=t, showlegend=legend,
        legend=dict(orientation="h", yref="container", y=0.0, yanchor="bottom",
                    x=0, xanchor="left", title=None, font=dict(size=11)),
    )
    # no grid lines / zero line / axis lines
    fig.update_xaxes(automargin=True, tickfont=dict(size=11),
                     showgrid=False, zeroline=False, showline=False)
    fig.update_yaxes(automargin=True, tickfont=dict(size=11),
                     showgrid=False, zeroline=False, showline=False)
    return fig


def show(fig, key):
    st.plotly_chart(fig, use_container_width=True, key=key, config={"displayModeBar": False})


def kpi(col, cls, icon, label, value, sub=""):
    col.markdown(f'<div class="kpi {cls}"><div class="ic">{icon}</div><div>'
                 f'<div class="l">{label}</div>'
                 f'<div class="v">{value} <span class="s">{sub}</span></div></div></div>',
                 unsafe_allow_html=True)


# ───────────────────────── Data loading ─────────────────────────
def norm(s):
    return "".join(ch for ch in str(s).lower() if ch.isalnum())


def pick(df, names):
    m = {norm(c): c for c in df.columns}
    for n in names:
        if norm(n) in m:
            return m[norm(n)]
    return None


ALIAS = {
    "id": ["ID", "unique_key"],
    "status": ["status"],
    "agency": ["agency", "agency_name"],
    "complaint": ["complaint_type", "complaint"],
    "loc_type": ["location_type"],
    "borough": ["borough"],
    "channel": ["open_data_channel_type", "channel", "channel_type"],
    "res_cat": ["Resolution_Category", "category"],
    "hours": ["Resolution_Hours"],
    "lat": ["latitude", "lat"],
    "lon": ["longitude", "lon", "lng"],
    "hour": ["Created_Hour"],
    "created_time": ["Created_Time"],
    "m_created": ["_m_created"],
    "wd_created": ["_wd_created"],
    "m_closed": ["_m_closed"],
    "wd_closed": ["_wd_closed"],
}


def read_any(p):
    if p.lower().endswith(".csv"):
        return pd.read_csv(p, low_memory=False)
    if p.lower().endswith(".parquet"):
        return pd.read_parquet(p)
    return pd.read_excel(p)


@st.cache_data(show_spinner="Loading modeled tables ...")
def load():
    files = [f for f in glob.glob(os.path.join(glob.escape(MODEL_DIR), "**", "*"), recursive=True)
             if os.path.isfile(f) and f.lower().endswith((".csv", ".xlsx", ".xls", ".parquet"))]
    if not files:
        found = os.listdir(MODEL_DIR) if os.path.isdir(MODEL_DIR) else "FOLDER NOT FOUND"
        raise FileNotFoundError(f"No csv/xlsx/parquet files in {MODEL_DIR}. Folder content: {found}")

    def find(*kws):
        for f in files:
            b = os.path.basename(f).lower()
            if any(k in b for k in kws):
                return f
        return None

    fact_p = find("fact", "service_request", "service request", "311")
    if not fact_p:
        fact_p = max(files, key=os.path.getsize)
    fact = read_any(fact_p)

    for kws in [("dim_date",), ("agency",), ("channel", "chennel"), ("city",),
                ("complaint",), ("location",), ("res_category",)]:
        p = find(*kws)
        if not p:
            continue
        dim = read_any(p)
        if kws[0] == "dim_date":
            cc, xc = pick(dim, ["Created_Date"]), pick(dim, ["Closed_Date"])
            if cc:
                d_cr = pd.to_datetime(dim[cc], errors="coerce")
                dim["_m_created"] = d_cr.dt.to_period("M").astype(str)
                dim["_wd_created"] = d_cr.dt.day_name()
            if xc:
                d_cl = pd.to_datetime(dim[xc], errors="coerce")
                dim["_m_closed"] = d_cl.dt.to_period("M").astype(str)
                dim["_wd_closed"] = d_cl.dt.day_name()
        keys = [c for c in dim.columns if c.lower().endswith("key") and c in fact.columns]
        if not keys:
            continue
        dim = dim.drop(columns=[c for c in dim.columns if c in fact.columns and c not in keys])
        fact = fact.merge(dim.drop_duplicates(keys), on=keys, how="left")

    out = pd.DataFrame(index=fact.index)
    for k, names in ALIAS.items():
        c = pick(fact, names)
        out[k] = fact[c] if c else np.nan

    if out["hour"].isna().all() and out["created_time"].notna().any():
        s = out["created_time"].astype(str)
        u = s.unique()
        m = pd.Series(pd.to_datetime(u, errors="coerce").hour, index=u)
        out["hour"] = s.map(m)

    out["hours"] = pd.to_numeric(out["hours"], errors="coerce")
    out.loc[out["hours"] < 0, "hours"] = np.nan
    out["is_closed"] = out["status"].astype(str).str.upper().eq("CLOSED")
    out["lat"] = pd.to_numeric(out["lat"], errors="coerce")
    out["lon"] = pd.to_numeric(out["lon"], errors="coerce")
    out = out.drop(columns=["created_time"])

    # time-of-day / weekday-vs-weekend features (boundaries: see PART_BOUNDS at the top)
    out["hour"] = pd.to_numeric(out["hour"], errors="coerce")
    h = out["hour"]
    (m0, m1), (a0, a1), (e0, e1) = (PART_BOUNDS["Morning"], PART_BOUNDS["Afternoon"],
                                    PART_BOUNDS["Evening"])
    out["day_part"] = np.select(
        [h.between(m0, m1), h.between(a0, a1), h.between(e0, e1), h.notna()],
        PART_ORDER[:3] + [PART_ORDER[3]], default="Unknown")
    wd = out["wd_created"].astype(str)
    out["day_type"] = np.where(wd.isin(["Saturday", "Sunday"]), "Weekend",
                               np.where(wd.isin(DAY_ORDER), "Weekday", "Unknown"))

    # unify borough casing (BRONX / Bronx -> Bronx, UNSPECIFIED -> Unspecified)
    out["borough"] = out["borough"].astype("string").str.strip().str.title()

    for c in ["status", "agency", "complaint", "loc_type", "borough", "channel",
              "res_cat", "m_created", "m_closed", "wd_closed", "wd_created",
              "day_part", "day_type"]:
        out[c] = out[c].astype("string").fillna("Unknown").astype("category")
    return out


# ───────────────────────── Helpers ─────────────────────────
def fmt_hours(h):
    """Hours -> '8.1 h', or days ('3.4 d') when >= 48 hours."""
    if pd.isna(h):
        return "–"
    return f"{h/24:,.1f} d" if h >= 48 else f"{h:,.1f} h"


def top(df, col, n=10):
    return df[col].value_counts().head(n).rename_axis(col).reset_index(name="Requests")


def short(s, n=26):
    s = str(s)
    return s if len(s) <= n else s[: n - 1] + "…"


def top_filter(df, col, n):
    keep = df[col].value_counts().head(n).index
    return df[df[col].isin(keep)], list(keep)


def month_series(df, col):
    m = df.groupby(col, observed=True).size()
    m = m[m.index.astype(str).str.match(r"^\d{4}-\d{2}$")]
    idx = m.index.astype(str)
    dt = pd.to_datetime(idx + "-01")
    lab = dt.strftime("%b") if dt.year.nunique() == 1 else dt.strftime("%b %y")
    return pd.DataFrame({"Month": list(lab), "Requests": m.values})


def month_line(d, title, key, sub=None):
    fig = px.line(d, x="Month", y="Requests", markers=True)
    fig.update_traces(line_color=C2, marker_color=C2, fill="tozeroy",
                      fillcolor="rgba(255,126,38,.18)")
    fig.update_xaxes(title=None)
    fig.update_yaxes(title=None, rangemode="tozero")
    show(sty(fig, title=title, sub=sub, legend=False), key)


def hbar(d, col, title, key, sub=None, val="Requests", fmt=None, by_rank=False):
    """Horizontal bar of `val` per `col`, sorted, colored by value (or by rank if by_rank)."""
    d = d.copy()
    d[col] = d[col].map(lambda s: short(s, 22))
    d = d.sort_values(val)
    if by_rank:
        from plotly.colors import sample_colorscale
        r = d[val].rank(method="first").to_numpy()
        z = (r - 1) / max(len(d) - 1, 1)                     # 0 → 1 evenly spaced
        fig = px.bar(d, x=val, y=col, orientation="h")
        fig.update_traces(marker_color=sample_colorscale(SCALE, list(z)))
    else:
        fig = px.bar(d, x=val, y=col, orientation="h", color=val, color_continuous_scale=SCALE)
        fig.update_coloraxes(showscale=False)
    if fmt:
        fig.update_traces(texttemplate=fmt, textposition="outside", cliponaxis=False)
    fig.update_yaxes(title=None, tickfont=dict(size=11))
    fig.update_xaxes(title=None)
    show(sty(fig, title=title, sub=sub, legend=False), key)

def lock_to_nyc(fig):
    """Restrict panning / zooming-out to the NYC area so the world map never shows."""
    bounds = dict(west=-74.3, east=-73.65, south=40.45, north=40.95)
    view = dict(bounds=bounds, center={"lat": 40.7128, "lon": -74.0060}, zoom=9.6)
    try:
        fig.update_layout(map=view)
    except ValueError:   # older plotly
        fig.update_layout(mapbox=view)
    return fig


# ── shared helpers for the redesigned pages ──
def esc(x):
    return html.escape(str(x))


def bold(x):
    return f"<b>{esc(x)}</b>"


def wrap(s, n=34):
    """Wrap long category names over several lines instead of truncating them."""
    s = str(s)
    return "<br>".join(textwrap.wrap(s, n)) if len(s) > n else s


def compact(n):
    n = float(n)
    if n >= 1e6:
        return f"{n/1e6:.1f}M"
    if n >= 1e3:
        return f"{n/1e3:.0f}k"
    return f"{n:,.0f}"


def fmt_hour_range(h):
    return f"{h:02d}:00–{h:02d}:59"


def txt_on(hexcolor):
    """Readable text colour (dark/light) for a given #rrggbb tile colour."""
    r, g, b = (int(hexcolor[i:i + 2], 16) for i in (1, 3, 5))
    return "#2b1408" if (0.299 * r + 0.587 * g + 0.114 * b) > 150 else "#ffffff"


def rank_colors(order):
    """Category -> colour by volume rank (rank 1 = primary orange); 'Other' is grey."""
    names = [c for c in order if c != "Other"]
    cm = {c: CAT_PALETTE[min(i, len(CAT_PALETTE) - 1)] for i, c in enumerate(names)}
    cm["Other"] = OTHER_COLOR
    return cm


def group_top(series, n):
    """Keep the n largest categories (by rows present), merge the rest into 'Other'.
    Vectorised through category codes, so it stays fast on millions of rows.
    Returns (label Series aligned to series.index, ordered category list)."""
    s = series.astype("category")
    vc = s.value_counts()
    keep = [str(c) for c in vc[vc > 0].head(n).index]
    cats = s.cat.categories.astype(str)
    lab = np.where(cats.isin(keep), cats, "Other")
    out = pd.Series(lab[s.cat.codes.to_numpy()], index=series.index, name="grp")
    order = keep + (["Other"] if (out == "Other").any() and "Other" not in keep else [])
    return out, order


def mix_table(df, col, n):
    """Borough x top-n category counts (+ 'Other'), boroughs sorted by volume."""
    lab, order = group_top(df[col], n)
    g = df.groupby([df["borough"], lab], observed=True).size().unstack(fill_value=0)
    g = g.loc[g.sum(axis=1).sort_values(ascending=False).index]
    g = g[[c for c in order if c in g.columns]]
    return g, order


def stacked_100(g, colors, h, title, sub, key, horizontal=False, legend_len=30):
    """100% stacked bars computed from counts, so every borough sums to exactly 100."""
    pct = g.div(g.sum(axis=1), axis=0) * 100
    boroughs = [str(b) for b in g.index]
    fig = go.Figure()
    for c in g.columns:
        p = pct[c].to_numpy()
        n = g[c].to_numpy()
        txt = [f"{v:.1f}%" if v >= 7 else "" for v in p]
        cd = np.column_stack([n, p])
        kw = dict(name=short(c, legend_len), legendgroup=c, marker_color=colors.get(c, OTHER_COLOR),
                  marker_line=dict(color="#0e1428", width=1), text=txt, textposition="inside",
                  insidetextanchor="middle", textfont=dict(size=11, color=txt_on(colors.get(c, OTHER_COLOR))),
                  customdata=cd)
        ht = (f"<b>%{{{'y' if horizontal else 'x'}}}</b><br>{esc(c)}<br>"
              "Requests: %{customdata[0]:,}<br>Share of borough: %{customdata[1]:.1f}%<extra></extra>")
        if horizontal:
            fig.add_trace(go.Bar(x=p, y=boroughs, orientation="h", hovertemplate=ht, **kw))
        else:
            fig.add_trace(go.Bar(x=boroughs, y=p, hovertemplate=ht, **kw))
    sty(fig, h=h, title=title, sub=sub, legend=True)
    fig.update_layout(barmode="stack", bargap=0.25, margin=dict(l=8, r=8, t=36, b=74))
    if horizontal:
        fig.update_xaxes(range=[0, 100], ticksuffix="%", title=None)
        fig.update_yaxes(autorange="reversed", title=None)
    else:
        fig.update_yaxes(range=[0, 100], ticksuffix="%", title=None)
        fig.update_xaxes(title=None)
    show(fig, key)
    return pct


def panel(title, items, h, notes=None):
    li = "".join(f"<li>{i}</li>" for i in items)
    nt = "".join(f"<div class='nt'>{n}</div>" for n in (notes or []))
    st.markdown(f"<div class='panel' style='height:{h}px'><div class='pt'>{esc(title)}</div>"
                f"<ul>{li}</ul>{nt}</div>", unsafe_allow_html=True)


def insight_card(col, icon, title, value, sub):
    col.markdown(f"<div class='ins' title='{esc(value)} — {esc(sub)}'>"
                 f"<div class='l'>{icon} {esc(title)}</div>"
                 f"<div class='v'>{esc(value)}</div>"
                 f"<div class='s'>{esc(sub)}</div></div>", unsafe_allow_html=True)

def style_pie(fig):
    """Colour pie slices by size rank (largest = darkest) with readable label colours."""
    tr = fig.data[0]
    vals = np.asarray(tr.values, dtype=float)
    rank = (-vals).argsort(kind="stable").argsort()          # 0 = biggest slice
    cols = [PIE_SEQ[r % len(PIE_SEQ)] for r in rank]
    fig.update_traces(marker=dict(colors=cols),
                      textfont=dict(color=[txt_on(c) for c in cols]))
    return fig

# ───────────────────────── Pages ─────────────────────────
def page_overview(df):
    total = len(df)
    closed = int(df["is_closed"].sum())
    med_h = df["hours"].median()
    p90_h = df.loc[df["is_closed"], "hours"].quantile(0.90)

    c = st.columns(5, gap="small")
    kpi(c[0], "k1", "📄", "Total Requests", f"{total:,}")
    kpi(c[1], "k2", "⏱", "Open Requests", f"{total - closed:,}")
    kpi(c[2], "k3", "✅", "Closed Requests", f"{closed:,}")
    kpi(c[3], "k4", "📅", "Median Resolution Time", fmt_hours(med_h))
    kpi(c[4], "k5", "🐢", "P90 Resolution Time", fmt_hours(p90_h), "90% close within")

    a, b, c3 = st.columns([1.5, 1.1, 1.1], gap="small")
    with a:
        month_line(month_series(df, "m_created"), "Monthly Number of Service Requests",
                   "ov_trend", "trend over time")
    with b:
        hbar(top(df, "complaint", 10), "complaint", "Top 10 Complaint Types by Volume", "ov_top10")
    with c3:
        d = top(df, "borough", 5)
        d["borough"] = d["borough"].astype(str)
        fig = px.pie(d, names="borough", values="Requests", hole=0.55)
        style_pie(fig)
        fig.update_traces(textinfo="percent", textposition="inside", marker_line_width=0,
                          hovertemplate="%{label}<br>%{value:,} requests (%{percent})<extra></extra>")
        fig.update_layout(uniformtext_minsize=10, uniformtext_mode="hide")
        show(sty(fig, title="Requests Share by Borough", sub="% of all requests"), "ov_bor")

    a, b = st.columns([1.6, 1.0], gap="small")
    with a:
        d = top(df, "agency", 10)
        d["agency"] = d["agency"].map(lambda s: short(s, 14))
        fig = px.bar(d, x="agency", y="Requests", color="Requests", color_continuous_scale=SCALE)
        fig.update_traces(texttemplate="%{y:,}", textposition="outside", cliponaxis=False)
        fig.update_coloraxes(showscale=False)
        fig.update_xaxes(title=None)
        fig.update_yaxes(title=None, visible=False,
                         range=[0, d["Requests"].max() * 1.15])   # مساحة فوق أعلى عمود للرقم
        show(sty(fig, title="Top 10 Agencies by Number of Requests",
                 sub="agency workload", legend=False), "ov_agency")
    with b:
        d = top(df, "channel",4)
        d["channel"] = d["channel"].astype(str).str.title()
        fig = px.pie(d, names="channel", values="Requests", hole=0.6)
        style_pie(fig)
        fig.update_traces(textinfo="percent", textposition="inside", marker_line_width=0)
        fig.update_layout(uniformtext_minsize=11, uniformtext_mode="hide")
        sty(fig, title="Share of Requests by Channel", sub="phone · online · mobile")
        fig.update_layout(margin=dict(l=8, r=8, t=36, b=6),
                          legend=dict(orientation="v", yref="paper", y=0.5, yanchor="middle",
                                      x=1.0, xanchor="right", font=dict(size=12)))
        show(fig, "ov_channel")


def page_complaint_agency(df):
    # ── Row 1: three charts side by side ──
    a, b, c = st.columns([1.3, 0.7, 1.3], gap="small")

    with a:
        g = (df.groupby("complaint", observed=True)["hours"].median().dropna()
               .reset_index(name="Median hours")
               .sort_values("Median hours", ascending=False)   # slowest first
               .head(10))                                      # slowest 10 only
        g["complaint"] = g["complaint"].astype(str)
        hbar(g, "complaint", "Slowest-Resolving Complaint Types", "ca_slow",
             sub="median hours", val="Median hours", fmt="%{x:.0f}" , by_rank=True)

    with b:
        d_all = df.assign(channel=df["channel"].astype(str).str.title())
        closed_by_ch = (d_all[d_all["is_closed"]]["channel"].value_counts().head(6)
                        .rename_axis("channel").reset_index(name="Closed"))
        rate = d_all.groupby("channel")["is_closed"].mean() * 100
        closed_by_ch["Closure rate %"] = closed_by_ch["channel"].map(rate)

        fig = px.pie(closed_by_ch, names="channel", values="Closed", hole=0.55,custom_data=["Closure rate %"])
        style_pie(fig)
        fig.update_traces(textinfo="percent", textposition="inside", marker_line_width=0,
                          hovertemplate="%{label}<br>%{value:,} closed (%{percent})"
                                        "<br>closure rate: %{customdata[0]:.1f}%<extra></extra>")
        fig.update_layout(uniformtext_minsize=10, uniformtext_mode="hide")
        show(sty(fig, title="Closed Requests by Channel", sub="% of all closed"),
             "ca_closed_channel")

    # ── Shared prep for the top-20 complaint charts ──
    sub, _ = top_filter(df, "complaint", 20)
    sub = sub.copy()
    sub["complaint"] = sub["complaint"].astype(str)
    sub["agency"] = sub["agency"].astype(str)

    g20 = (sub.dropna(subset=["hours"])
              .groupby("complaint")
              .agg(Requests=("hours", "size"),
                   Median_h=("hours", "median"),
                   Avg_h=("hours", "mean"))
              .reset_index())
    owner = (sub.groupby(["complaint", "agency"]).size()
                .reset_index(name="n")
                .sort_values("n", ascending=False)
                .drop_duplicates("complaint")[["complaint", "agency"]])
    g20 = g20.merge(owner, on="complaint", how="left")
    g20["Median_h"] = g20["Median_h"].clip(lower=0.1)     # log axis needs > 0
    g20["Share_pct"] = g20["Requests"] / len(df) * 100     # % of all requests (after filters)

    with c:
        if g20.empty:
            st.info("No resolution-time data.")
        else:
            fig = px.treemap(
                g20,
                path=[px.Constant("All Complaints"), "complaint"],
                values="Requests",
                color="Median_h",
                range_color=[0, g20["Median_h"].quantile(0.9)],
                color_continuous_scale=MAP_SCALE [::-1],# reversed: darkest = highest median hours
                custom_data=["Requests", "Median_h", "Avg_h", "Share_pct"],
            )
            fig.update_traces(
                texttemplate="%{label}<br>%{customdata[3]:.1f}%",
                root=dict(color="rgba(0,0,0,0)"),          # hide the root tile color
                textfont=dict(size=12, color="#2b1408"),   # dark text, readable on all orange shades
                marker=dict(line=dict(color="#0e1428", width=2)),
                hovertemplate=(
                    "<b>%{label}</b><br>"
                    "Share of all requests: %{customdata[3]:.1f}%<br>"
                    "Requests: %{customdata[0]:,}<br>"
                    "Median Resolution: %{customdata[1]:.1f} h<br>"
                    "Average Resolution: %{customdata[2]:.1f} h"
                    "<extra></extra>"
                ),
            )
            fig.update_layout(margin=dict(t=36, l=5, r=5, b=5))
            fig.update_coloraxes(colorbar=dict(title="Median h", len=0.6, thickness=10))
            show(sty(fig, title="Complaint Impact Map",
                     sub="size = % of requests · color = median hours", legend=False),
                 "ca_treemap")

    # ── Row 2: bubble quadrant, full width ──
    if g20.empty:
        st.info("No resolution-time data.")
        return

    q = g20.copy()
    top_ag = list(q["agency"].value_counts().head(5).index)
    q["Agency"] = q["agency"].where(q["agency"].isin(top_ag), "Other")
    q["label"] = q["complaint"].map(lambda s: short(s, 18))

    cmap = dict(zip(top_ag, [C1, "#ffe0c2", "#4cc9c0", "#6aa6ff", "#ffd23f"]))
    cmap["Other"] = "#9aa0a6"

    x_mid = q["Requests"].median()
    y_mid = q["Median_h"].median()

    fig = px.scatter(
        q, x="Requests", y="Median_h",
        size="Requests", size_max=36,
        color="Agency", text="label",
        hover_name="complaint",
        color_discrete_map=cmap,
        custom_data=["Requests", "Median_h", "Agency"],
        opacity=0.85,
    )
    fig.update_traces(
        marker=dict(line=dict(width=1, color="#ffffff")),
        textposition="top center",
        textfont=dict(size=10),
        hovertemplate=(
            "<b>%{hovertext}</b><br>"
            "Requests: %{customdata[0]:,}<br>"
            "Median Resolution: %{customdata[1]:.1f} h<br>"
            "Agency: %{customdata[2]}"
            "<extra></extra>"
        ),
    )
    fig.add_vline(x=x_mid, line_dash="dot", line_color="rgba(255,255,255,0.45)", line_width=1)
    fig.add_hline(y=y_mid, line_dash="dot", line_color="rgba(255,255,255,0.45)", line_width=1)

    def quad(x, y, text, color, anchor, yanchor):
        fig.add_annotation(x=x, y=y, xref="paper", yref="paper", text=text, showarrow=False,
                           font=dict(size=11, color=color), xanchor=anchor, yanchor=yanchor)

    quad(0.99, 0.99, "FIX FIRST (high volume + slow)", "#ffc99d", "right", "top")
    quad(0.01, 0.99, "SLOW BUT RARE", "#6aa6ff", "left", "top")
    quad(0.99, 0.01, "HIGH VOLUME, FAST (monitor)", "#4cc9c0", "right", "bottom")
    quad(0.01, 0.01, "LOW PRIORITY", "#9aa0a6", "left", "bottom")

    # clean log-axis ticks (instead of 2,3,4... 100k 2... clutter)
    fig.update_xaxes(type="log", title="Request Volume (log)", showgrid=False,
                     tickvals=[1e3, 1e4, 1e5, 1e6], ticktext=["1K", "10K", "100K", "1M"])
    fig.update_yaxes(type="log", title=dict(text="Median hours (log)", standoff=8),
                     showgrid=False,
                     tickvals=[1, 10, 100, 1000, 10000],
                     ticktext=["1", "10", "100", "1K", "10K"])
    fig.update_layout(legend_title_text="Owning Agency")

    HQ = H + 37
    ca, cb = st.columns([3.2, 1.0], gap="small")
    with ca:
        show(sty(fig, h=HQ, title="Complaint Priority Quadrant",
                 sub="size = volume · color = owning agency"),
             "ca_bubble_quadrant")

    with cb:
        items = []
        if not g.empty:
            s = g.iloc[0]
            items.append(f"{bold(s['complaint'])} is the slowest complaint type: "
                         f"median {fmt_hours(s['Median hours'])}.")
        tv = g20.sort_values("Requests", ascending=False).iloc[0]
        items.append(f"{bold(tv['complaint'])} is the highest-volume complaint "
                     f"({tv['Share_pct']:.1f}% of requests), median {fmt_hours(tv['Median_h'])}.")
        fix = (q[(q["Requests"] >= x_mid) & (q["Median_h"] >= y_mid)]
               .sort_values("Requests", ascending=False))
        if len(fix):
            names = ", ".join(bold(short(n, 22)) for n in fix["complaint"].head(3))
            items.append(f"Fix first (high volume + slow): {names}.")
        else:
            items.append("No complaint type is both high-volume and slow.")
        if not closed_by_ch.empty:
            tot_c = closed_by_ch["Closed"].sum()
            ch = closed_by_ch.iloc[0]
            items.append(f"{bold(ch['channel'])} is the top channel for closed requests "
                         f"({ch['Closed'] / tot_c * 100:.1f}%), closure rate {ch['Closure rate %']:.1f}%.")
        panel("Complaint insights", items, HQ,
              notes=["Median resolution = hours from created to closed (closed requests only).",
                     "Quadrant lines = median volume and median hours of the top 20 complaint types."])


# ═════════════════════════ GEOGRAPHY ═════════════════════════
def map_insight(df, h):
    """Slow-areas map. Every geolocated request (after the sidebar/page filters) is binned
    into a ~1 km grid (0.01° cells) with vectorised groupby, so the full dataset is used.
    size = requests per cell · colour = median resolution hours · tooltip = borough,
    requests, median. Cells below a minimum volume are hidden to reduce overcrowding."""
    m = df.dropna(subset=["lat", "lon"])
    m = m[m["lat"].between(40.45, 40.95) & m["lon"].between(-74.3, -73.65)]
    if m.empty:
        st.info("No latitude/longitude in the fact table.")
        return None

    cell = pd.DataFrame({
        "la_i": np.round(m["lat"].to_numpy() * 100).astype(np.int32),
        "lo_i": np.round(m["lon"].to_numpy() * 100).astype(np.int32),
        "hours": m["hours"].to_numpy(),
        "borough": m["borough"].values,
    })
    agg = (cell.groupby(["la_i", "lo_i"])
               .agg(Requests=("hours", "size"), Median_h=("hours", "median"))
               .reset_index())

    # dominant (known) borough of each cell for the tooltip
    kn = cell[~cell["borough"].isin(BOROUGH_JUNK)]
    dom = (kn.groupby(["la_i", "lo_i", "borough"], observed=True).size().reset_index(name="n")
             .sort_values("n", ascending=False)
             .drop_duplicates(["la_i", "lo_i"])[["la_i", "lo_i", "borough"]])
    agg = agg.merge(dom, on=["la_i", "lo_i"], how="left")
    agg["borough"] = agg["borough"].astype(object).fillna("Unspecified")

    min_req = max(30, int(0.00005 * len(m)))          # scales a little with data volume
    shown = agg[agg["Requests"] >= min_req].dropna(subset=["Median_h"]).copy()
    if shown.empty:
        st.info("Not enough data for the selected filters.")
        return None

    cap = float(shown["Median_h"].quantile(0.95))
    shown["Color_h"] = shown["Median_h"].clip(upper=cap)   # colour only; tooltip keeps the real median
    shown["la"] = shown["la_i"] / 100
    shown["lo"] = shown["lo_i"] / 100
    shown = shown.sort_values("Color_h")                   # slowest cells are drawn on top
    cover = shown["Requests"].sum() / len(m) * 100

    center = {"lat": 40.7128, "lon": -74.0060}
    cd = ["borough", "Requests", "Median_h"]
    try:
        fig = px.scatter_map(shown, lat="la", lon="lo", size="Requests", color="Color_h",
                             size_max=18, zoom=9.6, center=center, opacity=0.78,
                             map_style="carto-darkmatter", color_continuous_scale=MAP_SCALE[::-1],
                             custom_data=cd)
    except AttributeError:   # older plotly
        fig = px.scatter_mapbox(shown, lat="la", lon="lo", size="Requests", color="Color_h",
                                size_max=18, zoom=9.6, center=center, opacity=0.78,
                                mapbox_style="carto-darkmatter",
                                color_continuous_scale=MAP_SCALE, custom_data=cd)
    fig.update_traces(hovertemplate=("<b>%{customdata[0]}</b><br>"
                                     "Requests: %{customdata[1]:,}<br>"
                                     "Median resolution: %{customdata[2]:.1f} h"
                                     "<extra></extra>"))
    fig.update_coloraxes(colorbar=dict(title="Median h", len=0.5, thickness=10, ticksuffix=" h"))
    show(lock_to_nyc(sty(fig, h=h, title="Areas With the Slowest Resolution",
                         sub=f"size = requests · colour = median hours (capped at {cap:,.0f} h)",
                         legend=False)), "g_map")

    slow = shown.sort_values("Median_h").iloc[-1]
    return dict(slow=slow, cells=len(shown), cover=cover, min_req=min_req,
                geo_share=len(m) / len(df) * 100)


def loc_treemap(df, h):
    """Top 8 location types + 'Other'. Colours follow volume rank (same as the stacked chart)."""
    vc = df["loc_type"].value_counts()
    vc = vc[vc > 0]
    total = int(vc.sum())
    t = vc.head(8)
    names = [str(x) for x in t.index]
    vals = [int(v) for v in t.values]
    rest = total - sum(vals)
    if rest > 0:
        names.append("Other")
        vals.append(rest)
    colors = rank_colors(names)
    cols = [colors[n] for n in names]
    pct = [v / total * 100 for v in vals]
    fig = go.Figure(go.Treemap(
        ids=names, labels=[short(n, 24) for n in names], parents=[""] * len(names), values=vals,
        customdata=[[p, v, n] for p, v, n in zip(pct, vals, names)],
        marker=dict(colors=cols, line=dict(color="#0e1428", width=2)),
        texttemplate="<b>%{label}</b><br>%{customdata[1]:,}<br>%{customdata[0]:.1f}%",
        textfont=dict(size=12, color=[txt_on(c) for c in cols]),
        textposition="middle center", tiling=dict(pad=2),
        hovertemplate=("<b>%{customdata[2]}</b><br>Requests: %{customdata[1]:,}<br>"
                       "Share of all requests: %{customdata[0]:.1f}%<extra></extra>"),
    ))
    show(sty(fig, h=h, title="Share of Requests by Location Type",
             sub=" ", legend=False), "g_tree")
    return names[0], pct[0], names


def borough_median(df, h):
    """Median resolution hours per borough (top 6 known boroughs), slowest first."""
    sub = df[~df["borough"].isin(BOROUGH_JUNK)]
    if sub.empty:
        st.info("No borough data for the selected filters.")
        return None
    sub, _ = top_filter(sub, "borough", 6)
    g = (sub.dropna(subset=["hours"])
            .groupby("borough", observed=True)["hours"]
            .agg(Median="median", Requests="size").reset_index())
    g = g[g["Requests"] > 0].dropna(subset=["Median"])
    if g.empty:
        st.info("No resolution-time data.")
        return None
    g["borough"] = g["borough"].astype(str)
    g = g.sort_values("Median", ascending=False).reset_index(drop=True)
    ov = float(sub["hours"].median())
    bar_cols = ["#A35139" if m > ov else "#EEE9DF" for m in g["Median"]]
    fig = go.Figure(go.Bar(
        x=g["Median"], y=g["borough"], orientation="h", marker_color=bar_cols,
        text=[f"{v:,.1f} h" for v in g["Median"]], textposition="outside", cliponaxis=False,
        customdata=g[["Requests"]].to_numpy(),
        hovertemplate=("<b>%{y}</b><br>Median resolution: %{x:,.1f} h<br>"
                       "Requests with a resolution time: %{customdata[0]:,}<extra></extra>"),
        showlegend=False))
    fig.add_shape(type="line", xref="x", yref="paper", x0=ov, x1=ov, y0=0, y1=1,
                  line=dict(color="rgba(255,255,255,.7)", width=1.5, dash="dot"))
    fig.add_trace(go.Scatter(x=[None], y=[None], mode="lines",
                             line=dict(color="rgba(255,255,255,.7)", width=1.5, dash="dot"),
                             name=f"All-borough median: {ov:,.1f} h"))
    sty(fig, h=h, title="Median Resolution Time by Borough", sub="slowest first", legend=True)
    fig.update_layout(margin=dict(l=8, r=8, t=36, b=40))
    fig.update_yaxes(autorange="reversed", title_text="Borough", title_font=dict(size=11))
    fig.update_xaxes(title_text="Median resolution time (hours)", title_font=dict(size=11),
                     range=[0, float(g["Median"].max()) * 1.3])
    show(fig, "g_box")
    return g


def geo_insights(df, info, tree_top, bor, h):
    items = []
    if bor is not None and len(bor) >= 1:
        s, f = bor.iloc[0], bor.iloc[-1]
        if len(bor) > 1 and f["Median"] > 0:
            items.append(f"{bold(s['borough'])} is the slowest borough: median {s['Median']:,.1f} h vs "
                         f"{f['Median']:,.1f} h in {bold(f['borough'])} ({s['Median']/f['Median']:.1f}×).")
        else:
            items.append(f"{bold(s['borough'])} median resolution: {s['Median']:,.1f} h.")
    if tree_top:
        items.append(f"{bold(tree_top[0])} is the largest location type "
                     f"({tree_top[1]:.1f}% of requests).")
    notes = []
    if info:
        sl = info["slow"]
        items.append(f"Slowest map area: a ~1 km cell in {bold(sl['borough'])} with a median of "
                     f"{sl['Median_h']:,.1f} h over {int(sl['Requests']):,} requests.")
        notes.append(f"Map: {info['cells']:,} grid cells with ≥{info['min_req']} requests, covering "
                     f"{info['cover']:.1f}% of geolocated requests "
                     f"({info['geo_share']:.1f}% of filtered requests have valid coordinates).")
    notes.append("Median resolution = hours from created to closed, closed requests only "
                 "(rows with a valid resolution time).")
    panel("Geography insights", items or ["No data for the selected filters."], h, notes)


def page_geo(df):
    global H
    T = max(340, view_h - 300)          # total height shared by all three columns
    H = (T - 14) // 2                   # height of each of the 2 stacked charts

    a, b, c = st.columns([1.3, 1.1, 0.9], gap="small")

    # ── Left: tall map (slow areas only) ──
    with a:
        info = map_insight(df, T)

    # ── Middle: treemap on top, 100% stacked below (same colour per location type) ──
    with b:
        tree_top = loc_treemap(df, H)
        g, order = mix_table(df, "loc_type", 5)
        stacked_100(g, rank_colors(order), H, "Location Type Mix Within Each Borough",
                    " ", "g_100")

    # ── Right: median by borough on top, insights below ──
    with c:
        bor = borough_median(df, H)
        geo_insights(df, info, tree_top, bor, H)


# ═════════════════════════ TIME PATTERNS ═════════════════════════
def page_time(df):
    d = df[df["hour"].notna()]
    if EXCL0:
        d = d[d["hour"] != 0]
    if d.empty:
        st.info("No hour data for the selected filters.")
        return

    total = len(d)
    hr = d["hour"].astype(int)
    hh = hr.value_counts().reindex(range(24), fill_value=0)
    peak_h, peak_n = int(hh.idxmax()), int(hh.max())
    top3 = [int(x) for x in hh.sort_values(ascending=False, kind="stable").head(3).index]
    top3_share = hh.loc[top3].sum() / total * 100

    wd = d["wd_created"].astype(str)
    dc = wd[wd.isin(DAY_ORDER)].value_counts().reindex(DAY_ORDER, fill_value=0)
    day_total = int(dc.sum())

    # ── KPI cards ──
    k = st.columns(3, gap="small")
    kpi(k[0], "k1", "📄", "Total Requests", f"{total:,}",
        "excl. 00:00 timestamps" if EXCL0 else "with a recorded hour")
    kpi(k[1], "k2", "⏰", "Peak Request Hour", f"{peak_h:02d}:00",
        f"{peak_n:,} requests · {peak_n / total * 100:.1f}%")
    if day_total:
        busiest = dc.idxmax()
        kpi(k[2], "k3", "📅", "Busiest Day of Week", busiest,
            f"{int(dc.max()):,} · {dc.max() / day_total * 100:.1f}%")
    else:
        kpi(k[2], "k3", "📅", "Busiest Day of Week", "–")

    # ── Row 1 ──
    a, b, c3 = st.columns([1.6, 1.0, 1.0], gap="small")

    with a:
        cols_ = [C1 if h_ == peak_h else C3 if h_ in top3 else "rgba(255,201,157,.40)"
                 for h_ in range(24)]
        fig = go.Figure(go.Bar(
            x=list(range(24)), y=hh.to_numpy(), marker_color=cols_,
            text=[compact(v) if h_ in top3 else "" for h_, v in zip(range(24), hh.to_numpy())],
            textposition="outside", cliponaxis=False, textfont=dict(size=10, color="#fff"),
            customdata=[[fmt_hour_range(h_), v / total * 100] for h_, v in zip(range(24), hh.to_numpy())],
            hovertemplate=("<b>%{customdata[0]}</b><br>Requests: %{y:,}<br>"
                           "Share of all requests: %{customdata[1]:.1f}%<extra></extra>")))
        fig.add_annotation(x=peak_h, y=peak_n, text=f"<b>Peak · {peak_h:02d}:00</b>", showarrow=True,
                           arrowhead=2, arrowcolor=C5, ax=0, ay=-34, yshift=14,
                           font=dict(size=11, color=C5))
        sty(fig, title="Requests by Hour of Day",
            sub=f"orange = peak · light orange = top 3 ({top3_share:.0f}% of requests)", legend=False)
        fig.update_xaxes(title=None, tickmode="array", tickvals=list(range(24)),
                         ticktext=[f"{h_:02d}" for h_ in range(24)], tickfont=dict(size=10))
        fig.update_yaxes(title=None, tickformat="~s", range=[0, peak_n * 1.32])
        show(fig, "t_hour")

    with b:
        p = d["day_part"].astype(str).value_counts().reindex(PART_ORDER, fill_value=0)
        ptot = int(p.sum())
        pp = p / ptot * 100 if ptot else p * 0
        fig = go.Figure(go.Bar(
            x=PART_ORDER, y=p.to_numpy(), marker_color=[PART_COLORS[x] for x in PART_ORDER],
            text=[f"{int(v):,}<br>{s:.1f}%" for v, s in zip(p, pp)], textposition="outside",
            cliponaxis=False, textfont=dict(size=10, color="#fff"),
            customdata=[[PART_RANGE[x], s] for x, s in zip(PART_ORDER, pp)],
            hovertemplate=("<b>%{x}</b> · %{customdata[0]}<br>Requests: %{y:,}<br>"
                           "Share: %{customdata[1]:.1f}%<extra></extra>")))
        sty(fig, title="Requests by Time of Day", sub="chronological", legend=False)
        fig.update_xaxes(title=None, tickmode="array", tickvals=PART_ORDER,
                         ticktext=[f"{x.split(' (')[0]}<br>{PART_RANGE[x]}" for x in PART_ORDER],
                         tickfont=dict(size=10), categoryorder="array", categoryarray=PART_ORDER)
        fig.update_yaxes(title=None, tickformat="~s", range=[0, max(1, float(p.max())) * 1.3])
        show(fig, "t_part")

    wk_n = {"Weekday": 0, "Weekend": 0}
    with c3:
        w = d[d["day_type"].astype(str) != "Unknown"]["day_type"].astype(str).value_counts()
        w = w.reindex(["Weekday", "Weekend"], fill_value=0)
        wk_n = {k_: int(v) for k_, v in w.items()}
        wtot = sum(wk_n.values())
        if wtot:
          wk_df = pd.DataFrame({"Day type": list(wk_n.keys()),
                                  "Requests": list(wk_n.values())})
          fig = px.pie(wk_df, names="Day type", values="Requests", hole=0.55)
          style_pie(fig)
          fig.update_traces(textinfo="percent", textposition="inside", marker_line_width=0,
                              hovertemplate="%{label}<br>%{value:,} requests (%{percent})<extra></extra>")
          fig.update_layout(uniformtext_minsize=10, uniformtext_mode="hide")
          show(sty(fig, title="Weekday vs Weekend Share", sub="% of requests"), "t_wk")
        else:
            st.info("No weekday data.")

    # ── Row 2: heatmap + insights ──
    tmp = pd.DataFrame({"Day": wd.to_numpy(), "Hour": hr.to_numpy()})
    tmp = tmp[tmp["Day"].isin(DAY_ORDER)]
    if tmp.empty:
        st.info("No weekday data for the heatmap.")
        return
    cnt = (tmp.groupby(["Day", "Hour"]).size().unstack(fill_value=0)
              .reindex(index=DAY_ORDER, columns=range(24), fill_value=0))
    grid_total = int(cnt.to_numpy().sum())
    pct = cnt / grid_total * 100                  # each cell = % of ALL requests (grid sums to 100%)
    flat = pct.stack().sort_values(ascending=False)
    top_cells = [(day_, int(hour_), float(v)) for (day_, hour_), v in flat.head(3).items()]

    hx = [f"{h_:02d}" for h_ in range(24)]
    fig = go.Figure(go.Heatmap(
        z=pct.to_numpy(), x=hx, y=DAY_ORDER, colorscale=SCALE, xgap=2, ygap=2,
        text=[[f"{int(v):,}" for v in row] for row in cnt.to_numpy()],
        hovertemplate=("<b>%{y} · %{x}:00–%{x}:59</b><br>Requests: %{text}<br>"
                       "Share of all requests: %{z:.2f}%<extra></extra>"),
        colorbar=dict(title="% of all", ticksuffix="%", len=0.6, thickness=10)))
    for rank, (day_, hour_, v) in enumerate(top_cells, 1):
        yi = DAY_ORDER.index(day_)
        fig.add_shape(type="rect", xref="x", yref="y", x0=hour_ - 0.5, x1=hour_ + 0.5,
                      y0=yi - 0.5, y1=yi + 0.5, line=dict(color="#ffffff", width=2))
        fig.add_annotation(x=f"{hour_:02d}", y=day_, text=f"<b>#{rank}</b>", showarrow=False,
                           font=dict(size=11, color="#ffffff"))
    HM = H + 40
    sty(fig, h=HM, title="Peak Times: Day of Week × Hour of Day",
        sub="% of all requests (grid sums to 100%) · white boxes = top 3 slots", legend=False)
    fig.update_xaxes(title=None, tickmode="array", tickvals=hx, tickfont=dict(size=10))
    fig.update_yaxes(title=None, autorange="reversed", tickmode="array", tickvals=DAY_ORDER,
                     ticktext=[x[:3] for x in DAY_ORDER])

    ca, cb = st.columns([3.2, 1.0], gap="small")
    with ca:
        show(fig, "t_heat")

    with cb:
        items = [f"Peak hour {bold(fmt_hour_range(peak_h))} holds {peak_n / total * 100:.1f}% of requests; "
                 f"the top 3 hours ({', '.join(f'{x:02d}h' for x in sorted(top3))}) hold {top3_share:.1f}%."]
        if day_total:
            quiet = dc.idxmin()
            items.append(f"{bold(busiest)} is the busiest day ({dc.max() / day_total * 100:.1f}%); "
                         f"{bold(quiet)} the quietest ({dc.min() / day_total * 100:.1f}%).")
        d0, h0, v0 = top_cells[0]
        items.append(f"Busiest slot: {bold(f'{d0} {h0:02d}:00')} — {int(cnt.loc[d0, h0]):,} requests "
                     f"({v0:.2f}% of all).")
        if ptot:
            lead = pp.idxmax()
            items.append(f"{bold(lead.split(' (')[0])} is the busiest period ({pp.max():.1f}%).")
        wtot = sum(wk_n.values())
        if wtot and wk_n["Weekend"] > 0:
            ratio = (wk_n["Weekend"] / 2) / (wk_n["Weekday"] / 5) * 100
            items.append(f"Weekends carry {wk_n['Weekend'] / wtot * 100:.1f}% of requests; an average "
                         f"weekend day is {ratio:.0f}% of an average weekday (per day-of-week slot).")
        rest_avg = hh.iloc[1:].mean()
        if (not EXCL0) and rest_avg > 0 and hh.iloc[0] >= 2 * rest_avg:
            items.append(f"The 00:00 hour is {hh.iloc[0] / rest_avg:.1f}× the average of other hours — "
                         "likely default 00:00:00 timestamps (sidebar toggle excludes them).")
        panel("Time insights", items, HM,
              notes=["Heatmap %: share of <b>all</b> filtered requests (not within each day).",
                     f"Periods by creation hour: {PART_DEF_TEXT}."])


# ═════════════════════════ RESOLUTION ═════════════════════════
def page_resolution(df):
    total = len(df)
    vc = df["res_cat"].value_counts()
    vc = vc[vc > 0]
    keep10 = [str(c) for c in vc.head(10).index]
    colors = rank_colors(keep10)                  # same colour per category in every chart

    # open backlog
    op = df[~df["is_closed"]]
    ac = op["agency"].value_counts()
    ac = ac[ac > 0]
    tot_open = len(op)

    # median resolution per category (top 10 by volume)
    sub10 = df[df["res_cat"].isin(keep10)]
    g4 = (sub10.dropna(subset=["hours"]).groupby("res_cat", observed=True)["hours"]
               .agg(med="median", n="size").reset_index())
    g4["res_cat"] = g4["res_cat"].astype(str)
    g4 = g4[g4["n"] > 0].sort_values("med", ascending=False).reset_index(drop=True)
    ov = df["hours"].median()

    # borough outcome mix (top 5 + Other)
    mix, order5 = mix_table(df, "res_cat", 5)

    # ── Insight strip (all values computed from the filtered data) ──
    ic = st.columns(4, gap="small")
    if tot_open:
        insight_card(ic[0], "📥", "Highest open backlog", short(ac.index[0], 28),
                     f"{int(ac.iloc[0]):,} open requests · {ac.iloc[0] / tot_open * 100:.1f}% of backlog")
    else:
        insight_card(ic[0], "📥", "Highest open backlog", "No open requests", "for the selected filters")
    if not g4.empty:
        s4 = g4.iloc[0]
        insight_card(ic[1], "🐢", "Longest median resolution", short(s4["res_cat"], 28),
                     f"median {fmt_hours(s4['med'])} · n={int(s4['n']):,} (top 10 categories by volume)")
    else:
        insight_card(ic[1], "🐢", "Longest median resolution", "–", "no resolution-time data")
    if len(vc):
        insight_card(ic[2], "🏁", "Most frequent outcome", short(vc.index[0], 28),
                     f"{int(vc.iloc[0]):,} requests · {vc.iloc[0] / total * 100:.1f}% of all")
    else:
        insight_card(ic[2], "🏁", "Most frequent outcome", "–", "")
    # boroughs with the largest deviation from the citywide outcome mix
    gap_txt = ("Boroughs vs citywide mix", "–", "not enough borough data")
    all_n = mix.to_numpy().sum()
    known = [b_ for b_ in mix.index
             if str(b_) not in BOROUGH_JUNK and mix.loc[b_].sum() >= max(100, 0.01 * all_n)]
    if len(known) >= 2 and "Other" is not None:
        city = mix.sum(axis=0) / all_n * 100
        bp = mix.div(mix.sum(axis=1), axis=0) * 100
        diff = (bp.loc[known] - city).drop(columns=["Other"], errors="ignore")
        if diff.size:
            bb, cc = diff.abs().stack().idxmax()
            dv = diff.loc[bb, cc]
            if abs(dv) >= 3:
                gap_txt = ("Notable borough difference", f"{bb}: {short(cc, 20)}",
                           f"{bp.loc[bb, cc]:.0f}% vs {city[cc]:.0f}% citywide ({dv:+.1f} pp)")
            else:
                gap_txt = ("Notable borough difference", "Similar outcome mix",
                           f"largest gap vs citywide is only {abs(dv):.1f} pp")
    insight_card(ic[3], "🗺", *gap_txt)

    # ── Row 1 ──
    a, b = st.columns(2, gap="small")

    with a:   # 1. How requests were resolved
        t = vc.head(10)
        cats = [str(x) for x in t.index]
        vals = t.to_numpy()
        pct = vals / total * 100
        # every 2 consecutive bars share one colour: 1-2, 3-4, 5-6, 7-8, 9-10
        bar_cols = [CAT_PALETTE[min(i // 2, len(CAT_PALETTE) - 1)] for i in range(len(cats))]
        fig = go.Figure(go.Bar(
            x=vals, y=cats, orientation="h", marker_color=bar_cols,
            text=[f"{v:,} · {p:.1f}%" for v, p in zip(vals, pct)], textposition="outside",
            cliponaxis=False, customdata=pct,
            hovertemplate=("<b>%{y}</b><br>Requests: %{x:,}<br>"
                           "Share of all requests: %{customdata:.1f}%<extra></extra>")))
        sty(fig, title="How Requests Were Resolved (Top 10)",
            sub=" ", legend=False)
        fig.update_yaxes(autorange="reversed", title=None, tickmode="array", tickvals=cats,
                         ticktext=[wrap(c, 40) for c in cats])
        fig.update_xaxes(visible=False, range=[0, float(vals.max()) * 1.38])
        show(fig, "r_cat")

    with b:   # 2. Open requests by agency
        if not tot_open:
            st.info("No open requests for the selected filters.")
        else:
            t = ac.head(10)
            names = [str(x) for x in t.index]
            vals = t.to_numpy()
            share = vals / tot_open * 100
            lead = (f"{names[0]} holds {vals[0] / vals[1]:.1f}× the backlog of #2"
                    if len(vals) > 1 and vals[1] > 0 else "current backlog")
            fig = go.Figure(go.Bar(
                x=vals, y=names, orientation="h",
                marker_color=[C1 if i == 0 else MUTED_BAR for i in range(len(names))],
                text=[f"{v:,}" for v in vals], textposition="outside", cliponaxis=False,
                customdata=share,
                hovertemplate=("<b>%{y}</b><br>Open requests: %{x:,}<br>"
                               "Share of total open backlog: %{customdata:.1f}%<extra></extra>")))
            sty(fig, title="Open Requests by Agency",
                sub=f"{lead} · top 10 = {share.sum():.0f}% of backlog", legend=False)
            fig.update_yaxes(autorange="reversed", title=None, tickmode="array", tickvals=names,
                             ticktext=[wrap(n, 30) for n in names])
            fig.update_xaxes(visible=False, range=[0, float(vals.max()) * 1.2])
            show(fig, "r_open")

    # ── Row 2 ──
    a, b = st.columns([1.3, 1.7], gap="small")

    with a:   # 3. Outcome mix by borough (100% stacked, horizontal)
        stacked_100(mix, colors, H, "Resolution Outcome Mix by Borough",
                    " ", "r_catbor", horizontal=True)

    with b:   # 4. Median resolution time by category
        if g4.empty:
            st.info("No resolution-time data.")
        else:
            vmin, vmax = float(g4["med"].min()), float(g4["med"].max())
            use_log = bool((g4["med"] > 0).all() and vmax / vmin >= 50)
            cats = list(g4["res_cat"])
            from plotly.colors import sample_colorscale
            vals_ = g4["med"].to_numpy(dtype=float)
            z = np.log10(np.clip(vals_, 0.1, None)) if use_log else vals_
            z = (z - z.min()) / (z.max() - z.min()) if z.max() > z.min() else np.full_like(z, 0.5)
            bar_cols = sample_colorscale(SCALE, list(z))
            fig = go.Figure(go.Bar(
                x=g4["med"], y=cats, orientation="h", marker_color=bar_cols,
                text=[f"{m_:,.1f} h · n={int(n_):,}" for m_, n_ in zip(g4["med"], g4["n"])],
                textposition="outside", cliponaxis=False, customdata=g4[["n"]].to_numpy(),
                hovertemplate=("<b>%{y}</b><br>Median resolution: %{x:,.1f} h<br>"
                               "Requests with resolution time: %{customdata[0]:,}<extra></extra>"),
                showlegend=False))
            if pd.notna(ov):
                fig.add_shape(type="line", xref="x", yref="paper", x0=ov, x1=ov, y0=0, y1=1,
                              line=dict(color="rgba(255,255,255,.75)", width=1.5, dash="dot"))
                fig.add_trace(go.Scatter(x=[None], y=[None], mode="lines",
                                         line=dict(color="rgba(255,255,255,.75)", width=1.5, dash="dot"),
                                         name=f"Overall median: {ov:,.1f} h"))
            sty(fig, title="Median Resolution Time by Resolution Category",
                sub="slowest first" + (" · LOG scale" if use_log else ""),
                legend=pd.notna(ov))
            fig.update_layout(margin=dict(l=8, r=8, t=36, b=54 if pd.notna(ov) else 30))
            fig.update_yaxes(autorange="reversed", title=None, tickmode="array", tickvals=cats,
                             ticktext=[wrap(c, 40) for c in cats])
            if use_log:
                ticks = [t_ for t_ in (0.1, 1, 10, 100, 1000, 10000) if vmin / 3 <= t_ <= vmax * 3]
                fig.update_xaxes(type="log", tickvals=ticks,
                                 ticktext=[f"{t_:g}" for t_ in ticks],
                                 range=[float(np.log10(vmin)) - 0.3, float(np.log10(vmax)) + 0.7],
                                 title_text="Median resolution time (hours, log scale)",
                                 title_font=dict(size=11))
            else:
                fig.update_xaxes(range=[0, vmax * 1.45], title_text="Median resolution time (hours)",
                                 title_font=dict(size=11))
            show(fig, "r_box")


# ───────────────────────── App ─────────────────────────
set_style(BG_PATH, APP_BG_PATH)

try:
    data = load()
except Exception as e:
    st.error(f"Could not load data: {e}")
    st.stop()

with st.sidebar:
    fast = st.checkbox(f"Fast mode ({SAMPLE_ROWS // 1000}K sample)", value=False)
    EXCL0 = st.checkbox("Time Patterns: exclude 00:00 timestamps", value=False,
                        help="Many 311 records get 00:00:00 as a default time, which inflates "
                             "the midnight hour / Night bucket.")
    view_h = st.slider("Usable page height (px)", 480, 950, DEFAULT_VIEW_H, 10,
                       help="Raise it if there is empty space at the bottom, lower it if the page scrolls.")

hero()

PAGES = {
    "Overview": page_overview,
    "Complaints": page_complaint_agency,
    "Geography": page_geo,
    "Time Patterns": page_time,
    "Resolution": page_resolution,
    "Ask the Data": None, 
}

page = st.radio(
    "Choose Dashboard",
    list(PAGES.keys()),
    horizontal=True,
    key="dashboard_navigation",
    label_visibility="collapsed"
)

if page == "Ask the Data":
    render_ask_the_data()
    st.stop()

months = sorted(m for m in data["m_created"].cat.categories if str(m)[:2] == "20")
fc = st.columns(5, gap="small")
filters = {
    "m_created": fc[0].multiselect("📅 Date", months, placeholder="All"),
    "borough": fc[1].multiselect("📍 Borough", sorted(data["borough"].cat.categories),
                                 placeholder="All"),
    "agency": fc[2].multiselect("🏢 Agency", sorted(data["agency"].cat.categories),
                                placeholder="All"),
    "complaint": fc[3].multiselect("📄 Complaint Type", sorted(data["complaint"].cat.categories),
                                   placeholder="All"),
    "status": fc[4].multiselect("🗄 Status", sorted(data["status"].cat.categories),
                                placeholder="All"),
}
df = data
for col, vals in filters.items():
    if vals:
        df = df[df[col].isin(vals)]
if fast and len(df) > SAMPLE_ROWS:
    df = df.sample(SAMPLE_ROWS, random_state=1)

if df.empty:
    st.warning("No data for the selected filters.")
    st.stop()

# chart heights computed from the usable page height so that nothing scrolls
if page in ("Overview", "Time Patterns"):          # KPI row + two chart rows
    H = max(150, (view_h - 380) // 2)
elif page == "Resolution":                         # insight strip + two chart rows
    H = max(150, (view_h - 400) // 2)
else:
    H = max(170, (view_h - 300) // 2)

try:
    PAGES[page](df)
except Exception as e:
    st.error(f"Page '{page}' failed: {type(e).__name__}: {e}")
    st.exception(e)
