# 전남학생교육수당 사용처 데이터 서버 (`jeonnam-edumap-server`)

전남광주통합특별시교육청(`www.jge.go.kr`) 공식 사용처 목록(`mi=2401&bbsId=1062`)을 주기적으로 수집·정규화·지오코딩하여 안드로이드 앱용 정적 번들(`manifest.json` + `stores.json.gz`)을 원자적으로 서빙하고, 내부 전용 관리자 웹 대시보드(`:18081`)와 SQLite 수집 이력 저장소를 함께 제공하는 라즈베리파이 단일 Docker 컨테이너 서버입니다.

---

## 주요 기능

### 1. 크롤링 · 정규화 · 지오코딩 파이프라인
- **공식 12개 카테고리 1:1 전체 재동기화**: `jge.go.kr`의 `searchCate1` 12개 분류별 전체 수집 + 미분류 누락 자동 보완 + 정규화 기반 12자리 안정 해시 ID(`시·군|상호명|주소`) 병합
  - 기존 유효 좌표는 재활용하며, 실제 데이터 변동이 0건(`no_change`)이면 번들 재빌드·알림을 생략합니다.
  - 0건 수집 또는 기존 건수 대비 최소 유지 비율(`MIN_RETENTION_RATIO`, 기본 70%) 미만 급감 시 기존 정상 번들을 보호합니다.
- **전남광주통합특별시 주소 정규화 & 업종 분류**:
  - 오타 광역 접두사(`광주통합특별시`, `전남광주특별통합시`, `전감광주통합특별시`, `잔라남도`, `광주통합` 등), 시·군명 누락, `완도군.읍`·구 지번(`1050의 1` → `1050-1`)을 자동 보정하며, `광양시청로`·`전남도청로`·`전남대로`처럼 도로명에 시·군명·`전남`이 포함된 주소는 훼손하지 않습니다.
  - 미분류 매장의 원본 업종 판별 시 영문 약어(`IT`, `SRT`) 단어 경계 매칭 및 `도서대여` 복합 예외를 적용합니다.
- **카카오 로컬 API 다단계 폴백 지오코딩**:
  1. 정규화 공식 주소 (`전남광주통합특별시 ...`)
  2. 구 `전라남도` 접두사 변환 및 실측 행정명/도로명 오타 보정(내장 사전 + 선택 외부 `/data/cache/address_typos.json` 오버라이드 지원)
  3. 핵심 도로명(`~번길`/`길` 포함)·지번·도로명 뒤 병기 지번 추출 — 주소 검색에서 행정구역 중심점(`REGION`·본번 누락) 응답을 차단해 읍·면·동 중심 오매핑을 방지
  4. 키워드 폴백 (`시·군 + 상호명` → 법인·괄호 정제 상호명 → 본문/괄호 내 아파트·건물명) — 카카오 검색 결과에서 응답 주소의 시·군 일치 여부를 검증해 타 시·군 오매핑을 차단
  - 매 100건마다 `/data/cache/geocode_cache.db`(SQLite WAL)에 변경분만 증분 트랜잭션으로 커밋하며, 기존 `geocode_cache.json`이 있으면 최초 로드 시 자동 무중단 마이그레이션(`.migrated.*` 백업) 및 손상 감지 시 `.corrupt.<timestamp>` 백업 후 초기화합니다.
  - 일시 오류(`5xx`/네트워크/비정상 JSON)는 짧은 백오프 재시도 후 영속 실패 캐시에 넣지 않으며, 영구 실패 캐시는 `GEOCODE_FAILED_RETRY_DAYS`(기본 14일) 쿨다운을 적용해 API 쿼터 낭비를 방지합니다.
  - 최종 실패 레코드는 `/data/cache/failed_geocodes.csv`(수식 인젝션 방어 적용)에 기록하고, 번들에는 `latitude: null, longitude: null`로 보존합니다.

