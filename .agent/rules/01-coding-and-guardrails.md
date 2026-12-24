---
trigger: always_on
---

# 공통 작업 규칙 및 가드레일

## 커뮤니케이션 및 코드 변경 범위

- 모든 설명, 코드 리뷰, 주요 주석, 커밋 제안은 **한국어**로 작성합니다.
- 기존 코드의 아키텍처·네이밍·포맷팅 스타일을 준수하며, 요청 범위 밖의 대규모 리팩토링·파일 이동·스타일 일괄 변경을 금지합니다.
- 아래 변경 전에는 반드시 사용자에게 사전 승인을 받습니다.
  - 새 외부 라이브러리·패키지 추가 (`gradle/libs.versions.toml`, `data-pipeline/requirements*.txt`)
  - DB 스키마 변경 (`AppDatabase`·`UserActivityDatabase` 엔티티/버전, `history_store.py`·`geocoder.py` SQLite 테이블)
  - Docker 포트(`18080`, `18081`)·볼륨(`/data`)·배포 워크플로우(`.github/workflows/deploy.yml`) 변경

## 민감 정보 및 보안 가드레일

- `local.properties`, `secrets/**`, `*.env` 파일의 실제 값(API 키, 비밀번호, 해시, 토큰, 내부 IP·도메인, SSH 정보)을 응답·코드·로그·문서에 **절대 출력하거나 하드코딩하지 않습니다**. 반드시 상대 경로와 키 이름만 참조합니다.
- 코드나 지침에 개인 PC 절대 경로를 기재하지 않습니다.

## 자동 생성 파일 보호

- 아래 파일·디렉토리는 수동 편집하지 않으며, 원본 소스 수정 후 빌드·도구로 재생성합니다.
  - `app/schemas/*.json` (Room KSP 자동 export 산출물)
  - `app/build/`, `build/`, `.gradle/`
  - `data-pipeline/.coverage`, `coverage.xml`

## 앱 ↔ 데이터 서버 공통 계약 (동시 검토 필수)

- **공식 12개 업종 코드**(`EDUCATION`, `CAREER_APTITUDE`, `ARTS_EXPERIENCE`, `OUTDOOR_EXPERIENCE`, `SPORTS_ACTIVITY`, `SPORTS_GOODS`, `MUSICAL_INSTRUMENT`, `KIDS_APPAREL`, `OPTICAL`, `IT_DEVICES`, `ACCOMMODATION`, `TRANSPORTATION` + `OTHER`)는 `app/.../domain/model/Store.kt`의 `StoreCategory`와 `data-pipeline/pipeline/categories.py`의 `OFFICIAL_CATEGORIES`가 1:1 일치해야 합니다.
- **시·군 명칭**(전남 22개 시·군 + `전남 외`)은 `JeonnamSigungu.kt`와 `categories.py` 간 일관성을 유지합니다.
- **정적 번들 계약**: `manifest.json` + `stores.json.gz` (`SCHEMA_VERSION = 1`) 필드명·SHA-256 검증·좌표(`latitude`, `longitude`) nullable 계약을 변경할 때는 `builder.py`와 `SyncModels.kt`·`StoreSyncManager.kt`를 함께 점검합니다.

## 수정 후 검증 원칙

- `app/` 수정 후 가능한 범위에서 `./gradlew testDebugUnitTest` 또는 `assembleDebug`로 검증합니다.
- `data-pipeline/` 수정 후 가능한 범위에서 `cd data-pipeline`에서 `python -m pytest tests -v`를 실행해 회귀를 확인합니다.
