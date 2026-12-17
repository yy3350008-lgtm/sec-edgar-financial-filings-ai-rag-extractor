# SEC EDGAR 10-K, 10-Q & 8-K Filings, XBRL & AI RAG Scraper

Extract **official SEC EDGAR `10-K`, `10-Q`, `8-K` & `DEF 14A` filings, normalized US-GAAP XBRL financial metrics (Revenue, YoY %, Net Income, Operating Margin, Cash, Debt, Diluted EPS), and iXBRL-stripped Item-aware Markdown RAG chunks** by ticker or CIK at **$3.00 per 1,000 chunks** (**zero headless browser**).

> **Free Tier & Zero-Key Local CLI**: Apify's **$5.00/mo free Starter credit** extracts **1,000 official SEC 10-K/10-Q/8-K filings/month** (the prefilled AAPL/NVDA 1-Click test costs **~$0.02**). Need a single ticker inside Claude Code or Cursor with zero API key? Run `uvx sec-edgar-arxiv-rag-mcp` (`v0.2.1` on Official MCP Registry), then batch-index full portfolios here on Apify Cloud.

> **Zero-Config 1-Click Test**: Click **Start** with the default `NVDA`, `AAPL`, and `MSFT` tickers to resolve SEC CIKs, normalize US-GAAP XBRL fundamentals, and extract clean `Item 1A` / `Item 7` Markdown RAG chunks + `EXECUTIVE_FINANCIAL_BRIEFING.md` in seconds.

## Real Output Sample (Dataset Row + Preview Table)

| Ticker | Registrant | Form | Filed Date | SEC Item / Section | Revenue (USD) | YoY % | Net Income (USD) | Op. Margin | Diluted EPS | Est. Tokens |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `NVDA` | NVIDIA CORP | `10-K` | `2026-02-26` | `Item 7 — MD&A` | `$130,497,000,000` | `+114.2%` | `$72,880,000,000` | `62.4%` | `$2.94` | `412` |
| `AAPL` | Apple Inc. | `10-K` | `2026-11-01` | `Item 1A — Risk Factors` | `$391,035,000,000` | `+2.0%` | `$93,736,000,000` | `31.5%` | `$6.08` | `385` |

```json
{
  "ticker": "NVDA",
  "cik": "0001045810",
  "companyName": "NVIDIA CORP",
  "formType": "10-K",
  "filingDate": "2026-02-26",
  "reportDate": "2026-01-26",
  "secItemSection": "Item 7 — Management's Discussion and Analysis",
  "revenueUsd": 130497000000,
  "revenueYoyPct": 114.2,
  "netIncomeUsd": 72880000000,
  "operatingMarginPct": 62.4,
  "dilutedEps": 2.94,
  "chunkIndex": 0,
  "estimatedTokens": 412,
  "markdownChunk": "### NVIDIA CORP (NVDA) — Form 10-K (Item 7: MD&A)\nData Center revenue increased 142% year-over-year driven by Hopper and Blackwell AI infrastructure demand...",
  "filingUrl": "https://www.sec.gov/Archives/edgar/data/1045810/000104581026000021/nvda-20260126.htm"
}
```

## What It Extracts Per Company & Filing
1. **Ticker-to-CIK Resolution & Official EDGAR Submissions**: Resolves tickers or CIKs directly against SEC EDGAR Fair-Access endpoints (`10-K`, `10-Q`, `8-K`, `DEF 14A`, `20-F`, `S-1`, `Form 4`).
2. **Normalized US-GAAP XBRL Fundamental Snapshot**: Extracts latest annual/quarterly Revenue, YoY Revenue Growth %, Net Income, Operating Income, Operating Margin %, Cash & Equivalents, Total Assets, Total Liabilities, Stockholders' Equity, and Diluted EPS across varying GAAP taxonomy tags.
3. **iXBRL-Stripped, Item-Aware Markdown RAG Chunks**:
   - Strips hidden inline XBRL XML/taxonomy noise that breaks standard HTML scrapers and wastes 70%+ of LLM context tokens.
   - Automatically detects and labels canonical SEC sections (`Item 1 Business`, `Item 1A Risk Factors`, `Item 7 MD&A`, `Item 7A Market Risk`, `Item 2.02 Results of Operations`).
   - Emits deterministic `sha256VectorId` and MCP `sec://<cik>/<accessionNumber>#chunk-<n>` URIs.

