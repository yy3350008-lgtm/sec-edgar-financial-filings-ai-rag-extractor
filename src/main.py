#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
SEC EDGAR 10-K, 10-Q & 8-K Filings, US-GAAP XBRL Fundamentals & AI RAG Chunker
Zero-browser async institutional financial intelligence extractor for AI equity
analysts, hedge fund research pipelines, LangChain/LlamaIndex, and MCP servers.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import hashlib
import html
import re
from typing import Any

import warnings
import httpx
from apify import Actor
from bs4 import BeautifulSoup, XMLParsedAsHTMLWarning

warnings.filterwarnings("ignore", category=XMLParsedAsHTMLWarning)

TICKER_MAP_URL = "https://www.sec.gov/files/company_tickers.json"
SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik10}.json"
COMPANY_FACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik10}.json"
ARCHIVES_DOC_URL = "https://www.sec.gov/Archives/edgar/data/{cik_int}/{acc_nodash}/{doc}"

MAX_FILING_BYTES = 700_000  # Fast streaming cap (~700 KB) avoiding multi-MB base64 exhibit bloat

SEC_ITEM_RE = re.compile(
    r"\b(Item\s+(?:1A|1B|1C|1|2\.02|2|3|4|5\.02|5|7A|7|8\.01|8|9A|9\.01|10|11|12|15)[\.\:\s\-]+[A-Za-z][^\n\r]{2,90})",
    re.IGNORECASE,
)

HIGH_SIGNAL_KEYWORDS = (
    "item 2.02",
    "results of operations",
    "item 7",
    "management's discussion",
    "item 1a",
    "risk factors",
    "revenue",
    "operating income",
    "guidance",
    "outlook",
    "gross margin",
    "net income",
    "item 8.01",
    "item 5.02",
)


async def safe_charge(event_name: str, count: int = 1) -> int:
    """Trigger Apify Pay-Per-Event (PPE) charge when enabled; gracefully no-op locally."""
    if count <= 0:
        return 0
    try:
        charge_fn = getattr(Actor, "charge", None)
        if callable(charge_fn):
            await charge_fn(event_name=event_name, count=count)
            return count
    except Exception as exc:
        Actor.log.debug(f"PPE charge skipped/fallback for {event_name} x{count}: {exc}")
    return 0


async def load_ticker_map(client: httpx.AsyncClient, sem: asyncio.Semaphore) -> dict[str, dict[str, Any]]:
    async with sem:
        resp = await client.get(TICKER_MAP_URL, timeout=20.0)
        resp.raise_for_status()
        raw = resp.json()
    mapping: dict[str, dict[str, Any]] = {}
    items = raw.values() if isinstance(raw, dict) else raw
    for entry in items:
        ticker = str(entry.get("ticker", "")).strip().upper()
        cik_str = str(entry.get("cik_str", "")).strip()
        title = str(entry.get("title", "")).strip()
        if cik_str.isdigit():
            cik10 = cik_str.zfill(10)
            rec = {"ticker": ticker or cik10, "cik10": cik10, "cikInt": int(cik_str), "title": title}
            if ticker:
                mapping[ticker] = rec
            mapping[cik10] = rec
            mapping[str(int(cik_str))] = rec
    return mapping


