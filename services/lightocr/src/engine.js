'use strict';

// Bear Docs change: the OCR model runs in a child process that starts on the
// first request and exits after IDLE_UNLOAD_SECONDS without work. ONNX Runtime
// keeps its memory after engine.close(), so ending the process is the only way
// to give ~250 MB back while the sidecar idles. The parent HTTP server stays
// around 40 MB. IDLE_UNLOAD_SECONDS=0 keeps the model loaded forever.

const { fork } = require('node:child_process');
const path = require('node:path');
const { readConfig } = require('./config');

class OcrError extends Error {
  constructor(code, message) {
    super(message);
    this.name = 'OcrError';
    this.code = code;
  }
}

// One OCR child process and the requests waiting on it. When an idle unload
// or a crash ends a child, only its own waiters are affected; the next request
// starts a fresh child.
class Worker {
  constructor(config) {
    this.pending = new Map();
    this.exited = false;
    this.child = fork(path.join(__dirname, 'ocr-child.js'), [], {
      serialization: 'advanced',
      env: { ...process.env },
    });
    this.ready = new Promise((resolve, reject) => {
      this.child.on('message', (message) => {
        if (message.type === 'ready') {
          this.execution = message.execution;
          resolve();
        } else if (message.type === 'failed') {
          reject(new OcrError(message.code || 'engine_start_failed', message.message));
        } else if (message.type === 'result' || message.type === 'error') {
          const waiter = this.pending.get(message.id);
          if (!waiter) return;
          this.pending.delete(message.id);
          if (message.type === 'result') waiter.resolve({ lines: message.lines });
          else waiter.reject(new OcrError(message.code, message.message));
          if (this.onSettled) this.onSettled();
        }
      });
      this.child.once('exit', (code) => {
        this.exited = true;
        const error = new OcrError('engine_exited', `OCR process exited with code ${code}`);
        reject(error);
        for (const waiter of this.pending.values()) waiter.reject(error);
        this.pending.clear();
        if (this.onExit) this.onExit();
      });
    });
    // A start failure is reported to whoever awaits ready; never leave it unhandled.
    this.ready.catch(() => {});
  }

  recognize(id, buffer) {
    return new Promise((resolve, reject) => {
      if (this.exited) {
        reject(new OcrError('engine_exited', 'OCR process exited'));
        return;
      }
      this.pending.set(id, { resolve, reject });
      this.child.send({ type: 'recognize', id, image: buffer });
    });
  }

  stop() {
    if (!this.exited) this.child.kill('SIGTERM');
  }
}

class ProcessEngine {
  constructor(config) {
    this.config = config;
    this.worker = null;
    this.nextId = 1;
    this.idleTimer = null;
    this.info = { execution: { requestedProvider: config.executionMode, loaded: false } };
  }

  current() {
    if (this.worker && !this.worker.exited) return this.worker;
    const worker = new Worker(this.config);
    worker.onSettled = () => this.armIdleTimer();
    worker.onExit = () => {
      if (this.worker === worker) {
        this.worker = null;
        this.info = { execution: { requestedProvider: this.config.executionMode, loaded: false } };
      }
    };
    worker.ready.then(
      () => {
        if (this.worker === worker) this.info = { execution: { ...worker.execution, loaded: true } };
      },
      () => {},
    );
    this.worker = worker;
    return worker;
  }

  start() {
    return this.current().ready;
  }

  armIdleTimer() {
    clearTimeout(this.idleTimer);
    const seconds = this.config.idleUnloadSeconds;
    if (!seconds || !this.worker || this.worker.pending.size > 0) return;
    this.idleTimer = setTimeout(() => this.unload(), seconds * 1000);
    this.idleTimer.unref();
  }

  unload() {
    const worker = this.worker;
    if (!worker || worker.pending.size > 0) return;
    console.log('light-ocr: unloading the model after idle');
    // Detach first, so a request arriving while the child shuts down starts a new one.
    this.worker = null;
    this.info = { execution: { requestedProvider: this.config.executionMode, loaded: false } };
    worker.stop();
  }

  async recognizeEncoded(buffer) {
    clearTimeout(this.idleTimer);
    // A child that dies under a request (crash, out of memory) gets one retry on a fresh child.
    for (let attempt = 1; ; attempt += 1) {
      const worker = this.current();
      try {
        await worker.ready;
        return await worker.recognize(this.nextId++, buffer);
      } catch (error) {
        if (error.code !== 'engine_exited' || attempt >= 2) {
          this.armIdleTimer();
          throw error;
        }
        console.warn('light-ocr: OCR process exited during a request; retrying on a new one');
      }
    }
  }

  async close() {
    clearTimeout(this.idleTimer);
    if (this.worker) this.worker.stop();
    this.worker = null;
  }
}

let engine = null;

async function initEngine(config = readConfig()) {
  if (!engine) {
    engine = new ProcessEngine(config);
    if (!config.idleUnloadSeconds) await engine.start(); // always-loaded mode warms up front
  }
  return engine;
}

function getEngine() {
  if (!engine) {
    throw new Error('Engine not initialized; call initEngine() first');
  }
  return engine;
}

module.exports = { initEngine, getEngine, ProcessEngine, Worker, OcrError };
