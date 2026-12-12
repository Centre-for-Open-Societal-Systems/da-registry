'use client';

import { useCallback, useEffect, useMemo, useRef, useState, type UIEvent } from 'react';
import { useSelector } from 'react-redux';
import { getValueByPath, useBaseWidget, useWidgetContext, type WidgetRootState } from '@openg2p/registry-widgets';
import { codeOf, entryAt } from './geoChain';

type Config = Record<string, any>;
type Person = { id: string; name: string; position: string };
type Filter = Record<string, unknown>;
type Rank = {
    field?: string;
    ranks?: string[][];
    location?: { hierarchy?: string; levels?: Record<string, string>; default?: string };
    // The place at which people report to a designation, where it is not the
    // designation's own level (a senior DA is reported to from the whole Woreda).
    match?: Record<string, string>;
};
// One request per group of designations that work at the same level, nearest rank first.
type Group = { codes: string[]; filter: Filter };

const NONE = 'none';
const ACTIVE = { record_status: { eq: 'ACTIVE' } };

const LABELS: Record<string, string> = {
    reports_to_choose: 'Choose a person',
    reports_to_change: 'Change',
    reports_to_clear: 'Clear',
    reports_to_title: 'Choose the person this one reports to',
    reports_to_search: 'ID or name',
    reports_to_all_positions: 'All designations',
    reports_to_id: 'ID',
    reports_to_name: 'Name',
    reports_to_position: 'Designation',
    reports_to_their_name: 'Reports to (name)',
    reports_to_their_position: 'Reports to (designation)',
    reports_to_not_found: 'Not found',
    reports_to_loading: 'Loading…',
    reports_to_failed: 'The list could not be loaded. Close this window and try again.',
    reports_to_unknown: 'No one in the register has the ID {id}. Choose the person again.',
    reports_to_cancel: 'Cancel',
    reports_to_choose_designation: 'Choose the designation first.',
    reports_to_choose_location: 'Choose the work location to see the people above this one in it.',
    reports_to_other_places: 'Show people from other places',
    reports_to_reason: 'Reason',
    reports_to_reason_hint: 'This person works in another place. Say why this one reports to them.',
    reports_to_reason_placeholder: 'For example: Woreda supervisor on leave',
    reports_to_reason_missing: 'Give the reason, or choose a person of this place.',
    reports_to_other_place: 'Other place',
};

// The longest reason the API takes (reporting_line.py).
const REASON_MAX = 200;

const field = (row: Record<string, any>, name: string): string => {
    const found = Array.isArray(row.display_fields)
        ? row.display_fields.find((f: Record<string, any>) => f?.field_name === name)
        : null;
    return found?.value == null ? '' : String(found.value);
};

const person = (row: Record<string, any>): Person => ({
    id: String(row.functional_record_id ?? ''),
    name: String(row.record_name ?? ''),
    position: field(row, 'position'),
});

async function post(url: string, body: Record<string, unknown>): Promise<any> {
    const { withCsrfHeaders } = await import('@/shared/utils/csrf');
    const response = await fetch(url, {
        method: 'POST',
        headers: withCsrfHeaders('POST', { 'Content-Type': 'application/json' }),
        credentials: 'include',
        body: JSON.stringify(body),
    });
    if (!response.ok) throw new Error(String(response.status));
    return response.json();
}