def pick_latest_usd_fact(us_gaap: dict[str, Any], concept_candidates: list[str], unit_key: str = "USD") -> tuple[float | None, float | None, str | None]:
    """
    Extract latest annual/TTM or most recent reported value and YoY % change
    from SEC XBRL companyfacts us-gaap concepts.
    """
    best_entries: list[dict[str, Any]] = []
    chosen_concept: str | None = None
    for concept in concept_candidates:
        node = us_gaap.get(concept)
        if not isinstance(node, dict):
            continue
        units = node.get("units") or {}
        arr = units.get(unit_key) or []
        if not arr and unit_key == "USD/shares":
            for k, v in units.items():
                if "shares" in k.lower() and isinstance(v, list) and v:
                    arr = v
                    break
        if arr:
            # Filter valid 10-K / 10-Q rows with numeric val and end date
            valid = [
                r for r in arr
                if isinstance(r.get("val"), (int, float))
                and r.get("end")
                and str(r.get("form", "")) in ("10-K", "10-Q", "20-F", "40-F")
            ]
            if valid:
                # Prefer most recent end date
                valid.sort(key=lambda x: (str(x.get("end", "")), str(x.get("filed", ""))), reverse=True)
                if not best_entries or str(valid[0].get("end", "")) > str(best_entries[0].get("end", "")):
                    best_entries = valid
                    chosen_concept = concept

    if not best_entries:
        return None, None, None

    # Prefer full-year 10-K / FY frame if reasonably recent, else latest 10-Q quarter
    annuals = [
        r for r in best_entries
        if r.get("form") in ("10-K", "20-F")
        or str(r.get("fp", "")).upper() == "FY"
        or (r.get("start") and r.get("end") and _days_between(r["start"], r["end"]) >= 330)
    ]
    pool = annuals if annuals and annuals[0].get("end", "") >= "2024-01-01" else best_entries
    latest = pool[0]
    latest_val = float(latest["val"])
    latest_end = str(latest["end"])
    latest_span = _days_between(latest.get("start"), latest_end)

    yoy_pct: float | None = None
    target_year_ago = _shift_year(latest_end, -1)
    if target_year_ago:
        for cand in pool[1:]:
            cend = str(cand.get("end", ""))
            cspan = _days_between(cand.get("start"), cend)
            if abs(_days_between(target_year_ago, cend)) <= 25:
                if latest_span == 0 or cspan == 0 or abs(latest_span - cspan) <= 35:
                    prev_val = float(cand["val"])
                    if abs(prev_val) > 1e-6:
                        yoy_pct = round(((latest_val - prev_val) / abs(prev_val)) * 100.0, 2)
                    break

    return latest_val, yoy_pct, f"{chosen_concept} ({latest.get('form')} {latest_end})"


def _days_between(d1: str | None, d2: str | None) -> int:
    if not d1 or not d2:
        return 0
    try:
        a = dt.date.fromisoformat(str(d1)[:10])
        b = dt.date.fromisoformat(str(d2)[:10])
        return abs((b - a).days)
    except Exception:
        return 0


def _shift_year(date_str: str, delta_years: int) -> str | None:
    try:
        d = dt.date.fromisoformat(date_str[:10])
        return d.replace(year=d.year + delta_years).isoformat()
    except Exception:
        return None


def parse_xbrl_snapshot(facts_json: dict[str, Any]) -> dict[str, Any]:
    us_gaap = (facts_json.get("facts") or {}).get("us-gaap") or {}
    if not us_gaap:
        return {}

    rev, rev_yoy, rev_src = pick_latest_usd_fact(
        us_gaap,
        [
            "RevenueFromContractWithCustomerExcludingAssessedTax",
            "Revenues",
            "SalesRevenueNet",
            "RevenuesNetOfInterestExpense",
        ],
    )
    net_inc, ni_yoy, _ = pick_latest_usd_fact(
        us_gaap,
        ["NetIncomeLoss", "ProfitLoss"],
    )
    op_inc, _, _ = pick_latest_usd_fact(
        us_gaap,
        ["OperatingIncomeLoss"],
    )
    cash, _, _ = pick_latest_usd_fact(
        us_gaap,
        [
            "CashAndCashEquivalentsAtCarryingValue",
            "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents",
        ],
    )
    assets, _, _ = pick_latest_usd_fact(us_gaap, ["Assets"])
    liab, _, _ = pick_latest_usd_fact(us_gaap, ["Liabilities"])
    eps, _, _ = pick_latest_usd_fact(
        us_gaap,
        ["EarningsPerShareDiluted", "EarningsPerShareBasic"],
        unit_key="USD/shares",
    )

    op_margin = None
    if rev and abs(rev) > 0 and op_inc is not None:
        op_margin = round((op_inc / rev) * 100.0, 2)

    return {
        "revenueUsd": round(rev, 2) if rev is not None else None,
        "revenueYoyPct": rev_yoy,
        "revenueSource": rev_src,
        "netIncomeUsd": round(net_inc, 2) if net_inc is not None else None,
        "netIncomeYoyPct": ni_yoy,
        "operatingIncomeUsd": round(op_inc, 2) if op_inc is not None else None,
        "operatingMarginPct": op_margin,
        "cashAndEquivalentsUsd": round(cash, 2) if cash is not None else None,
        "totalAssetsUsd": round(assets, 2) if assets is not None else None,
        "totalLiabilitiesUsd": round(liab, 2) if liab is not None else None,
        "dilutedEps": round(eps, 4) if eps is not None else None,
    }


