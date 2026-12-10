// A file not yet uploaded, as the widget package's file widget saves it in the
// form's values: the section save uploads it and stores it as a document.
export type SerializedFile = {
    __type: 'File';
    name: string;
    type: string;
    size: number;
    lastModified: number;
    data: string;
    // The name the user gave the file ("BSc degree certificate").
    title?: string;
};

// A file already saved as a document. "title" may be missing on a file
// attached before names were asked for.
export type StoredFile = { document_id: string; name?: string; title?: string };

export const isSerializedFile = (value: unknown): value is SerializedFile =>
    !!value && typeof value === 'object' && (value as SerializedFile).__type === 'File';

export const isStored = (value: unknown): value is StoredFile =>
    !!value && typeof value === 'object' && typeof (value as StoredFile).document_id === 'string';

/** The files of a cell (a list, or the list as JSON text), new and saved. */
export const asList = (value: unknown): unknown[] => {
    let list = value;
    if (typeof list === 'string') {
        try {
            list = JSON.parse(list);
        } catch {
            return [];
        }
    }
    return Array.isArray(list) ? list.filter((item) => isSerializedFile(item) || isStored(item)) : [];
};

/** What a file is called on screen: its name, else its file name. */
export const fileLabel = (file: unknown): string => {
    if (!file || typeof file !== 'object') return '';
    const { title, name } = file as { title?: unknown; name?: unknown };
    if (typeof title === 'string' && title.trim()) return title.trim();
    return typeof name === 'string' && name ? name : 'file';
};

/** A name as it is saved: trimmed, inner spaces as one. */
export const cleanTitle = (text: string): string => text.trim().replace(/\s+/g, ' ');

const readAsBase64 = (file: File): Promise<string> =>
    new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(String(reader.result).split(',')[1] ?? '');
        reader.onerror = () => reject(reader.error);
        reader.readAsDataURL(file);
    });

export async function serializeFile(file: File): Promise<SerializedFile> {
    return {
        __type: 'File',
        name: file.name,
        type: file.type,
        size: file.size,
        lastModified: file.lastModified || Date.now(),
        data: await readAsBase64(file),
    };
}

/**
 * Whether a file is one an `accept` list (".pdf,.jpg,image/png", as on a file
 * input) allows. The input's own filter can be switched to "All files", so a
 * widget checks again before taking the file. No list accepts any file.
 */
export function accepts(file: File, accept: string | undefined): boolean {
    const allowed = (accept ?? '').split(',').map((a) => a.trim().toLowerCase()).filter(Boolean);
    if (!allowed.length) return true;
    const name = file.name.toLowerCase();
    const type = (file.type || '').toLowerCase();
    return allowed.some((a) =>
        a.startsWith('.') ? name.endsWith(a) : a.endsWith('/*') ? type.startsWith(a.slice(0, -1)) : type === a,
    );
}

/** An `accept` list as a reader says it: ".pdf,.jpg,.jpeg" -> "PDF, JPG or JPEG". */
export function acceptedTypes(accept: string | undefined): string {
    const names = (accept ?? '')
        .split(',')
        .map((a) => a.trim().replace(/^\./, '').replace(/\/\*$/, '').toUpperCase())
        .filter(Boolean);
    return names.length > 1 ? `${names.slice(0, -1).join(', ')} or ${names[names.length - 1]}` : (names[0] ?? '');
}

/** Open a file not yet uploaded in a new tab. */
export function openSerializedFile(file: SerializedFile) {
    const bytes = Uint8Array.from(atob(file.data), (c) => c.charCodeAt(0));
    const url = URL.createObjectURL(new Blob([bytes], { type: file.type || 'application/octet-stream' }));
    window.open(url, '_blank', 'noopener');
    setTimeout(() => URL.revokeObjectURL(url), 60000);
}

/**
 * A short-lived link to a stored document, by its id; null when it cannot be
 * had. The staff UI's own route returns the catalog entries with a presigned
 * link each.
 */
export async function documentUrl(documentId: string): Promise<string | null> {
    try {
        const { withCsrfHeaders } = await import('@/shared/utils/csrf');
        const response = await fetch('/api/shared/get-documents', {
            method: 'POST',
            headers: withCsrfHeaders('POST', { 'Content-Type': 'application/json' }),
            credentials: 'include',
            body: JSON.stringify({ document_ids: [documentId] }),
        });
        if (!response.ok) return null;
        const body = await response.json();
        const url = Array.isArray(body) ? body[0]?.presigned_url : null;
        return typeof url === 'string' && url ? url : null;
    } catch {
        return null;
    }
}
