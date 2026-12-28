FROM node:24-slim AS frontend
WORKDIR /web
COPY package*.json ./
RUN npm ci --no-fund --no-audit
COPY tsconfig.json index.html ./
COPY public public
COPY src src
RUN npm run build

FROM python:3.13-slim
WORKDIR /erp
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd --create-home erp && install -d -m 700 -o erp -g erp /erp/.private
COPY app.py domain.py store.py extract.py reports.py vault.py gateway.py mail_sync.py operations.py digest.py office.py access.py advanced.py carrier.py merch.py portal.py export_docs.py ./
COPY file_store.py ledger.py warehouse.py finance_ops.py ./
COPY --from=frontend /web/dist dist
USER erp
EXPOSE 8127
CMD ["python","-m","uvicorn","app:app","--host","0.0.0.0","--port","8127"]
