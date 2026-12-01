"""APScheduler: escalation/auto-close every 2 min, spike scan every 10 min, climate alerts every 30 min."""
import logging

from apscheduler.schedulers.background import BackgroundScheduler

from ..core.db import session_scope
from datetime import UTC

log = logging.getLogger("app.scheduler")


def run_once() -> dict:
    from ..pipeline.workflow import run_escalations
    with session_scope() as db:
        return run_escalations(db)


def spike_scan() -> int:
    from ..pipeline.analytics import scan_spikes
    with session_scope() as db:
        return scan_spikes(db)


def climate_alerts() -> dict:
    from ..climate.alert_engine import run
    with session_scope() as db:
        return run(db)


def _safe(fn):
    def w():
        try:
            log.info("job %s: %s", fn.__name__, fn())
        except Exception:
            log.exception("job %s failed", fn.__name__)
    return w


def start() -> BackgroundScheduler:
    s = BackgroundScheduler(timezone="UTC")
    s.add_job(_safe(run_once), "interval", minutes=2, id="escalation", max_instances=1, coalesce=True)
    s.add_job(_safe(spike_scan), "interval", minutes=10, id="spikes", max_instances=1, coalesce=True)
    from datetime import datetime, timedelta
    s.add_job(_safe(climate_alerts), "interval", minutes=30, id="climate", max_instances=1, coalesce=True,
              next_run_time=datetime.now(UTC) + timedelta(seconds=30))
    s.start()
    return s
