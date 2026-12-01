"""Isolated concurrency checks; no models, broker calls, or databases."""

import asyncio
import threading
import unittest

from app.core.inference_executor import InferenceExecutor


class InferenceExecutorTests(unittest.IsolatedAsyncioTestCase):
    async def test_slow_model_does_not_block_loop_and_preserves_result(self):
        executor = InferenceExecutor("test-model")
        started = threading.Event()
        finish = threading.Event()

        def model():
            started.set()
            finish.wait(2)
            return {"direction": "UP", "weight": 0.008}

        task = asyncio.create_task(executor.run(model))
        try:
            for _ in range(100):
                if started.is_set():
                    break
                await asyncio.sleep(0.005)
            self.assertTrue(started.is_set())
            # This coroutine progresses while the worker is still waiting.
            self.assertFalse(task.done())
            finish.set()
            self.assertEqual(await task, {"direction": "UP", "weight": 0.008})
        finally:
            finish.set()
            executor.shutdown()

    async def test_cancelled_running_model_keeps_capacity_until_finished(self):
        executor = InferenceExecutor("test-cancel", capacity=1)
        started = threading.Event()
        finish = threading.Event()
        second_started = threading.Event()

        def model():
            started.set()
            finish.wait(2)

        first = asyncio.create_task(executor.run(model))
        try:
            for _ in range(100):
                if started.is_set():
                    break
                await asyncio.sleep(0.005)
            self.assertTrue(started.is_set())
            first.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await first
            second = asyncio.create_task(executor.run(second_started.set))
            await asyncio.sleep(0.02)
            self.assertFalse(second_started.is_set())
            finish.set()
            await asyncio.wait_for(second, 2)
            self.assertTrue(second_started.is_set())
        finally:
            finish.set()
            executor.shutdown()

    async def test_model_failure_propagates_and_releases_capacity(self):
        executor = InferenceExecutor("test-error", capacity=1)

        def fail():
            raise ValueError("model failed")

        try:
            with self.assertRaisesRegex(ValueError, "model failed"):
                await executor.run(fail)
            self.assertEqual(await asyncio.wait_for(executor.run(lambda: 7), 2), 7)
        finally:
            executor.shutdown()


if __name__ == "__main__":
    unittest.main()