/**
 * "Reports to": the DA-ID of the person this one reports to, chosen from the
 * register. The box opens a list of the people in the register, ten at a time
 * (scroll for more), narrowed by an ID or a name and by position. Choosing
 * one stores their DA-ID and shows their name and position under the box, as
 * "Reports to (name)" and "Reports to (designation)" so they are not read as the
 * record's own; they are read from the register each time, not stored, so
 * they follow that person's record.
 *
 * Metadata:
 *   widget: "oan-reports-to"
 *   widget-data-path: "<register_id>.reports_to", or with a reason for another
 *     place (the DA form): {value: "<register_id>.reports_to",
 *     reason: "<register_id>.reports_to_reason"}
 *   oan-lookup: {register_id, page_size (default 10), position_attribute}
 *   oan-reports-to-rank (optional, the DA form: 97c_designation_location_reporting.sql):
 *     {field: "<register_id>.position",
 *      ranks: [["DEVELOPMENT_AGENT"], ["SENIOR_DA"], ..., ["ADMIN"]],
 *      match: {SENIOR_DA: "woreda"} (optional: the level at which people
 *        report to that designation, over its own work level),
 *      location: {hierarchy: "<register_id>.geo_code_hierarchy_json", levels, default}}
 * The list is the register's own search (the staff UI's /api/register/records),
 * so a user sees the people their role lets them see.
 *
 * With "oan-reports-to-rank" the list holds only the active people of a
 * higher designation ("ranks", lowest first; one group is one rank) who work
 * in this record's place at their own level ("levels": a supervisor in the
 * same Woreda, an executive officer in the same Zone; "none": anywhere; "match"
 * widens it: a senior DA works in a Kebele and is chosen from the whole Woreda). The
 * designation and the location are read from the form as they are filled in.
 * A designation or a location that changes leaves out a person chosen before
 * who no longer fits. The API checks the same rule (reporting_line.py).
 *
 * Someone in another place (with a "reason" in the data path): the popup's
 * "Show people from other places" lists the people of a higher designation
 * anywhere. A person chosen who does not work in this record's place needs a
 * reason (at most 200 characters), asked for under their name and designation
 * and shown on the record page as "Other place: <reason>". Choosing a person
 * of this place, or none, clears the reason. A designation or a location that
 * changes keeps a person of another place who has a reason, as long as their
 * designation is still above this one.
 */
