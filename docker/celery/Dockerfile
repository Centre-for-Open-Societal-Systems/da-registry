# DA Registry — Celery worker and beat image.
ARG RP_VERSION=1.2.2-rc.614
FROM openg2p/openg2p-registry-celery:${RP_VERSION}@sha256:ee866089a278fb3a5b650b762b913fbdcd3532b840d663502d7538f6300a5063

ENV REGISTRY_EXTENSION_MODULE=openg2p_registry_da_extension

COPY da-extension/ /app/da-extension/
RUN pip install --no-cache-dir /app/da-extension

