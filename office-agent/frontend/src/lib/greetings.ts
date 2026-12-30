import { area } from "./i18n";
import en from "../locales/en/greetings.json";
import zh from "../locales/zh-CN/greetings.json";

export const greet = area(en, zh);
export type GreetingKey = keyof typeof en;

// Keep the English catalog order for both languages, even if translations are reordered.
const keys = Object.keys(en) as GreetingKey[];
const group = (prefix: string) => keys.filter((key) => key.startsWith(prefix));
const seasons = ["winter", "spring", "summer", "autumn"].map(group);
const anytime = group("anytime");
const weekdays = [group("weekend"), group("monday"), [], [], [], group("friday"), group("weekend")];
const times = ["morning", "afternoon", "evening", "night"].map(group);

function choices(date: Date) {
  const hour = date.getHours();
  const period = hour < 5 || hour >= 23 ? 3 : hour < 12 ? 0 : hour < 18 ? 1 : 2;
  const season = Math.floor(((date.getMonth() + 1) % 12) / 3);
  return [...times[period], ...anytime, ...weekdays[date.getDay()], ...seasons[season]];
}

export function poolForTime(date: Date) {
  return choices(date).map((key) => greet(key));
}

/** Keep the selected key across a language change and avoid repeating it on the next visit. */
export function chooseGreeting(date: Date, name: string, random: () => number, avoid: string) {
  const fits = choices(date).filter((key) => name.trim() !== "" || !en[key].includes("{name}"));
  const fresh = fits.filter((key) => key !== avoid);
  const pool = fresh.length ? fresh : fits;
  return pool[Math.min(Math.floor(random() * pool.length), pool.length - 1)];
}

export function pickGreeting(date: Date, name: string, random: () => number = Math.random, avoid = "") {
  const who = name.trim();
  const previous = avoid && choices(date).find((key) => greet(key, { name: who }) === avoid);
  return greet(chooseGreeting(date, name, random, previous ?? ""), { name: who });
}
