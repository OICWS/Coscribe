/**
 * The chat WebSocket's wire types. They are generated from
 * src/coscribe/conversation/wire.py into wire.gen.ts and wirePayloads.gen.ts.
 * This remains the entrypoint. A change to an event
 * starts in Python (`python scripts/gen_wire_ts.py` regenerates both files) and
 * shows up here as a type error wherever the frontend disagrees.
 */
import type { ClientMessage, ServerEvent } from "./wire.gen";

export type * from "./wire.gen";

export type WsServerEvent = ServerEvent;
export type WsClientMessage = ClientMessage;
