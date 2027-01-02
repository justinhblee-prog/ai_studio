"""2027-01-03: the owner locks an announcer for AI use; people (and the owner) can still choose it by hand."""
from tests.test_ops_overview import auth, client, env  # noqa: F401  (operator = user-o, everyone else is not)


def locks():
    r = client.get("/v1/announcers/ai-locks")
    assert r.status_code == 200
    return r.json()["ai_locked"]


def test_list_is_public_and_empty_at_first(env):
    assert locks() == []


def test_only_the_owner_can_switch_and_the_switch_persists(env):
    assert client.put("/v1/announcers/harin_front/ai-lock", json={"ai_locked": True}).status_code == 401
    assert client.put("/v1/announcers/harin_front/ai-lock", headers=auth("a"), json={"ai_locked": True}).status_code == 403
    assert locks() == []
    r = client.put("/v1/announcers/harin_front/ai-lock", headers=auth("o"), json={"ai_locked": True})
    assert r.status_code == 200 and r.json() == {"announcer_id": "harin_front", "ai_locked": True}
    client.put("/v1/announcers/rua_front/ai-lock", headers=auth("o"), json={"ai_locked": True})
    assert locks() == ["harin_front", "rua_front"]
    # locking twice is harmless, unlocking removes it
    client.put("/v1/announcers/harin_front/ai-lock", headers=auth("o"), json={"ai_locked": True})
    client.put("/v1/announcers/harin_front/ai-lock", headers=auth("o"), json={"ai_locked": False})
    assert locks() == ["rua_front"]


def test_rights_probe_and_input_checks(env):
    assert client.get("/v1/announcers/ai-locks/me", headers=auth("o")).json() == {"can_edit": True}
    assert client.get("/v1/announcers/ai-locks/me", headers=auth("a")).json() == {"can_edit": False}
    assert client.get("/v1/announcers/ai-locks/me").status_code == 401
    assert client.put("/v1/announcers/bad id!/ai-lock", headers=auth("o"), json={"ai_locked": True}).status_code in (404, 422)
    assert client.put("/v1/announcers/harin_front/ai-lock", headers=auth("o"), json={"ai_locked": True, "x": 1}).status_code == 422


def test_routes_stay_out_of_the_published_contract(env):
    from app.main import app
    paths = app.openapi()["paths"]
    assert not any(p.startswith("/v1/announcers/") for p in paths)
