"""Authenticated client for Alice scenarios; security tests use the original client."""
from fastapi.testclient import TestClient as FastAPITestClient


class TestClient(FastAPITestClient):
    __test__ = False

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("headers", {"Authorization": "Bearer demo-alice-token"})
        super().__init__(*args, **kwargs)
