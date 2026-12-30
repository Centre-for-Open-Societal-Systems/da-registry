import { setError } from '@openg2p/registry-widgets';

type Store = { dispatch: (action: unknown) => unknown; getState: () => { widget: { errors?: Record<string, string[]> } } };
const guarded = new WeakSet<object>();
const roots = new Map<Element, { store: Store; message: string }>();
const pending = new WeakSet<HTMLInputElement>();
let installed = false;

/** The package sets the same range error again on every redraw, without end: skip an error the field already has. */
function skipRepeatedErrors(store: Store): void {
    if (guarded.has(store)) return;
    guarded.add(store);
    const original = store.dispatch.bind(store);
    store.dispatch = (action: unknown) => {
        const { type, payload } = (action ?? {}) as { type?: unknown; payload?: { widgetId?: string; errors?: unknown } };
        const next = payload?.errors;
        const present = type === 'widget/setError' && payload?.widgetId ? store.getState().widget.errors?.[payload.widgetId] : undefined;
        if (present && Array.isArray(next) && present.length === next.length && present.every((text, index) => text === next[index])) return action;
        return original(action);
    };
}

export function installDateEntry(store: Store, message: string, root?: Element): void {
    skipRepeatedErrors(store);
    if (root) {
        roots.set(root, { store, message });
        root.setAttribute('data-oan-date-store', '');
    }
    if (installed || typeof document === 'undefined') return;
    installed = true;
    document.addEventListener('input', hold, true);
    document.addEventListener('change', hold, true);
    document.addEventListener('focusout', blur, true);
    document.addEventListener('click', save, true);
}

function owner(node: Element | null) {
    for (const root of roots.keys()) if (!root.isConnected) roots.delete(root);
    const localRoot = node?.closest('[data-oan-date-store]');
    const local = localRoot ? roots.get(localRoot) : undefined;
    if (local) return local;
    for (let ancestor = node; ancestor; ancestor = ancestor.parentElement) {
        const id = (ancestor as HTMLElement).dataset?.widgetId;
        if (!id) continue;
        const matches = Array.from(roots.entries()).filter(([root]) =>
            Array.from(root.querySelectorAll<HTMLElement>('[data-widget-id]')).some((field) => field.dataset.widgetId === id));
        if (matches.length === 1) return matches[0][1];
    }
    const connected = Array.from(roots.entries());
    return connected.length === 1 ? connected[0][1] : undefined;
}
function dateInput(target: EventTarget | null): HTMLInputElement | null {
    return target instanceof HTMLInputElement && target.type === 'date' ? target : null;
}
function unfinished(input: HTMLInputElement): boolean {
    return /^0\d{3}-/.test(input.value) || (input.value === '' && input.validity.badInput);
}
function hold(event: Event): void {
    const input = dateInput(event.target);
    if (!input) return;
    if (unfinished(input)) { pending.add(input); event.stopImmediatePropagation(); }
    else pending.delete(input);
}
function display(input: HTMLInputElement, afterBlur = false): void {
    const entry = owner(input);
    const id = input.closest<HTMLElement>('[data-widget-id]')?.dataset.widgetId;
    if (!entry || !id) return;
    queueMicrotask(() => {
        if ((afterBlur || pending.has(input)) && input.isConnected && owner(input) === entry)
            entry.store.dispatch(setError({ widgetId: id, errors: [entry.message] }));
    });
}
function blur(event: Event): void {
    const input = dateInput(event.target);
    if (!input || (!pending.has(input) && !unfinished(input))) return;
    if (input.value === '' && !input.validity.badInput) {
        // Every part was deleted. The browser reported only the first deletion, so the empty box is reported now.
        const entry = owner(input);
        const id = input.closest<HTMLElement>('[data-widget-id]')?.dataset.widgetId;
        if (entry && id && entry.store.getState().widget.errors?.[id]?.length) entry.store.dispatch(setError({ widgetId: id, errors: [] }));
        pending.delete(input);
        input.dispatchEvent(new Event('input', { bubbles: true }));
        return;
    }
    pending.add(input);
    display(input);
}
function save(event: Event): void {
    const button = (event.target as Element | null)?.closest?.('button');
    if (!button) return;
    const next = button.closest('.intake-form-save-btn');
    const edit = button.closest('.edit-controls-container .edit-controls-buttons');
    const dialog = button.closest('.dialog-table-modal');
    const parent = button.parentElement;
    const customSubmit = parent?.classList.contains('pt-2') && parent.classList.contains('gap-3') && parent.lastElementChild === button;
    const finalSubmit = document.querySelector('.intake-form-accordion-content') &&
        parent?.matches('div.flex.gap-4.w-full.justify-center') && parent.lastElementChild === button && button.closest('.fixed.inset-0');
    const editSave = edit && edit.lastElementChild === button;
    const rowSave = dialog && parent?.classList.contains('mt-6') && parent.lastElementChild === button;
    if (!next && !editSave && !rowSave && !customSubmit && !finalSubmit) return;
    const scope: ParentNode = next?.closest('.intake-form-accordion-item') ?? (editSave ? button.closest('.section') : null) ??
        (rowSave ? dialog : null) ?? document;
    const inputs = Array.from(scope.querySelectorAll<HTMLInputElement>('input[type="date"]'));
    for (const input of inputs) {
        if (!pending.has(input) && !unfinished(input)) continue;
        if (unfinished(input)) {
            pending.add(input);
            display(input);
        } else {
            display(input, true);
            pending.delete(input);
        }
        event.preventDefault();
        event.stopPropagation();
        event.stopImmediatePropagation();
        input.closest<HTMLElement>('[data-widget-id]')?.scrollIntoView?.({ behavior: 'smooth', block: 'center' });
        input.focus({ preventScroll: true });
        return;
    }
}

