import { area } from "./i18n";
import { StorageRefusal } from "./storagePlaces";
import en from "../locales/en/storage.json";
import zh from "../locales/zh-CN/storage.json";

export const st = area(en, zh);

/** Why nothing was removed, for the person. */
export function refusal(error: unknown, otherwise: string): string {
  const code = error instanceof StorageRefusal ? error.message : "";
  if (code === "at_work") return st("atWork");
  return code === "cannot_tell" ? st("cannotTell") : otherwise;
}
