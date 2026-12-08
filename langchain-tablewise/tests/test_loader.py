import pytest
from fake_api import FakeApi

from langchain_tablewise import TablewiseError, TablewiseLoader


@pytest.fixture
def pdf(tmp_path):
    f = tmp_path / "informe anual.pdf"
    f.write_bytes(b"%PDF-1.4 fake")
    return f


@pytest.fixture
def api():
    a = FakeApi()
    yield a
    a.close()


def test_loads_markdown_and_flat_metadata(api, pdf):
    docs = TablewiseLoader(pdf, api_key="tw_test", api_url=api.url).load()
    assert len(docs) == 1
    assert "| TOTAL | 4 |" in docs[0].page_content
    meta = docs[0].metadata
    assert meta["source"] == str(pdf) and meta["file_name"] == "informe anual.pdf"
    assert meta["tablewise_engine"] == "propio" and meta["tablewise_units"] == 1
    assert meta["tables"] == 1 and meta["table_rows"] == 1 and meta["needs_review"] is False
    assert all(isinstance(v, (str, int, float, bool)) for v in meta.values())


def test_sends_bearer_key_file_and_mode(api, pdf):
    TablewiseLoader(pdf, api_key="tw_test", mode="fast", api_url=api.url).load()
    req = api.requests[0]
    assert req["path"] == "/v1/convert"
    assert req["auth"] == "Bearer tw_test"
    assert req["ua"] == "langchain-tablewise"
    assert req["fields"]["mode"]["content"] == b"fast"
    assert req["fields"]["file"]["filename"] == "informe anual.pdf"
    assert req["fields"]["file"]["content"] == b"%PDF-1.4 fake"


def test_several_files_one_document_each(api, tmp_path):
    files = []
    for n in ("a.pdf", "b.xlsx"):
        f = tmp_path / n
        f.write_bytes(b"x")
        files.append(f)
    docs = list(TablewiseLoader(files, api_key="tw_test", api_url=api.url).lazy_load())
    assert [d.metadata["file_name"] for d in docs] == ["a.pdf", "b.xlsx"]


def test_key_from_environment(api, pdf, monkeypatch):
    monkeypatch.setenv("TABLEWISE_API_KEY", "tw_env")
    TablewiseLoader(pdf, api_url=api.url).load()
    assert api.requests[0]["auth"] == "Bearer tw_env"


def test_missing_key_fails_early(pdf, monkeypatch):
    monkeypatch.delenv("TABLEWISE_API_KEY", raising=False)
    with pytest.raises(TablewiseError, match="TABLEWISE_API_KEY"):
        TablewiseLoader(pdf)


def test_api_error_carries_code_and_message(pdf):
    api = FakeApi(status=402, body={"detail": {"code": "quota_exceeded", "message": "only 3 are left"}})
    try:
        with pytest.raises(TablewiseError) as exc:
            TablewiseLoader(pdf, api_key="tw_test", api_url=api.url).load()
    finally:
        api.close()
    assert exc.value.status == 402 and exc.value.code == "quota_exceeded"
    assert "only 3 are left" in str(exc.value)


def test_redirect_is_refused_so_the_key_never_travels(pdf):
    target = FakeApi()
    api = FakeApi(redirect=target.url + "/v1/convert")
    try:
        with pytest.raises(TablewiseError) as exc:
            TablewiseLoader(pdf, api_key="tw_test", api_url=api.url).load()
    finally:
        api.close()
        target.close()
    assert exc.value.status == 302
    assert target.requests == []


def test_plain_http_rejected_outside_localhost(pdf):
    with pytest.raises(ValueError, match="https"):
        TablewiseLoader(pdf, api_key="tw_test", api_url="http://api.example.com").load()


def test_bad_mode_and_missing_file(api, tmp_path):
    with pytest.raises(ValueError, match="mode"):
        TablewiseLoader(tmp_path / "x.pdf", api_key="tw_test", mode="turbo", api_url=api.url).load()
    with pytest.raises(FileNotFoundError):
        TablewiseLoader(tmp_path / "missing.pdf", api_key="tw_test", api_url=api.url).load()
    assert api.requests == []


def test_response_without_markdown_is_an_error(pdf):
    api = FakeApi(body={"engine": "propio"})
    try:
        with pytest.raises(TablewiseError, match="markdown"):
            TablewiseLoader(pdf, api_key="tw_test", api_url=api.url).load()
    finally:
        api.close()


def test_key_never_appears_in_repr(api, pdf):
    loader = TablewiseLoader(pdf, api_key="tw_live_SECRET123", api_url=api.url)
    assert "SECRET123" not in repr(loader)
    assert not any("SECRET123" in str(v) for v in vars(loader).values() if not str(v).startswith("tw_live"))


def test_malformed_key_is_refused_without_echo(pdf):
    with pytest.raises(TablewiseError) as exc:
        TablewiseLoader(pdf, api_key="tw_live_abc\r\nX-Evil: 1")
    assert "abc" not in str(exc.value)


def test_api_error_reflecting_the_key_is_redacted(pdf):
    api = FakeApi(status=400, body={"detail": {"code": "bad", "message": "got Bearer tw_live_SECRET123"}})
    try:
        with pytest.raises(TablewiseError) as exc:
            TablewiseLoader(pdf, api_key="tw_live_SECRET123", api_url=api.url).load()
    finally:
        api.close()
    assert "SECRET123" not in str(exc.value) and "SECRET123" not in str(exc.value.detail)


def test_too_large_is_refused_before_upload(api, pdf):
    with pytest.raises(TablewiseError) as exc:
        TablewiseLoader(pdf, api_key="tw_test", api_url=api.url, max_bytes=4).load()
    assert exc.value.code == "too_large"
    assert api.requests == []


def test_non_ascii_and_quoted_filename(api, tmp_path):
    f = tmp_path / 'informe-año-€ "x".pdf'
    f.write_bytes(b"x")
    TablewiseLoader(f, api_key="tw_test", api_url=api.url).load()
    assert api.requests[0]["fields"]["file"]["filename"] == "informe-año-€ _x_.pdf"


def test_malformed_quality_never_leaks_non_scalars(pdf):
    api = FakeApi(body={"markdown": "x", "engine": ["a"], "units": "3",
                        "quality": {"tables": [1], "table_rows": None, "review": 1, "reasons": "scanned"}})
    try:
        meta = TablewiseLoader(pdf, api_key="tw_test", api_url=api.url).load()[0].metadata
    finally:
        api.close()
    assert all(isinstance(v, (str, int, float, bool)) for v in meta.values())
    assert "tables" not in meta and "tablewise_engine" not in meta and meta["needs_review"] is True


def test_non_json_success_is_a_tablewise_error(pdf):
    api = FakeApi()
    api.body = None  # handler below sends raw text
    api.raw = b"<html>gateway</html>"
    try:
        with pytest.raises(TablewiseError, match="not JSON"):
            TablewiseLoader(pdf, api_key="tw_test", api_url=api.url).load()
    finally:
        api.close()


def test_key_in_error_dict_keys_is_redacted(pdf):
    api = FakeApi(status=400, body={"detail": {"tw_live_SECRET123": "invalid"}})
    try:
        with pytest.raises(TablewiseError) as exc:
            TablewiseLoader(pdf, api_key="tw_live_SECRET123", api_url=api.url).load()
    finally:
        api.close()
    assert "SECRET123" not in repr(exc.value.detail)
