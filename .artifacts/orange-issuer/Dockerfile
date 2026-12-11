FROM gcr.io/dds-treinamentos/dds-webtools:20261009-103945
COPY torre_access.py /app/torre_access.py
COPY patch.py /tmp/orange-issuer-patch.py
RUN python /tmp/orange-issuer-patch.py
