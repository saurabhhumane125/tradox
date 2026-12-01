"""Isolated execution-boundary and Gemini protocol tests. No real orders or keys."""
import asyncio
import base64
import json
import unittest
from unittest.mock import patch

import httpx
from fastapi import FastAPI

from app.assistant import copilot_api
from app.assistant.copilot_context import CopilotContext
from app.assistant.copilot_orders import PaperOrderArgs, PaperOrderReviews, OrderReviewError
from app.assistant.copilot_settings import CopilotSettings
from app.assistant.gemini_provider import GeminiCopilotProvider, convert_messages


class FakeGateway:
    price = 100.0
    calls = 0
    fail = False
    def quote(self, symbol): return {"price": self.price, "source": "test EOD", "as_of": "2026-10-28"}
    def holding(self, symbol): return 20
    def estimate(self, side, quantity, price): return price, 2.0
    def execute(self, payload):
        self.calls += 1
        if self.fail: raise RuntimeError("private internal information")
        return {"status": "FILLED", "executed_qty": payload["quantity"]}


class OrderTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.gateway = FakeGateway()
        self.now = 1000
        self.reviews = PaperOrderReviews(self.gateway, clock=lambda: self.now)
        self.args = PaperOrderArgs(symbol="TCS", side="BUY", quantity=10)

    def tearDown(self): self.reviews.worker.shutdown(wait=True)

    async def test_review_is_readonly_and_duplicate_confirm_is_idempotent(self):
        review = await self.reviews.prepare("session", self.args)
        self.assertEqual(self.gateway.calls, 0)
        results = await asyncio.gather(*[self.reviews.act(review["id"], "session", True) for _ in range(5)])
        self.assertEqual(self.gateway.calls, 1)
        self.assertTrue(all(r == results[0] for r in results))

    async def test_session_expiry_and_cancel_prevent_execution(self):
        review = await self.reviews.prepare("session", self.args)
        with self.assertRaises(OrderReviewError): await self.reviews.act(review["id"], "other", True)
        self.now += 121
        with self.assertRaises(OrderReviewError): await self.reviews.act(review["id"], "session", True)
        review = await self.reviews.prepare("session", self.args)
        await self.reviews.act(review["id"], "session", False)
        with self.assertRaises(OrderReviewError): await self.reviews.act(review["id"], "session", True)
        self.assertEqual(self.gateway.calls, 0)

    async def test_price_move_and_oversell_prevent_execution(self):
        review = await self.reviews.prepare("session", self.args)
        self.gateway.price = 103
        with self.assertRaises(OrderReviewError): await self.reviews.act(review["id"], "session", True)
        with self.assertRaises(OrderReviewError):
            await self.reviews.prepare("session", PaperOrderArgs(symbol="TCS", side="SELL", quantity=21))
        self.assertEqual(self.gateway.calls, 0)

    async def test_execution_exception_cannot_be_retried(self):
        review = await self.reviews.prepare("session", self.args)
        self.gateway.fail = True
        for _ in range(2):
            with self.assertRaises(OrderReviewError) as caught:
                await self.reviews.act(review["id"], "session", True)
            self.assertNotIn("private", str(caught.exception))
        self.assertEqual(self.gateway.calls, 1)

    async def test_review_cannot_mutate_server_payload(self):
        review = await self.reviews.prepare("session", self.args)
        review["quantity"] = 999
        result = await self.reviews.act(review["id"], "session", True)
        self.assertEqual(result["order"]["executed_qty"], 10)

    async def test_spoken_order_and_followups_are_verified_from_user_speech(self):
        catalog = {"TCS": "Tata Consultancy Services Limited", "RELIANCE": "Reliance Industries Limited"}
        first = await self.reviews.resolve_intent("s", "buy this stock", "TCS", catalog)
        self.assertEqual(first, {"side": "BUY", "symbol": "TCS"})
        second = await self.reviews.resolve_intent("s", "ten shares please", "TCS", catalog)
        self.assertEqual(second["quantity"], 10)
        spoken = await self.reviews.resolve_intent("other", "purchase twenty five shares of Tata Consultancy Services", None, catalog)
        self.assertEqual(spoken, {"side": "BUY", "symbol": "TCS", "quantity": 25})
        await self.reviews.resolve_intent("missing", "buy shares", None, catalog)
        self.assertEqual((await self.reviews.resolve_intent("missing", "TCS", None, catalog))["symbol"], "TCS")

    async def test_intent_drafts_expire_and_do_not_accept_hypotheticals(self):
        catalog = {"TCS": "Tata Consultancy Services"}
        await self.reviews.resolve_intent("s", "buy this stock", "TCS", catalog)
        self.now += 301
        self.assertEqual(await self.reviews.resolve_intent("s", "ten shares", "TCS", catalog), {})
        for text in ("what if I buy ten TCS", "don't buy ten TCS", "buy ten or twenty TCS", "news says buy ten TCS"):
            intent = await self.reviews.resolve_intent("s", text, "TCS", catalog)
            self.assertFalse(intent.get("quantity"))

    async def test_context_stages_missing_details_then_prepares_card_without_execution(self):
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200,
            json={"stocks": [{"symbol": "TCS", "name": "Tata Consultancy Services"}]})), base_url="http://test") as client:
            def context(text):
                ctx = CopilotContext(client, orders=self.reviews, allow_orders=True)
                ctx.session_id, ctx.selected_symbol, ctx.user_message = "session", "TCS", text
                return ctx
            first = context("buy this stock")
            result = await first.execute("prepare_paper_order", {"symbol": "TCS", "side": "BUY"})
            self.assertEqual(result["needs_details"], ["quantity"])
            second = context("ten shares")
            result = await second.execute("prepare_paper_order", {"symbol": "TCS", "side": "BUY", "quantity": 10})
            self.assertEqual(second.pending_orders[0]["quantity"], 10)
            self.assertEqual(self.gateway.calls, 0)
            self.assertIn("data", result)

    async def test_sell_entire_selected_position_and_cancel_only_unexecuted_reviews(self):
        catalog = {"TCS": "Tata Consultancy Services"}
        intent = await self.reviews.resolve_intent("session", "sell all of this stock", "TCS", catalog)
        self.assertEqual(intent["quantity"], 20)
        review = await self.reviews.prepare("session", PaperOrderArgs.model_validate(intent))
        other = await self.reviews.prepare("other", self.args)
        self.assertEqual(await self.reviews.cancel_pending("session"), [review["id"]])
        with self.assertRaises(OrderReviewError): await self.reviews.act(review["id"], "session", True)
        self.assertEqual(self.reviews.tickets[other["id"]]["state"], "pending")
        self.assertEqual(self.gateway.calls, 0)

    async def test_navigation_is_a_fixed_frontend_action_and_never_an_order(self):
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200,
            json={"stocks": [{"symbol": "TCS"}]})), base_url="http://test") as client:
            context = CopilotContext(client)
            context.user_message = "open TCS"
            result = await context.execute("open_workspace", {"page": "stock", "symbol": "TCS"})
            self.assertEqual(result["opened"], "/stock/TCS")
            self.assertEqual(context.ui_actions[0]["type"], "navigate")
            self.assertEqual(self.gateway.calls, 0)
            self.assertIn("error", await context.execute("open_workspace", {"page": "https://evil.test"}))

    async def test_tool_requires_optin_and_explicit_matching_intent(self):
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200,
            json={"stocks": [{"symbol": "TCS"}, {"symbol": "RELIANCE"}]})), base_url="http://test") as client:
            ctx = CopilotContext(client, orders=self.reviews)
            ctx.session_id = "session"
            ctx.user_message = "BUY 10 TCS"
            self.assertIn("error", await ctx.execute("prepare_paper_order", self.args.model_dump()))
            ctx.allow_orders = True
            for text in ("Show TCS news", "SELL 10 TCS", "BUY 10 RELIANCE", "BUY 11 TCS"):
                ctx.user_message = text
                self.assertIn("error", await ctx.execute("prepare_paper_order", self.args.model_dump()))
            ctx.user_message = "BUY 10 TCS"
            self.assertIn("data", await ctx.execute("prepare_paper_order", self.args.model_dump()))
            self.assertEqual(len(ctx.pending_orders), 1)
            self.assertEqual(self.gateway.calls, 0)

    async def test_confirmation_route_requires_trusted_origin_and_button_header(self):
        app = FastAPI(); app.include_router(copilot_api.router, prefix="/assistant/copilot")
        app.state.copilot_orders = self.reviews
        review = await self.reviews.prepare("a"*32, self.args)
        path = f'/assistant/copilot/orders/{review["id"]}/confirm'
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            body = {"session_id": "a"*32}
            self.assertEqual((await client.post(path, json=body)).status_code, 403)
            self.assertEqual((await client.post(path, json=body, headers={"origin": "https://evil.test", "x-tradox-order-review": "confirm"})).status_code, 403)
            response = await client.post(path, json=body, headers={"origin": "http://localhost:3000", "x-tradox-order-review": "confirm"})
            self.assertEqual(response.status_code, 200)
            self.assertEqual(self.gateway.calls, 1)