### 2. 공개 정적 번들 서버 (`:18080`)
- **무중단 원자적 교체 & 초경량 서빙**: `stores.json.gz`(복원 무결성 검증·결정적 gzip `mtime=0`·`fsync`) → `manifest.json` 순으로 `os.replace` 교체
- **ETag 캐싱 & 프로토콜 안정성**: `(st_ino, mtime_ns, size)` 기준 ETag 캐싱(304 응답 시 디스크 읽기/해싱 생략, Weak ETag 및 RFC 9110 `304` 준수), 동시 워커 상한(공개 32 / 관리자 16)·Keep-Alive 고갈 방지·비동기 `503` 거절, `daemon_threads=True` 및 소켓 타임아웃(15초) 적용
- **공개 엔드포인트**:
  - `GET /manifest.json` (`Cache-Control: no-cache`, `ETag` / `304`)
  - `GET /stores.json.gz` (`Content-Type: application/gzip`, `Cache-Control: no-cache`, `ETag` / `304`)
  - `GET /health` (빌드 버전·커밋·동기화 상태·총 건수·`hasError` 플래그 반환 — 내부 예외 원문 비노출)

### 3. 내부 전용 관리자 웹 대시보드 (`:18081`) & SQLite 이력 저장소
- **포트 분리 및 인증 보안**: 퍼블릭 포트(`:18080`)와 완전히 분리된 내부 LAN 전용 포트(`:18081`)에서 실행
  - PBKDF2-SHA256(26만 회 반복, 비밀번호 1024바이트 상한) + `HttpOnly`/`SameSite=Strict` 세션 쿠키(최대 100세션) + `X-CSRF-Token` 검증
  - 로그인 엔드포인트 `Content-Type: application/json` 강제(415) 및 IP별 5회 연속 실패 잠금(15분 윈도우 TTL + 동시 요청 TOCTOU 슬롯 차단)
- **대시보드 UI 및 4개 화면**:
  - **공통 UI**: 다크/라이트 모드(`localStorage` 유지), 로그인 아이디 저장, 상단 상태 바(정상/수집중/오류, 이전·다음 수집 시각, 누적 사용처, 지오코딩 성공률·최근 API 호출/재사용·`수동 N건` 배지, 즉시 수집 실행·알림 테스트 버튼), 수집 진행 중 실시간 프로그레스 배너, 접이식 시·군별/업종별 분포 요약(클릭 시 필터 이동), 공통 `N개씩 보기` 드롭다운, `[처음][이전][다음][마지막]` 페이지네이션, 자동 갱신(수집 진행 중 2.5초 상태 폴링 · 평상시 수동/1분/5분 주기 선택), 설정 메뉴(다크/라이트 테마·키보드 단축키(`?`)·서버 상태/빌드 버전)
  - **1. 수집 이력**: 좌측 수집 회차 목록 / 우측 변동 사용처(`추가`·`수정`·`삭제`) 목록 및 해당 회차 지오코딩 실패 바로가기
  - **2. 전체 사용처**: `등록`/`삭제` 포함 누적 전체 검색·필터(시·군, 업종, 계층형 지오코딩 상태/`수동 지정` 포함), 생애주기 날짜, 카카오맵 바로가기, 인증 기반 CSV 다운로드
  - **3. 지오코딩 실패 추적**: 최신 회차 기본 조회 및 과거 회차 조회·최신 복귀 버튼, `온라인 URL 제외` 필터, 실패 사유별 요약 칩, 시도한 폴백 쿼리 상세, 선택 항목 지오코딩 일괄 재시도(최대 50건), 인증 기반 CSV 다운로드(수식 인젝션 방어)
  - **4. 서버 로그**: `jeonnam-edumap-server.log` → `error.log` → CLI 로그 → 로테이션 백업 순 조회·실시간 추적(3초 폴링)·레벨 필터(`WARN+`/`ERROR`, Traceback 멀티라인 유지)·키워드 필터·안전 다운로드(`.log` 계열 화이트리스트, 경로 탐색 차단, 활성 로그 `Content-Length` 초과 방지)
  - **공통 우측 슬라이드 상세 드로어**: 슬라이드·페이드 애니메이션, 연속 탐색(`Alt+←/→`, 저장 후 자동 다음), 수동 좌표 보정·삭제 및 단건 지오코딩 재시도(즉시 번들 반영), 생애주기 타임라인, 지오코딩 상태 배지·좌표·매칭 단계/쿼리(현재 `변환성공` 상태면 과거 실패 이력 숨김), 카카오맵 이동 및 주소/좌표 복사
