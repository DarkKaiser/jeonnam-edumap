"""history_store.py 단위 테스트."""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

from pipeline.builder import KST
from pipeline.geocoder import (
    FAIL_REASON_NO_RESULT,
    FAIL_REASON_ONLINE_URL,
    GeocodeFailureRecord,
    GeocodeResult,
    GeocodeStats,
)
from pipeline.history_store import HistoryStore
from pipeline.normalizer import NormalizedStore


def _store(
    sid: str,
    name: str,
    sigungu: str = "여수시",
    category: str = "EDUCATION",
    address: str = "전남광주통합특별시 여수시 중앙로 1",
    lat: float | None = 34.7604,
    lng: float | None = 127.6622,
) -> NormalizedStore:
    return NormalizedStore(
        id=sid,
        source_seq_no=1,
        name=name,
        category=category,
        raw_category="서점",
        sigungu=sigungu,
        address=address,
        latitude=lat,
        longitude=lng,
    )


def test_history_store_full_lifecycle_search_timeline_and_failures(tmp_path: Path):
    db_path = tmp_path / "history" / "edumap_history.db"
    store = HistoryStore(db_path)

    t1 = datetime(2026, 12, 1, 9, 0, 0, tzinfo=KST)
    t2 = t1 + timedelta(days=7)
    t3 = t2 + timedelta(days=7)

    # 1. 최초 수집 (2건: s1 성공, s2 실패)
    s1 = _store("s1", "여수서점")
    s2 = _store("s2", "예스24티켓", sigungu="전남 외", category="ARTS_EXPERIENCE", address="https://ticket.yes24.com", lat=None, lng=None)
    geo1 = GeocodeStats(
        total=2,
        cache_hits=0,
        api_calls=1,
        succeeded=1,
        failed=1,
        failures=(
            GeocodeFailureRecord(
                store_id="s2",
                source_seq_no=2,
                sigungu="전남 외",
                name="예스24티켓",
                category="ARTS_EXPERIENCE",
                address="https://ticket.yes24.com",
                reason_code=FAIL_REASON_ONLINE_URL,
                reason_detail="온라인 URL 주소입니다.",
                attempted_queries=(),
            ),
        ),
        store_results={
            "s1": GeocodeResult(34.7604, 127.6622, matched_query="여수시 중앙로 1", stage="stage1_official"),
            "s2": GeocodeResult(None, None, stage="online_url", fail_reason_code=FAIL_REASON_ONLINE_URL, fail_reason_detail="온라인 URL 주소입니다."),
        },
    )

    run1 = store.start_run(mode="initial", trigger_source="scheduler", started_at=t1)
    store.complete_run(
        run1,
        changed=True,
        version="20261201-090000-2",
        total_count=2,
        added_count=2,
        updated_count=0,
        removed_count=0,
        geocoded_count=1,
        ungeocoded_count=1,
        elapsed_seconds=12.5,
        geocode_stats=geo1,
        merged_stores=[s1, s2],
        added_ids={"s1", "s2"},
        updated_ids=set(),
        removed_stores=[],
        finished_at=t1 + timedelta(seconds=12),
    )

    # 2. 정기 재동기화: s1 정보수정, s2 삭제, s3 신규 추가(지오코딩 실패)
    s1_updated = _store("s1", "여수서점", category="CAREER_APTITUDE")
    s3 = _store("s3", "목포미확인", sigungu="목포시", address="전남광주통합특별시 목포시 알수없는길", lat=None, lng=None)
    geo2 = GeocodeStats(
        total=2,
        cache_hits=1,
        api_calls=3,
        succeeded=1,
        failed=1,
        failures=(
            GeocodeFailureRecord(
                store_id="s3",
                source_seq_no=3,
                sigungu="목포시",
                name="목포미확인",
                category="EDUCATION",
                address=s3.address,
                reason_code=FAIL_REASON_NO_RESULT,
                reason_detail="3단계 폴백 검색 결과 없음",
                attempted_queries=("stage1_official:목포시 알수없는길", "stage3_keyword:목포시 목포미확인"),
            ),
        ),
        store_results={
            "s1": GeocodeResult(34.7604, 127.6622, stage="reused"),
            "s3": GeocodeResult(
                None,
                None,
                stage="failed",
                fail_reason_code=FAIL_REASON_NO_RESULT,
                fail_reason_detail="3단계 폴백 검색 결과 없음",
                attempted_queries=("stage1_official:목포시 알수없는길", "stage3_keyword:목포시 목포미확인"),
            ),
        },
    )

    run2 = store.start_run(mode="full", trigger_source="admin", started_at=t2)
    store.complete_run(
        run2,
        changed=True,
        version="20261208-090000-3",
        total_count=2,
        added_count=1,
        updated_count=1,
        removed_count=1,
        geocoded_count=1,
        ungeocoded_count=1,
        elapsed_seconds=5.2,
        geocode_stats=geo2,
        merged_stores=[s1_updated, s3],
        added_ids={"s3"},
        updated_ids={"s1"},
        removed_stores=[s2],
        finished_at=t2 + timedelta(seconds=5),
    )

    # 3. 삭제됐던 s2 재등장 복원 확인
    run3 = store.start_run(mode="full", trigger_source="cli", started_at=t3)
    store.complete_run(
        run3,
        changed=True,
        version="20261215-090000-4",
        total_count=3,
        added_count=1,
        updated_count=0,
        removed_count=0,
        geocoded_count=1,
        ungeocoded_count=2,
        elapsed_seconds=3.1,
        geocode_stats=GeocodeStats(
            total=3,
            cache_hits=2,
            api_calls=0,
            succeeded=1,
            failed=2,
            failures=(geo1.failures[0], geo2.failures[0]),
            store_results={
                "s1": GeocodeResult(34.7604, 127.6622, stage="reused"),
                "s2": geo1.store_results["s2"],
                "s3": geo2.store_results["s3"],
            },
        ),
        merged_stores=[s1_updated, s2, s3],
        added_ids={"s2"},
        updated_ids=set(),
        removed_stores=[],
        finished_at=t3 + timedelta(seconds=3),
    )

    # 개요 통계 확인
    overview = store.get_overview_stats()
    assert overview["totalMasterCount"] == 3
    assert overview["activeStoreCount"] == 3
    assert overview["deletedStoreCount"] == 0
    assert overview["totalRunCount"] == 3

    # 화면 1: 회차2 변동 목록(추가1, 수정1, 삭제1) 검증
    r2_changes = store.list_run_changes(run2)
    assert r2_changes is not None
    assert r2_changes["changeCounts"] == {"added": 1, "updated": 1, "removed": 1}
    assert len(r2_changes["items"]) == 3

    r2_only_removed = store.list_run_changes(run2, change_type="removed")
    assert r2_only_removed is not None
    assert [i["storeId"] for i in r2_only_removed["items"]] == ["s2"]

    # 화면 2: 누적 전체 사용처 검색 및 필터 (+ LIKE 와일드카드 이스케이프 검증)
    all_stores = store.list_stores(q="목포")
    assert all_stores["total"] == 1
    assert all_stores["items"][0]["id"] == "s3"
    assert all_stores["items"][0]["geocodeFailReasonCode"] == FAIL_REASON_NO_RESULT
    assert store.list_stores(q="%")["total"] == 0
    assert store.list_stores(q="_")["total"] == 0

    # 상세 드로어: 타임라인 및 최근 실패 상세 확인
    s2_detail = store.get_store_detail("s2")
    assert s2_detail is not None
    assert s2_detail["store"]["status"] == "active"
    assert s2_detail["store"]["deletedAt"] is None
    assert [t["changeType"] for t in s2_detail["timeline"]] == ["added", "removed", "added"]

    s3_detail = store.get_store_detail("s3")
    assert s3_detail is not None
    assert s3_detail["latestGeocodeFailure"]["reasonCode"] == FAIL_REASON_NO_RESULT
    assert len(s3_detail["latestGeocodeFailure"]["attemptedQueries"]) == 2

    # 화면 3: 지오코딩 실패 요약 & CSV 내보내기
    failures = store.list_geocode_failures()
    assert failures["runId"] == run3
    assert failures["total"] == 2
    assert {s["reasonCode"]: s["count"] for s in failures["summaryByReason"]} == {
        FAIL_REASON_ONLINE_URL: 1,
        FAIL_REASON_NO_RESULT: 1,
    }

    csv_run_id, csv_text = store.export_geocode_failures_csv(reason_code=FAIL_REASON_NO_RESULT)
    assert csv_run_id == run3
    assert "목포미확인" in csv_text
    assert "예스24티켓" not in csv_text


