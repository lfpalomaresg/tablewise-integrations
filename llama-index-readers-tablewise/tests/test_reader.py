import pytest
from fake_api import FakeApi

from llama_index.readers.tablewise import TablewiseError, TablewiseReader


@pytest.fixture
def api():
    a = FakeApi()
    yield a
    a.close()


@pytest.fixture
def pdf(tmp_path):
    f = tmp_path / "report.pdf"
    f.write_bytes(b"%PDF-1.4 fake")
    return f


def test_load_data_returns_markdown_document(api, pdf):
    docs = TablewiseReader(api_key="tw_test", api_url=api.url).load_data(pdf, extra_info={"team": "finance"})
    assert len(docs) == 1
    assert "| TOTAL | 4 |" in docs[0].text
    meta = docs[0].metadata
    assert meta["file_name"] == "report.pdf" and meta["tablewise_engine"] == "propio"
    assert meta["team"] == "finance" and meta["needs_review"] is False
    assert all(isinstance(v, (str, int, float, bool)) for v in meta.values())
    req = api.requests[0]
    assert req["auth"] == "Bearer tw_test" and req["ua"] == "llama-index-readers-tablewise"
    assert req["fields"]["mode"]["content"] == b"fidelity"


def test_works_as_simple_directory_reader_extractor(api, tmp_path):
    from llama_index.core import SimpleDirectoryReader

    (tmp_path / "a.pdf").write_bytes(b"x")
    (tmp_path / "b.xlsx").write_bytes(b"y")
    reader = TablewiseReader(api_key="tw_test", api_url=api.url)
    docs = SimpleDirectoryReader(str(tmp_path), file_extractor={".pdf": reader, ".xlsx": reader}).load_data()
    assert sorted(d.metadata["file_name"] for d in docs) == ["a.pdf", "b.xlsx"]
    assert len(api.requests) == 2


def test_missing_key_fails_early(monkeypatch):
    monkeypatch.delenv("TABLEWISE_API_KEY", raising=False)
    with pytest.raises(TablewiseError, match="TABLEWISE_API_KEY"):
        TablewiseReader()


def test_api_error_is_raised(pdf):
    api = FakeApi(status=401, body={"detail": {"code": "invalid_key", "message": "Unknown or inactive API key."}})
    try:
        with pytest.raises(TablewiseError) as exc:
            TablewiseReader(api_key="tw_bad_key", api_url=api.url).load_data(pdf)
    finally:
        api.close()
    assert exc.value.code == "invalid_key"


def test_remote_filesystem_via_fs(api):
    import fsspec
    from llama_index.core import SimpleDirectoryReader

    fs = fsspec.filesystem("memory")
    fs.pipe("/bucket/q3.pdf", b"%PDF remote")
    reader = TablewiseReader(api_key="tw_test", api_url=api.url)
    docs = SimpleDirectoryReader("/bucket", fs=fs, file_extractor={".pdf": reader}).load_data()
    assert len(docs) == 1 and docs[0].metadata["file_name"] == "q3.pdf"
    assert api.requests[0]["fields"]["file"]["content"] == b"%PDF remote"


def test_remote_too_large_is_refused(api):
    import fsspec

    fs = fsspec.filesystem("memory")
    fs.pipe("/b/big.pdf", b"x" * 10)
    with pytest.raises(TablewiseError) as exc:
        TablewiseReader(api_key="tw_test", api_url=api.url, max_bytes=5).load_data("/b/big.pdf", fs=fs)
    assert exc.value.code == "too_large" and api.requests == []


def test_key_not_in_repr():
    assert "SECRET123" not in repr(TablewiseReader(api_key="tw_live_SECRET123"))
