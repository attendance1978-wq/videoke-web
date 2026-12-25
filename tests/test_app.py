import json

import httpx
import pytest

from app import create_app
from videoke.backend import Backend

ENV = {
    "SUPABASE_URL": "https://x.supabase.co",
    "SUPABASE_SECRET_KEY": "sb_secret_x",
    "RESEND_API_KEY": "re_x",
    "EMAIL_FROM": "a@b.co",
}


class Fake:
    def __init__(self):
        self.allowed, self.active, self.email_ok, self.calls = True, True, True, []

    def __call__(self, request):
        path = request.url.path
        self.calls.append((request.method, path))
        if path.endswith("check_rate_limit"):
            return httpx.Response(200, json=self.allowed)
        if path.endswith("access_codes"):
            query = dict(request.url.params)
            row = {"id": "c1", "label": "Family room", "expires_at": None}
            known = "id" in query or query["code_hash"].endswith(
                "8f2bf1ad9bbdb42a35379dc563eda8b7531518a79e53f75ae5d13b6bb8de287b")
            return httpx.Response(200, json=[row] if self.active and known else [])
        if path.endswith("developer_settings"):
            return httpx.Response(200, json=[{"developer_email": "d@e.co"}])
        if path.endswith("feedback"):
            return httpx.Response(201, json=[{"id": "r1", "created_at": "now"}])
        return httpx.Response(200 if self.email_ok else 500, json={})


@pytest.fixture
def fake():
    return Fake()


@pytest.fixture
def client(fake):
    app = create_app(Backend(ENV, httpx.MockTransport(fake)), "test-secret-key-123456")
    return app.test_client()


def post(client, url, **data):
    client.get("/")
    with client.session_transaction() as s:
        token = s.get("csrf")
        if not token:
            token = s["csrf"] = "t" * 32
    return client.post(url, data={"csrf": token, **data})


def login(client):
    return post(client, "/", code="48291734")


def test_login_and_home(client):
    assert login(client).status_code == 302
    assert b"Welcome, Family room" in client.get("/home").data


def test_wrong_bad_and_limited(client, fake):
    assert post(client, "/", code="11111111").status_code == 401
    assert post(client, "/", code="abc").status_code == 400
    fake.allowed = False
    assert login(client).status_code == 429


def test_pages_need_login(client):
    for url in ("/home", "/report", "/settings"):
        assert client.get(url).headers["Location"] == "/"


def test_disabled_code_signs_out(client, fake):
    login(client)
    fake.active = False
    assert client.get("/home").status_code == 302


def test_csrf_required(client):
    assert client.post("/", data={"code": "48291734"}).status_code == 400


@pytest.mark.parametrize("ok, text", [(True, b"sent to the developer"), (False, b"notification failed")])
def test_report(client, fake, ok, text):
    fake.email_ok = ok
    login(client)
    response = post(client, "/report", type="bug", title="No sound", description="Silent")
    assert text in client.get(response.headers["Location"]).data
    assert (("PATCH", "/rest/v1/feedback") in fake.calls) is ok


def test_report_validation_keeps_text(client):
    login(client)
    response = post(client, "/report", type="bug", title="", description="keep me")
    assert response.status_code == 400 and b"keep me" in response.data


def test_settings(client):
    login(client)
    post(client, "/settings", accent="2", video_fit="nonsense")
    saved = json.loads(client.get_cookie("videoke_settings").value.strip('"').replace('\\054', ',').replace('\\"', '"'))
    assert saved["accent"] == "2" and saved["video_fit"] == "Contain" and saved["keep_awake"] == "off"
    assert b'class="accent-2"' in client.get("/home").data


def test_database_down(fake):
    def down(request):
        raise httpx.ConnectError("x")

    app = create_app(Backend(ENV, httpx.MockTransport(down)), "test-secret-key-123456")
    assert post(app.test_client(), "/", code="48291734").status_code == 503


def test_unconfigured():
    assert create_app(Backend({}), "").test_client().get("/").status_code == 503
