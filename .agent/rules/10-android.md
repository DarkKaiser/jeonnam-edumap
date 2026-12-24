---
trigger: glob
globs: app/**
---

# 안드로이드 앱 (`app/`) 전용 규칙

## 아키텍처 및 상태 관리

- 패키지 계층(`data/` → `domain/` → `ui/`, DI는 `di/AppModule.kt`)을 유지합니다. `domain/`에는 Android 프레임워크 의존성을 넣지 않습니다.
- `MainMapViewModel`은 `StateFlow<MainUiState>` 단일 상태 노출과 `FilterState`/`OverlayUiState`/`CameraState` 조합 패턴을 따릅니다.
- 지도 카메라 이동·범위 맞춤·줌 단계 변경은 `CameraMoveCommand`, `CameraBoundsCommand`, `ZoomStepCommand`처럼 고유 `id`를 가진 일회성 명령과 소비 콜백(`on*CommandConsumed`) 패턴을 유지합니다.

## Room DB 및 스키마 마이그레이션

- `AppDatabase`는 `exportSchema = true`이며 스키마는 `app/schemas/`에 저장됩니다.
- 엔티티(`StoreEntity`, `BookmarkEntity`, `RecentSearchEntity`, `StoreNoteEntity`)를 수정할 때는 반드시 `version`을 올리고 명시적 `Migration`을 작성해 `AppModule`에 등록합니다. `fallbackToDestructiveMigration()`으로 사용자 북마크·메모·최근 검색을 날리지 않습니다.
- `app/schemas/*.json`은 직접 수정하지 않고 KSP 빌드로 생성·갱신합니다.

## 좌표 미정 매장 · 시드 · 동기화 규칙

- 온라인 예매처 등 지오코딩 불가 매장은 `latitude = null`, `longitude = null`로 저장됩니다. 지도 핀에서는 제외하되, 목록·전체 검색·상세 시트에서는 누락 없이 표시(`위치 미확인` 처리)되도록 null 안전하게 다룹니다.
- `StoreSyncManager`는 최초 실행 시 `app/src/main/assets/seed_stores.json`을 로드하고, 원격 `manifest.json` 버전 변경 시 `stores.json.gz`의 SHA-256 검증 및 최대 크기 제한 확인 후 `replaceAllStores`로 원자적 반영합니다. 이 검증 단계를 우회하지 않습니다.

## Kakao Maps SDK v2 및 설정 주입

- `KakaoMapContainer`는 `AndroidView`와 `LifecycleEventObserver`로 `MapView`의 `resume()`/`pause()` 생명주기를 관리합니다. `MapView` 콜백 내부에서는 `rememberUpdatedState`를 사용해 최신 상태를 참조합니다.
- `BuildConfig.KAKAO_NATIVE_APP_KEY`, `BuildConfig.DATA_MANIFEST_URL`은 `app/build.gradle.kts`의 `localPropOrSecretOrEnv()`를 통해서만 주입하며, `DATA_MANIFEST_URL` 미설정 시에도 내장 시드로 안전 동작해야 합니다.

## 테스트 작성 및 실행

- 단위 테스트는 `app/src/test/`에 배치하며 JUnit4, `kotlinx-coroutines-test`, `Turbine`, `OkHttp MockWebServer`를 사용합니다.
- ViewModel·동기화·클러스터링·줌 정책 로직을 수정하면 대응하는 `*Test.kt`를 함께 보강하고 `./gradlew testDebugUnitTest`로 확인합니다.
- Windows 환경에서 기본 `JAVA_HOME`/PATH가 Java 8로 잡혀 Gradle이 실패하거나 멈추는 경우, `JAVA_HOME`을 Android Studio 내장 JBR(`C:\Program Files\Android\Android Studio\jbr`)로 지정하고 `--offline` 옵션으로 `.\gradlew.bat testDebugUnitTest assembleDebug`를 실행합니다. 반복 빌드가 빠르도록 `--no-daemon`은 생략합니다.
