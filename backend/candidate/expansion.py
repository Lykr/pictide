"""Batch-local immutable base data and independent incremental intersections."""
from collections import Counter
import threading

RELAX_MIN_ANCHORS = 4
RELAX_POOL_TARGET = 60
RELAX_CONFLICT_PMI = -1.0


def implicit_conflict_limit(dataset_post_count, dataset_min_cooccurrence, conflict_pmi=RELAX_CONFLICT_PMI):
    """Minimum post-count product for a missing correlation to imply PMI <= conflict_pmi."""
    if not dataset_post_count or dataset_post_count <= 0 or not dataset_min_cooccurrence or dataset_min_cooccurrence <= 0:
        return None
    return dataset_min_cooccurrence * dataset_post_count * (2.0 ** (-conflict_pmi))


def is_pair_conflict(pmi, anchor_post_count, candidate_post_count, product_limit, conflict_pmi=RELAX_CONFLICT_PMI):
    """Return True if stored PMI is strongly negative or a missing edge implies statistical exclusion."""
    if pmi is not None:
        return pmi <= conflict_pmi
    return product_limit is not None and anchor_post_count * candidate_post_count >= product_limit


class PreparedGeneration:
    def __init__(self, store, document, source_id, fixed, anchors, negative, allowed_ids, previous, pinned_types=(),
                 *, relax_enabled=True, relax_min_anchors=RELAX_MIN_ANCHORS, relax_pool_target=RELAX_POOL_TARGET):
        self.store, self.document, self.source_id = store, document, source_id
        self.fixed, self.anchors, self.negative = fixed, anchors, negative
        self.allowed_ids, self.previous = allowed_ids, previous
        self.pinned_types = tuple(pinned_types)
        self.relax_enabled = bool(relax_enabled)
        self.relax_min_anchors = int(relax_min_anchors)
        self.relax_pool_target = int(relax_pool_target)
        self._tags = None
        self._tag_types = None
        self._base = None
        self._conflict_limit = None
        self._conflict_limit_loaded = False
        self._relations = {}
        self._tags_lock = threading.Lock()
        self._tag_types_lock = threading.Lock()
        self._base_lock = threading.Lock()
        self._dataset_lock = threading.Lock()
        self._relations_lock = threading.Lock()

    def tags(self):
        with self._tags_lock:
            if self._tags is None:
                self._tags = {ident: dict(id=ident, name=name, post_count=count)
                              for ident, name, count in self.store.generation_tags()}
            return self._tags

    def tag_types(self):
        with self._tag_types_lock:
            if self._tag_types is None:
                self._tag_types = self.store.tag_type_map()
            return self._tag_types

    def conflict_limit(self):
        with self._dataset_lock:
            if not self._conflict_limit_loaded:
                status = self.store.dataset_status()
                self._conflict_limit = implicit_conflict_limit(
                    status.get("post_count", 0), status.get("min_cooccurrence", 0))
                self._conflict_limit_loaded = True
            return self._conflict_limit

    def anchor_relations(self, anchor_id):
        with self._relations_lock:
            rows = self._relations.get(anchor_id)
        if rows is None:
            rows = self.store.anchor_relations(anchor_id)
            with self._relations_lock:
                self._relations.setdefault(anchor_id, rows)
                rows = self._relations[anchor_id]
        return rows

    def relaxed_pool(self, anchors=None):
        if self.allowed_ids is not None and not self.allowed_ids:
            return {}
        active_anchors = self.anchors if anchors is None else anchors
        if not active_anchors:
            return {}
        document = self.document
        allowed = self.allowed_ids
        anchor_ids = {tag["id"] for tag in active_anchors}
        pmi_threshold = document["pmi_threshold"]
        min_cooccurrence = document["min_cooccurrence"]
        matches = {}
        explicit_vetoed = set()
        present_by_anchor = {}
        for anchor in sorted(active_anchors, key=lambda tag: tag["post_count"]):
            rows = self.anchor_relations(anchor["id"])
            present = set()
            for ident, pmi, cooccurrence in rows:
                present.add(ident)
                if pmi <= RELAX_CONFLICT_PMI:
                    explicit_vetoed.add(ident)
                    continue
                if ident in anchor_ids or (allowed is not None and ident not in allowed):
                    continue
                if pmi >= pmi_threshold and cooccurrence >= min_cooccurrence:
                    count, total = matches.get(ident, (0, 0.0))
                    matches[ident] = (count + 1, total + pmi)
            present_by_anchor[anchor["id"]] = present
        product_limit = self.conflict_limit()
        tags = self.tags() if product_limit is not None else None
        filtered = {}
        for ident, value in matches.items():
            if ident in explicit_vetoed:
                continue
            if product_limit is not None:
                cand_post_count = tags[ident]["post_count"]
                if any(
                    ident not in present_by_anchor[anchor["id"]]
                    and anchor["post_count"] * cand_post_count >= product_limit
                    for anchor in active_anchors
                ):
                    continue
            filtered[ident] = value
        multi = {ident: value for ident, value in filtered.items() if value[0] >= 2}
        return multi if multi else filtered

    def expansion(self):
        with self._base_lock:
            if self._base is None:
                state = ExpansionState(self)
                for anchor in sorted(self.anchors, key=lambda tag: tag["post_count"]):
                    state.add(anchor, allow_relax=False)
                # Store only immutable contributions, never a state referring back to this batch.
                if (
                    self.relax_enabled
                    and len(self.anchors) >= self.relax_min_anchors
                    and state.contributions is not None
                    and not state.contributions
                ):
                    relaxed = self.relaxed_pool(state.anchors)
                    if relaxed:
                        self._base = (tuple(state.anchors), None, relaxed)
                    else:
                        self._base = (tuple(state.anchors), state.contributions, None)
                else:
                    self._base = (tuple(state.anchors), state.contributions, None)
            anchors, contributions, relaxed = self._base
            return ExpansionState(
                self,
                list(anchors),
                None if contributions is None else dict(contributions),
                None if relaxed is None else dict(relaxed),
            )


