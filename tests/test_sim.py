from kvrouter.sim import FleetModel, SessionSim, simulate
from kvrouter.workload import Workload

SMALL = dict(rate=3.0, n_agents=4, duration_s=30, fleet=FleetModel(n_replicas=4))


def test_simulation_is_deterministic_per_seed():
    assert simulate(SessionSim(policy="cache_aware", **SMALL)) == simulate(SessionSim(policy="cache_aware", **SMALL))


def test_policies_see_the_same_requests_and_cache_aware_reuses_more():
    rr = simulate(SessionSim(policy="round_robin", **SMALL))
    ca = simulate(SessionSim(policy="cache_aware", **SMALL))
    assert rr["requests"] == ca["requests"] > 0
    assert ca["hit_rate"] > rr["hit_rate"]


def test_each_turn_extends_the_previous_prompt():
    s = Workload(seed=0).session(3)
    first = s.prompt()
    s.add_response("calling a tool")
    assert s.prompt().startswith(first + "calling a tool")
