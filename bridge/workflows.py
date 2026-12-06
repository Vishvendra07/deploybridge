from datetime import timedelta

from temporalio import activity, workflow
from temporalio.common import RetryPolicy
from temporalio.exceptions import ApplicationError

from .engine import Conflict

QUEUE = "deploybridge-migrations"


def make_apply_activity(engine):
    @activity.defn(name="deploybridge.apply_batch")
    def apply_batch(tenant: str, run_id: str) -> dict:
        try:
            return engine.apply_batch(tenant, run_id)
        except (Conflict, KeyError) as error:
            raise ApplicationError(str(error), type="migration_conflict", non_retryable=True) from error

    return apply_batch


@workflow.defn(sandboxed=False)
class ApplyMigration:
    @workflow.run
    async def run(self, tenant: str, run_id: str) -> int:
        written = 0
        while True:
            result = await workflow.execute_activity(
                "deploybridge.apply_batch",
                args=[tenant, run_id],
                start_to_close_timeout=timedelta(seconds=45),
                retry_policy=RetryPolicy(maximum_attempts=5),
            )
            written += result["written"]
            if not result["remaining"]:
                return written
