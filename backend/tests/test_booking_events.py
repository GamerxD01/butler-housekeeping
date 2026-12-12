SAMPLE_EVENTS = [  # from the exercise brief, in the order they arrive
    {"event_id": "e1", "type": "checkout", "room": "101", "occurred_at": "2027-01-10T10:00:00Z"},
    {"event_id": "e1", "type": "checkout", "room": "101", "occurred_at": "2027-01-10T10:00:00Z"},
    {"event_id": "e2", "type": "checkin", "room": "102", "occurred_at": "2027-01-10T14:00:00Z"},
    {"event_id": "e3", "type": "checkout", "room": "102", "occurred_at": "2027-01-10T09:00:00Z"},
]


def test_sample_updates_leave_rooms_in_the_right_state(client):
    results = client.post("/api/events", json=SAMPLE_EVENTS).json()

    assert [r["result"] for r in results] == ["applied", "duplicate", "applied", "out_of_order"]
    room_101 = client.get("/api/rooms/101").json()
    room_102 = client.get("/api/rooms/102").json()
    assert room_101["status"] == "dirty"
    assert len([t for t in room_101["open_tasks"] if t["kind"] == "cleaning"]) == 1
    assert room_102["status"] == "occupied"  # its checkout happened before the check-in


def test_sending_the_same_batch_again_changes_nothing(client):
    client.post("/api/events", json=SAMPLE_EVENTS)
    before = client.get("/api/rooms").json()

    results = client.post("/api/events", json=SAMPLE_EVENTS).json()

    assert {r["result"] for r in results} == {"duplicate"}
    assert client.get("/api/rooms").json() == before


def test_unknown_room_is_reported_not_applied(client):
    event = {"event_id": "x1", "type": "checkout", "room": "999", "occurred_at": "2027-01-10T10:00:00Z"}

    assert client.post("/api/events", json=[event]).json()[0]["result"] == "unknown_room"
