"""LRU-bounded cache for embedding vectors — prevents unbounded memory growth."""

from collections import OrderedDict

from src.constants import MAX_EMBEDDING_CACHE_SIZE


class BoundedEmbeddingCache(OrderedDict):
    """OrderedDict subclass that evicts oldest entries when max size is reached.

    Used in place of a plain dict for st.session_state["embedding_cache"].
    Drop-in replacement — supports the same dict interface.
    """

    def __init__(self, max_size: int = MAX_EMBEDDING_CACHE_SIZE) -> None:
        super().__init__()
        self._max_size = max_size

    def __setitem__(self, key: str, value: list[float]) -> None:
        if key in self:
            self.move_to_end(key)
        super().__setitem__(key, value)
        if len(self) > self._max_size:
            self.popitem(last=False)  # evict oldest
