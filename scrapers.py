# -*- coding: utf-8 -*-
import logging
import re
import time
import urllib3
from datetime import datetime

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

import requests
from bs4 import BeautifulSoup

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/240.140.179.13 Safari/537.36"
    ),
    "Accept-Language": "fa,en;q=0.9",
}
REQUEST_TIMEOUT = 15

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

PERSIAN_DIGITS = "۰۱۲۳۴۵۶۷۸۹"


def _to_toman_str(price_int):
    if price_int is None:
        return None
    s = f"{price_int:,}"
    for i, d in enumerate("0123456789"):
        s = s.replace(d, PERSIAN_DIGITS[i])
    return s + " تومان"


def _parse_number(s):
    if not s:
        return None
    s = s.strip()
    for i, d in enumerate(PERSIAN_DIGITS):
        s = s.replace(d, str(i))
    s = s.replace(",", "").replace(" ", "")
    s = re.sub(r"[^\d.]", "", s)
    try:
        return int(float(s))
    except (TypeError, ValueError):
        return None


_last_prices = {}

def _price_indicator(key, price):
    if price is None:
        return ""
    prev = _last_prices.get(key)
    _last_prices[key] = price
    if prev is None:
        return ""
    if price > prev:
        return " +"
    elif price < prev:
        return " -"
    return ""


def _price_indicator_emoji(key, price):
    if price is None:
        return ""
    prev = _last_prices.get(key)
    _last_prices[key] = price
    if prev is None:
        return ""
    if price > prev:
        return " 🟢▲"
    elif price < prev:
        return " 🔴▼"
    return ""


# ──────────────────────────────────────────────
# Sources
# ──────────────────────────────────────────────
def fetch_tgju():
    try:
        r = requests.get(
            "https://www.tgju.org/profile/geram18",
            headers=HEADERS, timeout=REQUEST_TIMEOUT,
        )
        r.raise_for_status()
        r.encoding = "utf-8"
        soup = BeautifulSoup(r.text, "html.parser")
        table = soup.find("table", class_="table-hover")
        price = open_price = time_val = jalali_date = None
        if table:
            for tr in table.find_all("tr"):
                cells = tr.find_all("td")
                if len(cells) < 2:
                    continue
                label = cells[0].get_text(strip=True)
                val = cells[1].get_text(strip=True)
                if label == "نرخ فعلی":
                    p = _parse_number(val)
                    price = p // 10 if p and p > 100_000_000 else p
                elif label == "نرخ بازگشایی بازار":
                    p = _parse_number(val)
                    open_price = p // 10 if p and p > 100_000_000 else p
                elif label == "زمان ثبت آخرین نرخ":
                    time_val = val.strip()
        clock_span = soup.find("span", id="dynamic-clock")
        if clock_span:
            parent = clock_span.parent
            if parent:
                full = parent.get_text(strip=True)
                jalali_date = full.split("-")[0].strip() if "-" in full else full
        return {"name": "تی‌جی‌جی‌یو", "price": price, "open": open_price, "time": time_val, "jalali_date": jalali_date}
    except Exception as e:
        logger.warning("tgju failed: %s", e)
        return {"name": "تی‌جی‌جی‌یو", "price": None, "open": None, "time": None}


def fetch_nima_usd():
    try:
        r = requests.get(
            "https://www.tgju.org/profile/nima_sell_usd",
            headers=HEADERS, timeout=REQUEST_TIMEOUT,
        )
        r.raise_for_status()
        r.encoding = "utf-8"
        soup = BeautifulSoup(r.text, "html.parser")
        table = soup.find("table", class_="table-hover")
        price = None
        if table:
            for tr in table.find_all("tr"):
                cells = tr.find_all("td")
                if len(cells) < 2:
                    continue
                label = cells[0].get_text(strip=True)
                val = cells[1].get_text(strip=True)
                if label == "نرخ فعلی":
                    p = _parse_number(val)
                    price = p // 10 if p and p > 1_000_000 else p
        return {"name": "دلار نیمایی", "price": price}
    except Exception as e:
        logger.warning("nima_usd failed: %s", e)
        return {"name": "دلار نیمایی", "price": None}


def fetch_estjt():
    data = fetch_tgju()
    if data:
        data["name"] = "اتحادیه طلا"
    return data


def fetch_tala_ir():
    try:
        r = requests.get(
            "https://www.tala.ir/price/18k",
            headers=HEADERS, timeout=REQUEST_TIMEOUT, verify=False,
        )
        r.raise_for_status()
        r.encoding = "utf-8"
        soup = BeautifulSoup(r.text, "html.parser")
        price = None
        el = soup.select_one("h3.bg-green-light")
        if el:
            price = _parse_number(el.get_text(strip=True))
        return {"name": "طلادات‌آی‌آر", "price": price}
    except Exception as e:
        logger.warning("tala.ir failed: %s", e)
        return {"name": "طلادات‌آی‌آر", "price": None}


