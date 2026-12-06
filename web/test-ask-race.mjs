import assert from "node:assert/strict";
import { isActiveAskRequest } from "./src/lib/askRequest.js";

const responseA = deferred();
const responseB = deferred();
let activeRequest = null;
let visibleResult = null;
let visibleError = null;
let loading = false;

function beginRequest(documentId) {
  activeRequest?.controller.abort();
  const request = { documentId, controller: new AbortController() };
  activeRequest = request;
  loading = true;
  visibleResult = null;
  visibleError = null;
  return request;
}

async function finishRequest(request, response) {
  try {
    const result = await response;
    if (isActiveAskRequest(activeRequest, request)) visibleResult = result;
  } catch (error) {
    if (isActiveAskRequest(activeRequest, request)) visibleError = error.message;
  } finally {
    if (activeRequest === request) {
      activeRequest = null;
      loading = false;
    }
  }
}

const requestA = beginRequest("A");
const finishA = finishRequest(requestA, responseA.promise);
const requestB = beginRequest("B");
const finishB = finishRequest(requestB, responseB.promise);
responseB.resolve({ document_id: "B", answer: "trecho B", citation: { page: 2, excerpt: "trecho B" } });
await finishB;
assert.equal(visibleResult.document_id, "B");
assert.equal(visibleResult.citation.page, 2);
assert.equal(loading, false);

responseA.resolve({ document_id: "A", answer: "trecho A", citation: { page: 1, excerpt: "trecho A" } });
await finishA;
assert.equal(visibleResult.document_id, "B", "sucesso atrasado de A não substitui B");
assert.equal(visibleResult.citation.page, 2, "citação atrasada de A não substitui B");
assert.equal(visibleError, null, "resultado atrasado não cria erro");
assert.equal(loading, false, "finally de A não altera loading concluído de B");

const requestC = beginRequest("C");
const finishC = finishRequest(requestC, Promise.reject(new Error("erro de C")));
const requestD = beginRequest("D");
await finishC;
assert.equal(loading, true, "finally de C não desliga loading da nova busca D");
assert.equal(visibleError, null, "erro atrasado de C não aparece durante D");
activeRequest = null;
requestD.controller.abort();
loading = false;
console.log("A→B com sucesso atrasado e C→D com erro atrasado: passou");

function deferred() {
  let resolve;
  const promise = new Promise((res) => { resolve = res; });
  return { promise, resolve };
}
