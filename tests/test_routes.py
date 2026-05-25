"""End-to-end-ish tests for the API surface."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

from api.models import DailyQueue, Item, ItemFeatures


def _seed_item(db, *, url, feed_id="https://example.com/feed", title="t", published_at=None, topics=None):
    item = Item(
        url=url,
        feed_id=feed_id,
        title=title,
        published_at=published_at or datetime.now(UTC),
        content_html="<p>hi</p>",
        content_text="hi",
        word_count=1,
        status="analyzed",
    )
    db.add(item)
    db.flush()
    db.add(
        ItemFeatures(
            item_id=item.id,
            summary="hi",
            summary_source="llm",
            topics=topics or ["ml"],
            content_type="blog",
            reading_minutes=1,
            depth=0.5,
            novelty=0.5,
            quality=0.5,
            tone_scores={"technical": 1.0},
            dominant_tone="technical",
            model="test",
        )
    )
    db.flush()
    return item


def test_today_empty(client, auth):
    res = client.get("/api/items/today", auth=auth)
    assert res.status_code == 200
    body = res.json()
    assert body["items"] == []
    assert "session_id" not in body


def test_today_returns_queue_order(client, db_session, auth):
    now = datetime.now(UTC)
    a = _seed_item(db_session, url="https://x.test/a", published_at=now - timedelta(hours=1))
    b = _seed_item(db_session, url="https://x.test/b", published_at=now - timedelta(hours=2))
    c = _seed_item(db_session, url="https://x.test/c", published_at=now - timedelta(hours=3))
    db_session.add(
        DailyQueue(date=now.strftime("%Y-%m-%d"), item_ids=[c.id, a.id, b.id])
    )
    db_session.commit()

    res = client.get("/api/items/today", auth=auth)
    body = res.json()
    assert [i["id"] for i in body["items"]] == [c.id, a.id, b.id]
    assert body["items"][0]["features"]["dominant_tone"] == "technical"


def test_today_unauth(client):
    res = client.get("/api/items/today")
    assert res.status_code == 401


def test_get_item_404(client, auth):
    res = client.get("/api/items/nope", auth=auth)
    assert res.status_code == 404


def test_post_action_then_list(client, db_session, auth):
    item = _seed_item(db_session, url="https://x.test/a")
    db_session.commit()

    res = client.post(
        "/api/actions",
        json={"item_id": item.id, "action": "up"},
        auth=auth,
    )
    assert res.status_code == 200, res.text
    action_id = res.json()["id"]

    res2 = client.get(f"/api/actions?item_id={item.id}", auth=auth)
    assert res2.status_code == 200
    ids = [a["id"] for a in res2.json()]
    assert action_id in ids


def test_post_action_invalid(client, db_session, auth):
    item = _seed_item(db_session, url="https://x.test/a")
    db_session.commit()
    res = client.post(
        "/api/actions",
        json={"item_id": item.id, "action": "love"},
        auth=auth,
    )
    assert res.status_code == 400


def test_post_action_missing_item(client, auth):
    res = client.post(
        "/api/actions",
        json={"item_id": "ghost", "action": "up"},
        auth=auth,
    )
    assert res.status_code == 404


# ---- /api/weights --------------------------------------------------------


def test_get_weights_defaults_when_no_row(client, auth):
    res = client.get("/api/weights", auth=auth)
    assert res.status_code == 200
    body = res.json()
    # Defaults from api.ranking.Weights.
    assert body["weights"]["feed_trust"] == 1.0
    assert body["weights"]["depth"] == 0.0
    assert body["weights"]["p_up"] == 0.0
    assert body["available_topics"] == []
    assert body["updated_at"] is None


def test_post_weights_persists_and_round_trips(client, db_session, auth):
    payload = {"weights": {"depth": 0.7, "tone": {"philosophical": 0.6}, "p_up": 1.2}}
    res = client.post("/api/weights", json=payload, auth=auth)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["weights"]["depth"] == 0.7
    assert body["weights"]["tone"]["philosophical"] == 0.6
    assert body["weights"]["p_up"] == 1.2
    assert body["updated_at"] is not None

    # Round-trip via GET.
    res2 = client.get("/api/weights", auth=auth)
    body2 = res2.json()
    assert body2["weights"]["depth"] == 0.7
    assert body2["updated_at"] is not None


def test_post_weights_replaces_previous(client, auth):
    client.post("/api/weights", json={"weights": {"depth": 0.4}}, auth=auth)
    client.post("/api/weights", json={"weights": {"depth": 0.9, "novelty": 0.2}}, auth=auth)
    body = client.get("/api/weights", auth=auth).json()
    assert body["weights"]["depth"] == 0.9
    assert body["weights"]["novelty"] == 0.2


def test_get_weights_lists_available_topics(client, db_session, auth):
    _seed_item(db_session, url="https://x.test/a", topics=["ml", "philosophy"])
    _seed_item(db_session, url="https://x.test/b", topics=["ml", "rust"])
    db_session.commit()
    body = client.get("/api/weights", auth=auth).json()
    assert body["available_topics"] == ["ml", "philosophy", "rust"]


def test_post_weights_unauth(client):
    res = client.post("/api/weights", json={"weights": {}})
    assert res.status_code == 401
