from fastapi.testclient import TestClient
from server.main import app

client = TestClient(app)

def check(**data):
    return client.post('/api/diagnose', json=data)

def test_video():
    data = check(problem="my video generator is slow", times="queue=2\ngeneration=6").json()
    assert data["kind"] == "video" and data["total"] == 8
    assert data["ranking"][0] == {"name":"generation","seconds":6,"share":75}

def test_pages():
    data = check(problem="my PDF misses pages", pages="1,3-4,4", total_pages=5).json()
    assert data["missing"] == [2,5] and data["covered"] == 3

def test_partial_and_invalid():
    assert not check(problem="PDF incomplete").json()["ranking"]
    for arg in [dict(times="x=nan"),dict(times="x=-1"),dict(times="x=1\nx=1"),
                dict(pages="1-10000",total_pages=2),dict(pages="2")]:
        assert check(problem="pdf",**arg).status_code == 400
    assert check(problem="   ").status_code == 400

