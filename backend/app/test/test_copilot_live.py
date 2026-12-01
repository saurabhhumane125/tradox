"""Live relay isolation: no real microphone, provider key, DB or trades."""
import asyncio
import base64
import json
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx

from app.assistant.copilot_api import ChatRequest
from app.assistant.copilot_live import LiveBridge, live_voice, setup_message
from app.assistant.copilot_settings import CopilotSettings


class Browser:
    def __init__(self, packets=(), origin="http://localhost:3000"):
        self.packets = list(packets)
        self.events = []
        self.headers = {"origin": origin}
        self.app = SimpleNamespace(state=SimpleNamespace())
        self.accept = AsyncMock()
        self.close = AsyncMock()
    async def receive(self): return self.packets.pop(0)
    async def send_json(self, event): self.events.append(event)


class Upstream:
    def __init__(self, packets=()): self.packets = list(packets); self.sent = []
    async def send(self, value): self.sent.append(json.loads(value))
    async def __aiter__(self):
        for value in self.packets:
            yield json.dumps(value)
            await asyncio.sleep(0)


class LiveTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.client = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200,
            json={"stocks": [{"symbol": "TCS"}]})), base_url="http://test")
    async def asyncTearDown(self): await self.client.aclose()

    def bridge(self, browser, upstream):
        return LiveBridge(browser, upstream, self.client, ChatRequest(message="Live voice", symbol="TCS"), "a"*32, None)

    async def test_streams_pcm_without_recording_or_transcription_roundtrip(self):
        audio = b"\x01\x00" * 320
        browser = Browser([{"type": "websocket.receive", "bytes": audio},
                           {"type": "websocket.receive", "text": '{"type":"stop"}'}])
        upstream = Upstream()
        await self.bridge(browser, upstream).receive_browser()
        sent = upstream.sent[0]["realtimeInput"]["audio"]
        self.assertEqual(sent["mimeType"], "audio/pcm;rate=16000")
        self.assertEqual(base64.b64decode(sent["data"]), audio)

    async def test_invalid_audio_and_arbitrary_browser_commands_rejected(self):
        for packet in ({"type": "websocket.receive", "bytes": b"x"},
                       {"type": "websocket.receive", "bytes": b"\0"*6402},
                       {"type": "websocket.receive", "text": '{"type":"execute_order"}'}):
            upstream = Upstream()
            with self.assertRaises(ValueError): await self.bridge(Browser([packet]), upstream).receive_browser()
            self.assertFalse(upstream.sent)

    async def test_audio_transcripts_and_interruption_relayed_and_saved_off_loop(self):
        upstream = Upstream([
            {"serverContent": {"inputTranscription": {"text": "Explain the brains"}}},
            {"serverContent": {"outputTranscription": {"text": "There are five."},
                "modelTurn": {"parts": [{"inlineData": {"mimeType": "audio/pcm;rate=24000", "data": "AAA="}}]}}},
            {"serverContent": {"interrupted": True}}, {"serverContent": {"turnComplete": True}},
        ])
        browser = Browser(); bridge = self.bridge(browser, upstream)
        with patch("app.assistant.copilot_live.save_turn") as save:
            await bridge.receive_upstream()
        types = [event["type"] for event in browser.events]
        self.assertEqual(types, ["new_user_turn", "transcript", "transcript", "audio", "interrupted", "turn_complete"])
        self.assertIn("[interrupted]", save.call_args.args[2])
        self.assertEqual(bridge.input_text, "")

    async def test_unknown_execution_tools_and_unshared_portfolio_blocked(self):
        upstream = Upstream(); bridge = self.bridge(Browser(), upstream)
        for name in ("execute_order", "get_paper_snapshot", "prepare_paper_order"):
            await bridge.run_tool({"id": name, "name": name, "args": {}}, bridge.context, 0)
        results = [packet["toolResponse"]["functionResponses"][0]["response"] for packet in upstream.sent]
        self.assertTrue(all("error" in result for result in results))

    async def test_tool_cancellation_does_not_send_late_response(self):
        upstream = Upstream(); bridge = self.bridge(Browser(), upstream)
        entered = asyncio.Event()
        async def slow(*args): entered.set(); await asyncio.Event().wait()
        bridge.context.execute = slow
        task = asyncio.create_task(bridge.run_tool({"id": "cancel-me", "name": "get_news", "args": {}}, bridge.context, 0))
        bridge.tasks["cancel-me"] = task
        await entered.wait()
        upstream.packets = [{"toolCallCancellation": {"ids": ["cancel-me"]}}]
        await bridge.receive_upstream()
        await asyncio.gather(task, return_exceptions=True)
        self.assertTrue(task.cancelled())
        self.assertFalse(upstream.sent)

    async def test_untrusted_origins_denied_before_accepting_or_connecting(self):
        browser = Browser(origin="https://evil.test")
        with patch("app.assistant.copilot_live.websockets.connect") as connect:
            await live_voice(browser)
        browser.accept.assert_not_awaited(); connect.assert_not_called()
        browser.close.assert_awaited_once_with(code=1008)

    async def test_setup_uses_male_voice_barge_in_and_fixed_capabilities(self):
        setup = setup_message(CopilotSettings(api_key="private-key", provider="gemini"), ChatRequest(message="Live voice"), [])
        serialized = json.dumps(setup)
        self.assertNotIn("private-key", serialized)
        self.assertEqual(setup["setup"]["realtimeInputConfig"]["activityHandling"], "START_OF_ACTIVITY_INTERRUPTS")
        self.assertIn("Charon", serialized)
        self.assertNotIn('"name": "confirm_order"', serialized)

    async def test_context_changes_keep_call_alive_without_changing_permissions(self):
        browser = Browser([{"type": "websocket.receive", "text": json.dumps({"type": "context", "symbol": "TCS", "page": "/stock", "timeframe": "day"})},
                           {"type": "websocket.receive", "text": '{"type":"stop"}'}])
        upstream = Upstream(); bridge = self.bridge(browser, upstream)
        await bridge.receive_browser()
        self.assertEqual(bridge.context.selected_symbol, "TCS")
        self.assertFalse(bridge.request.allow_paper_orders)
        self.assertIn("clientContent", upstream.sent[0])

    async def test_actual_paper_receipt_acknowledged_without_execution_tool(self):
        upstream = Upstream(); bridge = self.bridge(Browser(), upstream)
        await bridge.notify_receipt({"state": "completed", "order": {"status": "FILLED", "executed_qty": 10}})
        content = upstream.sent[0]["clientContent"]
        self.assertTrue(content["turnComplete"])
        self.assertIn("SERVER PAPER-ORDER RECEIPT", content["turns"][0]["parts"][0]["text"])

    async def test_turn_complete_does_not_cancel_pending_research_tools(self):
        upstream = Upstream([{"serverContent": {"turnComplete": True, "interactionStatus": "REQUIRES_ACTION"}}])
        browser = Browser(); bridge = self.bridge(browser, upstream)
        await bridge.receive_upstream()
        self.assertEqual(bridge.turn, 0)
        self.assertFalse(browser.events)

    async def test_native_silence_still_stages_user_order_details_without_model_call(self):
        request = ChatRequest(message="Live", symbol="TCS", allow_paper_orders=True)
        orders = SimpleNamespace(active_reviews=AsyncMock(return_value=[]), resolve_intent=AsyncMock(return_value={"side": "BUY", "symbol": "TCS"}))
        bridge = LiveBridge(Browser(), Upstream(), self.client, request, "session", orders)
        bridge.input_text = "buy this stock"
        feedback = await bridge.ensure_order_workflow()
        self.assertIn("quantity", feedback)
        self.assertEqual(bridge.context.order_details["missing"], ["quantity"])

    async def test_second_order_gets_new_review_after_first_is_confirmed(self):
        from app.assistant.copilot_orders import PaperOrderReviews
        from app.test.test_copilot_orders_gemini import FakeGateway
        gateway = FakeGateway(); orders = PaperOrderReviews(gateway)
        bridge = LiveBridge(Browser(), Upstream(), self.client,
            ChatRequest(message="Live", symbol="TCS", allow_paper_orders=True), "session", orders)
        try:
            bridge.input_text = "BUY 10 TCS"
            await bridge.ensure_order_workflow()
            first = bridge.context.pending_orders[0]
            result = await orders.act(first["id"], "session", True)
            await bridge.notify_receipt(result)
            self.assertFalse(bridge.context.pending_orders)
            self.assertIsNone(await bridge.ensure_order_workflow(), "receipt must not recreate the previous order")
            # The user can repeat the identical order without restarting the call.
            await bridge.begin_user_turn()
            bridge.input_text = "BUY 10 TCS"
            await bridge.ensure_order_workflow()
            second = bridge.context.pending_orders[0]
            self.assertNotEqual(first["id"], second["id"])
            self.assertEqual(second["quantity"], 10)
            self.assertEqual(gateway.calls, 1, "second order must still wait for confirmation")
        finally:
            orders.worker.shutdown(wait=True)

    async def test_new_request_does_not_inherit_old_unconfirmed_review(self):
        from app.assistant.copilot_orders import PaperOrderReviews
        from app.test.test_copilot_orders_gemini import FakeGateway
        orders = PaperOrderReviews(FakeGateway())
        bridge = LiveBridge(Browser(), Upstream(), self.client,
            ChatRequest(message="Live", symbol="TCS", allow_paper_orders=True), "session", orders)
        try:
            await bridge.begin_user_turn(); bridge.input_text = "BUY 10 TCS"
            await bridge.ensure_order_workflow(); first = bridge.context.pending_orders[0]
            bridge.user_active = False
            await bridge.begin_user_turn(); bridge.input_text = "BUY 5 TCS"
            await bridge.ensure_order_workflow(); second = bridge.context.pending_orders[0]
            self.assertNotEqual(first["id"], second["id"])
            self.assertEqual(second["quantity"], 5)
            self.assertEqual(orders.gateway.calls, 0)
        finally:
            orders.worker.shutdown(wait=True)

    async def test_late_interrupted_completion_does_not_erase_new_order(self):
        upstream = Upstream([{"serverContent": {"interrupted": True}}, {"serverContent": {"turnComplete": True}}])
        bridge = self.bridge(Browser(), upstream)
        await bridge.begin_user_turn(); bridge.input_text = "BUY 5 TCS"
        await bridge.receive_upstream()
        self.assertEqual(bridge.input_text, "BUY 5 TCS")


if __name__ == "__main__": unittest.main()