- **SQLite WAL 이력 저장소 (`/data/history/edumap_history.db`)**:
  - `no_change` 회차 경량 갱신으로 라즈베리파이 SD카드 쓰기 절감
  - 오래된 이력 자동 정리(최근 200회차 이력 / 최근 30회차 실패 상세) 및 `PRAGMA wal_checkpoint(TRUNCATE)` 적용

### 4. 스케줄러 · 파일 로깅 · 알림 연동
- **백그라운드 스케줄러 & 멀티프로세스 락**:
  - 컨테이너 재시작 시 `manifest.json` 및 최근 완료 회차 시각 기준으로 남은 대기 시간만 유지하며, 수집 실패 시 7일 방치 대신 **지수 백오프 자동 재시도**(빈 번들 10분→20분→40분→80분, 기존 번들 1시간→2시간→4시간)를 수행합니다.
  - 서버 스케줄러·관리자 즉시 수집·수동 CLI(`docker exec`) 간 동시 실행 충돌을 파일 기반 프로세스 락(`/data/.sync.lock`)으로 방지합니다.
- **파일 기반 로깅 & 하이브리드 로테이션 (`/data/logs`)**:
  - 콘솔(stdout) 출력과 함께 KST 자정 일자 로테이션 + 단일 파일 최대 용량(기본 10MB) 분할 로테이션, 최대 보관 개수(`LOG_BACKUP_COUNT`, 기본 30개) 및 로그 디렉토리 백업 총 용량 상한(`LOG_MAX_TOTAL_MB`, 기본 256MB) 자동 정리
  - 서버 로그: `jeonnam-edumap-server.log`, `jeonnam-edumap-server.error.log`
  - 수동 CLI 로그: `jeonnam-edumap-server.cli.log`, `jeonnam-edumap-server.cli-error.log`
- **`notify-server` 텔레그램 알림 연동**:
  - 크롤링/DOM 변경·지오코딩 실패율 초과·5xx 서버 오류 시 오류 알림(`error_occurred: true`), 최초 수집 및 실제 변동 반영 시 요약 알림(`error_occurred: false`) 발송
  - 비동기 알림 워커 풀(`ThreadPoolExecutor(max_workers=2)` + 스레드별 `Session`) 제한 및 공개 서버 5xx 오류 60초 쿨다운 적용, 알림 오류가 배포 완료 회차를 실패로 덮어쓰지 않도록 격리

---

## 디렉토리 구조

```text
data-pipeline/
├── Dockerfile                          # 멀티스테이지(builder pytest + production python:3.12-slim)
├── docker-entrypoint.sh                # 호스트 .env 안전 로드 및 비루트 기동
├── jeonnam-edumap-server.env.example   # 환경변수 전체 템플릿
├── requirements.txt                    # 고정 버전 런타임 의존성 (requests, beautifulsoup4)
├── requirements-dev.txt                # 테스트 의존성 (pytest, pytest-cov)
├── pipeline/
│   ├── jge_fetcher.py                  # 교육청(jge.go.kr) 공식 12개 카테고리 크롤러
│   ├── categories.py                   # 공식 12개 업종 및 전남 22개 시·군 정의
│   ├── normalizer.py                   # 주소 정규화, 오타 보정, 12자리 안정 해시 ID 생성
│   ├── geocoder.py                     # 카카오/네이버 다단계 폴백 지오코더 & 영속 캐시
│   ├── builder.py                      # stores.json.gz / manifest.json 원자적 번들 빌더
│   ├── history_store.py                # SQLite(WAL) 수집 이력·누적 마스터·실패 추적 저장소
│   ├── scheduler.py                    # 백그라운드 주기 스케줄러, 백오프 재시도, 프로세스 락
│   ├── server.py                       # 공개 HTTP 서버(:18080) 및 메인 엔트리포인트
│   ├── admin_auth.py                   # PBKDF2 해시, 세션, CSRF, 브루트포스 방어
│   ├── admin_server.py                 # 내부 관리자 대시보드 HTTP 서버(:18081)
│   ├── admin_ui/                       # 대시보드 정적 UI (index.html, login.html, styles.css, app.js, login.js, theme-init.js, logo.svg)
│   ├── logging_config.py               # KST 일자·용량 하이브리드 로테이션 로깅 설정
│   └── notifier.py                     # notify-server REST API 클라이언트
├── scripts/
│   ├── build_dataset.py                # 수동 수집(jge/file)·지오코딩·번들 생성 CLI
│   └── generate_seed.py                # 안드로이드 내장용 seed_stores.json 생성 스크립트
└── tests/                              # pytest 단위·통합 테스트
```

