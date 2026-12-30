import { area } from "./i18n";
import en from "../locales/en/navigation.json";
import zh from "../locales/zh-CN/navigation.json";

export const navCopy = area(en, zh);
export type NavigationKey = keyof typeof en;
