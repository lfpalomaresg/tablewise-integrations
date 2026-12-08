"""LlamaIndex reader for Tablewise: PDF, Excel and Office files to Markdown that keeps tables intact."""
from __future__ import annotations

import os
from collections.abc import Iterable
from pathlib import Path, PurePosixPath
from typing import Any

from llama_index.core.readers.base import BaseReader
from llama_index.core.schema import Document

from ._client import (DEFAULT_API_URL, DEFAULT_MAX_BYTES, TablewiseError, convert, flat_metadata,
                      resolve_api_key)

PathLike = str | os.PathLike[str]


class TablewiseReader(BaseReader):
    """Convert files with the Tablewise API; one Markdown `Document` per file.

    Args:
        api_key: Tablewise API key; defaults to the ``TABLEWISE_API_KEY`` environment variable.
        mode: ``"fidelity"`` (default, table structure first) or ``"fast"``.
        api_url: API base URL; https only.
        timeout: seconds per file.
        max_bytes: files above this size are refused before upload (the hosted API limit is 25 MB).

    Works standalone or as a ``SimpleDirectoryReader`` file extractor, including remote
    filesystems (``fs=``)::

        from llama_index.core import SimpleDirectoryReader
        from llama_index.readers.tablewise import TablewiseReader

        reader = TablewiseReader()
        docs = SimpleDirectoryReader("reports/", file_extractor={".pdf": reader, ".xlsx": reader}).load_data()
    """

    def __init__(self, *, api_key: str | None = None, mode: str = "fidelity",
                 api_url: str = DEFAULT_API_URL, timeout: float = 300.0,
                 max_bytes: int = DEFAULT_MAX_BYTES) -> None:
        super().__init__()
        self._api_key = resolve_api_key(api_key)
        self._mode = mode
        self._api_url = api_url
        self._timeout = timeout
        self._max_bytes = max_bytes

    def __repr__(self) -> str:
        return f"TablewiseReader(mode={self._mode!r}, api_url={self._api_url!r})"

    def _read_remote(self, fs: Any, path: str) -> bytes:
        size = fs.size(path)
        if size is not None and size > self._max_bytes:
            raise TablewiseError(f"{path} is {size} bytes; the API accepts up to {self._max_bytes}.",
                                 code="too_large")
        with fs.open(path, "rb") as fh:
            data = fh.read(self._max_bytes + 1)
        if len(data) > self._max_bytes:
            raise TablewiseError(f"{path} exceeds {self._max_bytes} bytes.", code="too_large")
        return data

    def lazy_load_data(self, file: PathLike | Iterable[PathLike], extra_info: dict[str, Any] | None = None,
                       fs: Any = None, **kwargs: Any) -> Iterable[Document]:
        paths = [file] if isinstance(file, (str, os.PathLike)) else list(file)
        for p in paths:
            common = dict(api_key=self._api_key, mode=self._mode, api_url=self._api_url,
                          timeout=self._timeout, max_bytes=self._max_bytes,
                          user_agent="llama-index-readers-tablewise")
            if fs is not None:
                name = PurePosixPath(str(p)).name
                result = convert(data=self._read_remote(fs, str(p)), filename=name, **common)
            else:
                name = Path(p).name
                result = convert(p, **common)
            metadata = {"file_path": str(p), **flat_metadata(name, result, self._mode)}
            metadata.update(extra_info or {})  # caller-supplied, passed through as given
            yield Document(text=result.markdown, metadata=metadata)

    def load_data(self, file: PathLike | Iterable[PathLike], extra_info: dict[str, Any] | None = None,
                  fs: Any = None, **kwargs: Any) -> list[Document]:
        return list(self.lazy_load_data(file, extra_info=extra_info, fs=fs, **kwargs))
