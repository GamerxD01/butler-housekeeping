import pytest

from app import ai
from app.ai import Interpretation, Item


@pytest.fixture
def fake_ai(monkeypatch):
    """Replace the LLM call with a canned answer (or an error) for one test."""
    def use(answer):
        def fake(text):
            if isinstance(answer, Exception):
                raise answer
            return answer
        monkeypatch.setattr(ai, "interpret_request", fake)
    return use


def send(client, text, room="101"):
    return client.post(f"/api/rooms/{room}/requests", json={"text": text})


def test_clear_request_becomes_a_task_and_a_note_on_the_room(client, fake_ai):
    fake_ai(Interpretation(items=[Item(kind="task", title="Bring extra towels"),
                                  Item(kind="note", title="Skip cleaning today")], needs_review=False))

    response = send(client, "Can I have extra towels, and please skip cleaning today.")

    assert response.status_code == 201
    assert response.json()["status"] == "processed"
    tasks = client.get("/api/rooms/101").json()["open_tasks"]
    assert {(t["kind"], t["title"]) for t in tasks} == {("request", "Bring extra towels"), ("note", "Skip cleaning today")}
    assert tasks[0]["guest_text"] == "Can I have extra towels, and please skip cleaning today."


def test_partly_unclear_request_keeps_the_clear_part_and_asks_staff_about_the_rest(client, fake_ai):
    fake_ai(Interpretation(items=[Item(kind="task", title="Bring more pillows")], needs_review=True,
                           reason="Late check-out is for the front desk."))

    body = send(client, "More pillows please, and can I check out at 2?").json()

    assert body["status"] == "needs_review"
    assert [t["title"] for t in body["tasks"]] == ["Bring more pillows"]
    review = client.get("/api/requests?status=needs_review").json()
    assert [r["id"] for r in review] == [body["id"]]


def test_when_the_ai_fails_the_request_is_kept_for_staff_and_can_be_retried(client, fake_ai):
    fake_ai(ai.AIUnavailable("The assistant didn't answer. Nothing was added yet."))
    body = send(client, "Need a hair dryer").json()

    assert body["status"] == "needs_review"
    assert body["text"] == "Need a hair dryer"
    assert body["tasks"] == []

    fake_ai(Interpretation(items=[Item(kind="task", title="Bring a hair dryer")], needs_review=False))
    retried = client.post(f"/api/requests/{body['id']}/retry").json()
    assert retried["status"] == "processed"
    assert [t["title"] for t in retried["tasks"]] == ["Bring a hair dryer"]


def test_staff_can_turn_a_reviewed_request_into_a_task(client):
    body = send(client, "the thing in the bathroom is doing it again").json()  # AI is off in tests

    resolved = client.post(f"/api/requests/{body['id']}/add-task", json={"title": "Check the bathroom fan"}).json()

    assert resolved["status"] == "resolved"
    assert resolved["tasks"][0]["source"] == "staff"
    assert client.post(f"/api/requests/{body['id']}/dismiss").status_code == 409  # already handled


def test_empty_messages_and_rooms_without_guests_are_refused(client):
    assert send(client, "   ").status_code == 422
    assert send(client, "towels please", room="103").status_code == 409


def test_an_ai_answer_with_no_items_is_never_silently_accepted():
    checked = ai.check(Interpretation(items=[], needs_review=False))

    assert checked.needs_review is True
    assert checked.reason


class FakeNvidia:
    """Stands in for the OpenAI client pointed at NVIDIA, returning a fixed reply (or raising)."""
    reply: object = ""

    def __init__(self, **_):
        self.chat = self
        self.completions = self

    def create(self, **_):
        if isinstance(FakeNvidia.reply, Exception):
            raise FakeNvidia.reply
        message = type("M", (), {"content": FakeNvidia.reply})
        return type("R", (), {"choices": [type("C", (), {"message": message})]})


@pytest.mark.parametrize("reply, expected", [
    ('{"items":[{"kind":"task","title":"Bring extra towels"}],"needs_review":false}', ["Bring extra towels"]),
    ('```json\n{"items":[{"kind":"note","title":"Skip cleaning today"}],"needs_review":false}\n```', ["Skip cleaning today"]),
])
def test_nvidia_answers_are_parsed(monkeypatch, reply, expected):
    monkeypatch.setenv("NVIDIA_API_KEY", "test")
    monkeypatch.setattr("openai.OpenAI", FakeNvidia)
    FakeNvidia.reply = reply

    assert [i.title for i in ai.interpret_request("towels please").items] == expected


@pytest.mark.parametrize("reply", ["not json at all", ConnectionError("down")])
def test_a_bad_or_missing_nvidia_answer_becomes_a_readable_reason(monkeypatch, reply):
    monkeypatch.setenv("NVIDIA_API_KEY", "test")
    monkeypatch.setattr("openai.OpenAI", FakeNvidia)
    FakeNvidia.reply = reply

    with pytest.raises(ai.AIUnavailable, match="Nothing was added"):
        ai.interpret_request("towels please")


def test_if_nvidia_refuses_guided_json_it_asks_again_without_it(monkeypatch):
    import httpx
    from openai import BadRequestError

    calls = []

    class Picky(FakeNvidia):
        def create(self, **kwargs):
            calls.append("extra_body" in kwargs)
            if "extra_body" in kwargs:
                request = httpx.Request("POST", "https://integrate.api.nvidia.com/v1/chat/completions")
                raise BadRequestError("guided_json not supported", response=httpx.Response(400, request=request), body=None)
            return super().create(**kwargs)

    monkeypatch.setenv("NVIDIA_API_KEY", "test")
    monkeypatch.setattr("openai.OpenAI", Picky)
    FakeNvidia.reply = '{"items":[{"kind":"task","title":"Bring soap"}],"needs_review":false}'

    assert [i.title for i in ai.interpret_request("soap please").items] == ["Bring soap"]
    assert calls == [True, False]
