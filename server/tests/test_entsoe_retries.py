"""What the ENTSO-E fetch.py do when the platform refuses for a moment: HTTP 599 ("Unable to access
service within time limit"), another 5xx, 429, a timeout. On 2026-12-27, 57 of 70 fetches of these six
datasets failed on the first 599. No network: entsoe-py is replaced by a stub."""
from __future__ import annotations

import datetime as dt
import importlib.util
import sys
import types
from pathlib import Path

import pytest
import requests

DATASETS = Path(__file__).resolve().parents[2] / "datasets"
S, E = dt.datetime(2026, 3, 1, tzinfo=dt.timezone.utc), dt.datetime(2026, 3, 2, tzinfo=dt.timezone.utc)
# dataset --> the arguments of _request between the client and the window
CASES = {
    "entsoe_day_ahead_prices": ("CH", None),
    "entsoe_load": ("CH", "A16"),
    "entsoe_generation": ("CH",),
    "entsoe_imbalance_volume": ("CH",),
    "entsoe_physical_flows": ("CH", "IT"),
    "entsoe_scheduled_exchanges": ("A01", "CH", "FR"),
}


class NoMatchingDataError(Exception):
    pass


class Client:
    """Raises the errors in turn, then says that there is no data (the end of a request that went through)."""

    def __init__(self, errors):
        self.errors, self.calls = list(errors), 0

    def __getattr__(self, name):
        if not name.startswith("query_"):
            raise AttributeError(name)

        def query(*a, **kw):
            self.calls += 1
            raise self.errors.pop(0) if self.errors else NoMatchingDataError()
        return query


def http_error(status: int) -> requests.HTTPError:
    r = requests.Response()
    r.status_code = status
    return requests.HTTPError(f"{status} Server Error for url: https://web-api.tp.entsoe.eu/api?"
                              "securityToken=SECRET-TOKEN&documentType=A00", response=r)


@pytest.fixture(params=CASES)
def case(request, monkeypatch):
    entsoe, exceptions, parsers = (types.ModuleType(n) for n in ("entsoe", "entsoe.exceptions", "entsoe.parsers"))
    exceptions.NoMatchingDataError = NoMatchingDataError
    exceptions.PaginationError = type("PaginationError", (Exception,), {})
    parsers._extract_timeseries = parsers.parse_prices = None
    entsoe.EntsoeRawClient, entsoe.exceptions, entsoe.parsers = object, exceptions, parsers
    for m in (entsoe, exceptions, parsers):
        monkeypatch.setitem(sys.modules, m.__name__, m)
    spec = importlib.util.spec_from_file_location(f"{request.param}_retries", DATASETS / request.param / "fetch.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    waits = []
    monkeypatch.setattr(mod.time, "sleep", waits.append)
    monkeypatch.setenv("ENTSO_TOKEN", "SECRET-TOKEN")
    return mod, CASES[request.param], waits


def test_a_599_is_asked_again(case):
    mod, args, waits = case
    client = Client([http_error(599), http_error(503), http_error(429)])
    assert mod._request(client, *args, S, E) is None
    assert client.calls == 4 and waits == [20, 40, 60]


def test_a_timeout_or_a_lost_connection_is_asked_again(case):
    mod, args, _ = case
    client = Client([requests.Timeout("slow"), requests.ConnectionError("reset")])
    assert mod._request(client, *args, S, E) is None
    assert client.calls == 3


@pytest.mark.parametrize("status, calls", [(599, 4), (400, 1)])
def test_the_error_that_stays_has_no_token(case, status, calls):
    mod, args, _ = case
    client = Client([http_error(status)] * 4)
    with pytest.raises(RuntimeError, match=str(status)) as err:
        mod._request(client, *args, S, E)
    assert client.calls == calls
    assert "SECRET-TOKEN" not in str(err.value) and "***" in str(err.value)
    assert err.value.__cause__ is None and err.value.__suppress_context__  # no chained traceback with the URL
