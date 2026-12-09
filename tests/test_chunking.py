from app.chunking import TextSegment, chunk_segments, normalize_text


def test_normalize_text_removes_noise():
    assert normalize_text("a\x00  b\r\n\r\n\r\nc") == "a b\n\nc"


def test_chunking_is_bounded_and_ordered():
    text = " ".join(f"token{i}" for i in range(500))
    chunks = chunk_segments([TextSegment(text=text, page=3)], chunk_size=500, overlap=80)
    assert len(chunks) > 2
    assert all(len(chunk.text) <= 500 for chunk in chunks)
    assert [chunk.ordinal for chunk in chunks] == list(range(len(chunks)))
    assert all(chunk.page == 3 for chunk in chunks)


def test_overlap_must_be_smaller_than_chunk():
    try:
        chunk_segments([TextSegment(text="hello")], chunk_size=500, overlap=500)
    except ValueError as exc:
        assert "overlap" in str(exc)
    else:
        raise AssertionError("Expected ValueError")
