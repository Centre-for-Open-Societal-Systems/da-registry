import { createElement, Fragment } from 'react';
import { HeaderSectionWidget, ParentLookupWidget, widgetRegistry } from '@openg2p/registry-widgets';
import { FileListCellWidget } from './FileListCellWidget';
import { FileNamesCell } from './FileNamesCell';
import { GeoByPositionWidget } from './GeoByPositionWidget';
import { FILE_LIST_CELL, RecordFilesTableWidget } from './RecordFilesTableWidget';
import { ReportsToWidget } from './ReportsToWidget';
import { SubHeadingWidget } from './SubHeadingWidget';
import { SelectByRightWidget } from './SelectByRightWidget';
import { PROFILE_PHOTO_VARIANT, ProfilePhotoWidget } from './ProfilePhotoWidget';
import { EthiopianTwinWidget } from './EthiopianTwinWidget';
import './dateWithLimits';

// The widget package uploads a section's photo, and sets the field named by
// the widget's "image" path (record_image_document_id), only for widgets of
// type "header-section" (sectionFiles.ts). The profile photo keeps that type in
// the section metadata so its upload takes that route, and is told apart by
// "widget-variant". Every other header-section is upstream's widget, unchanged.
type Props = { config: Record<string, unknown> } & Record<string, unknown>;

function hasPicture(config: Props['config']): boolean {
    const paths = (config['widget-data-path'] ?? {}) as Record<string, unknown>;
    return Boolean(paths.image || paths.imageUrl);
}

// Upstream's header draws a picture slot whatever it is given. A header whose
// metadata names no picture (the DA record header: the status and its reason;
// the photo is in Personal details) would show an empty avatar, so the slot is
// hidden for it. The class is the one upstream gives the header.
function HeaderSectionOrVariant(props: Props) {
    if (props.config['widget-variant'] === PROFILE_PHOTO_VARIANT) {
        return createElement(ProfilePhotoWidget, props);
    }
    const header = createElement(HeaderSectionWidget, props as never);
    if (hasPicture(props.config)) return header;
    const headerClass = `header-section-widget-${props.config['widget-id']}`;
    return createElement(
        Fragment,
        null,
        header,
        createElement('style', null, `.${headerClass} .hdr-avatar-wrapper { display: none; }`),
    );
}

widgetRegistry.register({ widget: 'header-section', component: HeaderSectionOrVariant });

// OAN's own widget type: several files in one table cell (the certificates of
// an education & professional record). A table cell widget gets the cell value
// and onChange from the table.
widgetRegistry.register({ widget: 'oan-file-list-cell', component: FileListCellWidget as never });

// The platform's table shows a row's files as the text "Attached". The same
// table, with the rows' files listed under it and a View button each, and a
// starred label while the table is required (the platform shows none); a table
// without a file column or a require action is upstream's, unchanged. See
// RecordFilesTableWidget.
widgetRegistry.register({ widget: 'dialog-table', component: RecordFilesTableWidget as never });

// The table draws a cell as text unless it is a select (drawn without the
// registry) or a parent-lookup, so RecordFilesTableWidget hands the table the
// file column as a parent-lookup with widget-variant "oan-file-list-cell". Its
// "Add record" dialog field has the id "<table>-dlg-<n>-<column>" and gets the
// file list; a table cell ("<table>-view-row-<n>-col-<column>") gets the files'
// names, read-only, as does any other id. Every other parent-lookup is
// upstream's widget, unchanged.
const DIALOG_FIELD_ID = /-dlg-\d+-/;

function ParentLookupOrFileList(props: Props) {
    if (props.config['widget-variant'] === FILE_LIST_CELL) {
        const inDialog = DIALOG_FIELD_ID.test(String(props.config['widget-id'] ?? ''));
        return createElement((inDialog ? FileListCellWidget : FileNamesCell) as never, props);
    }
    return createElement(ParentLookupWidget, props as never);
}

widgetRegistry.register({ widget: 'parent-lookup', component: ParentLookupOrFileList });

// Position: the platform's select, without the positions the signed-in user
// may not give (a supervisor registers development agents, an administrator
// anyone). The API enforces the same rule. See SelectByRightWidget.
widgetRegistry.register({ widget: 'oan-select-by-right', component: SelectByRightWidget as never });

