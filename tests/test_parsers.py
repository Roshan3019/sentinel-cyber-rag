from app.parsers import DocumentParseError, parse_document


def test_parse_markdown():
    parsed = parse_document("guide.md", b"# Detection\n\nMonitor authentication failures.")
    assert parsed.char_count > 10
    assert parsed.media_type in {"text/markdown", "text/plain"}
    assert "authentication" in parsed.segments[0].text


def test_reject_unsupported_extension():
    try:
        parse_document("malware.exe", b"MZ")
    except DocumentParseError as exc:
        assert "Unsupported" in str(exc)
    else:
        raise AssertionError("Expected DocumentParseError")
