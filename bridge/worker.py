import asyncio
from concurrent.futures import ThreadPoolExecutor
import os

from temporalio.client import Client
from temporalio.worker import Worker

from .engine import Engine
from .storage import Store
from .workflows import ApplyMigration, QUEUE, make_apply_activity


async def main():
    engine = Engine(Store())
    client = await Client.connect(os.environ["TEMPORAL_ADDRESS"])
    with ThreadPoolExecutor(max_workers=4) as pool:
        worker = Worker(
            client, task_queue=QUEUE, workflows=[ApplyMigration],
            activities=[make_apply_activity(engine)], activity_executor=pool,
        )
        await worker.run()


if __name__ == "__main__":
    asyncio.run(main())
