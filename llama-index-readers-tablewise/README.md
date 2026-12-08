# llama-index-readers-tablewise

LlamaIndex reader for [Tablewise](https://tablewise.dev). It converts PDF, Excel and Office files to Markdown and keeps tables as real rows and cells, so retrieval can answer questions such as "what was the total?".

On our [public benchmark](https://tablewise.dev/benchmark) (17 public PDF pages, same 3-vCPU machine), 0.92 of table rows come out exact, against 0.78 for Docling. Scanned pages score 0.97 against 0.80. The benchmark page lists its limits: the ground truth is ours and there is no held-out set. The notebook is public, so you can rerun it.

## Install

```bash
pip install llama-index-readers-tablewise
```

Get a free API key at [tablewise.dev](https://tablewise.dev): 50 units a month, no card. Then set `TABLEWISE_API_KEY`.

## Use

```python
from llama_index.core import SimpleDirectoryReader, VectorStoreIndex
from llama_index.readers.tablewise import TablewiseReader

reader = TablewiseReader()  # mode="fidelity" by default; "fast" is also available
docs = SimpleDirectoryReader(
    "reports/", file_extractor={".pdf": reader, ".xlsx": reader, ".docx": reader}
).load_data()
index = VectorStoreIndex.from_documents(docs)
```

You can also call it directly: `TablewiseReader().load_data("report.pdf")`. You get one `Document` per file. Its text is the Markdown the API returns, which starts with a provenance header naming the source file and the engine. The metadata the reader builds is scalar only, while anything you pass in `extra_info` goes through unchanged:
- `file_name` and `file_path`;
- `tablewise_engine` and `tablewise_units`;
- `tables` and `table_rows`;
- `needs_review` and `review_reasons`.

Files over 25 MB, the hosted API's limit, are refused before upload (set `max_bytes` to change that). Errors raise `TablewiseError`, which carries the API's `status` and `code`. Remote filesystems work through `SimpleDirectoryReader(..., fs=...)`.

## Data

Each file is uploaded to the hosted API at `api.tablewise.dev`. See the [privacy policy](https://tablewise.dev/privacy). The API key travels over HTTPS only, never follows a redirect, and is redacted from error messages.

MIT licensed.
