import { createElement } from 'react';
import { useWidgetContext } from '@openg2p/registry-widgets';

/**
 * A sub-heading inside a section: text only, no value, so the form's checks
 * and the change request leave it out (it has no widget-data-path). The
 * platform does not show panel titles, so a section that holds several parts
 * (the DA's designation, Work location and reporting) names them with this.
 * "oan-divider": true draws a line above it, between two parts.
 */
export function SubHeadingWidget(props: { config: Record<string, unknown> }) {
    const { config } = props;
    const { t } = useWidgetContext() as { t?: (key: string, options?: Record<string, unknown>) => string };
    const label = String(config['widget-label'] ?? '');
    const text = t ? t(label, { defaultValue: label }) : label;
    return createElement(
        'div',
        {
            className: 'oan-sub-heading',
            style: {
                width: '100%',
                margin: config['oan-divider'] ? '12px 0 10px' : '0 0 10px',
                paddingTop: config['oan-divider'] ? '14px' : 0,
                borderTop: config['oan-divider'] ? '1px solid var(--owt-color-primary-dark, #8aa63a)' : 'none',
                fontWeight: 600,
                fontSize: '1rem',
            },
        },
        text || label,
    );
}
