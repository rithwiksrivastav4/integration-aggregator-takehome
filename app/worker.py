import asyncio
import secrets
import time

from dataclasses import dataclass, field

from app.bao import BaoError


@dataclass
class Job:
    credential: str
    status: str = "pending"
    result: dict | None = field(default=None, repr=False)
    error_code: int = 502
    finished_at: float | None = None


class JobManager:
    def __init__(self, bao):
        self.bao = bao
        self.queue = asyncio.Queue(maxsize=128)
        self.jobs = {}
        self.tasks = []

    async def start(self):
        self.tasks = [
            asyncio.create_task(self.worker())
            for _ in range(4)
        ]
        self.tasks.append(asyncio.create_task(self.cleanup()))

    async def stop(self):
        for task in self.tasks:
            task.cancel()

        await asyncio.gather(
            *self.tasks, return_exceptions=True
        )
        self.jobs.clear()

    def submit(self, credential):
        if self.queue.full() or len(self.jobs) >= 1024:
            raise OverflowError("Request capacity exceeded")

        request_id = secrets.token_urlsafe(24)
        self.jobs[request_id] = Job(credential)

        self.queue.put_nowait(request_id)
        return request_id

    async def worker(self):
        while True:
            request_id = await self.queue.get()
            job = self.jobs[request_id]

            try:
                job.status = "running"

                data = await self.bao.call(
                    "GET", f"oauth2/creds/{job.credential}"
                )

                if not data.get("access_token"):
                    raise BaoError()

                job.result = {
                    "access_token": data["access_token"],
                    "token_type": data.get("type", "Bearer"),
                }

                job.status = "completed"

            except BaoError as error:
                job.error_code = error.status_code
                job.status = "failed"

            except Exception:
                job.status = "failed"

            finally:
                job.finished_at = time.monotonic()
                self.queue.task_done()

    async def cleanup(self):
        while True:
            await asyncio.sleep(5)
            now = time.monotonic()

            expired = [
                request_id
                for request_id, job in self.jobs.items()
                if job.finished_at is not None
                and now - job.finished_at > 30
            ]

            for request_id in expired:
                self.jobs.pop(request_id, None)
