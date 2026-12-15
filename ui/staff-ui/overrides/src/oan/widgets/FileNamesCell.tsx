'use client';

import { asList, fileLabel } from './files';

type Props = { config: Record<string, any> };

/**
 * The certificates of one row in the Education table: the names of its files,
 * comma separated, the whole list in the tooltip; "-" for none.
 *
 * The table gives a cell the row's value in "widget-data-default" on every
 * render. The widget's own value is copied from it once, when the cell is
 * first drawn, and would show the old files after the row is edited.
 */
export function FileNamesCell({ config }: Props) {
    const names = asList(config['widget-data-default']).map(fileLabel).join(', ');
    return (
        <span
            title={names}
            style={{
                display: 'inline-block',
                maxWidth: 260,
                overflow: 'hidden',
                textOverflow: 'ellipsis',
                whiteSpace: 'nowrap',
                verticalAlign: 'bottom',
            }}
        >
            {names || '-'}
        </span>
    );
}