export function ReportsToWidget({ config }: { config: Config }) {
    const { value, onChange, error, touched, isVisible, isEnabled, isRequired } = useBaseWidget({ config: config as never });
    const { t, schemaData } = useWidgetContext();
    const lookup = (config['oan-lookup'] ?? {}) as { register_id?: string; page_size?: number; position_attribute?: string };
    const registerId = lookup.register_id ?? '';
    const pageSize = Number(lookup.page_size ?? 10);
    const readonly = !!config['widget-readonly'];
    const chosenId = value == null ? '' : String(value).trim();
    // The person chosen now, for an answer that comes back after another choice.
    const latestId = useRef(chosenId);
    latestId.current = chosenId;
    // False once the widget is gone (Cancel, another tab): a late answer then
    // writes nothing into the form.
    const mounted = useRef(true);
    useEffect(() => {
        mounted.current = true;
        return () => {
            mounted.current = false;
        };
    }, []);
    // Where the reason for another place is written, when the form has one.
    const dataPath = config['widget-data-path'];
    const reasonPath = dataPath && typeof dataPath === 'object' ? String((dataPath as Record<string, unknown>).reason ?? '') : '';
    // The record's own DA-ID: a person does not report to themselves.
    const ownId = String((schemaData as Record<string, any> | undefined)?.[registerId]?.functional_record_id ?? '');

    // Who may be chosen: the rule, and the designation and location the form holds now.
    const rank = config['oan-reports-to-rank'] as Rank | undefined;
    const values = useSelector((state: WidgetRootState) => state.widget.values);
    const fromForm = (path: string | undefined, blankFallsBack: boolean): unknown => {
        if (!path) return undefined;
        const inForm = getValueByPath(values, path);
        // null is a value the form cleared; only a value never set is read from the record.
        const unset = inForm === undefined || (blankFallsBack && (inForm === null || inForm === ''));
        return unset ? getValueByPath(schemaData ?? {}, path) : inForm;
    };
    const recordPosition = String(fromForm(rank?.field, true) ?? '');
    const reasonValue = fromForm(reasonPath || undefined, false);
    const reason = reasonValue == null ? '' : String(reasonValue);
    const chain = fromForm(rank?.location?.hierarchy, false);
    const ranks = Array.isArray(rank?.ranks) ? rank.ranks : [];
    const mine = ranks.findIndex((group) => Array.isArray(group) && group.includes(recordPosition));
    // Without the rule, or for a designation it does not name, anyone may be chosen (as before).
    const ruled = !!rank && ranks.length > 0 && (!recordPosition || mine >= 0);
    // The lists below are compared by value: the form hands out new objects on every change.
    const allowed = useMemo(
        () => (ruled && mine >= 0 ? ranks.slice(mine + 1).flat().map(String) : []),
        [ruled, mine, JSON.stringify(ranks)],
    );
    // The requests, one per level, and whether a level could not be asked for
    // because the location does not reach it yet.
    const { groups, locationMissing } = useMemo(() => {
        const levels = rank?.location?.levels ?? {};
        const fallback = String(rank?.location?.default ?? NONE).toLowerCase();
        const byLevel = new Map<string, string[]>();
        for (const code of allowed) {
            const level = String(rank?.match?.[code] ?? levels[code] ?? fallback).toLowerCase();
            byLevel.set(level, [...(byLevel.get(level) ?? []), code]);
        }
        const out: Group[] = [];
        let missing = false;
        byLevel.forEach((codes, level) => {
            if (level === NONE) {
                out.push({ codes, filter: { position: { in: codes }, ...ACTIVE } });
                return;
            }
            const id = entryAt(chain, level)?.level_value_id;
            if (!id) {
                missing = true;
                return;
            }
            out.push({ codes, filter: { position: { in: codes }, [`${level}_code`]: { eq: codeOf(id) }, ...ACTIVE } });
        });
        return { groups: out, locationMissing: missing };
    }, [allowed, JSON.stringify(rank?.location ?? null), JSON.stringify(rank?.match ?? null), JSON.stringify(chain ?? null)]);
    // Another place may be chosen: the form stores a reason, and the rule says who is above.
    const otherPlaces = !!reasonPath && ruled && mine >= 0;
    // "Show people from other places": one request per rank above, nearest
    // first, without the place.
    const anywhere = useMemo<Group[]>(
        () =>
            otherPlaces
                ? ranks.slice(mine + 1).map((g) => {
                      const codes = g.map(String);
                      return { codes, filter: { position: { in: codes }, ...ACTIVE } };
                  })
                : [],
        [otherPlaces, mine, JSON.stringify(ranks)],
    );
    // Changes when the people who fit change: the codes at the candidates'
    // levels, not the whole location (a Kebele left out of a supervisor's
    // location changes nothing for an executive officer above them).
    const fitKey = ruled ? JSON.stringify([recordPosition, groups.map((g) => g.filter)]) : '';

    const label = useCallback(
        (key: string, params?: Record<string, unknown>) => {
            const fallback = LABELS[key] ?? key;
            const text = t ? t(key, { defaultValue: fallback, ...params }) : fallback;
            const shown = !text || text === key ? fallback : text;
            return params ? shown.replace(/\{(\w+)\}/g, (_, name) => String(params[name] ?? '')) : shown;
        },
        [t],
    );
    const title = config['widget-label'] ? label(String(config['widget-label'])) : '';

    // Position codes as the list shows them ("SENIOR_DA" -> "Senior DA").
    const [positions, setPositions] = useState<{ code: string; name: string }[]>([]);
    useEffect(() => {
        if (!lookup.position_attribute) return;
        let current = true;
        post('/api/attributes/values', { attribute_id: lookup.position_attribute, page_size: 500 })
            .then((rows) => {
                if (!current || !Array.isArray(rows)) return;
                setPositions(rows.map((r: Record<string, any>) => ({ code: String(r.value_id ?? ''), name: String(r.value_display ?? r.value_id ?? '') })));
            })
            .catch(() => undefined);
        return () => {
            current = false;
        };
    }, [lookup.position_attribute]);
    const positionName = (code: string) => positions.find((p) => p.code === code)?.name ?? code;

    // The chosen person, read from the register by the stored DA-ID.
    const [chosen, setChosen] = useState<Person | null>(null);
    const [unknown, setUnknown] = useState(false);
    useEffect(() => {
        if (!chosenId) {
            setChosen(null);
            setUnknown(false);
            return;
        }
        if (chosen?.id === chosenId) return;
        let current = true;
        post('/api/register/records', { register_id: registerId, current_page: 1, page_size: 5, search_text: chosenId })
            .then((body) => {
                if (!current) return;
                const row = (body?.records ?? []).find((r: Record<string, any>) => String(r.functional_record_id) === chosenId);
                setChosen(row ? person(row) : null);
                setUnknown(!row);
            })
            .catch(() => undefined);
        return () => {
            current = false;
        };
        // `chosen` is left out on purpose: it is set here, and by choosing a person.
    }, [chosenId, registerId]);

    // Whether a person works in this record's place at their own level: found
    // by the place's requests. A level the location does not reach yet does not fit.
    const fitsHere = useCallback(
        async (id: string, code: string): Promise<boolean> => {
            const asked = code ? groups.filter((g) => g.codes.includes(code)) : groups;
            if (asked.length === 0) return false;
            const bodies = await Promise.all(
                asked.map((g) =>
                    post('/api/register/records', {
                        register_id: registerId,
                        current_page: 1,
                        page_size: 5,
                        search_text: id,
                        filter_by: JSON.stringify(g.filter),
                    }),
                ),
            );
            return bodies.some((body) => (body?.records ?? []).some((r: Record<string, any>) => String(r.functional_record_id) === id));
        },
        [groups, registerId],
    );

    // Whether the person chosen is from another place: the reason box shows then.
    // null while it is not known. Not asked on a read-only form: it shows any reason stored.
    const [outside, setOutside] = useState<boolean | null>(null);
    useEffect(() => {
        if (readonly || !otherPlaces || !chosenId) {
            setOutside(false);
            return;
        }
        if (!chosen || chosen.id !== chosenId || !allowed.includes(chosen.position)) return;
        let current = true;
        fitsHere(chosenId, chosen.position)
            .then((fits) => current && setOutside(!fits))
            .catch(() => undefined);
        return () => {
            current = false;
        };
    }, [readonly, otherPlaces, chosenId, chosen?.id, chosen?.position, fitKey, fitsHere]);

    // The person and the reason, together where the form stores a reason.
    const write = (id: string | null, why: string | null) => {
        if (!reasonPath) onChange(id);
        else onChange(id === null ? null : { value: id, reason: why });
    };

    // The list in the popup.
    const [open, setOpen] = useState(false);
    const [wide, setWide] = useState(false);
    const [searchText, setSearchText] = useState('');
    const [position, setPosition] = useState('');
    const [rows, setRows] = useState<Person[]>([]);
    const [group, setGroup] = useState(0);
    const [page, setPage] = useState(1);
    const [pages, setPages] = useState(1);
    const [loading, setLoading] = useState(false);
    const [failed, setFailed] = useState(false);
    const request = useRef(0);

    // What the list asks for: without the rule, one request (narrowed by the
    // designation chosen in the popup); with it, the groups of designations
    // above this one, the popup's designation keeping only its own group.
    const filters = useMemo<(Filter | null)[]>(() => {
        if (!ruled) return [position ? { position: { eq: position } } : null];
        const asked = wide && otherPlaces ? anywhere : groups;
        if (!position) return asked.map((g) => g.filter);
        return asked.filter((g) => g.codes.includes(position)).map((g) => ({ ...g.filter, position: { eq: position } }));
    }, [ruled, groups, anywhere, wide, otherPlaces, position]);

    // Page `pageNumber` of the request `groupIndex`; the requests are read one
    // after the other, so the list scrolls on from one group into the next.
    const load = useCallback(
        async (text: string, list: (Filter | null)[], groupIndex: number, pageNumber: number) => {
            const mine = ++request.current;
            const first = groupIndex === 0 && pageNumber === 1;
            if (list.length === 0) {
                setRows([]);
                setGroup(0);
                setPage(1);
                setPages(1);
                setLoading(false);
                setFailed(false);
                return;
            }
            setLoading(true);
            setFailed(false);
            try {
                const filter = list[groupIndex];
                const body = await post('/api/register/records', {
                    register_id: registerId,
                    current_page: pageNumber,
                    page_size: pageSize,
                    search_text: text.trim(),
                    filter_by: filter ? JSON.stringify(filter) : '',
                });
                if (mine !== request.current) return;
                const found = (body?.records ?? []).map(person).filter((p: Person) => p.id && p.id !== ownId);
                const total = Number(body?.pagination?.number_of_pages ?? 1);
                setRows((before) => (first ? found : [...before, ...found.filter((p: Person) => !before.some((b) => b.id === p.id))]));
                setGroup(groupIndex);
                setPage(pageNumber);
                setPages(Number.isFinite(total) && total > 0 ? total : 1);
            } catch {
                if (mine !== request.current) return;
                if (first) setRows([]);
                setFailed(true);
            } finally {
                if (mine === request.current) setLoading(false);
            }
        },
        [registerId, pageSize, ownId],
    );
    // The next page to read: of this request, else the first of the next one.
    const next = page < pages ? [group, page + 1] : group < filters.length - 1 ? [group + 1, 1] : null;
    const loadNext = () => {
        if (next) load(searchText, filters, next[0], next[1]);
    };

    // Opening shows the first ten; typing or choosing a position narrows them.
    useEffect(() => {
        if (!open) return;
        const timer = setTimeout(() => load(searchText, filters, 0, 1), searchText ? 300 : 0);
        return () => clearTimeout(timer);
    }, [open, searchText, filters, load]);

    // The list loads more as it is scrolled to its end. A page that does not
    // fill it (the record's own row is left out, or a filter leaves a few)
    // gives nothing to scroll, so the next page is fetched until it fills or
    // there is no more.
    const list = useRef<HTMLDivElement>(null);
    useEffect(() => {
        const box = list.current;
        if (!open || loading || failed || !next || !box) return;
        if (box.scrollHeight <= box.clientHeight) load(searchText, filters, next[0], next[1]);
    }, [open, loading, failed, group, page, pages, rows.length, searchText, filters, load]);

    // A designation or a location that changes may leave out the person
    // chosen before. The first values the form holds (the record, or a draft
    // as it loads) are taken as they are; a person chosen by hand fits.
    const fitBefore = useRef<{ key: string; id: string } | null>(null);
    useEffect(() => {
        const before = fitBefore.current;
        fitBefore.current = { key: fitKey, id: chosenId };
        if (!ruled || !recordPosition || !chosenId || !before || before.id !== chosenId || before.key === fitKey) return;
        const drop = () => {
            setChosen(null);
            setUnknown(false);
            write(null, null);
        };
        if (chosen && chosen.id === chosenId && chosen.position && !allowed.includes(chosen.position)) {
            drop();
            return;
        }
        if (otherPlaces && reason.trim()) {
            // A person of another place, with the reason: the place does not
            // decide. Once they fit it, the reason is not needed.
            let current = true;
            fitsHere(chosenId, chosen && chosen.id === chosenId ? chosen.position : '')
                .then((fits) => {
                    if (current && fits) write(chosenId, null);
                })
                .catch(() => undefined);
            return () => {
                current = false;
            };
        }
        const asked = chosen && chosen.id === chosenId ? groups.filter((g) => g.codes.includes(chosen.position)) : groups;
        if (asked.length === 0) {
            // Not a designation above this one, or its level is not in the location yet.
            if (!locationMissing) drop();
            return;
        }
        let current = true;
        Promise.all(
            asked.map((g) =>
                post('/api/register/records', {
                    register_id: registerId,
                    current_page: 1,
                    page_size: 5,
                    search_text: chosenId,
                    filter_by: JSON.stringify(g.filter),
                }),
            ),
        )
            .then((bodies) => {
                if (!current) return;
                const fits = bodies.some((body) =>
                    (body?.records ?? []).some((r: Record<string, any>) => String(r.functional_record_id) === chosenId),
                );
                if (!fits) drop();
            })
            .catch(() => undefined);
        return () => {
            current = false;
        };
        // Only a change of what fits asks again; `chosen` and `onChange` follow it.
    }, [fitKey, chosenId, ruled, recordPosition]);

    useEffect(() => {
        if (!open) return;
        const onKey = (event: KeyboardEvent) => {
            if (event.key === 'Escape') setOpen(false);
        };
        document.addEventListener('keydown', onKey);
        return () => document.removeEventListener('keydown', onKey);
    }, [open]);

    const openList = () => {
        setSearchText('');
        setPosition('');
        setRows([]);
        // Open on other places when the person chosen is from one.
        setWide(otherPlaces && outside === true);
        setOpen(true);
    };
    const choose = (p: Person) => {
        setChosen(p);
        setUnknown(false);
        setOpen(false);
        if (!otherPlaces || !wide) {
            // From this place's list (or no place rule): no reason.
            setOutside(false);
            write(p.id, null);
            return;
        }
        // From the list of every place: a reason typed before is kept until
        // the person turns out to be of this place. Not known until the answer
        // comes; an answer for a person no longer chosen is left out.
        setOutside(null);
        write(p.id, reason.trim() ? reason : null);
        fitsHere(p.id, p.position)
            .then((fits) => {
                if (!mounted.current || latestId.current !== p.id) return;
                setOutside(!fits);
                if (fits) write(p.id, null);
            })
            .catch(() => undefined);
    };
    const onScroll = (event: UIEvent<HTMLDivElement>) => {
        const box = event.currentTarget;
        if (!loading && next && box.scrollTop + box.clientHeight >= box.scrollHeight - 24) {
            loadNext();
        }
    };

    if (isVisible === false) return null;

    const errors = Array.isArray(error) ? error : [];
    const empty = isRequired && !chosenId;
    const line = (name: string, text: string) => (
        <div className="mb-[10px] TextDisplayWidget flex flex-col sm:flex-row sm:items-start">
            <div className="text-base text-gray-600 font-medium md:min-w-[120px] sm:pr-4 mb-1 sm:mb-0 owt-field-label">{name}:</div>
            <div className="flex-1">
                <div className="text-base text-gray-900 font-medium">{text}</div>
            </div>
        </div>
    );
    const details = chosen ? (
        <>
            {line(label('reports_to_their_name'), chosen.name)}
            {line(label('reports_to_their_position'), positionName(chosen.position))}
        </>
    ) : null;
    // The reason box: for a person of another place (or, until that is known, one with a reason).
    const askReason = !!reasonPath && !!chosenId && (outside === true || (outside === null && !!reason.trim()));
    const reasonMissing = askReason && !reason.trim();

    if (readonly) {
        return (
            <div className="oan-reports-to">
                {line(title, chosenId)}
                {details}
                {chosenId && reason.trim() && line(label('reports_to_other_place'), reason.trim())}
            </div>
        );
    }

    return (
        <div className="oan-reports-to">
            <style>{`
                .oan-reports-to-box { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
                .oan-reports-to-value { min-width: 180px; height: 30px; padding: 0 12px; border: 1px solid #000; border-radius: 10px; background: #fff; text-align: left; font-size: 16px; cursor: pointer; box-shadow: 0 1px 2px rgba(0,0,0,.05); }
                .oan-reports-to-value.is-empty { color: #6b7280; }
                .oan-reports-to-value.is-missing { border-color: #dc2626; }
                .oan-reports-to-value:disabled { background: #f3f4f6; cursor: not-allowed; }
                .oan-reports-to-link { background: none; border: 0; padding: 0; font-size: 14px; text-decoration: underline; cursor: pointer; color: inherit; }
                .oan-reports-to-error { color: #dc2626; font-size: 12px; margin: 2px 0 8px; }
                .oan-reports-to-overlay { position: fixed; inset: 0; background: rgba(0,0,0,.45); z-index: 1000; display: flex; align-items: center; justify-content: center; padding: 16px; }
                .oan-reports-to-modal { background: #fff; border-radius: 12px; width: min(760px, 100%); max-height: min(620px, 90vh); display: flex; flex-direction: column; box-shadow: 0 20px 40px rgba(0,0,0,.25); color: #111827; }
                .oan-reports-to-head { padding: 16px 20px 12px; font-size: 18px; font-weight: 600; }
                .oan-reports-to-filters { display: flex; gap: 12px; padding: 0 20px 12px; flex-wrap: wrap; }
                .oan-reports-to-filters input, .oan-reports-to-filters select { height: 34px; padding: 0 10px; border: 1px solid #9ca3af; border-radius: 8px; font-size: 15px; background: #fff; }
                .oan-reports-to-filters input { flex: 1 1 220px; }
                .oan-reports-to-filters select { flex: 0 1 220px; }
                .oan-reports-to-list { overflow-y: auto; border-top: 1px solid #e5e7eb; border-bottom: 1px solid #e5e7eb; height: 372px; }
                .oan-reports-to-row, .oan-reports-to-columns { display: grid; grid-template-columns: 170px 1fr 200px; gap: 12px; padding: 0 20px; align-items: center; text-align: left; width: 100%; }
                .oan-reports-to-columns { height: 36px; font-size: 13px; font-weight: 600; color: #4b5563; background: #f3f4f6; position: sticky; top: 0; }
                .oan-reports-to-row { height: 33px; font-size: 15px; background: #fff; border: 0; border-bottom: 1px solid #f3f4f6; cursor: pointer; }
                .oan-reports-to-row:hover, .oan-reports-to-row:focus { background: #ecfdf5; outline: none; }
                .oan-reports-to-row.is-chosen { background: #d1fae5; }
                .oan-reports-to-row span, .oan-reports-to-columns span { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
                .oan-reports-to-note { padding: 18px 20px; font-size: 15px; color: #4b5563; }
                .oan-reports-to-foot { padding: 12px 20px; display: flex; justify-content: flex-end; }
                .oan-reports-to-foot button { height: 34px; padding: 0 16px; border: 1px solid #000; border-radius: 8px; background: #fff; font-weight: 600; cursor: pointer; }
                .oan-reports-to-wide { display: flex; align-items: center; gap: 8px; padding: 0 20px 12px; font-size: 15px; cursor: pointer; }
                .oan-reports-to-wide input { width: 16px; height: 16px; cursor: pointer; }
                .oan-reports-to-reason textarea { width: 100%; min-height: 60px; padding: 6px 12px; border: 1px solid #000; border-radius: 10px; font-size: 16px; resize: vertical; background: #fff; }
                .oan-reports-to-reason textarea.is-missing { border-color: #dc2626; }
                .oan-reports-to-reason textarea:disabled { background: #f3f4f6; cursor: not-allowed; }
                .oan-reports-to-hint { color: #4b5563; font-size: 13px; margin: 0 0 4px; }
                .oan-reports-to-count { color: #6b7280; font-size: 12px; text-align: right; }
                @media (max-width: 640px) {
                    .oan-reports-to-row, .oan-reports-to-columns { grid-template-columns: 120px 1fr; }
                    .oan-reports-to-row span:nth-child(3), .oan-reports-to-columns span:nth-child(3) { display: none; }
                }
            `}</style>
            <div className="mb-[10px]">
                <div className="flex flex-col sm:flex-row sm:items-start">
                    <label className="flex items-baseline min-w-0 max-w-full owt-field-label text-base font-medium text-gray-700 md:min-w-[120px] sm:pr-4 sm:pt-1 mb-1 sm:mb-0">
                        <span>{title}</span>
                        {isRequired && <span style={{ color: '#dc2626', marginLeft: 4 }}>*</span>}
                    </label>
                    <div className="flex-1 min-w-0">
                        <div className="oan-reports-to-box">
                            <button
                                type="button"
                                className={`oan-reports-to-value${chosenId ? '' : ' is-empty'}${empty || unknown ? ' is-missing' : ''}`}
                                onClick={openList}
                                disabled={isEnabled === false}
                                aria-haspopup="dialog"
                            >
                                {chosenId || label('reports_to_choose')}
                            </button>
                            {chosenId && isEnabled !== false && (
                                <>
                                    <button type="button" className="oan-reports-to-link" onClick={openList}>
                                        {label('reports_to_change')}
                                    </button>
                                    <button
                                        type="button"
                                        className="oan-reports-to-link"
                                        onClick={() => {
                                            setChosen(null);
                                            setUnknown(false);
                                            setOutside(false);
                                            write(null, null);
                                        }}
                                    >
                                        {label('reports_to_clear')}
                                    </button>
                                </>
                            )}
                        </div>
                        {unknown && <div className="oan-reports-to-error">{label('reports_to_unknown', { id: chosenId })}</div>}
                        {touched && errors.length > 0 && <div className="oan-reports-to-error">{errors.join(' ')}</div>}
                    </div>
                </div>
            </div>
            {details}
            {askReason && (
                <div className="mb-[10px] oan-reports-to-reason">
                    <div className="flex flex-col sm:flex-row sm:items-start">
                        <label
                            htmlFor={`${config['widget-id'] ?? 'reports_to'}-reason`}
                            className="flex items-baseline min-w-0 max-w-full owt-field-label text-base font-medium text-gray-700 md:min-w-[120px] sm:pr-4 sm:pt-1 mb-1 sm:mb-0"
                        >
                            <span>{label('reports_to_reason')}</span>
                            <span style={{ color: '#dc2626', marginLeft: 4 }}>*</span>
                        </label>
                        <div className="flex-1 min-w-0">
                            <div className="oan-reports-to-hint">{label('reports_to_reason_hint')}</div>
                            <textarea
                                id={`${config['widget-id'] ?? 'reports_to'}-reason`}
                                className={reasonMissing ? 'is-missing' : ''}
                                value={reason}
                                maxLength={REASON_MAX}
                                placeholder={label('reports_to_reason_placeholder')}
                                disabled={isEnabled === false}
                                onChange={(e) => write(chosenId, e.target.value === '' ? null : e.target.value.slice(0, REASON_MAX))}
                                onBlur={() => {
                                    const trimmed = reason.trim();
                                    if (trimmed !== reason) write(chosenId, trimmed || null);
                                }}
                            />
                            <div className="oan-reports-to-count">
                                {reason.length}/{REASON_MAX}
                            </div>
                            {reasonMissing && <div className="oan-reports-to-error">{label('reports_to_reason_missing')}</div>}
                        </div>
                    </div>
                </div>
            )}
            {open && (
                <div className="oan-reports-to-overlay" onMouseDown={(e) => e.target === e.currentTarget && setOpen(false)}>
                    <div className="oan-reports-to-modal" role="dialog" aria-modal="true" aria-label={label('reports_to_title')}>
                        <div className="oan-reports-to-head">{label('reports_to_title')}</div>
                        <div className="oan-reports-to-filters">
                            <input
                                autoFocus
                                value={searchText}
                                onChange={(e) => setSearchText(e.target.value)}
                                placeholder={label('reports_to_search')}
                                aria-label={label('reports_to_search')}
                            />
                            <select value={position} onChange={(e) => setPosition(e.target.value)} aria-label={label('reports_to_position')}>
                                <option value="">{label('reports_to_all_positions')}</option>
                                {(ruled ? positions.filter((p) => allowed.includes(p.code)) : positions).map((p) => (
                                    <option key={p.code} value={p.code}>
                                        {p.name}
                                    </option>
                                ))}
                            </select>
                        </div>
                        {otherPlaces && (
                            <label className="oan-reports-to-wide">
                                <input type="checkbox" checked={wide} onChange={(e) => setWide(e.target.checked)} />
                                <span>{label('reports_to_other_places')}</span>
                            </label>
                        )}
                        <div className="oan-reports-to-list" ref={list} onScroll={onScroll}>
                            <div className="oan-reports-to-columns">
                                <span>{label('reports_to_id')}</span>
                                <span>{label('reports_to_name')}</span>
                                <span>{label('reports_to_position')}</span>
                            </div>
                            {rows.map((p) => (
                                <button
                                    type="button"
                                    key={p.id}
                                    className={`oan-reports-to-row${p.id === chosenId ? ' is-chosen' : ''}`}
                                    onClick={() => choose(p)}
                                >
                                    <span>{p.id}</span>
                                    <span>{p.name}</span>
                                    <span>{positionName(p.position)}</span>
                                </button>
                            ))}
                            {ruled && !recordPosition && <div className="oan-reports-to-note">{label('reports_to_choose_designation')}</div>}
                            {ruled && recordPosition && locationMissing && !(wide && otherPlaces) && (
                                <div className="oan-reports-to-note">{label('reports_to_choose_location')}</div>
                            )}
                            {failed && <div className="oan-reports-to-note">{label('reports_to_failed')}</div>}
                            {!failed && !loading && rows.length === 0 && !(ruled && !recordPosition) && <div className="oan-reports-to-note">{label('reports_to_not_found')}</div>}
                            {loading && <div className="oan-reports-to-note">{label('reports_to_loading')}</div>}
                        </div>
                        <div className="oan-reports-to-foot">
                            <button type="button" onClick={() => setOpen(false)}>
                                {label('reports_to_cancel')}
                            </button>
                        </div>
                    </div>
                </div>
            )}
        </div>
    );
}