def fetch_melligold():
    try:
        r = requests.get(
            "https://melligold.com/prices",
            headers=HEADERS, timeout=REQUEST_TIMEOUT,
        )
        r.raise_for_status()
        r.encoding = "utf-8"
        text = r.text
        price = None
        match = re.search(
            r'"title"\s*:\s*"[^"]*18\s*عیار[^"]*".*?"currentPrice"\s*:\s*(\d+)',
            text, re.DOTALL,
        )
        if match:
            price = int(match.group(1))
        if price is None:
            for m in re.finditer(r'"currentPrice"\s*:\s*(\d+)', text):
                val = int(m.group(1))
                if 10_000_000 < val < 30_000_000:
                    price = val
                    break
        if price is None:
            soup = BeautifulSoup(text, "html.parser")
            for span in soup.find_all("span"):
                t = span.get_text(strip=True)
                if "٬" in t and len(t) > 7:
                    p = _parse_number(t)
                    if p and 10_000_000 < p < 30_000_000:
                        price = p
                        break
        return {"name": "ملی‌گلد", "price": price}
    except Exception as e:
        logger.warning("melligold failed: %s", e)
        return {"name": "ملی‌گلد", "price": None}


def fetch_milli_gold():
    try:
        r = requests.get(
            "https://milli.gold/",
            headers=HEADERS, timeout=REQUEST_TIMEOUT,
        )
        r.raise_for_status()
        r.encoding = "utf-8"
        soup = BeautifulSoup(r.text, "html.parser")
        price = None
        el = soup.find("p", class_=lambda c: c and "text-deepOcean-focus" in c and "font-bold" in c)
        if el:
            raw = _parse_number(el.get_text(strip=True))
            if raw and raw > 100_000_000:
                price = raw // 10
            else:
                price = raw
        return {"name": "میلی‌گلد", "price": price}
    except Exception as e:
        logger.warning("milli.gold failed: %s", e)
        return {"name": "میلی‌گلد", "price": None}


def fetch_nobitex():
    try:
        r = requests.get(
            "https://nobitex.ir/price/usdt/",
            headers=HEADERS, timeout=REQUEST_TIMEOUT,
        )
        r.raise_for_status()
        r.encoding = "utf-8"
        soup = BeautifulSoup(r.text, "html.parser")
        price = None
        el = soup.select_one("#landing-coin__irt-price span:first-child")
        if el:
            price = _parse_number(el.get_text(strip=True))
        return {"name": "نوبیتکس", "price": price}
    except Exception as e:
        logger.warning("nobitex failed: %s", e)
        return {"name": "نوبیتکس", "price": None}


def fetch_tabdeal():
    try:
        r = requests.get(
            "https://api-web.tabdeal.org/plots/currencies/dynamic-info/",
            headers=HEADERS, timeout=REQUEST_TIMEOUT,
        )
        r.raise_for_status()
        data = r.json()
        price = int(float(data["currencies"]["USDT"]["IRT"]["price"]))
        return {"name": "تبدیل", "price": price}
    except Exception as e:
        logger.warning("tabdeal failed: %s", e)
        return {"name": "تبدیل", "price": None}


