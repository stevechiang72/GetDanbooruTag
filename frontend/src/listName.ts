/** The longest list name the server accepts (TAG_LIST_NAME_LIMIT). */
export const LIST_NAME_LIMIT = 60;

/** The suggested name of a copy: 「名稱 副本」, then 「名稱 副本 2」… until no list has it. */
export function copyName(name: string, taken: string[]) {
  for (let index = 1; ; index++) {
    // A long name gives way, never the 「副本」 that tells the two lists apart.
    const suffix = index === 1 ? " 副本" : ` 副本 ${index}`;
    const candidate = name.slice(0, LIST_NAME_LIMIT - suffix.length) + suffix;
    if (!taken.includes(candidate)) return candidate;
  }
}
