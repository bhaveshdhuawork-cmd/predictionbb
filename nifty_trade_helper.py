# nifty_trade_helper.py
import time
import math
import requests
import numpy as np
import pandas as pd
import yfinance as yf
import matplotlib.pyplot as plt
from scipy import stats

# Optional: Kite Connect (Zerodha) example import - only if you have api_key/secret and account
try:
    from kiteconnect import KiteConnect
    KITE_AVAILABLE = True
except Exception:
    KITE_AVAILABLE = False

# -------------------------
# CONFIG
# -------------------------
TICKER = "^NSEI"          # Yahoo ticker for NIFTY 50
LOOKBACK_PERIODS = 60     # number of recent periods (minutes/days depending on interval)
INTERVAL = "1m"           # supported by yfinance: '1m', '2m', '5m', '15m', '1h', '1d' (note: 1m intraday may be limited)
USE_BROKER_API = False    # set True if you will use Kite/Upstox broker API for option chain
# Broker credentials (if using)
KITE_API_KEY = "<your_kite_api_key>"
KITE_API_SECRET = "<your_kite_api_secret>"
KITE_ACCESS_TOKEN = "<your_kite_access_token>"  # obtain after login flow / session

# NSE option chain JSON endpoint (unofficial) - we use this as fallback
NSE_OPTION_CHAIN_URL = "https://www.nseindia.com/api/option-chain-indices?symbol=NIFTY"

# -------------------------
# Utilities
# -------------------------
def get_nifty_prices_yfinance(ticker=TICKER, period='1d', interval=INTERVAL, lookback=LOOKBACK_PERIODS):
    """
    Fetch recent price data using yfinance.
    period can be '1d', '5d', '7d', etc. interval '1m', '5m', '15m', '1h', '1d'.
    Returns DataFrame with DatetimeIndex and columns: Open, High, Low, Close, Volume
    """
    # yfinance may block very short intervals without appropriate permissions; handle exceptions.
    tk = yf.Ticker(ticker)
    df = tk.history(period=period, interval=interval)
    if df.empty:
        raise RuntimeError("yfinance returned empty dataframe. Check ticker/interval/permissions.")
    # keep last 'lookback' rows
    df = df.tail(lookback)
    return df

def slope_from_prices(series):
    """
    Compute linear slope (units: price per index-step) using least squares.
    Returns slope, intercept, r_value
    """
    y = np.array(series)
    x = np.arange(len(y))
    slope, intercept, r_value, p_value, std_err = stats.linregress(x, y)
    return slope, intercept, r_value

def get_nse_option_chain_scrape():
    """
    Fetch option chain JSON from NSE website as fallback.
    NOTE: NSE may block requests without proper headers. We'll use a minimal header set.
    """
    headers = {
        "User-Agent": "Mozilla/5.0 (compatible; TradeHelper/1.0; +https://example.com)",
        "Accept-Language": "en-US,en;q=0.9",
        "Accept": "application/json, text/plain, */*",
        "Referer": "https://www.nseindia.com/"
    }
    session = requests.Session()
    # first visit homepage to establish cookies
    session.get("https://www.nseindia.com", headers=headers, timeout=10)
    resp = session.get(NSE_OPTION_CHAIN_URL, headers=headers, timeout=10)
    resp.raise_for_status()
    data = resp.json()
    return data

def parse_option_chain_for_strikes(option_chain_json):
    """
    From NSE option-chain JSON parse available strikes into a DataFrame.
    Returns DataFrame with strike, CE (dict or None), PE (dict or None)
    """
    records = []
    for rec in option_chain_json.get("records", {}).get("data", []):
        strike = rec.get("strikePrice")
        ce = rec.get("CE")
        pe = rec.get("PE")
        records.append({
            "strike": strike,
            "CE": ce,
            "PE": pe
        })
    df = pd.DataFrame(records).sort_values("strike").reset_index(drop=True)
    return df

