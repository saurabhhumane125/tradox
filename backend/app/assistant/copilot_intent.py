"""Parse order details from USER speech only, never from model/tool arguments."""
import re

UNITS = dict(zip("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split(), range(20)))
TENS = dict(zip("twenty thirty forty fifty sixty seventy eighty ninety".split(), range(20, 100, 10)))
NUMBER_WORDS = set(UNITS) | set(TENS) | {"hundred", "thousand", "lakh", "and"}


def quantity(text):
    numbers = []
    groups = re.findall(r"\d[\d,]*|[a-z]+", text.lower().replace("-", " "))
    current = []
    def flush():
        if not current: return
        total = part = 0
        for word in current:
            if word in UNITS: part += UNITS[word]
            elif word in TENS: part += TENS[word]
            elif word == "hundred": part = max(part, 1) * 100
            elif word in ("thousand", "lakh"):
                total += max(part, 1) * (1000 if word == "thousand" else 100000); part = 0
        numbers.append(total + part)
        current.clear()
    for word in groups:
        if word in NUMBER_WORDS:
            if word != "and" or current: current.append(word)
        else:
            flush()
            if word[0].isdigit(): numbers.append(int(word.replace(",", "")))
    flush()
    return numbers[0] if len(numbers) == 1 and 0 < numbers[0] <= 9007199254740991 else None


def mentioned_symbols(text, catalog):
    text = re.sub(r"[^A-Z0-9&]+", " ", text.upper()).strip()
    matches = set()
    for symbol, name in catalog.items():
        ticker = r"[ .]*".join(map(re.escape, symbol)) if symbol.isalpha() and len(symbol) <= 6 else re.escape(symbol)
        full = re.sub(r"[^A-Z0-9&]+", " ", str(name).upper()).strip()
        company = re.sub(r"\s+(LIMITED|LTD)$", "", full)
        aliases = {company} if len(company.split()) >= 2 else set()
        if len(company.split()) >= 3: aliases.add(" ".join(company.split()[:2]))
        if re.search(r"(?<!\w)" + ticker + r"(?!\w)", text) or any(re.search(r"(?<!\w)" + re.escape(a) + r"(?!\w)", text) for a in aliases if a):
            matches.add(symbol)
    return matches


def parse_order(text, selected, catalog, previous=None):
    lower = text.lower().strip()
    if re.match(r"(?:(?:can|could) you )?(show|list|find|compare|what|why|how|explain|which)\b", lower): return {}
    if re.search(r"\b(what if|if i|should i|would you|explain|recommend|news says|headline says)\b", lower): return {}
    if re.search(r"\b(cancel|don't|do not|never|example|suppose|hypothetically)\b", lower): return {}
    if re.search(r"\b(all stocks|all holdings|everything)\b", lower): return {}
    if re.search(r"\b(limit|target|stop|stoploss|rupees|budget|percent)\b|₹|\bat\s+\d", lower): return {}
    sides = set()
    if re.search(r"\b(buy|purchase)\b", lower): sides.add("BUY")
    if re.search(r"\b(sell|exit|close.*position)\b", lower): sides.add("SELL")
    if len(sides) > 1: return {}
    symbols = mentioned_symbols(text, catalog)
    if len(symbols) > 1: return {}
    count = quantity(text)
    # A follow-up must actually supply order details, not unrelated numeric research.
    if not sides and not (previous and (count or symbols) and re.fullmatch(r"[\w\s,-]+", lower) and not re.search(
            r"\b(price|news|why|what|when|if|forecast|signal|should|would)\b", lower)):
        return {}
    result = dict(previous or {}) if not sides else {}
    if sides: result["side"] = next(iter(sides))
    if symbols: result["symbol"] = next(iter(symbols))
    elif not result.get("symbol") and selected in catalog and not re.search(r"\b(other|another|different)\b", lower): result["symbol"] = selected
    if count: result["quantity"] = count
    elif result.get("side") == "SELL" and re.search(r"\b(all|entire|whole|close.*position)\b", lower): result["quantity"] = "all"
    return result
