# ------------------------------------------
# 1. Build & Test Image
# (프로젝트 루트 컨텍스트 기준: docker build -f data-pipeline/Dockerfile .)
# ------------------------------------------
FROM python:3.12-slim AS builder

ARG APP_NAME=jeonnam-edumap-server
ARG APP_VERSION=unknown
ARG GIT_COMMIT_HASH=unknown
ARG GIT_TREE_STATE=clean
ARG BUILD_DATE=unknown
ARG BUILD_NUMBER=unknown

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

# 의존성 캐싱 최적화
COPY data-pipeline/requirements.txt data-pipeline/requirements-dev.txt ./
RUN pip install --upgrade pip && \
    pip install -r requirements-dev.txt

# 소스 코드 및 테스트 복사
COPY data-pipeline/pipeline ./pipeline
COPY data-pipeline/scripts ./scripts
COPY data-pipeline/tests ./tests

# 테스트 및 커버리지 검증 (실패 시 빌드 중단)
RUN python -m pytest tests -v --cov=pipeline --cov-report=term-missing --cov-report=xml:coverage.xml

# ------------------------------------------
# 2. Production Image
# ------------------------------------------
FROM python:3.12-slim

ARG APP_NAME=jeonnam-edumap-server
ARG APP_VERSION=unknown
ARG GIT_COMMIT_HASH=unknown
ARG GIT_TREE_STATE=clean
ARG BUILD_DATE=unknown
ARG BUILD_NUMBER=unknown

LABEL org.opencontainers.image.created="${BUILD_DATE}" \
    org.opencontainers.image.authors="DarkKaiser" \
    org.opencontainers.image.url="https://github.com/DarkKaiser/jeonnam-edumap" \
    org.opencontainers.image.source="https://github.com/DarkKaiser/jeonnam-edumap" \
    org.opencontainers.image.version="${APP_VERSION}" \
    org.opencontainers.image.revision="${GIT_COMMIT_HASH}" \
    org.opencontainers.image.title="Jeonnam EduMap Server" \
    org.opencontainers.image.description="전남학생교육수당 사용처 자동 수집·지오코딩 및 정적 번들 서빙 서버" \
    build.number="${BUILD_NUMBER}"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    TZ=Asia/Seoul \
    APP_NAME="${APP_NAME}" \
    APP_VERSION="${APP_VERSION}" \
    GIT_COMMIT_HASH="${GIT_COMMIT_HASH}" \
    GIT_TREE_STATE="${GIT_TREE_STATE}" \
    BUILD_DATE="${BUILD_DATE}" \
    BUILD_NUMBER="${BUILD_NUMBER}" \
    DATA_DIR="/data" \
    SERVER_HOST="0.0.0.0" \
    SERVER_PORT="18080"

WORKDIR /app

# 필수 패키지 설치 및 비루트 사용자(1000:1000) 생성
RUN apt-get update && \
    apt-get install -y --no-install-recommends ca-certificates tzdata curl && \
    rm -rf /var/lib/apt/lists/* && \
    groupadd -g 1000 appuser && \
    useradd -u 1000 -g appuser -m -s /bin/bash appuser && \
    mkdir -p /docker-entrypoint/dist /data/cache /data/public && \
    chown -R appuser:appuser /app /docker-entrypoint /data

# 런타임 의존성만 설치
COPY data-pipeline/requirements.txt ./
RUN pip install -r requirements.txt

# 애플리케이션 코드, 엔트리포인트 및 운영 설정(secrets 서브모듈) 복사
COPY --chown=appuser:appuser data-pipeline/pipeline ./pipeline
COPY --chown=appuser:appuser data-pipeline/scripts ./scripts
COPY --chown=appuser:appuser --chmod=755 data-pipeline/docker-entrypoint.sh /docker-entrypoint/docker-entrypoint.sh
COPY --chown=appuser:appuser secrets/${APP_NAME}.운영.env /docker-entrypoint/dist/${APP_NAME}.env

USER appuser

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD curl -fsS http://localhost:18080/health || exit 1

EXPOSE 18080

ENTRYPOINT ["/docker-entrypoint/docker-entrypoint.sh"]
CMD ["python", "-m", "pipeline.server"]
