FROM python:3.13-slim AS builder

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

WORKDIR /home/turbo-dev/my-projects

RUN python -m pip install --no-cache-dir --upgrade pip build

COPY household-auth ./household-auth
COPY turbo-poker-tracker ./turbo-poker-tracker

WORKDIR /home/turbo-dev/my-projects/turbo-poker-tracker

RUN python -m build --wheel

FROM python:3.13-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

WORKDIR /home/turbo-dev/my-projects

RUN adduser --disabled-password --gecos "" appuser

COPY household-auth ./household-auth
COPY --from=builder /home/turbo-dev/my-projects/turbo-poker-tracker/dist/ /tmp/dist/

RUN python -m pip install --no-cache-dir --upgrade pip \
    && python -m pip install --no-cache-dir /tmp/dist/*.whl \
    && rm -rf /tmp/dist

WORKDIR /home/turbo-dev/my-projects/turbo-poker-tracker

COPY turbo-poker-tracker/templates ./templates
COPY turbo-poker-tracker/static ./static

USER appuser

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
