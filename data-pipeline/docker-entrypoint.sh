#!/usr/bin/env bash
set -euo pipefail

DATA_DIR="${DATA_DIR:-/data}"
CONFIG_FILE="${DATA_DIR}/config.env"

mkdir -p "${DATA_DIR}/cache" "${DATA_DIR}/public"

# 호스트 볼륨(/data/config.env)이 존재하면 미설정 환경변수에 안전하게 주입
if [ -f "${CONFIG_FILE}" ]; then
    echo "[entrypoint] 설정 파일 로드 중: ${CONFIG_FILE}"
    while IFS= read -r line || [ -n "${line}" ]; do
        # 공백·주석 라인 무시
        trimmed="${line#"${line%%[![:space:]]*}"}"
        if [ -z "${trimmed}" ] || [[ "${trimmed}" == \#* ]]; then
            continue
        fi
        key="${trimmed%%=*}"
        val="${trimmed#*=}"
        key="${key%"${key##*[![:space:]]}"}"
        # 양끝 따옴표 제거
        val="${val%\"}"
        val="${val#\"}"
        val="${val%\'}"
        val="${val#\'}"
        # 이미 컨테이너 -e 로 전달된 값이 있으면 유지
        if [ -z "${!key+x}" ] || [ -z "${!key}" ]; then
            export "${key}=${val}"
        fi
    done < "${CONFIG_FILE}"
else
    echo "[entrypoint] 안내: ${CONFIG_FILE} 파일이 없습니다. 컨테이너 환경변수로 실행합니다."
fi

exec "$@"
