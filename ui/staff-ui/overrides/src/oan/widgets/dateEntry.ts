import { setError } from '@openg2p/registry-widgets';

type Store = { dispatch: (action: unknown) => unknown };
const roots = new WeakMap<Element, { store: Store; message: string }>();
const pending = new WeakSet<HTMLInputElement>();
let installed = false;

export function installDateEntry(store: Store, message: string, root?: Element): void {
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
    const root = node?.closest('[data-oan-date-store]');
    return root ? roots.get(root) : undefined;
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

