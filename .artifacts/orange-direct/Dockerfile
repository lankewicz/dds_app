FROM gcr.io/dds-treinamentos/dds-webtools@sha256:80b2afda5feae00db2fe44b1a3180b37a63d4ddce99e3b686b417de706451c15
COPY monitor_read_access.py /app/monitor_read_access.py
COPY patch.py /tmp/orange-direct-patch.py
RUN python /tmp/orange-direct-patch.py
