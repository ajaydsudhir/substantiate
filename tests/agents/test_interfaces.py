from uuid import uuid4

import pytest

from substantiate.agents.interfaces import Bounds, WorkerTask


def test_bounds_refuse_non_positive_limits() -> None:
    with pytest.raises(ValueError, match="max_steps"):
        Bounds(max_steps=0, max_calls=1)
    with pytest.raises(ValueError, match="max_calls"):
        Bounds(max_steps=1, max_calls=0)


def test_no_allow_list_permits_any_public_host() -> None:
    bounds = Bounds(max_steps=5, max_calls=5)
    assert bounds.permits_url("https://arxiv.org/abs/2401.00001")


def test_allow_list_covers_subdomains_but_not_look_alikes() -> None:
    bounds = Bounds(
        max_steps=5, max_calls=5, allowed_domains=frozenset({"example.com"})
    )
    assert bounds.permits_url("https://example.com/a")
    assert bounds.permits_url("https://docs.example.com/a")
    assert not bounds.permits_url("https://evilexample.com/a")
    assert not bounds.permits_url("https://example.com.attacker.net/a")


def test_deny_list_wins_over_allow_list() -> None:
    bounds = Bounds(
        max_steps=5,
        max_calls=5,
        allowed_domains=frozenset({"example.com"}),
        denied_domains=frozenset({"private.example.com"}),
    )
    assert not bounds.permits_url("https://private.example.com/x")
    assert bounds.permits_url("https://public.example.com/x")


def test_host_is_compared_case_insensitively() -> None:
    bounds = Bounds(
        max_steps=5, max_calls=5, allowed_domains=frozenset({"Example.COM"})
    )
    assert bounds.permits_url("https://EXAMPLE.com/a")


def test_url_without_host_is_refused() -> None:
    bounds = Bounds(max_steps=5, max_calls=5)
    assert not bounds.permits_url("file:///etc/passwd")
    assert not bounds.permits_url("not a url")


def test_task_refuses_blank_query() -> None:
    with pytest.raises(ValueError, match="blank"):
        WorkerTask(investigation_id=uuid4(), claim_id=None, query="   ")
