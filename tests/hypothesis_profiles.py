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
    # parent= is explicit: with no parent a profile inherits the CURRENTLY LOADED one, and
    # hypothesis auto-loads a built-in 'ci' profile (database=None, derandomize=True) when CI /
    # GITHUB_ACTIONS is set, which silently stripped the example database from our 'ci' profile.
    base = settings.get_profile('default')
    # print_blob=True: the built-in CI profile had it, and parenting on 'default' dropped it, so a
    # randomized CI red would no longer print a @reproduce_failure blob.  Keep it on.
    settings.register_profile('ci', parent=base, max_examples=12, stateful_step_count=8,
                              deadline=None, suppress_health_check=[HealthCheck.too_slow],
                              phases=CI_PHASES, print_blob=True)
    settings.register_profile('deep', parent=base, max_examples=120, stateful_step_count=25,
                              deadline=None, suppress_health_check=[HealthCheck.too_slow])
    settings.register_profile('sabotage', parent=base, max_examples=12, stateful_step_count=8,
                              deadline=None, suppress_health_check=[HealthCheck.too_slow],
                              database=None,
                              phases=(Phase.explicit, Phase.generate, Phase.shrink))


def load_env_profile() -> None:
    register_profiles()
    settings.load_profile(os.environ.get('HYPOTHESIS_PROFILE', 'ci'))
