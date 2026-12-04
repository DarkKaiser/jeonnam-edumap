# 전남학생교육수당 사용처 맵 (`jeonnam-edumap`)

전남광주통합특별시교육청(`www.jge.go.kr`)에서 운영하는 **전남학생교육수당(전남 꿈 실현 공생카드)** 사용처를 목록과 카카오맵에서 빠르고 직관적으로 조회·검색할 수 있는 **안드로이드 네이티브 앱(`app/`)**과 **라즈베리파이 단일 Docker 컨테이너 데이터 서버(`data-pipeline/`)** 모노레포입니다.

## 프로젝트 구성

| 디렉토리 | 설명 |
| --- | --- |
| `app/` | 안드로이드 앱 (`com.darkkaiser.jeonnamedumap`, Kotlin + Jetpack Compose + Kakao Maps SDK v2 `2.15.2` + Room + Hilt) |
| `data-pipeline/` | 라즈베리파이 단일 컨테이너 서버 (`darkkaiser/jeonnam-edumap-server`, Python 3.12 + Jenkinsfile + `notify-server` 텔레그램 알림 연동) |

## 주요 기능

- **3단계 적응형 지도 표시 & 자동 재조회**: 지도 이동·축소 멈춤(250ms debounce) 시 활성 필터 기준으로 자동 재조회 (`광역 시·군 개수 배지` → `거리 기반 클러스터` → `개별 업종 핀 / 동일 건물 묶음 핀`)
- **동일 건물(동일 좌표) 묶음 핀**: 같은 건물에 2곳 이상 등록된 사용처는 `N곳` 묶음 핀으로 표시하고 탭 시 건물 매장 선택 시트 제공
- **공식 12개 업종 & 전남 22개 시·군 + `전남 외` 필터**: 교육청 홈페이지(`jge.go.kr`) `searchCate1` 12개 분류를 1:1 반영
- **좌표 미정 매장 보존**: 온라인 예매처 등 지오코딩 불가 매장도 목록·전체 검색에서 `위치 미확인` 배지로 누락 없이 조회
- **오프라인 고속 검색 & 원격 증분 동기화**: 내장 시드 데이터(242건)로 즉시 실행되며, 라즈베리파이 HTTPS 서버의 `manifest.json` 버전 변경 시에만 `stores.json.gz`를 SHA-256 검증 후 Room DB에 반영
- **라즈베리파이 Jenkins CI/CD & `notify-server` 알림**: 크롤링/DOM 변경 오류·지오코딩 API 오류 시 에러 알림, 신규 가맹점 반영 시 요약 알림을 `notify-server` 경유 텔레그램으로 발송

## 시작하기

### 1. 안드로이드 앱 (`app/`)
1. 서브모듈 포함 클론: `git clone --recursive <저장소 URL>` (기존 클론 시 `git submodule update --init --recursive`)
2. `secrets/android/local.secrets.properties` (또는 로컬 `local.properties`)에 `KAKAO_NATIVE_APP_KEY`(카카오 디벨로퍼스 카카오맵 ON + Android 패키지명 `com.darkkaiser.jeonnamedumap`·키 해시 등록) 및 `DATA_MANIFEST_URL` 입력
   - 로드 우선순위: `local.properties` → `secrets/android/local.secrets.properties` → 환경변수
3. **Android Studio**에서 프로젝트 루트를 열어 Gradle Sync 후 실행 (또는 `./gradlew testDebugUnitTest assembleDebug`)

### 2. 라즈베리파이 데이터 서버 (`data-pipeline/`)
상세 배포 및 Jenkins·NPM·`notify-server` 연동 방법은 [data-pipeline/README.md](data-pipeline/README.md)를 참고하세요.
