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

class ProcessEngine {
  constructor(config) {
    this.config = config;
    this.child = null;
    this.ready = null;
    this.pending = new Map();
    this.nextId = 1;
    this.idleTimer = null;
    this.info = { execution: { requestedProvider: config.executionMode, loaded: false } };
  }

  start() {
    if (this.ready) return this.ready;
    const child = fork(path.join(__dirname, 'ocr-child.js'), [], {
      serialization: 'advanced',
      env: { ...process.env },
    });
    this.child = child;
    this.ready = new Promise((resolve, reject) => {
      const onMessage = (message) => {
        if (message.type === 'ready') {
          this.info = { execution: { ...message.execution, loaded: true } };
          resolve();
        } else if (message.type === 'failed') {
          reject(new OcrError(message.code || 'engine_start_failed', message.message));
        } else if (message.type === 'result' || message.type === 'error') {
          const waiter = this.pending.get(message.id);
          if (!waiter) return;
          this.pending.delete(message.id);
          if (message.type === 'result') waiter.resolve({ lines: message.lines });
          else waiter.reject(new OcrError(message.code, message.message));
          this.armIdleTimer();
        }
      };
      child.on('message', onMessage);
      child.once('exit', (code) => {
        if (this.child === child) {
          this.child = null;
          this.ready = null;
          this.info = { execution: { requestedProvider: this.config.executionMode, loaded: false } };
        }
        reject(new OcrError('engine_exited', `OCR process exited with code ${code}`));
        for (const waiter of this.pending.values()) {
          waiter.reject(new OcrError('engine_exited', 'OCR process exited'));
        }
        this.pending.clear();
      });
    });
    return this.ready;
  }

  armIdleTimer() {
    clearTimeout(this.idleTimer);
    const seconds = this.config.idleUnloadSeconds;
    if (!seconds || this.pending.size > 0) return;
    this.idleTimer = setTimeout(() => this.unload(), seconds * 1000);
    this.idleTimer.unref();
  }

  unload() {
    if (this.child && this.pending.size === 0) {
      console.log('light-ocr: unloading the model after idle');
      this.child.kill('SIGTERM');
    }
  }

  async recognizeEncoded(buffer) {
    clearTimeout(this.idleTimer);
    await this.start();
    const id = this.nextId++;
    return new Promise((resolve, reject) => {
      this.pending.set(id, { resolve, reject });
      this.child.send({ type: 'recognize', id, image: buffer });
    });
  }

  async close() {
    clearTimeout(this.idleTimer);
    if (this.child) this.child.kill('SIGTERM');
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

module.exports = { initEngine, getEngine, ProcessEngine, OcrError };
