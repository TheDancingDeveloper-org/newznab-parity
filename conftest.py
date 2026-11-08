import pytest

from newznab_parity.client import set_request_delay
from newznab_parity.config import load_config


def pytest_addoption(parser):
    group = parser.getgroup("newznab-parity")
    group.addoption(
        "--parity-config",
        dest="parity_config",
        default=None,
        help="YAML config file (default: $NEWZNAB_PARITY_CONFIG, else NEWZNAB_* env vars)",
    )
    group.addoption(
        "--run-auth-tests",
        action="store_true",
        default=False,
        help="run the missing/invalid API key tests. These send bad keys and can "
        "get your key or IP locked out; they always run last.",
    )
    group.addoption(
        "--strict-attrs",
        action="store_true",
        default=False,
        help="fail (instead of warn) when the target lacks optional attributes "
        "(password, group, quality attrs, dual category)",
    )
    group.addoption(
        "--request-delay",
        type=float,
        default=1.0,
        help="minimum seconds between requests (default 1.0)",
    )


def pytest_configure(config):
    config.addinivalue_line(
        "markers", "auth: sends missing/invalid API keys (opt in with --run-auth-tests)"
    )
    set_request_delay(config.getoption("request_delay"))


def pytest_collection_modifyitems(config, items):
    auth = [i for i in items if i.get_closest_marker("auth")]
    if not config.getoption("run_auth_tests"):
        skip = pytest.mark.skip(reason="bad-key test: opt in with --run-auth-tests")
        for item in auth:
            item.add_marker(skip)
    # Bad-key requests can trigger a lockout, so they always go last.
    items[:] = [i for i in items if not i.get_closest_marker("auth")] + auth


@pytest.fixture(scope="session")
def cfg(pytestconfig):
    c = load_config(pytestconfig.getoption("parity_config"))
    if c is None:
        pytest.skip(
            "no indexers configured: set NEWZNAB_TARGET_URL/NEWZNAB_TARGET_KEY "
            "or pass --parity-config"
        )
    return c


@pytest.fixture(scope="session")
def strict_attrs(pytestconfig):
    return pytestconfig.getoption("strict_attrs")
