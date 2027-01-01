# 전남학생교육수당 사용처 맵 (`jeonnam-edumap`)

전남광주통합특별시교육청(`www.jge.go.kr`)에서 운영하는 **전남학생교육수당(전남 꿈 실현 공생카드)** 사용처를 목록과 카카오맵에서 빠르고 직관적으로 조회·검색할 수 있는 **안드로이드 네이티브 앱(`app/`)**과 **라즈베리파이 단일 Docker 컨테이너 데이터 서버(`data-pipeline/`)** 모노레포입니다.

---

## 프로젝트 구성

| 디렉토리 | 설명 |
| --- | --- |
| `app/` | 안드로이드 네이티브 앱 (`com.darkkaiser.jeonnamedumap`, Kotlin 2.2 + Jetpack Compose + Kakao Maps SDK v2 `2.15.2` + Room + Hilt, `minSdk 26` / `targetSdk 36`) |
| `data-pipeline/` | 라즈베리파이 단일 Docker 컨테이너 데이터 서버 (`ghcr.io/darkkaiser/jeonnam-edumap-server`, Python 3.12 + 정적 번들 서빙 `:18080` + 내부 전용 관리자 웹 대시보드 `:18081` + SQLite 이력 DB + GitHub Actions CI/CD + `notify-server` 알림) |
| `docs/` | Google Play 개인정보처리방침(`privacy-policy.html`) 및 스토어 등록 애셋(`store/`), `.github/workflows/pages.yml`로 GitHub Pages 배포 |
| `secrets/` | Private Git 서브모듈 (`DarkKaiser/jeonnam-edumap-secrets`, 안드로이드 로컬 키·릴리스 키스토어 및 데이터 서버 운영/개발 `.env`·`docker-compose.yml` 관리) |

---

## 전체 아키텍처

```text
전남광주통합특별시교육청 (jge.go.kr)
        │  주 1회 자동 수집 (실패 시 지수 백오프 재시도) + 수동 수집(웹/CLI)
        ▼
라즈베리파이 Docker 컨테이너 (jeonnam-edumap-server)
  ├── 공개 HTTP 서버 (:18080) ──▶ Nginx Proxy Manager (HTTPS) ──▶ Android 앱 (Room DB 증분 동기화)
  │     · /health, /manifest.json, /stores.json.gz (ETag/304 캐싱)
  ├── 내부 관리자 대시보드 (:18081, LAN 전용)
  │     · 수집 이력 / 전체 사용처 / 지오코딩 실패 추적 / 실시간 서버 로그
  └── notify-server 연동 ──▶ 텔레그램 알림 (갱신 요약 · 수집/API/5xx 오류)
```

---

## 주요 기능

### 안드로이드 앱 (`app/`)
- **3단계 적응형 지도 표시 & 자동 재조회**: 지도 이동·축소 멈춤(250ms debounce) 시 활성 필터 기준으로 자동 재조회 (`광역 시·군 개수 배지` → `거리 기반 클러스터` → `개별 업종 핀 / 동일 건물 묶음 핀`)
- **동일 건물(동일 좌표) 묶음 핀**: 같은 건물에 2곳 이상 등록된 사용처는 `N곳` 묶음 핀으로 표시하고 탭 시 건물 매장 선택 시트 제공
- **공식 12개 업종 & 전남 22개 시·군 + `전남 외` 필터**: 교육청 홈페이지(`jge.go.kr`) `searchCate1` 12개 분류를 1:1 반영
- **좌표 미정 매장 보존**: 온라인 예매처 등 지오코딩 불가 매장도 목록·전체 검색에서 `위치 미확인` 배지로 누락 없이 조회
- **오프라인 고속 검색 & 원격 증분 동기화**: 내장 시드 데이터로 즉시 실행되며, 라즈베리파이 HTTPS 서버의 `manifest.json` 버전 변경 시에만 `stores.json.gz`를 SHA-256 검증 후 Room DB에 반영
- **즐겨찾기 · 개인 메모 · 최근 본 곳**: 별도 경량 DB(`user_activity.db`)로 분리 저장해 Auto Backup/기기 이전을 지원하며, 메모·최근 목록도 지도에서 모아보기 가능
- **길찾기 & 매장 검색 바로가기**: 이동수단(자동차·대중교통·도보) 선택 후 카카오맵·네이버지도 길찾기 및 매장 검색 연동
- **맞춤 편의 기능 & 수당 이용 안내**: 우리 지역(시작 위치) 설정, 지도/스카이뷰·시스템/라이트/다크 테마 전환, 연간 수당 마감(12월 15일) D-Day 안내

