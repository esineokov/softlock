// The names and labels of a level file, worded for a person. Pure functions over strings: no
// DOM, no Relate. Labels come from the graph (`open kitchen->cellar`, `go a->b#2`, `take key in
// hall`, `do pull_lever`) and stay the key everything is matched by; only what is shown is
// worded here. A text that does not look like one of them is shown exactly as it is.

const NAME = '[A-Za-z_][A-Za-z0-9_]*';
const EXIT = `(${NAME})->(${NAME})(?:#([0-9]+))?`;
const GO = new RegExp(`^go ${EXIT}$`);
const OPEN = new RegExp(`^open ${EXIT}$`);
const TAKE = new RegExp(`^take (${NAME}) in (${NAME})$`);
const DO = new RegExp(`^do (${NAME})$`);
const BOTH = new RegExp(`^(${NAME})<->(${NAME})$`);
const ANY_BOTH = new RegExp(`(?<![A-Za-z0-9_])(${NAME})<->(${NAME})`, 'g');
const ANY_EXIT = new RegExp(`(?<![A-Za-z0-9_])${EXIT}`, 'g');

export const pretty = (name) => String(name).replaceAll('_', ' ');
const sentence = (text) => text.charAt(0).toUpperCase() + text.slice(1);
// `a->b#2` is the second exit from a to b
const which = (n) => (n === undefined ? '' : ` (way ${n})`);

// A move as a button says it: the player stands in the room it starts from.
export function moveText(label) {
  let m;
  if ((m = GO.exec(label))) return `Go to ${pretty(m[2])}${which(m[3])}`;
  if ((m = OPEN.exec(label))) return `Open the door to ${pretty(m[2])}${which(m[3])}`;
  if ((m = TAKE.exec(label))) return `Take the ${pretty(m[1])}`;
  if ((m = DO.exec(label))) return sentence(pretty(m[1]));
  return String(label);
}

// The same move away from its room: a step of a route, a finding.
export function stepText(label) {
  let m;
  if ((m = GO.exec(label))) return `Go from ${pretty(m[1])} to ${pretty(m[2])}${which(m[3])}`;
  if ((m = OPEN.exec(label))) return `Open the door from ${pretty(m[1])} to ${pretty(m[2])}${which(m[3])}`;
  if ((m = TAKE.exec(label))) return `Take the ${pretty(m[1])} in ${pretty(m[2])}`;
  return moveText(label);
}

// An exit id, `kitchen->cellar`, as the way it is.
export const exitText = (id) => {
  const m = new RegExp(`^${EXIT}$`).exec(id);
  return m ? `the way from ${pretty(m[1])} to ${pretty(m[2])}${which(m[3])}` : String(id);
};

// A flag of a state: `open:kitchen->cellar` is an open door, any other flag is its own name.
export function flagText(flag) {
  const text = String(flag);
  if (!text.startsWith('open:')) return pretty(text);
  const both = BOTH.exec(text.slice(5)); // a door used from both sides
  if (both) return `door between ${pretty(both[1])} and ${pretty(both[2])} open`;
  const m = new RegExp(`^${EXIT}$`).exec(text.slice(5));
  return m ? `door to ${pretty(m[2])}${which(m[3])} open` : `door ${pretty(text.slice(5))} open`;
}

// Why a move is fatal, as Cypher's rows and the engine word it, with ids turned into words.
export function reasonText(reason) {
  return String(reason)
    .replace(ANY_BOTH, (_, a, b) => `the way between ${pretty(a)} and ${pretty(b)}`)
    .replace(ANY_EXIT, (id) => exitText(id))
    .replace(/'([A-Za-z_][A-Za-z0-9_]*)'/g, (_, name) => `“${pretty(name)}”`)
    .replace(/\b[A-Za-z0-9]+(?:_[A-Za-z0-9]+)+\b/g, pretty);
}

// What is carried, counted: `key ×2, rope`.
export function inventoryText(inv) {
  const count = new Map();
  for (const name of inv ?? []) count.set(name, (count.get(name) ?? 0) + 1);
  return [...count].map(([name, n]) => (n > 1 ? `${pretty(name)} ×${n}` : pretty(name))).join(', ');
}

// The name of a level in the selector: its title, or its file name made readable.
export function levelTitle(entry) {
  const m = /^gen-0*(\d+)$/.exec(entry.name);
  if (entry.generated && m) return `Generated level ${m[1]}`;
  return entry.title || sentence(pretty(entry.name).replaceAll('-', ' '));
}
