from kvrouter.policies import CacheAwarePolicy, LeastLoadP2CPolicy, Replica
from kvrouter.prefix_index import BLOCK_CHARS, PrefixIndex, block_hashes

PROMPT = block_hashes("p" * BLOCK_CHARS * 8)


def _replicas(loads, warm=None):
    reps = [Replica(name=f"r{i}", index=PrefixIndex(1000), in_flight=l) for i, l in enumerate(loads)]
    if warm is not None:
        reps[warm].index.insert(PROMPT)
    return reps


def test_cache_aware_follows_the_cache_when_load_is_similar():
    reps = _replicas([2, 1, 1], warm=0)
    assert CacheAwarePolicy(overload_threshold=4).choose(reps, PROMPT).name == "r0"


def test_cache_aware_spills_when_warm_replica_is_saturated():
    reps = _replicas([6, 1, 2], warm=0)
    policy = CacheAwarePolicy(overload_threshold=4)
    assert policy.choose(reps, PROMPT).name == "r1"
    assert policy.spills == 1


def test_sticky_never_spills():
    reps = _replicas([50, 0, 0], warm=0)
    assert CacheAwarePolicy(overload_threshold=None).choose(reps, PROMPT).name == "r0"


def test_cold_prompt_goes_to_least_loaded():
    reps = _replicas([3, 0, 2])
    assert CacheAwarePolicy().choose(reps, PROMPT).name == "r1"


def test_p2c_picks_less_loaded_of_two():
    reps = _replicas([5, 0])
    assert all(LeastLoadP2CPolicy(seed=s).choose(reps, PROMPT).name == "r1" for s in range(10))


def test_migrate_names_the_warm_replica_only_when_spilling():
    policy = CacheAwarePolicy(overload_threshold=4, migrate=True)
    reps = _replicas([6, 1, 2], warm=0)
    assert policy.choose(reps, PROMPT).name == "r1" and policy.migrate_from.name == "r0"
    assert policy.choose(_replicas([1, 1, 1], warm=0), PROMPT).name == "r0" and policy.migrate_from is None


def test_cold_prompts_on_an_idle_fleet_spread_instead_of_piling_onto_r0():
    policy = CacheAwarePolicy(overload_threshold=None, seed=1)
    reps = _replicas([0] * 8)
    for i in range(8):  # 8 distinct cold prompts, routed and then finished (load back to 0)
        prompt = block_hashes(chr(65 + i) * BLOCK_CHARS * 4)
        r = policy.choose(reps, prompt)
        r.index.insert(prompt)
    assert sum(len(r.index) > 0 for r in reps) >= 4