async def fetch_capped_text(client: httpx.AsyncClient, url: str, sem: asyncio.Semaphore, max_bytes: int = MAX_FILING_BYTES) -> str:
    async with sem:
        chunks: list[bytes] = []
        total = 0
        async with client.stream("GET", url, timeout=25.0, follow_redirects=True) as resp:
            resp.raise_for_status()
            async for chunk in resp.aiter_bytes(chunk_size=32768):
                chunks.append(chunk)
                total += len(chunk)
                if total >= max_bytes:
                    break
        raw_bytes = b"".join(chunks)[:max_bytes]
        return raw_bytes.decode("utf-8", errors="replace")


def html_filing_to_clean_markdown(raw_html: str) -> str:
    """Strip hidden iXBRL metadata, scripts, styles, and convert tables/headings into clean Markdown."""
    # Quickly remove hidden ix:header blocks before BeautifulSoup parsing
    cleaned = re.sub(r"<ix:header[\s\S]*?</ix:header>", " ", raw_html, flags=re.IGNORECASE)
    cleaned = re.sub(r"<div[^>]*display\s*:\s*none[^>]*>[\s\S]*?</div>", " ", cleaned, flags=re.IGNORECASE)
    soup = BeautifulSoup(cleaned, "lxml")

    for tag in soup(["script", "style", "noscript", "svg", "img", "meta", "link"]):
        tag.decompose()

    # Format compact tables into Markdown pipe rows
    for tbl in soup.find_all("table"):
        rows_md: list[str] = []
        for tr in tbl.find_all("tr")[:25]:
            cells = [
                re.sub(r"\s+", " ", td.get_text(" ", strip=True))
                for td in tr.find_all(["th", "td"])
            ]
            cells = [c for c in cells if c and c not in ("$", "%", "(", ")")]
            if len(cells) >= 2:
                rows_md.append("| " + " | ".join(cells[:8]) + " |")
        if rows_md:
            tbl.replace_with("\n" + "\n".join(rows_md) + "\n")
        else:
            tbl.decompose()

    for h_idx, h_tag in enumerate(["h1", "h2", "h3", "h4"], start=1):
        prefix = "#" * min(h_idx + 1, 4)
        for node in soup.find_all(h_tag):
            txt = re.sub(r"\s+", " ", node.get_text(" ", strip=True))
            if txt:
                node.replace_with(f"\n\n{prefix} {txt}\n")

    text = html.unescape(soup.get_text("\n"))
    lines: list[str] = []
    for line in text.splitlines():
        s = re.sub(r"[ \t\xa0]+", " ", line).strip()
        if not s:
            if lines and lines[-1] != "":
                lines.append("")
            continue
        # Drop pure XBRL namespace noise lines (us-gaap:..., iso4217:USD, P1Y, 0001045810)
        if re.fullmatch(r"(?:[a-z0-9\-]+:[A-Za-z0-9_]+|\d{10}|iso4217:\w+|xbrli:\w+|\s)+", s):
            continue
        # Promote detected SEC Item headers to Markdown headings
        if len(s) <= 110 and SEC_ITEM_RE.match(s) and not s.startswith("#"):
            s = f"### {s}"
        lines.append(s)

    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def chunk_filing_markdown(
    md_text: str,
    *,
    ticker: str,
    form_type: str,
    accession: str,
    max_chunks: int,
    chunk_max_chars: int,
) -> list[dict[str, Any]]:
    if not md_text:
        return []

    paragraphs = [p.strip() for p in re.split(r"\n{2,}", md_text) if len(p.strip()) >= 40]
    raw_blocks: list[tuple[str, str]] = []
    current_item = f"{form_type} Filing Overview & Cover"
    buf: list[str] = []
    buf_len = 0

    for para in paragraphs:
        m = SEC_ITEM_RE.search(para[:140])
        if m:
            if buf:
                raw_blocks.append((current_item, "\n\n".join(buf)))
                buf, buf_len = [], 0
            current_item = re.sub(r"\s+", " ", m.group(1)).strip(" .:-")

        if buf_len + len(para) + 2 > chunk_max_chars and buf:
            raw_blocks.append((current_item, "\n\n".join(buf)))
            buf, buf_len = [para[:chunk_max_chars]], min(len(para), chunk_max_chars)
        else:
            buf.append(para[:chunk_max_chars])
            buf_len += len(para) + 2

    if buf:
        raw_blocks.append((current_item, "\n\n".join(buf)))

    # Score blocks so substantive financial/Item sections outrank boilerplate Table-of-Contents
    def _block_priority(idx_and_blk: tuple[int, tuple[str, str]]) -> tuple[int, int]:
        idx, (sec_name, content) = idx_and_blk
        low = (sec_name + " " + content[:500]).lower()
        score = sum(3 for kw in HIGH_SIGNAL_KEYWORDS if kw in low)
        if "|" in content:
            score += 2
        if "forward-looking statements" in low and idx > 0:
            score -= 2
        return (score, -idx)

    ranked = sorted(enumerate(raw_blocks), key=_block_priority, reverse=True)[:max_chunks]
    ranked.sort(key=lambda x: x[0])  # Restore natural reading order among top sections

    out: list[dict[str, Any]] = []
    for out_idx, (_, (sec_name, content)) in enumerate(ranked, start=1):
        digest = hashlib.sha256(f"{ticker}:{accession}:{out_idx}:{content[:256]}".encode("utf-8")).hexdigest()[:16]
        out.append({
            "chunkIndex": out_idx,
            "chunkId": f"sec-{ticker.lower()}-{digest}",
            "mcpResourceUri": f"sec://{ticker}/{form_type}/{accession}#chunk-{out_idx}",
            "secItemSection": sec_name,
            "estimatedTokens": max(1, round(len(content) / 4)),
            "markdownChunk": content,
        })
    return out


