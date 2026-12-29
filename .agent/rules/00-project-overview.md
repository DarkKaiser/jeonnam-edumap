---
trigger: always_on
---

# 프로젝트 개요 (`jeonnam-edumap`)

전남광주통합특별시교육청(`www.jge.go.kr`) **전남학생교육수당** 사용처를 조회·검색하는 **안드로이드 네이티브 앱(`app/`)**과 **라즈베리파이 단일 Docker 컨테이너 데이터 서버(`data-pipeline/`)** 모노레포입니다.

## 기술 스택 및 주요 버전

- **Android (`app/`)**: Kotlin `2.2.10`, AGP `9.5.3`, KSP `2.3.6`, Java 17, `minSdk 26` / `targetSdk 36`
  - UI/DI: Jetpack Compose BOM `2025.02.00` (Material 3), Hilt `2.60.1`, Kakao Maps SDK v2 `2.15.2`
  - 데이터/네트워크: Room `2.8.5`, DataStore `1.1.2`, OkHttp `4.12.0`, `kotlinx-serialization-json` `1.7.3`
  - 테스트: JUnit `4.13.2`, `kotlinx-coroutines-test` `1.9.0`, Turbine `1.2.0`, OkHttp MockWebServer
- **Data Pipeline (`data-pipeline/`)**: Python `3.12` (`python:3.12-slim` 멀티스테이지 Docker)
  - 런타임 의존성: `requests==2.34.2`, `beautifulsoup4==4.15.0` (HTTP 서버·SQLite는 표준 라이브러리 사용)
  - 테스트: `pytest`, `pytest-cov`
  - CI/CD: GitHub Actions (`.github/workflows/deploy.yml` → ARM64 빌드·GHCR 푸시·라즈베리파이 SSH 배포, `.github/workflows/pages.yml` → `submodules: false`로 `docs/` GitHub Pages 자동 배포)

## 핵심 디렉토리 역할

| 경로 | 역할 |
| --- | --- |
| `app/` | 안드로이드 앱 (`com.darkkaiser.jeonnamedumap`), 내장 시드(`app/src/main/assets/seed_stores.json`), Room 스키마(`app/schemas/`) |
| `data-pipeline/pipeline/` | 크롤러(`jge_fetcher.py`), 정규화(`normalizer.py`), 지오코더(`geocoder.py`), 원자적 번들(`builder.py`), SQLite 이력(`history_store.py`), 스케줄러(`scheduler.py`), 공개 서버(`server.py`, `:18080`), 내부 관리자 서버(`admin_server.py`, `:18081`), 관리자 정적 UI(`admin_ui/`) |
| `data-pipeline/scripts/` | 수동 수집·빌드 CLI(`build_dataset.py`), 안드로이드 시드 생성(`generate_seed.py`) |
| `data-pipeline/tests/` | 파이프라인·관리자 서버 `pytest` 단위/통합 테스트 |
| `docs/` | Google Play 출시용 개인정보처리방침(`privacy-policy.html`) 및 스토어 등록 이미지(`store/`) |
| `secrets/` | Private Git 서브모듈 (`jeonnam-edumap-secrets`). 민감 설정 파일 보관 (아래 참고) |

## 민감 설정 폴더 (`secrets/`)

- `secrets/android/local.secrets.properties`: 안드로이드 빌드 시 `KAKAO_NATIVE_APP_KEY`, `DATA_MANIFEST_URL` 및 (선택) 릴리스 서명 키(`RELEASE_STORE_FILE`, `RELEASE_STORE_PASSWORD`, `RELEASE_KEY_ALIAS`, `RELEASE_KEY_PASSWORD`) 주입 (우선순위: `local.properties` → `secrets/android/local.secrets.properties` → 환경변수)
- `secrets/android/release.jks`: 안드로이드 릴리스 APK/AAB 서명용 PKCS12 키스토어 (미설정 환경에서는 unsigned 빌드)
- `secrets/jeonnam-edumap-server.개발.env` / `secrets/jeonnam-edumap-server.운영.env`: 데이터 서버 환경변수 (`KAKAO_REST_API_KEY`, `NOTIFY_APP_KEY`, `ADMIN_PASSWORD_HASH` 등). 전체 키 템플릿은 `data-pipeline/jeonnam-edumap-server.env.example` 참조
- `secrets/docker-compose.yml`: 운영 컨테이너 실행 설정

## 로컬 실행 · 빌드 · 테스트 명령어

- **안드로이드 단위 테스트 및 빌드** (루트에서):
  - 디버그 테스트·APK: `./gradlew testDebugUnitTest assembleDebug` (Windows: `.\gradlew.bat testDebugUnitTest assembleDebug`)
  - 릴리스 서명 APK·AAB: `./gradlew assembleRelease` / `./gradlew bundleRelease` (`base.archivesName`으로 `jeonnam-edumap-v{versionName}-b{versionCode}-{buildType}` 생성)
- **데이터 파이프라인 테스트 및 커버리지** (`data-pipeline/`에서):
  - `python -m pytest tests -v --cov=pipeline`
- **수동 데이터 수집 / 안드로이드 시드 생성 / 관리자 비밀번호 해시** (`data-pipeline/`에서):
  - `python -m scripts.build_dataset --source jge`
  - `python -m scripts.generate_seed`
  - `python -m pipeline.admin_auth --hash-password`