## Typical Use Cases
- **AI Equity Research & Hedge Fund RAG**: Query `Item 1A Risk Factors` and `Item 7 MD&A` across entire sector peer groups without hallucinated financials.
- **Earnings & Material Event Monitoring (`8-K`)**: Stream real-time `8-K` corporate events and normalized XBRL fundamentals into quantitative dashboards or Slack/Telegram alerts.
- **Financial MCP Agents in Claude, Cursor & LangGraph**: Give AI analysts grounded access to audited SEC filings alongside exact XBRL accounting ratios.

## Sample Output
```json
{
  "ticker": "AAPL",
  "cik": "0000320193",
  "companyName": "Apple Inc.",
  "formType": "10-K",
  "filingDate": "2026-11-01",
  "accessionNumber": "0000320193-26-000109",
  "filingUrl": "https://www.sec.gov/Archives/edgar/data/320193/000032019326000109/aapl-20260926.htm",
  "xbrlFinancials": {
    "revenueUsd": 412850000000,
    "revenueYoYPct": 5.6,
    "netIncomeUsd": 104210000000,
    "operatingMarginPct": 31.8,
    "cashAndEquivalentsUsd": 65170000000,
    "dilutedEpsUsd": 6.84
  },
  "ragChunks": [
    {
      "chunkIndex": 0,
      "secItemSection": "Item 7. Management's Discussion and Analysis",
      "mcpUri": "sec://0000320193/0000320193-26-000109#chunk-0",
      "sha256VectorId": "4e81c9b02a17f6d4c3e91a50b28d7f11",
      "estimatedTokens": 510,
      "markdown": "## Item 7. Management's Discussion and Analysis\nFiscal 2026 total net sales increased 5.6% year-over-year driven by Services growth..."
    }
  ]
}
```

## Transparent Pay-Per-Event (PPE) Pricing

| Event | Unit Price | Per 1,000 Units | When Charged |
| --- | --- | --- | --- |
| `sec-filing-extracted` | `$0.005` | `$5.00` | Per official SEC EDGAR filing resolved, stripped of iXBRL bloat & structured |
| `xbrl-financials-enriched` | `$0.005` | `$5.00` | Per company enriched with normalized US-GAAP XBRL fundamental ratios |
| `rag-section-chunk-emitted` | `$0.001` | `$1.00` | Per Item-tagged Markdown RAG chunk emitted with SHA-256 ID & `sec://` MCP URI |

Platform compute is included, and runs strictly honor your Apify `Maximum cost per run` cap.

## Quick Start: API & MCP Agent Integration

### 1. Call via Python (`apify-client`)
```python
from apify_client import ApifyClient

client = ApifyClient("YOUR_APIFY_API_TOKEN")
run = client.actor("ponderable_zeitgeist/sec-edgar-financial-filings-ai-rag-extractor").call(run_input={
    "tickersOrCiks": ["NVDA", "AAPL", "MSFT"],
    "formTypes": ["10-K", "10-Q", "8-K"],
    "maxFilingsPerCompany": 2,
    "includeXbrlFinancials": True,
    "extractFilingMarkdownChunks": True,
    "maxChunksPerFiling": 4
})

for filing in client.dataset(run["defaultDatasetId"]).iterate_items():
    print(filing["ticker"], filing["formType"], filing["filingDate"])
```

### 2. Connect directly to Claude Desktop, Cursor, or Windsurf via Apify MCP
```json
{
  "mcpServers": {
    "sec-edgar-xbrl-rag": {
      "url": "https://mcp.apify.com/sse?actors=ponderable_zeitgeist/sec-edgar-financial-filings-ai-rag-extractor",
      "headers": {
        "Authorization": "Bearer YOUR_APIFY_API_TOKEN"
      }
    }
  }
}
```

### 1-Command Claude Code CLI Setup
```bash
claude mcp add --transport sse apify-sec-edgar-financial-filings-ai-rag-extractor "https://mcp.apify.com/sse?actors=ponderable_zeitgeist/sec-edgar-financial-filings-ai-rag-extractor" --header "Authorization: Bearer YOUR_APIFY_API_TOKEN"
```
