import streamlit as st
import requests
import pandas as pd
import numpy as np
import plotly.graph_objects as go
from datetime import date, timedelta
import math
import os

try:
    import yfinance as yf
    from curl_cffi import requests as curl_requests
    YF_AVAILABLE = True
except ImportError:
    YF_AVAILABLE = False

try:
    import cpi
    CPI_AVAILABLE = True
except ImportError:
    CPI_AVAILABLE = False

st.set_page_config(
    page_title="DCA Calculator",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown("""
<style>
    .main .block-container { padding-top: 1.5rem; padding-bottom: 2rem; }
    div[data-testid="stSidebar"] { min-width: 320px; max-width: 360px; }
    .summary-sentence {
        background: #f0f4ff;
        border-radius: 8px;
        padding: 14px 18px;
        font-size: 1rem;
        line-height: 1.6;
        margin-bottom: 12px;
    }
    .sidebar-footer { font-size: 0.7rem; color: #999; text-align: center; padding-top: 12px; }
    .stButton > button { font-size: 0.78rem; padding: 3px 10px; }
</style>
""", unsafe_allow_html=True)


# ── Tiingo data fetching ───────────────────────────────────────────────────────

TIINGO_BASE = "https://api.tiingo.com"


def get_api_key():
    key = os.environ.get("TIINGO_API_KEY", "")
    if not key:
        try:
            key = st.secrets.get("TIINGO_API_KEY", "")
        except Exception:
            pass
    if not key:
        key = st.session_state.get("tiingo_api_key", "")
    return key


def _is_crypto(ticker):
    return "-" in ticker


def _crypto_ticker(ticker):
    return ticker.lower().replace("-", "")


@st.cache_data(ttl=3600)
def fetch_prices(ticker, start, end, api_key):
    # Try yfinance first (impersonates Chrome to avoid rate limits)
    if YF_AVAILABLE:
        try:
            session = curl_requests.Session(impersonate="chrome")
            df = yf.download(ticker, start=start, end=end + timedelta(days=1),
                             session=session, progress=False)
            if not df.empty:
                if isinstance(df.columns, pd.MultiIndex):
                    df.columns = df.columns.get_level_values(0)
                col = "Close" if "Close" in df.columns else df.columns[0]
                return df[col].dropna()
        except Exception:
            pass  # fall through to Tiingo

    # Tiingo fallback
    if not api_key:
        return pd.Series(dtype=float)

    headers = {"Authorization": f"Token {api_key}", "Content-Type": "application/json"}
    try:
        if _is_crypto(ticker):
            url = f"{TIINGO_BASE}/tiingo/crypto/prices"
            params = {
                "tickers": _crypto_ticker(ticker),
                "startDate": start.isoformat(),
                "endDate": (end + timedelta(days=1)).isoformat(),
                "resampleFreq": "1Day",
            }
            resp = requests.get(url, headers=headers, params=params, timeout=30)
            if resp.status_code == 404:
                return pd.Series(dtype=float)
            resp.raise_for_status()
            data = resp.json()
            if not data or not data[0].get("priceData"):
                return pd.Series(dtype=float)
            df = pd.DataFrame(data[0]["priceData"])
            df["date"] = pd.to_datetime(df["date"]).dt.tz_localize(None)
            df = df.set_index("date").sort_index()
            return df["close"].dropna()
        else:
            url = f"{TIINGO_BASE}/tiingo/daily/{ticker.upper()}/prices"
            params = {
                "startDate": start.isoformat(),
                "endDate": (end + timedelta(days=1)).isoformat(),
                "resampleFreq": "daily",
            }
            resp = requests.get(url, headers=headers, params=params, timeout=30)
            if resp.status_code == 404:
                return pd.Series(dtype=float)
            resp.raise_for_status()
            data = resp.json()
            if not data:
                return pd.Series(dtype=float)
            df = pd.DataFrame(data)
            df["date"] = pd.to_datetime(df["date"]).dt.tz_localize(None)
            df = df.set_index("date").sort_index()
            return df["adjClose"].dropna()
    except Exception:
        return pd.Series(dtype=float)


@st.cache_data
def load_cpi():
    if not CPI_AVAILABLE:
        return None
    try:
        cpi.update()
        return True
    except Exception:
        return None


# ── DCA engine ────────────────────────────────────────────────────────────────

def generate_buy_dates(prices, frequency, start, end):
    trading_days = prices.index
    if frequency == "Daily":
        return trading_days
    elif frequency == "Weekly":
        candidates = pd.date_range(start=start, end=end, freq="W-MON")
    elif frequency == "Bi-weekly":
        candidates = pd.date_range(start=start, end=end, freq="2W-MON")
    elif frequency == "Monthly":
        candidates = pd.date_range(start=start, end=end, freq="MS")
    else:
        candidates = pd.DatetimeIndex([pd.Timestamp(start)])

    buy_dates = []
    for d in candidates:
        future = trading_days[trading_days >= d]
        if not future.empty:
            buy_dates.append(future[0])
    return pd.DatetimeIndex(buy_dates)


def run_dca(prices, buy_dates, amount, fractional, frequency):
    total_shares = 0.0
    total_remainder = 0.0
    buy_log = []

    for bd in buy_dates:
        if bd not in prices.index:
            continue
        price = float(prices[bd])
        if fractional:
            shares = amount / price
            remainder = 0.0
        else:
            shares = math.floor(amount / price)
            remainder = amount - shares * price

        total_shares += shares
        total_remainder += remainder

        buy_log.append({
            "date": bd,
            "price": price,
            "shares": shares,
            "amount_invested": amount - remainder if not fractional else amount,
            "cum_shares": total_shares,
        })

    buy_df = pd.DataFrame(buy_log).set_index("date") if buy_log else pd.DataFrame()

    daily_shares = pd.Series(0.0, index=prices.index)
    daily_invested = pd.Series(0.0, index=prices.index)
    cum_shares = 0.0
    cum_invested = 0.0
    buy_date_set = set(buy_df.index) if not buy_df.empty else set()

    for d in prices.index:
        if d in buy_date_set:
            row = buy_df.loc[d]
            if isinstance(row, pd.DataFrame):
                row = row.iloc[0]
            cum_shares += float(row["shares"])
            cum_invested += float(row["amount_invested"])
        daily_shares[d] = cum_shares
        daily_invested[d] = cum_invested

    portfolio_series = daily_shares * prices
    final_value = cum_shares * float(prices.iloc[-1])

    total_invested = cum_invested
    avg_cost = total_invested / cum_shares if cum_shares > 0 else 0

    rolling_max = portfolio_series.cummax()
    drawdown = (portfolio_series - rolling_max) / rolling_max
    max_drawdown = float(drawdown.min()) * 100

    best_buy = min(buy_log, key=lambda x: x["price"]) if buy_log else None
    worst_buy = max(buy_log, key=lambda x: x["price"]) if buy_log else None

    return {
        "portfolio_series": portfolio_series,
        "invested_series": daily_invested,
        "buy_log": buy_log,
        "total_invested": total_invested,
        "total_shares": cum_shares,
        "final_value": final_value,
        "avg_cost": avg_cost,
        "total_remainder": total_remainder,
        "max_drawdown": max_drawdown,
        "best_buy": best_buy,
        "worst_buy": worst_buy,
    }


def apply_inflation(series, ref_date):
    if not CPI_AVAILABLE:
        return series
    try:
        adjusted = series.copy()
        ref_cpi = cpi.get(ref_date)
        for d in series.index:
            try:
                d_cpi = cpi.get(d.date())
            except Exception:
                d_cpi = cpi.get(cpi.LATEST_YEAR)
            if d_cpi and d_cpi > 0:
                adjusted[d] = series[d] * (ref_cpi / d_cpi)
        return adjusted
    except Exception:
        return series


# ── Chart ─────────────────────────────────────────────────────────────────────

def build_chart(result, ticker, start, end, compare_result=None, compare_ticker=None, inflation=False):
    portfolio = result["portfolio_series"]
    invested = result["invested_series"]
    buy_log = result["buy_log"]

    fig = go.Figure()

    fig.add_trace(go.Scatter(
        x=portfolio.index, y=portfolio.where(portfolio >= invested),
        fill="tonexty", fillcolor="rgba(76,175,80,0.12)",
        line=dict(width=0), showlegend=False, hoverinfo="skip", name="_gain_fill"
    ))
    fig.add_trace(go.Scatter(
        x=invested.index, y=invested,
        fill=None, line=dict(width=0), showlegend=False, hoverinfo="skip", name="_invested_base"
    ))
    fig.add_trace(go.Scatter(
        x=invested.index, y=invested,
        mode="lines",
        line=dict(color="#999", dash="dash", width=1.5),
        name="Total Invested",
        hovertemplate="<b>Invested</b>: $%{y:,.2f}<extra></extra>",
    ))
    fig.add_trace(go.Scatter(
        x=portfolio.index, y=portfolio,
        mode="lines",
        line=dict(color="#1565C0", width=2.5),
        name=ticker,
        hovertemplate="<b>" + ticker + "</b>: $%{y:,.2f}<extra></extra>",
    ))

    if buy_log:
        buy_df = pd.DataFrame(buy_log)
        buy_vals = [float(portfolio[d]) if d in portfolio.index else np.nan for d in buy_df["date"]]
        fig.add_trace(go.Scatter(
            x=buy_df["date"], y=buy_vals,
            mode="markers",
            marker=dict(color="#1565C0", size=5, opacity=0.6),
            name=f"{ticker} buy points",
            customdata=np.column_stack([
                buy_df["price"].round(2),
                buy_df["shares"].round(4),
                buy_df["amount_invested"].round(2),
                buy_df["cum_shares"].round(4),
            ]),
            hovertemplate=(
                "<b>Buy: %{x|%Y-%m-%d}</b><br>"
                "Price: $%{customdata[0]:,.2f}<br>"
                "Shares bought: %{customdata[1]:,.4f}<br>"
                "Amount: $%{customdata[2]:,.2f}<br>"
                "Cumulative shares: %{customdata[3]:,.4f}<br>"
                "Portfolio value: $%{y:,.2f}<extra></extra>"
            ),
        ))

    if compare_result and compare_ticker:
        cport = compare_result["portfolio_series"]
        fig.add_trace(go.Scatter(
            x=cport.index, y=cport,
            mode="lines",
            line=dict(color="#E65100", width=2),
            name=compare_ticker,
            hovertemplate="<b>" + compare_ticker + "</b>: $%{y:,.2f}<extra></extra>",
        ))
        cbuy_log = compare_result["buy_log"]
        if cbuy_log:
            cbuy_df = pd.DataFrame(cbuy_log)
            cbuy_vals = [float(cport[d]) if d in cport.index else np.nan for d in cbuy_df["date"]]
            fig.add_trace(go.Scatter(
                x=cbuy_df["date"], y=cbuy_vals,
                mode="markers",
                marker=dict(color="#E65100", size=5, opacity=0.6),
                name=f"{compare_ticker} buy points",
                customdata=np.column_stack([
                    cbuy_df["price"].round(2),
                    cbuy_df["shares"].round(4),
                    cbuy_df["amount_invested"].round(2),
                    cbuy_df["cum_shares"].round(4),
                ]),
                hovertemplate=(
                    "<b>Buy: %{x|%Y-%m-%d}</b><br>"
                    "Price: $%{customdata[0]:,.2f}<br>"
                    "Shares bought: %{customdata[1]:,.4f}<br>"
                    "Amount: $%{customdata[2]:,.2f}<br>"
                    "Cumulative shares: %{customdata[3]:,.4f}<br>"
                    "Portfolio value: $%{y:,.2f}<extra></extra>"
                ),
            ))

    inflation_note = " (inflation-adjusted)" if inflation else ""
    fig.update_layout(
        title=dict(
            text=f"DCA into {ticker} — {start.strftime('%b %Y')} to {end.strftime('%b %Y')}{inflation_note}",
            font=dict(size=16),
        ),
        hovermode="x unified",
        plot_bgcolor="white",
        paper_bgcolor="white",
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0),
        margin=dict(l=0, r=0, t=60, b=0),
        height=560,
        yaxis=dict(
            title="Portfolio Value (USD)",
            tickprefix="$",
            tickformat=",.0f",
            gridcolor="#f0f0f0",
            zerolinecolor="#e0e0e0",
        ),
        xaxis=dict(
            showgrid=False,
            rangeselector=dict(buttons=[
                dict(count=1, label="1M", step="month", stepmode="backward"),
                dict(count=3, label="3M", step="month", stepmode="backward"),
                dict(count=6, label="6M", step="month", stepmode="backward"),
                dict(count=1, label="YTD", step="year", stepmode="todate"),
                dict(count=1, label="1Y", step="year", stepmode="backward"),
                dict(count=5, label="5Y", step="year", stepmode="backward"),
                dict(step="all", label="ALL"),
            ]),
            rangeslider=dict(visible=True, thickness=0.05),
        ),
    )
    return fig


