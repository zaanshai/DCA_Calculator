# Build a Full Interactive DCA (Dollar-Cost Averaging) Calculator & Visualiser Website

## Overview
Build a **browser-based interactive DCA calculator** in Python using **Streamlit** as the framework, **yfinance** for market data, **Plotly** for interactive charting, and **cpi** (or BLS data) for inflation adjustment. The entire app lives in a single streamlit project. No fees or commissions are modelled — this is a pure returns calculator.

---

## UI LAYOUT (Two-Panel Design)

The layout is a **fixed left sidebar + wide right content area**.

### LEFT PANEL (Sidebar — `st.sidebar`)
All user controls live here, stacked vertically in this order:

1. **Ticker Input**
   - A text input field where the user types any US stock/ETF ticker (e.g. AAPL, MSFT, TSLA, VOO, QQQ, BTC-USD).
   - Below the text input, show a few **quick-pick buttons/chips** for popular tickers: SPY, QQQ, AAPL, MSFT, TSLA, BTC-USD, AMZN, NVDA, GOOGL.
   - **Validation**: When the user enters a ticker, immediately validate it by attempting a small yfinance download. If invalid, show a red error: "❌ Invalid ticker symbol. Please check and try again." Do NOT proceed with calculations until a valid ticker is confirmed. Show a green "✅ {TICKER} — {Company Name}" confirmation when valid (use `yfinance.Ticker(symbol).info` to get the company name).

2. **Date Range (Start & End)**
   - Use `st.date_input` for both start and end dates.
   - **Default start**: 5 years ago from today. **Default end**: today.
   - **Edge case handling**: 
     - If the selected start date is before the stock's IPO/first available data, automatically clamp to the earliest available date and show an info message: "ℹ️ Data for {TICKER} only available from {earliest_date}. Start date adjusted."
     - If start ≥ end, show an error.
     - Weekend/holiday dates are fine to select — the engine will snap to the nearest trading day.

3. **DCA Amount**
   - `st.number_input` with label "Amount per investment ($)", min_value=1, default=100, step=50.
   - Dollar sign prefix in the label.

4. **Frequency**
   - `st.selectbox` with options: **Daily, Weekly, Bi-weekly (every 2 weeks), Monthly, Lump Sum (one-time)**.
   - Default: Monthly.
   - "Lump Sum" invests the entire (amount × number_of_periods) on day one as a single purchase — this is useful for comparison.

