from src.context_builder import _build_citations, _format_context


def _make_official_chunk(title="Policy A", section="Sec 1", page="p.5", text="body"):
    return {
        "source_title": title,
        "section": section,
        "page_or_anchor": page,
        "text": text,
        "source_id": "pol_a",
        "official_url": "https://example.com",
    }


def _make_upload_chunk(filename="test.pdf", page="p.1", text="upload body"):
    return {
        "source_type": "user_upload",
        "filename": filename,
        "page_or_anchor": page,
        "text": text,
        "source_title": "User Upload",
        "official_url": "",
    }


def test_format_context_official():
    chunk = _make_official_chunk()
    result = _format_context([chunk])
    assert "Official UNC Source: Policy A" in result
    assert "Sec 1" in result
    assert "p.5" in result
    assert "body" in result


def test_format_context_upload():
    chunk = _make_upload_chunk()
    result = _format_context([chunk])
    assert "User Upload" in result
    assert "test.pdf" in result


def test_build_citations_dedup():
    chunk = _make_official_chunk()
    citations = _build_citations([chunk, chunk])
    assert len(citations) == 1


def test_build_citations_upload():
    chunk = _make_upload_chunk()
    citations = _build_citations([chunk])
    assert citations[0]["source_type"] == "user_upload"
    assert citations[0]["source_id"] == "user_upload"