async def process_company(
    target: str,
    *,
    ticker_map: dict[str, dict[str, Any]],
    form_filter: set[str],
    max_filings: int,
    include_xbrl: bool,
    extract_chunks: bool,
    max_chunks: int,
    chunk_max_chars: int,
    client: httpx.AsyncClient,
    sem: asyncio.Semaphore,
) -> dict[str, Any]:
    key = target.strip().upper()
    rec = ticker_map.get(key)
    if not rec and key.isdigit():
        cik10 = key.zfill(10)
        rec = ticker_map.get(cik10) or {"ticker": cik10, "cik10": cik10, "cikInt": int(key), "title": f"CIK {cik10}"}
    if not rec:
        Actor.log.warning(f"Could not resolve ticker or CIK: {target}")
        return {"resolved": False, "query": target, "rows": [], "xbrl": {}, "filingsCount": 0, "chunksCount": 0}

    cik10 = rec["cik10"]
    cik_int = rec["cikInt"]

    sub_task = asyncio.create_task(_get_json(client, SUBMISSIONS_URL.format(cik10=cik10), sem))
    facts_task = (
        asyncio.create_task(_get_json(client, COMPANY_FACTS_URL.format(cik10=cik10), sem, allow_404=True))
        if include_xbrl
        else None
    )

    sub_json = await sub_task
    facts_json = await facts_task if facts_task else {}

    company_name = str(sub_json.get("name") or rec.get("title") or rec["ticker"]).strip()
    tickers = sub_json.get("tickers") or []
    ticker = str(tickers[0] if tickers else rec["ticker"]).upper()
    exchanges = sub_json.get("exchanges") or []
    exchange = str(exchanges[0]) if exchanges else "US"
    sic = str(sub_json.get("sic") or "")
    sic_desc = str(sub_json.get("sicDescription") or "")
    fy_end = str(sub_json.get("fiscalYearEnd") or "")

    xbrl = parse_xbrl_snapshot(facts_json) if facts_json else {}

    recent = (sub_json.get("filings") or {}).get("recent") or {}
    forms = recent.get("form") or []
    acc_nums = recent.get("accessionNumber") or []
    f_dates = recent.get("filingDate") or []
    r_dates = recent.get("reportDate") or []
    p_docs = recent.get("primaryDocument") or []
    p_descs = recent.get("primaryDocDescription") or []
    items_arr = recent.get("items") or []

    matched_filings: list[dict[str, Any]] = []
    for idx, form in enumerate(forms):
        f_clean = str(form).strip().upper()
        if form_filter and f_clean not in form_filter:
            continue
        acc = str(acc_nums[idx]).strip()
        acc_nodash = acc.replace("-", "")
        doc = str(p_docs[idx]).strip()
        if not acc_nodash or not doc:
            continue
        matched_filings.append({
            "formType": f_clean,
            "accessionNumber": acc,
            "filingDate": str(f_dates[idx]) if idx < len(f_dates) else "",
            "reportDate": str(r_dates[idx]) if idx < len(r_dates) else "",
            "primaryDocDescription": str(p_descs[idx]) if idx < len(p_descs) else f_clean,
            "reportedItems": items_arr[idx] if idx < len(items_arr) else [],
            "filingUrl": ARCHIVES_DOC_URL.format(cik_int=cik_int, acc_nodash=acc_nodash, doc=doc),
        })
        if len(matched_filings) >= max_filings:
            break

    rows: list[dict[str, Any]] = []
    chunks_total = 0

    doc_texts: list[str] = [""] * len(matched_filings)
    if extract_chunks and matched_filings:
        fetched = await asyncio.gather(
            *[fetch_capped_text(client, mf["filingUrl"], sem) for mf in matched_filings],
            return_exceptions=True,
        )
        for i, res in enumerate(fetched):
            if isinstance(res, str):
                doc_texts[i] = res
            else:
                Actor.log.warning(f"Document fetch warning for {matched_filings[i]['filingUrl']}: {res}")

    for mf, raw_doc in zip(matched_filings, doc_texts):
        base_row = {
            "ticker": ticker,
            "cik": cik10,
            "companyName": company_name,
            "exchange": exchange,
            "sicCode": sic,
            "sicDescription": sic_desc,
            "fiscalYearEnd": fy_end,
            "formType": mf["formType"],
            "accessionNumber": mf["accessionNumber"],
            "filingDate": mf["filingDate"],
            "reportDate": mf["reportDate"],
            "reportedItems": mf["reportedItems"],
            "filingUrl": mf["filingUrl"],
            **xbrl,
        }
        if extract_chunks and raw_doc:
            md_clean = html_filing_to_clean_markdown(raw_doc)
            chunks = chunk_filing_markdown(
                md_clean,
                ticker=ticker,
                form_type=mf["formType"],
                accession=mf["accessionNumber"],
                max_chunks=max_chunks,
                chunk_max_chars=chunk_max_chars,
            )
            for ch in chunks:
                rows.append({**base_row, **ch})
            chunks_total += len(chunks)
        else:
            rows.append({
                **base_row,
                "chunkIndex": 1,
                "chunkId": f"sec-{ticker.lower()}-{mf['accessionNumber']}",
                "mcpResourceUri": f"sec://{ticker}/{mf['formType']}/{mf['accessionNumber']}",
                "secItemSection": mf["primaryDocDescription"] or mf["formType"],
                "estimatedTokens": 0,
                "markdownChunk": "",
            })

    return {
        "resolved": True,
        "ticker": ticker,
        "cik": cik10,
        "companyName": company_name,
        "exchange": exchange,
        "sicDescription": sic_desc,
        "xbrl": xbrl,
        "filingsCount": len(matched_filings),
        "chunksCount": chunks_total,
        "rows": rows,
    }


