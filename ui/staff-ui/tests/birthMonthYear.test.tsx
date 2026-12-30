import { createElement } from 'react';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { Provider } from 'react-redux';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, waitFor } from '@testing-library/react';
import { SectionRenderer, WidgetProvider, createWidgetStore, setValues, widgetRegistry } from '@openg2p/registry-widgets';
import { EthiopianTwinWidget } from '../overrides/src/oan/widgets/EthiopianTwinWidget';
import { installDateEntry } from '../overrides/src/oan/widgets/dateEntry';
import { DATE_BOX, typeDate } from './dateBoxes';

widgetRegistry.register({ widget: 'oan-ethiopian-twin', component: EthiopianTwinWidget as never });
vi.mock('../overrides/src/oan/widgets/RowFill', () => ({ useRow: () => null }));
afterEach(cleanup);

/** A person whose import gave only the month and year of birth; the sections are the seeded ones. */
describe.each(['da_identity_section_01', 'staff_identity_section_01'])('month and year of birth in %s', (name) => {
    const seed = JSON.parse(readFileSync(resolve(process.cwd(), `../tests/fixtures/${name}.json`), 'utf8'));
    const sectionId = String(seed.section['section-id']);
    const person = (birth: Record<string, unknown>) => ({
        [seed.sectionRegisterId]: {
            first_name: 'Aster', middle_name: 'Abebe', last_name: 'Kebede', foundational_id: '1234567890123456',
            gender: 'FEMALE', marital_status: 'SINGLE', ...birth,
        },
    });

    function open(initial: Record<string, any>) {
        const store = createWidgetStore();
        const saved: any[] = [];
        store.dispatch(setValues(initial as never));
        const { container } = render(createElement(Provider as never, { store },
            createElement(WidgetProvider as never, { store, dataSourceRequestHandler: async () => [] },
                createElement(SectionRenderer as never, {
                    section: seed.section, sectionRegisterId: seed.sectionRegisterId, dbSectionId: seed.sectionId,
                    schemaData: initial, dataSourceRequestHandler: async () => [],
                    onSectionSave: (change: unknown) => saved.push(change),
                }))));
        // As on the page: with it a stored date can be removed.
        installDateEntry(store as never, { message: 'Enter the full date' }, container);
        return { container, saved, store };
    }
    const line = (root: ParentNode, id: string) => root.querySelector(`[data-widget-id="${id}"]`)?.textContent ?? null;
    async function edit(container: HTMLElement) {
        fireEvent.click(container.querySelector(`[data-section-id="${sectionId}"] button`)!);
        const form = () => document.querySelector(`[data-section-id="${sectionId}-edit"]`) as HTMLElement;
        await waitFor(() => expect(form()?.querySelector(DATE_BOX)).toBeTruthy());
        await new Promise((done) => setTimeout(done, 50)); // the form has settled, as when a person starts typing
        return form;
    }

    it('shows them when there is no full date, and no day', async () => {
        const { container } = open(person({ birth_date: null, birth_month_ec: 4, birth_year_ec: 1980 }));
        await waitFor(() => expect(line(container, 'known_birth_month')).toBe('Month of birth (Ethiopian calendar):Tahsas (4)'));
        expect(line(container, 'known_birth_year')).toBe('Year of birth (Ethiopian calendar):1980');
        expect(line(container, 'birth_date')).toBe('Date of birth:-');
        expect(line(container, 'birth_date_ethiopian_twin')).toBe('Ethiopian date:');
    });

    it('leaves them out beside a full date', async () => {
        const { container } = open(person({ birth_date: '1990-05-01', birth_month_ec: 8, birth_year_ec: 1982 }));
        await waitFor(() => expect(line(container, 'birth_date')).toContain('01/05/1990'));
        expect(line(container, 'known_birth_month')).toBeNull();
        expect(line(container, 'known_birth_year')).toBeNull();
    });

    it('are closed in the form, and give way to a full date once it is entered', async () => {
        const { container, saved } = open(person({ birth_date: null, birth_month_ec: 4, birth_year_ec: 1980 }));
        const form = await edit(container);
        const box = (id: string) => form().querySelector(`[data-widget-id="${id}"] input, [data-widget-id="${id}"] select`) as HTMLInputElement;
        await waitFor(() => expect(box('known_birth_year').value).toBe('1980'));
        expect(box('known_birth_month').value).toBe('4');
        expect(box('known_birth_month').disabled && box('known_birth_year').disabled).toBe(true);
        typeDate(form().querySelector(DATE_BOX) as HTMLInputElement, '1988-01-05');
        await waitFor(() => expect(line(form(), 'known_birth_year')).toBeNull());
        fireEvent.click([...form().querySelectorAll('button')].find((button) => /^save$/i.test(button.textContent ?? ''))!);
        await waitFor(() => expect(saved).toHaveLength(1));
        expect(saved[0].records[0].birth_date).toBe('1988-01-05');
    });

    const save = (form: () => HTMLElement) =>
        fireEvent.click([...form().querySelectorAll('button')].find((button) => /^save$/i.test(button.textContent ?? ''))!);
    const sent = (saved: any[]) => (({ birth_date, birth_month_ec, birth_year_ec }) => [birth_date, birth_month_ec, birth_year_ec])(saved[0].records[0]);

    it.each([
        ['a known month and year', { birth_date: null, birth_month_ec: 4, birth_year_ec: 1980 }, '1990-05-15', [9, 1982]],
        ['a corrected date', { birth_date: '1990-05-15', birth_month_ec: 9, birth_year_ec: 1982 }, '1988-01-05', [4, 1980]],
        ['a date in the 13th month', { birth_date: '1990-05-15', birth_month_ec: 9, birth_year_ec: 1982 }, '1991-09-08', [13, 1983]],
        ['a person without either', {}, '1988-01-05', [4, 1980]],
    ])('a save sends the month and year of the new date: %s', async (_name, birth, date, expected) => {
        const { container, saved } = open(person(birth));
        const form = await edit(container);
        typeDate(form().querySelector(DATE_BOX) as HTMLInputElement, date);
        await waitFor(() => expect(line(form(), 'known_birth_year')).toBeNull());
        await new Promise((done) => setTimeout(done, 50));
        save(form);
        await waitFor(() => expect(saved).toHaveLength(1));
        expect(sent(saved)).toEqual([date, ...expected]);
    });

    it('keeps the known month and year when a typed date is removed again', async () => {
        const { container, saved } = open(person({ birth_date: null, birth_month_ec: 4, birth_year_ec: 1980 }));
        const form = await edit(container);
        typeDate(form().querySelector(DATE_BOX) as HTMLInputElement, '1990-05-15');
        await waitFor(() => expect(line(form(), 'known_birth_year')).toBeNull());
        typeDate(form().querySelector(DATE_BOX) as HTMLInputElement, '');
        await waitFor(() => expect(line(form(), 'known_birth_year')).not.toBeNull());
        await new Promise((done) => setTimeout(done, 50));
        fireEvent.change([...form().querySelectorAll('input')].find((input) => input.value === 'Aster')!, { target: { value: 'Almaz' } });
        save(form);
        await waitFor(() => expect(saved).toHaveLength(1));
        expect(sent(saved).slice(1)).toEqual([4, 1980]);
        expect(sent(saved)[0] ?? null).toBeNull();
    });

    it('follows a date that is typed, removed and typed again for a person without either', async () => {
        const { container, saved } = open(person({}));
        const form = await edit(container);
        const box = () => form().querySelector(DATE_BOX) as HTMLInputElement;
        typeDate(box(), '1990-05-15');
        await waitFor(() => expect(line(form(), 'known_birth_year')).toBeNull());
        typeDate(box(), '');
        await waitFor(() => expect(line(form(), 'known_birth_year')).not.toBeNull());
        typeDate(box(), '1988-01-05');
        await waitFor(() => expect(line(form(), 'known_birth_year')).toBeNull());
        await new Promise((done) => setTimeout(done, 50));
        save(form);
        await waitFor(() => expect(saved).toHaveLength(1));
        expect(sent(saved)).toEqual(['1988-01-05', 4, 1980]);
    });

    it('settles when the saved record comes back and its date is then removed', async () => {
        const first = person({ birth_date: null, birth_month_ec: 4, birth_year_ec: 1980 });
        const { container, saved, store } = open(first);
        let form = await edit(container);
        typeDate(form().querySelector(DATE_BOX) as HTMLInputElement, '1990-05-15');
        await waitFor(() => expect(line(form(), 'known_birth_year')).toBeNull());
        await new Promise((done) => setTimeout(done, 50));
        save(form);
        await waitFor(() => expect(saved).toHaveLength(1));
        await waitFor(() => expect(document.querySelector(`[data-section-id="${sectionId}-edit"]`)).toBeNull());
        // The package keeps a value under its path and under the field's id.
        store.dispatch(setValues({ ...person({ birth_date: '1990-05-15', birth_month_ec: 9, birth_year_ec: 1982 }), birth_date: '1990-05-15' } as never));
        form = await edit(container);
        let writes = 0;
        const stop = store.subscribe(() => { writes += 1; });
        typeDate(form().querySelector(DATE_BOX) as HTMLInputElement, '');
        await waitFor(() => expect(line(form(), 'known_birth_year')).not.toBeNull());
        await new Promise((done) => setTimeout(done, 200));
        stop();
        expect(writes).toBeLessThan(40);
        const record = (store.getState() as any).widget.values[seed.sectionRegisterId];
        expect([record.birth_month_ec, record.birth_year_ec]).toEqual([9, 1982]);
    });

    it('leaves the month and year alone when the date is not touched', async () => {
        const { container, saved } = open(person({ birth_date: '1988-01-05', birth_month_ec: 9, birth_year_ec: 1982 }));
        const form = await edit(container);
        fireEvent.change([...form().querySelectorAll('input')].find((input) => input.value === 'Aster')!, { target: { value: 'Almaz' } });
        save(form);
        await waitFor(() => expect(saved).toHaveLength(1));
        expect(sent(saved)).toEqual(['1988-01-05', 9, 1982]);
    });
});
