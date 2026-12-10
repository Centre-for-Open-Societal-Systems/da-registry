'use client';

import { createElement, useCallback, useMemo, useState } from 'react';
import { useSelector } from 'react-redux';
import {
    DialogTableWidget,
    evaluateCondition,
    getValueByPath,
    normalizeOptionRules,
    useWidgetContext,
    type WidgetRootState,
} from '@openg2p/registry-widgets';
import { asList, documentUrl, fileLabel, isSerializedFile, openSerializedFile, type StoredFile } from './files';

type Config = Record<string, any>;

export const FILE_LIST_CELL = 'oan-file-list-cell';

const LABELS: Record<string, string> = {
    documents_view: 'View',
    documents_not_available: 'The file could not be opened. Try again.',
};

// "SENIOR_DA" -> "Senior da": a code is all the table's row has for a dropdown.
const readable = (value: unknown): string => {
    const text = String(value ?? '').trim();
    if (!/^[A-Z0-9_]+$/.test(text) || /^\d+$/.test(text)) return text;
    const words = text.replace(/_/g, ' ').toLowerCase();
    return words.charAt(0).toUpperCase() + words.slice(1);
};

// The conditions of the table's "require" actions. Any one that holds makes a
// row needed, as the API decides (required_fields.py, list_requires_row). The
// platform keeps only the last such action (a development agent would come out
// not required) and its table draws no label, so it never stars a table.
const requireConditions = (config: Config): Config[] =>
    normalizeOptionRules(config['widget-data-options'])
        .filter((rule) => rule.action === 'require' && rule.condition)
        .map((rule) => rule.condition as Config);

/**
 * The platform's table with "Add record", plus the files of its rows.
 *
 * The table shows a cell as text, except a select or a "parent-lookup" cell,
 * which it draws as a widget. So the table is handed the file column (type
 * "oan-file-list-cell") as a "parent-lookup" with widget-variant
 * "oan-file-list-cell": its cells then show the names of the row's files, and
 * its dialog field is the file list (both routed in register.ts). The section
 * metadata keeps "oan-file-list-cell", so a staff UI without this widget still
 * shows the file field, and the cell reads "Attached".
 *
 * Under the table this lists each row's files, by name, with a View button, on
 * the register page and on the form alike. A table without such a column, or
 * with no file, is the platform's table unchanged.
 *
 * A table that is required, or becomes required (widget-required, or one of
 * its "require" actions holds), shows its label with the red star above it
 * while it is being filled in; not in view mode. Education: while the position
 * is a development agent's or a senior DA's.
 *
 * Section metadata, on the file column (optional):
 *   widget-data-options: {rowLabelColumns: ["education_level", "passout_year"]}
 * names the columns that tell the rows apart; the first column is the default.
 */