// "Reports to" in Designation, location and reporting: the DA-ID of the person
// this one reports to, chosen from a list of the people in the register, with
// their name and designation shown under it. On the DA form the list holds the
// people of a higher designation in the same place. See ReportsToWidget.
widgetRegistry.register({ widget: 'oan-reports-to', component: ReportsToWidget as never });

// A sub-heading inside a section (text only, no value): names the parts of a
// section that holds several, as the DA's designation, Work location and reporting.
widgetRegistry.register({ widget: 'oan-sub-heading', component: SubHeadingWidget as never });

// The Work location, as far down as the position needs it (a supervisor: the
// Woreda; an administrator: none). Upstream's geo widget, unchanged, wherever
// the widget carries no "oan-location-depth". See GeoByPositionWidget.
widgetRegistry.register({ widget: 'geo-hierarchy', component: GeoByPositionWidget as never });

// Read-only Ethiopian display beside Gregorian date inputs.
widgetRegistry.register({ widget: 'oan-ethiopian-twin', component: EthiopianTwinWidget as never });

// A date picker opened inside an "Add record" dialog: the dialog's field grid
// scrolls (overflow: auto), so the calendar, which drops below its box, was cut
// off at the grid's edge and only its first line, or nothing, showed. While a
// calendar is open the grid lets it overflow; otherwise it scrolls as before.
const DIALOG_CALENDAR_STYLE_ID = 'oan-dialog-calendar';
if (typeof document !== 'undefined' && !document.getElementById(DIALOG_CALENDAR_STYLE_ID)) {
    const style = document.createElement('style');
    style.id = DIALOG_CALENDAR_STYLE_ID;
    style.textContent =
        '.dialog-table-modal .overflow-auto:has(.absolute.z-50) { overflow: visible !important; }';
    document.head.appendChild(style);
}

// Home address (96_home_address.sql) has a row of its own, as wide as the phone
// and email columns together. A section gives every label half of its row, so
// the address box started in the middle of the section, away from the boxes
// above it, and kept the platform's 180px, which shows about 16 characters of
// a 200-character address. Here the label is as wide as a label in the phone
// column (a quarter of the row, less the 40px each column keeps to its
// divider), and the box runs from there to the end of the row. Narrow screens
// stack label and box, as the platform does.
const HOME_ADDRESS_STYLE_ID = 'oan-home-address';
if (typeof document !== 'undefined' && !document.getElementById(HOME_ADDRESS_STYLE_ID)) {
    const field = '[data-widget-id="address_line_1"]';
    const label = `${field} .owt-field-label.owt-field-label.owt-field-label`;
    const labelWidth = 'calc((100% - 80px) / 4)';
    const style = document.createElement('style');
    style.id = HOME_ADDRESS_STYLE_ID;
    style.textContent =
        `@media (min-width: 640px) { ${label} { width: ${labelWidth} !important; ` +
        `min-width: ${labelWidth} !important; max-width: ${labelWidth} !important; } } ` +
        `${field} input { width: 100% !important; }`;
    document.head.appendChild(style);
}

// Designation, location and reporting (97c_designation_location_reporting.sql)
// stacks its three parts, each as wide as the section, and a section gives
// every label half of its row: the boxes started in the middle of the page.
// The labels here are as wide as a label of the contact section's phone column,
// as the home address's are above. The edit window names the section
// "<id>-edit". Narrow screens stack label and box, as the platform does.
const DA_SERVICE_STYLE_ID = 'oan-da-service';
if (typeof document !== 'undefined' && !document.getElementById(DA_SERVICE_STYLE_ID)) {
    const label = ['da_service', 'da_service-edit']
        .map((id) => `[data-section-id="${id}"] .owt-field-label.owt-field-label.owt-field-label`)
        .join(', ');
    const labelWidth = 'calc((100% - 80px) / 4)';
    const style = document.createElement('style');
    style.id = DA_SERVICE_STYLE_ID;
    style.textContent =
        `@media (min-width: 640px) { ${label} { width: ${labelWidth} !important; ` +
        `min-width: ${labelWidth} !important; max-width: ${labelWidth} !important; } }`;
    document.head.appendChild(style);
}