class ExpansionState:
    def __init__(self, prepared, anchors=None, contributions=None, relaxed=None):
        self.prepared = prepared
        self.anchors = [] if anchors is None else anchors
        if relaxed is not None:
            self.contributions = None
            self.relaxed = relaxed
        else:
            self.contributions = {} if prepared.allowed_ids is not None and not prepared.allowed_ids else contributions
            self.relaxed = None

    @property
    def is_relaxed(self):
        return self.relaxed is not None

    def relax(self):
        """Switch from an exhausted strict intersection to quorum-relaxed fallback."""
        if (
            self.relaxed is not None
            or not self.prepared.relax_enabled
            or len(self.anchors) < self.prepared.relax_min_anchors
        ):
            return False
        relaxed = self.prepared.relaxed_pool(self.anchors)
        if not relaxed:
            return False
        self.relaxed = relaxed
        self.contributions = None
        return True

    def add(self, anchor, *, allow_relax=True):
        document = self.prepared.document
        position = next((index for index, old in enumerate(self.anchors)
                         if old["post_count"] > anchor["post_count"]), len(self.anchors))
        if self.relaxed is not None:
            self.relaxed.pop(anchor["id"], None)
            if self.relaxed:
                pmi_threshold = document["pmi_threshold"]
                min_cooccurrence = document["min_cooccurrence"]
                rel_map = {
                    ident: (pmi, cooccurrence)
                    for ident, pmi, cooccurrence in self.prepared.anchor_relations(anchor["id"])
                }
                product_limit = self.prepared.conflict_limit()
                tags = self.prepared.tags() if product_limit is not None else None
                updated = {}
                for ident, (count, total) in self.relaxed.items():
                    rel = rel_map.get(ident)
                    pmi = rel[0] if rel is not None else None
                    if is_pair_conflict(
                        pmi,
                        anchor["post_count"],
                        tags[ident]["post_count"] if tags is not None else 0,
                        product_limit,
                    ):
                        continue
                    if rel is not None and rel[0] >= pmi_threshold and rel[1] >= min_cooccurrence:
                        updated[ident] = (count + 1, total + rel[0])
                    else:
                        updated[ident] = (count, total)
                self.relaxed = updated
            self.anchors.insert(position, anchor)
            return
        if self.contributions is None:
            rows = self.prepared.store.qualified_relations(
                anchor["id"], document["pmi_threshold"], document["min_cooccurrence"])
            allowed = self.prepared.allowed_ids
            self.contributions = {ident: (pmi,) for ident, pmi in rows
                                  if allowed is None or ident in allowed}
        elif self.contributions:
            current = dict(self.prepared.store.qualified_relations(
                anchor["id"], document["pmi_threshold"], document["min_cooccurrence"],
                self.contributions.keys()))
            self.contributions = {
                ident: values[:position] + (current[ident],) + values[position:]
                for ident, values in self.contributions.items()
                if ident in current and ident != anchor["id"]
            }
        self.anchors.insert(position, anchor)
        if self.contributions is not None:
            self.contributions.pop(anchor["id"], None)
            if allow_relax and not self.contributions:
                self.relax()

    def choices(self):
        if self.relaxed is not None:
            if not self.relaxed:
                return []
            counts = Counter(count for count, _ in self.relaxed.values())
            cumulative = 0
            quorum = 1
            for match_count in range(max(counts), 1, -1):
                cumulative += counts.get(match_count, 0)
                if cumulative >= self.prepared.relax_pool_target:
                    quorum = match_count
                    break
            else:
                quorum = 2 if cumulative > 0 else 1
            anchor_total = max(1, len(self.anchors))
            baseline = min(0.0, self.prepared.document["pmi_threshold"])
            scores = {
                ident: (total + (anchor_total - count) * baseline) / anchor_total
                for ident, (count, total) in self.relaxed.items()
                if count >= quorum
            }
            maximum = max(scores.values())
            tags = self.prepared.tags()
            return [(tags[ident], 2.0 ** (scores[ident] - maximum)) for ident in sorted(scores)]
        if self.contributions is None:
            allowed = self.prepared.allowed_ids
            return [(tag, tag["post_count"]) for tag in self.prepared.tags().values()
                    if allowed is None or tag["id"] in allowed]
        if not self.contributions:
            return []
        totals = {}
        for ident in sorted(self.contributions):
            values = self.contributions[ident]
            total = values[0]
            for value in values[1:]:
                total += value
            totals[ident] = total
        count = len(self.anchors)
        maximum = max(total / count for total in totals.values())
        tags = self.prepared.tags()
        return [(tags[ident], 2.0 ** (total / count - maximum)) for ident, total in totals.items()]
