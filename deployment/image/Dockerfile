FROM frappe/erpnext@sha256:9126e46a87c021049d1a2db50c4725e22318861806fa02b8a9efc0567e37abf6
USER root
RUN apt-get update -qq && apt-get install -y --no-install-recommends tesseract-ocr=5.5.0-1+b1 tesseract-ocr-eng=1:4.1.0-2 && rm -rf /var/lib/apt/lists/*
COPY bank_parser/ /opt/erb-bank-parser/
RUN /home/frappe/frappe-bench/env/bin/python -m venv --without-pip /opt/erb-bank-python && /home/frappe/frappe-bench/env/bin/python -m pip --python /opt/erb-bank-python/bin/python install --require-hashes --only-binary=:all: -r /opt/erb-bank-parser/requirements.txt && /home/frappe/frappe-bench/env/bin/python -m pip --python /opt/erb-bank-python/bin/python check
USER frappe
COPY requirements-runtime.txt /tmp/accounting-requirements-runtime.txt
RUN env/bin/pip install --no-deps --require-hashes --only-binary=:all: -r /tmp/accounting-requirements-runtime.txt && env/bin/pip check
COPY --chown=frappe:frappe easyrent_multicompany /home/frappe/frappe-bench/apps/easyrent_multicompany
COPY --chown=frappe:frappe erpnext_indonesia_localization /home/frappe/frappe-bench/apps/erpnext_indonesia_localization
RUN env/bin/pip install --no-deps -e apps/easyrent_multicompany -e apps/erpnext_indonesia_localization && ls -1 apps > sites/apps.txt && bench build --apps easyrent_multicompany,erpnext_indonesia_localization && ln -sfn /home/frappe/frappe-bench/apps/easyrent_multicompany/easyrent_multicompany/public /home/frappe/frappe-bench/assets/easyrent_multicompany && ln -sfn /home/frappe/frappe-bench/apps/erpnext_indonesia_localization/erpnext_indonesia_localization/public /home/frappe/frappe-bench/assets/erpnext_indonesia_localization
LABEL org.easyrent.custom-app="easyrent_multicompany0.4.7" org.easyrent.indonesia-revision="4c5273d14370920f3517fa75780fa497a0787c02"

ARG EASYRENT_SOURCE_COMMIT
LABEL org.opencontainers.image.source="https://github.com/easyrentbali/_erpnext" org.opencontainers.image.revision="$EASYRENT_SOURCE_COMMIT" org.easyrent.migration="zeabur-20261221"