def test_history_store_fail_run_and_interrupted_recovery(tmp_path: Path):
    store = HistoryStore(tmp_path / "history.db")
    r_interrupted = store.start_run(mode="full", trigger_source="scheduler")
    assert store.mark_interrupted_runs() == 1
    interrupted_row = store.get_run(r_interrupted)
    assert interrupted_row is not None
    assert interrupted_row["status"] == "failed"
    assert interrupted_row["errorType"] == "InterruptedError"

    r_fail = store.start_run(mode="full", trigger_source="admin")
    store.fail_run(
        r_fail,
        error_type="DomStructureError",
        error_message="테이블 구조 변경 감지",
        elapsed_seconds=1.8,
    )
    failed_row = store.get_run(r_fail)
    assert failed_row is not None
    assert failed_row["status"] == "failed"
    assert failed_row["errorMessage"] == "테이블 구조 변경 감지"


def test_store_detail_hides_stale_geocode_failure_after_success(tmp_path: Path):
    """이전 회차에서 지오코딩 실패했던 매장이 이후 회차에서 변환성공하면 latestGeocodeFailure는 None이어야 한다."""
    store = HistoryStore(tmp_path / "history.db")
    t1 = datetime(2026, 12, 1, 9, 0, 0, tzinfo=KST)
    t2 = t1 + timedelta(hours=1)

    # 1회차: 변환 실패
    s_fail = _store("s_recover", "큰별스터디카페", sigungu="목포시", address="전남광주통합특별시 목포시 청호로219번길", lat=None, lng=None)
    r1 = store.start_run(mode="initial", trigger_source="scheduler", started_at=t1)
    store.complete_run(
        r1,
        changed=True,
        version="v1",
        total_count=1,
        added_count=1,
        updated_count=0,
        removed_count=0,
        geocoded_count=0,
        ungeocoded_count=1,
        elapsed_seconds=1.0,
        geocode_stats=GeocodeStats(
            total=1,
            cache_hits=0,
            api_calls=4,
            succeeded=0,
            failed=1,
            failures=(
                GeocodeFailureRecord(
                    store_id="s_recover",
                    source_seq_no=1,
                    sigungu="목포시",
                    name="큰별스터디카페",
                    category="EDUCATION",
                    address=s_fail.address,
                    reason_code=FAIL_REASON_NO_RESULT,
                    reason_detail="주소·키워드 검색 결과 없음",
                    attempted_queries=("stage1_official:목포시 청호로219번길",),
                ),
            ),
            store_results={
                "s_recover": GeocodeResult(
                    None,
                    None,
                    stage="failed",
                    fail_reason_code=FAIL_REASON_NO_RESULT,
                    fail_reason_detail="주소·키워드 검색 결과 없음",
                ),
            },
        ),
        merged_stores=[s_fail],
        added_ids={"s_recover"},
        updated_ids=set(),
        removed_stores=[],
        finished_at=t1 + timedelta(seconds=1),
    )

    detail_failed = store.get_store_detail("s_recover")
    assert detail_failed is not None
    assert detail_failed["store"]["geocodeStatus"] == "failed"
    assert detail_failed["latestGeocodeFailure"] is not None
    assert detail_failed["latestGeocodeFailure"]["reasonCode"] == FAIL_REASON_NO_RESULT

    # 2회차: 폴백 개선으로 변환 성공
    s_ok = _store("s_recover", "큰별스터디카페", sigungu="목포시", address="전남광주통합특별시 목포시 청호로219번길", lat=34.80749, lng=126.367529)
    r2 = store.start_run(mode="full", trigger_source="admin", started_at=t2)
    store.complete_run(
        r2,
        changed=True,
        version="v2",
        total_count=1,
        added_count=0,
        updated_count=1,
        removed_count=0,
        geocoded_count=1,
        ungeocoded_count=0,
        elapsed_seconds=1.0,
        geocode_stats=GeocodeStats(
            total=1,
            cache_hits=0,
            api_calls=1,
            succeeded=1,
            failed=0,
            failures=(),
            store_results={
                "s_recover": GeocodeResult(
                    34.80749,
                    126.367529,
                    matched_query="목포시 노을N플레이스",
                    stage="stage3_building_keyword",
                ),
            },
        ),
        merged_stores=[s_ok],
        added_ids=set(),
        updated_ids={"s_recover"},
        removed_stores=[],
        finished_at=t2 + timedelta(seconds=1),
    )

    detail_ok = store.get_store_detail("s_recover")
    assert detail_ok is not None
    assert detail_ok["store"]["geocodeStatus"] == "geocoded"
    assert detail_ok["latestGeocodeFailure"] is None


