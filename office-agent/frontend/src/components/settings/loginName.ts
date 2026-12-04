/** The secret's name for a new login on `site`: what the assistant calls it, unique among `taken`. */
export function loginName(site: string, taken: Set<string>): string {
  const base = `LOGIN_${site.toUpperCase().replace(/[^A-Z0-9]+/g, "_").replace(/^_+|_+$/g, "")}`.slice(0, 60);
  let name = base;
  for (let n = 2; taken.has(name); n++) name = `${base}_${n}`;
  return name;
}
