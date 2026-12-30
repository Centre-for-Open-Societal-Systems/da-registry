import { readFileSync } from 'node:fs';
import { act, createElement } from 'react';
import { afterEach, describe, expect, it } from 'vitest';
import { DialogTableWidget, WidgetProvider, createWidgetStore, setError, setValues, widgetRegistry, type WidgetStore } from '@openg2p/registry-widgets';
import { createRoot, type Root } from 'react-dom/client';
import { installDateEntry } from '../overrides/src/oan/widgets/dateEntry';
import '../overrides/src/oan/widgets/dateWithLimits';

const ROOT = 'da-date-test';
let root: Root | undefined;
let host: HTMLElement | undefined;
function config(options?: Record<string, unknown>) { return { ...(options ? { 'widget-data-options': options } : {}), widget: 'date', 'widget-id': 'service_date', 'widget-label': 'Date', 'widget-data-path': `${ROOT}.service_date`, 'widget-type': 'input', 'widget-data-format': { calendar: 'gregory', inputMethod: 'picker', dateFormat: 'YYYY-MM-DD' } }; }
async function mount(store: WidgetStore, options?: Record<string, unknown>) {
  host = document.createElement('div'); document.body.append(host); root = createRoot(host);
  installDateEntry(store, 'Enter the full date', host);
  const DateWidget = widgetRegistry.getAll().find((item) => item.widget === 'date')?.component;
  await act(async () => root!.render(createElement(WidgetProvider as never, { store, t: (key: string) => key }, createElement('div', { 'data-widget-id': 'service_date' }, createElement(DateWidget as never, { config: config(options) })))));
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
    const store = createWidgetStore(); const input = await mount(store);
    act(() => store.dispatch(setValues({ [ROOT]: { service_date: '1980-01-02' } } as never)));
    for (const year of ['0001', '0019', '0198']) { await act(async () => report(input, `${year}-10-05`)); expect(saved(store)).toBe('1980-01-02'); expect(input.value).toBe(`${year}-10-05`); }
    await act(async () => report(input, '1985-10-05')); expect(saved(store)).toBe('1985-10-05');
  });
  it('keeps stored value for badInput, shows a message on blur, blocks save, then clears message and releases on purpose-clear', async () => {
    const store = createWidgetStore();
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
  it('checks every date box in a save scope', async () => {
    const store = createWidgetStore();
    host = document.createElement('div'); document.body.append(host); root = createRoot(host);
    installDateEntry(store, 'Enter the full date', host);
    const DateWidget = widgetRegistry.getAll().find((item) => item.widget === 'date')?.component;
    const second = { ...config(), 'widget-id': 'service_end', 'widget-data-path': `${ROOT}.service_end` };
    await act(async () => root!.render(createElement(WidgetProvider as never, { store, t: (key: string) => key },
      createElement('div', { 'data-widget-id': 'service_date' }, createElement(DateWidget as never, { config: config() })),
      createElement('div', { 'data-widget-id': 'service_end' }, createElement(DateWidget as never, { config: second })))));
    const inputs = host.querySelectorAll<HTMLInputElement>('input[type="date"]');
    const button = document.createElement('button'); button.className = 'intake-form-save-btn'; host.append(button);
    let savedClick = false; button.addEventListener('click', () => { savedClick = true; });
    await act(async () => report(inputs[1], '0019-10-05'));
    await act(async () => button.click());
    expect(savedClick).toBe(false);
  });
  it.each([
    ['0019 over stored', '1985-10-05', '0019-10-05', false, '1985-10-05'],
    ['day deleted over stored', '1985-10-05', '', true, '1985-10-05'],
    ['0019 over empty', undefined, '0019-10-05', false, ''],
    ['day deleted over empty', undefined, '', true, ''],
  ] as const)('%s restores or clears visibly and holds exactly one save afterward', async (_name, initial, typed, badInput, afterBlur) => {
    const store = createWidgetStore();
    if (initial) act(() => store.dispatch(setValues({ [ROOT]: { service_date: initial } } as never)));
    const input = await mount(store);
    const button = document.createElement('button'); button.className = 'intake-form-save-btn'; host!.append(button);
    let clicks = 0; button.addEventListener('click', () => clicks++);
    await act(async () => report(input, typed, badInput));
    await act(async () => input.dispatchEvent(new Event('focusout', { bubbles: true })));
    await act(async () => {});
    expect(input.value).toBe(afterBlur);
    if (afterBlur === '') Object.defineProperty(input, 'validity', { configurable: true, value: { badInput: false } });
    expect(store.getState().widget.errors.service_date).toContain('Enter the full date');
    await act(async () => button.click()); expect(clicks).toBe(0);
    await act(async () => button.click()); expect(clicks).toBe(1);
  });
  it.each(['typed', 'stored'])('shows one message for a %s future date in a past-only field and does not redraw without end', async (way) => {
    const store = createWidgetStore();
    let updates = 0; store.subscribe(() => updates++);
    if (way === 'stored') act(() => store.dispatch(setValues({ [ROOT]: { service_date: '2999-01-01' } } as never)));
    const input = await mount(store, { maxDate: 'today', maxDateMessage: 'Enter a date that has passed.' });
    if (way === 'typed') await act(async () => report(input, '2999-01-01'));
    await act(async () => input.dispatchEvent(new Event('focusout', { bubbles: true })));
    expect(store.getState().widget.errors.service_date).toEqual(['Enter a date that has passed.']);
    expect(updates).toBeLessThan(10);
    await act(async () => report(input, '2020-01-01'));
    expect(store.getState().widget.errors.service_date ?? []).toHaveLength(0);
    expect(saved(store)).toBe('2020-01-01');
  });
  it.each(['1985-10-05', undefined])('removes the date (%s) when all parts are deleted, though only the first deletion is reported', async (initial) => {
    const store = createWidgetStore();
    if (initial) act(() => store.dispatch(setValues({ [ROOT]: { service_date: initial } } as never)));
    const input = await mount(store);
    const button = document.createElement('button'); button.className = 'intake-form-save-btn'; host!.append(button);
    let clicks = 0; button.addEventListener('click', () => clicks++);
    await act(async () => report(input, '', true));
    // The browser sends nothing more while the other parts are deleted.
    Object.defineProperty(input, 'validity', { configurable: true, value: { badInput: false } });
    await act(async () => input.dispatchEvent(new Event('focusout', { bubbles: true })));
    expect(input.value).toBe(''); expect(saved(store)).toBeFalsy();
    expect(store.getState().widget.errors.service_date ?? []).toHaveLength(0);
    await act(async () => button.click()); expect(clicks).toBe(1); expect(saved(store)).toBeFalsy();
  });
  it('takes the message away when a half typed date in an empty field is deleted again', async () => {
    const store = createWidgetStore(); const input = await mount(store);
    await act(async () => report(input, '', true));
    await act(async () => input.dispatchEvent(new Event('focusout', { bubbles: true })));
    expect(store.getState().widget.errors.service_date).toContain('Enter the full date');
    Object.defineProperty(input, 'validity', { configurable: true, value: { badInput: false } });
    await act(async () => input.dispatchEvent(new Event('focusout', { bubbles: true })));
    expect(store.getState().widget.errors.service_date ?? []).toHaveLength(0);
  });
  it.each([['1990-01-15', '1990-01-15'], [undefined, '']] as const)('never keeps a mixture of the stored date (%s) and an unfinished one', async (stored, back) => {
      const store = createWidgetStore();
      if (stored) act(() => store.dispatch(setValues({ [ROOT]: { service_date: stored } } as never)));
      const input = await mount(store);
      const button = document.createElement('button'); button.className = 'intake-form-save-btn'; host!.append(button);
      let clicks = 0; button.addEventListener('click', () => clicks++);
      // 22 11 19 typed: whole dates with the year that stands in the box come first, then the short year.
      for (const value of ['1990-01-22', '1990-11-22', '0001-11-22', '0019-11-22']) await act(async () => report(input, value));
      expect(saved(store)).toBe('1990-11-22');
      await act(async () => input.dispatchEvent(new Event('focusout', { bubbles: true })));
      expect(saved(store) || '').toBe(back); expect(input.value).toBe(back);
      await act(async () => button.click()); expect(clicks).toBe(0);
      expect(store.getState().widget.errors.service_date).toContain('Enter the full date');
      await act(async () => button.click()); expect(clicks).toBe(1);
      expect(saved(store) || '').toBe(back); expect(store.getState().widget.errors.service_date ?? []).not.toContain('Enter the full date');
  });
  it('keeps the message and holds every save while the date is half typed', async () => {
      const store = createWidgetStore(); const input = await mount(store);
      const button = document.createElement('button'); button.className = 'intake-form-save-btn'; host!.append(button);
      let clicks = 0; button.addEventListener('click', () => clicks++);
      await act(async () => report(input, '', true));
      for (let click = 0; click < 3; click++) {
          await act(async () => input.dispatchEvent(new Event('focusout', { bubbles: true })));
          expect(store.getState().widget.errors.service_date).toContain('Enter the full date');
          await act(async () => button.click());
          expect(clicks).toBe(0); expect(store.getState().widget.errors.service_date).toContain('Enter the full date');
      }
      await act(async () => report(input, '1985-10-05'));
      expect(store.getState().widget.errors.service_date ?? []).toHaveLength(0);
      await act(async () => button.click()); expect(clicks).toBe(1); expect(saved(store)).toBe('1985-10-05');
  });
  it('shows the message only after the mouse button is up, so the click still meets its button', async () => {
      const store = createWidgetStore();
      act(() => store.dispatch(setValues({ [ROOT]: { service_date: '1985-10-05' } } as never)));
      const input = await mount(store);
      await act(async () => report(input, '0019-10-05'));
      await act(async () => { input.dispatchEvent(new Event('mousedown', { bubbles: true })); input.dispatchEvent(new Event('focusout', { bubbles: true })); });
      expect(input.value).toBe('1985-10-05'); expect(store.getState().widget.errors.service_date).toBeUndefined();
      await act(async () => { input.dispatchEvent(new Event('mouseup', { bubbles: true })); await new Promise((done) => setTimeout(done, 5)); });
      expect(store.getState().widget.errors.service_date).toContain('Enter the full date');
  });
  /** One click with the mouse. The button moves, and loses the click, if the message changes before the button is up. */
  async function mouseClick(store: WidgetStore, input: HTMLInputElement, button: HTMLButtonElement) {
    const errors = () => JSON.stringify(store.getState().widget.errors.service_date ?? []);
    const before = errors();
    await act(async () => { button.dispatchEvent(new MouseEvent('mousedown', { bubbles: true })); input.blur(); });
    const moved = errors() !== before;
    await act(async () => { button.dispatchEvent(new MouseEvent('mouseup', { bubbles: true })); if (!moved) button.click(); await new Promise((done) => setTimeout(done, 5)); });
  }
  async function clickPage(stored?: string) {
    const store = createWidgetStore();
    if (stored) act(() => store.dispatch(setValues({ [ROOT]: { service_date: stored } } as never)));
    const input = await mount(store); const button = document.createElement('button'); button.className = 'intake-form-save-btn'; host!.append(button);
    const page = { clicks: 0, store, input, click: () => mouseClick(store, input, button), message: () => store.getState().widget.errors.service_date ?? [] };
    button.addEventListener('click', () => page.clicks++);
    act(() => input.focus());
    return page;
  }
  it.each([['short year', '0019-10-05', false], ['deleted parts', '', true]] as const)('lets the second mouse click through after an empty field was left unfinished (%s)', async (_name, typed, badInput) => {
    const page = await clickPage();
    if (!badInput) await act(async () => report(page.input, '1990-10-05'));
    await act(async () => report(page.input, typed, badInput));
    await page.click(); expect(page.clicks).toBe(0); expect(page.message()).toContain('Enter the full date');
    Object.defineProperty(page.input, 'validity', { configurable: true, value: { badInput: false } });
    await page.click(); expect(page.clicks).toBe(1); expect(page.message()).toHaveLength(0); expect(saved(page.store)).toBeFalsy();
  });
  it('lets the first mouse click through when the unfinished parts were deleted after the message', async () => {
    const page = await clickPage();
    await act(async () => report(page.input, '', true)); act(() => page.input.blur());
    expect(page.message()).toContain('Enter the full date');
    act(() => page.input.focus()); Object.defineProperty(page.input, 'validity', { configurable: true, value: { badInput: false } });
    await page.click(); expect(page.clicks).toBe(1); expect(page.message()).toHaveLength(0);
  });
  it('holds the mouse click again when a stored date is left unfinished a second time', async () => {
    const page = await clickPage('1985-10-05');
    for (let time = 0; time < 2; time++) {
      await act(async () => report(page.input, '0019-10-05'));
      await page.click(); expect(page.clicks).toBe(0); expect(page.input.value).toBe('1985-10-05'); expect(page.message()).toContain('Enter the full date');
    }
    await page.click(); expect(page.clicks).toBe(1); expect(saved(page.store)).toBe('1985-10-05'); expect(page.message()).toHaveLength(0);
  });
  it('routes the unfinished-date message to the provider that owns the input', async () => {
    const firstStore = createWidgetStore(); const secondStore = createWidgetStore();
    const first = document.createElement('div'); const second = document.createElement('div'); document.body.append(first, second);
    installDateEntry(firstStore, 'Enter the full date', first); installDateEntry(secondStore, 'Enter the full date', second);
    const firstRoot = createRoot(first); const secondRoot = createRoot(second);
    const DateWidget = widgetRegistry.getAll().find((item) => item.widget === 'date')?.component;
    const view = (store: WidgetStore) => createElement(WidgetProvider as never, { store, t: (key: string) => key }, createElement('div', { 'data-widget-id': 'service_date' }, createElement(DateWidget as never, { config: config() })));
    await act(async () => { firstRoot.render(view(firstStore)); secondRoot.render(view(secondStore)); });
    const inputs = document.querySelectorAll<HTMLInputElement>('input[type="date"]');
    await act(async () => report(inputs[1], '0019-10-05'));
    await act(async () => inputs[1].dispatchEvent(new Event('focusout', { bubbles: true })));
    expect(firstStore.getState().widget.errors.service_date).toBeUndefined();
    expect(secondStore.getState().widget.errors.service_date).toContain('Enter the full date');
    await act(async () => { firstRoot.unmount(); secondRoot.unmount(); });
  });
  it.each([
    ['after the last day', '2999-01-01', 'Enter a date that has passed.'],
    ['before the first day', '1901-01-01', 'Enter a later date.'],
  ])('holds every save while a date is %s, and lets it through once the date is right', async (_name, wrong, message) => {
    const store = createWidgetStore();
    const input = await mount(store, { minDate: '1927-09-12', minDateMessage: 'Enter a later date.', maxDate: 'today', maxDateMessage: 'Enter a date that has passed.' });
    const button = document.createElement('button'); button.className = 'intake-form-save-btn'; host!.append(button);
    let clicks = 0; button.addEventListener('click', () => clicks++);
    await act(async () => report(input, wrong));
    await act(async () => input.dispatchEvent(new Event('focusout', { bubbles: true })));
    for (let press = 0; press < 3; press++) await act(async () => button.click());
    expect(clicks).toBe(0); expect(input.value).toBe(wrong);
    expect(host!.querySelector('.owt-field-error')?.textContent).toContain(message);
    await act(async () => report(input, '1985-10-05'));
    await act(async () => button.click()); expect(clicks).toBe(1);
  });
  it.each([
    ['2999-01-01', 'Date must be in the past'],
    ['1927-09-11', 'Enter a date of birth in 1920 of the Ethiopian calendar or later.'],
    ['1700-01-01', 'Enter a date of birth in 1920 of the Ethiopian calendar or later.'],
  ])('holds the save of a real row window while its date is outside the limits (%s)', async (outside, message) => {
    const now = new Date(); const today = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(now.getDate()).padStart(2, '0')}`;
    const right = outside < '1928' ? '1927-09-12' : today; // the first and the last allowed day
    const store = createWidgetStore();
    host = document.createElement('div'); document.body.append(host); root = createRoot(host);
    installDateEntry(store, 'Enter the full date', host);
    const { widgets: [table] } = JSON.parse(readFileSync('../tests/fixtures/da_dependent_section_06.json', 'utf8')).section.panels[0].panels[0];
    const columns = table['widget-data-columns'].filter((column: { 'column-key': string }) => column['column-key'] === 'date_of_birth');
    await act(async () => root!.render(createElement(WidgetProvider as never, { store, t: (key: string) => key }, createElement(DialogTableWidget as never, { config: { ...table, 'widget-data-columns': columns } }))));
    const add = Array.from(host.querySelectorAll('button')).find((button) => /add/i.test(button.textContent ?? ''))!;
    await act(async () => add.click());
    const dialog = document.querySelector('.dialog-table-modal') as HTMLElement;
    const input = dialog.querySelector('input[type="date"]') as HTMLInputElement;
    const save = dialog.querySelector('.mt-6 button:last-child') as HTMLButtonElement;
    await act(async () => report(input, outside));
    await act(async () => input.dispatchEvent(new Event('focusout', { bubbles: true })));
    for (let press = 0; press < 2; press++) await act(async () => save.click());
    expect(document.querySelector('.dialog-table-modal')).not.toBeNull();
    expect(dialog.querySelector('.owt-field-error')?.textContent).toContain(message);
    await act(async () => report(input, right));
    await act(async () => save.click());
    expect(document.querySelector('.dialog-table-modal')).toBeNull();
  });
  it.each([
    ['2999-01-01', 'Date must be in the past'],
    ['1700-01-01', 'Enter a date of birth in 1920 of the Ethiopian calendar or later.'],
  ])('holds the save of a row that was only opened with a stored date outside the limits (%s)', async (outside, message) => {
    const store = createWidgetStore();
    host = document.createElement('div'); document.body.append(host); root = createRoot(host);
    installDateEntry(store, 'Enter the full date', host);
    const { widgets: [table] } = JSON.parse(readFileSync('../tests/fixtures/da_dependent_section_06.json', 'utf8')).section.panels[0].panels[0];
    const columns = table['widget-data-columns'].filter((column: { 'column-key': string }) => column['column-key'] === 'date_of_birth');
    act(() => store.dispatch(setValues({ [ROOT]: { rows: [{ date_of_birth: outside }] } } as never)));
    await act(async () => root!.render(createElement(WidgetProvider as never, { store, t: (key: string) => key }, createElement(DialogTableWidget as never, { config: { ...table, 'widget-data-path': `${ROOT}.rows`, 'widget-data-columns': columns } }))));
    const edit = Array.from(host.querySelectorAll('button')).find((button) => /edit/i.test(`${button.textContent} ${button.title} ${button.getAttribute('aria-label')}`))!;
    await act(async () => edit.click());
    const dialog = document.querySelector('.dialog-table-modal') as HTMLElement;
    const save = dialog.querySelector('.mt-6 button:last-child') as HTMLButtonElement;
    await act(async () => save.click());
    expect(document.querySelector('.dialog-table-modal')).not.toBeNull();
    expect(dialog.querySelector('.owt-field-error')?.textContent).toContain(message);
  });
  it('lets the save through when only an old message is left on a date that is right', async () => {
    const store = createWidgetStore();
    act(() => store.dispatch(setValues({ [ROOT]: { service_date: '1985-10-05' } } as never)));
    await mount(store, { maxDate: 'today' });
    const button = document.createElement('button'); button.className = 'intake-form-save-btn'; host!.append(button);
    let clicks = 0; button.addEventListener('click', () => clicks++);
    act(() => { store.dispatch(setError({ widgetId: 'service_date', errors: ['Date must be in the past'] })); });
    await act(async () => button.click()); expect(clicks).toBe(1);
  });
});
