from worker.topics import normalize


def test_lowercase_and_slug():
    assert normalize(["Machine Learning"]) == ["ml"]
    assert normalize(["Rust", "RUST"]) == ["rust"]


def test_synonyms_collapse():
    out = normalize(["machine-learning", "deep-learning", "ai"])
    assert out == ["ml"]


def test_idempotent():
    once = normalize(["Machine Learning", "Philosophy", "ml", "phil"])
    twice = normalize(once)
    assert twice == once


def test_empty_and_garbage_dropped():
    assert normalize(["", None, "  ", "   --  "]) == []  # type: ignore[list-item]


def test_preserves_first_seen_order():
    out = normalize(["Rust", "Python", "rust-lang"])
    assert out == ["rust", "python"]
