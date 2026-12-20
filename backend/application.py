"""Application use cases. HTTP handlers call this boundary, never feature storage."""
import asyncio
from dataclasses import asdict
from datetime import datetime, timezone
import logging
import math
import hashlib
import json
import re
import secrets
import uuid
import unicodedata
from urllib.parse import urlsplit

from . import __version__
from .recommendation.contracts import ScoreCandidate, ScoreRequest, ScoreTerm
from .candidate.rounds import validate_options
from .domain import ConflictError, GoneError, NotFoundError, ValidationError, feedback_value, generation_count, generation_fields, roam_can_enqueue
from .events import EventHub
from .generation import backend_capabilities, available_canvas_sizes
from .store.contracts import Storage
from .store.thumbnails import ThumbnailCache
from .store.roam_settings import max_history_images, prefetch_count, selection, recommendation_options, relaxation_options, pinned_canvas_value


def _same_origin(first, second):
    if not isinstance(first, str) or not isinstance(second, str):
        return False
    try:
        a, b = urlsplit(first.strip()), urlsplit(second.strip())
        pa, pb = a.port, b.port
    except ValueError:
        return False
    sa, sb = a.scheme.lower(), b.scheme.lower()
    if sa not in ("http", "https") or sa != sb or not a.hostname or not b.hostname:
        return False
    default = 443 if sa == "https" else 80
    return a.hostname.lower() == b.hostname.lower() and (pa or default) == (pb or default)


def public_backend(config):
    result = {key: value for key, value in config.items() if key != "api_key"}
    result["has_api_key"] = bool(config.get("api_key"))
    result["capabilities"] = backend_capabilities(config)
    return result


def validate_generation_options(config, fields):
    capabilities = backend_capabilities(config)
    if 'width' in fields and not available_canvas_sizes(config, [{key: fields[key] for key in ('width', 'height')}]):
        raise ValidationError('This image API does not support the requested pixel size.')
    if capabilities["cloud"]:
        if fields.get("negative"):
            raise ValidationError("此生图接口不支持负向提示词，请清空负向提示词，或选择负向词为空的候选预设。")
        if fields.get("seed", -1) != -1:
            raise ValidationError("此生图接口不支持指定图像种子，请使用随机种子（-1）。")


