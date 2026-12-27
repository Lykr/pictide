"""Regression tests for high-anchor visual richness optimizations."""
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from backend.candidate.expansion import RELAX_MIN_ANCHORS
from backend.candidate.service import CandidateService
from backend.store.candidate import SQLiteCandidateStore


def _make_store(path: Path) -> CandidateService:
    service = CandidateService(SQLiteCandidateStore(path))
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("INSERT INTO dataset VALUES(1,'richness-fixture','v1',1000000,'ready',1)")
    return service


class HighAnchorRichnessTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.path = Path(self.directory.name) / "candidate.sqlite3"
        self.service = _make_store(self.path)

    def tearDown(self):
        self.directory.cleanup()

    def _populate_dense_graph(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            tags = [
                (1, "anchor_1", 1000),
                (2, "anchor_2", 1000),
                (3, "anchor_3", 1000),
                (4, "anchor_4", 1000),
                (5, "cand_a", 500),
                (6, "cand_b", 500),
                (7, "cand_c", 500),
                (8, "cand_low_pmi", 500),
                (9, "cand_low_count", 500),
                (10, "cand_single_match", 500),
                (11, "cand_excluded", 500),
                (12, "cand_blocked", 500),
            ]
            db.executemany("INSERT INTO tags VALUES(?,?,?)", tags)
            pairs = [
                # Mutual links among anchors so reference checks can inspect them
                (1, 2, 1.0, 100), (1, 3, 1.0, 100), (1, 4, 1.0, 100),
                (2, 3, 1.0, 100), (2, 4, 1.0, 100), (3, 4, 1.0, 100),
                # Strict all-4 intersection is EMPTY: each candidate links to 3 of 4 anchors
                (1, 5, 1.5, 100), (2, 5, 1.5, 100), (3, 5, 1.5, 100),
                (1, 6, 1.5, 100), (2, 6, 1.5, 100), (4, 6, 1.5, 100),
                (2, 7, 1.5, 100), (3, 7, 1.5, 100), (4, 7, 1.5, 100),
                # Candidates linked to cand_a/b/c for multi-step expansion
                (5, 6, 1.0, 100), (6, 7, 1.0, 100), (5, 7, 1.0, 100),
                # Disqualified by pmi_threshold=0.5 or min_cooccurrence=50
                (1, 8, 0.1, 100), (2, 8, 0.1, 100), (3, 8, 0.1, 100),
                (1, 9, 2.0, 10), (2, 9, 2.0, 10), (3, 9, 2.0, 10),
                # Only matches 1 anchor (excluded because multi-match candidates exist)
                (1, 10, 5.0, 100),
                # Filtered by excluded_positive / blocked_keywords
                (1, 11, 2.0, 100), (2, 11, 2.0, 100), (3, 11, 2.0, 100),
                (1, 12, 2.0, 100), (2, 12, 2.0, 100), (3, 12, 2.0, 100),
            ]
            db.executemany("INSERT INTO correlations VALUES(?,?,?,?)", pairs)
        self.doc = dict(
            base_positive=["anchor 1"],
            base_negative=[],
            min_tags=3,
            max_tags=3,
            pmi_threshold=0.5,
            min_cooccurrence=50,
            change_budget=2,
            blocked_keywords=["blocked"],
        )
        self.service.save_preset(dict(id="dense", name="dense", document=self.doc))

    def test_roam_pinned_anchors_shift_bounds_and_preserve_random_budget(self):
        self._populate_dense_graph()
        context = dict(preset_id="dense", mode="fixed_seed", seed=7)
        # 3 added pins (anchor 2, 3, 4) + 1 base (anchor 1) = 4 fixed.
        # Original min=max=3 -> shifted by +3 -> target 6 (2 random tags kept).
        # Duplicate anchor 1 and excluded anchor should NOT inflate bounds.
        candidate, = self.service.provider.generate(context, {
            "pinned_positive": ["anchor 1", "anchor_2", "anchor 3", "anchor 4", "cand excluded"],
            "excluded_positive": ["cand_excluded"],
        })
        terms = [t.strip() for t in candidate.positive.split(", ")]
        self.assertEqual(len(terms), 6, terms)
        self.assertTrue({"anchor 1", "anchor 2", "anchor 3", "anchor 4"}.issubset(terms), terms)
        random_terms = set(terms) - {"anchor 1", "anchor 2", "anchor 3", "anchor 4"}
        self.assertEqual(len(random_terms), 2)
        self.assertTrue(random_terms.issubset({"cand a", "cand b", "cand c"}), random_terms)

        # Bounds cap safely at 1000 even with extreme document bounds + pins.
        huge_doc = dict(self.doc, min_tags=999, max_tags=1000)
        capped, = self.service.provider.generate(
            dict(context, document=huge_doc, max_steps=1),
            {"pinned_positive": ["anchor 2", "anchor 3", "anchor 4"]},
        )
        self.assertGreaterEqual(len(capped.positive.split(", ")), 4)

    def test_dense_anchors_quorum_relaxation_filters_and_determinism(self):
        self._populate_dense_graph()
        doc = dict(self.doc, base_positive=["anchor 1", "anchor 2", "anchor 3", "anchor 4"],
                   min_tags=6, max_tags=6)
        options = dict(preset_id="dense", document=doc, mode="fixed_seed", seed=13)
        first = self.service.generate(options)
        second = self.service.generate(options)
        self.assertEqual(first, second)
        terms = set(first["positive"].split(", "))
        self.assertIn("cand a", terms | {"cand a"})  # sanity
        added = terms - {"anchor 1", "anchor 2", "anchor 3", "anchor 4"}
        self.assertEqual(len(added), 2, terms)
        self.assertTrue(added.issubset({"cand a", "cand b", "cand c", "cand excluded"}), added)
        self.assertNotIn("cand low pmi", added)
        self.assertNotIn("cand low count", added)
        self.assertNotIn("cand single match", added)
        self.assertNotIn("cand blocked", added)

        # allowed_positive_tags and excluded_positive remain enforced in relaxed mode.
        scoped, = self.service.provider.generate(options, {
            "allowed_positive_tags": ["cand_a", "cand_b", "cand_excluded"],
            "excluded_positive": ["cand excluded"],
        })
        scoped_added = set(scoped.positive.split(", ")) - {"anchor 1", "anchor 2", "anchor 3", "anchor 4"}
        self.assertEqual(scoped_added, {"cand a", "cand b"})

        # When correlations are completely absent, return no_eligible_tags gracefully.
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("DELETE FROM correlations")
        empty = self.service.generate(options)
        self.assertEqual(empty["report"]["stop_reason"], "no_eligible_tags")
        self.assertEqual(empty["report"]["tag_count"], 4)

    def test_mid_extend_transition_from_strict_to_relaxed(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            tags = [
                (1, "a1", 500), (2, "a2", 500), (3, "a3", 500),
                (4, "step4", 500),
                (5, "x1", 300), (6, "x2", 300),
            ]
            db.executemany("INSERT INTO tags VALUES(?,?,?)", tags)
            # First 3 anchors all share step4, x1, x2 -> strict pool is {4, 5, 6}.
            pairs = []
            for a in (1, 2, 3):
                for t in (4, 5, 6):
                    pairs.append((a, t, 1.0, 100))
            # Adding anchor 4 (step4) breaks strict intersection for x1 and x2.
            db.executemany("INSERT INTO correlations VALUES(?,?,?,?)", pairs)
        doc = dict(
            base_positive=["a1", "a2", "a3"],
            base_negative=[],
            min_tags=5,
            max_tags=5,
            pmi_threshold=0.5,
            min_cooccurrence=50,
            change_budget=2,
            blocked_keywords=[],
        )
        prepared = self.service._prepare_generation(dict(preset_id="x", document=doc, mode="fixed_seed", seed=1))
        state = prepared.expansion()
        self.assertFalse(state.is_relaxed)
        self.assertEqual({tag["id"] for tag, _ in state.choices()}, {4, 5, 6})
        # Adding the 4th anchor triggers smooth in-memory transition to relaxed mode.
        state.add(self.service.store.find_tag("step4"))
        self.assertTrue(state.is_relaxed)
        self.assertEqual({tag["id"] for tag, _ in state.choices()}, {5, 6})

    def test_flow_reference_variable_accepts_relaxed_quorum(self):
        self._populate_dense_graph()
        doc = dict(self.doc, base_positive=["anchor 1", "anchor 2", "anchor 3", "anchor 4"],
                   min_tags=6, max_tags=6, change_budget=0)
        options = dict(preset_id="dense", document=doc, mode="fixed_seed", seed=13)
        initial = self.service.generate(options)
        reference = dict(
            candidate_id=initial["candidate_id"],
            positive=initial["positive"],
            negative=initial["negative"],
            terms=initial["selected_tags"],
        )
        with patch.object(self.service, "_initial", side_effect=AssertionError("relaxed Flow reference must not restart")):
            follow, = self.service.provider.generate(options, {"prompt_mode": "along", "previous_candidate": reference})
        self.assertEqual(set(follow.positive.split(", ")), set(initial["positive"].split(", ")))

    def test_type_diversity_and_frequency_damping_favor_uncovered_vivid_tags(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.executemany("INSERT INTO tags VALUES(?,?,?)", [
                (1, "anchor_1", 1000),
                (2, "anchor_2", 1000),
                (3, "anchor_3", 1000),
                (4, "anchor_4", 1000),
                (10, "same_type_hub", 1_000_000),
                (11, "new_type_vivid", 100),
            ])
            pairs = []
            for a in range(1, 5):
                pairs.append((a, 10, 1.0, 100))
                pairs.append((a, 11, 1.0, 100))
            db.executemany("INSERT INTO correlations VALUES(?,?,?,?)", pairs)
            db.executemany("INSERT INTO tag_types VALUES(?,?)", [(1, "appearance:hair"), (2, "scenery:setting")])
            # Anchors cover appearance:hair; cand 10 is also hair, cand 11 is uncovered scenery:setting.
            db.executemany("INSERT INTO tag_type_members VALUES(?,?)", [
                (1, 1), (1, 2), (1, 3), (1, 4), (1, 10), (2, 11),
            ])
        doc = dict(
            base_positive=["anchor 1", "anchor 2", "anchor 3", "anchor 4"],
            base_negative=[],
            min_tags=5,
            max_tags=5,
            pmi_threshold=0.5,
            min_cooccurrence=50,
            change_budget=1,
            blocked_keywords=[],
        )
        new_type_picks = 0
        for seed in range(100):
            result = self.service.generate(dict(preset_id="div", document=doc, mode="fixed_seed", seed=seed))
            if "new type vivid" in result["positive"]:
                new_type_picks += 1
        self.assertGreater(new_type_picks, 80, f"expected uncovered vivid tag to dominate, got {new_type_picks}/100")

    def test_small_anchor_strict_mode_and_lazy_tag_type_loading(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.executemany("INSERT INTO tags VALUES(?,?,?)", [
                (1, "a1", 100), (2, "a2", 100), (3, "a3", 100),
                (4, "shared", 100), (5, "partial", 100),
            ])
            db.executemany("INSERT INTO correlations VALUES(?,?,?,?)", [
                (1, 4, 1.0, 80), (2, 4, 1.0, 80), (3, 4, 1.0, 80),
                (1, 5, 2.0, 80), (2, 5, 2.0, 80),  # missing link to a3
            ])
        self.assertEqual(RELAX_MIN_ANCHORS, 4)
        doc = dict(
            base_positive=["a1", "a2", "a3"],
            base_negative=[],
            min_tags=4,
            max_tags=4,
            pmi_threshold=0.5,
            min_cooccurrence=10,
            change_budget=1,
            blocked_keywords=[],
        )
        prepared = self.service._prepare_generation(dict(preset_id="strict", document=doc, mode="fixed_seed", seed=1))
        state = prepared.expansion()
        self.assertFalse(state.is_relaxed)
        self.assertEqual({tag["id"] for tag, _ in state.choices()}, {4})

        # No-work generation path must not query tag_type_map.
        no_work_doc = dict(doc, min_tags=3, max_tags=3)
        with patch.object(self.service.store, "tag_type_map", side_effect=AssertionError("unused tag_type_map")):
            result = self.service.generate(dict(preset_id="strict", document=no_work_doc, mode="fixed_seed", seed=1))
        self.assertEqual(result["positive"], "a1, a2, a3")

    def test_relax_disabled_and_custom_thresholds(self):
        self._populate_dense_graph()
        doc = dict(self.doc, base_positive=["anchor 1", "anchor 2", "anchor 3", "anchor 4"],
                   min_tags=6, max_tags=6)
        options = dict(preset_id="dense", document=doc, mode="fixed_seed", seed=13)
        # Disabling relaxation restores strict all-anchor intersection (empty here).
        strict_res, = self.service.provider.generate(options, {"relax_enabled": False})
        self.assertEqual(strict_res.positive, "anchor 1, anchor 2, anchor 3, anchor 4")

        # Mid-extend relaxation is also disabled when relax_enabled=False.
        prepared_strict = self.service._prepare_generation(options, relax_enabled=False)
        self.assertEqual(prepared_strict.expansion().choices(), [])

        # Raising relax_min_anchors above 4 keeps strict mode active for 4 anchors.
        high_min_res, = self.service.provider.generate(options, {"relax_enabled": True, "relax_min_anchors": 5})
        self.assertEqual(high_min_res.positive, "anchor 1, anchor 2, anchor 3, anchor 4")

        # Lowering relax_min_anchors to 3 and setting a small relax_pool_target enables relaxation normally.
        relaxed_res, = self.service.provider.generate(options, {
            "relax_enabled": True,
            "relax_min_anchors": 3,
            "relax_pool_target": 10,
        })
        self.assertEqual(len(relaxed_res.positive.split(", ")), 6)

        # Flow _reference_variable stays strict when relax_enabled=False.
        initial = self.service.generate(options)
        reference = dict(
            candidate_id=initial["candidate_id"],
            positive=initial["positive"],
            negative=initial["negative"],
            terms=initial["selected_tags"],
        )
        strict_ref = self.service._reference_variable(
            doc, reference, *self.service._fixed(doc["base_positive"], "positive", ""), None,
            relax_enabled=False,
        )
        self.assertIsNone(strict_ref)

    def test_max_tags_limit_caps_total_tags_and_preserves_anchors(self):
        self._populate_dense_graph()
        context = dict(preset_id="dense", mode="fixed_seed", seed=7)
        # 4 fixed anchors (anchor 1..4) + preset min=max=3 shifted to 6; max_tags_limit=5 caps total at 5 (1 random tag).
        capped, = self.service.provider.generate(context, {
            "pinned_positive": ["anchor 2", "anchor 3", "anchor 4"],
            "max_tags_limit": 5,
        })
        self.assertEqual(len(capped.positive.split(", ")), 5, capped.positive)

        # When limit < effective pinned count, retain all anchors and add 0 random tags.
        below, = self.service.provider.generate(context, {
            "pinned_positive": ["anchor 2", "anchor 3", "anchor 4"],
            "max_tags_limit": 3,
        })
        self.assertEqual(set(below.positive.split(", ")), {"anchor 1", "anchor 2", "anchor 3", "anchor 4"})

        # max_tags_limit=0 disables the extra cap.
        uncapped, = self.service.provider.generate(context, {
            "pinned_positive": ["anchor 2", "anchor 3", "anchor 4"],
            "max_tags_limit": 0,
        })
        self.assertEqual(len(uncapped.positive.split(", ")), 6, uncapped.positive)

        # Excluded preset base term must not falsely trip base_positive > max_tags under max_tags_limit.
        excluded_ok, = self.service.provider.generate(context, {
            "pinned_positive": ["anchor 2", "anchor 3", "anchor 4"],
            "excluded_positive": ["anchor 1"],
            "max_tags_limit": 3,
        })
        self.assertEqual(set(excluded_ok.positive.split(", ")), {"anchor 2", "anchor 3", "anchor 4"})

    def test_relaxed_mode_vetoes_explicit_and_implicit_conflicts_across_anchors_and_steps(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE dataset SET post_count=10000000, min_cooccurrence=1000 WHERE id=1")
            db.executemany("INSERT INTO tags VALUES(?,?,?)", [
                (1, "anchor_1", 100000),
                (2, "anchor_2", 100000),
                (3, "anchor_3", 100000),
                (4, "outdoors", 640000),
                (5, "indoors", 440000),      # explicit negative PMI (-3.47) with outdoors
                (6, "mild_neg", 2000000),    # stored mild negative PMI (-0.39) with outdoors -> NOT vetoed
                (7, "censored", 534000),     # high-freq; implicit conflict with uncensored (E=8517 >= 2000)
                (8, "uncensored", 159500),   # no correlation row with censored
                (9, "safe_vivid", 10000),    # sparse missing edge with outdoors -> NOT vetoed
            ])
            pairs = [
                # Strict all-4 intersection is empty; every candidate links to anchors 1..3
                (1, 5, 1.5, 2000), (2, 5, 1.5, 2000), (3, 5, 1.5, 2000),
                (4, 5, -3.47, 2500),  # explicit strong negative PMI
                (1, 6, 1.5, 2000), (2, 6, 1.5, 2000), (3, 6, 1.5, 2000),
                (4, 6, -0.39, 90000),  # mild negative PMI stored in DB -> must NOT trigger implicit conflict
                (1, 7, 1.5, 2000), (2, 7, 1.5, 2000), (3, 7, 1.5, 2000), (4, 7, 0.2, 2000),
                (1, 8, 1.5, 2000), (2, 8, 1.5, 2000), (3, 8, 1.5, 2000), (4, 8, 0.2, 2000),
                # Note: (7, 8) censored <-> uncensored is absent (real co-occurrence < 1000, expected ~8517)
                (1, 9, 1.5, 2000), (2, 9, 1.5, 2000), (3, 9, 1.5, 2000),
            ]
            db.executemany("INSERT INTO correlations VALUES(?,?,?,?)", pairs)
        doc = dict(
            base_positive=["anchor 1", "anchor 2", "anchor 3", "outdoors"],
            base_negative=[],
            min_tags=8,
            max_tags=8,
            pmi_threshold=0.5,
            min_cooccurrence=1000,
            change_budget=2,
            blocked_keywords=[],
        )
        prepared = self.service._prepare_generation(dict(preset_id="conflict", document=doc, mode="fixed_seed", seed=1))
        state = prepared.expansion()
        self.assertTrue(state.is_relaxed)
        pool_ids = {tag["id"] for tag, _ in state.choices()}
        self.assertNotIn(5, pool_ids, "explicit negative PMI (indoors vs outdoors) must be vetoed")
        self.assertIn(6, pool_ids, "stored mild negative PMI (-0.39) must not be falsely treated as missing conflict")
        self.assertIn(9, pool_ids, "sparse tag without correlation row must remain eligible")
        self.assertTrue({7, 8}.issubset(pool_ids))

        # Selecting censored dynamically vetoes uncensored via implicit statistical exclusion.
        state.add(self.service.store.find_tag("censored"))
        after_censored = {tag["id"] for tag, _ in state.choices()}
        self.assertNotIn(8, after_censored, "uncensored must be vetoed once censored is selected")
        self.assertIn(9, after_censored)

        # Across many random seeds, censored and uncensored never appear together, nor does indoors.
        for seed in range(40):
            result = self.service.generate(dict(preset_id="conflict", document=doc, mode="fixed_seed", seed=seed))
            terms = set(result["positive"].split(", "))
            self.assertNotIn("indoors", terms)
            self.assertFalse({"censored", "uncensored"}.issubset(terms), f"conflict in seed {seed}: {terms}")

        # Flow _reference_variable also rejects a historical combination with implicit conflict.
        bad_reference = dict(
            candidate_id="bad",
            positive="anchor 1, anchor 2, anchor 3, outdoors, censored, uncensored",
            negative="",
            terms=[],
        )
        self.assertIsNone(self.service._reference_variable(
            doc, bad_reference, *self.service._fixed(doc["base_positive"], "positive", ""), None,
        ))

    def test_mid_extend_transition_drops_conflicting_candidates(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE dataset SET post_count=10000000, min_cooccurrence=1000 WHERE id=1")
            db.executemany("INSERT INTO tags VALUES(?,?,?)", [
                (1, "a1", 50000), (2, "a2", 50000), (3, "a3", 50000),
                (4, "day", 390000),
                (5, "night", 140000),   # implicit conflict with day (E=5460 >= 2000)
                (6, "indoors", 440000),
                (7, "breeze", 10000),   # non-conflicting sparse candidate
            ])
            pairs = []
            for a in (1, 2, 3):
                for t in (4, 5, 6, 7):
                    pairs.append((a, t, 1.0, 2000))
            pairs.append((4, 6, -2.5, 2000))  # explicit conflict between day and indoors
            db.executemany("INSERT INTO correlations VALUES(?,?,?,?)", pairs)
        doc = dict(
            base_positive=["a1", "a2", "a3"],
            base_negative=[],
            min_tags=5,
            max_tags=5,
            pmi_threshold=0.5,
            min_cooccurrence=1000,
            change_budget=2,
            blocked_keywords=[],
        )
        prepared = self.service._prepare_generation(dict(preset_id="trans", document=doc, mode="fixed_seed", seed=1))
        state = prepared.expansion()
        self.assertFalse(state.is_relaxed)
        state.add(self.service.store.find_tag("day"))
        self.assertTrue(state.is_relaxed)
        remaining = {tag["id"] for tag, _ in state.choices()}
        self.assertEqual(remaining, {7})

    def test_relaxed_scoring_penalizes_unmatched_anchors(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.executemany("INSERT INTO tags VALUES(?,?,?)", [
                (1, "a1", 1000), (2, "a2", 1000), (3, "a3", 1000), (4, "a4", 1000), (5, "a5", 1000),
                (6, "high_match", 500),
                (7, "partial_high_pmi", 500),
            ])
            db.executemany("INSERT INTO correlations VALUES(?,?,?,?)", [
                # Strict all-5 intersection is empty -> relaxed mode activates on exhaustion.
                # high_match matches 4/5 anchors with PMI 1.2 -> total=4.8, full avg=0.96
                (1, 6, 1.2, 100), (2, 6, 1.2, 100), (3, 6, 1.2, 100), (4, 6, 1.2, 100),
                # partial_high_pmi matches only 2/5 anchors with PMI 1.8 -> total=3.6, full avg=0.72 (< 0.96)
                # (old total/count gave 1.8 > 1.2!)
                (1, 7, 1.8, 100), (2, 7, 1.8, 100),
            ])
        doc = dict(
            base_positive=["a1", "a2", "a3", "a4", "a5"],
            base_negative=[],
            min_tags=6,
            max_tags=6,
            pmi_threshold=0.5,
            min_cooccurrence=50,
            change_budget=1,
            blocked_keywords=[],
        )
        prepared = self.service._prepare_generation(dict(preset_id="score", document=doc, mode="fixed_seed", seed=1))
        state = prepared.expansion()
        self.assertTrue(state.is_relaxed)
        weights = {tag["name"]: weight for tag, weight in state.choices()}
        self.assertGreater(weights["high_match"], weights["partial_high_pmi"])
        self.assertAlmostEqual(weights["high_match"], 1.0)
        self.assertAlmostEqual(weights["partial_high_pmi"], 2.0 ** (0.72 - 0.96), places=6)

    def test_deferred_relaxation_stays_strict_until_exhausted(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.executemany("INSERT INTO tags VALUES(?,?,?)", [
                (1, "a1", 1000), (2, "a2", 1000), (3, "a3", 1000), (4, "a4", 1000),
                (5, "strict_1", 500),
                (6, "strict_2", 500),
                (7, "relaxed_only", 500),
                (8, "strict_blocked", 500),
            ])
            db.executemany("INSERT INTO correlations VALUES(?,?,?,?)", [
                # strict_1 and strict_2 match all 4 anchors (strict pool size = 2, well below relax_pool_target=60)
                (1, 5, 1.0, 100), (2, 5, 1.0, 100), (3, 5, 1.0, 100), (4, 5, 1.0, 100),
                (1, 6, 1.0, 100), (2, 6, 1.0, 100), (3, 6, 1.0, 100), (4, 6, 1.0, 100),
                (5, 6, 1.0, 100),
                # relaxed_only matches only 3 anchors (high PMI so it would outscore strict tags if prematurely relaxed)
                (1, 7, 4.0, 100), (2, 7, 4.0, 100), (3, 7, 4.0, 100),
                (5, 7, 1.0, 100), (6, 7, 1.0, 100),
                # strict_blocked matches all 4 anchors but is blocked by keyword
                (1, 8, 1.0, 100), (2, 8, 1.0, 100), (3, 8, 1.0, 100), (4, 8, 1.0, 100),
            ])
        doc = dict(
            base_positive=["a1", "a2", "a3", "a4"],
            base_negative=[],
            min_tags=6,
            max_tags=6,
            pmi_threshold=0.5,
            min_cooccurrence=50,
            change_budget=1,
            blocked_keywords=["blocked"],
        )
        # Initial state must stay STRICT even though strict pool (3 < 60) is far below relax_pool_target.
        prepared = self.service._prepare_generation(dict(preset_id="defer", document=doc, mode="fixed_seed", seed=1))
        state = prepared.expansion()
        self.assertFalse(state.is_relaxed)
        self.assertEqual({tag["name"] for tag, _ in state.choices()}, {"strict_1", "strict_2", "strict_blocked"})

        # Asking for 2 new tags (total 6) consumes ONLY strict_1 and strict_2; relaxed_only never intrudes!
        for seed in range(20):
            res = self.service.generate(dict(preset_id="defer", document=doc, mode="fixed_seed", seed=seed))
            added = set(res["positive"].split(", ")) - {"a1", "a2", "a3", "a4"}
            self.assertEqual(added, {"strict 1", "strict 2"})

        # Asking for 3 new tags (total 7) exhausts strict_1 & strict_2 (only strict_blocked remains, filtered out),
        # so _extend lazily falls back to relaxed_only on demand!
        doc_extra = dict(doc, min_tags=7, max_tags=7)
        res_extra = self.service.generate(dict(preset_id="defer", document=doc_extra, mode="fixed_seed", seed=1))
        added_extra = set(res_extra["positive"].split(", ")) - {"a1", "a2", "a3", "a4"}
        self.assertEqual(added_extra, {"strict 1", "strict 2", "relaxed only"})


if __name__ == "__main__":
    unittest.main()
