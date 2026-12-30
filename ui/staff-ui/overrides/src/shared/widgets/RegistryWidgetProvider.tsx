'use client';

import { useMemo, type ComponentProps } from 'react';
import { WidgetProvider, createWidgetStore } from '@openg2p/registry-widgets';
import { useTranslations } from 'next-intl';
import { useRuntimeConfig } from '@/context/RuntimeConfigContext';
import { dataSourceRequestHandler } from '@/shared/services';
import { brandingToWidgetTheme } from './brandingToWidgetTheme';
// OAN: the only change to upstream's file. Registers the OAN widgets once,
// after the package's defaults, wherever registry widgets render.
import '@/oan/widgets/register';
import { installDateEntry } from '@/oan/widgets/dateEntry';

type RegistryWidgetProviderProps = ComponentProps<typeof WidgetProvider>;

export function RegistryWidgetProvider({
  t,
  theme,
  store,
  dataSourceRequestHandler: handler,
  ...props
}: RegistryWidgetProviderProps) {
  const translations = useTranslations();
  const { config } = useRuntimeConfig();
  const brandingTheme = useMemo(
    () => brandingToWidgetTheme(config.branding),
    [config.branding],
  );
  const widgetStore = useMemo(() => store ?? createWidgetStore(), [store]);
  const fullDateMessage = translations.has('validation_date_full') ? translations('validation_date_full') : 'Enter the full date';
  installDateEntry(widgetStore, { message: fullDateMessage });

  return (
    <div ref={(element) => { if (element) installDateEntry(widgetStore, { message: fullDateMessage }, element); }} style={{ display: 'contents' }}>
      <WidgetProvider
        {...props}
        store={widgetStore}
        t={t ?? translations}
        theme={theme ?? brandingTheme}
        dataSourceRequestHandler={handler ?? dataSourceRequestHandler}
      />
    </div>
  );
}
