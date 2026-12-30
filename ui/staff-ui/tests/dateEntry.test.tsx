import { act, createElement } from 'react';
import { afterEach, describe, expect, it } from 'vitest';
import { WidgetProvider, createWidgetStore, setValues, widgetRegistry, type WidgetStore } from '@openg2p/registry-widgets';
import { createRoot, type Root } from 'react-dom/client';
import { installDateEntry } from '../overrides/src/oan/widgets/dateEntry';

const ROOT = 'da-date-test';
let root: Root | undefined;
let host: HTMLElement | undefined;
function config() { return { widget: 'date', 'widget-id': 'service_date', 'widget-label': 'Date', 'widget-data-path': `${ROOT}.service_date`, 'widget-type': 'input', 'widget-data-format': { calendar: 'gregory', inputMethod: 'picker', dateFormat: 'YYYY-MM-DD' } }; }
async function mount(store: WidgetStore) {
  host = document.createElement('div'); document.body.append(host); root = createRoot(host);
  const DateWidget = widgetRegistry.getAll().find((item) => item.widget === 'date')?.component;
  await act(async () => root!.render(createElement(WidgetProvider as never, { store, t: (key: string) => key }, createElement('div', { 'data-widget-id': 'service_date' }, createElement(DateWidget as never, { config: config() })))));
  return host.querySelector<HTMLInputElement>('input[type="date"]')!;
}
function report(input: HTMLInputElement, value: string, badInput = false) {
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')?.set?.call(input, value);
  // jsdom does not compute badInput for date controls, so this models the browser validity flag directly.
  Object.defineProperty(input, 'validity', { configurable: true, value: { badInput } });
  input.dispatchEvent(new Event('input', { bubbles: true }));
}
function saved(store: WidgetStore) { return (store.getState().widget.values as Record<string, Record<string, unknown>>)[ROOT]?.service_date; }
afterEach(() => { act(() => root?.unmount()); document.body.replaceChildren(); root = undefined; host = undefined; });

describe('DA date entry', () => {
  it('holds short year values and accepts the full date', async () => {
    const store = createWidgetStore(); installDateEntry(store, 'Enter the full date'); const input = await mount(store);
    act(() => store.dispatch(setValues({ [ROOT]: { service_date: '1980-01-02' } } as never)));
    for (const year of ['0001', '0019', '0198']) { await act(async () => report(input, `${year}-10-05`)); expect(saved(store)).toBe('1980-01-02'); expect(input.value).toBe(`${year}-10-05`); }
    await act(async () => report(input, '1985-10-05')); expect(saved(store)).toBe('1985-10-05');
  });
  it('keeps stored value for badInput, shows a message on blur, blocks save, then clears message and releases on purpose-clear', async () => {
    const store = createWidgetStore(); installDateEntry(store, 'Enter the full date');
    act(() => store.dispatch(setValues({ [ROOT]: { service_date: '1985-10-05' } } as never)));
    const input = await mount(store);
    const save = document.createElement('button'); save.className = 'intake-form-save-btn'; host!.append(save);
    await act(async () => report(input, '', true)); expect(saved(store)).toBe('1985-10-05');
    await act(async () => input.dispatchEvent(new Event('focusout', { bubbles: true })));
    expect(saved(store)).toBe('1985-10-05'); expect(store.getState().widget.errors.service_date).toContain('Enter the full date');
    expect(host!.querySelector('.owt-field-error')?.textContent).toContain('Enter the full date');
    let savedClick = false; save.addEventListener('click', () => { savedClick = true; });
    await act(async () => save.click()); expect(savedClick).toBe(false);
    await act(async () => report(input, '', false)); expect(saved(store)).toBeFalsy(); expect(store.getState().widget.errors.service_date ?? []).toHaveLength(0);
    await act(async () => save.click()); expect(savedClick).toBe(true);
  });
});
