import os
import requests
import json
import re
import yfinance as yf
import sqlite3
import pandas as pd
from datetime import datetime
from flask import Flask, request, jsonify
from flask_cors import CORS

app = Flask(__name__)
CORS(app)

# আপনার এপিআই কি
API_KEY = "AIzaSyA_gz1xGXira5IuCznDxYs1U1edZs6Vw7U"
GEMINI_URL = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-1.5-flash:generateContent?key={API_KEY}"

def init_db():
    conn = sqlite3.connect("signals.db")
    c = conn.cursor()
    c.execute("""CREATE TABLE IF NOT EXISTS signals (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        time TEXT, market TEXT, tf TEXT, signal TEXT, accuracy TEXT, reason TEXT
    )""")
    conn.commit()
    conn.close()

init_db()

def get_data(symbol, tf):
    try:
        # মার্কেট সিম্বল সেট করা
        if "BTC" in symbol: ticker = "BTC-USD"
        elif "XAU" in symbol: ticker = "GC=F"
        else: ticker = f"{symbol}=X" if len(symbol) == 6 else symbol

        # এনালাইসিসের জন্য পর্যাপ্ত ডেটা (SMC এবং Indicator এর জন্য)
        df = yf.download(ticker, period="2d", interval=f"{tf}m", progress=False)
        if df is None or df.empty: return None
        
        df = df.tail(50) # ৫০টি ক্যান্ডেল এনালাইসিস করবে

        # --- বিভিন্ন ইন্ডিকেটর দিয়ে মাপজোক ---
        # RSI
        delta = df["Close"].diff()
        gain = (delta.where(delta > 0, 0)).rolling(window=14).mean()
        loss = (-delta.where(delta < 0, 0)).rolling(window=14).mean()
        df["RSI"] = 100 - (100 / (1 + (gain / loss)))
        
        # EMA 20 এবং 50 (Trend Check)
        df["EMA20"] = df["Close"].ewm(span=20).mean()
        df["EMA50"] = df["Close"].ewm(span=50).mean()
        
        # Bollinger Bands (Volatility Check)
        df["MA20"] = df["Close"].rolling(window=20).mean()
        df["STD"] = df["Close"].rolling(window=20).std()
        df["Upper_BB"] = df["MA20"] + (df["STD"] * 2)
        df["Lower_BB"] = df["MA20"] - (df["STD"] * 2)

        return df.to_string()
    except:
        return None

@app.route("/get_analysis")
def analysis():
    market = request.args.get("market", "EURUSD")
    tf = request.args.get("timeframe", "1")
    data = get_data(market, tf)
    
    if data is None: 
        return jsonify({"signal":"WAIT","accuracy":"0%","reason":"Market Data Error"})

    # মানুষের মতো বিচার করার জন্য প্রফেশনাল প্রম্পট
    prompt = f"""
    Act as a Master Algorithmic Trader. Analyze the market for {market} on {tf}m. 
    Think like a human expert observing:
    
    1. **Candle Behavior**: Analyze Color, Body size (Impulse vs Correction), and Wick Rejections at Round Numbers.
    2. **SMC Logic**: Identify BOS, CHoCH, Order Blocks, Liquidity Grabs, and FVG.
    3. **Indicator Measurements**: Check RSI Divergence, EMA Crossovers, and Bollinger Band reactions.
    4. **Market Context**: Is it Trending or Ranging? Spot Fake-outs and Consolidation breakouts.
    5. **Final Decision**: Only signal CALL or PUT if there is multi-confluence. Otherwise, STAY WAIT.

    Data:
    {data}

    Return ONLY JSON:
    {{
    "signal": "CALL", "PUT", or "WAIT",
    "accuracy": "75-100%",
    "reason": "Detailed logic (e.g., Liquidity Grab + Lower BB Rejection + Bullish Engulfing + EMA Support)"
    }}
    """
    
    try:
        r = requests.post(GEMINI_URL, json={"contents":[{"parts":[{"text":prompt}]}]}, timeout=25)
        res_json = r.json()
        text = res_json["candidates"][0]["content"]["parts"][0]["text"]
        match = re.search(r'\{.*\}', text, re.DOTALL)
        
        if match:
            analysis_result = json.loads(match.group())
            # ডাটাবেসে সেভ করা
            conn = sqlite3.connect("signals.db")
            c = conn.cursor()
            c.execute("INSERT INTO signals VALUES (NULL,?,?,?,?,?,?)",
                      (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), market, tf, 
                       analysis_result["signal"], analysis_result["accuracy"], analysis_result["reason"]))
            conn.commit()
            conn.close()
            return jsonify(analysis_result)
            
        return jsonify({"signal":"WAIT","accuracy":"0%","reason":"AI logic error"})
    except Exception as e:
        return jsonify({"signal":"WAIT","accuracy":"0%","reason":"Server Busy"})

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)
