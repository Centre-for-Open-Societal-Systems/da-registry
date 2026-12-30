import { createElement } from 'react';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { Provider } from 'react-redux';
import { afterEach, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { SectionRenderer, WidgetProvider, createWidgetStore, setValues, widgetRegistry } from '@openg2p/registry-widgets';
import { EthiopianTwinWidget } from '../overrides/src/oan/widgets/EthiopianTwinWidget';
import { installDateEntry } from '../overrides/src/oan/widgets/dateEntry';

widgetRegistry.register({ widget: 'oan-ethiopian-twin', component: EthiopianTwinWidget as never });
vi.mock('../overrides/src/oan/widgets/RowFill', () => ({ useRow: () => null }));

type SeededSection = { section: Record<string, any>; sectionId: string; sectionRegisterId: string };
const FIXTURES = resolve(process.cwd(), '../tests/fixtures');
function seeded(name: string): SeededSection {
    return JSON.parse(readFileSync(resolve(FIXTURES, `${name}.json`), 'utf8')) as SeededSection;
}

const IDENTITY = seeded('da_identity_section_01');
const SERVICE = seeded('da_service_section_02');
const CONTACT = seeded('da_contact_section_04');
const DEPENDENTS = seeded('da_dependent_section_06');
const STAFF_IDENTITY = seeded('staff_identity_section_01');
const PERSON = IDENTITY.sectionRegisterId;
const formId = (seed: SeededSection) => String(seed.section['section-id'] ?? seed.sectionId);

afterEach(cleanup);

function renderSections(sections: SeededSection[], initial: Record<string, any>) {
    const store = createWidgetStore();
    const saveCalls: Array<{ sectionId: string; change: unknown }> = [];
    store.dispatch(setValues(initial as never));
    const view = render(createElement(Provider as never, { store },
        createElement(WidgetProvider as never, {
            store,
            dataSourceRequestHandler: async () => [],
        }, ...sections.map((seed) => createElement(SectionRenderer as never, {
            key: seed.sectionId,
            section: seed.section,
            sectionRegisterId: seed.sectionRegisterId,
            dbSectionId: seed.sectionId,
            schemaData: initial,
            dataSourceRequestHandler: async () => [],
            onSectionSave: (change: unknown) => saveCalls.push({ sectionId: seed.sectionId, change }),
        })))));
    return { store, saveCalls, view };
}

function record(birthDate: string | null, birthMonth: number | null, birthYear: number | null, phone = '0911000000') {
    return {
        [PERSON]: {
            first_name: 'Aster', middle_name: 'Abebe', last_name: 'Kebede', foundational_id: '1234567890123456',
            gender: 'FEMALE', marital_status: 'SINGLE', birth_date: birthDate,
            birth_month_ec: birthMonth, birth_year_ec: birthYear, mobile_number: phone, email: 'aster@example.org',
        },
    };
}

function editableSection(_container: HTMLElement, sectionId: string) {
    return document.querySelector(`[data-section-id="${sectionId}-edit"]`) as HTMLElement | null;
}

function openSection(container: HTMLElement, sectionId: string) {
    const section = container.querySelector(`[data-section-id="${sectionId}"]`);
    const button = section?.querySelector('button');
    if (!button) throw new Error(`Could not find the edit button for ${sectionId}`);
    fireEvent.click(button);
}

function allWidgets(value: unknown): Array<Record<string, any>> {
    if (Array.isArray(value)) return value.flatMap(allWidgets);
    if (!value || typeof value !== 'object') return [];
    const object = value as Record<string, any>;
    return (object.widget ? [object] : []).concat(Object.values(object).flatMap(allWidgets));
}

it('seeded twins preserve each date condition without duplicating validation options', () => {
    for (const section of [IDENTITY, SERVICE, DEPENDENTS, STAFF_IDENTITY]) {
        const widgets = allWidgets(section.section);
        for (const date of widgets.filter((widget) => ['date', 'oan-next-due-date'].includes(widget.widget) && widget['widget-readonly'] !== true)) {
            const twin = date['column-key']
                ? widgets.find((widget) => widget.widget === 'oan-ethiopian-twin' && widget['column-key'] === `${date['column-key']}_ec`)
                : widgets.find((widget) => widget.widget === 'oan-ethiopian-twin' && widget['widget-id'] === `${date['widget-id']}_ethiopian_twin`);
            expect(twin).toBeDefined();
            expect(date['widget-data-format']?.calendar).toBe('gregory');
            expect(twin?.['widget-required']).toBe(false);
            const show = (date['widget-data-options']?.actions ?? []).filter((action: any) => action.action === 'show');
            expect(twin?.['widget-data-options']?.actions ?? []).toEqual(show);
            expect(twin?.['widget-data-options']?.maxDate).toBeUndefined();
            expect(twin?.['widget-data-options']?.minDate).toBeUndefined();
            if (date['column-key']) {
                expect(twin?.['widget-gregorian-field']).toBe(date['column-key']);
                expect(twin?.['column-visible-in-table']).toBe(false);
                expect(twin?.['widget-data-path']).toBeUndefined();
            } else {
                expect(twin?.['widget-gregorian-field']).toBe(date['widget-data-path']);
                expect(twin?.['widget-data-path']).toBe(date['widget-data-path']);
            }
        }
    }
});

it('SectionRenderer shows, changes and clears birth date twin without adding save fields', async () => {
    const birth = allWidgets(IDENTITY.section).find((widget) => widget['widget-id'] === 'birth_date')!;
    const twin = allWidgets(IDENTITY.section).find((widget) => widget.widget === 'oan-ethiopian-twin')!;
    expect(twin['widget-data-path']).toBe(birth['widget-data-path']);
    expect(twin['widget-required']).toBe(false);
    expect(twin['widget-data-options']).toBeUndefined();
    expect(birth['widget-data-options'].maxDateMessage).toBe('Enter a date of birth that has passed.');
    const joined = allWidgets(SERVICE.section).find((widget) => widget['widget-id'] === 'joined_date')!;
    const joinedTwin = allWidgets(SERVICE.section).find((widget) => widget['widget-id'] === 'joined_date_ethiopian_twin')!;
    expect(joinedTwin['widget-data-path']).toBe(joined['widget-data-path']);
    expect(joinedTwin['widget-required']).toBe(false);
    expect(joinedTwin['widget-data-options']).toBeUndefined();
    expect(joined['widget-data-options'].maxDateMessage).toBe('Enter a joining date that has passed.');

    const rendered = renderSections([IDENTITY], record(null, 4, 1986));
    openSection(rendered.view.container, formId(IDENTITY));
    await waitFor(() => expect(editableSection(rendered.view.container, formId(IDENTITY))).not.toBeNull());
    const date = () => editableSection(rendered.view.container, formId(IDENTITY))?.querySelector('input[type="date"]') as HTMLInputElement;
    await waitFor(() => expect(date()).not.toBeNull());

    fireEvent.change(date(), { target: { value: '2023-09-12' } });
    await waitFor(() => expect(editableSection(rendered.view.container, formId(IDENTITY))?.textContent).toContain('2016-01-01'));
    fireEvent.change(date(), { target: { value: '2024-09-11' } });
    await waitFor(() => expect(editableSection(rendered.view.container, formId(IDENTITY))?.textContent).toContain('2017-01-01'));
    fireEvent.change(date(), { target: { value: '' } });
    await waitFor(() => expect(editableSection(rendered.view.container, formId(IDENTITY))?.textContent).not.toContain('2017-01-01'));
    fireEvent.change(date(), { target: { value: '2023-09-13' } });
    await waitFor(() => expect(editableSection(rendered.view.container, formId(IDENTITY))?.textContent).toContain('2016-01-02'));

    const editForm = editableSection(rendered.view.container, formId(IDENTITY))!;
    fireEvent.click(Array.from(editForm.querySelectorAll('button')).find((button) => /^save$/i.test(button.textContent ?? ''))!);
    await waitFor(() => expect(rendered.saveCalls).toHaveLength(1));
    const saved = JSON.stringify(rendered.saveCalls[0].change);
    expect(saved).toContain('birth_date');
    expect(saved).not.toMatch(/birth_date_ec|joined_date|undefined/);
    const change = rendered.saveCalls[0].change as { records: Array<Record<string, unknown>> };
    expect(change.records[0].birth_date).toBe('2023-09-13');
    expect(change.records[0]).not.toHaveProperty('birth_date_ec');
});

it('Staff SectionRenderer shows the Ethiopian twin for its Gregorian birth date', async () => {
    const rendered = renderSections([STAFF_IDENTITY], {
        [STAFF_IDENTITY.sectionRegisterId]: { birth_date: null },
    });
    openSection(rendered.view.container, formId(STAFF_IDENTITY));
    await waitFor(() => expect(editableSection(rendered.view.container, formId(STAFF_IDENTITY))).not.toBeNull());
    const edit = editableSection(rendered.view.container, formId(STAFF_IDENTITY))!;
    const date = edit.querySelector('input[type="date"]') as HTMLInputElement;
    expect(date.value).toBe('');
    fireEvent.change(date, { target: { value: '2023-09-12' } });
    await waitFor(() => expect(edit.textContent).toContain('2016-01-01'));
});

it('shows the unfinished-date message for a date in the real edit portal', async () => {
    const rendered = renderSections([IDENTITY], record('1990-01-02', 4, 1986));
    installDateEntry(rendered.store, { message: 'Enter the full date' }, rendered.view.container);
    openSection(rendered.view.container, formId(IDENTITY));
    await waitFor(() => expect(editableSection(rendered.view.container, formId(IDENTITY))).not.toBeNull());
    const edit = editableSection(rendered.view.container, formId(IDENTITY))!;
    const date = edit.querySelector('input[type="date"]') as HTMLInputElement;
    fireEvent.change(date, { target: { value: '1991-01-03' } });
    await waitFor(() => expect(rendered.store.getState().widget.values[PERSON]?.birth_date).toBe('1991-01-03'));
    // Leaving the box makes this the earlier date; the unfinished one below belongs to the next visit.
    fireEvent.blur(date);
    // The short year comes after a whole date with the old year, as a browser reports it.
    fireEvent.change(date, { target: { value: '1991-01-22' } });
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')?.set?.call(date, '0019-01-03');
    date.dispatchEvent(new Event('input', { bubbles: true }));
    date.dispatchEvent(new Event('focusout', { bubbles: true }));
    await waitFor(() => expect(rendered.store.getState().widget.errors.birth_date).toContain('Enter the full date'));
    await waitFor(() => expect(date.value).toBe('1991-01-03'));
});

it('SectionRenderer adds and edits dependent rows with a display-only Ethiopian twin', async () => {
    const initial = { [DEPENDENTS.sectionRegisterId]: { records: [] } };
    const rendered = renderSections([DEPENDENTS], initial);
    openSection(rendered.view.container, DEPENDENTS.sectionId);
    await waitFor(() => expect(editableSection(rendered.view.container, DEPENDENTS.sectionId)).not.toBeNull());
    fireEvent.click(screen.getByRole('button', { name: /add/i }));
    await waitFor(() => expect(document.querySelector('.dialog-table-modal')).not.toBeNull());
    const dialog = document.querySelector('.dialog-table-modal') as HTMLElement;
    const inputs = dialog.querySelectorAll('input');
    const date = Array.from(inputs).find((input) => input.type === 'date') as HTMLInputElement;
    expect(date).toBeDefined();
    fireEvent.change(date, { target: { value: '2023-09-12' } });
    await waitFor(() => expect(dialog.textContent).toContain('2016-01-01'));
    const memberName = Array.from(dialog.querySelectorAll('input')).find((input) => input.type === 'text') as HTMLInputElement;
    fireEvent.change(memberName, { target: { value: 'Mahi' } });
    const relationship = dialog.querySelector('select') as HTMLSelectElement;
    const child = document.createElement('option');
    child.value = 'REL_CHILD';
    child.textContent = 'Child';
    relationship.appendChild(child);
    fireEvent.change(relationship, { target: { value: 'REL_CHILD' } });
    fireEvent.click(Array.from(dialog.querySelectorAll('button')).find((button) => /^save$/i.test(button.textContent ?? ''))!);
    await waitFor(() => expect(rendered.store.getState().widget.values[DEPENDENTS.sectionRegisterId]?.records).toHaveLength(1));

    const added = rendered.store.getState().widget.values[DEPENDENTS.sectionRegisterId].records[0];
    expect(added).toMatchObject({ member_name: 'Mahi', date_of_birth: '2023-09-12' });
    expect(added.date_of_birth_ec == null).toBe(true);
    expect(added).not.toHaveProperty('undefined');

    const row = rendered.view.container.querySelector(`[data-widget-id="da_dependent_table"]`);
    const editButtons = Array.from(row?.querySelectorAll('button') ?? []).filter((button) => /edit/i.test(button.textContent ?? ''));
    fireEvent.click(editButtons[0]);
    await waitFor(() => expect(document.querySelector('.dialog-table-modal')).not.toBeNull());
    const editDialog = document.querySelector('.dialog-table-modal') as HTMLElement;
    const editDate = editDialog.querySelector('input[type="date"]') as HTMLInputElement;
    await waitFor(() => expect(editDialog.textContent).toContain('2016-01-01'));
    fireEvent.change(editDate, { target: { value: '2023-09-13' } });
    await waitFor(() => expect(editDialog.textContent).toContain('2016-01-02'));
    fireEvent.click(Array.from(editDialog.querySelectorAll('button')).find((button) => /^save$/i.test(button.textContent ?? ''))!);
    await waitFor(() => expect(rendered.store.getState().widget.values[DEPENDENTS.sectionRegisterId]?.records?.[0]?.date_of_birth).toBe('2023-09-13'));
    const edited = rendered.store.getState().widget.values[DEPENDENTS.sectionRegisterId].records[0];
    expect(edited.date_of_birth_ec == null).toBe(true);
    expect(edited).not.toHaveProperty('undefined');
});

it('SectionRenderer leaves month-year-only birth data untouched while phone is saved', async () => {
    const initial = record(null, 4, 1986);
    const rendered = renderSections([IDENTITY, CONTACT], initial);
    openSection(rendered.view.container, formId(IDENTITY));
    await waitFor(() => expect(editableSection(rendered.view.container, formId(IDENTITY))).not.toBeNull());
    const date = editableSection(rendered.view.container, formId(IDENTITY))?.querySelector('input[type="date"]') as HTMLInputElement;
    expect(date.value).toBe('');
    const birthTwin = editableSection(rendered.view.container, formId(IDENTITY))?.querySelector('[data-widget-id="birth_date_ethiopian_twin"]');
    expect(birthTwin?.textContent).not.toMatch(/\d{4}-\d{2}-\d{2}/);

    openSection(rendered.view.container, formId(CONTACT));
    await waitFor(() => expect(editableSection(rendered.view.container, formId(CONTACT))).not.toBeNull());
    const phone = editableSection(rendered.view.container, formId(CONTACT))?.querySelector('[data-widget-id="mobile_number"] input') as HTMLInputElement;
    fireEvent.change(phone, { target: { value: '0911222333' } });
    const contactEdit = editableSection(rendered.view.container, formId(CONTACT))!;
    fireEvent.click(Array.from(contactEdit.querySelectorAll('button')).find((button) => /^save$/i.test(button.textContent ?? ''))!);
    await waitFor(() => expect(rendered.saveCalls.some((call) => call.sectionId === CONTACT.sectionId)).toBe(true));

    const saved = JSON.stringify(rendered.saveCalls.find((call) => call.sectionId === CONTACT.sectionId)?.change);
    expect(saved).toContain('mobile_number');
    expect(saved).not.toMatch(/birth_date|birth_month_ec|birth_year_ec|undefined/);
    expect(rendered.store.getState().widget.values[PERSON]).toMatchObject({
        birth_date: null, birth_month_ec: 4, birth_year_ec: 1986,
    });
});
