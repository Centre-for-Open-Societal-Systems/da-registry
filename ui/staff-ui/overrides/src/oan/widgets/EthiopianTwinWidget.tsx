'use client';

import { createElement, useEffect, useRef, useState } from 'react';
import { useDispatch, useSelector } from 'react-redux';
import {
    formatInCalendar,
    getValueByPath,
    useWidgetContext,
    setValue,
    setValueByPath,
    setValues,
    useWidgetEventBus,
    type WidgetRootState,
} from '@openg2p/registry-widgets';

/**
 * A read-only Ethiopian calendar value beside a Gregorian date. It follows the
 * field named by "widget-gregorian-field" and uses the same conversion and text
 * format as the Crop server's Ethiopian date helpers.
 *
 * "oan-parts-path": {"month": path, "year": path} names two stored numbers that
 * describe the same date. When staff change the date, they follow it, so that a
 * change request carries all three. Without a date they go back to what the
 * record had: a month and year known from an import are not lost.
 */
export function EthiopianTwinWidget({ config }: { config: Record<string, any> }) {
    const dispatch = useDispatch();
    const { t } = useWidgetContext();
    const eventBus = useWidgetEventBus();
    const values = useSelector((state: WidgetRootState) => state.widget.values);
    const source = String(config['widget-gregorian-field']);
    const path = config['widget-data-path'] as string | undefined;
    const widgetId = String(config['widget-id']);
    // A table dialog's field has no data path: values are kept by widget id, which ends with the column key.
    const date = path
        ? getValueByPath(values, source)
        : values[widgetId.slice(0, -String(config['column-key']).length) + source];
    const twin = (date && formatInCalendar(String(date), 'ethiopic')) || null;
    const stored = (path ? getValueByPath(values, path) : values[widgetId]) || null;
    const sourceField = source.split('.').at(-1) ?? source;
    const twinKey = String(config['column-key'] ?? `${sourceField}_ec`);
    const sourceWidgetId = widgetId.endsWith(twinKey)
        ? `${widgetId.slice(0, -twinKey.length)}${sourceField}`
        : sourceField;
    const [staffChange, setStaffChange] = useState<{ widgetId: string; value: unknown } | null>(null);
    const lastSeenSource = useRef<{ widgetId: string; date: unknown } | null>(null);
    const changedInSession = useRef(false);

    useEffect(() => eventBus?.subscribe('widget:change', (event) => {
        if (event.widgetId === sourceWidgetId) {
            setStaffChange({ widgetId: event.widgetId, value: event.value });
        }
    }), [eventBus, sourceWidgetId]);

    useEffect(() => {
        const previous = lastSeenSource.current;
        if (!previous || previous.widgetId !== widgetId) {
            lastSeenSource.current = { widgetId, date };
            changedInSession.current = false;
        } else if (!Object.is(previous.date, date)) {
            lastSeenSource.current = { widgetId, date };
            // WidgetProvider hydrates records with setValues. Only the platform's
            // widget:change event identifies a date change made by staff.
            if (staffChange?.widgetId === sourceWidgetId && Object.is(staffChange.value, date)) {
                changedInSession.current = true;
            }
        }

        const saveTwin = config['widget-twin-save'] === true && changedInSession.current;
        // DialogTableWidget seeds every configured column with null, even when
        // an existing row never had that field. Remove only an untouched
        // placeholder; an actual clear must keep null so it clears stored text.
        if (!changedInSession.current && !path && Object.prototype.hasOwnProperty.call(values, widgetId) && values[widgetId] === null) {
            dispatch(setValue({ widgetId, value: undefined as never }));
            return;
        }
        if (!saveTwin || stored === twin) return;
        dispatch(path ? setValues(setValueByPath({}, path, twin) as never) : setValue({ widgetId, value: twin }));
    }, [config, date, dispatch, path, sourceWidgetId, staffChange, stored, twin, values, widgetId]);

    const parts = config['oan-parts-path'] as { month: string; year: string } | undefined;
    const edit = useRef<{ month: unknown; year: unknown; date: unknown; seen: unknown; changed: boolean } | null>(null);
    useEffect(() => {
        if (!parts) return;
        const month = getValueByPath(values, parts.month) ?? null;
        const year = getValueByPath(values, parts.year) ?? null;
        const now = edit.current;
        const typed = now && staffChange !== now.seen && staffChange?.widgetId === sourceWidgetId && Object.is(staffChange.value, date);
        // What the record had, until staff change the date. The line on the record page is read-only between
        // two edits and stays there, so each edit starts with the record as it is then.
        if (config['widget-readonly'] === true || !now || (!now.changed && (!typed || Object.is(now.date, date)))) {
            edit.current = { month, year, date, seen: staffChange, changed: false };
            return;
        }
        // Once for each change of the date, never to win against another writer: that would not end.
        if (Object.is(now.date, date)) return;
        now.changed = true;
        now.date = date;
        const [ecYear, ecMonth] = twin ? twin.split('-').map(Number) : [now.year, now.month];
        if (month === ecMonth && year === ecYear) return;
        dispatch(setValues(setValueByPath(setValueByPath({}, parts.month, ecMonth), parts.year, ecYear) as never));
    }, [config, date, dispatch, parts, sourceWidgetId, staffChange, twin, values]);

    const labelKey = String(config['widget-label'] ?? '');
    const label = (labelKey && t?.(labelKey)) || labelKey;
    return createElement(
        'div',
        { className: 'mb-[10px] TextDisplayWidget flex flex-col sm:flex-row sm:items-start' },
        label && createElement('div', {
            className: 'text-base owt-field-label font-medium md:min-w-[120px] sm:pr-4 mb-1 sm:mb-0',
            title: label,
        }, `${label}:`),
        createElement('div', { className: 'flex-1' },
            createElement('div', {
                className: 'text-base owt-text font-medium',
                title: twin ?? '',
            }, twin ?? '')),
    );
}