---

## 주요 환경변수

전체 옵션과 상세 설명은 [jeonnam-edumap-server.env.example](jeonnam-edumap-server.env.example)을 참고하세요.

| 구분 | 변수명 | 기본값 | 설명 |
| --- | --- | --- | --- |
| 기본 서버 | `SERVER_HOST`, `SERVER_PORT`, `DATA_DIR` | `0.0.0.0`, `18080`, `/data` | 공개 HTTP 서버 바인딩 및 영속 데이터 루트 |
| 지오코딩 | `GEOCODER_PROVIDER`, `KAKAO_REST_API_KEY` | `kakao`, `""` | 지오코딩 공급자(`kakao`/`naver`/`none`) 및 API 키 |
| 지오코딩 | `CHECKPOINT_EVERY`, `GEOCODE_FAILED_RETRY_DAYS` | `100`, `14` | 캐시 체크포인트 주기(건), 실패 캐시 재시도 쿨다운(일) |
| 스케줄 | `SYNC_INTERVAL_HOURS`, `RUN_ON_STARTUP_IF_EMPTY`, `FETCH_DELAY_SECONDS`, `MIN_RETENTION_RATIO` | `168`, `true`, `0.4`, `0.70` | 정기 수집 주기(시간), 초기 빈 번들 시 즉시 수집, 요청 간격(초), 급감 보호 최소 유지 비율 |
| 알림 | `NOTIFY_API_URL`, `NOTIFY_APP_KEY`, `NOTIFY_APPLICATION_ID` | `""`, `""`, `jeonnam-edumap-server` | `notify-server` REST API 연동 설정 |
| 알림 | `NOTIFY_ON_SUCCESS`, `NOTIFY_GEOCODE_FAIL_RATE_THRESHOLD` | `true`, `0.10` | 갱신 성공 요약 알림 여부, 지오코딩 실패율 경고 임계치 |
| 로깅 | `LOG_ENABLED`, `LOG_LEVEL`, `LOG_MAX_BYTES`, `LOG_BACKUP_COUNT`, `LOG_MAX_TOTAL_MB` | `true`, (자동), `10485760`, `30`, `256` | 파일 로깅 활성/레벨, 단일 파일 상한, 백업 개수·총 용량 상한(MB) |
| 관리자 | `ADMIN_ENABLED`, `ADMIN_HOST`, `ADMIN_PORT`, `ADMIN_USERNAME` | `true`, `0.0.0.0`, `18081`, `admin` | 내부 전용 관리자 대시보드 포트 및 계정 |
| 관리자 | `ADMIN_PASSWORD_HASH` (권장) / `ADMIN_PASSWORD` | `""` | PBKDF2-SHA256 해시 또는 개발용 평문 비밀번호 (미설정 시 로그인 잠금) |
| 관리자 | `ADMIN_SESSION_TTL_HOURS`, `ADMIN_COOKIE_SECURE`, `ADMIN_MAX_FAILED_ATTEMPTS`, `ADMIN_LOCKOUT_SECONDS` | `24`, `false`, `5`, `300` | 세션 만료(시간), 쿠키 Secure 플래그, 브루트포스 잠금 정책 |

---

## 라즈베리파이 배포 가이드 (GitHub Actions + GHCR + NPM + notify-server)

