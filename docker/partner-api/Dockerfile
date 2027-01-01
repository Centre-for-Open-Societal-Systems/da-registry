# DA Registry — Partner API image.
ARG RP_VERSION=1.2.2-rc.614
FROM openg2p/openg2p-registry-partner-api:${RP_VERSION}@sha256:3680077bdbb0515005895e6953d036fcdf16c52bbc42ffa26d490c2d1c98e610

ENV REGISTRY_EXTENSION_MODULE=openg2p_registry_da_extension

COPY da-extension/ /app/da-extension/
RUN pip install --no-cache-dir /app/da-extension

