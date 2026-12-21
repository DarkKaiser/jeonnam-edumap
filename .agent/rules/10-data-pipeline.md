---
trigger: glob
globs: data-pipeline/**
---

# 데이터 파이프라인 및 서버 (`data-pipeline/`) 전용 규칙

## 경량 런타임 및 표준 라이브러리 우선

- 라즈베리파이 단일 컨테이너 경량화를 위해 런타임 의존성은 `requirements.txt`(`requests`, `beautifulsoup4`)만 유지합니다.
- 공개 HTTP 서버(`server.py`, `:18080`)와 내부 관리자 서버(`admin_server.py`, `:18081`)는 표준 라이브러리 `ThreadingHTTPServer`, 영속 저장소(`edumap_history.db`, `geocode_cache.db`)는 `sqlite3` WAL 모드 기반으로 구현되어 있습니다. Flask/FastAPI 등 외부 프레임워크를 임의로 도입하지 않습니다.
- 동시 워커 상한(공개 32 / 관리자 16)·Keep-Alive 고갈 방지·비동기 `503` 거절 정책과 관리자 서버의 번들 동시성 락(`_bundle_ops_lock`)을 유지합니다.

## 포트 분리 및 관리자 대시보드 보안

- 공개 포트(`:18080`, `/health`, `/manifest.json`, `/stores.json.gz`)와 내부 LAN 전용 관리자 포트(`:18081`)는 분리 유지합니다. `/health` 응답에는 내부 예외 원문을 노출하지 않습니다.
- 관리자 API·인증 수정 시 아래 보안 통제를 유지합니다.
  - PBKDF2-SHA256 해시 + `HttpOnly`/`SameSite=Strict` 세션 쿠키 + 상태 변경 요청의 `X-CSRF-Token` 검증
  - 로그인 `Content-Type: application/json` 강제(415) 및 IP별 브루트포스 잠금
  - 응답 CSP(`_ADMIN_CSP`), 요청 본문 상한(`MAX_REQUEST_BODY_BYTES`), 로그 파일명 화이트리스트(`_SAFE_LOG_FILENAME_RE`, 경로 탐색 차단), CSV 내보내기 수식 인젝션 방어

## 원자적 번들 · 보호 가드 · 동시성

- `builder.py`의 번들 교체 순서는 반드시 `stores.json.gz`(결정적 `mtime=0`, `fsync`, 복원 무결성 검증) → `manifest.json` 순으로 `os.replace`합니다.
- `MIN_RETENTION_RATIO` 급감 보호 가드와 서버↔CLI 간 파일 프로세스 락(`/data/.sync.lock`)을 우회하지 않습니다.
- 모든 타임스탬프와 로그 로테이션은 `KST` (`timezone(timedelta(hours=9))`)를 기준으로 기록합니다.
- 지오코딩 최종 실패 매장은 `latitude: null, longitude: null`로 번들에 보존하고, 일시 오류(`5xx`/네트워크)는 영구 실패 캐시에 기록하지 않습니다.

## 관리자 정적 UI (`pipeline/admin_ui/`)

- `admin_ui/`는 번들러 없는 바닐라 HTML/CSS/JS로 유지합니다.
- 새 정적 파일(CSS/JS/SVG 등)을 추가하면 `admin_server.py`의 `_STATIC_ASSETS` 화이트리스트에 반드시 등록합니다.

## 테스트 및 배포 검증

- 기능 수정 시 `data-pipeline/tests/`에 `pytest` 테스트를 추가·갱신합니다.
- Docker `builder` 스테이지가 `python -m pytest tests -v --cov=pipeline`을 통과해야만 프로덕션 이미지가 빌드되므로, 로컬에서 동일 명령으로 사전 검증합니다.
