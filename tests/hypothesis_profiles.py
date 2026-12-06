"""The hypothesis profiles shared by tests/test_hypothesis.py and
tests/test_lookup_hypothesis.py (TK-146), so the two modules cannot drift.

``sabotage`` is for running a property test UNDER A MUTANT (docs/sabotage-procedure.md):
``database=None`` and no ``Phase.reuse``, because the example database under
``.hypothesis/`` replays stored failures and fakes a catch.  ``HYPOTHESIS_SEED`` is not read
by hypothesis (tests/conftest.py refuses it).
"""
import os

from hypothesis import HealthCheck, Phase, settings

CI_PHASES = (Phase.explicit, Phase.reuse, Phase.generate, Phase.shrink)


def register_profiles() -> None:
    settings.register_profile('ci', max_examples=12, stateful_step_count=8,
                              deadline=None, suppress_health_check=[HealthCheck.too_slow],
                              phases=CI_PHASES)
    settings.register_profile('deep', max_examples=120, stateful_step_count=25,
                              deadline=None, suppress_health_check=[HealthCheck.too_slow])
    settings.register_profile('sabotage', max_examples=12, stateful_step_count=8,
                              deadline=None, suppress_health_check=[HealthCheck.too_slow],
                              database=None,
                              phases=(Phase.explicit, Phase.generate, Phase.shrink))


def load_env_profile() -> None:
    register_profiles()
    settings.load_profile(os.environ.get('HYPOTHESIS_PROFILE', 'ci'))
