"""Explicit local roam preferences and atomic prefetch invalidation."""
from contextlib import contextmanager
import json
import sqlite3
import threading
import time
import uuid

from ..domain import NotFoundError, ValidationError
from .sqlite import Repository, encode

def max_history_images(value):
    if type(value) is not int or not 0 <= value <= 100000:
        raise ValidationError("漫游历史图片数量上限须为 0–100000 之间的整数，0 表示关闭数量清理。")
    return value


def prefetch_count(value):
    if type(value) is not int or not 0 <= value <= 20:
        raise ValidationError("漫游预取数量须为 0–20 之间的整数，0 表示关闭。")
    return value


def candidate_count_value(value):
    if type(value) is not int or not 1 <= value <= 20:
        raise ValidationError("候选组合数量须为 1–20 之间的整数。")
    return value


def playback_interval_seconds(value):
    if type(value) is not int or not 1 <= value <= 600:
        raise ValidationError("自动播放间隔须为 1–600 秒之间的整数。")
    return value


DISPLAY_DEFAULTS = {"playback_style": "single", "scroll_speed": "normal"}


def display_options(playback_style=None, scroll_speed=None):
    options = {}
    for key, value, choices in (("playback_style", playback_style, ("single", "scroll")),
                                ("scroll_speed", scroll_speed, ("slow", "normal", "fast"))):
        if value is not None:
            if value not in choices:
                raise ValidationError(f"{key} must be one of {', '.join(choices)}.")
            options[key] = value
    return options


def liked_tags_only_value(value):
    if type(value) is not bool:
        raise ValidationError("喜欢偏好范围须为布尔值。")
    return value


def prompt_mode_value(value):
    if value not in ("random", "along"):
        raise ValidationError("漫游方式须为 random 或 along。")
    return value


RECOMMENDATION_DEFAULTS = {"recommendation_strength": "standard", "strong_candidate_multiplier": 2}


def recommendation_options(payload):
    options = {key: payload[key] for key in RECOMMENDATION_DEFAULTS if key in payload}
    if "recommendation_strength" in options and options["recommendation_strength"] not in ("standard", "strong"):
        raise ValidationError("推荐力度须为 standard 或 strong。")
    if "strong_candidate_multiplier" in options:
        value = options["strong_candidate_multiplier"]
        if type(value) is not int or not 1 <= value <= 5:
            raise ValidationError("强力候选倍数须为 1–5 之间的整数。")
    return options


RELAXATION_DEFAULTS = {"relax_enabled": True, "relax_min_anchors": 4, "relax_pool_target": 60, "max_tags_limit": 45}


def relaxation_options(payload):
    options = {key: payload[key] for key in RELAXATION_DEFAULTS if key in payload}
    if "relax_enabled" in options and type(options["relax_enabled"]) is not bool:
        raise ValidationError("宽松回退开关须为布尔值。")
    if "relax_min_anchors" in options:
        value = options["relax_min_anchors"]
        if type(value) is not int or not 2 <= value <= 50:
            raise ValidationError("触发锚点数须为 2–50 之间的整数。")
    if "relax_pool_target" in options:
        value = options["relax_pool_target"]
        if type(value) is not int or not 10 <= value <= 500:
            raise ValidationError("候选池目标数须为 10–500 之间的整数。")
    if "max_tags_limit" in options:
        value = options["max_tags_limit"]
        if type(value) is not int or not 0 <= value <= 1000:
            raise ValidationError("最大标签数须为 0–1000 之间的整数，0 表示不限制。")
    return options


def selection(value, label):
    if not isinstance(value, str) or len(value) > 200:
        raise ValidationError(f"{label}须为文本，留空表示自动选择。")
    return value.strip()


def pinned_canvas_value(value):
    if value is not None and (not isinstance(value, dict) or set(value) != {'width', 'height'} or any(
            type(value[key]) is not int or not 1 <= value[key] <= 16384 for key in ('width', 'height'))):
        raise ValidationError('Specify both width and height as integers from 1 to 16384 pixels.')
    return {key: value[key] for key in ('width', 'height')} if value is not None else None


