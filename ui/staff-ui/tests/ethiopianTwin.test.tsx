import { createElement } from 'react';
import { Provider } from 'react-redux';
import { afterEach, expect, it } from 'vitest';
import { cleanup, render } from '@testing-library/react';
import { WidgetProvider, createWidgetStore, setValues } from '@openg2p/registry-widgets';
import { EthiopianTwinWidget } from '../overrides/src/oan/widgets/EthiopianTwinWidget';

afterEach(cleanup);

it('keeps a month-and-year-only birth record unchanged when another field is edited', () => {
    const person = '6f1c2d8e-4a7b-4c3e-9d2f-8b5a1e7c3f90';
    const store = createWidgetStore();
    store.dispatch(setValues({
        [person]: { birth_date: null, birth_month_ec: 4, birth_year_ec: 1986, phone_number: '0911000000' },
    } as never));
    const config = {
        widget: 'oan-ethiopian-twin',
        'widget-id': 'birth_date_ethiopian_twin',
        'widget-label': 'Ethiopian date',
        'widget-data-path': `${person}.birth_date`,
        'widget-gregorian-field': `${person}.birth_date`,
        'widget-readonly': true,
        'widget-twin-save': false,
    };
    render(createElement(Provider as never, { store },
        createElement(WidgetProvider as never, { store },
            createElement(EthiopianTwinWidget as never, { config }))));

    store.dispatch(setValues({
        [person]: { birth_date: null, birth_month_ec: 4, birth_year_ec: 1986, phone_number: '0911222333' },
    } as never));

    expect(store.getState().widget.values[person]).toMatchObject({
        birth_date: null,
        birth_month_ec: 4,
        birth_year_ec: 1986,
        phone_number: '0911222333',
    });
    expect(document.body.textContent).not.toContain('1986-04');
});
