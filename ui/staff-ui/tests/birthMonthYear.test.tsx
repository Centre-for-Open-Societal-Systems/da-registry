import { createElement } from 'react';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { Provider } from 'react-redux';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, waitFor } from '@testing-library/react';
import { SectionRenderer, WidgetProvider, createWidgetStore, setValues, widgetRegistry } from '@openg2p/registry-widgets';
import { EthiopianTwinWidget } from '../overrides/src/oan/widgets/EthiopianTwinWidget';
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
        return { container, saved };
    }
    const line = (root: ParentNode, id: string) => root.querySelector(`[data-widget-id="${id}"]`)?.textContent ?? null;
    async function edit(container: HTMLElement) {
        fireEvent.click(container.querySelector(`[data-section-id="${sectionId}"] button`)!);
        const form = () => document.querySelector(`[data-section-id="${sectionId}-edit"]`) as HTMLElement;
        await waitFor(() => expect(form()?.querySelector(DATE_BOX)).toBeTruthy());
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
});