export function RecordFilesTableWidget(props: { config: Config }) {
    const { config } = props;
    const { t, schemaData } = useWidgetContext();
    const values = useSelector((state: WidgetRootState) => state.widget.values);
    const [message, setMessage] = useState<string | null>(null);

    const label = useCallback(
        (key: string) => {
            const fallback = LABELS[key] ?? key;
            const text = t ? t(key, { defaultValue: fallback }) : fallback;
            return !text || text === key ? fallback : text;
        },
        [t],
    );

    const columns: Config[] = Array.isArray(config['widget-data-columns']) ? config['widget-data-columns'] : [];
    // A new config only when the metadata changes: the dialog's fields are
    // memoized on their column.
    const tableConfig = useMemo(() => {
        const list: Config[] = Array.isArray(config['widget-data-columns']) ? config['widget-data-columns'] : [];
        if (!list.some((column) => column.widget === FILE_LIST_CELL)) return config;
        return {
            ...config,
            'widget-data-columns': list.map((column) =>
                column.widget === FILE_LIST_CELL
                    ? { ...column, widget: 'parent-lookup', 'widget-variant': FILE_LIST_CELL }
                    : column,
            ),
        };
    }, [config]);

    // A condition reads the form's values; the saved record only for a field
    // the form does not hold. A position the user cleared is not looked up in
    // the record, so the star goes with it.
    const holds = (condition: Config) => {
        const inForm = getValueByPath(values, String(condition.field ?? '')) !== undefined;
        return evaluateCondition(condition as never, (inForm ? values : (schemaData ?? {})) as never);
    };
    const required = !config['widget-readonly']
        && (!!config['widget-required'] || requireConditions(config).some(holds));
    const tableLabel = String(config['widget-label'] ?? '');
    const grid = createElement(DialogTableWidget, { ...props, config: tableConfig } as never);
    // The platform's WidgetFieldLabel and RequiredAsterisk are not exported, so
    // this repeats their markup and classes (owt-field-required is the red star).
    const table = required && tableLabel ? (
        <div className="oan-required-table">
            <label className="flex items-baseline owt-field-label"
                   style={{ display: 'flex', alignItems: 'baseline', marginBottom: 8, fontFamily: 'Roboto, sans-serif' }}>
                <span>{t ? t(tableLabel, { defaultValue: tableLabel }) : tableLabel}</span>
                <span className="ml-1 shrink-0 owt-field-required" style={{ marginLeft: 4, flexShrink: 0 }}
                      aria-hidden="true">*</span>
            </label>
            {grid}
        </div>
    ) : grid;
    const fileColumn = columns.find((column) => column.widget === FILE_LIST_CELL);
    if (!fileColumn) return table;

    const path = String(config['widget-data-path'] ?? '');
    const stored = getValueByPath(values, path);
    const rows = (stored !== undefined ? stored : getValueByPath(schemaData ?? {}, path)) as unknown;
    const labelColumns: string[] = Array.isArray(fileColumn['widget-data-options']?.rowLabelColumns)
        ? fileColumn['widget-data-options'].rowLabelColumns
        : columns.slice(0, 1).map((column) => String(column['column-key']));

    const entries = (Array.isArray(rows) ? rows : [])
        .filter((row) => row && typeof row === 'object' && (row as Config).edit_action !== 'DELETE')
        .flatMap((row, rowIndex) => {
            const [first, ...rest] = labelColumns.map((key) => readable((row as Config)[key])).filter(Boolean);
            const rowLabel = first ? first + (rest.length ? ` (${rest.join(', ')})` : '') : `#${rowIndex + 1}`;
            return asList((row as Config)[String(fileColumn['column-key'])]).map((file, fileIndex) => {
                const fileName = (file as { name?: string }).name || 'file';
                const name = fileLabel(file);
                return {
                    key: `${rowIndex}-${fileIndex}`,
                    rowLabel,
                    file,
                    name,
                    // The file's own name, shown after a name the user gave it.
                    fileName: name === fileName ? '' : fileName,
                };
            });
        });
    if (!entries.length) return table;

    const view = async (file: unknown) => {
        setMessage(null);
        if (isSerializedFile(file)) {
            openSerializedFile(file);
            return;
        }
        const url = await documentUrl((file as StoredFile).document_id);
        if (url) window.open(url, '_blank', 'noopener');
        else setMessage(label('documents_not_available'));
    };

    const title = String(fileColumn['widget-label'] ?? '');
    return (
        <div className="oan-record-files">
            <style>{`
                .oan-record-files-list { margin-top: 12px; }
                .oan-record-files-title { font-weight: 500; margin-bottom: 8px; color: var(--owt-color-text, #111827); }
                .oan-record-files-row {
                    display: flex; align-items: center; gap: 12px; padding: 6px 0; font-size: 14px;
                    border-top: 1px solid var(--owt-widget-table-row-divider, #e5e7eb);
                }
                .oan-record-files-row:first-of-type { border-top: 0; }
                .oan-record-files-of { flex: 0 0 220px; color: var(--owt-widget-helptext-color, #6b7280); }
                .oan-record-files-name { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
                .oan-record-files-file { margin-left: 8px; font-size: 12px; color: var(--owt-widget-helptext-color, #6b7280); }
                .oan-record-files-row button {
                    height: 30px; padding: 0 12px; font-size: 14px; cursor: pointer; white-space: nowrap;
                    background: var(--owt-btn-secondary-bg, #fff); color: var(--owt-btn-secondary-color, #374151);
                    border: 1px solid var(--owt-color-primary-dark, #d1d5db); border-radius: 6px;
                }
                .oan-record-files-error { font-size: 12px; color: var(--owt-widget-error-color, #dc2626); margin-top: 8px; }
                @media (max-width: 640px) { .oan-record-files-of { flex-basis: 110px; } }
            `}</style>
            {table}
            <div className="oan-record-files-list">
                {title && <div className="oan-record-files-title">{title}</div>}
                {entries.map((entry) => (
                    <div key={entry.key} className="oan-record-files-row"
                         title={entry.fileName ? `${entry.name} (${entry.fileName})` : entry.name}>
                        <span className="oan-record-files-of">{entry.rowLabel}</span>
                        <span className="oan-record-files-name">
                            {entry.name}
                            {entry.fileName && <span className="oan-record-files-file">{entry.fileName}</span>}
                        </span>
                        <button type="button" onClick={() => void view(entry.file)}>{label('documents_view')}</button>
                    </div>
                ))}
                {message && <div className="oan-record-files-error" role="alert">{message}</div>}
            </div>
        </div>
    );
}