### 1. `notify-server.json` 애플리케이션 등록

기존 `notify-server` 설정의 `notify_api.applications`에 아래 항목 1건을 추가합니다:

```json
{
  "id": "jeonnam-edumap-server",
  "title": "전남교육수당 데이터 서버",
  "description": "전남학생교육수당 사용처 수집·지오코딩 서버",
  "default_notifier_id": "my-telegram",
  "app_key": "<생성한_시크릿_앱_키>"
}
```

### 2. 라즈베리파이 호스트 데이터 폴더 및 운영 `.env` / `docker-compose.yml` 배치

민감 설정과 운영 Compose 파일은 Private 서브모듈(`secrets/`, `DarkKaiser/jeonnam-edumap-secrets`)로 관리되며, **Docker 이미지에는 포함되지 않고** 호스트 볼륨(`/data`)에서 런타임으로 로드됩니다.

1. 라즈베리파이에 영속 볼륨 디렉토리를 1회 생성합니다(컨테이너 비루트 사용자 `1000:1000` 소유권 필요):
   ```bash
   sudo mkdir -p /usr/local/docker/jeonnam-edumap/cache \
                 /usr/local/docker/jeonnam-edumap/public \
                 /usr/local/docker/jeonnam-edumap/logs \
                 /usr/local/docker/jeonnam-edumap/history
   sudo chown -R 1000:1000 /usr/local/docker/jeonnam-edumap
   ```
2. `secrets/jeonnam-edumap-server.운영.env`에 **`KAKAO_REST_API_KEY`**, **`NOTIFY_APP_KEY`**, 내부 관리자 대시보드용 **`ADMIN_PASSWORD_HASH`**를 입력해 `secrets` 저장소에 보관하고, 라즈베리파이의 `/usr/local/docker/jeonnam-edumap/jeonnam-edumap-server.env`에 배치합니다.
   ```bash
   # PBKDF2-SHA256 관리자 비밀번호 해시 생성
   python -m pipeline.admin_auth --hash-password

   # 비루트 컨테이너 사용자(appuser, 1000:1000) 읽기 권한 보장
   sudo chown 1000:1000 /usr/local/docker/jeonnam-edumap/jeonnam-edumap-server.env
   sudo chmod 600 /usr/local/docker/jeonnam-edumap/jeonnam-edumap-server.env
   ```
3. `secrets/docker-compose.yml`을 라즈베리파이의 `/usr/local/docker/jeonnam-edumap/docker-compose.yml`에 배치합니다.

### 3. GitHub Actions 자동 배포 (`.github/workflows/deploy.yml`)

- `main` 브랜치에 `data-pipeline/**`, `.github/workflows/deploy.yml`, `.dockerignore` 변경 사항이 푸시되거나 `workflow_dispatch`로 수동 실행하면 자동 배포됩니다.
- 자동으로 ARM64 러너에서 `pytest` 커버리지 검증(`--target builder`) → `ghcr.io/darkkaiser/jeonnam-edumap-server:latest` (및 버전 태그) 빌드·푸시 → 라즈베리파이 SSH 접속 및 `docker compose pull && docker compose up -d --remove-orphans` → 헬스체크 → 구버전 이미지 정리(`docker image prune -f`) → 텔레그램 결과 알림이 수행됩니다.
- 필수 GitHub Repository Secrets: `SSH_HOST`, `SSH_PORT`, `SSH_USER`, `SSH_KEY` (라즈베리파이 SSH 배포용), `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` (배포 결과 알림용)

### 4. Nginx Proxy Manager (NPM) 연결

- Proxy Host 추가 (**`18080` 포트만 외부 연결**, `18081`은 내부 LAN 전용 유지):
  - Domain: 예) `edumap.example.com`
  - Forward Hostname / IP: `<라즈베리파이 IP>` / Port: `18080`
  - SSL: Let's Encrypt 활성화 (`Force SSL` 권장)
- 확인:
  ```bash
  curl https://edumap.example.com/health
  curl https://edumap.example.com/manifest.json
  curl -I https://edumap.example.com/stores.json.gz
  ```

