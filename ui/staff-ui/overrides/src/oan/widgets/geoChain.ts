// A stored location chain (geo_code_hierarchy_json): {hierarchy: [entry, ...],
// lowest_level_value_id}, from the country down, one entry per Master Data
// level. Read by GeoByPositionWidget (how far down the location goes) and
// ReportsToWidget (the place of the people a person may report to).

export type Entry = Record<string, any>;

export function entriesOf(chain: unknown): Entry[] {
    let value = chain;
    if (typeof value === 'string') {
        try {
            value = JSON.parse(value);
        } catch {
            return [];
        }
    }
    if (Array.isArray(value)) return value as Entry[];
    const hierarchy = (value as Record<string, any> | null)?.hierarchy;
    return Array.isArray(hierarchy) ? hierarchy : [];
}

export const levelOf = (entry: Entry) => String(entry?.level_mnemonic ?? entry?.level ?? '').toLowerCase();

/** The chain's entry at `level` ("woreda"), or undefined. */
export const entryAt = (chain: unknown, level: string): Entry | undefined =>
    entriesOf(chain).find((entry) => levelOf(entry) === level);

/** A level's code as the register's *_code columns hold it: "woreda-ET040301" -> "ET040301" (geo_codes.py). */
export function codeOf(levelValueId: unknown): string {
    const text = String(levelValueId ?? '').trim();
    const at = text.indexOf('-');
    return at < 0 ? text : text.slice(at + 1);
}
