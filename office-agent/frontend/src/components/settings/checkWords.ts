import { cap } from "../../lib/capabilitiesCopy";
/** The check that differed, as the person reads it. */
export const CHECK_WORDS: Record<string, string> = {
  get "write inside"() { return cap("writeInside"); },
  get "delete inside"() { return cap("deleteInside"); },
  get "write outside"() { return cap("writeOutside"); },
  get "read outside"() { return cap("readOutside"); },
  get network() { return cap("network"); },
  get "start a script in isolation"() { return cap("isolation"); },
};
