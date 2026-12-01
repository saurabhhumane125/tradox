/* Real controller/worklet logic with fake devices: no microphone/provider calls. */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const ts = require('typescript');

async function run() {
  let workletClass;
  const frames = [];
  vm.runInNewContext(fs.readFileSync('public/audio/tradox-capture.js', 'utf8'), {
    sampleRate: 48000, AudioWorkletProcessor: class { port = { postMessage: event => frames.push(event) }; },
    registerProcessor: (_, klass) => { workletClass = klass; },
  });
  const worklet = new workletClass();
  for (let i = 0; i < 375; i++) worklet.process([[new Float32Array(128).fill(.1)]], [[new Float32Array(128)]]);
  assert.equal(frames.reduce((n, frame) => n + frame.pcm.byteLength / 2, 0), 16000, 'resample exactly one second to 16kHz');
  assert.ok(frames.every(frame => Math.abs(frame.rms - .1) < .001));
  worklet.port.onmessage({ data: 'stop' });
  assert.equal(worklet.process([], [[]]), false);

  let capture, socket, stopped = 0, closed = 0, playbackStopped = 0;
  class Node { connect() {} disconnect() {} }
  class Context {
    currentTime = 0; state = 'running'; destination = {};
    audioWorklet = { addModule: async () => {} };
    resume = async () => {}; close = async () => { closed++; };
    createMediaStreamSource() { return new Node(); }
    createBuffer(_, length, rate) { return { duration: length / rate, getChannelData: () => new Float32Array(length) }; }
    createBufferSource() { return Object.assign(new Node(), { start() {}, stop() { playbackStopped++; } }); }
  }
  class Capture extends Node { constructor() { super(); capture = this; } port = { postMessage() {} }; }
  class Socket {
    static OPEN = 1; readyState = 1; bufferedAmount = 0; sent = [];
    constructor(url) { socket = this; assert.ok(url.includes('voice/live')); }
    send(data) { this.sent.push(data); } close() { this.readyState = 3; }
    receive(event) { this.onmessage({ data: JSON.stringify(event) }); }
  }
  const exports = {};
  const code = ts.transpile(fs.readFileSync('src/lib/liveVoice.ts', 'utf8'), { target: ts.ScriptTarget.ES2020, module: ts.ModuleKind.CommonJS });
  const sandbox = { exports, AudioContext: Context, AudioWorkletNode: Capture, WebSocket: Socket,
    navigator: { mediaDevices: { getUserMedia: async () => ({ getTracks: () => [{ stop: () => { stopped++; } }] }) } },
    atob: s => Buffer.from(s, 'base64').toString('binary'), setTimeout, clearTimeout, DOMException, console };
  vm.runInNewContext(code, sandbox);
  const events = [], ended = [];
  const call = new exports.LiveVoice(e => events.push(e), message => ended.push(message));
  await call.start('ws://127.0.0.1:8000/assistant/copilot/voice/live', { symbol: 'TCS' });
  socket.onopen(); socket.receive({ type: 'ready', session_id: 'a'.repeat(32) });
  socket.receive({ type: 'audio', data: Buffer.alloc(4800).toString('base64'), sample_rate: 24000 });
  for (let i = 0; i < 5; i++) capture.port.onmessage({ data: { pcm: new ArrayBuffer(640), rms: .2 } });
  assert.equal(playbackStopped, 1, 'barge-in stops scheduled audio immediately');
  assert.ok(events.some(e => e.type === 'local_speech'));
  assert.equal(socket.sent.filter(item => item instanceof ArrayBuffer).length, 5, 'audio keeps flowing during assistant speech');
  call.stop(); call.stop();
  assert.equal(stopped, 1); assert.equal(closed, 1); assert.equal(ended.length, 1);
  assert.equal(socket.readyState, 3);

  let grant;
  sandbox.navigator.mediaDevices.getUserMedia = () => new Promise(resolve => { grant = resolve; });
  const pending = new exports.LiveVoice(() => {}, () => {});
  const starting = pending.start('ws://127.0.0.1:8000/assistant/copilot/voice/live', {});
  await new Promise(setImmediate); pending.stop();
  grant({ getTracks: () => [{ stop: () => { stopped++; } }] }); await starting;
  assert.equal(stopped, 2, 'permission granted after close still releases microphone');
  console.log('Live voice checks passed: 16kHz PCM, duplex audio, barge-in, stop cleanup, permission race.');
}
run().catch(error => { console.error(error); process.exitCode = 1; });
