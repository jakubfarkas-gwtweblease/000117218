import requests
import os
import re
import time
import random
import datetime
import logging
import unicodedata
from zoneinfo import ZoneInfo
from bs4 import BeautifulSoup

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)

# ─────────────────────────── KONFIG ───────────────────────────
TOKEN = os.environ.get("TELEGRAM_TOKEN", "")
CHAT_ID = os.environ.get("CHAT_ID", "")
EXTRA_CHAT_IDS = os.environ.get("EXTRA_CHAT_IDS", "")

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4 Safari/605.1.15",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "sk-SK,sk;q=0.9,cs;q=0.8,en;q=0.5",
    "Referer": "https://www.bazos.sk/",
    "Connection": "keep-alive",
}
PSC = "81105"
OKRUH = "15"
SK_TZ = ZoneInfo("Europe/Bratislava")

MAX_RUNTIME = 4 * 3600 + 15 * 60  # 4h15m - potom sa beh sam ukonci (cron ho spusti nanovo)
SLEEP_BETWEEN_CYCLES = 30         # zakladna pauza medzi skenmi (s)
CYCLE_JITTER = 10                 # + nahodne 0..10 s navyse, nech to nevyzera strojovo
INTER_QUERY_SLEEP = 1.0           # pauza medzi dotazmi v ramci cyklu
ERROR_COOLDOWN = 30               # ak jeden dotaz zlyha, kratka pauza
BLOCK_BACKOFF = 300               # ak cely cyklus zlyha (Bazos blokuje), stiahni sa na 5 min

# Iba iPhone + bicykle, iba ZADARMO
SEARCH_QUERIES = ["iphone", "bicykel", "bike"]

PRODUCT_WORDS = [
    "iphone", "iphon", "ajfon", "ifon", "ipone", "iphione",   # iphone + skomoleniny
    "bicyk", "bicik", "bycik", "bickel", "bajk",              # bicykel + tvary/preklepy
    "bike", "mtb", "bmx", "ebike", "e-bike", "elektrobicyk",
]

# prislusenstvo: ak stoji PRED produktovym slovom -> je to prislusenstvo, prec
ACCESSORY_WORDS = [
    "obal", "kryt", "puzdro", "case", "sklo", "folia", "ochranne",
    "kabel", "nabijacka", "charger", "adapter", "dock",
    "stojan", "drziak", "drzak", "taska", "kosik", "nosic",
    "blatnik", "sedlo", "pedal", "retaz", "dusa", "plast",
    "prilba", "helma", "pumpa", "svetlo", "svetla", "zamok",
    "sluchadla", "remienok", "naramok", "pasik", "klucenka",
]

HARD_BLOCK = ["replika", "repliky", "napodobenina", "kopia", "fake", "icloud"]

EMOJI = {"iphone": "📱", "bicykel": "🚲", "bike": "🚲"}


# ─────────────────────────── POMOCNE ───────────────────────────
def norm(s):
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(c for c in s if not unicodedata.combining(c))
    return s.lower()


def get_all_chat_ids():
    ids = []
    if CHAT_ID:
        ids.append(CHAT_ID)
    if EXTRA_CHAT_IDS:
        for cid in EXTRA_CHAT_IDS.split(","):
            cid = cid.strip()
            if cid and cid not in ids:
                ids.append(cid)
    return ids


def fetch_with_retry(session, url, max_retries=3):
    """GET na Bazos s retry a kontrolou, ci nevratil blokovaciu stranku."""
    backoff = [3, 8, 20]
    last_reason = ""
    for attempt in range(max_retries):
        try:
            r = session.get(url, headers=HEADERS, timeout=15)
            r.encoding = "utf-8"
            m = re.search(r"<title[^>]*>(.*?)</title>", r.text, re.IGNORECASE | re.DOTALL)
            title_text = m.group(1) if m else ""
            if "bazos" not in title_text.lower():
                last_reason = f"neplatna stranka (title: {title_text[:50]!r})"
                raise ValueError(last_reason)
            return r
        except Exception as e:
            last_reason = str(e)
            logging.warning(f"fetch pokus {attempt + 1}/{max_retries}: {last_reason}")
            if attempt < max_retries - 1:
                time.sleep(backoff[attempt])
    raise RuntimeError(f"fetch zlyhal po {max_retries} pokusoch: {last_reason}")


def send_telegram(session, msg):
    backoff = [2, 5]
    tg_url = f"https://api.telegram.org/bot{TOKEN}/sendMessage"
    for cid in get_all_chat_ids():
        for attempt in range(3):
            try:
                r = session.post(tg_url, data={"chat_id": cid, "text": msg}, timeout=10)
                r.raise_for_status()
                break
            except Exception as e:
                logging.warning(f"Telegram pokus {attempt + 1}/3 ({cid}): {e}")
                if attempt < 2:
                    time.sleep(backoff[attempt])


