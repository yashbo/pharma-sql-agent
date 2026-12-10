import json

import pytest
from fastapi.testclient import TestClient

from app import agent, ratelimit
from app.main import app

client = TestClient(app)


def events(response):
    return [json.loads(line) for line in response.text.splitlines() if line]


def fake_plans(*plans):
    queue = list(plans)

    async def _make_plan(question, previous=None, feedback=None):
        return queue.pop(0)

    return _make_plan


class FakeStream:
    def __init__(self, chunks):
        self.chunks = chunks

    async def __aenter__(self):
        async def gen():
            for c in self.chunks:
                yield c

        self.text_stream = gen()
        return self

    async def __aexit__(self, *exc):
        return False


class FakeClient:
    class beta:
        class messages:
            @staticmethod
            def stream(**kwargs):
                FakeClient.last_prompt = kwargs["messages"][0]["content"]
                return FakeStream(["Eliquis ", "led spend."])


def setup_function():
    ratelimit.reset()


@pytest.fixture(autouse=True)
def fake_key(monkeypatch, request):
    if request.node.name != "test_missing_key_message":
        monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")


def test_index_and_examples():
    assert client.get("/").status_code == 200
    assert len(client.get("/api/examples").json()) >= 3


def test_full_pipeline(monkeypatch):
    sql = "SELECT brand_name FROM partd_spend WHERE year = 2024 ORDER BY total_spend_usd DESC LIMIT 1"
    monkeypatch.setattr(agent, "make_plan", fake_plans(agent.Plan(intent="data_question", reasoning="r", sql=sql, reply="")))
    monkeypatch.setattr(agent, "get_client", lambda: FakeClient)
    ev = events(client.post("/api/ask", json={"question": "top drug 2024?"}))
    kinds = [e["type"] for e in ev]
    assert kinds == ["plan", "result", "answer", "answer", "done"]
    assert ev[1]["rows"] == [["ELIQUIS"]]
    assert "ELIQUIS" in FakeClient.last_prompt  # answer is grounded in the returned rows


def test_repairs_bad_sql_once(monkeypatch):
    bad = agent.Plan(intent="data_question", reasoning="", sql="SELECT nope FROM products", reply="")
    good = agent.Plan(intent="data_question", reasoning="", sql="SELECT COUNT(*) AS n FROM products", reply="")
    monkeypatch.setattr(agent, "make_plan", fake_plans(bad, good))
    monkeypatch.setattr(agent, "get_client", lambda: FakeClient)
    kinds = [e["type"] for e in events(client.post("/api/ask", json={"question": "how many products?"}))]
    assert kinds[:4] == ["plan", "repair", "plan", "result"]


def test_blocks_writes(monkeypatch):
    evil = agent.Plan(intent="data_question", reasoning="", sql="DROP TABLE products", reply="")
    monkeypatch.setattr(agent, "make_plan", fake_plans(evil, evil))
    ev = events(client.post("/api/ask", json={"question": "drop it"}))
    assert ev[-2]["type"] == "error" and ev[-1]["type"] == "done"


def test_out_of_scope(monkeypatch):
    plan = agent.Plan(intent="out_of_scope", reasoning="", sql="", reply="I only answer drug data questions.")
    monkeypatch.setattr(agent, "make_plan", fake_plans(plan))
    ev = events(client.post("/api/ask", json={"question": "write me a poem"}))
    assert ev[1] == {"type": "answer", "text": "I only answer drug data questions."}


def test_rate_limit(monkeypatch):
    monkeypatch.setattr(ratelimit, "PER_IP_PER_HOUR", 1)
    plan = agent.Plan(intent="out_of_scope", reasoning="", sql="", reply="x")
    monkeypatch.setattr(agent, "make_plan", fake_plans(plan, plan))
    assert client.post("/api/ask", json={"question": "hello there"}).status_code == 200
    assert client.post("/api/ask", json={"question": "hello there"}).status_code == 429


def test_missing_key_message(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    ev = events(client.post("/api/ask", json={"question": "anything"}))
    assert ev[0]["type"] == "error" and "API key" in ev[0]["message"]
