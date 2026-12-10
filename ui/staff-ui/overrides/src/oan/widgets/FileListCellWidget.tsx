'use client';

import { useCallback, useRef, useState } from 'react';
import { useWidgetContext } from '@openg2p/registry-widgets';
import {
    accepts,
    acceptedTypes,
    asList,
    cleanTitle,
    documentUrl,
    fileLabel,
    isSerializedFile,
    isStored,
    openSerializedFile,
    serializeFile,
} from './files';

type Config = Record<string, any>;

type Props = {
    config: Config;
    value?: unknown;
    onChange?: (value: unknown) => void;
    onBlur?: () => void;
    isEnabled?: boolean;
};

const LABELS: Record<string, string> = {
    documents_add: 'Add file',
    documents_full: 'Up to {count} files can be attached here. Remove one to add another.',
    documents_view: 'View',
    documents_remove: 'Remove',
    documents_too_large: 'The file is larger than {size} MB. Choose a smaller file, or scan it again at a lower resolution.',
    documents_bad_type: '{name} cannot be attached here. Choose a {types} file.',
    documents_duplicate: '{name} is already attached to this record.',
    documents_not_available: 'The file could not be opened. Try again.',
    documents_name: 'Document name',
    documents_name_placeholder: 'For example BSc degree certificate',
    documents_name_required: 'Enter a name for this file.',
    documents_name_too_long: 'The name can be up to {count} characters.',
    documents_name_first: 'Enter the document name, then add its file.',
    documents_name_add: 'Add a name',
};

/**
 * Several files in one table cell: the certificates of one education &
 * professional record. The widget package's file widget cannot be used in a
 * table, and its section uploader does not cover files in table rows, so the
 * cell holds a list: a new file as the package serializes it (base64), a saved
 * one as {document_id, name, title}. The register's domain service stores each
 * new file as a document when the row is saved.
 *
 * Each file has a name ("title", e.g. "BSc degree certificate"). The name is
 * typed first and "Add file" stays off until it is there, because the
 * dialog's Save cannot be stopped from inside a cell: a new file never gets
 * into the list without a name. A saved file's name can be changed here; a
 * file saved before names were asked for may stay without one.
 *
 * Section metadata (a table column):
 *   widget: "oan-file-list-cell"
 *   oan-file-rules: {accept, maxSize (bytes), maxFiles, nameMaxLength}
 */