# ──────────────────────────────────────────────
# Jalali date
# ──────────────────────────────────────────────
def _to_jalali(y, m, d):
    g_d_m = [0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334]
    gy2 = y + 1 if m > 2 else y
    days = (
        355666 + 365 * y
        + (gy2 + 3) // 4 - (gy2 + 99) // 100 + (gy2 + 399) // 400
        + d + g_d_m[m - 1]
    )
    jy = -1595 + 33 * (days // 12053)
    days %= 12053
    jy += 4 * (days // 1461)
    days %= 1461
    if days > 365:
        jy += (days - 1) // 365
        days = (days - 1) % 365
    if days < 186:
        jm = 1 + days // 31
        jd = 1 + days % 31
    else:
        jm = 7 + (days - 186) // 30
        jd = 1 + (days - 186) % 30
    return jy, jm, jd


JALALI_MONTHS = [
    "", "فروردین", "اردیبهشت", "خرداد",
    "تیر", "مرداد", "شهریور",
    "مهر", "آبان", "آذر",
    "دی", "بهمن", "اسفند",
]


def _jalali_str():
    now = datetime.now()
    jy, jm, jd = _to_jalali(now.year, now.month, now.day)
    return f"{jd} {JALALI_MONTHS[jm]} {jy}"


# ──────────────────────────────────────────────
# Time-based auto-post logic
# 1 AM - 7 AM  → every 60 min
# 7 AM - 1 AM  → every 10 min
# ──────────────────────────────────────────────
_last_auto_post_ts = 0.0

def should_auto_post():
    """Return True if it's time to auto-post, based on current hour."""
    global _last_auto_post_ts
    now = time.time()
    hour = datetime.now().hour
    if 1 <= hour < 7:
        interval = 3600   # 60 min
    else:
        interval = 600    # 10 min
    if now - _last_auto_post_ts >= interval:
        _last_auto_post_ts = now
        return True
    return False


# ──────────────────────────────────────────────
# Message builder — Telegram (with emojis)
# ──────────────────────────────────────────────
def build_gold18_message():
    now = datetime.now()
    time_str = now.strftime("%H:%M:%S")

    sources = [
        fetch_tgju(),
        fetch_estjt(),
        fetch_tala_ir(),
        fetch_melligold(),
        fetch_milli_gold(),
    ]

    tgju = sources[0]
    date_str = tgju.get("jalali_date") or _jalali_str()

    lines = [
        f"📅 {date_str}  ⏰ {time_str}",
        f"📊 <b>قیمت طلای ۱۸ عیار</b>",
        "",
    ]

    if tgju.get("open"):
        lines.append(f"🔓 قیمت باز شدن بازار: {_to_toman_str(tgju['open'])}")
        lines.append("")

    for src in sources:
        price_str = _to_toman_str(src.get("price"))
        if price_str:
            ind = _price_indicator_emoji(src['name'], src.get("price"))
            lines.append(f"🔹 <b>{src['name']}</b>  :  {price_str}{ind}")
        else:
            lines.append(f"🔹 <b>{src['name']}</b>  :  ❌ دریافت نشد")

    nima = fetch_nima_usd()
    nima_price = _to_toman_str(nima.get("price"))
    if nima_price:
        ind = _price_indicator_emoji(nima['name'], nima.get("price"))
        lines.extend(["", f"💵 <b>{nima['name']}</b>  :  {nima_price}{ind}"])
    else:
        lines.extend(["", f"💵 <b>{nima['name']}</b>  :  ❌ دریافت نشد"])

    usdt_sources = [fetch_nobitex(), fetch_tabdeal()]
    lines.extend(["", "🪙 <b>قیمت تتر (USDT)</b>"])
    for src in usdt_sources:
        price_str = _to_toman_str(src.get("price"))
        if price_str:
            ind = _price_indicator_emoji(src['name'], src.get("price"))
            lines.append(f"🔹 <b>{src['name']}</b>  :  {price_str}{ind}")
        else:
            lines.append(f"🔹 <b>{src['name']}</b>  :  ❌ دریافت نشد")

    return "\n".join(lines)


# ──────────────────────────────────────────────
# Message builder — Bale (plain text, no HTML, no emojis)
# ──────────────────────────────────────────────
def build_gold18_message_bale():
    now = datetime.now()
    time_str = now.strftime("%H:%M:%S")

    sources = [
        fetch_tgju(),
        fetch_estjt(),
        fetch_tala_ir(),
        fetch_melligold(),
        fetch_milli_gold(),
    ]

    tgju = sources[0]
    date_str = tgju.get("jalali_date") or _jalali_str()

    lines = [
        f"قیمت طلای ۱۸ عیار",
        f"{date_str} - {time_str}",
        "____________________",
    ]

    if tgju.get("open"):
        lines.append(f"باز شدن بازار: {_to_toman_str(tgju['open'])}")
        lines.append("")

    for src in sources:
        price_str = _to_toman_str(src.get("price"))
        if price_str:
            ind = _price_indicator(src['name'], src.get("price"))
            lines.append(f"{src['name']}: {price_str}{ind}")
        else:
            lines.append(f"{src['name']}: دریافت نشد")

    nima = fetch_nima_usd()
    nima_price = _to_toman_str(nima.get("price"))
    lines.append("")
    lines.append("دلار نیمایی")
    lines.append("____________________")
    if nima_price:
        ind = _price_indicator(nima['name'], nima.get("price"))
        lines.append(f"{nima['name']}: {nima_price}{ind}")
    else:
        lines.append(f"{nima['name']}: دریافت نشد")

    usdt_sources = [fetch_nobitex(), fetch_tabdeal()]
    lines.append("")
    lines.append("قیمت تتر")
    lines.append("____________________")
    for src in usdt_sources:
        price_str = _to_toman_str(src.get("price"))
        if price_str:
            ind = _price_indicator(src['name'], src.get("price"))
            lines.append(f"{src['name']}: {price_str}{ind}")
        else:
            lines.append(f"{src['name']}: دریافت نشد")

    return "\n".join(lines)
