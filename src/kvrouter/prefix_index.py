"""Router-side approximation of each replica's KV cache, using vLLM-style hash chains.

The router never sees a replica's real KV cache. It keeps a guess: every prompt it sends
to a replica is chopped into fixed-size blocks, and each block is identified by a hash
of (previous block's hash, block text). Because the hash is chained, block k's hash
identifies the *entire* prefix up to block k -- so "replica has hash k" means "replica
has (probably) cached this whole prefix", without storing any prompt text (ZDR-friendly).
"""

from __future__ import annotations

import hashlib
from collections import OrderedDict

# ~11 tokens at this workload's 5.6 chars/token: close to a vLLM / PagedAttention KV block (16 tokens).
BLOCK_CHARS = 64


def block_hashes(text: str, block_chars: int = BLOCK_CHARS) -> list[bytes]:
    """Chained hashes of every *full* block of `text` (a partial tail block is never cached)."""
    hashes: list[bytes] = []
    prev = b""
    for start in range(0, len(text) - block_chars + 1, block_chars):
        prev = hashlib.blake2b(prev + text[start : start + block_chars].encode(), digest_size=8).digest()
        hashes.append(prev)
    return hashes


class PrefixIndex:
    """LRU set of block hashes believed to be cached on one replica."""

    def __init__(self, capacity_blocks: int):
        self.capacity_blocks = capacity_blocks
        self._blocks: OrderedDict[bytes, None] = OrderedDict()

    def __len__(self) -> int:
        return len(self._blocks)

    def match_blocks(self, hashes: list[bytes]) -> int:
        """Number of leading blocks of the prompt that are cached (the reusable prefix).

        Binary search is exact because the cached set is prefix-closed: `insert` always touches a
        parent after its child, so a parent is never less recent than its child and LRU can never
        evict a parent while the child stays. Hence "block k cached" is monotone in k.
        """
        if not hashes or hashes[0] not in self._blocks:
            return 0
        lo, hi = 1, len(hashes)
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if hashes[mid - 1] in self._blocks:
                lo = mid
            else:
                hi = mid - 1
        return lo

    def insert(self, hashes: list[bytes]) -> None:
        # Touch blocks tail-first so the *root* of the chain ends up most-recently-used.
        # LRU then evicts leaves before their parents; evicting a parent first would make
        # every descendant unreachable (a prefix match stops at the first missing block).
        for h in reversed(hashes):
            self._blocks[h] = None
            self._blocks.move_to_end(h)
        while len(self._blocks) > self.capacity_blocks:
            self._blocks.popitem(last=False)
