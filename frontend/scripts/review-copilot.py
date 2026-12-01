"""Browser QA with explicitly mocked API/microphone; never sends Groq requests."""
import asyncio,base64,json
from pathlib import Path
import httpx,websockets

OUT=Path(__file__).resolve().parents[2]/'logs/copilot-ui';OUT.mkdir(exist_ok=True)

async def main():
    target=httpx.put('http://127.0.0.1:9226/json/new?about:blank').json()
    async with websockets.connect(target['webSocketDebuggerUrl'],max_size=20000000) as ws:
        pending={};seq=0;ready=False;chats=[];transcriptions=[];exceptions=[]
        async def call(method,params=None):
            nonlocal seq
            seq+=1;ident=seq;future=asyncio.get_running_loop().create_future();pending[ident]=future
            await ws.send(json.dumps({'id':ident,'method':method,'params':params or {}}))
            return await future
        async def fulfill(event):
            req=event['request'];url=req['url'];body={};status=200
            if req['method']=='OPTIONS':body={}
            elif '/assistant/copilot/status' in url:body={'configured':ready,'read_only':True,'provider':'gemini','voice':'Charon','voice_gender':'male','live_voice':True}
            elif '/stocks/universe' in url:body={'total':2,'stocks':[{'symbol':'RELIANCE','name':'Reliance Industries','sector':'Energy'},{'symbol':'TCS','name':'Tata Consultancy Services','sector':'IT'}]}
            elif '/assistant/copilot/orders/' in url:
                assert req['headers'].get('X-Tradox-Order-Review')=='confirm' or req['headers'].get('x-tradox-order-review')=='confirm'
                body={'state':'completed','order':{'status':'FILLED','side':'BUY','symbol':'TCS','executed_qty':10,'executed_price':100}}
            elif '/assistant/copilot/chat' in url:
                chats.append(json.loads(req['postData']));body={'session_id':'a'*32,'reply':'The model score is **heuristic**, and the assistant is read-only. [1]','sources':[{'id':1,'label':'Stored research','fetched_at':'2026-10-29T12:00:00Z','available':True,'href':'/audit'}]}
                if chats[-1].get('allow_paper_orders') and chats[-1].get('message')=='BUY 10 TCS':
                    body['pending_orders']=[{'id':'b'*32,'symbol':'TCS','side':'BUY','quantity':10,'reference_price':100,'estimated_fill_price':100,'estimated_fees':2,'estimated_notional':1000,'price_source':'Mock stored daily feature (not live)','price_as_of':'2026-10-28','expires_at':'2099-10-29T18:00:00Z','state':'pending'}]
            elif '/assistant/copilot/voice/transcribe' in url:transcriptions.append(url);body={'text':'Explain the five prediction brains','review_before_send':True}
            elif '/assistant/copilot/voice/speak' in url:status=503;body={'detail':'Groq speech access is not enabled for this test.'}
            elif '/health' in url:body={'status':'running','authenticated':False}
            elif '/news/' in url:body={'count':0,'items':[]}
            elif '/screener/' in url:body={'count':0,'results':[]}
            elif '/sector/' in url:body={'sectors':[]}
            elif '/events/' in url:body={'events':[]}
            elif '/fii-dii/' in url:body={'signal':{'available':False}}
            else:body={}
            await call('Fetch.fulfillRequest',{'requestId':event['requestId'],'responseCode':status,'responseHeaders':[{'name':'Content-Type','value':'application/json'},{'name':'Access-Control-Allow-Origin','value':'http://127.0.0.1:3000'},{'name':'Access-Control-Allow-Credentials','value':'true'},{'name':'Access-Control-Allow-Headers','value':'content-type,x-tradox-order-review'},{'name':'Access-Control-Allow-Methods','value':'GET,POST,OPTIONS'}],'body':base64.b64encode(json.dumps(body).encode()).decode()})
        async def reader():
            async for raw in ws:
                m=json.loads(raw)
                if m.get('id') in pending:
                    future=pending.pop(m['id'])
                    if 'error' in m:future.set_exception(RuntimeError(m['error']))
                    else:future.set_result(m.get('result',{}))
                elif m.get('method')=='Fetch.requestPaused':asyncio.create_task(fulfill(m['params']))
                elif m.get('method')=='Runtime.exceptionThrown':exceptions.append(m['params']['exceptionDetails'].get('text'))
        reader_task=asyncio.create_task(reader())
        async def js(expression):return (await call('Runtime.evaluate',{'expression':expression,'returnByValue':True,'userGesture':True,'awaitPromise':True})).get('result',{}).get('value')
        async def wait(expression):
            for _ in range(160):
                if await js('Boolean('+expression+')'):return
                await asyncio.sleep(.1)
            raise AssertionError(expression)
        async def click(selector):await js(f'document.querySelector({json.dumps(selector)}).click()')
        async def size(width,height):await call('Emulation.setDeviceMetricsOverride',{'width':width,'height':height,'deviceScaleFactor':1,'mobile':width<700})
        await call('Page.enable');await call('Runtime.enable')
        await call('Fetch.enable',{'patterns':[{'urlPattern':'http://127.0.0.1:8000/*'}]})
        await size(1440,1000)
        await call('Emulation.setEmulatedMedia',{'features':[{'name':'prefers-reduced-motion','value':'reduce'}]})
        await call('Page.addScriptToEvaluateOnNewDocument',{'source':"""
window.__micRequests=0;window.__stops=0;window.__deny=true;
Object.defineProperty(navigator.mediaDevices,'getUserMedia',{value:async()=>{window.__micRequests++;if(window.__deny)throw new DOMException('Denied','NotAllowedError');return {getTracks:()=>[{stop:()=>window.__stops++}]}}});
window.MediaRecorder=class{static isTypeSupported(){return true}constructor(){this.state='inactive';this.mimeType='audio/webm'}start(){this.state='recording'}stop(){this.state='inactive';this.ondataavailable?.({data:new Blob(['recorded test audio'],{type:'audio/webm'})});queueMicrotask(()=>this.onstop?.())}};
window.__liveStops=0;window.__liveClosed=0;window.__liveSent=[];
class FakeNode{connect(){}disconnect(){}}
window.AudioContext=class{currentTime=0;state='running';destination={};audioWorklet={addModule:async()=>{}};async resume(){}async close(){window.__liveClosed++}createMediaStreamSource(){return new FakeNode()}createBuffer(_,n,rate){return {duration:n/rate,getChannelData:()=>new Float32Array(n)}}createBufferSource(){return Object.assign(new FakeNode(),{start(){},stop(){window.__liveStops++}})}};
window.AudioWorkletNode=class extends FakeNode{constructor(){super();window.__liveCapture=this}port={postMessage(){}}};
const OriginalWS=window.WebSocket;
window.WebSocket=class{static OPEN=1;static CONNECTING=0;static CLOSED=3;constructor(url,...args){if(!url.includes('/assistant/copilot/voice/live'))return new OriginalWS(url,...args);window.__liveSocket=this;this.readyState=1;this.bufferedAmount=0;queueMicrotask(()=>this.onopen?.())}send(data){window.__liveSent.push(data);if(typeof data==='string'&&JSON.parse(data).type==='start')queueMicrotask(()=>this.emit({type:'ready',session_id:'a'.repeat(32)}))}close(){this.readyState=3}emit(data){this.onmessage?.({data:JSON.stringify(data)})}};
"""})
        await call('Page.navigate',{'url':'http://127.0.0.1:3000/'})
        await wait("document.querySelector('.copilot-launcher') && !document.querySelector('.launch-intro')")
        await click('.copilot-launcher');await wait("document.querySelector('.copilot-setup')?.textContent.includes('COPILOT_GEMINI_API_KEY')")
        assert await js("document.querySelector('.copilot-send').disabled")
        assert await js('window.__micRequests===0')
        ready=True;await click('.copilot-setup button');await wait("document.querySelector('.copilot-context').textContent.includes('GEMINI CONFIGURED')")
        await click('[aria-label="Turn spoken replies off"]')
        await click('.copilot-suggestions button');await wait("document.querySelector('.copilot-message-assistant')")
        assert chats[-1]['page']=='/' and chats[-1]['include_paper'] is False
        await click('.copilot-sources summary')
        assert await js("document.querySelector('.copilot-sources a').getAttribute('href')==='/audit'")
        await click('[aria-label="Record voice question"]');await wait("document.querySelector('[role=alert]')?.textContent.includes('permission was denied')")
        assert await js('window.__micRequests===1')
        await js('window.__deny=false')
        await click('[aria-label="Record voice question"]');await wait("document.querySelector('[aria-label=\"Stop recording and transcribe\"]')")
        await click('[aria-label="Stop recording and transcribe"]');await wait("document.getElementById('copilot-question').value==='Explain the five prediction brains'")
        assert len(chats)==1,'Voice transcript was auto-sent'
        assert await js('window.__stops>0')
        await click('[aria-label="Record voice question"]');await wait("document.querySelector('[aria-label=\"Stop recording and transcribe\"]')")
        await click('[aria-label="Close copilot"]');await asyncio.sleep(.3)
        assert len(transcriptions)==1,'Closing uploaded a discarded recording'
        await click('.copilot-launcher');await click('[aria-label="Start new copilot chat"]')
        assert await js("document.querySelector('.copilot-order-permission input').checked")
        await js("(()=>{const el=document.getElementById('copilot-question');Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,'value').set.call(el,'BUY 10 TCS');el.dispatchEvent(new Event('input',{bubbles:true}))})()")
        await wait("!document.querySelector('.copilot-send').disabled")
        await click('.copilot-send');await wait("document.querySelector('.copilot-order-review')")
        assert chats[-1]['allow_paper_orders'] is True
        assert await js("document.querySelector('.copilot-order-review').textContent.includes('not live')")
        for width,height in [(1440,1000),(390,844),(320,740)]:
            await size(width,height);await asyncio.sleep(.1)
            assert await js("(()=>{const r=document.querySelector('.copilot-panel').getBoundingClientRect();return r.left>=0&&r.right<=innerWidth+1&&r.top>=0&&r.bottom<=innerHeight+1&&document.documentElement.scrollWidth<=innerWidth+1})()"),f'Overflow at {width}'
            data=await call('Page.captureScreenshot',{'format':'png'});(OUT/f'copilot-{width}.png').write_bytes(base64.b64decode(data['data']))
        assert await js("!!document.querySelector('.copilot-order-dock .copilot-order-review')")
        await click('[aria-label="Start live voice"]')
        await wait("document.querySelector('.copilot-live-bar').textContent.includes('Listening')")
        assert await js("document.querySelector('.copilot-send').disabled")
        await click('.copilot-order-review .btn-primary')
        await wait("!document.querySelector('.copilot-order-review') && document.querySelector('.copilot-messages').textContent.includes('FILLED')")
        assert await js("window.__liveSocket.readyState===1 && document.querySelector('[aria-label=\"End live voice\"]')!==null"), 'Confirm ended the voice call'
        await js("window.__liveSocket.emit({type:'new_user_turn'});window.__liveSocket.emit({type:'evidence',sources:[],pending_orders:[{id:'c'.repeat(32),symbol:'TCS',side:'BUY',quantity:20,reference_price:100,estimated_fill_price:100,estimated_fees:2,estimated_notional:2000,price_source:'Mock stored daily feature (not live)',price_as_of:'2026-10-28',expires_at:'2099-10-31T18:00:00Z',state:'pending'}]})")
        await wait("document.querySelector('.copilot-order-dock')?.textContent.includes('20 shares')")
        assert await js("document.querySelector('.copilot-order-dock button').textContent.includes('Confirm BUY')")
        assert await js("document.querySelectorAll('.copilot-orb-art svg path').length===5")
        for width,height in [(1440,1000),(390,844),(320,740)]:
            await size(width,height);await asyncio.sleep(.1)
            assert await js("document.documentElement.scrollWidth<=innerWidth+1"),f'Live voice overflow at {width}'
            assert await js("document.querySelector('.copilot-orb-art').getBoundingClientRect().right <= document.querySelector('.copilot-voice-copy').getBoundingClientRect().left + 1"),f'Voice orb overlaps labels at {width}'
            data=await call('Page.captureScreenshot',{'format':'png'});(OUT/f'copilot-live-{width}.png').write_bytes(base64.b64decode(data['data']))
        await js("window.__liveSocket.emit({type:'audio',data:btoa('\\0'.repeat(4800)),sample_rate:24000})")
        await wait("document.querySelector('.copilot-live-bar').textContent.includes('Speaking')")
        await js("for(let i=0;i<5;i++)window.__liveCapture.port.onmessage({data:{pcm:new ArrayBuffer(640),rms:.2}})")
        await wait("window.__liveStops===1 && document.querySelector('.copilot-live-bar').textContent.includes('Listening')")
        await js("window.__liveSocket.emit({type:'transcript',role:'user',text:'Explain the brains'});window.__liveSocket.emit({type:'transcript',role:'assistant',text:'Five contributors.'})")
        await wait("document.querySelector('.copilot-messages').textContent.includes('Five contributors.')")
        stops=await js('window.__stops')
        await click('[aria-label="End live voice"]')
        assert await js(f'window.__stops>{stops} && window.__liveClosed===1 && window.__liveSocket.readyState===3')
        await click('[aria-label="Start live voice"]');await wait("document.querySelector('.copilot-live-bar').textContent.includes('Listening')")
        await click('[aria-label="Close copilot"]')
        assert await js('window.__liveClosed===2 && window.__liveSocket.readyState===3')
        assert not exceptions,exceptions
        (OUT/'review.json').write_text(json.dumps({'mocked_api':True,'real_groq_calls':False,'real_microphone_used':False,'missing_key_state':True,'chat_and_sources':True,'paper_order_review_and_confirm':True,'live_voice_barge_in':True,'live_voice_end_and_close_cleanup':True,'microphone_permission_error':True,'transcript_review_before_send':True,'close_releases_mic_and_discards_audio':True,'widths':[1440,390,320],'runtime_exceptions':exceptions},indent=2))
        print('Copilot browser checks passed: setup, chat/sources, mic denial, transcript review, cleanup, 1440/390/320px.',flush=True)
        await call('Browser.close');reader_task.cancel()

if __name__=='__main__':asyncio.run(main())
