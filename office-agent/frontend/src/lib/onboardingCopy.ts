import { area } from "./i18n";
import english from "../locales/en/onboarding.json";
import chinese from "../locales/zh-CN/onboarding.json";

export const copy = area(english, chinese);
export type CopyKey = keyof typeof english;
