def room(client, number):
    response = client.get(f"/api/rooms/{number}")
    assert response.status_code == 200
    return response.json()


def cleaning_tasks(room_json):
    return [t for t in room_json["open_tasks"] if t["kind"] == "cleaning"]


def test_check_out_makes_room_dirty_and_creates_one_cleaning_task(client):
    response = client.post("/api/rooms/101/check-out")

    assert response.status_code == 200
    assert response.json()["status"] == "dirty"
    assert len(cleaning_tasks(response.json())) == 1


def test_completing_the_cleaning_task_makes_room_ready(client):
    task = cleaning_tasks(client.post("/api/rooms/101/check-out").json())[0]

    client.patch(f"/api/tasks/{task['id']}", json={"assignee": "Meena"})
    response = client.post(f"/api/tasks/{task['id']}/complete")

    assert response.json()["status"] == "ready"
    assert response.json()["cleaned_by"] == "Meena"
    assert cleaning_tasks(response.json()) == []


def test_full_cycle_ready_room_can_take_a_new_guest(client):
    response = client.post("/api/rooms/104/check-in", json={"guest_name": "Priya"})

    assert response.json()["status"] == "occupied"


def test_actions_that_do_not_fit_the_room_are_refused_with_a_clear_message(client):
    response = client.post("/api/rooms/103/check-out")  # 103 is dirty: nobody to check out
    assert response.status_code == 409
    assert "no guest to check out" in response.json()["detail"]

    assert client.post("/api/rooms/999/check-out").status_code == 404
    assert client.post("/api/rooms/103/check-in").status_code == 409


def test_only_listed_cleaners_can_be_assigned(client):
    task = cleaning_tasks(room(client, "103"))[0]

    response = client.patch(f"/api/tasks/{task['id']}", json={"assignee": "Nobody"})

    assert response.status_code == 422
    assert "not on the cleaner list" in response.json()["detail"]


def test_priority_rooms_come_first_then_guests_arriving_today(client):
    rooms = client.get("/api/rooms", params={"limit": 100}).json()["rooms"]
    order = [(r["priority"] == "normal", not r["arriving_today"]) for r in rooms]

    assert order == sorted(order)


def test_a_cleaner_can_take_free_work_but_not_someone_elses(client):
    free = cleaning_tasks(room(client, "103"))[0]          # nobody has 103
    taken = cleaning_tasks(room(client, "204"))[0]         # Asha has 204

    assert client.post(f"/api/tasks/{free['id']}/take", json={"cleaner": "Ravi"}).json()["open_tasks"][0]["assignee"] == "Ravi"
    response = client.post(f"/api/tasks/{taken['id']}/take", json={"cleaner": "Ravi"})
    assert response.status_code == 409
    assert "Asha already took this" in response.json()["detail"]
