/** @param {{ controller: AbortController } | null} active @param {{ controller: AbortController }} request */
export function isActiveAskRequest(active, request) {
  return active === request && !request.controller.signal.aborted;
}
