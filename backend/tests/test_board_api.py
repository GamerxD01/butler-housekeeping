"""The API a 500-room hotel needs: search, filters, the overview, Needs attention, priority and queues."""


def numbers(response):
    return [r["number"] for r in response.json()["rooms"]]


# ---------- search and filters ----------

def test_searching_a_room_number_finds_just_that_room(client):
    response = client.get("/api/rooms", params={"q": "103"})

    assert numbers(response) == ["103"]
    assert response.json()["total"] == 1


def test_searching_3_or_3xx_shows_floor_3(client):
    for q in ("3", "3xx"):
        body = client.get("/api/rooms", params={"q": q, "limit": 200}).json()
        assert body["total"] == 50
        assert {r["floor"] for r in body["rooms"]} == {3}


def test_filters_combine_and_pages_add_up(client):
    dirty_on_3 = client.get("/api/rooms", params={"status": "dirty", "floor": 3, "limit": 200}).json()
    assert dirty_on_3["total"] > 0
    assert all(r["status"] == "dirty" and r["floor"] == 3 for r in dirty_on_3["rooms"])

    first = client.get("/api/rooms", params={"limit": 25}).json()
    second = client.get("/api/rooms", params={"limit": 25, "offset": 25}).json()
    assert first["total"] == 500
    assert not set(numbers_of(first)) & set(numbers_of(second))


def numbers_of(page):
    return [r["number"] for r in page["rooms"]]


def test_cleaner_priority_arriving_and_unassigned_filters(client):
    meena = client.get("/api/rooms", params={"cleaner": "Meena", "limit": 200}).json()["rooms"]
    assert meena and all(any(t["assignee"] == "Meena" for t in r["open_tasks"]) for r in meena)

    assert set(numbers(client.get("/api/rooms", params={"priority": True}))) == {"302", "507", "604", "912"}
    assert all(r["arriving_today"] for r in client.get("/api/rooms", params={"arriving": True}).json()["rooms"])

    unassigned = client.get("/api/rooms", params={"unassigned": True, "limit": 200}).json()["rooms"]
    assert "103" in [r["number"] for r in unassigned]
    assert all("unassigned" in r["reasons"] for r in unassigned)


def test_a_bad_filter_value_gets_a_clear_422(client):
    assert client.get("/api/rooms", params={"status": "sparkling"}).status_code == 422


# ---------- overview and Needs attention ----------

def test_overview_has_the_counts_and_every_room_as_a_tile(client):
    body = client.get("/api/overview").json()

    assert sum(body["summary"][s] for s in ("dirty", "ready", "occupied")) == 500
    assert body["summary"]["overdue"] == 2
    assert [row["floor"] for row in body["floors"]] == list(range(10, 0, -1))
    tiles = {t["number"]: t for row in body["floors"] for t in row["rooms"]}
    assert len(tiles) == 500
    assert tiles["507"]["overdue"] and tiles["302"]["priority"]


def test_the_manager_list_is_sorted_and_says_why(client):
    rooms = client.get("/api/attention").json()

    assert {rooms[0]["number"], rooms[1]["number"]} == {"507", "912"}
    assert all(r["reasons"] for r in rooms)
    room_912 = next(r for r in rooms if r["number"] == "912")
    assert room_912["suggested_cleaner"] == "Neha"  # Divya (floor 9) has 9 jobs, 6 above Joseph's 3: overloaded, so a floater


def test_a_cleaner_list_has_only_their_work_and_free_urgent_work_on_their_floor(client):
    rooms = client.get("/api/attention", params={"cleaner": "Divya"}).json()

    assert rooms[0]["number"] == "912"
    for room in rooms:
        mine = any(t["assignee"] == "Divya" for t in room["open_tasks"])
        assert mine or room["floor"] == 9


def test_attention_can_be_filtered_by_reason_and_floor(client):
    overdue = client.get("/api/attention", params={"reason": "overdue"}).json()
    assert {r["number"] for r in overdue} == {"507", "912"}
    assert all(r["floor"] == 5 for r in client.get("/api/attention", params={"floor": 5}).json())


# ---------- priority and queues ----------

def test_a_guest_request_nobody_has_gets_a_suggested_cleaner(client):
    """Staff add "Bring shampoo" for 908: it shows in Needs attention with someone suggested to take it."""
    request = client.post("/api/rooms/908/requests", json={"text": "I need shampoo"}).json()
    client.post(f"/api/requests/{request['id']}/add-task", json={"title": "Bring shampoo"})

    room = next(r for r in client.get("/api/attention").json() if r["number"] == "908")

    assert "open_request" in room["reasons"]
    assert [t["title"] for t in room["open_tasks"] if t["kind"] == "request"] == ["Bring shampoo"]
    assert room["suggested_cleaner"] == "Neha"  # Divya, floor 9's cleaner, is overloaded (9 jobs vs 3)


def test_the_manager_marks_a_room_priority_and_it_tops_the_cleaners_queue(client):
    queue = client.get("/api/cleaners/Ravi/queue").json()
    last = queue[-1]["room"]["number"]

    room = client.post(f"/api/rooms/{last}/priority", json={"level": "urgent", "ready_by": "23:59", "reason": "VIP"}).json()

    assert room["priority"] == "urgent" and room["priority_reason"] == "VIP" and room["deadline"]
    assert client.get("/api/cleaners/Ravi/queue").json()[0]["room"]["number"] == last


def test_priority_can_be_cleared_and_bad_input_is_refused(client):
    assert client.delete("/api/rooms/302/priority").json()["priority"] == "normal"
    assert client.post("/api/rooms/302/priority", json={"level": "extreme"}).status_code == 422
    assert client.post("/api/rooms/999/priority", json={"level": "high"}).status_code == 404


def test_checking_in_the_next_guest_clears_the_priority(client):
    task = next(t for t in client.get("/api/rooms/302").json()["open_tasks"] if t["kind"] == "cleaning")
    client.post(f"/api/tasks/{task['id']}/complete")

    room = client.post("/api/rooms/302/check-in").json()

    assert room["status"] == "occupied" and room["priority"] == "normal" and room["ready_by"] is None


def test_cleaners_come_with_their_home_floor_and_open_jobs(client):
    cleaners = {c["name"]: c for c in client.get("/api/cleaners").json()}

    assert len(cleaners) == 12
    assert cleaners["Meena"]["floor"] == 3 and cleaners["Neha"]["floor"] is None
    assert cleaners["Meena"]["open_jobs"] == len(client.get("/api/cleaners/Meena/queue").json())
    assert client.get("/api/cleaners/Nobody/queue").status_code == 404


def test_reset_demo_puts_the_rooms_back(client):
    client.post("/api/rooms/101/check-out")
    assert client.post("/api/demo/reset").status_code == 204
    assert client.get("/api/rooms/101").json()["status"] == "occupied"
