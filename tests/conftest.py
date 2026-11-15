"""Clean up local workers and connection pools even in tests without a lifespan context."""
import pytest

from aaby.runtime import AgentRuntime
from aaby.store import Store


@pytest.fixture(autouse=True)
def cleanup_resources(monkeypatch):
    runtimes, stores = [], []
    original_runtime, original_store = AgentRuntime.__init__, Store.__init__
    def runtime_init(self, *args, **kwargs):
        original_runtime(self, *args, **kwargs)
        runtimes.append(self)
    def store_init(self, *args, **kwargs):
        original_store(self, *args, **kwargs)
        stores.append(self)
    monkeypatch.setattr(AgentRuntime, '__init__', runtime_init)
    monkeypatch.setattr(Store, '__init__', store_init)
    yield
    for runtime in runtimes:
        runtime.close()
    for store in stores:
        store.close()
