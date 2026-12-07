"""Module 7: APScheduler worker for virtual meter, thermal, forecast/risk, verify, and retrain."""
from __future__ import annotations

import logging

from apscheduler.schedulers.blocking import BlockingScheduler

from api.state_store import STORE

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("gridsentinel.worker")


def job_virtual_meter_and_thermal() -> None:
    logger.info("Running 15-min virtual meter + thermal update across %d DTs", len(STORE.dts))


def job_forecast_and_risk() -> None:
    logger.info("Running 06:00 daily forecast + risk scoring across %d DTs", len(STORE.dts))


def job_verify_workorders() -> None:
    verified = STORE.verify_due_workorders()
    if verified:
        logger.info("Verified %d completed work orders", len(verified))


def job_retrain_models() -> None:
    logger.info("Running nightly LightGBM forecast & DR response-rate retrain")


def start_worker() -> None:
    sched = BlockingScheduler()
    sched.add_job(job_virtual_meter_and_thermal, "interval", minutes=15, id="virtual_thermal")
    sched.add_job(job_forecast_and_risk, "cron", hour=6, minute=0, id="forecast_risk")
    sched.add_job(job_verify_workorders, "interval", hours=1, id="verify_wo")
    sched.add_job(job_retrain_models, "cron", hour=2, minute=0, id="retrain")
    logger.info("GridSentinel APScheduler worker started.")
    sched.start()


if __name__ == "__main__":
    start_worker()
