// Answers typed questions on a copy of the level's graph, in a thread of its own: a slow question
// cannot stop the page, and whatever a question does to the copy does not reach the graph the page
// works with. One message in ({ graph, query }), `ready` and one answer out; without a query the graph
// is only loaded, ahead of the first question.
import init, { RelateDb } from './vendor/relate-wasm/relate.js';
import { createEngine } from './engine.js';

let starting = null;
let engine = null;

self.onmessage = async ({ data: { graph, query } }) => {
  try {
    starting ??= createEngine(init, RelateDb, fetch(new URL('./vendor/relate-wasm/relate_bg.wasm', import.meta.url)));
    engine = await starting;
    if (graph) {
      engine.load(graph);
      engine.markWinnable();
    }
  } catch (e) {
    self.postMessage({ broken: `Relate cannot start for this question: ${e.message}` });
    return;
  }
  if (query === null) {
    self.postMessage({ loaded: true });
    return;
  }
  self.postMessage({ ready: true });
  try {
    self.postMessage(engine.ask(query));
  } catch (e) {
    self.postMessage({ error: e.message, ours: e.ours === true });
  }
};
