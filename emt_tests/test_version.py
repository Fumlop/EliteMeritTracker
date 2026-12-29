"""The update check's version order: what must count as newer, older or the same.

Ways it can go wrong, written before the parser (user, 2026-12-28: fix it with 5.0.0):
1. Installs on the old five-part scheme are not offered 5.0.0.
2. A beta of a number counts as newer than that number's release, so beta testers
   are never offered the release (the old parser read v5.0.1-beta1 as 5.0.1.1).
3. Two betas of one number come out in the wrong order.
4. A beta of the next number does not count as newer than this release.
5. The leading v, or its absence, changes the order.
6. A missing trailing zero changes the order (v5.0 against v5.0.0).
7. A tag with no number in it raises somewhere the caller does not expect.
"""
import pytest

import emt_tests.mocks  # noqa: F401  installs the EDMC/tkinter mocks
from emt_core import updater  # noqa: E402

newer = updater.version_newer


@pytest.mark.parametrize("latest, current", [
    ("v5.0.0", "v0.4.400.4.000"),               # 1
    ("v5.0.0-beta1", "v0.4.400.4.000"),         # 1, beta channel
    ("v5.0.0", "v5.0.0-beta1"),                 # 2
    ("v5.0.0", "v5.0.0-rc2"),                   # 2, any suffix is a pre-release
    ("v5.0.0-beta2", "v5.0.0-beta1"),           # 3
    ("v5.0.0-beta10", "v5.0.0-beta9"),          # 3, numbers, not text
    ("v5.0.1-beta1", "v5.0.0"),                 # 4
    ("v5.1.0", "v5.0.9"),
    ("v6.0.0", "v5.12.3"),
])
def test_newer(latest, current):
    assert newer(latest, current)
    assert not newer(current, latest)


@pytest.mark.parametrize("one, other", [
    ("v5.0.0", "5.0.0"),                        # 5
    ("v5.0", "v5.0.0"),                         # 6
    ("v0.4.400.4.000", "v0.4.400.4.000"),
    ("v5.0.0-beta1", "v5.0.0-beta1"),
])
def test_the_same_is_not_newer(one, other):
    assert not newer(one, other)
    assert not newer(other, one)


@pytest.mark.parametrize("tag", ["", "latest", "v", None])
def test_a_tag_without_a_number_raises_value_error(tag):     # 7
    with pytest.raises(ValueError):
        updater.parse_version(tag)
