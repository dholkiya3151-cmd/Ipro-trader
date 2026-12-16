def get_opt_rate_target(symbol, strike, opt_type, is_index=True):
    try:
        clean_sym = symbol.replace(" 50", "").replace(" ", "").upper()
        if clean_sym == "SENSEX":
            return "Live N/A", "-", "-" # NSE પર Sensex નો ડેટા નથી મળતો
        api_type = "option-chain-indices" if is_index else "option-chain-equities"
        url = f"https://nseindia.com{api_type}?symbol={clean_sym}"
        headers = {'User-Agent': 'Mozilla/5.0'}
        s = requests.Session()
        s.get("https://nseindia.com", headers=headers, timeout=3)
        data = s.get(url, headers=headers, timeout=3).json()
        for row in data['records']['data']:
            if row.get('strikePrice') == strike and opt_type in row:
                ltp = row[opt_type]['lastPrice']
                t1 = round(ltp * 1.12, 1)
                t2 = round(ltp * 1.25, 1)
                return f"₹{ltp}", f"₹{t1} / ₹{t2}", f"₹{round(ltp * 0.90, 1)}"
    except:
        pass
    return "Fetching...", "-", "-"
