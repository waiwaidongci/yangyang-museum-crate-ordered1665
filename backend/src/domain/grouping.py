"""Merge cross-depot re-test records into shared physical-crate identities.

A recognition record declares that two recorded crate numbers are the same
physical empty crate. The acceptance fit and holdout must stay on opposite
sides of these identities, so every split is computed over merged crates.
"""


def assignments(ids, pairs):
    """Map every observation id to its physical-crate group key.

    ``pairs`` holds ``(first_id, second_id)`` recognition records. Ids that
    never appear in a pair keep their own crate number as the group key.
    """
    parent = {}

    def find(item):
        root = parent.setdefault(item, item)
        while parent[root] != root:
            root = parent[root]
        while parent[item] != root:
            parent[item], item = root, parent[item]
        return root

    for first, second in pairs:
        parent[find(first)] = find(second)
    return {item: find(item) for item in ids}


def component_of(pairs, start):
    """Return every crate number connected to ``start`` by recognition records."""
    ids = {item for pair in pairs for item in pair} | {start}
    groups = assignments(ids, pairs)
    root = groups[start]
    return {item for item, key in groups.items() if key == root}


def cross_group(split, pairs):
    """True when a merged physical crate spans the fit and holdout sides."""
    ids = list(split["fit_ids"]) + list(split["holdout_ids"])
    groups = assignments(ids, pairs)
    fit_groups = {groups[item] for item in split["fit_ids"]}
    return any(groups[item] in fit_groups for item in split["holdout_ids"])
