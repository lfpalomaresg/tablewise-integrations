"""LangChain document loader for Tablewise: PDF, Excel and Office files to Markdown that keeps tables intact."""
from __future__ import annotations

import os
from collections.abc import Iterator, Sequence
from pathlib import Path

from langchain_core.document_loaders import BaseLoader
from langchain_core.documents import Document

from ._client import DEFAULT_API_URL, DEFAULT_MAX_BYTES, convert, flat_metadata, resolve_api_key

PathLike = str | os.PathLike[str]


class TablewiseLoader(BaseLoader):
    """Convert local files with the Tablewise API and load them as one Markdown `Document` each.

    Args:
        file_path: one path or a list of paths (PDF, XLSX/XLS/CSV, DOCX, PPTX and more).
        api_key: Tablewise API key; defaults to the ``TABLEWISE_API_KEY`` environment variable.
        mode: ``"fidelity"`` (default, table structure first) or ``"fast"``.
        api_url: API base URL; https only.
        timeout: seconds per file.
        max_bytes: files above this size are refused before upload (the hosted API limit is 25 MB).

    Example:
        .. code-block:: python

            from langchain_tablewise import TablewiseLoader

            docs = TablewiseLoader("annual-report.pdf").load()
            print(docs[0].page_content[:500])
    """

    def __init__(self, file_path: PathLike | Sequence[PathLike], *, api_key: str | None = None,
                 mode: str = "fidelity", api_url: str = DEFAULT_API_URL, timeout: float = 300.0,
                 max_bytes: int = DEFAULT_MAX_BYTES) -> None:
        if isinstance(file_path, (str, os.PathLike)):
            self.file_paths = [Path(file_path)]
        else:
            self.file_paths = [Path(p) for p in file_path]
        self._api_key = resolve_api_key(api_key)
        self.mode = mode
        self.api_url = api_url
        self.timeout = timeout
        self.max_bytes = max_bytes

    def __repr__(self) -> str:
        return f"TablewiseLoader(file_paths={self.file_paths!r}, mode={self.mode!r}, api_url={self.api_url!r})"

    def lazy_load(self) -> Iterator[Document]:
        for path in self.file_paths:
            result = convert(path, api_key=self._api_key, mode=self.mode, api_url=self.api_url,
                             timeout=self.timeout, max_bytes=self.max_bytes, user_agent="langchain-tablewise")
            metadata = {"source": str(path), **flat_metadata(path.name, result, self.mode)}
            yield Document(page_content=result.markdown, metadata=metadata)
