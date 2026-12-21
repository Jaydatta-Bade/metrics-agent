from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from app import main

client = TestClient(main.app)


def test_healthz():
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_ask_returns_answer_and_trace():
    fake = main.AgentResult(answer="Revenue was 100 USD.",
                            agents=["coordinator", "analyst_agent"],
                            tools=["transfer_to_agent", "query_metric"])
    with patch.object(main, "run_agent", AsyncMock(return_value=fake)):
        response = client.post("/ask", json={"question": "Revenue in Jan 2025?"})

    body = response.json()
    assert response.status_code == 200
    assert body["answer"] == "Revenue was 100 USD."
    assert body["tools"] == ["transfer_to_agent", "query_metric"]
    assert body["session_id"]


def test_ask_maps_agent_failure_to_502():
    with patch.object(main, "run_agent", AsyncMock(side_effect=RuntimeError("model down"))):
        response = client.post("/ask", json={"question": "Revenue?"})
    assert response.status_code == 502


def test_ask_validates_input():
    assert client.post("/ask", json={"question": ""}).status_code == 422