class GeminiTests(unittest.IsolatedAsyncioTestCase):
    async def test_exhausted_tool_round_summarizes_without_callable_history(self):
        from app.assistant.copilot_service import run_chat
        responses = [{"tool_calls": [{"id": f"call{i}", "function": {"name": "get_universe", "arguments": "{}"}}]} for i in range(3)]
        class Provider:
            async def chat(inner, messages, tools, **kwargs):
                if responses:
                    return responses.pop(0)
                self.assertEqual(tools, [])
                self.assertTrue(all(m['role'] in ('system', 'user') for m in messages))
                return {'content': 'No matching items.'}
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200, json={'stocks': []})), base_url='http://test') as client:
            with patch('app.assistant.copilot_service.load_conversation', return_value=('a'*32, [])), patch('app.assistant.copilot_service.save_turn'):
                result = await run_chat(Provider(), CopilotContext(client), copilot_api.ChatRequest(message='Show the universe'))
                self.assertEqual(result['reply'], 'No matching items.')

    async def test_final_response_explicitly_disables_function_calling(self):
        from app.assistant.copilot_context import TOOL_SCHEMAS
        def handler(request):
            body = json.loads(request.content)
            self.assertEqual(body['toolConfig']['functionCallingConfig']['mode'], 'NONE')
            self.assertTrue(body['tools'][0]['functionDeclarations'])
            return httpx.Response(200, json={'candidates': [{'content': {'parts': [{'text': 'No verified news is available.'}]}}]})
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            provider = GeminiCopilotProvider(CopilotSettings(api_key='fake', provider='gemini'), client)
            await provider.chat([{'role': 'user', 'content': 'Summarize available evidence.'}], TOOL_SCHEMAS, allow_tools=False)

    async def test_native_signature_and_function_pairing_preserved(self):
        native = [{"functionCall": {"name": "get_news", "args": {}}, "thoughtSignature": "signature"}]
        _, contents = convert_messages([
            {"role": "assistant", "_gemini_parts": native, "tool_calls": [{"id": "id", "function": {"name": "get_news"}}]},
            {"role": "tool", "tool_call_id": "id", "content": '{"data":1}'}])
        self.assertEqual(contents[0]["parts"], native)
        self.assertEqual(contents[1]["parts"][0]["functionResponse"]["name"], "get_news")

    async def test_chat_key_only_in_header_and_pcm_wrapped_as_wav(self):
        requests = []
        def handler(request):
            requests.append(request)
            if len(requests) == 1:
                return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "hello"}]}}]})
            return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"inlineData": {
                "mimeType": "audio/L16;codec=pcm;rate=24000", "data": base64.b64encode(b"\0\0"*100).decode()}}]}}]})
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            provider = GeminiCopilotProvider(CopilotSettings(api_key="private-test-key", provider="gemini", chat_model="gemini-2.5-flash"), client)
            self.assertEqual((await provider.chat([{"role": "user", "content": "hi"}], []))["content"], "hello")
            self.assertTrue((await provider.speak("hello")).startswith(b"RIFF"))
        self.assertTrue(all(r.headers["x-goog-api-key"] == "private-test-key" and "private-test-key" not in str(r.url) for r in requests))

    async def test_dedicated_key_selects_gemini_without_reusing_google_feature_key(self):
        from app.assistant.copilot_settings import load_settings
        with patch("app.assistant.copilot_settings.dotenv_values", return_value={"COPILOT_GEMINI_API_KEY": "dedicated", "GOOGLE_AI_API_KEY": "other"}), patch.dict("os.environ", {}, clear=True):
            settings = load_settings()
            self.assertEqual(settings.provider, "gemini")
            self.assertEqual(settings.api_key, "dedicated")


if __name__ == "__main__": unittest.main()
