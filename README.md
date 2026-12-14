# SEC EDGAR 10-K, 10-Q & 8-K Financial Filings, US-GAAP XBRL & AI RAG Chunker

Fast, zero-browser **SEC EDGAR institutional financial intelligence extractor** and **Item-aware Markdown / MCP RAG chunker** built for AI equity research agents, hedge funds, financial analysts, LangChain / LlamaIndex pipelines, and Model Context Protocol (`sec://`) workflows.

## Key Capabilities

- **Instant Ticker & CIK Resolution**: Resolves any US public ticker (`NVDA`, `AAPL`, `MSFT`, `TSLA`, `BRK-B`) or 10-digit CIK directly against the official SEC registrant index.
- **Normalized US-GAAP XBRL Fundamentals**: Extracts and normalizes official XBRL `companyfacts` (`Revenue`, `YoY Revenue Growth %`, `Net Income`, `Operating Income`, `Operating Margin %`, `Cash & Equivalents`, `Total Assets`, `Total Liabilities`, and `Diluted EPS`).
- **iXBRL-Cleaned, Table-Preserved Markdown**: Strips hidden `<ix:header>` XBRL bloat while converting financial tables into clean Markdown pipe tables and promoting SEC Item headings (`Item 1A. Risk Factors`, `Item 7. MD&A`, `Item 2.02 Results of Operations`, `Item 8.01 Other Events`).
- **Vector & MCP Ready**: Every chunk carries a deterministic SHA-256 `chunkId`, token estimate, and `sec://{TICKER}/{FORM}/{ACCESSION}#chunk-{N}` MCP resource URI, plus an executive `SEC_FINANCIAL_BRIEFING.md` and `XBRL_FUNDAMENTALS_MATRIX.json` in the Key-Value Store.

## Example Input

```json
{
  "tickersOrCiks": ["NVDA", "AAPL", "MSFT"],
  "formTypes": ["10-K", "10-Q", "8-K"],
  "maxFilingsPerCompany": 2,
  "includeXbrlFinancials": true,
  "extractFilingMarkdownChunks": true,
  "maxChunksPerFiling": 4,
  "chunkMaxChars": 2200
}
```