export function FileListCellWidget({ config, value, onChange, onBlur, isEnabled = true }: Props) {
    const { t } = useWidgetContext();
    const input = useRef<HTMLInputElement>(null);
    const [message, setMessage] = useState<string | null>(null);
    // The name of the next file, and names being changed (by list position).
    const [draft, setDraft] = useState('');
    const [edits, setEdits] = useState<Record<number, string>>({});
    // The table's popup passes the column without "widget-data-options", so the
    // rules come under their own key; without them nothing was checked here.
    const options = (config['oan-file-rules'] ?? config['widget-data-options'] ?? {}) as {
        accept?: string;
        maxSize?: number;
        maxFiles?: number;
        nameMaxLength?: number;
    };
    const maxSize = Number(options.maxSize ?? 0);
    const maxFiles = Number(options.maxFiles ?? 3);
    const nameMax = Number(options.nameMaxLength ?? 100) || 100;
    const enabled = isEnabled && config['widget-readonly'] !== true;
    const files = asList(value);
    const heading = String(config['widget-label'] ?? '');
    const idBase = String(config['widget-id'] ?? 'oan-file-list');

    const label = useCallback(
        (key: string, params?: Record<string, unknown>) => {
            const fallback = LABELS[key] ?? key;
            const text = t ? t(key, { defaultValue: fallback }) : fallback;
            const shown = !text || text === key ? fallback : text;
            return params ? shown.replace(/\{(\w+)\}/g, (_, name) => String(params[name] ?? '')) : shown;
        },
        [t],
    );

    // The file's own name (degree.pdf), which the type and duplicate checks read.
    const nameOf = (file: unknown) =>
        isSerializedFile(file) ? file.name : isStored(file) ? file.name || 'certificate' : '';
    const titleOf = (file: unknown) =>
        isSerializedFile(file) || isStored(file) ? (file.title ?? '').trim() : '';
    // A new file needs a name; so does one that has one. A file saved before
    // names were asked for may stay without.
    const needsName = (file: unknown) => isSerializedFile(file) || !!titleOf(file);

    const set = (next: unknown[]) => {
        onChange?.(next.length ? next : null);
        onBlur?.();
    };

    const add = async (picked: File[]) => {
        setMessage(null);
        const file = picked[0];
        if (!file) return;
        const name = cleanTitle(draft);
        if (!name) {
            setMessage(label('documents_name_first'));
        } else if (name.length > nameMax) {
            setMessage(label('documents_name_too_long', { count: nameMax }));
        } else if (files.length >= maxFiles) {
            setMessage(label('documents_full', { count: maxFiles }));
        } else if (!accepts(file, options.accept)) {
            setMessage(label('documents_bad_type', { name: file.name, types: acceptedTypes(options.accept) }));
        } else if (maxSize && file.size > maxSize) {
            setMessage(label('documents_too_large', { size: Math.round(maxSize / 1048576) }));
        } else if (files.some((f) => nameOf(f).toLowerCase() === file.name.toLowerCase())) {
            setMessage(label('documents_duplicate', { name: file.name }));
        } else {
            set([...files, { ...(await serializeFile(file)), title: name }]);
            setDraft('');
        }
    };

    const rename = (index: number, text: string) => {
        setEdits((current) => ({ ...current, [index]: text }));
        const name = cleanTitle(text);
        if (!name || name.length > nameMax || name === titleOf(files[index])) return;
        set(files.map((file, i) => (i === index ? { ...(file as object), title: name } : file)));
    };

    const stopEditing = (index: number) =>
        setEdits((current) => {
            const rest = { ...current };
            delete rest[index];
            return rest;
        });

    const remove = (index: number) => {
        setMessage(null);
        setEdits({});
        set(files.filter((_, i) => i !== index));
    };

    const view = async (file: unknown) => {
        setMessage(null);
        if (isSerializedFile(file)) {
            openSerializedFile(file);
            return;
        }
        if (!isStored(file)) return;
        const url = await documentUrl(file.document_id);
        if (url) window.open(url, '_blank', 'noopener');
        else setMessage(label('documents_not_available'));
    };

    const full = files.length >= maxFiles;

    return (
        <div className="oan-file-list">
            <style>{`
                .oan-file-list { min-width: 240px; }
                .oan-file-list-title { font-weight: 500; margin-bottom: 8px; color: var(--owt-color-text, #111827); }
                .oan-file-list-items { display: flex; flex-direction: column; gap: 8px; margin-bottom: 8px; }
                .oan-file-list-item {
                    display: flex; align-items: center; gap: 8px; padding: 4px 8px; font-size: 13px;
                    border: 1px solid var(--owt-color-border, #d1d5db); border-radius: 8px;
                }
                .oan-file-list-item-text { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 2px; }
                .oan-file-list-item-text > span { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
                .oan-file-list-file { font-size: 12px; color: var(--owt-widget-helptext-color, #6b7280); }
                .oan-file-list input[type='text'] {
                    width: 100%; min-width: 0; height: 30px; padding: 0 8px; font-size: 14px; box-sizing: border-box;
                    border: 1px solid var(--owt-color-border, #d1d5db); border-radius: 6px;
                    background: var(--owt-input-bg, #fff); color: var(--owt-color-text, #111827);
                }
                .oan-file-list-name { display: flex; flex-direction: column; gap: 4px; margin-bottom: 8px; }
                .oan-file-list-name label { font-size: 13px; color: var(--owt-color-text, #111827); }
                .oan-file-list-name label span { color: var(--owt-widget-error-color, #dc2626); }
                .oan-file-list button {
                    height: 30px; padding: 0 12px; font-size: 14px; cursor: pointer; white-space: nowrap;
                    background: var(--owt-btn-secondary-bg, #fff); color: var(--owt-btn-secondary-color, #374151);
                    border: 1px solid var(--owt-color-primary-dark, #d1d5db); border-radius: 6px;
                }
                .oan-file-list button:disabled { opacity: 0.5; cursor: default; }
                .oan-file-list-add { border-style: dashed !important; }
                .oan-file-list-note { font-size: 12px; color: var(--owt-widget-helptext-color, #6b7280); margin-top: 8px; }
                .oan-file-list-error { font-size: 12px; color: var(--owt-widget-error-color, #dc2626); margin-top: 8px; }
                .oan-file-list-item .oan-file-list-error { margin-top: 0; }
            `}</style>
            {heading && <div className="oan-file-list-title">{heading}</div>}
            {files.length > 0 && (
                <div className="oan-file-list-items">
                    {files.map((file, index) => {
                        const editing = edits[index];
                        const blank = editing !== undefined && !cleanTitle(editing) && needsName(file);
                        return (
                            <div key={`${nameOf(file)}-${index}`} className="oan-file-list-item" title={nameOf(file)}>
                                <div className="oan-file-list-item-text">
                                    {enabled ? (
                                        <input
                                            type="text"
                                            aria-label={`${label('documents_name')}: ${nameOf(file)}`}
                                            maxLength={nameMax}
                                            placeholder={label('documents_name_add')}
                                            value={editing ?? titleOf(file)}
                                            onChange={(event) => rename(index, event.target.value)}
                                            onBlur={() => stopEditing(index)}
                                        />
                                    ) : (
                                        <span>{fileLabel(file)}</span>
                                    )}
                                    {(enabled || titleOf(file)) && <span className="oan-file-list-file">{nameOf(file)}</span>}
                                    {blank && (
                                        <span className="oan-file-list-error" role="alert">{label('documents_name_required')}</span>
                                    )}
                                </div>
                                <button type="button" onClick={() => void view(file)}>{label('documents_view')}</button>
                                {enabled && (
                                    <button type="button" onClick={() => remove(index)}>{label('documents_remove')}</button>
                                )}
                            </div>
                        );
                    })}
                </div>
            )}
            {enabled && (
                <>
                    <div className="oan-file-list-name">
                        <label htmlFor={`${idBase}-document-name`}>
                            {label('documents_name')} <span aria-hidden="true">*</span>
                        </label>
                        <input
                            id={`${idBase}-document-name`}
                            type="text"
                            maxLength={nameMax}
                            placeholder={label('documents_name_placeholder')}
                            value={draft}
                            disabled={full}
                            onChange={(event) => {
                                setDraft(event.target.value);
                                setMessage(null);
                            }}
                            onKeyDown={(event) => {
                                if (event.key !== 'Enter') return;
                                event.preventDefault();
                                if (cleanTitle(draft)) input.current?.click();
                            }}
                        />
                    </div>
                    <button type="button" className="oan-file-list-add" disabled={full || !cleanTitle(draft)}
                            onClick={() => input.current?.click()}>
                        + {label('documents_add')}
                    </button>
                    <div className="oan-file-list-note">
                        {label('documents_name_first')} {label('documents_full', { count: maxFiles })}
                    </div>
                    <input
                        ref={input}
                        type="file"
                        accept={options.accept}
                        hidden
                        onChange={(event) => {
                            void add(Array.from(event.target.files ?? []));
                            event.target.value = '';
                        }}
                    />
                </>
            )}
            {message && <div className="oan-file-list-error" role="alert">{message}</div>}
        </div>
    );
}