5. **Fractional Shares Toggle**
   - `st.toggle` labelled "Allow fractional shares", default ON.
   - When OFF: each purchase buys `floor(amount / price)` whole shares, and the leftover cash is **not** reinvested (it's lost/kept as cash). Display the total uninvested cash remainder in the metrics.
   - When ON: `amount / price` gives fractional units (e.g., 0.347 shares). This is the realistic modern brokerage experience.

6. **Inflation Adjustment**
   - `st.selectbox` labelled "Returns shown as" with options: **Nominal (unadjusted)** / **Real (inflation-adjusted)**.
   - Default: Nominal.
   - When "Real" is selected, adjust all portfolio values and final metrics using US CPI data. Use the `cpi` Python library (`pip install cpi`) which provides the Bureau of Labor Statistics CPI-U index. Deflate each data point's dollar value to the start date's dollars. If CPI data is unavailable for very recent months, use the last available CPI value and show a note.

7. **Comparison Asset**
   - `st.checkbox` "Compare with another asset", default OFF.
   - When checked, reveal a second ticker input + the same quick-pick chips (but now also include: **GLD** (Gold ETF), **SLV** (Silver ETF), **VOO** (S&P 500), **VTI** (Total Market), **QQQ** (Nasdaq 100), **BND** (Bonds), **BTC-USD**).
   - The comparison asset uses the **exact same** DCA parameters (amount, frequency, dates, fractional setting, inflation setting). The idea: "What if I had DCA'd into X instead of Y?"
   - Validate this ticker the same way as the primary.

8. **Metrics Summary Cards** (below controls, still in sidebar)
   - Display these as styled metric boxes at the bottom of the sidebar:
     - **Total Invested**: sum of all contributions (e.g., "$12,000")
     - **Portfolio Value**: current value of holdings (e.g., "$18,450")
     - **Total Return**: absolute dollar gain/loss AND percentage (e.g., "+$6,450 (+53.75%)")
     - **Average Cost Basis**: average price paid per share
     - If fractional shares OFF: **Uninvested Cash**: total cash that couldn't buy whole shares
   - If comparison is enabled, show a second set of metrics for the comparison asset, clearly labelled.
   - Use `st.metric` with `delta` parameter for the return (green for positive, red for negative).

---

### RIGHT PANEL (Main Content Area)

The right side is dominated by a **large interactive Plotly chart** with summary info above/below.

#### Chart Requirements

1. **Primary Chart: Portfolio Value Over Time**
   - X-axis: Date. Y-axis: Portfolio value in dollars.
   - **Primary asset line**: bold, coloured (e.g., blue). Labelled with ticker name.
   - **Comparison asset line** (if enabled): different colour (e.g., orange/red). Labelled with its ticker.
   - **Total invested line**: a dashed grey line showing cumulative money invested over time. This is a straight staircase (goes up by the DCA amount on each buy date). This lets the user visually see the crossover point where portfolio value exceeds invested amount.
   - **Shaded gain/loss region**: shade the area between the portfolio value line and the invested line — green when portfolio > invested (profit), red when portfolio < invested (loss).

2. **Buy Point Markers**
   - On the portfolio value line, place a **small circle marker (●)** at every date where a purchase was made.
   - Style: small dots (size ~6px), slightly transparent, matching the line colour.
   - **On hover over any buy marker**, show a tooltip with:
     - Date of purchase
     - Price paid per share on that date
     - Number of shares/units bought
     - Dollar amount invested that day
     - Cumulative shares owned after this purchase
     - Portfolio value at that point

3. **Interactive Features (Plotly built-in + custom)**
   - **Zoom**: scroll-to-zoom and box-select zoom (Plotly default).
   - **Pan**: drag to pan when zoomed in.
   - **Crosshair / vertical line**: use Plotly's `hovermode='x unified'` so a vertical line follows the cursor across the chart, showing values for ALL lines at that date.
   - **Range slider**: add a small range selector below the chart (`rangeslider`) so users can drag to select a sub-range.
   - **Range buttons**: above the chart, add quick range buttons: 1M, 3M, 6M, YTD, 1Y, 5Y, ALL.
   - **Hover tooltips**: on any point of any line, show: Date, Portfolio Value, Total Invested, Return %, and (for the asset lines) the underlying stock price that day.
   - **Legend**: clickable legend to toggle lines on/off.

4. **Chart Styling**
   - Clean white background, no grid clutter. Light grey gridlines.
   - Responsive width (fills the right panel).
   - Title: "DCA into {TICKER} — {start_date} to {end_date}"
   - Use `st.plotly_chart(fig, use_container_width=True)` for full-width rendering.

#### Below the Chart

- A **summary sentence** in natural language, e.g.:
  > "If you had invested $100 monthly into AAPL from Jan 2019 to Jun 2025, you would have invested $7,800 total and your portfolio would be worth $14,230 — a return of +82.4%."
- If comparison is enabled, add a second sentence:
  > "The same strategy into SPY would have returned +61.2% ($12,573), underperforming AAPL by 21.2 percentage points."

---

## CALCULATION ENGINE (Core Logic)

### DCA Calculation Steps

```
Input: ticker, start_date, end_date, amount, frequency, fractional_shares, inflation_adjust

1. Fetch adjusted close prices from yfinance for the full date range.
   - Use `yf.download(ticker, start=start_date, end=end_date, auto_adjust=True)`
   - `auto_adjust=True` gives prices adjusted for splits and dividends — critical for accuracy.

2. Generate the schedule of buy dates based on frequency:
   - Daily: every trading day
   - Weekly: every Monday (or next trading day if Monday is a holiday)
   - Bi-weekly: every other Monday
   - Monthly: first trading day of each month
   - Lump Sum: only the start date (invest amount × number_of_would_be_periods all at once)

3. For each buy date:
   - Find the price on that date (if market was closed, use the next available trading day's price — forward-fill)
   - Calculate shares bought:
     - Fractional ON: shares = amount / price
     - Fractional OFF: shares = floor(amount / price), remainder = amount - (shares × price)
   - Accumulate total shares, total invested, total remainder

4. For every trading day in the range (not just buy dates):
   - portfolio_value = cumulative_shares_owned × price_on_that_day
   - total_invested = cumulative amount contributed up to that day

5. If inflation_adjust is ON:
   - Load CPI-U monthly data
   - For each date, calculate the deflator: CPI(start_date) / CPI(current_date)
   - Multiply portfolio_value and total_invested by the deflator
   - This converts everything to "start-date dollars"

6. Compute summary metrics:
   - total_invested (sum of all contributions)
   - final_value (portfolio value on end_date)
   - total_return_pct = (final_value - total_invested) / total_invested × 100
   - total_return_abs = final_value - total_invested
   - avg_cost_basis = total_invested / total_shares
   - best_buy (date + price of the cheapest purchase)
   - worst_buy (date + price of the most expensive purchase)
   - max_drawdown (largest peak-to-trough decline in portfolio value)
   - if not fractional: total uninvested cash
```

### Edge Cases to Handle
- **Stock didn't exist for full range**: clamp start date, notify user.
- **Ticker delisted or has gaps**: forward-fill missing prices; if large gaps exist (>30 days), warn user.
- **Very recent dates**: yfinance may not have today's close yet — use the last available date.
- **Lump sum mode**: invest all money on day 1. Total invested = amount × (number of periods that WOULD have occurred). This makes the comparison fair — same total dollars, different strategy.
- **Dividends**: already accounted for via adjusted close prices. Note this in the UI: "Returns include reinvested dividends (via adjusted prices)."
- **Splits**: already handled by adjusted close.

---

## TECHNICAL IMPLEMENTATION

### Dependencies
```
streamlit
yfinance
plotly
pandas
numpy
cpi
```

### Caching Strategy
- Use `@st.cache_data(ttl=3600)` for yfinance downloads (cache for 1 hour).
- Use `@st.cache_data` for CPI data (changes monthly, cache indefinitely per session).
- Cache by (ticker, start_date, end_date) tuple.

### File Structure
```
dca_calculator/
├── app.py              # Main Streamlit app — UI layout, controls, wiring
├── data_fetcher.py     # yfinance wrapper, ticker validation, CPI data loading
├── dca_engine.py       # Core DCA calculation logic
├── chart_builder.py    # Plotly figure construction
├── requirements.txt    # All dependencies
└── README.md           # Setup instructions
```

### Key Implementation Notes
- `yfinance` sometimes returns MultiIndex columns when downloading a single ticker. Handle this: if columns are MultiIndex, flatten them or select the 'Close' column properly.
- For the CPI library: run `cpi.update()` on first use to pull latest data. Wrap in try/except in case BLS is down. Fall back to nominal if CPI fetch fails.
- Plotly figure should use `go.Figure()` with `go.Scatter` traces (not plotly express) for full control over markers, hover templates, and styling.
- For buy markers, use a separate `go.Scatter` trace with `mode='markers'` plotted only at buy dates, overlaid on the portfolio value line.
- Set `fig.update_layout(hovermode='x unified')` for the vertical crosshair.
- Add range selector buttons via `fig.update_xaxes(rangeselector=dict(buttons=[...]))`.
- Add range slider via `fig.update_xaxes(rangeslider=dict(visible=True))`.

### Running
```bash
streamlit run app.py
```

---

## ADDITIONAL UX POLISH

1. **Loading state**: Wrap the calculation and chart rendering in `with st.spinner("Fetching data and calculating returns...")` so the user sees feedback during yfinance downloads.

2. **Error handling**: 
   - Network errors from yfinance: "⚠️ Could not fetch data. Check your internet connection."
   - Empty data: "⚠️ No price data found for {TICKER} in this date range."
   - All errors should be user-friendly, never show raw tracebacks.

3. **Number formatting**: Use locale-aware formatting — "$12,450.32" not "12450.32". Percentages to 2 decimal places.

4. **Responsive chart**: The Plotly chart should be `use_container_width=True` and have a reasonable height (~600px).

5. **"How to read this" expander**: Below the chart, add a `st.expander("ℹ️ How to read this chart")` with a short explanation of what the lines mean, what adjusted close means, what the buy markers represent, and a note that fees/taxes are not included.

6. **Sidebar footer**: At the very bottom of the sidebar, add small text: "Data from Yahoo Finance. Adjusted for splits & dividends. Fees & taxes not included. Not financial advice."

---

## SUMMARY OF ALL FEATURES

- [x] Any US stock/ETF/crypto ticker via yfinance
- [x] Date range with validation and IPO clamping
- [x] DCA frequencies: daily, weekly, bi-weekly, monthly, lump sum
- [x] Fractional shares toggle (whole shares track uninvested cash)
- [x] Nominal vs inflation-adjusted (real) returns via CPI
- [x] Comparison with a second asset (ETFs, gold, silver, indexes, etc.)
- [x] Interactive Plotly chart with zoom, pan, crosshair, range slider, range buttons
- [x] Buy-point markers with rich hover tooltips
- [x] Shaded profit/loss region between portfolio value and invested amount
- [x] Summary metrics: total invested, portfolio value, return %, avg cost basis
- [x] Natural language summary sentence
- [x] Ticker validation with company name confirmation
- [x] Holiday/weekend handling (snap to next trading day)
- [x] Adjusted close prices (dividends + splits accounted for)
- [x] No fees modelled (explicitly stated in UI)
- [x] Caching for performance
- [x] Full error handling and user feedback

Build this as a complete, working Streamlit application. All files, all logic, ready to run with `streamlit run app.py`.
