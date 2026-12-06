# Synthetic OCR and Parsing Benchmark: English, Hindi, and Tamil Invoices

**Run date:** 2026-12-05  
**Scope:** Synthetic-only engineering benchmark; not a real-world accuracy study  
**Implementation checkpoint:** `6ee907a` (`Handle OCR-corrupted currency prefixes`)

## Executive summary

The benchmark evaluated the current page-aware PDF reader and deterministic invoice parser against image-only, single-page synthetic invoices in English, Hindi, and Tamil. It used ten repeated runs per language, for 30 OCR-plus-parser runs in total. After a parser adjustment for a Hindi OCR-confused currency prefix, all three language fixtures returned the expected invoice number and total in all ten repeated runs. The OCR output contained a recognizable language-specific label marker in all 30 runs.

This result applies only to the three generated templates and the two tested fields (invoice number and total). Repeating the same template ten times does not provide ten independent layouts or representative vendor documents. These rates must not be presented as real-invoice accuracy, broad language coverage, or a production performance guarantee.

## Benchmark setup

- **Documents:** One synthetic scanned invoice template per language, each rendered as a single-page image embedded in a PDF. The same known field values and layout for a language were reused for all ten repetitions.
- **OCR:** `PDFTextReader` with the configured `eng+hin+tam` Tesseract language combination. The reader renders pages at its configured 160 DPI and applies its page, pixel, and OCR-time bounds.
- **Parser:** The application's deterministic `TextLayerExtractor`, run on OCR text. No AI/LLM, external service, or real invoice data was used.
- **OCR/script metric:** OCR returned non-empty text and the expected language-specific label marker was present (`Invoice Number`, `चालान`, or `விலைப்பட்டியல்`).
- **Field parsing metric:** Both the expected invoice number and the exact total `118.00` were parsed. Other invoice fields were not included in this benchmark's success criterion.
- **Timing:** Wall-clock time for one OCR-plus-parse pass, including PDF page reading/rendering, Tesseract OCR, and deterministic parsing. Median and nearest-rank p95 are calculated across ten runs; with ten observations, p95 is the slowest observed run.
- **Environment:** Manus Sandbox, Python 3.12, Tesseract 5.3.4, English/Hindi/Tamil trained data, and installed Noto test fonts for Devanagari and Tamil. These are local sandbox measurements.

## Results after the parser fix

| Language | Script marker recognized | Invoice number + total parsed | Median OCR + parse | p95 OCR + parse |
|---|---:|---:|---:|---:|
| English | 10/10 (100%) | 10/10 (100%) | 640.6 ms | 650.1 ms |
| Hindi | 10/10 (100%) | 10/10 (100%) | 739.9 ms | 780.4 ms |
| Tamil | 10/10 (100%) | 10/10 (100%) | 915.9 ms | 1,117.0 ms |
| **Combined** | **30/30 (100%)** | **30/30 (100%)** | — | — |

### Comparison with the immediately preceding benchmark

| Language | Field-pair success before fix | Field-pair success after fix | Observed issue / adjustment |
|---|---:|---:|---|
| English | 10/10 | 10/10 | No regression indicated by these synthetic runs. |
| Hindi | 0/10 | 10/10 | OCR rendered `INR` as a corrupted prefix such as `[111`; parser now tolerates a bounded character set in the currency-prefix position. |
| Tamil | 10/10 | 10/10 | OCR inserted zero-width non-joiner characters in Tamil labels; parser removes those characters before matching. |

The first run measured median/p95 times of 645.2/709.5 ms for English, 736.3/795.9 ms for Hindi, and 911.4/995.3 ms for Tamil. These earlier timing observations were collected in a separate run and are not a controlled before/after performance experiment. Differences between the two runs should not be interpreted as a speedup or slowdown.

## Interpretation

The tested Tesseract setup reliably produced non-empty OCR and the selected script markers for these specific rendered samples. The parser successfully extracted the tested number-and-total pair after the Hindi prefix change. Tamil label matching also depends on normalization of invisible joiner characters emitted by OCR.

The Hindi adjustment is deliberately bounded, but accepting a visually corrupted currency token is still a heuristic. It does not independently validate that the source currency is INR, and it cannot correct arbitrary OCR corruption in amounts, labels, dates, tax IDs, or names. Parser success in this test does not mean every extracted field is correct or suitable for a financing decision.

## Limits and non-claims

This benchmark does **not** establish:

- accuracy on real invoices, unseen layouts, vendor templates, or low-quality scans;
- general OCR coverage for all Indian languages or dialects;
- robustness to rotation, skew, blur, compression, handwriting, tables, multi-page invoices, or mixed scripts beyond these samples;
- correct extraction of every invoice field, line items, GSTINs, dates, supplier/buyer identities, tax arithmetic, or currency;
- API/database/storage persistence performance or end-to-end production latency; the benchmark directly measured the PDF reader and parser, while separate API upload tests cover synthetic uploads;
- production readiness or suitability for automated verification, risk scoring, lending, or financing decisions.

## Verification status

After the prefix fix, the full backend suite reported **53 passed**, Ruff passed, and `git diff --check` passed. The repository's separate full project run had previously passed five contract tests, 49 backend tests, frontend typecheck/lint, and production frontend build; those earlier counts predate the four added parser regression cases. The benchmark itself did not call an LLM, connect to Supabase, or use production credentials.

For a meaningful real-world accuracy study, use a consented, privacy-reviewed, representative, manually labeled corpus covering multiple vendors and scan conditions in each language, with field-level scoring and a holdout set. Until that evaluation and the security/review gates are complete, keep extraction outputs review-only and do not describe the synthetic rates as real-world performance.
