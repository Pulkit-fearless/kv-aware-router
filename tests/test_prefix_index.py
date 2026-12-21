from collections import OrderedDict

from kvrouter.prefix_index import BLOCK_CHARS, PrefixIndex, block_hashes


def test_shared_prefix_shares_hashes_and_divergence_breaks_chain():
    base = "s" * (3 * BLOCK_CHARS)
    a = block_hashes(base + "a" * BLOCK_CHARS)
    b = block_hashes(base + "b" * BLOCK_CHARS)
    assert a[:3] == b[:3] and a[3] != b[3]
    # Same block text at a different position must not collide: the hash covers the whole prefix.
    assert block_hashes("x" * BLOCK_CHARS + "y" * BLOCK_CHARS)[1] != block_hashes("y" * BLOCK_CHARS)[0]


def test_partial_tail_block_is_ignored():
    assert len(block_hashes("z" * (2 * BLOCK_CHARS + 10))) == 2


def test_match_counts_leading_cached_blocks_only():
    idx = PrefixIndex(capacity_blocks=100)
    conv = block_hashes("".join(chr(65 + i) * BLOCK_CHARS for i in range(5)))
    idx.insert(conv[:3])
    assert idx.match_blocks(conv) == 3
    assert idx.match_blocks(block_hashes("Q" * BLOCK_CHARS * 2)) == 0


def test_match_blocks_short_circuits_empty_and_cold_cache():
    class CountingOrderedDict(OrderedDict):
        def __init__(self):
            super().__init__()
            self.lookups = 0

        def __contains__(self, key):
            self.lookups += 1
            return super().__contains__(key)

    idx = PrefixIndex(capacity_blocks=100)
    idx._blocks = CountingOrderedDict()
    idx.insert(block_hashes("a" * BLOCK_CHARS * 16))
    idx._blocks.lookups = 0

    assert idx.match_blocks([]) == 0
    assert idx._blocks.lookups == 0

    cold_prompt = block_hashes("b" * BLOCK_CHARS * 16)
    assert idx.match_blocks(cold_prompt) == 0
    assert idx._blocks.lookups == 1


def test_lru_evicts_leaves_before_roots():
    idx = PrefixIndex(capacity_blocks=4)
    conv = block_hashes("".join(chr(65 + i) * BLOCK_CHARS for i in range(6)))
    idx.insert(conv)  # 6 blocks into capacity 4: the two deepest blocks go, the prefix survives
    assert len(idx) == 4
    assert idx.match_blocks(conv) == 4


def test_lru_evicts_least_recent_conversation():
    idx = PrefixIndex(capacity_blocks=4)
    old = block_hashes("o" * BLOCK_CHARS * 2)
    new = block_hashes("n" * BLOCK_CHARS * 2)
    newest = block_hashes("w" * BLOCK_CHARS * 2)
    idx.insert(old)
    idx.insert(new)
    idx.insert(newest)
    assert idx.match_blocks(old) == 0
    assert idx.match_blocks(new) == 2 and idx.match_blocks(newest) == 2


def test_binary_search_match_equals_linear_scan_under_eviction():
    import random

    rng = random.Random(0)
    idx = PrefixIndex(capacity_blocks=30)
    prompts = ["".join(rng.choice("ab") * BLOCK_CHARS for _ in range(rng.randint(1, 12))) for _ in range(300)]
    for p in prompts:
        idx.insert(block_hashes(p))
        for q in rng.sample(prompts, 5):
            hs = block_hashes(q)
            linear = next((i for i, h in enumerate(hs) if h not in idx._blocks), len(hs))
            assert idx.match_blocks(hs) == linear


def test_tenant_salt_prevents_any_shared_prefix():
    from kvrouter.workload import tenant_salt

    prompt = "shared system prompt " * 50
    a = block_hashes(tenant_salt("alice") + prompt)
    b = block_hashes(tenant_salt("bob") + prompt)
    assert not set(a) & set(b)
    assert block_hashes(tenant_salt("alice") + prompt) == a  # same tenant still shares its own cache
