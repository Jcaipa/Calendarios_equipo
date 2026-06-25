FROM python:3.13-slim

RUN pip install --no-cache-dir \
    google-auth google-auth-oauthlib google-auth-httplib2 \
    google-api-python-client gspread pandas pytz python-dotenv

WORKDIR /app

COPY extraccion_data_completa.py .
COPY run.sh .

RUN chmod +x run.sh

CMD ["python", "extraccion_data_completa.py"]