### 5. 내부 관리자 대시보드 접속 및 수동 CLI·로그 확인

- **내부 관리자 웹 대시보드**: 내부 네트워크(LAN) 브라우저에서 `http://<라즈베리파이_내부IP>:18081` 접속

```bash
# 공식 12개 카테고리 전체 재동기화 즉시 실행 (알림 포함)
docker exec jeonnam-edumap-server python -m scripts.build_dataset --source jge --notify

# 영구 실패 캐시까지 쿨다운 무시하고 강제 재지오코딩
docker exec jeonnam-edumap-server python -m scripts.build_dataset --source jge --retry-failed-days 0 --notify

# CSV/JSON 파일 기반 수동 적재 (보호 가드·이력 DB·알림 동일 적용)
docker exec jeonnam-edumap-server python -m scripts.build_dataset --source file --input-file /data/stores.csv --notify

# 호스트에서 실시간 서버 로그 / 에러 전용 로그 확인
tail -f /usr/local/docker/jeonnam-edumap/logs/jeonnam-edumap-server.log
tail -f /usr/local/docker/jeonnam-edumap/logs/jeonnam-edumap-server.error.log
```

### 6. 운영 데이터 완전 초기화 및 처음부터 재수집

지오코딩 로직 변경 등으로 기존 좌표 캐시·번들·이력 DB를 모두 비우고 처음부터 깨끗하게 재수집하려면 아래 순서로 진행합니다.

> **주의**:
> - GitHub Actions 배포 워크플로우(`.github/workflows/deploy.yml`)는 `main` 브랜치 기준으로 실행되므로, 코드 변경 사항이 있다면 **먼저 `main` 브랜치에 머지**한 뒤 진행하세요.
> - `/usr/local/docker/jeonnam-edumap` 디렉토리 자체를 삭제·재생성하면 소유자가 `root:root`로 바뀌어 컨테이너(`appuser`, `1000:1000`) 쓰기 오류가 발생합니다. **하위 파일만 삭제**하고 소유권을 `1000:1000`으로 유지하세요.
> - `jeonnam-edumap-server.env`와 `docker-compose.yml`은 이미지에 포함되지 않으므로 삭제하지 말고 유지하세요. (만약 `.env`까지 삭제했다면 `secrets/jeonnam-edumap-server.운영.env`를 다시 배치하고 `chown 1000:1000` 및 `chmod 600`을 적용해야 합니다.)
> - 전체 최초 수집(약 1.1만 건 지오코딩) 완료 전까지(약 15~30분) `/manifest.json`, `/stores.json.gz`는 `503`을 반환하므로 비활성 시간대 진행을 권장합니다.

```bash
# 1. 기존 컨테이너 중지 (진행 중인 수집·DB 쓰기 충돌 방지)
docker stop jeonnam-edumap-server

# 2. 영속 데이터 전체 삭제 (cache / public / history / logs / 락 파일)
sudo rm -rf /usr/local/docker/jeonnam-edumap/cache/* \
            /usr/local/docker/jeonnam-edumap/public/* \
            /usr/local/docker/jeonnam-edumap/history/* \
            /usr/local/docker/jeonnam-edumap/logs/* \
            /usr/local/docker/jeonnam-edumap/.sync.lock

# 3. 소유권 확인 (비루트 컨테이너 사용자 1000:1000)
sudo chown -R 1000:1000 /usr/local/docker/jeonnam-edumap
```

이후 **컨테이너를 다시 시작(`docker compose up -d`)하거나 GitHub Actions 워크플로우를 실행**하면 `RUN_ON_STARTUP_IF_EMPTY=true` 설정에 따라 최초 전체 수집이 즉시 시작됩니다. 진행 상황은 관리자 대시보드(`http://<라즈베리파이_내부IP>:18081`) 또는 로그(`tail -f /usr/local/docker/jeonnam-edumap/logs/jeonnam-edumap-server.log`)에서 실시간 확인할 수 있습니다.

---

## 로컬 개발 & 테스트

```bash
cd data-pipeline
pip install -r requirements-dev.txt
python -m pytest tests -v --cov=pipeline
```
