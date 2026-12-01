"""Bounded, serial model lanes shared by async services.

One worker per lane protects lazy model initialization and limits memory pressure.
Database work stays with existing service owners. Cancellation does not release
capacity until the actual worker finishes (threads cannot cancel running models).
"""

import asyncio
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from typing import Callable, TypeVar
from weakref import WeakKeyDictionary

T = TypeVar("T")


class InferenceExecutor:
    def __init__(self, name: str, capacity: int = 4):
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix=name)
        self._capacity = capacity
        self._slots: WeakKeyDictionary = WeakKeyDictionary()

    async def run(self, function: Callable[..., T], *args, **kwargs) -> T:
        loop = asyncio.get_running_loop()
        slots = self._slots.setdefault(loop, asyncio.Semaphore(self._capacity))
        await slots.acquire()
        try:
            future = self._pool.submit(partial(function, *args, **kwargs))
        except BaseException:
            slots.release()
            raise

        def release(_):
            try:
                loop.call_soon_threadsafe(slots.release)
            except RuntimeError:
                pass  # The owning application loop has already shut down.

        future.add_done_callback(release)
        return await asyncio.wrap_future(future, loop=loop)

    def shutdown(self):
        self._pool.shutdown(wait=True, cancel_futures=True)


model_inference = InferenceExecutor("tradox-model")
sentiment_inference = InferenceExecutor("tradox-sentiment")
maintenance_work = InferenceExecutor("tradox-maintenance", capacity=2)
indexing_work = InferenceExecutor("tradox-indexing", capacity=1)
training_work = InferenceExecutor("tradox-training", capacity=1)
market_data_work = InferenceExecutor("tradox-market-data", capacity=4)
