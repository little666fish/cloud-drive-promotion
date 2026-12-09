"""定时调度。

每个时间点是独立 job，改配置后整体重建，避免残留旧计划。
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Callable
from zoneinfo import ZoneInfo

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from .config import Settings

log = logging.getLogger("quark_promo.scheduler")


class PipelineScheduler:
    def __init__(self, settings: Settings, tick: Callable[[], None]) -> None:
        self.settings = settings
        self.tick = tick
        self._tz = self._timezone()
        self._scheduler = BackgroundScheduler(timezone=self._tz, daemon=True)

    # ------------------------------------------------------------ 生命周期

    def start(self) -> None:
        if not self._scheduler.running:
            self._scheduler.start()
        self.reschedule()

    def shutdown(self) -> None:
        if self._scheduler.running:
            self._scheduler.shutdown(wait=False)

    # ------------------------------------------------------------ 计划

    def reschedule(self) -> None:
        self._tz = self._timezone()
        for job in self._scheduler.get_jobs():
            job.remove()
        if not self.settings.get("schedule", "enabled", default=True):
            log.info("调度未启用")
            return
        for index, slot in enumerate(self.settings.schedule_times):
            hour, minute = (int(part) for part in slot.split(":"))
            trigger = CronTrigger(hour=hour, minute=minute, timezone=self._tz)
            self._scheduler.add_job(
                self.tick,
                trigger=trigger,
                id=f"slot-{index}",
                name=f"每日 {slot}",
                replace_existing=True,
                coalesce=True,
                max_instances=1,
                misfire_grace_time=3600,
            )
        log.info("调度已重建：%s", self.settings.schedule_times)

    def _timezone(self) -> ZoneInfo:
        name = self.settings.get("schedule", "timezone", default="Asia/Shanghai")
        try:
            return ZoneInfo(name or "Asia/Shanghai")
        except Exception:
            return ZoneInfo("Asia/Shanghai")

    # ------------------------------------------------------------ 状态

    def next_run(self) -> str | None:
        times = [job.next_run_time for job in self._scheduler.get_jobs() if job.next_run_time]
        if not times:
            return None
        return min(times).strftime("%Y-%m-%d %H:%M:%S")

    def info(self) -> dict:
        jobs = [
            {
                "time": job.name.replace("每日 ", ""),
                "next_run": job.next_run_time.strftime("%Y-%m-%d %H:%M:%S")
                if job.next_run_time
                else None,
            }
            for job in self._scheduler.get_jobs()
        ]
        jobs.sort(key=lambda item: item["time"])
        enabled = bool(self.settings.get("schedule", "enabled", default=True))
        return {
            "running": bool(self._scheduler.running and enabled and jobs),
            "enabled": enabled,
            "next_run": self.next_run(),
            "jobs": jobs,
            "server_time": datetime.now(self._tz).strftime("%Y-%m-%d %H:%M:%S"),
        }
