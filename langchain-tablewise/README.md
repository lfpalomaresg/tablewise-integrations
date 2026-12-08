# langchain-tablewise

LangChain document loader for [Tablewise](https://tablewise.dev). It converts PDF, Excel and Office files to Markdown and keeps tables as real rows and cells, so a RAG pipeline can answer questions such as "what was the total?".

On our [public benchmark](https://tablewise.dev/benchmark) (17 public PDF pages, same 3-vCPU machine), 0.92 of table rows come out exact, against 0.78 for Docling. Scanned pages score 0.97 against 0.80. The benchmark page lists its limits: the ground truth is ours and there is no held-out set. The notebook is public, so you can rerun it.

## Install

```bash
pip install langchain-tablewise
```

Get a free API key at [tablewise.dev](https://tablewise.dev): 50 units a month, no card. Then:

```bash
export TABLEWISE_API_KEY=tw_live_...
```

## Use

```python
from langchain_tablewise import TablewiseLoader

loader = TablewiseLoader(["annual-report.pdf", "budget.xlsx"])  # or a single path
for doc in loader.lazy_load():
    print(doc.metadata["file_name"], doc.metadata.get("tables"), doc.metadata.get("needs_review"))
```

You get one `Document` per file. Its `page_content` is the Markdown the API returns, which starts with a provenance header naming the source file and the engine. The `metadata` the loader builds holds only scalar values (str, int, bool), so vector stores that reject nested values accept it:

| key | meaning |
|---|---|
| `source`, `file_name` | the local path and name |
| `tablewise_engine`, `tablewise_mode`, `tablewise_units` | the engine that converted the file, the mode and the units billed |
| `tables`, `table_rows` | how many Markdown tables and rows came out |
| `needs_review`, `review_reasons` | set when the file looks scanned, has no tables or has an empty table |

The options are `mode="fidelity"` (the default, which puts table structure first) or `"fast"`, plus `api_key`, `api_url` and `timeout`. Files over 25 MB, the hosted API's limit, are refused before upload (set `max_bytes` to change that). Errors raise `TablewiseError`, which carries the API's `status` and `code`, for example `quota_exceeded`.

## Data

Each file is uploaded to the hosted API at `api.tablewise.dev` for conversion. See the [privacy policy](https://tablewise.dev/privacy). The API key travels over HTTPS only, never follows a redirect, and is redacted from error messages.

MIT licensed. The LlamaIndex reader lives in the same repository: [`llama-index-readers-tablewise`](../llama-index-readers-tablewise).
