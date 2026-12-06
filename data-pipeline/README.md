# 전남학생교육수당 데이터 서버 (`jeonnam-edumap-server`)

전남광주통합특별시교육청(`www.jge.go.kr`) 공식 사용처 목록(`mi=2401&bbsId=1062`)을 주기적으로 수집·정규화·지오코딩하여 정적 번들(`manifest.json` + `stores.json.gz`)을 원자적으로 서빙하는 라즈베리파이 단일 컨테이너 서버입니다.

## 주요 기능

- **공식 12개 카테고리 1:1 전체 재동기화**: `jge.go.kr`의 `searchCate1` 12개 분류별 전체 수집 + 미분류 누락 자동 보완 + 정규화 기반 매장 고유 ID 병합 (기존 유효 좌표 재활용, 변동 0건 시 번들 재빌드·알림 생략)
- **전남광주통합특별시 주소 정규화**: 오타 접두사(`광주통합특별시`, `전남광주특별통합시` 등) 및 시·군명 누락 자동 보정
- **카카오 로컬 API 3단계 폴백 지오코딩**:
  1. 정규화 공식 주소 (`전남광주통합특별시 ...`)
  2. 구 `전라남도` 접두사 변환
  3. 핵심 도로명 / `상호명 + 시군` 키워드 검색
  - 매 100건마다 `/data/cache/geocode_cache.json` 원자적 체크포인트 저장
  - 최종 실패 레코드는 `/data/cache/failed_geocodes.csv`에 기록하고, 번들에는 `latitude: null, longitude: null`로 보존해 앱 목록 검색에서 누락 방지
- **무중단 원자적 교체 & 초경량 정적 서빙 (`:18080`)**:
  - `GET /manifest.json` (`Cache-Control: no-cache`, `ETag` / `304`)
  - `GET /stores.json.gz` (`Content-Type: application/gzip`, `Cache-Control: no-cache`, `ETag` / `304`)
  - `GET /health` (빌드 버전·커밋·동기화 상태·총 건수 JSON)
- **`notify-server` 알림 연동**: 크롤링/DOM 변경·지오코딩 API 오류·5xx 서버 오류 시 `error_occurred: true` 알림, 신규 가맹점 반영 시 요약 알림(`error_occurred: false`) 발송
- **파일 기반 로깅 & 일자·용량 하이브리드 로테이션 (`/data/logs`)**:
  - 콘솔(stdout) 출력과 함께 KST 자정 일자 로테이션 + 단일 파일 최대 용량(기본 10MB) 초과 분할 로테이션, 최대 30개 백업 자동 정리 지원
  - 서버 로그: `jeonnam-edumap-server.log` (전체 수집 시작/종료·변동 건수·HTTP 요청), `jeonnam-edumap-server.error.log` (ERROR 이상 전용)
  - 수동 CLI 로그: `jeonnam-edumap-server.cli.log`, `jeonnam-edumap-server.cli-error.log` (실행 중인 서버와 로테이션 충돌 방지)
- **내부 전용 관리자 웹 대시보드 (`:18081`) & SQLite 이력 저장소 (`/data/history/edumap_history.db`)**:
  - 퍼블릭 정적 서버(`:18080`)와 완전히 분리된 내부 전용 포트(`:18081`) + PBKDF2/세션 쿠키 인증 + 브루트포스 5회 실패 잠금
  - 상단 상태 바(정상/수집중/오류, 이전·다음 수집 시각, 지오코딩 성공률, 즉시 수집 실행 버튼) 및 4개 화면:
    1. **수집 이력**: 좌측 수집 일자 목록 / 우측 변동 사용처(`추가`·`수정`·`삭제`) 목록
    2. **전체 사용처**: 삭제 데이터 포함 누적 전체 검색·필터, 추가/수정/삭제 이력, 카카오맵·네이버맵 바로가기
    3. **지오코딩 실패 추적**: 실패 사유별 요약·상세 사유·시도한 폴백 쿼리·CSV 다운로드 (`failed_geocodes.csv` 사유 컬럼 포함)
    4. **서버 로그**: 웹에서 `server.log`/`error.log`/`cli.log` 및 로테이션 백업 실시간 조회·다운로드
  - 공통 **우측 슬라이드 상세 드로어**: 행 클릭 시 생애주기 타임라인, 지오코딩 단계/쿼리 상세, 주소/좌표 복사 제공