class RoamSettings:
    def __init__(self, paths):
        self.paths = paths
        self.path = paths.database
        self.lock = threading.Lock()
        with self.connect() as db:
            db.execute("CREATE TABLE IF NOT EXISTS roam_settings (id INTEGER PRIMARY KEY CHECK(id=1), "
                       "prefetch_count INTEGER NOT NULL, max_history_images INTEGER NOT NULL, "
                       "backend_id TEXT NOT NULL, preset_id TEXT NOT NULL, epoch TEXT NOT NULL, "
                       "liked_tags_only INTEGER NOT NULL DEFAULT 0 CHECK(liked_tags_only IN (0,1)), "
                       "prompt_mode TEXT NOT NULL DEFAULT 'random' CHECK(prompt_mode IN ('random','along')))")
            db.execute("UPDATE roam_settings SET prompt_mode='random' WHERE prompt_mode='stay'")
            if 'use_canvas_pool' not in {row[1] for row in db.execute('PRAGMA table_info(roam_settings)')}:
                db.execute('ALTER TABLE roam_settings ADD COLUMN use_canvas_pool INTEGER NOT NULL DEFAULT 1')
            db.execute("CREATE TABLE IF NOT EXISTS roam_playback_settings (id INTEGER PRIMARY KEY CHECK(id=1), "
                       "interval_seconds INTEGER NOT NULL CHECK(interval_seconds BETWEEN 1 AND 600))")
            db.execute("CREATE TABLE IF NOT EXISTS roam_display_settings (id INTEGER PRIMARY KEY CHECK(id=1), "
                       "playback_style TEXT NOT NULL CHECK(playback_style IN ('single','scroll')), "
                       "scroll_speed TEXT NOT NULL CHECK(scroll_speed IN ('slow','normal','fast')))")

            db.execute("CREATE TABLE IF NOT EXISTS roam_candidate_settings (id INTEGER PRIMARY KEY CHECK(id=1), "
                       "candidate_count INTEGER NOT NULL CHECK(candidate_count BETWEEN 1 AND 20))")

            db.execute("CREATE TABLE IF NOT EXISTS roam_recommendation_settings (id INTEGER PRIMARY KEY CHECK(id=1), "
                       "recommendation_strength TEXT NOT NULL CHECK(recommendation_strength IN ('standard','strong')), "
                       "strong_candidate_multiplier INTEGER NOT NULL CHECK(strong_candidate_multiplier BETWEEN 1 AND 5))")

            db.execute("CREATE TABLE IF NOT EXISTS roam_relaxation_settings (id INTEGER PRIMARY KEY CHECK(id=1), "
                       "relax_enabled INTEGER NOT NULL CHECK(relax_enabled IN (0,1)), "
                       "relax_min_anchors INTEGER NOT NULL CHECK(relax_min_anchors BETWEEN 2 AND 50), "
                       "relax_pool_target INTEGER NOT NULL CHECK(relax_pool_target BETWEEN 10 AND 500), "
                       "max_tags_limit INTEGER NOT NULL DEFAULT 45 CHECK(max_tags_limit BETWEEN 0 AND 1000))")
            if 'max_tags_limit' not in {row[1] for row in db.execute('PRAGMA table_info(roam_relaxation_settings)')}:
                db.execute('ALTER TABLE roam_relaxation_settings ADD COLUMN max_tags_limit INTEGER NOT NULL DEFAULT 45')

            db.execute("CREATE TABLE IF NOT EXISTS roam_anchor_settings (id INTEGER PRIMARY KEY CHECK(id=1), "
                       "pinned_positive TEXT NOT NULL, preset_base_positive TEXT NOT NULL)")
            columns = {row[1] for row in db.execute('PRAGMA table_info(roam_anchor_settings)')}
            if 'pinned_canvas' not in columns:
                db.execute("ALTER TABLE roam_anchor_settings ADD COLUMN pinned_canvas TEXT NOT NULL DEFAULT 'null'")
            if 'excluded_positive' not in columns:
                db.execute("ALTER TABLE roam_anchor_settings ADD COLUMN excluded_positive TEXT NOT NULL DEFAULT '[]'")
            if 'pinned_types' not in columns:
                db.execute("ALTER TABLE roam_anchor_settings ADD COLUMN pinned_types TEXT NOT NULL DEFAULT '[]'")

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=30)
        try:
            with db:
                yield db
        finally:
            db.close()

    @staticmethod
    def defaults():
        return {"prefetch_count": 2, "max_history_images": 20, "backend_id": "", "preset_id": "", "epoch": "0" * 32, "playback_interval_seconds": 8, "liked_tags_only": False, "use_canvas_pool": True, "prompt_mode": "random", "candidate_count": 10, "pinned_positive": [], "excluded_positive": [], "pinned_types": [], "preset_base_positive": [], "pinned_canvas": None, **RECOMMENDATION_DEFAULTS, **RELAXATION_DEFAULTS, **DISPLAY_DEFAULTS}

    @classmethod
    def _get(cls, db):
        db.row_factory = sqlite3.Row
        row = db.execute("SELECT prefetch_count,max_history_images,backend_id,preset_id,epoch,liked_tags_only,prompt_mode,use_canvas_pool "
                         "FROM roam_settings WHERE id=1").fetchone()
        playback = db.execute("SELECT interval_seconds FROM roam_playback_settings WHERE id=1").fetchone()
        document = dict(row) if row else cls.defaults()
        document["liked_tags_only"] = bool(document["liked_tags_only"])
        document["use_canvas_pool"] = bool(document["use_canvas_pool"])
        if document.get("prompt_mode") not in ("random", "along"):
            document["prompt_mode"] = "random"
        document["playback_interval_seconds"] = playback[0] if playback else 8
        display = db.execute("SELECT playback_style,scroll_speed FROM roam_display_settings WHERE id=1").fetchone()
        document.update(dict(display) if display else DISPLAY_DEFAULTS)
        candidate = db.execute("SELECT candidate_count FROM roam_candidate_settings WHERE id=1").fetchone()
        document["candidate_count"] = candidate[0] if candidate else 10
        recommendation = db.execute("SELECT recommendation_strength,strong_candidate_multiplier "
                                    "FROM roam_recommendation_settings WHERE id=1").fetchone()
        document.update(dict(recommendation) if recommendation else RECOMMENDATION_DEFAULTS)
        relaxation = db.execute("SELECT relax_enabled,relax_min_anchors,relax_pool_target,max_tags_limit "
                                "FROM roam_relaxation_settings WHERE id=1").fetchone()
        if relaxation:
            document.update(dict(relaxation))
            document["relax_enabled"] = bool(document["relax_enabled"])
        else:
            document.update(RELAXATION_DEFAULTS)
        anchors = db.execute("SELECT pinned_positive,preset_base_positive,pinned_canvas,excluded_positive,pinned_types FROM roam_anchor_settings WHERE id=1").fetchone()
        document["pinned_positive"] = json.loads(anchors[0]) if anchors else []
        document["preset_base_positive"] = json.loads(anchors[1]) if anchors else []
        document['pinned_canvas'] = json.loads(anchors[2]) if anchors else None
        document['excluded_positive'] = json.loads(anchors[3]) if anchors else []
        document['pinned_types'] = json.loads(anchors[4]) if anchors else []
        return document

    def get(self):
        with self.connect() as db:
            db.execute("BEGIN")
            return self._get(db)

    @staticmethod
    def _save_settings(db, document):
        db.execute("INSERT INTO roam_settings "
                   "(id,prefetch_count,max_history_images,backend_id,preset_id,epoch,liked_tags_only,prompt_mode,use_canvas_pool) "
                   "VALUES(1,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET "
                   "prefetch_count=excluded.prefetch_count,max_history_images=excluded.max_history_images,"
                   "backend_id=excluded.backend_id,preset_id=excluded.preset_id,epoch=excluded.epoch,"
                   "liked_tags_only=excluded.liked_tags_only,prompt_mode=excluded.prompt_mode,use_canvas_pool=excluded.use_canvas_pool",
                   tuple(document[key] for key in ("prefetch_count","max_history_images","backend_id", "preset_id", "epoch", "liked_tags_only", "prompt_mode", "use_canvas_pool")))

    def history_limit(self):
        return self.get()["max_history_images"]

    def invalidate(self):
        """Discard prefetch when a selected service configuration changes."""
        with self.lock, self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            document = self._get(db)
            document["epoch"] = uuid.uuid4().hex
            Repository.discard_roam_prefetch(db)
            self._save_settings(db, document)
        return document

    def start(self, identifier):
        """Reference a liked image and replace the future window in one transaction."""
        with self.lock, self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            document = self._get(db)
            row = db.execute("SELECT j.positive,j.negative,j.prompt_snapshot,r.candidate,a.roam_hidden_at FROM artifacts a "
                             "JOIN jobs j ON j.id=a.job_id LEFT JOIN roam_jobs r ON r.job_id=j.id "
                             "JOIN feedback f ON f.artifact_id=a.id AND f.actor_id='local' AND f.value=1 "
                             "WHERE a.id=? AND a.deleted_at IS NULL", (identifier,)).fetchone()
            if row is None:
                raise NotFoundError('Choose an existing liked image to start Roam.')
            source = json.loads(row['prompt_snapshot']) if row['prompt_snapshot'] else row
            fixed = {' '.join(text.replace('_', ' ').split()).casefold() for text in document['preset_base_positive']}
            pins = {}
            for term in source['positive'].split(','):
                text = ' '.join(term.replace('_', ' ').split())
                key = text.casefold()
                if text and key not in fixed:
                    pins.setdefault(key, text)
            candidate = row['candidate'] or encode({'candidate_id': '', 'positive': source['positive'],
                                                   'negative': source['negative'], 'terms': []})
            db.execute("INSERT INTO roam_origins VALUES (?,?) ON CONFLICT(artifact_id) DO UPDATE SET candidate=excluded.candidate",
                       (identifier, candidate))
            db.execute("UPDATE artifacts SET roam_hidden_at=NULL WHERE id=?", (identifier,))
            # Compensate for clearing the counted hidden marker, and invalidate old pages.
            db.execute("INSERT INTO artifact_revision_offset VALUES (1,?) ON CONFLICT(id) DO UPDATE SET value=value+excluded.value",
                       (1 + int(row['roam_hidden_at'] is not None),))
            saved = db.execute("SELECT viewed_at FROM roam_view WHERE actor_id='local'").fetchone()
            timestamp = max(time.time_ns() // 1_000_000, saved['viewed_at'] + 1 if saved else 0)
            db.execute("INSERT INTO roam_view VALUES ('local',?,?) ON CONFLICT(actor_id) DO UPDATE SET "
                       "artifact_id=excluded.artifact_id,viewed_at=excluded.viewed_at", (identifier, timestamp))
            document['epoch'] = uuid.uuid4().hex
            document.update(pinned_positive=list(pins.values()), excluded_positive=[], pinned_types=[], pinned_canvas=None)
            Repository.discard_roam_prefetch(db)
            self._save_settings(db, document)
            self._save_anchors(db, document)
        return {'artifact_id': identifier, 'viewed_at': timestamp}

    def save(self, count, backend_id="", preset_id="", max_history=0, playback_interval=None, liked_tags_only=None, prompt_mode=None, candidate_count=None, recommendation=None, anchors=None, use_canvas_pool=None, playback_style=None, scroll_speed=None, relaxation=None):
        display = display_options(playback_style, scroll_speed)
        document = {"prefetch_count": prefetch_count(count), "backend_id": selection(backend_id, "生图后端"),
                    "max_history_images": max_history_images(max_history),
                    "preset_id": selection(preset_id, "候选预设"), "epoch": uuid.uuid4().hex}
        if playback_interval is not None:
            playback_interval_seconds(playback_interval)
        if use_canvas_pool is not None and type(use_canvas_pool) is not bool:
            raise ValidationError('use_canvas_pool must be a boolean.')
        recommendation = recommendation_options(recommendation or {})
        relaxation = relaxation_options(relaxation or {})
        if liked_tags_only is not None:
            liked_tags_only_value(liked_tags_only)
        if prompt_mode is not None:
            prompt_mode_value(prompt_mode)
        if candidate_count is not None:
            candidate_count_value(candidate_count)
        with self.lock, self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            previous = self._get(db)
            document["liked_tags_only"] = previous["liked_tags_only"] if liked_tags_only is None else liked_tags_only
            document["prompt_mode"] = previous["prompt_mode"] if prompt_mode is None else prompt_mode
            document['use_canvas_pool'] = previous['use_canvas_pool'] if use_canvas_pool is None else use_canvas_pool
            document.update({key: previous[key] for key in ("pinned_positive", "excluded_positive", "pinned_types", "preset_base_positive", "pinned_canvas", *RELAXATION_DEFAULTS)})
            document.update(anchors or {})
            document.update(relaxation)
            generation_changed = any(document[key] != previous[key] for key in
                ("liked_tags_only", "prompt_mode", "backend_id", "preset_id", "pinned_positive", "excluded_positive", "pinned_types", "preset_base_positive", "use_canvas_pool", "pinned_canvas", *RELAXATION_DEFAULTS))
            same_settings = not generation_changed and all(document[key] == previous[key] for key in ("prefetch_count", "max_history_images"))
            same_interval = playback_interval is None or playback_interval == previous["playback_interval_seconds"]
            if (candidate_count is not None or recommendation or relaxation or anchors is not None or display) and same_settings and same_interval:
                document["epoch"] = previous["epoch"]
            if generation_changed:
                Repository.discard_roam_prefetch(db)
            self._save_settings(db, document)
            self._save_anchors(db, document)
            if playback_interval is not None:
                self._save_playback(db, playback_interval)
            if display:
                self._save_display(db, previous | display)
            if candidate_count is not None:
                self._save_candidate_count(db, candidate_count)
            if recommendation:
                self._save_recommendation(db, previous | recommendation)
            if relaxation:
                self._save_relaxation(db, document)
            document = self._get(db)
        return document

    @staticmethod
    def _save_playback(db, seconds):
        db.execute("INSERT INTO roam_playback_settings VALUES(1,?) ON CONFLICT(id) DO UPDATE SET "
                   "interval_seconds=excluded.interval_seconds", (seconds,))

    @staticmethod
    def _save_display(db, document):
        db.execute("INSERT INTO roam_display_settings VALUES(1,?,?) ON CONFLICT(id) DO UPDATE SET "
                   "playback_style=excluded.playback_style,scroll_speed=excluded.scroll_speed",
                   (document["playback_style"], document["scroll_speed"]))

    @staticmethod
    def _save_candidate_count(db, count):
        db.execute("INSERT INTO roam_candidate_settings VALUES(1,?) ON CONFLICT(id) DO UPDATE SET "
                   "candidate_count=excluded.candidate_count", (count,))

    @staticmethod
    def _save_recommendation(db, document):
        db.execute("INSERT INTO roam_recommendation_settings VALUES(1,?,?) ON CONFLICT(id) DO UPDATE SET "
                   "recommendation_strength=excluded.recommendation_strength,"
                   "strong_candidate_multiplier=excluded.strong_candidate_multiplier",
                   tuple(document[key] for key in RECOMMENDATION_DEFAULTS))

    @staticmethod
    def _save_relaxation(db, document):
        db.execute("INSERT INTO roam_relaxation_settings (id,relax_enabled,relax_min_anchors,relax_pool_target,max_tags_limit) "
                   "VALUES(1,?,?,?,?) ON CONFLICT(id) DO UPDATE SET "
                   "relax_enabled=excluded.relax_enabled,"
                   "relax_min_anchors=excluded.relax_min_anchors,"
                   "relax_pool_target=excluded.relax_pool_target,"
                   "max_tags_limit=excluded.max_tags_limit",
                   (int(bool(document["relax_enabled"])), document["relax_min_anchors"], document["relax_pool_target"], document["max_tags_limit"]))

    @staticmethod
    def _save_anchors(db, document):
        db.execute("INSERT INTO roam_anchor_settings (id,pinned_positive,preset_base_positive,pinned_canvas,excluded_positive,pinned_types) "
                   "VALUES(1,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET "
                   "pinned_positive=excluded.pinned_positive,preset_base_positive=excluded.preset_base_positive,"
                   "pinned_canvas=excluded.pinned_canvas,excluded_positive=excluded.excluded_positive,"
                   "pinned_types=excluded.pinned_types",
                   tuple(json.dumps(document.get(key), ensure_ascii=False)
                         for key in ('pinned_positive', 'preset_base_positive', 'pinned_canvas', 'excluded_positive', 'pinned_types')))

    def save_options(self, liked_tags_only=None, playback_interval=None, prompt_mode=None, candidate_count=None, recommendation=None, anchors=None, use_canvas_pool=None, playback_style=None, scroll_speed=None, relaxation=None):
        display = display_options(playback_style, scroll_speed)
        if use_canvas_pool is not None and type(use_canvas_pool) is not bool:
            raise ValidationError('use_canvas_pool must be a boolean.')
        recommendation = recommendation_options(recommendation or {})
        relaxation = relaxation_options(relaxation or {})
        if liked_tags_only is not None:
            liked_tags_only_value(liked_tags_only)
        if playback_interval is not None:
            playback_interval_seconds(playback_interval)
        if prompt_mode is not None:
            prompt_mode_value(prompt_mode)
        if candidate_count is not None:
            candidate_count_value(candidate_count)
        with self.lock, self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            document = self._get(db)
            has_anchor_snapshot = db.execute("SELECT 1 FROM roam_anchor_settings WHERE id=1").fetchone() is not None
            changed = ((use_canvas_pool is not None and use_canvas_pool != document['use_canvas_pool'])
                       or (liked_tags_only is not None and liked_tags_only != document["liked_tags_only"])
                       or (prompt_mode is not None and prompt_mode != document["prompt_mode"])
                       or any(relaxation[key] != document[key] for key in relaxation)
                       or (anchors is not None and (
                           anchors["pinned_positive"] != document["pinned_positive"]
                           or anchors.get("excluded_positive", document["excluded_positive"]) != document["excluded_positive"]
                           or anchors.get("pinned_types", document["pinned_types"]) != document["pinned_types"]
                           or anchors.get('pinned_canvas', document['pinned_canvas']) != document['pinned_canvas']
                           or (has_anchor_snapshot and anchors["preset_base_positive"] != document["preset_base_positive"]))))
            if changed:
                if anchors is not None:
                    document.update(anchors)
                if use_canvas_pool is not None:
                    document['use_canvas_pool'] = use_canvas_pool
                if liked_tags_only is not None:
                    document["liked_tags_only"] = liked_tags_only
                if prompt_mode is not None:
                    document["prompt_mode"] = prompt_mode
                if relaxation:
                    document.update(relaxation)
                document["epoch"] = uuid.uuid4().hex
                Repository.discard_roam_prefetch(db)
                self._save_settings(db, document)
                self._save_anchors(db, document)
                if relaxation:
                    self._save_relaxation(db, document)
            else:
                if anchors is not None:
                    # First install records the current preset baseline without discarding valid images.
                    self._save_anchors(db, document | anchors)
                if relaxation:
                    self._save_relaxation(db, document | relaxation)
            if playback_interval is not None:
                self._save_playback(db, playback_interval)
            if display:
                self._save_display(db, document | display)
            if candidate_count is not None:
                self._save_candidate_count(db, candidate_count)
            if recommendation:
                self._save_recommendation(db, document | recommendation)
            return self._get(db)

    def save_playback_interval(self, seconds):
        return self.save_options(playback_interval=seconds)
