import { area } from "./i18n";
import en from "../locales/en/chat.json";
import zh from "../locales/zh-CN/chat.json";

export const chat = area(en, zh);
export const modelReplyError = (code: string | undefined, fallback: string) =>
  code && Object.hasOwn(en, `replyFailure_${code}`) ? chat(`replyFailure_${code}` as keyof typeof en) : fallback;