# ── Helpers ───────────────────────────────────────────────────────────────────

def fmt_dollar(v):
    return f"${v:,.2f}"

def fmt_pct(v):
    sign = "+" if v >= 0 else ""
    return f"{sign}{v:.2f}%"

def show_metrics(result, fractional):
    ti = result["total_invested"]
    fv = result["final_value"]
    ret_abs = fv - ti
    ret_pct = (ret_abs / ti * 100) if ti > 0 else 0
    st.metric("Total Invested", fmt_dollar(ti))
    st.metric("Portfolio Value", fmt_dollar(fv))
    st.metric("Total Return", fmt_dollar(fv), delta=f"{fmt_pct(ret_pct)} ({fmt_dollar(ret_abs)})")
    st.metric("Avg Cost Basis", fmt_dollar(result["avg_cost"]))
    st.metric("Max Drawdown", fmt_pct(result["max_drawdown"]))
    if not fractional:
        st.metric("Uninvested Cash", fmt_dollar(result["total_remainder"]))


# ── Main ──────────────────────────────────────────────────────────────────────

def main():
    with st.sidebar:
        st.title("DCA Calculator")
        st.markdown("---")

        # Optional Tiingo key (used as fallback if yfinance fails)
        api_key = get_api_key()
        if not api_key:
            with st.expander("Tiingo API key (optional fallback)"):
                entered = st.text_input("Paste your Tiingo API key", type="password",
                                        help="Only needed if Yahoo Finance is unavailable. Free at tiingo.com.")
                if entered:
                    st.session_state["tiingo_api_key"] = entered
                    st.rerun()
                st.caption("[Get a free key at tiingo.com](https://www.tiingo.com/account/api/token)")

        st.markdown("---")

        st.subheader("Asset")
        ticker_input = st.text_input("Ticker symbol", value="SPY", max_chars=12).upper().strip()

        st.caption("Quick picks:")
        quick_cols = st.columns(3)
        quick_tickers = ["SPY", "QQQ", "AAPL", "MSFT", "TSLA", "BTC-USD", "AMZN", "NVDA", "GOOGL"]
        for i, qt in enumerate(quick_tickers):
            if quick_cols[i % 3].button(qt, key=f"q_{qt}"):
                st.session_state["_ticker_override"] = qt

        if "_ticker_override" in st.session_state:
            ticker_input = st.session_state["_ticker_override"]

        st.markdown("---")

        st.subheader("Date Range")
        default_start = date.today() - timedelta(days=5 * 365)
        start_date = st.date_input("Start date", value=default_start, max_value=date.today())
        end_date = st.date_input("End date", value=date.today(), max_value=date.today())

        st.markdown("---")

        st.subheader("Investment Parameters")
        amount = st.number_input("Amount per investment ($)", min_value=1.0, value=100.0, step=50.0)
        frequency = st.selectbox("Frequency",
                                  ["Monthly", "Weekly", "Bi-weekly", "Daily", "Lump Sum"], index=0)
        fractional = st.toggle("Allow fractional shares", value=True)

        st.markdown("---")

        st.subheader("Returns Display")
        inflation_mode = st.selectbox("Returns shown as",
                                       ["Nominal (unadjusted)", "Real (inflation-adjusted)"], index=0)
        use_inflation = inflation_mode.startswith("Real")
        if use_inflation and not CPI_AVAILABLE:
            st.warning("Install the cpi library for inflation adjustment.")
            use_inflation = False

        st.markdown("---")

        st.subheader("Compare Assets")
        compare_enabled = st.checkbox("Compare with another asset", value=False)
        compare_ticker_input = ""
        if compare_enabled:
            compare_ticker_input = st.text_input("Comparison ticker", value="QQQ",
                                                  max_chars=12).upper().strip()
            st.caption("Quick picks:")
            cq_cols = st.columns(3)
            cq_tickers = ["SPY", "QQQ", "GLD", "SLV", "VOO", "VTI", "BND", "BTC-USD", "NVDA"]
            for i, ct in enumerate(cq_tickers):
                if cq_cols[i % 3].button(ct, key=f"cq_{ct}"):
                    compare_ticker_input = ct

        st.markdown("---")
        st.markdown(
            '<p class="sidebar-footer">Data from Tiingo · Adjusted for splits &amp; dividends · '
            'Fees &amp; taxes not included · Not financial advice.</p>',
            unsafe_allow_html=True,
        )

    if start_date >= end_date:
        st.error("Start date must be before end date.")
        return

    with st.spinner(f"Fetching data for {ticker_input}..."):
        prices = fetch_prices(ticker_input, start_date, end_date, api_key)

    if prices.empty:
        st.error(f"No data found for {ticker_input}. Check the ticker symbol and try again.")
        return

    st.success(f"{ticker_input} loaded successfully")

    earliest = prices.index[0].date()
    if earliest > start_date:
        st.info(f"Data for {ticker_input} only available from {earliest}. Start date adjusted.")
        start_date = earliest

    gaps = prices.index.to_series().diff().dt.days.dropna()
    if (gaps > 30).any():
        st.warning(f"Large gaps in price data for {ticker_input}. Results may be approximate.")

    compare_prices = pd.Series(dtype=float)
    if compare_enabled and compare_ticker_input:
        with st.spinner(f"Fetching data for {compare_ticker_input}..."):
            compare_prices = fetch_prices(compare_ticker_input, start_date, end_date, api_key)
        if compare_prices.empty:
            st.error(f"No data found for {compare_ticker_input}. Comparison disabled.")
            compare_enabled = False

    if use_inflation:
        load_cpi()

    with st.spinner("Calculating returns..."):
        buy_dates = generate_buy_dates(prices, frequency, start_date, end_date)

        if frequency == "Lump Sum":
            normal_dates = generate_buy_dates(prices, "Monthly", start_date, end_date)
            invest_amount = amount * len(normal_dates)
        else:
            invest_amount = amount

        result = run_dca(prices, buy_dates, invest_amount, fractional, frequency)

        if use_inflation:
            result["portfolio_series"] = apply_inflation(result["portfolio_series"], start_date)
            result["invested_series"] = apply_inflation(result["invested_series"], start_date)
            result["final_value"] = float(result["portfolio_series"].iloc[-1])
            result["total_invested"] = float(result["invested_series"].iloc[-1])

        compare_result = None
        if compare_enabled and not compare_prices.empty:
            cbuy_dates = generate_buy_dates(compare_prices, frequency, start_date, end_date)
            compare_result = run_dca(compare_prices, cbuy_dates, invest_amount, fractional, frequency)
            if use_inflation:
                compare_result["portfolio_series"] = apply_inflation(
                    compare_result["portfolio_series"], start_date)
                compare_result["invested_series"] = apply_inflation(
                    compare_result["invested_series"], start_date)
                compare_result["final_value"] = float(compare_result["portfolio_series"].iloc[-1])
                compare_result["total_invested"] = float(compare_result["invested_series"].iloc[-1])

    with st.sidebar:
        st.markdown("---")
        st.subheader(f"{ticker_input} Results")
        show_metrics(result, fractional)
        if compare_result:
            st.markdown("---")
            st.subheader(f"{compare_ticker_input} Results")
            show_metrics(compare_result, fractional)

    fig = build_chart(
        result, ticker_input, start_date, end_date,
        compare_result=compare_result,
        compare_ticker=compare_ticker_input if compare_enabled and compare_result else None,
        inflation=use_inflation,
    )
    st.plotly_chart(fig, use_container_width=True)

    ti = result["total_invested"]
    fv = result["final_value"]
    ret_pct = (fv - ti) / ti * 100 if ti > 0 else 0
    infl_note = " (in today's dollars)" if use_inflation else ""

    summary = (
        f"If you had invested **{fmt_dollar(amount)}** {frequency.lower()} into **{ticker_input}** "
        f"from **{start_date.strftime('%b %Y')}** to **{end_date.strftime('%b %Y')}**, "
        f"you would have invested **{fmt_dollar(ti)}** total and your portfolio would be worth "
        f"**{fmt_dollar(fv)}**{infl_note} — a return of **{fmt_pct(ret_pct)}**."
    )
    st.markdown(f'<div class="summary-sentence">{summary}</div>', unsafe_allow_html=True)

    if compare_result:
        cti = compare_result["total_invested"]
        cfv = compare_result["final_value"]
        cret_pct = (cfv - cti) / cti * 100 if cti > 0 else 0
        diff = cret_pct - ret_pct
        perf_word = "outperforming" if cret_pct > ret_pct else "underperforming"
        compare_summary = (
            f"The same strategy into **{compare_ticker_input}** would have returned "
            f"**{fmt_pct(cret_pct)}** (**{fmt_dollar(cfv)}**), "
            f"{perf_word} {ticker_input} by **{abs(diff):.2f} percentage points**."
        )
        st.markdown(f'<div class="summary-sentence">{compare_summary}</div>', unsafe_allow_html=True)

    with st.expander("How to read this chart"):
        st.markdown("""
**Blue line** — your portfolio's total value over time. Dividends are baked into adjusted prices.

**Dashed grey line** — cumulative cash you have put in. When the blue line crosses above this, your investment is in profit.

**Green shading** — profit zone (portfolio above invested amount).

**Dots on the line** — each individual purchase. Hover over them to see price paid, shares bought, and portfolio value at that moment.

Adjusted close prices include stock splits and dividends automatically.

Fees and taxes are not modelled.

Lump Sum mode invests the equivalent total all on day one for a fair comparison to a DCA strategy.
        """)

    with st.expander("Detailed statistics"):
        rb = result.get("best_buy")
        rw = result.get("worst_buy")
        rows = {
            "Total shares owned": f"{result['total_shares']:,.4f}",
            "Average cost basis": fmt_dollar(result["avg_cost"]),
            "Max drawdown": fmt_pct(result["max_drawdown"]),
            "Number of purchases": str(len(result["buy_log"])),
        }
        if rb:
            rows["Best buy"] = f"{rb['date'].strftime('%Y-%m-%d')} @ {fmt_dollar(rb['price'])}"
        if rw:
            rows["Worst buy"] = f"{rw['date'].strftime('%Y-%m-%d')} @ {fmt_dollar(rw['price'])}"
        if not fractional:
            rows["Uninvested cash (whole-shares mode)"] = fmt_dollar(result["total_remainder"])
        st.table(pd.DataFrame(rows.items(), columns=["Metric", "Value"]).set_index("Metric"))


if __name__ == "__main__":
    main()
