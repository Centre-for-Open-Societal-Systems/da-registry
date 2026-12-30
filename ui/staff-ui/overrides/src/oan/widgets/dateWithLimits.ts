import { createElement, useMemo } from 'react';
import { DateInputWidget, widgetRegistry } from '@openg2p/registry-widgets';

type Config = Record<string, unknown>;

/**
 * Upstream's date field, with limits that also work in a table's row window. DialogTableField in the widget
 * package sets "widget-data-options" to undefined there, so minDate, maxDate and their messages never arrive.
 * A column that names them in "oan-date-limits" gets them back; every other date is upstream's, unchanged.
 * Remove this, and rename the key to "widget-data-options", once the package passes the options on.
 */
function DateWithLimitsWidget(props: { config: Config } & Config) {
    const { config } = props;
    const limited = useMemo(() => {
        const limits = config['oan-date-limits'] as Config | undefined;
        return limits ? { ...config, 'widget-data-options': { ...(config['widget-data-options'] as Config), ...limits } } : config;
    }, [config]);
    return createElement(DateInputWidget, { ...props, config: limited } as never);
}

widgetRegistry.register({ widget: 'date', component: DateWithLimitsWidget as never });
