export type AskRequestState = { controller: AbortController };
export function isActiveAskRequest(active: AskRequestState | null, request: AskRequestState): boolean;