---

## 라즈베리파이 배포 가이드 (Jenkins + NPM + notify-server)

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

### 2. `secrets` 서브모듈 운영 설정 입력 및 호스트 데이터 폴더 생성

민감 설정은 Private 서브모듈(`secrets/`, `DarkKaiser/jeonnam-edumap-secrets`)로 관리됩니다.

1. `secrets/jeonnam-edumap-server.운영.env`에 **`KAKAO_REST_API_KEY`**, **`NOTIFY_APP_KEY`**, 그리고 내부 관리자 대시보드용 **`ADMIN_PASSWORD_HASH`**(또는 `ADMIN_PASSWORD`)를 입력 후 `secrets` 저장소에 커밋·푸시합니다.
   ```bash
   # PBKDF2-SHA256 관리자 비밀번호 해시 생성
   python -m pipeline.admin_auth --hash-password
   ```
2. 라즈베리파이에 영속 볼륨 디렉토리를 1회 생성합니다:
   ```bash
   sudo mkdir -p /usr/local/docker/jeonnam-edumap/cache /usr/local/docker/jeonnam-edumap/public /usr/local/docker/jeonnam-edumap/logs /usr/local/docker/jeonnam-edumap/history
   sudo chown -R 1000:1000 /usr/local/docker/jeonnam-edumap
   ```
   *(최초 이력 DB 구축 시 기존 수집 데이터를 모두 초기화하려면 배포 전에 아래 명령을 실행합니다)*:
   ```bash
   docker stop jeonnam-edumap-server || true
   rm -rf /usr/local/docker/jeonnam-edumap/cache/* \
          /usr/local/docker/jeonnam-edumap/public/* \
          /usr/local/docker/jeonnam-edumap/history/*
   ```
   *(Docker 빌드 시 `secrets/jeonnam-edumap-server.운영.env`가 이미지로 패키징되며, 컨테이너 기동 시 `docker-entrypoint.sh`가 `/data/jeonnam-edumap-server.env`로 자동 배치·로드합니다.)*

### 3. Jenkins Pipeline Job 실행

- Jenkins에서 Pipeline Job 생성 → `data-pipeline/Jenkinsfile` 지정 후 빌드 실행
- 자동으로 `pytest` 커버리지 검증 → `darkkaiser/jeonnam-edumap-server:latest` 빌드 → 컨테이너 교체 실행(`--add-host=api.darkkaiser.com:192.168.219.110`) → 최근 5개 태그만 유지 → 텔레그램 결과 알림이 수행됩니다.

### 4. Nginx Proxy Manager (NPM) 연결

- Proxy Host 추가:
  - Domain: 예) `edumap.darkkaiser.com`
  - Forward Hostname / IP: `<라즈베리파이 IP>` / Port: `18080`
  - SSL: Let's Encrypt 활성화 (`Force SSL` 권장)
- 확인:
  ```bash
  curl https://edumap.darkkaiser.com/health
  curl https://edumap.darkkaiser.com/manifest.json
  curl -I https://edumap.darkkaiser.com/stores.json.gz
  ```

### 5. 내부 관리자 대시보드 접속 및 수동 갱신·로그 확인

- **내부 관리자 웹 대시보드**: 내부 네트워크(LAN) 브라우저에서 `http://<라즈베리파이_내부IP>:18081` 접속 *(NPM에는 `18080`만 연결하여 외부 노출 차단)*

```bash
# 공식 12개 카테고리 전체 재동기화 즉시 실행 (알림 포함)
docker exec jeonnam-edumap-server python -m scripts.build_dataset --source jge --notify

# 호스트에서 실시간 서버 로그 / 에러 전용 로그 확인
tail -f /usr/local/docker/jeonnam-edumap/logs/jeonnam-edumap-server.log
tail -f /usr/local/docker/jeonnam-edumap/logs/jeonnam-edumap-server.error.log
```

---

## 로컬 개발 & 테스트

```bash
cd data-pipeline
pip install -r requirements-dev.txt
python -m pytest tests -v --cov=pipeline
```