def classify(title):
    """keep / block_hard / no_product / accessory"""
    t = norm(title)
    for w in HARD_BLOCK:
        if w in t:
            return "block_hard"
    prod_hits = [t.find(w) for w in PRODUCT_WORDS if w in t]
    if not prod_hits:
        return "no_product"
    prod_idx = min(prod_hits)
    acc_hits = [t.find(w) for w in ACCESSORY_WORDS if w in t]
    if acc_hits and min(acc_hits) < prod_idx:
        return "accessory"
    return "keep"


def is_free(price_text):
    p = norm(price_text).strip()
    if any(k in p for k in ["zadarmo", "zdarma", "darujem", "za odvoz"]):
        return True
    digits = re.sub(r"[^\d]", "", p)   # nechaj len cislice: "0 EUR"/"0€"/"0" -> "0"
    if digits == "0":
        return True
    if p == "":                         # prazdna cena -> ber ako zadarmo (povodne spravanie)
        return True
    return False


def parse_bazos_date(date_text):
    if not date_text:
        return None
    cleaned = date_text.strip().strip("-").strip().strip("[]").strip()
    m = re.search(r"(\d{1,2})\.(\d{1,2})\.\s*(\d{4})", cleaned)
    if not m:
        return None
    try:
        return datetime.date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
    except ValueError:
        return None


# ─────────────────────────── JEDEN SKEN ───────────────────────────
def scan_once(session, seen):
    today = datetime.datetime.now(SK_TZ).date()
    new_hits = 0
    ok_fetches = 0

    for query in SEARCH_QUERIES:
        url = (
            f"https://www.bazos.sk/search.php"
            f"?hledat={requests.utils.quote(query)}"
            f"&rubriky=www"
            f"&hlokalita={PSC}"
            f"&humkreis={OKRUH}"
            f"&cenaod=0"
            f"&cenado=0"
            f"&Submit=H%C4%BEada%C5%A5"
        )
        try:
            r = fetch_with_retry(session, url)
            ok_fetches += 1
        except Exception as e:
            logging.error(f"'{query}': {e}")
            time.sleep(ERROR_COOLDOWN)
            continue

        soup = BeautifulSoup(r.text, "html.parser")
        ads = soup.select(".inzeraty") or soup.find_all(
            "div", class_=lambda c: c and "inzerat" in c.split())

        for ad in ads:
            try:
                title_el = ad.select_one("h2 a") or ad.select_one(".nadpis")
                if not title_el:
                    continue
                href = title_el.get("href", "")
                idm = re.search(r"/inzerat/(\d+)/", href)
                if not idm:
                    continue
                ad_id = idm.group(1)
                if ad_id in seen:
                    continue

                title = title_el.text.strip()
                if classify(title) != "keep":
                    continue

                price_el = ad.select_one(".inzeratycena") or ad.select_one(".cena")
                price = price_el.text.strip() if price_el else ""
                if not is_free(price):
                    continue

                date_el = ad.select_one(".velikost10") or ad.select_one(".datum")
                posted = parse_bazos_date(date_el.text.strip() if date_el else "")
                if posted != today:      # iba dnesne
                    continue

                link = href if href.startswith("http") else "https://www.bazos.sk" + href
                seen.add(ad_id)
                new_hits += 1

                msg = (
                    f"⚠️⚠️⚠️⚠️⚠️⚠️⚠️\n"
                    f"{EMOJI.get(query, '⚡')} HYPER · ZADARMO\n\n"
                    f"{title}\n\n"
                    f"{link}"
                )
                send_telegram(session, msg)
                logging.info(f"PING {title[:55]}")

            except Exception as e:
                logging.error(f"inzerat: {e}")
                continue

        time.sleep(INTER_QUERY_SLEEP)

    return new_hits, ok_fetches


# ─────────────────────────── SLUCKA ───────────────────────────
def main():
    session = requests.Session()
    seen = set()
    start = time.monotonic()
    cycles = 0

    logging.info(f"Hyperscanner start | ZADARMO only | pauza ~{SLEEP_BETWEEN_CYCLES}-{SLEEP_BETWEEN_CYCLES+CYCLE_JITTER}s "
                 f"| max beh {MAX_RUNTIME // 60} min")

    while time.monotonic() - start < MAX_RUNTIME:
        cycles += 1
        try:
            hits, ok = scan_once(session, seen)
            if hits:
                logging.info(f"cyklus {cycles}: {hits} novych | v pamati {len(seen)}")
            if ok == 0:
                # cely cyklus prazdny = Bazos nas blokuje -> stiahni sa a nechaj blok povolit
                logging.warning(f"cyklus {cycles}: 0 odpovedi (blok?) -> pauza {BLOCK_BACKOFF}s")
                time.sleep(BLOCK_BACKOFF)
                continue
        except Exception as e:
            logging.error(f"cyklus {cycles} zlyhal: {e}")
            time.sleep(ERROR_COOLDOWN)
        time.sleep(SLEEP_BETWEEN_CYCLES + random.uniform(0, CYCLE_JITTER))

    logging.info(f"Koniec behu po {cycles} cykloch, {(time.monotonic()-start)/60:.0f} min. Cron ma spusti nanovo.")


if __name__ == "__main__":
    main()