class PictideApplication:
    @staticmethod
    def prepare_startup(paths, *, vocabulary=None, interactive=False):
        """Prepare the chosen vocabulary and model before composing application services."""
        from .setup.vocabulary import prepare_vocabulary
        prepare_vocabulary(paths, vocabulary, interactive=interactive)
        from .recommendation.resources import prepare_model
        prepare_model(paths.models / 'minilm')

    def __init__(self, paths, storage: Storage, tasks, candidates, recommendation,
                 history, cleanup, workflows, roam, recommendation_store=None, general=None):
        self.paths, self.storage, self.tasks = paths, storage, tasks
        self.thumbnails = ThumbnailCache(storage, paths)
        self.candidates, self.recommendation = candidates, recommendation
        self.history, self.cleanup, self.workflows = history, cleanup, workflows
        self.recommendation_store = recommendation_store
        self._recommendation_error = None
        self._learning_wake = asyncio.Event()
        self._learning_task = None
        self._learning_stopping = False
        self._loop = None
        self.general = general
        self.roam = roam
        self._roam_lock = asyncio.Lock()
        self._user_data_lock = asyncio.Lock()
        self.events = EventHub()
        self.tasks.on_change = lambda: self.events.publish("jobs")
        self.updates = None
        self.update_installing = False
        self.active_writes = 0
        self.prompting = None
        self.canvas_pools = None
        self._generation_lock = asyncio.Lock()
        self._roam_preparation = None

    async def prepare_update(self, arguments, pids):
        from .store.update_state import unfinished_jobs
        from .updates.apply import create_plan
        if self.update_installing:
            raise ConflictError('An update is already being installed')
        if not self.updates.status()['can_install']:
            raise ValidationError('The verified update is not ready to install')
        self.update_installing = True
        try:
            async with self._roam_lock:
                if (self.active_writes or self._generation_lock.locked()
                        or (self._roam_preparation and not self._roam_preparation.done())
                        or await asyncio.to_thread(unfinished_jobs, self.paths.database)):
                    raise ConflictError('Finish running or queued tasks and pending edits before installing the update.')
                async with self.updates.lock:
                    self.updates.publish(phase='preparing', error=None)
                    return await asyncio.to_thread(create_plan, self.updates, arguments, pids)
        except BaseException as error:
            self.update_installing = False
            if self.updates.state['phase'] == 'preparing':
                self.updates.publish(phase='ready', error=str(error))
            raise

    async def start(self, session):
        self.tasks.session = self.tasks.connections.session = session
        self._loop = asyncio.get_running_loop()
        self._learning_stopping = False
        async with self._roam_lock:
            await self._refresh_roam_anchors()
        await self.cleanup.maybe_cleanup(force=True)
        await self.tasks.start()
        self._learning_task = asyncio.create_task(self._learn_feedback(), name="pictide-feedback-learning")
        self._request_learning()

    async def stop(self):
        if getattr(self, 'chatgpt', None):
            await self.chatgpt.close()
        self._learning_stopping = True
        self._learning_wake.set()
        if self._roam_preparation:
            self._roam_preparation.cancel()
            await asyncio.gather(self._roam_preparation, return_exceptions=True)
        await self.tasks.stop()
        await self.thumbnails.stop()
        if self._learning_task is not None:
            await self._learning_task
            self._learning_task = None
        self._loop = None

    def _request_learning(self):
        # Scoring runs in a thread. Marshal all wake-ups onto the application loop.
        loop = self._loop
        if loop is not None and not self._learning_stopping:
            try:
                loop.call_soon_threadsafe(self._learning_wake.set)
            except RuntimeError:
                pass

    async def _learn_feedback(self):
        while True:
            await self._learning_wake.wait()
            self._learning_wake.clear()
            if self._learning_stopping:
                return
            try:
                async with self._user_data_lock:
                    await asyncio.to_thread(self._sync_recommendation)
            except Exception:
                logging.getLogger(__name__).exception("Background preference learning remains pending")
                self._recommendation_error = "推荐学习暂不可用，反馈已保存，将在下次操作重试。"
            try:
                await self.clean_history()
            except Exception:
                logging.getLogger(__name__).exception("Background feedback cleanup failed")

    async def clean_history(self, force=False, *, roam_only=False):
        if self.update_installing:
            return {}
        before = self.cleanup.stats.get("revision", 0)
        result = await self.cleanup.maybe_cleanup(force=force, roam_only=roam_only)
        if self.cleanup.stats.get("revision", 0) != before:
            self.events.publish("artifacts")
        return result

    def _sync_recommendation(self):
        """Apply durable feedback in the single application learning worker."""
        status = self.recommendation.status()
        self._recommendation_error = status.error
        if not status.available or self.recommendation_store is None:
            return status
        try:
            self.recommendation_store.seed_feedback("local", status.feature_version)
            for update in self.recommendation_store.pending_feedback("local", status.feature_version):
                result = self.recommendation.apply_feedback(update)
                if result.status == "pending":
                    self._recommendation_error = "推荐学习暂不可用，反馈已保存，将在下次操作重试。"
                    break
        except Exception:
            logging.getLogger(__name__).exception("Recommendation feedback remains pending")
            self._recommendation_error = "推荐学习暂不可用，反馈已保存，将在下次操作重试。"
        return status

    async def _learning_available(self):
        status = await asyncio.to_thread(self.recommendation.status)
        return status.available and not self._recommendation_error

    async def bootstrap(self):
        await self.clean_history()
        view = await asyncio.to_thread(self.storage.roam_view)
        page = await asyncio.to_thread(self.storage.artifact_page, source="roam", around=view["artifact_id"])
        recommendation = await asyncio.to_thread(self.recommendation.status)
        return {"name": "Pictide", "module": "pictide-web", "version": __version__,
                "database_path": str(self.storage.path), "data_directory": str(self.paths.root),
                "backend_types": self.tasks.connections.backend_types(),
                "backends": [public_backend(config) for config in await asyncio.to_thread(self.storage.backends)],
                "jobs": await self.list_jobs(), "artifacts": page["artifacts"],
                "roam_view": view, "roam_settings": await self.roam_settings(),
                "artifact_revision": page["revision"], "counts": page["counts"],
                "artifact_page": {key: page[key] for key in ("has_more", "has_newer", "anchor_id", "next_cursor", "total", "revision")},
                "recommendation": asdict(recommendation) | {"error": self._recommendation_error or recommendation.error},
                "capabilities": {"generation": True, "feedback": True, "preference_learning": await self._learning_available(),
                                 "cooccurrence_prompts": True, "prompt_sequences": True, "events": True, "roam_prefetch": True}}

    async def preferences(self, page="1", all_terms=False):
        if not isinstance(page, str) or not re.fullmatch(r"[0-9]+", page):
            raise ValidationError("页码必须是正整数。")
        digits = page.lstrip("0")
        if not digits or len(digits) > 16 or int(digits) > 2**53 - 1:
            raise ValidationError("页码必须是 1 至 9007199254740991 的整数。")
        return asdict(await asyncio.to_thread(self.recommendation.preferences, "local", int(digits), all_terms=all_terms))

    async def export_user_data(self, payload=None):
        if payload is None:
            options = {"liked_images": True, "preferences": True}
        else:
            if (set(payload) != {"liked_images", "preferences"}
                    or any(type(payload[key]) is not bool for key in payload)
                    or not any(payload.values())):
                raise ValidationError("Select at least one user-data category to export.")
            options = payload
        async with self._user_data_lock:
            status = await asyncio.to_thread(self.recommendation.status)
            from .store.user_data import export_user_data
            pending = asyncio.create_task(asyncio.to_thread(
                export_user_data, self.paths, self.storage, __version__,
                status.feature_version, status.policy_version,
                include_liked=options["liked_images"],
                include_preferences=options["preferences"]))
            try:
                return await asyncio.shield(pending)
            except asyncio.CancelledError:
                target, _ = await pending
                target.unlink(missing_ok=True)
                raise

    async def import_user_data(self, archive):
        status = await asyncio.to_thread(self.recommendation.status)
        from .store.user_data import import_user_data
        async with self._user_data_lock:
            if self.active_writes > 1 or self._generation_lock.locked():
                raise ConflictError("Finish other settings changes and generation work before importing user data.")
            result = await asyncio.to_thread(
                import_user_data, self.paths, self.storage, archive,
                status.feature_version, status.policy_version)
            invalidate = getattr(self.recommendation, "invalidate_cache", None)
            if invalidate is not None:
                await asyncio.to_thread(invalidate)
            if result.pop("preference_rebuild_required", False):
                try:
                    rebuilt = await asyncio.to_thread(self.recommendation.rebuild_from_events, "local")
                    result["preferences_migrated"] = rebuilt.status == "rebuilt"
                    result["preference_rebuild_pending"] = rebuilt.status != "rebuilt"
                    if rebuilt.status == "rebuilt":
                        self._recommendation_error = None
                except Exception:
                    logging.getLogger(__name__).exception("Imported preference evidence remains pending")
                    self._recommendation_error = "推荐学习暂不可用，反馈已保存，将在下次操作重试。"
                    result["preferences_migrated"] = False
                    result["preference_rebuild_pending"] = True
            else:
                self._recommendation_error = None
        for topic in ("jobs", "artifacts", "feedback", "recommendation"):
            self.events.publish(topic)
        return result

    async def reset_preferences(self, payload):
        if set(payload) != {"request_id", "expected_reset_revision"}:
            raise ValidationError("需要 request_id 和 expected_reset_revision。")
        request_id, revision = payload["request_id"], payload["expected_reset_revision"]
        if not isinstance(request_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", request_id):
            raise ValidationError("重置请求标识无效。")
        if isinstance(revision, bool) or not isinstance(revision, int) or not 0 <= revision <= 2**53 - 1:
            raise ValidationError("重置修订必须是非负整数。")
        # Drain a durable write on cancellation without routing recommendation
        # through the task module. Retrying keeps the same request identity.
        async with self._user_data_lock:
            pending = asyncio.create_task(asyncio.to_thread(self.recommendation.reset_preferences,
                "local", request_id, revision))
            try:
                result = await asyncio.shield(pending)
            except asyncio.CancelledError:
                await pending
                self.events.publish("recommendation")
                raise
        self._recommendation_error = None
        self.events.publish("recommendation")
        return asdict(result)

    async def prompt_settings(self, payload=None):
        from .prompting import validate_settings
        current = await asyncio.to_thread(self.prompting.store.settings)
        if payload is not None:
            merged = {**current, **{k: payload[k] for k in ("base_url", "api_key", "model") if k in payload}}
            if "api_key" not in payload and "base_url" in payload and not _same_origin(current.get("base_url", ""), payload["base_url"]):
                merged["api_key"] = ""
            config = validate_settings(merged)
            async with self._roam_lock:
                current = await asyncio.to_thread(self.prompting.store.save_settings, config)
                await asyncio.to_thread(self.roam.invalidate)
            self.events.publish("roam_settings")
        return {**{k: current[k] for k in ("base_url", "model", "revision")}, "has_api_key": bool(current["api_key"])}

    async def llm_changed(self, identifier):
        async with self._roam_lock:
            config = await asyncio.to_thread(self.prompting.store.settings, identifier)
            if not config.get('revision'):
                raise ValidationError('LLM API no longer exists.')
            await asyncio.to_thread(self.prompting.store.save_connection, {k: v for k, v in config.items() if k != 'revision'})
            await asyncio.to_thread(self.roam.invalidate)
        self.events.publish('prompting')
        self.events.publish('roam_settings')

    async def list_canvas_pools(self):
        return await asyncio.to_thread(self.canvas_pools.listing)

    async def save_canvas_pool(self, identifier, payload):
        from .store.canvas_pools import validate_pool
        config = validate_pool(identifier, payload)
        async with self._roam_lock:
            backends = await asyncio.to_thread(self.storage.backends)
            for backend in backends:
                if backend.get('canvas_pool_id') == identifier and not available_canvas_sizes(backend, config['sizes']):
                    raise ValidationError('This pool needs a usable pixel size for every linked image API.')
            previous = next((pool for pool in await self.list_canvas_pools() if pool['id'] == identifier), None)
            rows = await asyncio.to_thread(self.canvas_pools.save, identifier, payload)
            document = await asyncio.to_thread(self.roam.get)
            active_id = document['backend_id'] or (backends[0]['id'] if backends else '')
            active = next((backend for backend in backends if backend['id'] == active_id), {})
            if (active.get('canvas_pool_id') == identifier and document['use_canvas_pool'] and not document['pinned_canvas']
                    and (previous is None or previous['sizes'] != config['sizes'])):
                await asyncio.to_thread(self.roam.invalidate)
        self.events.publish('canvas_pools')
        self.events.publish('roam_settings')
        return rows

    async def delete_canvas_pool(self, identifier):
        async with self._roam_lock:
            rows = await asyncio.to_thread(self.canvas_pools.delete, identifier)
        self.events.publish('canvas_pools')
        return rows

    async def _roam_dimensions(self, backend, document):
        if document.get('pinned_canvas'):
            validate_generation_options(backend, document['pinned_canvas'])
            return dict(document['pinned_canvas'])
        identifier = backend.get('canvas_pool_id')
        if not document.get('use_canvas_pool', True) or not identifier:
            return {}
        pool = await asyncio.to_thread(self.canvas_pools.read, identifier)
        sizes = available_canvas_sizes(backend, pool['sizes'])
        if not sizes:
            raise ValidationError('The canvas pool has no usable pixel sizes for this image API.')
        return dict(secrets.choice(sizes))

    async def llm_connections(self):
        accounts = await self.chatgpt.accounts()
        rows = await asyncio.to_thread(self.prompting.store.connections)
        return [{**{k: row.get(k, '') for k in ('id', 'name', 'kind', 'base_url', 'model', 'revision')},
                 'has_api_key': bool(row.get('api_key')), 'account': accounts.get(row['id'])} for row in rows]

    async def save_llm(self, identifier, payload):
        from .prompting import validate_settings
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,80}', identifier):
            raise ValidationError('Invalid LLM API identifier.')
        current = await asyncio.to_thread(self.prompting.store.settings, identifier)
        name, kind = payload.get('name', ''), payload.get('kind', 'openai')
        if not isinstance(name, str) or not name.strip() or len(name) > 100 or kind not in ('openai', 'chatgpt'):
            raise ValidationError('Enter an LLM API name and supported connection type.')
        if current.get('revision') and current.get('kind') != kind:
            raise ValidationError('Create a separate LLM API to change the connection type.')
        if kind == 'openai':
            merged = {**current, **{k: payload[k] for k in ('base_url', 'api_key', 'model') if k in payload}}
            if 'api_key' not in payload and 'base_url' in payload and not _same_origin(current.get('base_url', ''), payload['base_url']):
                merged['api_key'] = ''
            config = validate_settings(merged)
        else:
            model = payload.get('model', '')
            if not isinstance(model, str) or len(model) > 200 or '\n' in model or '\r' in model:
                raise ValidationError('Invalid ChatGPT model.')
            config = {'model': model.strip(), 'base_url': '', 'api_key': ''}
        config.update(id=identifier, name=name.strip(), kind=kind)
        async with self._roam_lock:
            await asyncio.to_thread(self.prompting.store.save_connection, config)
            await asyncio.to_thread(self.roam.invalidate)
        self.events.publish('prompting')
        self.events.publish('roam_settings')
        return await self.llm_connections()

    async def delete_llm(self, identifier):
        async with self._roam_lock:
            await asyncio.to_thread(self.prompting.store.delete_connection, identifier)
            await asyncio.to_thread(self.roam.invalidate)
        confirmed = await self.chatgpt.disconnect(identifier)
        self.events.publish('prompting')
        self.events.publish('roam_settings')
        return {'connections': await self.llm_connections(), 'revoked': confirmed}

    async def llm_action(self, identifier, operation):
        config = await asyncio.to_thread(self.prompting.store.settings, identifier)
        if not config.get('revision') or config.get('kind') != 'chatgpt':
            raise ValidationError('Save a ChatGPT LLM API first.')
        if operation == 'sign-in':
            return await self.chatgpt.start(identifier)
        if operation == 'status':
            return self.chatgpt.status(identifier)
        if operation == 'cancel':
            await self.chatgpt.cancel(identifier)
        elif operation == 'models':
            return {'models': await self.chatgpt.models(identifier)}
        elif operation == 'disconnect':
            confirmed = await self.chatgpt.disconnect(identifier)
            await self.llm_changed(identifier)
            return {'revoked': confirmed}
        elif operation == 'welcome':
            await self.chatgpt.welcome(identifier)
        return {'ok': True}

    async def connection_draft(self, identifier, payload):
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", identifier):
            raise ValidationError("后端 ID 只能包含字母、数字、下划线和横线。")
        draft = dict(payload)
        old = await asyncio.to_thread(self.storage.backend, identifier)
        if ("api_key" not in draft and old and draft.get("kind", "comfyui") == old.get("kind", "comfyui")
                and ("base_url" not in draft or _same_origin(old.get("base_url", ""), draft["base_url"]))):
            draft["api_key"] = old.get("api_key", "")
        draft["id"] = identifier
        draft.pop("has_api_key", None)
        return draft

    async def save_backend(self, identifier, payload):
        previous_backend = await asyncio.to_thread(self.storage.backend, identifier)
        draft = await self.connection_draft(identifier, payload)
        if draft.get('prompt_type') == 'natural_language' and 'llm_id' in payload:
            selected = await asyncio.to_thread(self.prompting.store.settings, draft['llm_id'])
            if not selected.get('revision'):
                raise ValidationError('Select a saved LLM API for natural-language prompts.')
        draft = await self.tasks.connections.resolve_connection(draft)
        async with self._roam_lock:
            if draft.get('canvas_pool_id'):
                pool = await asyncio.to_thread(self.canvas_pools.read, draft['canvas_pool_id'])
                if not available_canvas_sizes(draft, pool['sizes']):
                    raise ValidationError('The canvas pool has no usable pixel sizes. ComfyUI needs multiples of 8.')
            if draft.get("workflow_mode") == "custom" and any(
                    key in payload for key in ("workflow_name", "workflow_id", "workflow_revision")):
                document = {key: draft[key] for key in ("workflow", "bindings", "output_nodes")}
                document["name"] = payload.get("workflow_name")
                document.update({key: payload[key] for key in ("workflow_id", "workflow_revision") if key in payload})
                saved = await asyncio.to_thread(self.workflows.save_and_apply, document, draft, self.prompting.store.save_image_backend)
                self.events.publish("workflows")
            else:
                saved = await asyncio.to_thread(self.prompting.store.save_image_backend, draft)
        self.events.publish("backends")
        async with self._roam_lock:
            roam = await asyncio.to_thread(self.roam.get)
            backends = await asyncio.to_thread(self.storage.backends)
            active_backend = roam["backend_id"] or (backends[0]["id"] if backends else "")
            if saved["id"] == active_backend:
                if (backend_capabilities(saved)["cloud"]
                        and (previous_backend is None or previous_backend.get("kind") != saved["kind"])):
                    roam = await asyncio.to_thread(self.roam.save, 0, roam["backend_id"],
                                                   roam["preset_id"], roam["max_history_images"])
                    self.events.publish("roam_settings")
                if previous_backend != saved:
                    roam = await asyncio.to_thread(self.roam.invalidate)
                state = await asyncio.to_thread(self.storage.ensure_roam, roam["epoch"], None, 0)
                if state["paused"]:
                    # A new epoch isolates old failures, retaining all options and queued work.
                    await asyncio.to_thread(self.roam.save, roam["prefetch_count"], roam["backend_id"],
                                            roam["preset_id"], roam["max_history_images"])
                    # Publish last: the bounded event stream must retain the recovery signal.
                    self.events.publish("roam_settings")
        return public_backend(saved)

    async def check_backend(self, identifier, payload):
        return await self.tasks.connections.check_connection(await self.connection_draft(identifier, payload))

    async def delete_backend(self, identifier, payload):
        if not isinstance(identifier, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", identifier):
            raise ValidationError("后端 ID 只能包含字母、数字、下划线和横线。")
        async with self._roam_lock:
            document = await asyncio.to_thread(self.roam.get)
            backends = await asyncio.to_thread(self.storage.backends)
            active_id = document["backend_id"] or (backends[0]["id"] if backends else "")
            if not await asyncio.to_thread(self.storage.delete_backend, identifier):
                raise NotFoundError("后端配置已不存在。")
            roam_affected = active_id == identifier or document["backend_id"] == identifier
            if roam_affected:
                await asyncio.to_thread(self.roam.invalidate)
        self.events.publish("backends")
        if roam_affected:
            self.events.publish("roam_settings")
        return {"deleted": True, "id": identifier}

    async def models(self, identifier, payload):
        return await self.tasks.connections.models(await self.connection_draft(identifier, payload))

    async def workflow_template(self, identifier, payload):
        if 'recipe' in payload:
            from .setup.local_generation import RECIPES
            recipe = RECIPES.get(payload['recipe']) if isinstance(payload['recipe'], str) else None
            if recipe is None or payload.get('kind', 'comfyui') != 'comfyui':
                raise ValidationError('请选择有效的 ComfyUI 推荐工作流。')
            result = recipe.connection(payload.get('base_url', ''))
            return public_backend(result)
        result = await self.tasks.connections.template(await self.connection_draft(identifier, payload))
        return public_backend(result)

    async def list_jobs(self):
        return await asyncio.to_thread(self.storage.jobs)

    async def job_page(self, page):
        if not isinstance(page, str) or not re.fullmatch(r"[0-9]+", page):
            raise ValidationError("页码必须是正整数。")
        digits = page.lstrip("0")
        if not digits or len(digits) > 16 or int(digits) > 2**53 - 1:
            raise ValidationError("页码必须是 1 至 9007199254740991 的整数。")
        return await asyncio.to_thread(self.storage.job_page, int(digits))

    async def submit_job(self, payload):
        async with self._generation_lock:
            return await self._submit_job(payload)

    async def _submit_job(self, payload):
        if self.update_installing:
            raise ConflictError('Pictide is updating; generation is temporarily paused.')
        backend_id = payload.get("backend_id", "")
        backend = await asyncio.to_thread(self.storage.backend, backend_id) if isinstance(backend_id, str) else None
        if "repetitions" in payload or "candidate" in payload or (backend and backend.get("prompt_type") == "natural_language"):
            result = await self._submit_generation_plan(payload)
        else:
            fields = generation_fields(payload)
            count = generation_count(payload.get("count", 1))
            backend = await asyncio.to_thread(self.storage.backend, fields["backend_id"])
            if backend is None:
                raise ValidationError("生图后端不存在，请先保存后端配置。")
            validate_generation_options(backend, fields)
            jobs = await self.tasks.database(self.storage.create_jobs, fields, count)
            result = {"job": jobs[0], "jobs": jobs, "next_seed": -1 if fields["seed"] == -1 else (fields["seed"] + count) % 2**53,
                      "candidate_result": None, "next_candidate": None}
        self.tasks.wake.set()
        self.events.publish("jobs")
        await self.clean_history()
        return result

    async def _submit_generation_plan(self, payload):
        count = generation_count(payload.get("count", 1))
        repetitions = payload.get("repetitions", 1)
        if type(repetitions) is not int or not 1 <= repetitions <= 10:
            raise ValidationError("生成次数必须是 1 至 10 的整数。")
        candidate = validate_options(payload["candidate"]) if "candidate" in payload else None
        fields = generation_fields({**payload, **({"positive": "pending candidate", "negative": ""} if candidate else {})})
        digest = hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()
        previous = await asyncio.to_thread(self.storage.generation_plan, fields["request_id"], digest)
        if previous is not None:
            return previous
        backend = await asyncio.to_thread(self.storage.backend, fields["backend_id"])
        if backend is None:
            raise ValidationError("生图后端不存在，请先保存后端配置。")
        validated = self.tasks.connections.validate(backend)
        # Request-level options must be valid before any external text preparation.
        validate_generation_options(validated, {**fields, 'negative': ''})
        natural = backend.get("prompt_type") == "natural_language"
        if natural:
            llm_revision = (await asyncio.to_thread(self.prompting.store.settings, backend.get('llm_id', 'legacy-prompt-api')))['revision']
            pending = sum(j['status'] in ('queued', 'submitting', 'running') for j in await self.list_jobs())
            if pending + count * repetitions > 100:
                raise ValidationError('The image queue is full. Wait before preparing more prompts.')
        saved = await asyncio.to_thread(self.prompting.store.get, "batch-" + fields["request_id"], digest) if natural else None
        if saved:
            from .prompt_preparation import fingerprint
            if saved["document"]["backend"] != fingerprint(backend):
                raise ConflictError("Image API changed. Submit a new generation request.")
            rounds, next_candidate = saved["document"]["rounds"], saved["document"]["next_candidate"]
        else:
            if candidate:
                rounds, next_candidate = await asyncio.to_thread(self.candidates.prepare_rounds, candidate, repetitions)
            else:
                rounds = [{"positive": fields["positive"], "negative": fields["negative"]}] * repetitions
                next_candidate = None
            if natural:
                from .prompt_preparation import fingerprint
                await asyncio.to_thread(self.prompting.store.reserve, "batch-" + fields["request_id"], digest,
                                        {"backend": fingerprint(backend), "rounds": rounds, "next_candidate": next_candidate})
        plans = []
        previous_prompt = None
        for round_index, source in enumerate(rounds):
            round_result = source
            if natural:
                rendered = await self.prompting.prepare("generate-" + fields["request_id"] + "-" + str(round_index),
                    backend, source, mode="along" if candidate and candidate.get("mode") == "sequence" else "random",
                    previous=previous_prompt, preview_id=payload.get("preparation_id") if not candidate else None)
                round_result = dict(source, **{k: rendered[k] for k in ("positive", "negative")})
                previous_prompt = dict(source, rendered=rendered)
            validate_generation_options(validated, {**fields, **round_result})
            if round_result["negative"] and not validated.get("bindings", {}).get("negative"):
                raise ValidationError("当前后端未绑定负向输入，请清空负向提示词或配置负向绑定。")
            for _ in range(count):
                index = len(plans)
                plan = {**fields, "positive": round_result["positive"], "negative": round_result["negative"],
                        "request_id": fields["request_id"] if index == 0 else "round-" + uuid.uuid4().hex,
                        "seed": -1 if fields["seed"] == -1 else (fields["seed"] + index) % 2**53}
                prepared = generation_fields(plan)
                if natural:
                    prepared["prompt_snapshot"] = {k: source[k] for k in ("positive", "negative")}
                plans.append(prepared)
        context = {"next_seed": -1 if fields["seed"] == -1 else (fields["seed"] + len(plans)) % 2**53,
                   "candidate_result": dict(rounds[-1], **({"rendered": rendered} if natural else {})) if candidate else None,
                   "rendered": rendered if natural else None, "next_candidate": next_candidate}
        async with self._roam_lock:
            if natural and (await asyncio.to_thread(self.prompting.store.settings, backend.get('llm_id', 'legacy-prompt-api')))['revision'] != llm_revision:
                raise ConflictError('LLM settings changed. Submit a new generation request.')
            result = await self.tasks.database(self.storage.commit_generation_plan, fields["request_id"], digest, plans, context, backend)
        if natural:
            # The atomic batch now owns replay and the exact submitted prompts.
            await asyncio.to_thread(self.prompting.store.remove, ["batch-" + fields["request_id"]])
        return result

    async def cancel_pending_jobs(self, payload):
        if payload:
            raise ValidationError("批量取消请求不接受额外参数，仅取消生成页待执行任务。")
        return {"cancelled_count": await self.tasks.cancel_pending()}

    async def cancel_job(self, identifier):
        job = await self.tasks.cancel(identifier)
        if not job:
            raise NotFoundError()
        return {"job": job}

    async def artifacts(self, liked=False, limit=200, before=None, source="all", around=None, tags=()):
        if type(limit) is not int or not 1 <= limit <= 200:
            raise ValidationError("分页数量必须在 1 至 200 之间。")
        if tags and not liked:
            raise ValidationError("标签筛选仅用于喜欢图片。")
        await self.clean_history()
        return await asyncio.to_thread(self.storage.artifact_page, liked, limit, before, source, around, tuple(dict.fromkeys(tags)))

    async def recent_unlikes(self, limit=100, before=None):
        if type(limit) is not int or not 1 <= limit <= 200:
            raise ValidationError("分页数量必须在 1 至 200 之间。")
        await self.clean_history()
        return await asyncio.to_thread(self.storage.recent_unlikes_page, limit, before)

    async def preference_score(self, identifier):
        artifact = await asyncio.to_thread(self.storage.artifact, identifier)
        if artifact is None:
            raise NotFoundError()
        snapshot = await asyncio.to_thread(self.storage.roam_snapshot, artifact["job_id"])
        cached, error = await self._image_scores([{"artifact": artifact, "snapshot": snapshot}])
        row = cached["scores"].get(identifier)
        result = dict(status="missing_snapshot", score=None, love_score=None,
                      score_min=cached["score_min"], score_max=cached["score_max"],
                      state_revision=None, feature_version=None, reason="缺少完整生成快照，暂无法评分。")
        if row is None:
            return dict(result, status="unavailable", reason=error) if error else result
        value, minimum, maximum = row["score"], cached["score_min"], cached["score_max"]
        relative = 100 * ((value - minimum) / (maximum - minimum)) if minimum is not None and maximum is not None and maximum > minimum else None
        return dict(result, status="scored", score=value, love_score=relative,
                    state_revision=row["state_revision"], feature_version=row["feature_version"], reason=None)

    async def _image_scores(self, items, refresh=False):
        status = await asyncio.to_thread(self.recommendation.status)
        identifiers = [item["artifact"]["id"] for item in items]
        cached = await asyncio.to_thread(self.storage.image_score_cache, identifiers, status.feature_version, status.policy_version)
        unique, representative = {}, {}
        for item in items:
            identifier = item["artifact"]["id"]
            if not refresh and identifier in cached["scores"]:
                continue
            candidate = self._image_score_candidate(item["artifact"], item["snapshot"])
            if candidate is not None:
                key = (candidate.positive, candidate.negative, candidate.terms)
                canonical = unique.setdefault(key, candidate)
                representative[identifier] = canonical.candidate_id
        error = None
        if unique:
            reset = await asyncio.to_thread(self.recommendation_store.get_reset_state, "local")
            request = ScoreRequest(uuid.uuid4().hex, "local", 0, tuple(unique.values()), strategy="mean")
            try:
                scored = await asyncio.to_thread(self.recommendation.score, request)
                by_id = {row.candidate_id: row.mean_score for row in scored.scores}
                records = [dict(artifact_id=identifier, score=by_id[canonical], feature_version=scored.feature_version,
                                policy_version=scored.policy_version, state_revision=scored.state_revision)
                           for identifier, canonical in representative.items()]
                refreshed_at = datetime.now(timezone.utc).isoformat() if refresh else None
                await asyncio.to_thread(self.storage.save_image_scores, records, reset.revision, refreshed_at)
                cached = await asyncio.to_thread(self.storage.image_score_cache, identifiers, scored.feature_version, scored.policy_version)
            except (RuntimeError, OSError, ValueError):
                error = "评分更新失败，已保留现有缓存。" if cached["scores"] else "推荐服务暂不可用，请检查模型和学习状态。"
        return cached, error

    @staticmethod
    def _image_score_candidate(artifact, snapshot):
        if not isinstance(snapshot, dict):
            return None
        try:
            terms = tuple(ScoreTerm(term["text"], term.get("channel", "positive")) for term in snapshot["terms"])
            if not terms or any(not isinstance(t.text, str) or not t.text.strip().strip(",").strip()
                                or t.channel not in ("positive", "negative") for t in terms):
                return None
            for channel in ("positive", "negative"):
                actual = artifact[channel]
                joined = ", ".join(t.text.strip().strip(",").strip() for t in terms if t.channel == channel)
                if snapshot.get("rendered", snapshot).get(channel) != actual or unicodedata.normalize("NFC", snapshot[channel]) != unicodedata.normalize("NFC", joined):
                    return None
            return ScoreCandidate(artifact["id"], snapshot["positive"], snapshot["negative"], terms)
        except (KeyError, TypeError, AttributeError):
            return None

    async def liked_ranked(self, tags=(), refresh=False):
        await self.clean_history()
        data = await asyncio.to_thread(self.storage.liked_scoring_inputs, tuple(dict.fromkeys(tags)))
        cached, error = await self._image_scores(data["items"], refresh)
        scores = cached["scores"]
        artifacts = [item["artifact"] for item in data["items"]]
        # Storage already orders equal scores by creation time and ID.
        artifacts.sort(key=lambda item: (item["id"] in scores, scores.get(item["id"], {}).get("score", 0)), reverse=True)
        return dict(artifacts=artifacts, revision=data["revision"],
                    state_revision=max((row["state_revision"] for row in scores.values()), default=None),
                    score_min=cached["score_min"], score_max=cached["score_max"],
                    scoring_available=error is None, error=error, refreshed_at=cached["refreshed_at"])

    async def liked_tags(self):
        return {"tags": await asyncio.to_thread(self.storage.liked_tags),
                "revision": await asyncio.to_thread(self.storage.artifact_revision)}

    async def liked_image(self, identifier):
        artifact = await asyncio.to_thread(self.storage.artifact, identifier)
        if not artifact or artifact['feedback'] != 1:
            raise ValidationError('只能导出当前喜欢的图片，请刷新后重新选择。')
        return await self.image(identifier)

    async def export_liked(self, payload):
        identifiers = payload.get('ids')
        if (set(payload) != {'ids'} or not isinstance(identifiers, list) or not 1 <= len(identifiers) <= 1000
                or any(not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,80}', value) for value in identifiers)):
            raise ValidationError('请选择 1–1000 张喜欢的图片。')
        images = [(identifier, await self.liked_image(identifier)) for identifier in dict.fromkeys(identifiers)]
        from .store.exports import export_images
        pending = asyncio.create_task(asyncio.to_thread(export_images, self.paths, images))
        try:
            return await asyncio.shield(pending)
        except asyncio.CancelledError:
            target = await pending
            target.unlink(missing_ok=True)
            raise
        except OSError as error:
            raise ValidationError('图片文件读取失败，请刷新后重新选择。') from error

    async def start_roam(self, payload):
        identifier = payload.get('artifact_id')
        if set(payload) != {'artifact_id'} or not isinstance(identifier, str) or not 1 <= len(identifier) <= 100:
            raise ValidationError('Specify a liked image artifact_id to start Roam.')
        if self.update_installing:
            raise ConflictError('Pictide is updating; generation is temporarily paused.')
        # Resolve the original before committing the new cursor; no file copy or generation.
        artifact = await asyncio.to_thread(self.storage.artifact, identifier)
        if not artifact or artifact['feedback'] != 1:
            raise NotFoundError('Choose an existing liked image to start Roam.')
        await self.image(identifier)
        async with self._roam_lock:
            result = await self.tasks.database(self.roam.start, identifier)
            preparation = self._roam_preparation
            self._roam_preparation = None
            if preparation and not preparation.done():
                preparation.cancel()
                await asyncio.gather(preparation, return_exceptions=True)
        self.events.publish('roam_settings')
        self.events.publish('artifacts')
        return result

    async def roam_view(self, payload=None):
        if payload is not None:
            await self.tasks.database(self.storage.roam_view, payload)
        await self.clean_history()
        return await asyncio.to_thread(self.storage.roam_view)

    async def clear_generated(self, identifier, payload):
        if payload:
            raise ValidationError("清理图片请求不接受额外参数。")
        # Use the task storage boundary so cancellation drains the durable write.
        try:
            result = await self.tasks.database(self.storage.clear_generated, identifier)
        finally:
            # A disconnected request may still have committed its tombstones.
            self.events.publish("artifacts")
        stats = await self.cleanup.remove_pending()
        return dict(result, revision=await asyncio.to_thread(self.storage.artifact_revision),
                    pending_files=stats["pending"])

    async def feedback(self, identifier, payload):
        if "value" not in payload:
            raise ValidationError("缺少反馈状态 value。")
        value = feedback_value(payload["value"])
        try:
            artifact = await self.tasks.database(self.storage.rate, identifier, value)
        except ValidationError:
            if not await asyncio.to_thread(self.storage.artifact, identifier):
                raise NotFoundError("图片已清理或不存在。") from None
            raise
        if not artifact:
            raise NotFoundError("图片已清理或不存在。")
        revision = await asyncio.to_thread(self.storage.artifact_revision)
        self.events.publish("feedback")
        self._request_learning()
        return {"artifact": artifact, "artifact_revision": revision}

    async def general_settings(self, payload=None):
        if payload is None:
            return await asyncio.to_thread(self.general.get)
        document = await asyncio.to_thread(self.general.save, payload)
        self.events.publish("general_settings")
        return document

    async def history_settings(self, payload=None):
        if payload is not None:
            if "unliked_retention_days" not in payload:
                raise ValidationError("请填写历史图片保留天数。")
            document = await asyncio.to_thread(self.history.save, payload["unliked_retention_days"])
            cleanup = await self.clean_history(force=True)
            self.events.publish("settings")
        else:
            document = await asyncio.to_thread(self.history.get)
            cleanup = dict(self.cleanup.stats)
        counts = await asyncio.to_thread(self.storage.cleanup_counts)
        return dict(document, cleanup={**cleanup, **counts},
                    artifact_revision=await asyncio.to_thread(self.storage.artifact_revision))

    async def _normalized_roam_anchors(self, document, changes=None):
        changes = changes or {}
        presets = (await asyncio.to_thread(self.candidates.list_presets))["presets"]
        identifiers = [item["id"] for item in presets]
        preset_id = document["preset_id"] or (identifiers[0] if identifiers else "")
        # A deleted explicit preset remains invalid for generation, but must not prevent startup.
        if preset_id not in identifiers:
            preset_id = ""
        fields = ("pinned_positive", "excluded_positive", "pinned_types")
        anchors = await asyncio.to_thread(
            self.candidates.normalize_roam_anchors, preset_id,
            changes.get("pinned_positive", document["pinned_positive"]),
            changes.get("excluded_positive", document["excluded_positive"]),
            changes.get("pinned_types", document.get("pinned_types", [])),
            strict_types="pinned_types" in changes,
        )
        return anchors | {'pinned_canvas': changes.get('pinned_canvas', document.get('pinned_canvas'))}

    async def _refresh_roam_anchors(self):
        document = await asyncio.to_thread(self.roam.get)
        anchors = await self._normalized_roam_anchors(document)
        updated = await asyncio.to_thread(self.roam.save_options, anchors=anchors)
        if document["epoch"] != updated["epoch"]:
            self.events.publish("roam_settings")
        return updated

    async def roam_settings(self, payload=None):
        recommendation = recommendation_options(payload or {})
        relaxation = relaxation_options(payload or {})
        if payload is not None:
            from .store.roam_settings import display_options
            for key in ("playback_style", "scroll_speed"):
                if key in payload and payload[key] is None:
                    raise ValidationError(f"{key} must be a string.")
            display_options(payload.get("playback_style"), payload.get("scroll_speed"))
        if payload is not None and 'use_canvas_pool' in payload and type(payload['use_canvas_pool']) is not bool:
            raise ValidationError('use_canvas_pool must be a boolean.')
        for key in ("pinned_positive", "excluded_positive", "pinned_types"):
            if payload is not None and key in payload and (not isinstance(payload[key], list) or any(
                    not isinstance(text, str) or not text.strip() for text in payload[key])):
                raise ValidationError(f"{key} 必须是完整且非空的提示词列表。")
        if payload is not None and "liked_tags_only" in payload and type(payload["liked_tags_only"]) is not bool:
            raise ValidationError("仅从喜欢图片抽取标签须为布尔值。")
        if payload is not None and "playback_interval_seconds" in payload:
            from .store.roam_settings import playback_interval_seconds
            playback_interval_seconds(payload["playback_interval_seconds"])
        if payload is not None and "prompt_mode" in payload:
            from .store.roam_settings import prompt_mode_value
            prompt_mode_value(payload["prompt_mode"])
        if payload is not None and "candidate_count" in payload:
            from .store.roam_settings import candidate_count_value
            candidate_count_value(payload["candidate_count"])
        async with self._roam_lock:
            if payload is not None and 'pinned_canvas' in payload:
                canvas = pinned_canvas_value(payload['pinned_canvas'])
                payload = payload | {'pinned_canvas': canvas}
                if canvas:
                    saved = await asyncio.to_thread(self.roam.get)
                    backends = await asyncio.to_thread(self.storage.backends)
                    identifier = payload.get('backend_id', saved['backend_id']) or (backends[0]['id'] if backends else '')
                    backend = next((item for item in backends if item['id'] == identifier), {})
                    validate_generation_options(backend, canvas)
            if payload is None:
                document = await self._refresh_roam_anchors()
            elif payload and set(payload) <= {"playback_interval_seconds", "playback_style", "scroll_speed", "liked_tags_only", "prompt_mode", "candidate_count", "recommendation_strength", "strong_candidate_multiplier", "relax_enabled", "relax_min_anchors", "relax_pool_target", "max_tags_limit", "pinned_positive", "excluded_positive", "pinned_types", "use_canvas_pool", "pinned_canvas"}:
                previous = await asyncio.to_thread(self.roam.get)
                anchors = await self._normalized_roam_anchors(previous, payload)
                document = await asyncio.to_thread(self.roam.save_options, payload.get("liked_tags_only"),
                                                   payload.get("playback_interval_seconds"), payload.get("prompt_mode"), payload.get("candidate_count"), recommendation, anchors, payload.get("use_canvas_pool"), payload.get("playback_style"), payload.get("scroll_speed"), relaxation=relaxation)
                self.events.publish("roam_settings")
            else:
                if "prefetch_count" not in payload:
                    raise ValidationError("请填写漫游预取数量。")
                count = prefetch_count(payload["prefetch_count"])
                try:
                    previous = await asyncio.to_thread(self.roam.get)
                except ValidationError:
                    previous = self.roam.defaults()  # Saving can repair a damaged settings file.
                backend_id = selection(payload.get("backend_id", previous["backend_id"]), "生图后端")
                preset_id = selection(payload.get("preset_id", previous["preset_id"]), "候选预设")
                max_history = max_history_images(payload.get("max_history_images", previous["max_history_images"]))
                backends = await asyncio.to_thread(self.storage.backends)
                first_backend = backends[0]["id"] if backends else ""
                if (backend_id or first_backend) != (previous["backend_id"] or first_backend):
                    selected_backend = next((item for item in backends if item["id"] == (backend_id or first_backend)), None)
                    if selected_backend and backend_capabilities(selected_backend)["cloud"]:
                        count = 0
                # Disabling must work even when a previously selected resource was deleted.
                if count:
                    if backend_id and not await asyncio.to_thread(self.storage.backend, backend_id):
                        raise ValidationError("漫游生图后端不存在，请重新选择。")
                    if preset_id and preset_id not in {item["id"] for item in (await asyncio.to_thread(self.candidates.list_presets))["presets"]}:
                        raise ValidationError("漫游候选预设不存在，请重新选择。")
                anchors = await self._normalized_roam_anchors(previous | {"preset_id": preset_id}, payload)
                document = await asyncio.to_thread(self.roam.save, count, backend_id, preset_id, max_history,
                                                   payload.get("playback_interval_seconds"), payload.get("liked_tags_only"), payload.get("prompt_mode"), payload.get("candidate_count"), recommendation, anchors, payload.get("use_canvas_pool"), payload.get("playback_style"), payload.get("scroll_speed"), relaxation=relaxation)
                saved_state = await asyncio.to_thread(self.storage.ensure_roam, document["epoch"], None, 0)
                if saved_state["paused"]:
                    # A full save is an explicit retry even when unchanged options retain the epoch.
                    document = await asyncio.to_thread(self.roam.save, document["prefetch_count"], document["backend_id"],
                                                       document["preset_id"], document["max_history_images"])
                if document["epoch"] != previous["epoch"]:
                    await self.clean_history(force=True, roam_only=True)
                self.events.publish("roam_settings")
            state = await asyncio.to_thread(self.storage.ensure_roam, document["epoch"], None, 0)
            return {key: document[key] for key in ("prefetch_count", "max_history_images", "backend_id", "preset_id", "playback_interval_seconds", "playback_style", "scroll_speed", "liked_tags_only", "prompt_mode", "candidate_count", "recommendation_strength", "strong_candidate_multiplier", "relax_enabled", "relax_min_anchors", "relax_pool_target", "max_tags_limit", "pinned_positive", "excluded_positive", "pinned_types", "preset_base_positive", "use_canvas_pool", "pinned_canvas")} | {
                "artifact_revision": await asyncio.to_thread(self.storage.artifact_revision),
                "paused": state["paused"], "preference_learning": await self._learning_available(),
                **({"error": state["error"]} if state.get("error") else {})}

    async def _roam_options(self, document):
        backends = await asyncio.to_thread(self.storage.backends)
        backend_id = document["backend_id"] or (backends[0]["id"] if backends else "")
        if not backend_id or not any(item["id"] == backend_id for item in backends):
            raise ValidationError("请在漫游设置中选择可用的生图后端。")
        presets = (await asyncio.to_thread(self.candidates.list_presets))["presets"]
        identifiers = [item["id"] for item in presets]
        preset_id = document["preset_id"] or (identifiers[0] if identifiers else "")
        if not preset_id or preset_id not in identifiers:
            raise ValidationError("请在漫游设置中选择可用的候选预设。")
        return backend_id, preset_id

    def _roam_candidate(self, context):
        # Candidate generation remains entirely owned by the candidate module.
        mode = context.get("prompt_mode", "random")
        previous = self.storage.roam_prompt_reference(context["epoch"], context.get("anchor_id")) if mode != "random" else None
        strong = context.get("recommendation_strength", "standard") == "strong"
        strategy = "mean" if strong else "thompson"
        count = context.get("candidate_count", 10) * (context.get("strong_candidate_multiplier", 2) if strong else 1)
        constraints = {"count": count, "prompt_mode": mode, "previous_candidate": previous,
                       "pinned_positive": context.get("pinned_positive", []),
                       "excluded_positive": context.get("excluded_positive", []),
                       "pinned_types": context.get("pinned_types", []),
                       "relax_enabled": context.get("relax_enabled", True),
                       "relax_min_anchors": context.get("relax_min_anchors", 4),
                       "relax_pool_target": context.get("relax_pool_target", 60),
                       "max_tags_limit": context.get("max_tags_limit", 45)}
        if context.get("liked_tags_only"):
            prompts = self.storage.liked_positive_prompts()
            allowed = self.candidates.resolve_tag_pool(prompts)
            if not allowed:
                return None, None
            constraints["allowed_positive_tags"] = allowed
        pool = self.candidates.provider.generate({"preset_id": context["preset_id"], "mode": "random_each_run"}, constraints)
        if not pool:
            raise ValidationError("候选模块未提供合法提示词组合。")
        self._request_learning()
        status = self.recommendation.status()
        chosen, scored = pool[0], None
        score_reset_revision = self.recommendation_store.get_reset_state("local").revision if self.recommendation_store else 0
        if status.available and not self._recommendation_error:
            request_id = uuid.uuid4().hex
            request = ScoreRequest(request_id, "local", int(request_id[:16], 16), tuple(
                ScoreCandidate(item.id, item.positive, item.negative,
                               tuple(ScoreTerm(term.text, term.channel) for term in item.terms))
                for item in pool), strategy=strategy)
            try:
                scored = self.recommendation.score(request)
            except (RuntimeError, OSError):
                self._recommendation_error = "推荐评分暂不可用，本次沿用默认候选。"
            if scored is not None:
                values = {item.candidate_id: item.score for item in scored.scores}
                if (len(values) != len(pool) or len(scored.scores) != len(pool)
                        or set(values) != {item.id for item in pool}
                        or not all(type(value) in (int, float) and math.isfinite(value) for value in values.values())):
                    raise ValidationError("推荐服务必须为每个候选组合返回有效评分。")
                chosen = max(pool, key=lambda item: values[item.id])
        snapshot = {"candidate_id": chosen.id, "preset_id": context["preset_id"], "policy": type(self.recommendation).__name__,
                    "positive": chosen.positive, "negative": chosen.negative, "features": list(chosen.features),
                    "feature_version": status.feature_version, "policy_version": status.policy_version,
                    "state_revision": scored.state_revision if scored is not None else None,
                    "scoring_strategy": strategy if scored is not None else None,
                    "mean_score": next((item.mean_score for item in scored.scores if item.candidate_id == chosen.id), None) if scored else None,
                    "score_reset_revision": score_reset_revision,
                    "score": next((item.score for item in scored.scores if item.candidate_id == chosen.id), None) if scored else None,
                    "terms": [{"source_id": term.source_id, "id": term.id, "text": term.text,
                               "categories": list(term.categories), "channel": term.channel,
                               "content_revision": term.content_revision} for term in chosen.terms]}
        return chosen, snapshot

    async def ensure_roam(self, payload):
        if self.update_installing:
            raise ConflictError('Pictide is updating; generation is temporarily paused.')
        anchor = payload.get("anchor_id")
        demand = payload.get("demand", False)
        if type(demand) is not bool:
            raise ValidationError("漫游 demand 须为布尔值。")
        if anchor is not None and (not isinstance(anchor, str) or not anchor or len(anchor) > 100):
            raise ValidationError("漫游 anchor_id 须为图片 ID 或 null。")
        async with self._roam_lock:
            document = await asyncio.to_thread(self.roam.get)
            count = document["prefetch_count"]
            enabled = bool(count) or demand
            target = (count + (anchor is None) if count else 1) if enabled else 0
            base = {"enabled": enabled, "prefetch_count": count, "target": target, "waiting_for_liked_tags": False,
                    "preference_learning": await self._learning_available()}
            if enabled:
                await self.clean_history()
            state = await asyncio.to_thread(self.storage.ensure_roam, document["epoch"], anchor if enabled else None, target)
            if self._roam_preparation and not self._roam_preparation.done():
                return base | state | {"preparing_prompt": True}
            if not enabled or not roam_can_enqueue(state, target):
                return base | state
            try:
                backend_id, preset_id = await self._roam_options(document)
                base.update(backend_id=backend_id, preset_id=preset_id)
                context = {"kind": "roam", "anchor_id": anchor, "prefetch_count": count,
                           "backend_id": backend_id, "preset_id": preset_id, "epoch": document["epoch"],
                           "liked_tags_only": document["liked_tags_only"], "prompt_mode": document["prompt_mode"],
                           "candidate_count": document["candidate_count"],
                           "pinned_positive": document["pinned_positive"], "excluded_positive": document["excluded_positive"],
                           "pinned_types": document.get("pinned_types", []),
                           "recommendation_strength": document["recommendation_strength"],
                           "strong_candidate_multiplier": document["strong_candidate_multiplier"],
                           "relax_enabled": document["relax_enabled"],
                           "relax_min_anchors": document["relax_min_anchors"],
                           "relax_pool_target": document["relax_pool_target"],
                           "max_tags_limit": document["max_tags_limit"]}
                chosen, snapshot = await asyncio.to_thread(self._roam_candidate, context)
                if chosen is None:
                    return base | state | {"waiting_for_liked_tags": True}
                base["preference_learning"] = await self._learning_available()
                if self._recommendation_error:
                    base["recommendation_error"] = self._recommendation_error
                backend = await asyncio.to_thread(self.storage.backend, backend_id)
                if backend is None:
                    raise ValidationError("生图后端不存在，请先保存后端配置。")
                if backend.get("prompt_type") == "natural_language":
                    previous = await asyncio.to_thread(self.storage.roam_prompt_reference, document["epoch"], anchor)
                    self._roam_preparation = asyncio.create_task(
                        self._prepare_roam_prompt(context, backend, snapshot, previous, target), name="roam-prompt")
                    return base | state | {"preparing_prompt": True}
                fields = generation_fields({"backend_id": backend_id, "request_id": "roam-" + uuid.uuid4().hex,
                                            "positive": chosen.positive, "negative": chosen.negative, "seed": -1})
                validate_generation_options(backend, fields)
                fields.update(await self._roam_dimensions(backend, document))
                state = await asyncio.to_thread(self.storage.ensure_roam, document["epoch"], anchor, target, fields, snapshot)
            except NotFoundError:
                raise
            except Exception as exc:
                message = str(exc) if isinstance(exc, (ValueError, OSError)) else "漫游生成暂不可用，请在漫游设置中保存后重试。"
                await asyncio.to_thread(self.storage.pause_roam, document["epoch"], message)
                state = await asyncio.to_thread(self.storage.ensure_roam, document["epoch"], anchor, target)
            if state.get("job"):
                self.tasks.wake.set()
                self.events.publish("jobs")
            return base | state

    async def regenerate_roam(self, payload):
        if self.update_installing:
            raise ConflictError('Pictide is updating; generation is temporarily paused.')
        artifact_id = payload.get("artifact_id")
        if not isinstance(artifact_id, str) or not artifact_id.strip() or len(artifact_id) > 100:
            raise ValidationError("漫游 artifact_id 须为有效的图片 ID。")
        async with self._roam_lock:
            document = await asyncio.to_thread(self.roam.get)
            backends = await asyncio.to_thread(self.storage.backends)
            backend_id = document["backend_id"] or (backends[0]["id"] if backends else "")
            backend = await asyncio.to_thread(self.storage.backend, backend_id) if backend_id else None
            if backend is None:
                raise ValidationError("请在漫游设置中选择可用的生图后端。")
            source = await asyncio.to_thread(self.storage.roam_regenerate_source, artifact_id)
            if document.get("pinned_canvas"):
                validate_generation_options(backend, document["pinned_canvas"])
                dimensions = dict(document["pinned_canvas"])
            elif source["width"] is not None and source["height"] is not None:
                candidate_dims = {"width": source["width"], "height": source["height"]}
                try:
                    validate_generation_options(backend, candidate_dims)
                    dimensions = candidate_dims
                except ValidationError:
                    dimensions = await self._roam_dimensions(backend, document)
            else:
                dimensions = await self._roam_dimensions(backend, document)
            fields = generation_fields({
                "backend_id": backend_id,
                "request_id": "roam-regen-" + uuid.uuid4().hex,
                "positive": source["positive"],
                "negative": source["negative"],
                "seed": -1,
            })
            if source["prompt_snapshot"] is not None:
                fields["prompt_snapshot"] = source["prompt_snapshot"]
            fields.update(dimensions)
            validate_generation_options(backend, fields)
            job = await asyncio.to_thread(self.storage.enqueue_roam_job, document["epoch"], fields, source["candidate"], position=source["roam_position"])
        self.tasks.wake.set()
        self.events.publish("jobs")
        return {"job": job}

    async def _prepare_roam_prompt(self, context, backend, snapshot, previous, target):
        """Do network preparation outside the settings lock; check freshness before enqueueing."""
        from .prompt_preparation import fingerprint
        identity = fingerprint({'epoch': context['epoch'], 'previous': (previous or {}).get('job_id'), 'backend': backend})
        preparation_id = 'roam-' + identity
        selection_id = 'selection-' + identity
        try:
            saved = await asyncio.to_thread(self.prompting.store.reserve, selection_id, identity, snapshot)
            snapshot = saved['document']
            rendered = await self.prompting.prepare(preparation_id, backend, snapshot,
                mode=context["prompt_mode"], previous=previous, automatic=True)
            async with self._roam_lock:
                document = await asyncio.to_thread(self.roam.get)
                if document["epoch"] != context["epoch"] or backend != await asyncio.to_thread(self.storage.backend, backend["id"]):
                    return
                fields = generation_fields({"backend_id": backend["id"], "request_id": rendered["preparation_id"] + "-" + uuid.uuid4().hex[:8],
                    "positive": rendered["positive"], "negative": rendered["negative"], "seed": -1})
                fields["prompt_snapshot"] = {k: snapshot[k] for k in ("positive", "negative")}
                validate_generation_options(backend, fields)
                fields.update(await self._roam_dimensions(backend, document))
                state = await asyncio.to_thread(self.storage.ensure_roam, document["epoch"], context["anchor_id"], target,
                                               fields, dict(snapshot, rendered=rendered))
                if state.get('job'):
                    await asyncio.to_thread(self.prompting.store.remove, [selection_id, preparation_id])
                self.tasks.wake.set()
        except asyncio.CancelledError:
            await asyncio.to_thread(self.storage.pause_roam, context['epoch'],
                                    'Prompt preparation was interrupted. Save Roam settings to retry.')
            raise
        except Exception as error:
            message = str(error) if isinstance(error, ValidationError) else "Natural-language prompt preparation failed. Save Roam settings to retry."
            await asyncio.to_thread(self.storage.pause_roam, context["epoch"], message)
        finally:
            self.events.publish("jobs")

    async def image(self, identifier, *, thumbnail=False):
        await self.clean_history()
        path = await self.tasks.cache_image(identifier)
        if path is None:
            raise NotFoundError()
        if thumbnail:
            path = await self.thumbnails.image(identifier, path)
            if path is None:
                raise NotFoundError()
        return path

    async def prompts(self, identifier):
        await self.clean_history()
        artifact = await asyncio.to_thread(self.storage.artifact, identifier)
        if not artifact:
            raise NotFoundError()
        return {key: artifact[key] for key in ("positive", "negative", "source_prompts") if key in artifact}

    async def candidate_library(self, action, payload=None, upload_path=None, filename=None):
        if action == "add":
            result = await asyncio.to_thread(self.candidates.add_library, upload_path, filename)
            self.events.publish("candidate")
            return result
        async with self._roam_lock:
            if action == "delete":
                deleted = await asyncio.to_thread(self.candidates.delete_library,
                                                  (payload or {}).get("filename"))
                result = await asyncio.to_thread(self.candidates.list_libraries)
                self.candidates = await asyncio.to_thread(
                    self.candidates.select_library, result["selected"])
                await self._refresh_roam_anchors()
                self.events.publish("candidate")
                return {**result, **deleted}
            if action == "select":
                name = (payload or {}).get("filename")
                self.candidates = await asyncio.to_thread(self.candidates.select_library, name)
                await self._refresh_roam_anchors()
                self.events.publish("candidate")
                return {"selected": name}
            if action == "list":
                result = await asyncio.to_thread(self.candidates.list_libraries)
                selected = result["selected"]
                path = self.candidates.store.library_path
                current_name = "" if path.name.startswith(".") else path.name
                stamp = self.candidates.libraries.stamp(path)
                if selected != current_name or stamp != self.candidates.library_stamp:
                    self.candidates = await asyncio.to_thread(self.candidates.select_library, selected)
                    await self._refresh_roam_anchors()
                    self.events.publish("candidate")
                return result
        raise NotFoundError()

    async def candidate(self, action, payload=None, identifier=None, query=None):
        data, query = payload or {}, query or {}
        if action == "tags":
            return await asyncio.to_thread(self.candidates.list_tags, query.get("query", ""),
                                          int(query.get("page", 1)), int(query.get("page_size", 15)))
        if action == "relations":
            return await asyncio.to_thread(self.candidates.relations, data.get("anchor"), data.get("terms"))
        if action == "dataset":
            return await asyncio.to_thread(self.candidates.dataset_status)
        if action == "presets":
            return await asyncio.to_thread(self.candidates.list_presets)
        if action == "preset":
            return await asyncio.to_thread(self.candidates.load_preset, identifier)
        if action == "tag_types":
            return await asyncio.to_thread(self.candidates.list_tag_types, query.get("query", ""))
        if action == "resolve_tag_types":
            return await asyncio.to_thread(self.candidates.resolve_tag_types, data.get("tags", []))
        if action in ("save_tag_type", "delete_tag_type"):
            async with self._roam_lock:
                result = (await asyncio.to_thread(self.candidates.save_tag_type, data, identifier) if action == "save_tag_type"
                          else await asyncio.to_thread(self.candidates.delete_tag_type, identifier))
                await self._refresh_roam_anchors()
            self.events.publish("candidate")
            return result
        if action in ("save_preset", "delete_preset"):
            async with self._roam_lock:
                result = (await asyncio.to_thread(self.candidates.save_preset, data) if action == "save_preset"
                          else await asyncio.to_thread(self.candidates.delete_preset, identifier))
                await self._refresh_roam_anchors()
        elif action == "generate":
            result = await asyncio.to_thread(self.candidates.generate, {k: v for k, v in data.items() if k not in ("backend_id", "request_id")})
            if data.get("backend_id"):
                if not isinstance(data["backend_id"], str):
                    raise ValidationError("Image API identifier must be a string.")
                backend = await asyncio.to_thread(self.storage.backend, data["backend_id"])
                if backend is None:
                    raise ValidationError("Image API no longer exists.")
                if backend.get("prompt_type") == "natural_language":
                    rendered = await self.prompting.prepare("preview-" + uuid.uuid4().hex, backend, result)
                    if backend != await asyncio.to_thread(self.storage.backend, data["backend_id"]):
                        raise ConflictError("Image API changed during preview. Try again.")
                    result["rendered"] = rendered
            return result
        else:
            raise NotFoundError()
        self.events.publish("candidate")
        return result

    async def list_workflows(self):
        return {"workflows": await asyncio.to_thread(self.workflows.listing)}

    async def read_workflow(self, identifier):
        record = await asyncio.to_thread(self.workflows.read, identifier)
        if record is None:
            raise NotFoundError()
        return record

    async def save_workflow(self, document):
        result = await asyncio.to_thread(self.workflows.save_as, document)
        self.events.publish("workflows")
        return result

    async def delete_workflow(self, identifier, payload):
        result = await asyncio.to_thread(self.workflows.delete, identifier, payload.get("revision"),
                                         self.storage.detach_workflow)
        self.events.publish("workflows")
        self.events.publish("backends")
        return result