def choose_recommended_strike(option_df, underlying_price, direction="UP", preference="ATM"):
    """
    Simple rules:
     - direction: "UP" -> consider Calls; "DOWN" -> consider Puts
     - preference: "ATM" or "OTM" (choose ATM if available; else nearest OTM)
    Returns selected strike row and a simple textual reason.
    """
    # find ATM strike (closest)
    strikes = option_df['strike'].values
    idx = (np.abs(strikes - underlying_price)).argmin()
    atm_strike = strikes[idx]
    if preference == "ATM":
        selected_strike = atm_strike
    else:
        # OTM: if UP choose strike above ATM; if DOWN choose below ATM
        if direction == "UP":
            candidates = strikes[strikes >= underlying_price]
            selected_strike = candidates[0] if len(candidates)>0 else atm_strike
        else:
            candidates = strikes[strikes <= underlying_price]
            selected_strike = candidates[-1] if len(candidates)>0 else atm_strike

    row = option_df[option_df['strike']==selected_strike].iloc[0].to_dict()
    reason = f"Direction {direction}; chosen {'Call' if direction=='UP' else 'Put'} at strike {selected_strike} (ATM-like selection)"
    return row, reason

# -------------------------
# Broker path (Kite Connect) - example
# -------------------------
def get_quote_kite(kite, instrument_token):
    # NOTE: Kite Connect returns quote snapshot for instruments; you'd map NSE:INDICES/NIFTY token
    return kite.ltp(instrument_token)

# -------------------------
# Main logic
# -------------------------
def run_analysis(ticker=TICKER, interval=INTERVAL, lookback=LOOKBACK_PERIODS, use_broker=USE_BROKER_API):
    print("Fetching Nifty price data...")
    try:
        df = get_nifty_prices_yfinance(period='1d', interval=INTERVAL, lookback=LOOKBACK_PERIODS)
    except Exception as e:
        print("Error fetching price data:", e)
        return

    closes = df['Close']
    slope, intercept, rvalue = slope_from_prices(closes)
    print(f"Slope (price change per step): {slope:.6f}, R-value: {rvalue:.3f}")

    direction = "UP" if slope > 0 else ("DOWN" if slope < 0 else "NEUTRAL")
    print("Predicted short-term direction:", direction)

    current_price = closes.iloc[-1]
    print(f"Current NIFTY price (latest close): {current_price:.2f}")

    # fetch option chain
    option_df = None
    if use_broker and KITE_AVAILABLE:
        print("Broker API path selected (Kite). Implement broker-specific option-chain retrieval.")
        # Placeholder: actual implementation depends on broker's API to map NIFTY option instruments
        # Example: kite.ltp(["NSE:OPTION_SYMBOL"]) or using historical/instrument lookup
        # For production, map instrument tokens using instrument dump and use websocket for live LTP.
    else:
        print("Fetching option chain from NSE (scrape fallback)...")
        try:
            oc_json = get_nse_option_chain_scrape()
            option_df = parse_option_chain_for_strikes(oc_json)
        except Exception as ex:
            print("Failed to fetch option-chain from NSE:", ex)
            option_df = None

    if option_df is None or option_df.empty:
        print("No option chain available. Exiting after trend prediction.")
        return df, None # Return dataframe for plotting, but no option data
    else:
        sel_row, reason = choose_recommended_strike(option_df, current_price, direction=direction, preference="ATM")
        print(reason)
        # show premium if available
        if direction == "UP":
            ce = sel_row.get('CE') or {}
            ltp = ce.get('lastPrice') if ce else None
            oi = ce.get('openInterest') if ce else None
            print(f"Recommended CALL strike: {sel_row['strike']}, LTP: {ltp}, OI: {oi}")
        elif direction == "DOWN":
            pe = sel_row.get('PE') or {}
            ltp = pe.get('lastPrice') if pe else None
            oi = pe.get('openInterest') if pe else None
            print(f"Recommended PUT strike: {sel_row['strike']}, LTP: {ltp}, OI: {oi}")
        else:
            print("Market neutral; consider waiting or using straddle/hedged strategies.")

    return df, sel_row, direction

def main():
    """Original main function for standalone script execution."""
    df, sel_row, direction = run_analysis()

    # Plotting
    try:
        x = np.arange(len(closes))
        y = closes.values
        reg_line = intercept + slope * x

        plt.figure(figsize=(10,5))
        plt.plot(df.index, y, label='Close')
        plt.plot(df.index, reg_line, label=f'Linear Trend (slope={slope:.4f})')
        plt.title(f"NIFTY Close ({INTERVAL}) - Trend: {direction}")
        plt.xlabel("Time")
        plt.ylabel("Price")
        plt.legend()
        plt.grid(True)
        plt.tight_layout()
        plt.show()
    except Exception as e:
        print("Plotting failed:", e)

if __name__ == "__main__":
    main()