async def _get_json(client: httpx.AsyncClient, url: str, sem: asyncio.Semaphore, allow_404: bool = False) -> dict[str, Any]:
    async with sem:
        resp = await client.get(url, timeout=22.0)
        if allow_404 and resp.status_code == 404:
            return {}
        resp.raise_for_status()
        return resp.json()


def build_briefing_markdown(company_results: list[dict[str, Any]]) -> str:
    now_utc = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    lines = [
        "# SEC EDGAR Institutional Filings & US-GAAP XBRL Intelligence Briefing",
        f"_Generated: {now_utc}_",
        "",
        "## 1. US-GAAP XBRL Fundamental Snapshot",
        "",
        "| Ticker | Registrant | Revenue (USD) | Rev YoY | Net Income (USD) | Op Margin | Cash (USD) | Diluted EPS |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for c in company_results:
        if not c.get("resolved"):
            continue
        x = c.get("xbrl") or {}
        rev_s = f"${x['revenueUsd']:,.0f}" if x.get("revenueUsd") is not None else "N/A"
        yoy_s = f"{x['revenueYoyPct']:+.2f}%" if x.get("revenueYoyPct") is not None else "N/A"
        ni_s = f"${x['netIncomeUsd']:,.0f}" if x.get("netIncomeUsd") is not None else "N/A"
        om_s = f"{x['operatingMarginPct']:.2f}%" if x.get("operatingMarginPct") is not None else "N/A"
        cash_s = f"${x['cashAndEquivalentsUsd']:,.0f}" if x.get("cashAndEquivalentsUsd") is not None else "N/A"
        eps_s = f"${x['dilutedEps']:.2f}" if x.get("dilutedEps") is not None else "N/A"
        lines.append(
            f"| **{c['ticker']}** | {c['companyName']} | {rev_s} | {yoy_s} | {ni_s} | {om_s} | {cash_s} | {eps_s} |"
        )

    lines.extend(["", "## 2. Extracted SEC Filings & High-Signal Item Highlights", ""])
    for c in company_results:
        if not c.get("resolved"):
            continue
        lines.append(f"### {c['ticker']} — {c['companyName']} (CIK `{c['cik']}`)")
        seen_acc: set[str] = set()
        for r in c.get("rows", []):
            acc = r["accessionNumber"]
            if acc not in seen_acc:
                seen_acc.add(acc)
                lines.append(
                    f"- **{r['formType']}** (Filed `{r['filingDate']}`, Period `{r['reportDate']}`): "
                    f"[Official SEC Document]({r['filingUrl']})"
                )
            snippet = (r.get("markdownChunk") or "")[:280].replace("\n", " ").strip()
            if snippet:
                lines.append(f"  - _[{r['secItemSection']}]_ (`{r['mcpResourceUri']}`): {snippet}...")
        lines.append("")
    return "\n".join(lines)


async def main() -> None:
    async with Actor:
        actor_input = await Actor.get_input() or {}
        targets = actor_input.get("tickersOrCiks") or ["NVDA", "AAPL", "MSFT"]
        form_types = [str(f).strip().upper() for f in (actor_input.get("formTypes") or ["10-K", "10-Q", "8-K"]) if str(f).strip()]
        form_filter = set(form_types)
        max_filings = max(1, min(25, int(actor_input.get("maxFilingsPerCompany", 2))))
        include_xbrl = bool(actor_input.get("includeXbrlFinancials", True))
        extract_chunks = bool(actor_input.get("extractFilingMarkdownChunks", True))
        max_chunks = max(1, min(40, int(actor_input.get("maxChunksPerFiling", 4))))
        chunk_max_chars = max(500, min(8000, int(actor_input.get("chunkMaxChars", 2200))))
        user_agent = str(
            actor_input.get("secUserAgent") or "Quant FinTech Research Pipeline ops@zeitgeist-analytics.org"
        ).strip()

        headers = {
            "User-Agent": user_agent,
            "Accept-Encoding": "gzip, deflate",
            "Accept": "application/json, text/html, */*",
        }
        sem = asyncio.Semaphore(4)  # Polite concurrency strictly compliant with SEC 10 req/s Fair Access

        async with httpx.AsyncClient(headers=headers, http2=False) as client:
            Actor.log.info(f"Loading official SEC ticker-to-CIK registry for {len(targets)} target(s)...")
            ticker_map = await load_ticker_map(client, sem)

            results = await asyncio.gather(
                *[
                    process_company(
                        str(t),
                        ticker_map=ticker_map,
                        form_filter=form_filter,
                        max_filings=max_filings,
                        include_xbrl=include_xbrl,
                        extract_chunks=extract_chunks,
                        max_chunks=max_chunks,
                        chunk_max_chars=chunk_max_chars,
                        client=client,
                        sem=sem,
                    )
                    for t in targets
                ]
            )

        all_rows: list[dict[str, Any]] = []
        xbrl_matrix: list[dict[str, Any]] = []
        total_filings = 0
        total_xbrl = 0
        total_chunks = 0

        for res in results:
            if not res.get("resolved"):
                continue
            all_rows.extend(res["rows"])
            total_filings += int(res["filingsCount"])
            total_chunks += int(res["chunksCount"])
            if res.get("xbrl"):
                total_xbrl += 1
                xbrl_matrix.append({
                    "ticker": res["ticker"],
                    "cik": res["cik"],
                    "companyName": res["companyName"],
                    "exchange": res["exchange"],
                    "sicDescription": res["sicDescription"],
                    **res["xbrl"],
                })

        if all_rows:
            await Actor.push_data(all_rows)

        c_filings = await safe_charge("sec-filing-extracted", total_filings)
        c_xbrl = await safe_charge("xbrl-financials-enriched", total_xbrl)
        c_chunks = await safe_charge("rag-section-chunk-emitted", total_chunks)

        briefing_md = build_briefing_markdown(results)
        telemetry = {
            "generatedAtUtc": dt.datetime.now(dt.timezone.utc).isoformat(),
            "companiesResolved": len(xbrl_matrix),
            "filingsExtracted": total_filings,
            "ragChunksEmitted": total_chunks,
            "datasetRowsPushed": len(all_rows),
            "ppeEventsCharged": {
                "sec-filing-extracted": c_filings,
                "xbrl-financials-enriched": c_xbrl,
                "rag-section-chunk-emitted": c_chunks,
            },
        }

        await Actor.set_value("SEC_FINANCIAL_BRIEFING.md", briefing_md, content_type="text/markdown; charset=utf-8")
        await Actor.set_value("XBRL_FUNDAMENTALS_MATRIX.json", xbrl_matrix)
        await Actor.set_value("BILLING_TELEMETRY.json", telemetry)

        Actor.log.info(
            f"Completed SEC EDGAR extraction: {len(xbrl_matrix)} companies, "
            f"{total_filings} filings, {total_chunks} Item-aware RAG chunks."
        )
