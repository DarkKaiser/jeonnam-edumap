#!/usr/bin/env bash
set -euo pipefail

log_info() {
    echo "[$(date +'%Y-%m-%d %H:%M:%S')] [INFO] $*"
}

log_warn() {
    echo "[$(date +'%Y-%m-%d %H:%M:%S')] [WARN] $*"
}

log_error() {
    echo "[$(date +'%Y-%m-%d %H:%M:%S')] [ERROR] $*" >&2
}

APP_NAME="${APP_NAME:-jeonnam-edumap-server}"
BASE_DATA_DIR="${DATA_DIR:-/data}"
CONFIG_FILE="${BASE_DATA_DIR}/${APP_NAME}.env"
LATEST_CONFIG_FILE="/docker-entrypoint/dist/${APP_NAME}.env"

mkdir -p "${BASE_DATA_DIR}"

# secrets 서브모듈에서 패키징된 최신 운영 설정을 ${DATA_DIR}/${APP_NAME}.env 로 자동 배치
if [ -f "${LATEST_CONFIG_FILE}" ]; then
    log_info "최신 설정 파일을 ${CONFIG_FILE} 로 배치 중..."
    mv -f "${LATEST_CONFIG_FILE}" "${CONFIG_FILE}" || {
        log_error "설정 파일 배치 실패: ${LATEST_CONFIG_FILE} -> ${CONFIG_FILE}"
        exit 1
    }
    chmod 600 "${CONFIG_FILE}" || log_warn "설정 파일 권한(600) 적용 실패: ${CONFIG_FILE}"
    log_info "설정 파일 배치 완료"
else
    log_warn "배포 설정 파일이 없습니다: ${LATEST_CONFIG_FILE} (기존 ${CONFIG_FILE} 또는 환경변수 사용)"
fi

# ${CONFIG_FILE} 가 존재하면 미설정 환경변수에 안전하게 주입
if [ -f "${CONFIG_FILE}" ]; then
    log_info "설정 파일 로드 중: ${CONFIG_FILE}"
    while IFS= read -r line || [ -n "${line}" ]; do
        # Windows CRLF 개행 제거
        line="${line%$'\r'}"
        trimmed="${line#"${line%%[![:space:]]*}"}"
        if [ -z "${trimmed}" ] || [[ "${trimmed}" == \#* ]] || [[ "${trimmed}" != *=* ]]; then
            continue
        fi
        key="${trimmed%%=*}"
        val="${trimmed#*=}"
        key="${key%"${key##*[![:space:]]}"}"
        if [[ ! "${key}" =~ ^[A-Za-z_][A-Za-z0-9_]*$ ]]; then
            log_warn "유효하지 않은 환경변수 키를 건너뜁니다: ${key}"
            continue
        fi
        val="${val#"${val%%[![:space:]]*}"}"
        val="${val%"${val##*[![:space:]]}"}"
        if [[ "${val}" =~ ^\"(.*)\"$ ]]; then
            val="${BASH_REMATCH[1]}"
        elif [[ "${val}" =~ ^\'(.*)\'$ ]]; then
            val="${BASH_REMATCH[1]}"
        fi
        if [ -z "${!key+x}" ] || [ -z "${!key}" ]; then
            export "${key}=${val}"
        fi
    done < "${CONFIG_FILE}"
else
    log_warn "${CONFIG_FILE} 파일이 없습니다. 컨테이너 환경변수로 실행합니다."
fi

# .env 에서도 DATA_DIR 이 지정되지 않았다면 기본값(/data) 보장 및 하위 디렉토리 생성
export DATA_DIR="${DATA_DIR:-${BASE_DATA_DIR}}"
mkdir -p "${DATA_DIR}/cache" "${DATA_DIR}/public" "${DATA_DIR}/logs" "${DATA_DIR}/history"

log_info "애플리케이션 시작: $*"
exec "$@"
