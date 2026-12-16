"""Outbound PC Worker Agent — Polls LAN Cloud 24/24 over HTTPS without opening inbound ports."""
from __future__ import annotations

import asyncio
import logging
import os
import socket
from pathlib import Path
from typing import Any, Optional

import httpx

from agents.skp_learner import ZaloFolderWatcher
from worker.temp_cleaner import clean_whitelisted_temp_dirs
from worker.zalo_pc_listener import ZaloPcListener

logger = logging.getLogger(__name__)


class CloudWorkerAgent:
    """Connects a local Windows PC (MỘC/MAI + 3D Bridges) to LAN Cloud Control Plane.

    - Outbound HTTPS only (works behind corporate firewalls/NAT).
    - No Telegram polling needed -> eliminates 409 Conflict across PC Công ty & PC Ở nhà.
    - Built-in Self-Healing execution loop (up to 3 attempts with error feedback).
    """

    def __init__(
        self,
        orchestrator: Any,
        cloud_url: Optional[str] = None,
        worker_id: Optional[str] = None,
        auth_token: Optional[str] = None,
        poll_interval_sec: float = 6.0,
        heartbeat_interval_sec: float = 30.0,
    ) -> None:
        self.orchestrator = orchestrator
        self.cloud_url = (cloud_url or os.getenv("CLOUD_CONTROL_PLANE_URL", "")).strip().rstrip("/")
        self.worker_id = (
            worker_id
            or os.getenv("MACHINE_NAME", "").strip()
            or socket.gethostname()
        )
        self.auth_token = (auth_token or os.getenv("WORKER_AUTH_TOKEN", "")).strip()
        self.poll_interval_sec = max(2.0, float(os.getenv("WORKER_POLL_INTERVAL_SEC", poll_interval_sec)))
        self.heartbeat_interval_sec = max(10.0, float(os.getenv("WORKER_HEARTBEAT_INTERVAL_SEC", heartbeat_interval_sec)))
        self._stop_event = asyncio.Event()
        self._tasks: list[asyncio.Task] = []
        self._active_job_id: Optional[str] = None
        self._last_autopilot_action: str = "idle"
        self.zalo_pc_listener = ZaloPcListener(cloud_url=self.cloud_url)
        self.zalo_folder_watcher = (
            ZaloFolderWatcher(
                memory=orchestrator.memory,
                bridges=orchestrator.bridges,
                router=orchestrator.router,
                messenger=orchestrator.debate.messenger,
            )
            if (
                hasattr(orchestrator, "memory")
                and hasattr(orchestrator.memory, "list_zalo_archived_files")
                and hasattr(orchestrator, "bridges")
                and hasattr(orchestrator, "router")
                and hasattr(orchestrator, "debate")
            )
            else None
        )

    def is_configured(self) -> bool:
        return bool(self.cloud_url and self.auth_token)

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.auth_token}",
            "Content-Type": "application/json",
        }

    async def collect_capabilities(self) -> dict[str, Any]:
        caps: dict[str, Any] = {"hostname": socket.gethostname()}
        try:
            llm_status = await self.orchestrator.router.get_runtime_status()
            gpu = llm_status.get("gpu", {})
            caps["gpu"] = gpu.get("name", "unknown")
            caps["vram_gb"] = gpu.get("vram_total_gb", 0)
            caps["llm_route"] = llm_status.get("active_route", "cloud")
        except Exception as exc:
            caps["llm_error"] = str(exc)[:120]

        try:
            bridges = await self.orchestrator.bridges.status_all()
            caps["autocad_online"] = bool(bridges.get("autocad", {}).get("ok"))
            caps["sketchup_online"] = bool(bridges.get("sketchup", {}).get("ok"))
            caps["max_online"] = bool(bridges.get("3dsmax", {}).get("ok"))
        except Exception as exc:
            caps["bridges_error"] = str(exc)[:120]

        try:
            if hasattr(self.orchestrator, "memory") and hasattr(self.orchestrator.memory, "list_skp_catalog"):
                items = self.orchestrator.memory.list_skp_catalog(limit=200) or []
                learned_count = sum(
                    1
                    for it in items
                    if isinstance(it, dict) and (it.get("deep_learned") or it.get("status") == "learned")
                )
                recent_projects: list[str] = []
                for it in items:
                    if not isinstance(it, dict):
                        continue
                    pname = str(it.get("project_name") or "").strip()
                    if pname and pname not in recent_projects:
                        recent_projects.append(pname)
                    if len(recent_projects) >= 3:
                        break
                caps["learning_summary"] = {
                    "total_cataloged": len(items),
                    "deep_learned_count": learned_count,
                    "recent_projects": recent_projects,
                }
        except Exception as exc:
            caps["learning_summary_error"] = str(exc)[:120]

        # Surface live MỘC–MAI autonomous background task status to LAN Cloud
        active_bg = "idle"
        try:
            if hasattr(self.orchestrator, "debate") and self.orchestrator.debate.is_running():
                active_bg = "study_debate_100"
            elif hasattr(self.orchestrator, "is_cad_max_running") and self.orchestrator.is_cad_max_running():
                active_bg = "cad_max_deep_learn"
            elif hasattr(self.orchestrator, "is_template_queue_running") and self.orchestrator.is_template_queue_running():
                active_bg = "golden_template_training"
            elif getattr(self.orchestrator, "auto_pilot_enabled", True) is False:
                active_bg = "paused_by_boss"
            elif self._last_autopilot_action not in ("", "idle", "all_done", "paused_by_boss"):
                active_bg = self._last_autopilot_action
        except Exception:
            pass
        caps["autopilot_task"] = active_bg
        return caps

    async def send_heartbeat(self, client: Optional[httpx.AsyncClient] = None) -> bool:
        if not self.is_configured():
            return False
        caps = await self.collect_capabilities()
        payload = {
            "workerId": self.worker_id,
            "displayName": self.worker_id,
            "capabilities": caps,
            "activeJobId": self._active_job_id,
        }
        try:
            if client is not None:
                res = await client.post(f"{self.cloud_url}/api/worker/heartbeat", json=payload, headers=self._headers())
            else:
                async with httpx.AsyncClient(timeout=15.0) as tmp:
                    res = await tmp.post(f"{self.cloud_url}/api/worker/heartbeat", json=payload, headers=self._headers())
            return res.status_code == 200
        except Exception as exc:
            logger.warning("CloudWorker heartbeat error: %s", exc)
            return False

    async def sync_project_index(self, client: Optional[httpx.AsyncClient] = None) -> int:
        """Push lightweight metadata of cataloged local files to Cloud Neon DB."""
        if not self.is_configured():
            return 0
        files_payload: list[dict[str, Any]] = []
        try:
            if hasattr(self.orchestrator.memory, "list_skp_catalog"):
                for item in self.orchestrator.memory.list_skp_catalog(limit=100):
                    fpath = str(item.get("file_path") or item.get("path") or "")
                    if not fpath:
                        continue
                    files_payload.append(
                        {
                            "projectName": str(item.get("project_name") or Path(fpath).parent.name or "Unknown"),
                            "filePath": fpath,
                            "fileType": Path(fpath).suffix.lstrip(".").lower() or "skp",
                            "summary": {
                                "learned": bool(item.get("deep_learned") or item.get("status") == "learned"),
                                "category": item.get("category", ""),
                            },
                            "modifiedAt": item.get("modified_at") or item.get("updated_at") or None,
                        }
                    )
        except Exception as exc:
            logger.warning("CloudWorker index collect error: %s", exc)

        if not files_payload:
            return 0

        try:
            body = {"workerId": self.worker_id, "files": files_payload[:200]}
            if client is not None:
                res = await client.post(f"{self.cloud_url}/api/worker/index-sync", json=body, headers=self._headers())
            else:
                async with httpx.AsyncClient(timeout=20.0) as tmp:
                    res = await tmp.post(f"{self.cloud_url}/api/worker/index-sync", json=body, headers=self._headers())
            if res.status_code == 200:
                return int(res.json().get("syncedCount", len(files_payload)))
        except Exception as exc:
            logger.warning("CloudWorker index-sync error: %s", exc)
        return 0

    @staticmethod
    def _extract_artifact_paths(res: Any) -> list[Path]:
        """Collect existing local media/document file paths from an orchestrator result dict."""
        if not isinstance(res, dict):
            return []
        keys = (
            "png_path",
            "pdf_path",
            "csv_path",
            "blueprint_image",
            "concept_png_path",
            "shop_png_path",
            "shop_pdf_path",
            "bom_csv_path",
        )
        found: list[Path] = []
        seen: set[str] = set()
        for k in keys:
            val = res.get(k)
            if isinstance(val, (str, Path)) and str(val).strip():
                p = Path(str(val).strip())
                if p.is_file() and str(p) not in seen:
                    seen.add(str(p))
                    found.append(p)
        extra = res.get("artifacts")
        if isinstance(extra, list):
            for item in extra:
                if isinstance(item, (str, Path)) and str(item).strip():
                    p = Path(str(item).strip())
                    if p.is_file() and str(p) not in seen:
                        seen.add(str(p))
                        found.append(p)
        return found

    async def send_telegram_artifacts(
        self,
        chat_id: str,
        artifact_paths: list[Path],
        caption: str = "",
        client: Optional[httpx.AsyncClient] = None,
    ) -> list[str]:
        """Send generated PNG/PDF/CSV files directly to Telegram via Maker Bot (with LAN supervisor fallback)."""
        maker_token = (
            os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
            or os.getenv("TELEGRAM_MAKER_BOT_TOKEN", "").strip()
        )
        sup_token = os.getenv("TELEGRAM_SUPERVISOR_BOT_TOKEN", "").strip()
        tokens = [t for t in (maker_token, sup_token) if t]
        target_chat = (chat_id or os.getenv("TELEGRAM_GROUP_CHAT_ID", "")).strip()
        if not tokens or not target_chat or not artifact_paths:
            return []

        sent_names: list[str] = []
        image_exts = {".png", ".jpg", ".jpeg", ".webp"}

        async def _upload_one(http_client: httpx.AsyncClient, path: Path) -> bool:
            is_photo = path.suffix.lower() in image_exts
            method = "sendPhoto" if is_photo else "sendDocument"
            field_name = "photo" if is_photo else "document"
            data = {"chat_id": target_chat}
            if caption:
                data["caption"] = f"{caption[:900]}\n📎 {path.name}"[:1020]
            try:
                raw_bytes = path.read_bytes()
            except Exception as exc:
                logger.warning("Failed to read artifact %s: %s", path.name, exc)
                return False

            for token in tokens:
                url = f"https://api.telegram.org/bot{token}/{method}"
                try:
                    files = {field_name: (path.name, raw_bytes)}
                    resp = await http_client.post(url, data=data, files=files)
                    if resp.status_code == 200:
                        return True
                except Exception as exc:
                    logger.warning("Failed to upload artifact %s to Telegram: %s", path.name, exc)
            return False

        if client is not None:
            for p in artifact_paths:
                if await _upload_one(client, p):
                    sent_names.append(p.name)
        else:
            async with httpx.AsyncClient(timeout=45.0) as tmp:
                for p in artifact_paths:
                    if await _upload_one(tmp, p):
                        sent_names.append(p.name)
        return sent_names

    @staticmethod
    def _is_temp_cleanup_request(job_type: str, prompt: str, title: str) -> bool:
        if job_type == "clean_temp":
            return True
        blob = f"{title} {prompt}".lower()
        return any(
            kw in blob
            for kw in (
                "dọn dẹp file rác",
                "dọn file rác",
                "don dep file rac",
                "don file rac",
                "dọn rác ổ c",
                "don rac o c",
                "xóa file tạm",
                "xoa file tam",
            )
        )

    async def _dispatch_job_once(
        self,
        job_type: str,
        prompt: str,
        job: dict[str, Any],
    ) -> tuple[Any, str]:
        """Route a Cloud job_type to the matching local Orchestrator capability."""
        payload = job.get("payload") or {}
        source = f"cloud_job:{job.get('id')}"
        title = str(job.get("title") or "")

        if self._is_temp_cleanup_request(job_type, prompt, title):
            # Strict hardcoded whitelist: never pass arbitrary LLM paths to cleaner
            res = await asyncio.to_thread(clean_whitelisted_temp_dirs)
            return res, "maker"

        if job_type == "scan_projects" and hasattr(self.orchestrator, "portfolio"):
            target_dir = str(payload.get("directory") or "").strip()
            if not target_dir and hasattr(self.orchestrator, "extract_windows_path"):
                target_dir = self.orchestrator.extract_windows_path(prompt) or ""
            scan_fn = getattr(self.orchestrator.portfolio, "scan_portfolio_directory", None)
            if callable(scan_fn):
                scan_res = scan_fn(target_dir or None)
                synced = await self.sync_project_index()
                if isinstance(scan_res, dict):
                    scan_res = {**scan_res, "synced_index_count": synced}
                    if not scan_res.get("reply") and not scan_res.get("summary"):
                        scan_res["summary"] = (
                            f"Đã quét thư mục dự án trên máy {self.worker_id} và đồng bộ {synced} chỉ mục lên Cloud."
                        )
                return scan_res, "supervisor"

        if job_type == "shop_drawing" and hasattr(self.orchestrator, "prepare_shop_drawing"):
            res = await self.orchestrator.prepare_shop_drawing(prompt)
            return res, "maker"

        if job_type == "build_3d" and hasattr(self.orchestrator, "prepare_nl_3d_blueprint"):
            res = await self.orchestrator.prepare_nl_3d_blueprint(prompt)
            return res, "maker"

        if job_type in ("orchestrator_readonly", "read_summary") and hasattr(
            self.orchestrator, "handle_supervisor_query"
        ):
            res = await self.orchestrator.handle_supervisor_query(prompt)
            return res, "supervisor"

        # Default mutation / general orchestrator execution (skip duplicate local SQLite triage when supported)
        try:
            res = await self.orchestrator.handle_message(prompt, source=source, skip_triage=True)
        except TypeError:
            res = await self.orchestrator.handle_message(prompt, source=source)
        return res, "maker"

    async def execute_job_with_self_healing(
        self,
        job: dict[str, Any],
        max_attempts: int = 3,
    ) -> dict[str, Any]:
        """Run a cloud job via local Orchestrator with bounded Self-Healing retries."""
        job_type = str(job.get("jobType", "orchestrator_mutation"))
        payload = job.get("payload") or {}
        instruction = str(payload.get("instruction") or job.get("title") or "").strip()

        if job_type == "sync_index":
            synced = await self.sync_project_index()
            return {
                "ok": True,
                "summary": f"Đã đồng bộ {synced} chỉ mục file từ máy {self.worker_id} lên Cloud.",
                "result": {"syncedCount": synced},
                "senderRole": "supervisor",
            }

        if job_type == "status_check":
            caps = await self.collect_capabilities()
            return {
                "ok": True,
                "summary": (
                    f"Máy **{self.worker_id}** đang Online.\n"
                    f"• GPU: {caps.get('gpu')} ({caps.get('vram_gb')}GB)\n"
                    f"• AutoCAD: {'🟢' if caps.get('autocad_online') else '🔴'} | "
                    f"SketchUp: {'🟢' if caps.get('sketchup_online') else '🔴'} | "
                    f"3ds Max: {'🟢' if caps.get('max_online') else '🔴'}"
                ),
                "result": caps,
                "senderRole": "supervisor",
            }

        last_error = ""
        for attempt in range(1, max_attempts + 1):
            prompt = instruction
            if attempt > 1 and last_error:
                prompt = (
                    f"{instruction}\n\n"
                    f"[TỰ SỬA LỖI VÒNG {attempt}/{max_attempts}] Lần chạy trước gặp lỗi: {last_error}. "
                    f"Hãy điều chỉnh tham số/cách làm an toàn và thử lại (không xóa/ghi đè file gốc)."
                )
            try:
                res, sender_role = await self._dispatch_job_once(job_type, prompt, job)
                reply = ""
                if isinstance(res, dict):
                    reply = str(res.get("reply") or res.get("summary") or res.get("message") or res)
                    if res.get("ok") is False and res.get("error"):
                        last_error = str(res.get("error"))
                        logger.warning("Self-healing retry %s/%s for job %s: %s", attempt, max_attempts, job.get("id"), last_error)
                        continue
                else:
                    reply = str(res)

                artifacts = self._extract_artifact_paths(res)
                sent_artifacts: list[str] = []
                if artifacts:
                    chat_id = str(job.get("requestedByChatId") or "")
                    sent_artifacts = await self.send_telegram_artifacts(
                        chat_id=chat_id,
                        artifact_paths=artifacts,
                        caption=f"📐 {job.get('title') or job_type} ({self.worker_id})",
                    )
                    if sent_artifacts:
                        reply = f"{reply}\n\n📎 Đã gửi trực tiếp lên Telegram: {', '.join(sent_artifacts)}"

                return {
                    "ok": True,
                    "summary": reply[:2800],
                    "result": {
                        "attempts": attempt,
                        "jobType": job_type,
                        "sent_artifacts": sent_artifacts,
                        "raw": res if isinstance(res, dict) else {"text": reply},
                    },
                    "senderRole": sender_role,
                }
            except Exception as exc:
                last_error = str(exc)
                logger.warning("Job %s attempt %s/%s failed: %s", job.get("id"), attempt, max_attempts, last_error)
                await asyncio.sleep(min(2.0 * attempt, 5.0))

        return {
            "ok": False,
            "errorText": f"Đã tự thử sửa {max_attempts} vòng nhưng vẫn lỗi: {last_error[:800]}",
            "result": {"attempts": max_attempts, "last_error": last_error[:800]},
            "senderRole": "maker",
        }

    async def poll_and_process_once(self, client: Optional[httpx.AsyncClient] = None) -> Optional[dict[str, Any]]:
        if not self.is_configured():
            return None

        req_body = {"workerId": self.worker_id, "displayName": self.worker_id, "leaseSeconds": 300}
        try:
            if client is not None:
                res = await client.post(f"{self.cloud_url}/api/worker/poll", json=req_body, headers=self._headers())
            else:
                async with httpx.AsyncClient(timeout=20.0) as tmp:
                    res = await tmp.post(f"{self.cloud_url}/api/worker/poll", json=req_body, headers=self._headers())
            if res.status_code != 200:
                logger.warning("CloudWorker poll returned HTTP %s", res.status_code)
                return None
            data = res.json()
            job = data.get("job")
            if not job:
                return None
        except Exception as exc:
            logger.warning("CloudWorker poll error: %s", exc)
            return None

        self._active_job_id = str(job["id"])
        try:
            outcome = await self.execute_job_with_self_healing(job)
            complete_body: dict[str, Any] = {
                "workerId": self.worker_id,
                "jobId": job["id"],
                "ok": bool(outcome.get("ok")),
                "senderRole": outcome.get("senderRole") or "maker",
            }
            if outcome.get("summary") is not None:
                complete_body["summary"] = str(outcome["summary"])[:3000]
            if outcome.get("result") is not None:
                complete_body["result"] = outcome["result"]
            if outcome.get("errorText") is not None:
                complete_body["errorText"] = str(outcome["errorText"])[:2000]

            if client is not None:
                comp_res = await client.post(
                    f"{self.cloud_url}/api/worker/complete", json=complete_body, headers=self._headers()
                )
            else:
                async with httpx.AsyncClient(timeout=20.0) as tmp:
                    comp_res = await tmp.post(
                        f"{self.cloud_url}/api/worker/complete", json=complete_body, headers=self._headers()
                    )
            if comp_res.status_code != 200:
                logger.warning(
                    "CloudWorker complete returned HTTP %s for job %s: %s",
                    comp_res.status_code,
                    job["id"],
                    comp_res.text[:300],
                )
            return outcome
        finally:
            self._active_job_id = None

    async def _poll_loop(self) -> None:
        async with httpx.AsyncClient(timeout=25.0) as client:
            await self.send_heartbeat(client)
            await self.sync_project_index(client)
            while not self._stop_event.is_set():
                await self.poll_and_process_once(client)
                try:
                    await asyncio.wait_for(self._stop_event.wait(), timeout=self.poll_interval_sec)
                except asyncio.TimeoutError:
                    pass

    async def _heartbeat_loop(self) -> None:
        async with httpx.AsyncClient(timeout=15.0) as client:
            while not self._stop_event.is_set():
                try:
                    await asyncio.wait_for(self._stop_event.wait(), timeout=self.heartbeat_interval_sec)
                except asyncio.TimeoutError:
                    await self.send_heartbeat(client)

    async def _zalo_pc_loop(self) -> None:
        if not self.zalo_pc_listener.is_ready():
            logger.info("ZaloPcListener skipped (ZALO_INGEST_TOKEN unset or disabled).")
            return
        logger.info(
            "Starting ZaloPcListener (STRICT Zalo.exe ONLY | Whitelist=%s)",
            self.zalo_pc_listener.whitelist,
        )
        async with httpx.AsyncClient(timeout=15.0) as client:
            while not self._stop_event.is_set():
                try:
                    await self.zalo_pc_listener.scan_and_forward_once(client)
                except Exception as exc:
                    logger.warning("ZaloPcListener loop error: %s", exc)
                try:
                    await asyncio.wait_for(
                        self._stop_event.wait(),
                        timeout=self.zalo_pc_listener.poll_interval_sec,
                    )
                except asyncio.TimeoutError:
                    pass

    async def _autopilot_watchdog_loop(self) -> None:
        """Run LAN autonomous study/template queue every 60s in RUN_MODE=worker (non-blocking)."""
        enabled = os.getenv("WORKER_AUTOPILOT_ENABLED", "true").strip().lower() in ("1", "true", "yes", "on")
        if not enabled or not hasattr(self.orchestrator, "run_lan_autopilot_tick"):
            return
        await asyncio.sleep(5.0)
        target_chat = os.getenv("TELEGRAM_GROUP_CHAT_ID", "").strip() or None
        while not self._stop_event.is_set():
            try:
                res = await self.orchestrator.run_lan_autopilot_tick(chat_id=target_chat)
                if isinstance(res, dict):
                    self._last_autopilot_action = str(res.get("action") or "idle")
                    if self._last_autopilot_action not in ("busy", "all_done", "paused_by_boss", "idle"):
                        logger.info("Worker Autopilot tick: %s", res)
            except Exception as exc:
                logger.warning("Worker Autopilot watchdog error: %s", exc)
            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=60.0)
            except asyncio.TimeoutError:
                pass

    async def _zalo_folder_loop(self) -> None:
        if self.zalo_folder_watcher is None:
            return
        while not self._stop_event.is_set():
            try:
                await asyncio.to_thread(self.zalo_folder_watcher.archive_new_files)
            except Exception as exc:
                logger.warning("ZaloFolderWatcher loop error: %s", exc)
            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=15.0)
            except asyncio.TimeoutError:
                pass

    async def start(self) -> None:
        if not self.is_configured():
            logger.info("CloudWorkerAgent skipped (CLOUD_CONTROL_PLANE_URL / WORKER_AUTH_TOKEN not set).")
            return
        self._stop_event.clear()
        logger.info("Starting CloudWorkerAgent for %s -> %s", self.worker_id, self.cloud_url)
        self._tasks = [
            asyncio.create_task(self._poll_loop(), name="cloud_worker_poll"),
            asyncio.create_task(self._heartbeat_loop(), name="cloud_worker_heartbeat"),
            asyncio.create_task(self._zalo_pc_loop(), name="cloud_worker_zalo_pc"),
            asyncio.create_task(self._autopilot_watchdog_loop(), name="cloud_worker_autopilot"),
            asyncio.create_task(self._zalo_folder_loop(), name="cloud_worker_zalo_folder"),
        ]

    async def stop(self) -> None:
        self._stop_event.set()
        for t in self._tasks:
            t.cancel()
        if self._tasks:
            await asyncio.gather(*self._tasks, return_exceptions=True)
        self._tasks = []
