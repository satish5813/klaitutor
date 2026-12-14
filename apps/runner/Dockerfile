FROM python:3.12.8-slim
RUN useradd --uid 10001 --no-create-home runner
WORKDIR /srv
COPY runner.py .
USER runner
EXPOSE 8200
