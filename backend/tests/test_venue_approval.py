"""Exercise the reservation and administrator review workflow on isolated MySQL."""

import pytest

from tests.conftest import headers

pytestmark = pytest.mark.mysql


def data(response):
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["code"] == 0, body
    return body["data"]


def test_venue_approval_workflow(client, tokens):
    owner, admin, student = (headers(tokens[role]) for role in ("owner", "admin", "student"))
    path = "/api/venue-reservations"
    venue = data(client.get("/api/venues", headers=owner))[0]
    slots = [slot for slot in venue["slots"] if slot["available"]]
    first, second = slots[:2]

    def reserve(slot):
        return data(
            client.post(
                path,
                headers=owner,
                json={
                    "venueId": venue["id"],
                    "date": slot["date"],
                    "timeSlot": slot["timeSlot"],
                    "purpose": "社团例会",
                    "items": ["投影仪"],
                },
            )
        )

    def available(slot):
        venues = data(client.get("/api/venues", headers=owner, params={"date": slot["date"]}))
        current = next(item for item in venues if item["id"] == venue["id"])
        return next(
            item["available"] for item in current["slots"] if item["timeSlot"] == slot["timeSlot"]
        )

    rejected, approved = reserve(first), reserve(second)
    assert not available(first) and not available(second)
    assert client.get(path, headers=student).status_code == 403
    assert (
        client.put(f"{path}/{rejected['id']}", headers=owner, json={"action": "reject"}).status_code
        == 403
    )
    pending = data(client.get(path, headers=admin, params={"status": "pending", "pageSize": 1}))
    assert pending["total"] >= 2 and len(pending["list"]) == 1

    for item, decision, comment, expected in (
        (rejected, "reject", "场地维护", "rejected"),
        (approved, "approve", "同意使用", "approved"),
    ):
        response = data(
            client.put(
                f"{path}/{item['id']}", headers=admin, json={"action": decision, "comment": comment}
            )
        )
        assert response["status"] == expected
        assert response["comment"] == comment and response["reviewedAt"]
        result = data(client.get(path, headers=owner, params={"status": expected}))
        record = next(row for row in result["list"] if row["id"] == item["id"])
        assert record["comment"] == comment
        duplicate = client.put(f"{path}/{item['id']}", headers=admin, json={"action": decision})
        assert duplicate.json()["code"] == 1410

    assert available(first) and not available(second)
    notifications = data(client.get("/api/notifications", headers=owner, params={"type": "venue"}))
    assert notifications["total"] >= 2
    assert any("预约已通过" in item["content"] for item in notifications["list"])
    assert any("预约已被拒绝" in item["content"] for item in notifications["list"])