### 라즈베리파이 데이터 서버 (`data-pipeline/`)
- **공식 12개 카테고리 전체 재동기화 & 다단계 지오코딩**: 주소 정규화·실측 오타 보정 및 카카오 로컬 API 다단계 주소/건물명/상호 키워드 폴백(시·군 일치 검증·실패 캐시 쿨다운 포함)
- **내부 전용 관리자 웹 대시보드 (`:18081`)**: 다크/라이트 모드, PBKDF2·세션 쿠키·CSRF·브루트포스 잠금 인증, 4개 운영 탭(수집 이력 / 전체 사용처 / 지오코딩 실패 추적 / 서버 로그), 수동 좌표 보정·단건/일괄 지오코딩 재시도·알림 테스트, 우측 슬라이드 상세 드로어, 즉시 수집 실행 버튼 제공
- **운영 안정성 & 알림 연동**: SQLite WAL 이력 저장소(보존 정책 자동 정리), 서버↔CLI 프로세스 락, 일자·용량 하이브리드 로그 로테이션(총 용량 상한 포함), `notify-server` 경유 텔레그램 알림(5xx 쿨다운·스레드풀 제한)

---

## 시작하기

### 1. 저장소 클론 (서브모듈 포함)

```bash
git clone --recursive <저장소 URL>
# 이미 클론한 경우 서브모듈 초기화
git submodule update --init --recursive
```

### 2. 안드로이드 앱 (`app/`)

1. `secrets/android/local.secrets.properties` (또는 루트 `local.properties`)에 아래 항목을 입력합니다.
   - `KAKAO_NATIVE_APP_KEY`: 카카오 디벨로퍼스 네이티브 앱 키 (카카오맵 활성화 + 패키지명 `com.darkkaiser.jeonnamedumap`·키 해시 등록 필요)
   - `DATA_MANIFEST_URL`: 데이터 서버 `manifest.json` HTTPS URL
   - *(선택, 릴리스 서명)* `RELEASE_STORE_FILE`, `RELEASE_STORE_PASSWORD`, `RELEASE_KEY_ALIAS`, `RELEASE_KEY_PASSWORD` + 키스토어 파일(`secrets/android/release.jks`, 미설정 시 unsigned 빌드)
   - 로드 우선순위: `local.properties` → `secrets/android/local.secrets.properties` → 환경변수
2. **Android Studio**에서 프로젝트 루트를 열어 Gradle Sync 후 실행하거나 CLI로 빌드·테스트합니다.

```bash
# 단위 테스트 및 디버그 APK 빌드
./gradlew testDebugUnitTest assembleDebug

# 릴리스 APK / Google Play용 AAB 빌드
./gradlew assembleRelease
./gradlew bundleRelease
```

### 3. 라즈베리파이 데이터 서버 (`data-pipeline/`)

로컬 개발·테스트:

```bash
cd data-pipeline
pip install -r requirements-dev.txt
python -m pytest tests -v --cov=pipeline
```

상세 아키텍처, 환경변수, API, GitHub Actions·NPM·`notify-server` 배포 및 관리자 대시보드 운영 가이드는 [data-pipeline/README.md](data-pipeline/README.md)를 참고하세요.
