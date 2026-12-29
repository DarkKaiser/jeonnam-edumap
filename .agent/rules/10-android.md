---
trigger: glob
globs: app/**
---

# 안드로이드 앱 (`app/`) 전용 규칙

## 아키텍처 및 상태 관리

- 패키지 계층(`data/` → `domain/` → `ui/`, DI는 `di/AppModule.kt`)을 유지합니다. `domain/`에는 Android 프레임워크 의존성을 넣지 않습니다.
- `MainMapViewModel`은 `FilterState`/`OverlayUiState`/`CameraState`를 조합한 `uiState: StateFlow<MainUiState>`를 중심으로 노출하며, 스플래시·동기화 진행률은 `syncProgress: StateFlow<SyncProgress>`로 분리 노출합니다.
- 지도 카메라 이동·범위 맞춤·줌 단계 변경은 `CameraMoveCommand`, `CameraBoundsCommand`, `ZoomStepCommand`처럼 고유 `id`를 가진 일회성 명령과 소비 콜백(`on*CommandConsumed`) 패턴을 유지합니다.

## Room DB 및 스키마 마이그레이션

- 매장 DB(`AppDatabase`, `jeonnam_edumap.db`)와 사용자 활동 전용 DB(`UserActivityDatabase`, `user_activity.db`)를 물리적으로 분리 유지하며, 두 DB 모두 `exportSchema = true`로 `app/schemas/`에 스키마를 저장합니다. (`backup_rules.xml`·`data_extraction_rules.xml`에서 대용량 `jeonnam_edumap.db`만 제외하고 `user_activity.db`는 Auto Backup/기기 이전 대상에 유지)
- `StoreEntity`는 `AppDatabase`, 사용자 활동 엔티티(`BookmarkEntity`, `RecentSearchEntity`, `StoreNoteEntity`)는 `UserActivityDatabase`가 실제 DAO를 제공합니다. 엔티티 수정 시 해당 DB의 `version`을 올리고 명시적 `Migration`을 작성해 `AppModule`에 등록하며, 업그레이드 시 파괴적 마이그레이션으로 사용자 데이터를 유실시키지 않습니다(다운그레이드 시에만 `fallbackToDestructiveMigrationOnDowngrade` 허용).
- `app/schemas/*.json`은 직접 수정하지 않고 KSP 빌드로 생성·갱신합니다.

## 좌표 미정 매장 · 시드 · 동기화 규칙

- 온라인 예매처 등 지오코딩 불가 매장은 `latitude = null`, `longitude = null`로 저장됩니다. 지도 핀에서는 제외하되, 목록·전체 검색·상세 시트에서는 누락 없이 표시(`위치 미확인` 처리)되도록 null 안전하게 다룹니다.
- `StoreSyncManager`는 최초 실행 시 `app/src/main/assets/seed_stores.json`을 로드하고, 원격 `manifest.json` 버전 변경 시 `stores.json.gz`의 SHA-256 검증 및 최대 크기 제한 확인 후 `replaceAllStores`로 원자적 반영합니다. 이 검증 단계를 우회하지 않습니다.

## Kakao Maps SDK v2 및 설정 주입

- `KakaoMapContainer`는 `AndroidView`와 `LifecycleEventObserver`로 `MapView`의 `resume()`/`pause()` 생명주기를 관리합니다. `MapView` 콜백 내부에서는 `rememberUpdatedState`를 사용해 최신 상태를 참조합니다.
- `BuildConfig.KAKAO_NATIVE_APP_KEY`, `BuildConfig.DATA_MANIFEST_URL` 및 릴리스 서명 설정(`RELEASE_STORE_FILE`, `RELEASE_STORE_PASSWORD`, `RELEASE_KEY_ALIAS`, `RELEASE_KEY_PASSWORD`)은 `app/build.gradle.kts`의 `localPropOrSecretOrEnv()`를 통해서만 주입합니다. `DATA_MANIFEST_URL` 미설정 시 내장 시드로, 릴리스 서명 키 미설정 시 unsigned 빌드로 안전 동작해야 합니다.
- APK/AAB 출력 파일명은 `base.archivesName`(`jeonnam-edumap-v{versionName}-b{versionCode}`)으로 통일 유지합니다.

## 테스트 작성 및 실행

- 단위 테스트는 `app/src/test/`에 배치하며 JUnit4, `kotlinx-coroutines-test`, `Turbine`, `OkHttp MockWebServer`를 사용합니다.
- ViewModel·동기화·클러스터링·줌 정책 로직을 수정하면 대응하는 `*Test.kt`를 함께 보강하고 `./gradlew testDebugUnitTest`로 확인합니다.
- Windows 환경에서 기본 `JAVA_HOME`/PATH가 Java 8로 잡혀 Gradle이 실패하거나 멈추는 경우, `JAVA_HOME`을 Android Studio 내장 JBR(`C:\Program Files\Android\Android Studio\jbr`)로 지정하고 `--offline` 옵션으로 `.\gradlew.bat testDebugUnitTest assembleDebug`를 실행합니다. 반복 빌드가 빠르도록 `--no-daemon`은 생략합니다.
