import { area } from "./i18n";
import english from "../locales/en/workspace.json";
import chinese from "../locales/zh-CN/workspace.json";

export const msg = area(english, chinese);
export type MsgKey = keyof typeof english;
