"""End-to-end-ish tests for the phase-2 API surface."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

from api.models import DailyQueue, Item, ItemFeatures


def _seed_item(db, *, url, feed_id="https://example.com/feed", title="t", published_at=None):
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
            topics=["ml"],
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
    # features rendered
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


def test_create_session(client, auth):
    res = client.post(
        "/api/sessions",
        json={"query": "long-form philosophical essays", "randomness": 0.2},
        auth=auth,
    )
    # Real query path would hit ollama; we accept 200 with degraded=True too.
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["query"] == "long-form philosophical essays"
    assert body["randomness"] == 0.2


def test_default_mode_uses_priors_when_present(client, db_session, auth):
    """No query, no profile, no override — session route should consult the
    latest prior_weights row and reflect it in the response weights."""
    from api.models import PriorWeights

    db_session.add(
        PriorWeights(
            weights={"depth": 0.8, "topic_boost": {"philosophy": 0.5}},
            n_observations=42,
        )
    )
    db_session.commit()

    res = client.post("/api/sessions", json={}, auth=auth)
    assert res.status_code == 200, res.text
    body = res.json()
    assert "42 action" in (body["reasoning"] or "")
    # The blend with exploration_weights (alpha=0.7 on prior) should keep depth
    # well above the neutral 0.0 baseline.
    assert body["weights"]["depth"] > 0.4


def test_default_mode_without_priors_uses_neutral(client, auth):
    res = client.post("/api/sessions", json={}, auth=auth)
    assert res.status_code == 200, res.text
    body = res.json()
    assert "no priors" in (body["reasoning"] or "").lower() or "neutral" in (body["reasoning"] or "").lower()