def test_history_store_prunes_old_runs_and_sanitizes_csv_formula_injection(tmp_path: Path):
    """보존 정책(max_failure_runs/max_history_runs) 정리 및 CSV 수식 인젝션 방어를 검증한다."""
    store = HistoryStore(
        tmp_path / "history.db",
        max_history_runs=3,
        max_failure_runs=2,
    )
    t0 = datetime(2026, 12, 1, 9, 0, 0, tzinfo=KST)
    formula_store = _store(
        "sf1",
        "=HYPERLINK(\"http://evil\",\"악성상호\")",
        sigungu="목포시",
        address="+CMD|' /C calc'!A0",
        lat=None,
        lng=None,
    )
    for i in range(4):
        rid = store.start_run(mode="full", trigger_source="scheduler", started_at=t0 + timedelta(days=i))
        store.complete_run(
            rid,
            changed=(i == 0),
            version=f"v{i}",
            total_count=1,
            added_count=1 if i == 0 else 0,
            updated_count=0,
            removed_count=0,
            geocoded_count=0,
            ungeocoded_count=1,
            elapsed_seconds=1.0,
            geocode_stats=GeocodeStats(
                total=1,
                cache_hits=0,
                api_calls=1,
                succeeded=0,
                failed=1,
                failures=(
                    GeocodeFailureRecord(
                        store_id="sf1",
                        source_seq_no=1,
                        sigungu="목포시",
                        name=formula_store.name,
                        category="EDUCATION",
                        address=formula_store.address,
                        reason_code=FAIL_REASON_NO_RESULT,
                        reason_detail="-검색 결과 없음",
                        attempted_queries=("@stage1:test",),
                    ),
                ),
                store_results={
                    "sf1": GeocodeResult(None, None, stage="failed", fail_reason_code=FAIL_REASON_NO_RESULT)
                },
            ),
            merged_stores=[formula_store],
            added_ids={"sf1"} if i == 0 else set(),
            updated_ids=set(),
            removed_stores=[],
            finished_at=t0 + timedelta(days=i, seconds=1),
        )

    # 최근 3회차만 유지(max_history_runs=3)
    runs = store.list_runs()["items"]
    assert len(runs) == 3
    kept_run_ids = [r["id"] for r in runs]
    # 실패 상세는 최근 2회차만 유지(max_failure_runs=2)
    assert store.list_geocode_failures(run_id=kept_run_ids[0])["total"] == 1
    assert store.list_geocode_failures(run_id=kept_run_ids[1])["total"] == 1
    assert store.list_geocode_failures(run_id=kept_run_ids[2])["total"] == 0

    # CSV 수식 인젝션 방어(' 접두사 확인)
    _, csv_text = store.export_geocode_failures_csv()
    assert "'=HYPERLINK" in csv_text
    assert "'+CMD" in csv_text
    assert "'-검색 결과 없음" in csv_text
    assert "'@stage1:test" in csv_text
