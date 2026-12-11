'use strict';

// Bear Docs addition: the process that owns the light-ocr engine (see engine.js).

const { createEngine } = require('@arcships/light-ocr');
const { readConfig } = require('./config');

async function main() {
  const config = readConfig();
  let engine;
  try {
    engine = await createEngine({
      queueCapacity: config.queueCapacity,
      intraOpThreads: config.threads,
      interOpThreads: 1,
      execution: { provider: config.executionMode },
    });
  } catch (error) {
    process.send({ type: 'failed', code: error.code, message: String(error.message || error) });
    process.exit(1);
  }
  process.send({ type: 'ready', execution: engine.info.execution });

  process.on('message', async (message) => {
    if (message.type !== 'recognize') return;
    try {
      const result = await engine.recognizeEncoded(Buffer.from(message.image));
      process.send({ type: 'result', id: message.id, lines: result.lines });
    } catch (error) {
      process.send({
        type: 'error',
        id: message.id,
        code: error.code || 'internal_error',
        message: String(error.message || error),
      });
    }
  });

  const stop = async () => {
    await engine.close().catch(() => {});
    process.exit(0);
  };
  process.on('SIGTERM', stop);
  process.on('disconnect', stop);
}

main();
