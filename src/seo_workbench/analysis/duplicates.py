"""Near-duplicate body text, estimated from small hash signatures.

The crawler keeps, per page, the 128 smallest CRC32 hashes of all 4-word runs ("shingles") of
the body text, not the text itself. Two pages' signatures are enough for a bottom-k estimate
of how much of their text they share: take the k smallest hashes of the union and count how
many of them occur in both.
"""

from __future__ import annotations

import zlib
from collections import defaultdict
from collections.abc import Sequence
from statistics import median

SHINGLE_WORDS = 4
SIGNATURE_SIZE = 128


def shingle_signature(
    words: Sequence[str], n: int = SHINGLE_WORDS, k: int = SIGNATURE_SIZE
) -> list[int]:
    """The k smallest hashes of all n-word runs, ascending."""
    shingles = {zlib.crc32(" ".join(words[i : i + n]).encode()) for i in range(len(words) - n + 1)}
    return sorted(shingles)[:k]


def signature_similarity(sig_a: Sequence[int], sig_b: Sequence[int]) -> float:
    """Bottom-k estimate of the share of shingles two pages have in common."""
    set_a, set_b = set(sig_a), set(sig_b)
    common = set_a & set_b
    k = max(len(sig_a), len(sig_b))
    lowest = sorted(set_a | set_b)[:k]
    return sum(h in common for h in lowest) / len(lowest)


class _DisjointSet:
    def __init__(self, size: int):
        self.parent = list(range(size))

    def find(self, i: int) -> int:
        while self.parent[i] != i:
            self.parent[i] = self.parent[self.parent[i]]
            i = self.parent[i]
        return i

    def union(self, i: int, j: int) -> None:
        self.parent[self.find(i)] = self.find(j)


def near_duplicate_groups(
    pages: Sequence[dict], threshold: float, min_signature: int
) -> list[dict]:
    """Groups of pages whose body text is mostly the same, biggest group first.

    A page joins a group if it shares at least ``threshold`` of its shingles with another
    member, so a group is connected by pairs, not similar all-to-all. Pages with fewer than
    ``min_signature`` hashes are too short to judge and are skipped. This is the measurable
    half of the swap test: would a reader notice if the two pages traded places?

    Returns ``[{"n", "similarity" (median of the linking pairs), "urls"}]``.
    """
    candidates = [
        (page["url"], page["sig"], set(page["sig"]))
        for page in pages
        if len(page.get("sig", [])) >= min_signature
    ]
    groups_of = _DisjointSet(len(candidates))
    pairs: list[tuple[int, float]] = []
    for i, (_, sig_a, set_a) in enumerate(candidates):
        for j in range(i + 1, len(candidates)):
            _, sig_b, set_b = candidates[j]
            # The estimate can never exceed |common| / k, so skip pairs that cannot reach it.
            if len(set_a & set_b) < threshold * max(len(sig_a), len(sig_b)):
                continue
            similarity = signature_similarity(sig_a, sig_b)
            if similarity >= threshold:
                pairs.append((i, similarity))
                groups_of.union(i, j)
    members: dict[int, list[str]] = defaultdict(list)
    for index, (url, _, _) in enumerate(candidates):
        members[groups_of.find(index)].append(url)
    similarities: dict[int, list[float]] = defaultdict(list)
    for index, similarity in pairs:
        similarities[groups_of.find(index)].append(similarity)
    groups = [
        {"n": len(urls), "similarity": round(median(similarities[root]), 2), "urls": sorted(urls)}
        for root, urls in members.items()
        if len(urls) > 1
    ]
    return sorted(groups, key=lambda group: -group["n"])
