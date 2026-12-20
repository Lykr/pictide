"""Provide complete cooccurrence combinations without consulting preference policy."""
from concurrent.futures import ThreadPoolExecutor

from .contracts import Candidate, TagSnapshot
from .expansion import RELAX_MIN_ANCHORS, RELAX_POOL_TARGET
from .rounds import integer, MAX_SEED, MAX_SEQUENCE_STEP
from .service import clean_tag_text, keyword_text


class CooccurrenceCandidateProvider:
    def __init__(self, service):
        self.service = service

    def sample(self, context, *, allowed_positive_tag_ids=None, previous_candidate=None):
        return self.service.generate(context, allowed_positive_tag_ids=allowed_positive_tag_ids,
                                     previous_candidate=previous_candidate)

    @staticmethod
    def _terms(terms):
        return tuple(TagSnapshot(term["source_id"], term["id"], term["text"],
                                 tuple(term["categories"]), term["channel"]) for term in terms)

    def generate(self, context, constraints):
        count = integer(constraints.get("count", 1), "count", 1, 100)
        context = dict(context)
        prompt_mode = constraints.get("prompt_mode", "random")
        previous = constraints.get("previous_candidate")
        if "document" not in context:
            context["document"] = self.service.load_preset(context["preset_id"])["document"]
        pinned = constraints.get("pinned_positive", [])
        excluded = constraints.get("excluded_positive", ())
        pinned_types = tuple(constraints.get("pinned_types", ()))
        max_tags_limit = constraints.get("max_tags_limit")
        if pinned or pinned_types or max_tags_limit:
            document = dict(context["document"])
            excluded_keys = {keyword_text(text) for text in excluded if keyword_text(text)}
            base_clean = list(dict.fromkeys(
                clean_tag_text(text) for text in document["base_positive"] if clean_tag_text(text)))
            combined = list(dict.fromkeys(
                [*base_clean, *(clean_tag_text(text) for text in pinned if clean_tag_text(text))]))
            active_base = sum(1 for text in base_clean if keyword_text(text) not in excluded_keys)
            active_combined = sum(1 for text in combined if keyword_text(text) not in excluded_keys)
            added_pins = max(0, active_combined - active_base)
            effective_count = active_combined + len(pinned_types)
            cap = 1000 if not max_tags_limit else min(1000, max(int(max_tags_limit), effective_count))
            min_tags = min(cap, max(document["min_tags"] + added_pins, effective_count))
            max_tags = min(cap, max(document["max_tags"] + added_pins, min_tags))
            document["base_positive"] = combined
            document["min_tags"] = min_tags
            document["max_tags"] = max_tags
            context["document"] = document
        allowed = constraints.get("allowed_positive_tags")
        allowed_ids = None if allowed is None else frozenset(
            tag["id"] for tag in self.service.store.find_tags(allowed))
        frames = []
        for index in range(count):
            frame = dict(context)
            if prompt_mode == "along":
                # Each option advances from the selected combination, never another pool member.
                frame["mode"] = "fixed_seed" if frame.get("mode") == "fixed_seed" else "random_each_run"
            if frame.get("mode") == "sequence":
                step = frame.get("sequence_step", 0) + index
                if step > MAX_SEQUENCE_STEP:
                    if frames:
                        break
                    step = MAX_SEQUENCE_STEP
                frame["sequence_step"] = step
            elif frame.get("mode") == "fixed_seed":
                frame["seed"] = (frame.get("seed", 0)+index) % (MAX_SEED+1)
            frames.append(frame)

        prepared = self.service._prepare_generation(
            frames[0], allowed_ids, previous if prompt_mode == "along" else None,
            excluded_positive=excluded, pinned_types=pinned_types,
            relax_enabled=constraints.get("relax_enabled", True),
            relax_min_anchors=constraints.get("relax_min_anchors", RELAX_MIN_ANCHORS),
            relax_pool_target=constraints.get("relax_pool_target", RELAX_POOL_TARGET))

        def generate_one(frame):
            result = self.service._generate_prepared(prepared, frame)
            terms = self._terms(result["selected_tags"])
            return Candidate(result["candidate_id"], result["positive"], result["negative"], terms=terms)

        # Sequence replay shares an ordered frame cache; independent roam options do not.
        if count == 1 or frames[0].get("mode") == "sequence":
            return tuple(map(generate_one, frames))
        with ThreadPoolExecutor(max_workers=min(4, count), thread_name_prefix="candidate") as pool:
            # map preserves seed/frame order even when workers finish out of order.
            return tuple(pool.map(generate_one, frames))
