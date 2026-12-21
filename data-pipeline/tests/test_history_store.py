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


def test_history_store_syncs_run_counts_with_changes_and_prunes_failed_runs_and_uses_sort_index(
    tmp_path: Path,
):
    """D-03(요약 카운트↔변경 이력 일치) 및 D-04(중복 인덱스 제거·정렬 인덱스 사용·fail_run 정리) 검증."""
    import sqlite3

    db_path = tmp_path / "history" / "edumap_history.db"

    # 정상 초기화 후 레거시 중복 인덱스(idx_stores_master_status)를 수동 생성 -> 재초기화 시 자동 DROP 검증
    store = HistoryStore(db_path, max_history_runs=3, max_failure_runs=2)
    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute("CREATE INDEX idx_stores_master_status ON stores_master(status)")
        conn.commit()
    finally:
        conn.close()

    # 재초기화 시 중복 인덱스가 자동 제거되어야 함
    store = HistoryStore(db_path, max_history_runs=3, max_failure_runs=2)
    conn = sqlite3.connect(str(db_path))
    try:
        indexes = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='index' AND tbl_name='stores_master'"
            ).fetchall()
        }
        assert "idx_stores_master_status" not in indexes
        assert "idx_stores_master_list_order" in indexes

        # list_stores 기본 정렬 쿼리가 TEMP B-TREE 없이 idx_stores_master_list_order 인덱스를 사용하는지 확인
        plan_rows = conn.execute(
            """
            EXPLAIN QUERY PLAN
            SELECT *
              FROM stores_master
             ORDER BY
                status ASC,
                COALESCE(deleted_at, last_updated_at, first_seen_at) DESC,
                sigungu ASC,
                name ASC
             LIMIT 50 OFFSET 0
            """
        ).fetchall()
        plan_text = " ".join(str(r[-1]) for r in plan_rows)
        assert "idx_stores_master_list_order" in plan_text
        assert "TEMP B-TREE" not in plan_text
    finally:
        conn.close()

    # D-03: 번들 diff(added_count=1)와 DB 마스터(비어있어 실제 2건 신규)가 불일치해도 sync_runs 카운트가 sync_run_changes와 일치
    t0 = datetime(2026, 12, 1, 9, 0, 0, tzinfo=KST)
    s1 = _store("s1", "여수서점1")
    s2 = _store("s2", "여수서점2")
    rid = store.start_run(mode="full", trigger_source="scheduler", started_at=t0)
    store.complete_run(
        rid,
        changed=True,
        version="v1",
        total_count=2,
        added_count=1,  # 번들 기준 1건이었지만 DB 마스터에는 2건 모두 신규인 상황
        updated_count=0,
        removed_count=0,
        geocoded_count=2,
        ungeocoded_count=0,
        elapsed_seconds=1.0,
        geocode_stats=GeocodeStats(total=2, cache_hits=2, api_calls=0, succeeded=2, failed=0),
        merged_stores=[s1, s2],
        added_ids={"s2"},
        updated_ids=set(),
        removed_stores=[],
        finished_at=t0 + timedelta(seconds=1),
    )
    changes = store.list_run_changes(rid)
    assert changes is not None
    assert changes["changeCounts"] == {"added": 2, "updated": 0, "removed": 0}
    assert changes["run"]["addedCount"] == 2
    assert changes["run"]["updatedCount"] == 0
    assert changes["run"]["removedCount"] == 0

    # D-04: fail_run 연속 누적 시에도 max_history_runs=3 보존 정책이 적용되어야 함
    for i in range(4):
        frid = store.start_run(mode="full", trigger_source="scheduler", started_at=t0 + timedelta(hours=i + 1))
        store.fail_run(
            frid,
            error_type="JgeFetchError",
            error_message=f"장애-{i}",
            elapsed_seconds=0.5,
            finished_at=t0 + timedelta(hours=i + 1, seconds=1),
        )
    assert store.list_runs()["total"] == 3


def test_d01_selective_upsert_and_failure_dedup_and_d02_meta_update_and_deleted_status(
    tmp_path: Path,
):
    """D-01(변경분 선별 업서트·no_change 실패 중복 INSERT 방지) 및
    D-02(no_change 실패 메타 갱신·삭제 매장 online_url 상태 보존) 검증."""
    import sqlite3
    from pipeline.geocoder import FAIL_REASON_TRANSIENT_ERROR

    db_path = tmp_path / "history" / "edumap_history.db"
    store = HistoryStore(db_path, max_history_runs=10, max_failure_runs=3)
    t0 = datetime(2026, 12, 1, 9, 0, 0, tzinfo=KST)

    s_ok = _store("s_ok", "여수정상서점")
    s_online = _store("s_online", "온라인티켓", sigungu="전남 외", address="https://ticket.example.com", lat=None, lng=None)
    s_flaky = _store("s_flaky", "일시오류매장", sigungu="목포시", address="전남광주통합특별시 목포시 없는길 1", lat=None, lng=None)

    fail_online = GeocodeFailureRecord("s_online", 2, "전남 외", "온라인티켓", "EDUCATION", s_online.address, FAIL_REASON_ONLINE_URL, "온라인 URL")
    fail_flaky_transient = GeocodeFailureRecord("s_flaky", 3, "목포시", "일시오류매장", "EDUCATION", s_flaky.address, FAIL_REASON_TRANSIENT_ERROR, "HTTP 503")
    fail_flaky_no_result = GeocodeFailureRecord("s_flaky", 3, "목포시", "일시오류매장", "EDUCATION", s_flaky.address, FAIL_REASON_NO_RESULT, "검색 결과 없음")

    # 1. 최초 수집: s_ok(geocoded), s_online(online_url), s_flaky(transient_error)
    r1 = store.start_run(mode="initial", trigger_source="scheduler", started_at=t0)
    store.complete_run(
        r1,
        changed=True,
        version="v1",
        total_count=3,
        added_count=3,
        updated_count=0,
        removed_count=0,
        geocoded_count=1,
        ungeocoded_count=2,
        elapsed_seconds=1.0,
        geocode_stats=GeocodeStats(
            total=3,
            cache_hits=0,
            api_calls=2,
            succeeded=1,
            failed=2,
            failures=(fail_online, fail_flaky_transient),
            store_results={
                "s_ok": GeocodeResult(34.7604, 127.6622, stage="stage1_official"),
                "s_online": GeocodeResult(None, None, stage="online_url", fail_reason_code=FAIL_REASON_ONLINE_URL, fail_reason_detail="온라인 URL"),
                "s_flaky": GeocodeResult(None, None, stage="transient_error", fail_reason_code=FAIL_REASON_TRANSIENT_ERROR, fail_reason_detail="HTTP 503"),
            },
        ),
        merged_stores=[s_ok, s_online, s_flaky],
        added_ids={"s_ok", "s_online", "s_flaky"},
        updated_ids=set(),
        removed_stores=[],
        finished_at=t0 + timedelta(seconds=1),
    )

    # 2. D-01: 완전 무변동(no_change) + 실패 집합 100% 동일 -> geocode_failures 중복 INSERT 0건(참조 재사용)
    r2 = store.start_run(mode="full", trigger_source="scheduler", started_at=t0 + timedelta(days=7))
    store.complete_run(
        r2,
        changed=False,
        version="v1",
        total_count=3,
        added_count=0,
        updated_count=0,
        removed_count=0,
        geocoded_count=1,
        ungeocoded_count=2,
        elapsed_seconds=1.0,
        geocode_stats=GeocodeStats(
            total=3,
            cache_hits=2,
            api_calls=1,
            succeeded=1,
            failed=2,
            failures=(fail_online, fail_flaky_transient),
            store_results={
                "s_ok": GeocodeResult(34.7604, 127.6622, stage="stage1_official"),
                "s_online": GeocodeResult(None, None, stage="online_url", fail_reason_code=FAIL_REASON_ONLINE_URL, fail_reason_detail="온라인 URL"),
                "s_flaky": GeocodeResult(None, None, stage="transient_error", fail_reason_code=FAIL_REASON_TRANSIENT_ERROR, fail_reason_detail="HTTP 503"),
            },
        ),
        merged_stores=[s_ok, s_online, s_flaky],
        added_ids=set(),
        updated_ids=set(),
        removed_stores=[],
        finished_at=t0 + timedelta(days=7, seconds=1),
    )

    conn = sqlite3.connect(str(db_path))
    try:
        raw_fail_count = conn.execute("SELECT COUNT(*) FROM geocode_failures").fetchone()[0]
        assert raw_fail_count == 2  # r2가 r1을 참조해 중복 행이 늘어나지 않아야 함
    finally:
        conn.close()

    r2_fails = store.list_geocode_failures(run_id=r2)
    assert r2_fails["total"] == 2
    assert all(item["runId"] == r2 for item in r2_fails["items"])

    # 3. D-02(1): no_change이지만 s_flaky의 실패 사유가 transient_error -> NO_RESULT로 변경되면 마스터 메타가 갱신되어야 함
    r3 = store.start_run(mode="full", trigger_source="scheduler", started_at=t0 + timedelta(days=14))
    store.complete_run(
        r3,
        changed=False,
        version="v1",
        total_count=3,
        added_count=0,
        updated_count=0,
        removed_count=0,
        geocoded_count=1,
        ungeocoded_count=2,
        elapsed_seconds=1.0,
        geocode_stats=GeocodeStats(
            total=3,
            cache_hits=2,
            api_calls=1,
            succeeded=1,
            failed=2,
            failures=(fail_online, fail_flaky_no_result),
            store_results={
                "s_ok": GeocodeResult(34.7604, 127.6622, stage="stage1_official"),
                "s_online": GeocodeResult(None, None, stage="online_url", fail_reason_code=FAIL_REASON_ONLINE_URL, fail_reason_detail="온라인 URL"),
                "s_flaky": GeocodeResult(None, None, stage="failed", fail_reason_code=FAIL_REASON_NO_RESULT, fail_reason_detail="검색 결과 없음"),
            },
        ),
        merged_stores=[s_ok, s_online, s_flaky],
        added_ids=set(),
        updated_ids=set(),
        removed_stores=[],
        finished_at=t0 + timedelta(days=14, seconds=1),
    )
    flaky_detail = store.get_store_detail("s_flaky")
    assert flaky_detail is not None
    assert flaky_detail["store"]["geocodeStatus"] == "failed"
    assert flaky_detail["store"]["geocodeFailReasonCode"] == FAIL_REASON_NO_RESULT

    # 4. D-02(2) & D-01: s_online 삭제 시 sync_run_changes.geocodeStatus가 'online_url'로 보존되고 미변경 s_ok의 last_seen_run_id가 갱신됨
    r4 = store.start_run(mode="full", trigger_source="scheduler", started_at=t0 + timedelta(days=21))
    store.complete_run(
        r4,
        changed=True,
        version="v2",
        total_count=2,
        added_count=0,
        updated_count=0,
        removed_count=1,
        geocoded_count=1,
        ungeocoded_count=1,
        elapsed_seconds=1.0,
        geocode_stats=GeocodeStats(
            total=2,
            cache_hits=2,
            api_calls=0,
            succeeded=1,
            failed=1,
            failures=(fail_flaky_no_result,),
            store_results={
                "s_ok": GeocodeResult(34.7604, 127.6622, stage="stage1_official"),
                "s_flaky": GeocodeResult(None, None, stage="failed", fail_reason_code=FAIL_REASON_NO_RESULT, fail_reason_detail="검색 결과 없음"),
            },
        ),
        merged_stores=[s_ok, s_flaky],
        added_ids=set(),
        updated_ids=set(),
        removed_stores=[s_online],
        finished_at=t0 + timedelta(days=21, seconds=1),
    )
    r4_changes = store.list_run_changes(r4, change_type="removed")
    assert r4_changes is not None
    assert len(r4_changes["items"]) == 1
    assert r4_changes["items"][0]["storeId"] == "s_online"
    assert r4_changes["items"][0]["geocodeStatus"] == "online_url"
    ok_detail = store.get_store_detail("s_ok")
    assert ok_detail is not None
    assert ok_detail["store"]["lastSeenRunId"] == r4
    assert ok_detail["store"]["lastUpdatedAt"] is None


def test_c1_c2_b2_no_full_table_update_and_preserve_reused_meta_and_drop_dead_indexes(tmp_path: Path):
    """C-1(no_change 시 stores_master 전건 UPDATE 제거 + 조회 시 최신 완료 회차 매핑),
    C-2(미사용 인덱스 제거), B-2(reused 시 기존 geocode_stage/matched_query 보존) 검증."""
    import sqlite3

    db_path = tmp_path / "history" / "edumap_history.db"
    store = HistoryStore(db_path)

    # C-2: 레거시 미사용 인덱스를 생성해두고 재초기화 시 자동 DROP 검증
    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute("CREATE INDEX idx_stores_master_name ON stores_master(name)")
        conn.execute("CREATE INDEX idx_sync_runs_started ON sync_runs(started_at DESC, id DESC)")
        conn.commit()
    finally:
        conn.close()

    store = HistoryStore(db_path)
    conn = sqlite3.connect(str(db_path))
    try:
        all_indexes = {
            row[0]
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type='index'").fetchall()
        }
        assert "idx_stores_master_name" not in all_indexes
        assert "idx_sync_runs_started" not in all_indexes
    finally:
        conn.close()

    t1 = datetime(2026, 12, 1, 9, 0, 0, tzinfo=KST)
    t2 = t1 + timedelta(days=7)
    s1 = _store("s1", "여수서점")

    r1 = store.start_run(mode="initial", trigger_source="scheduler", started_at=t1)
    store.complete_run(
        r1,
        changed=True,
        version="v1",
        total_count=1,
        added_count=1,
        updated_count=0,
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
            store_results={
                "s1": GeocodeResult(34.7604, 127.6622, matched_query="여수시 중앙로 1", stage="stage1_official"),
            },
        ),
        merged_stores=[s1],
        added_ids={"s1"},
        updated_ids=set(),
        removed_stores=[],
        finished_at=t1 + timedelta(seconds=1),
    )

    # r2: no_change + 캐시 초기화로 stage='reused', matched_query=None 전달
    r2 = store.start_run(mode="full", trigger_source="scheduler", started_at=t2)
    store.complete_run(
        r2,
        changed=False,
        version="v1",
        total_count=1,
        added_count=0,
        updated_count=0,
        removed_count=0,
        geocoded_count=1,
        ungeocoded_count=0,
        elapsed_seconds=0.5,
        geocode_stats=GeocodeStats(
            total=1,
            cache_hits=1,
            api_calls=0,
            succeeded=1,
            failed=0,
            store_results={
                "s1": GeocodeResult(34.7604, 127.6622, matched_query=None, stage="reused"),
            },
        ),
        merged_stores=[s1],
        added_ids=set(),
        updated_ids=set(),
        removed_stores=[],
        finished_at=t2 + timedelta(seconds=1),
    )

    # C-1: 물리 테이블의 s1 행은 불필요하게 UPDATE되지 않아 last_seen_run_id가 r1 그대로 유지
    conn = sqlite3.connect(str(db_path))
    try:
        raw_row = conn.execute(
            "SELECT last_seen_run_id, geocode_stage, geocode_matched_query FROM stores_master WHERE id = 's1'"
        ).fetchone()
        assert raw_row == (r1, "stage1_official", "여수시 중앙로 1")
    finally:
        conn.close()

    # 그러나 조회 API(get_store_detail, list_stores)는 최신 완료 회차 r2로 동적 매핑 + B-2 메타 보존
    detail = store.get_store_detail("s1")
    assert detail is not None
    assert detail["store"]["lastSeenRunId"] == r2
    assert detail["store"]["geocodeStage"] == "stage1_official"
    assert detail["store"]["geocodeMatchedQuery"] == "여수시 중앙로 1"
    listed = store.list_stores()
    assert listed["items"][0]["lastSeenRunId"] == r2

    # 완료 회차 필터링(completed_only=True) 검증
    rf = store.start_run(mode="full", trigger_source="scheduler", started_at=t2 + timedelta(hours=1))
    store.fail_run(rf, error_type="JgeFetchError", error_message="err", elapsed_seconds=0.1)
    assert store.list_runs(completed_only=False)["total"] == 3
    completed = store.list_runs(completed_only=True)
    assert completed["total"] == 2
    assert all(item["status"] in ("success", "no_change") for item in completed["items"])


def test_history_store_failure_ref_transfer_direction_and_bundle_loss_no_dup_added(tmp_path: Path):
    """소유권 이전 시 최선 생존 회차(id ASC) 인계 및 번들 유실 재수집 시 기존 active 중복 added 방지 검증."""
    import sqlite3

    db_path = tmp_path / "history" / "ref_transfer.db"
    store = HistoryStore(db_path, max_history_runs=3, max_failure_runs=3)
    t0 = datetime(2026, 12, 1, 9, 0, 0, tzinfo=KST)
    s_fail = _store("s_fail", "미확인서점", address="전남광주통합특별시 여수시 없는길 1", lat=None, lng=None)
    fail_rec = GeocodeFailureRecord(
        store_id="s_fail",
        source_seq_no=1,
        sigungu="여수시",
        name="미확인서점",
        category="EDUCATION",
        address=s_fail.address,
        reason_code=FAIL_REASON_NO_RESULT,
        reason_detail="결과 없음",
        attempted_queries=("stage1_official:여수시 없는길 1",),
    )
    geo = GeocodeStats(
        total=1,
        cache_hits=0,
        api_calls=1,
        succeeded=0,
        failed=1,
        failures=(fail_rec,),
        store_results={
            "s_fail": GeocodeResult(None, None, stage="failed", fail_reason_code=FAIL_REASON_NO_RESULT, fail_reason_detail="결과 없음")
        },
    )

    # r1(원본 실패 보유), r2/r3(no_change -> r1 참조), r4(no_change -> r1 삭제되며 r2로 소유권 이전)
    r1 = store.start_run(mode="initial", started_at=t0)
    store.complete_run(
        r1, changed=True, version="v1", total_count=1, added_count=1, updated_count=0, removed_count=0,
        geocoded_count=0, ungeocoded_count=1, elapsed_seconds=1.0, geocode_stats=geo,
        merged_stores=[s_fail], added_ids={"s_fail"}, updated_ids=set(), removed_stores=[],
        finished_at=t0 + timedelta(seconds=1),
    )
    run_ids = [r1]
    for i in range(1, 4):
        rid = store.start_run(mode="full", started_at=t0 + timedelta(days=i))
        store.complete_run(
            rid, changed=False, version="v1", total_count=1, added_count=0, updated_count=0, removed_count=0,
            geocoded_count=0, ungeocoded_count=1, elapsed_seconds=0.5, geocode_stats=geo,
            merged_stores=[s_fail], added_ids=set(), updated_ids=set(), removed_stores=[],
            finished_at=t0 + timedelta(days=i, seconds=1),
        )
        run_ids.append(rid)

    r2, r3, r4 = run_ids[1], run_ids[2], run_ids[3]
    conn = sqlite3.connect(str(db_path))
    try:
        rows = dict(conn.execute("SELECT id, failure_ref_run_id FROM sync_runs").fetchall())
        # 가장 오래된 생존 회차 r2가 소유자(NULL)가 되고, r3/r4는 과거 회차 r2를 참조(미래 역전 없음)
        assert rows[r2] is None
        assert rows[r3] == r2
        assert rows[r4] == r2
    finally:
        conn.close()

    # 번들 유실로 is_initial 재수집이 일어나 added_ids에 기존 active 매장이 모두 넘어와도 중복 added를 기록하지 않음
    r5 = store.start_run(mode="initial", started_at=t0 + timedelta(days=5))
    store.complete_run(
        r5, changed=True, version="v2", total_count=1, added_count=1, updated_count=0, removed_count=0,
        geocoded_count=0, ungeocoded_count=1, elapsed_seconds=1.0, geocode_stats=geo,
        merged_stores=[s_fail], added_ids={"s_fail"}, updated_ids=set(), removed_stores=[],
        finished_at=t0 + timedelta(days=5, seconds=1),
    )
    r5_changes = store.list_run_changes(r5)
    assert r5_changes is not None
    assert r5_changes["changeCounts"] == {"added": 0, "updated": 0, "removed": 0}
    assert r5_changes["run"]["addedCount"] == 0


def test_d1_d2_h1_journal_limit_content_change_and_stale_running_reclaim(tmp_path: Path):
    """D-1(커넥션별 journal_size_limit 적용), D-2(is_content_changed 단독 갱신),
    H-1(min_age_seconds 기반 고아 running 회차 선별 정리) 검증."""
    db_path = tmp_path / "history" / "d1_d2_h1.db"
    store = HistoryStore(db_path)

    # D-1: _connect() 반환 커넥션에 journal_size_limit=67108864 가 적용되어야 함
    conn = store._connect()
    try:
        limit_val = conn.execute("PRAGMA journal_size_limit").fetchone()[0]
        assert limit_val == 67108864
    finally:
        conn.close()

    # D-2: updated_ids/added_ids에 포함되지 않아도 마스터와 내용이 다르면 자동 updated 반영
    t0 = datetime(2026, 12, 1, 9, 0, 0, tzinfo=KST)
    s1 = _store("s1", "여수서점", category="EDUCATION")
    r1 = store.start_run(mode="initial", started_at=t0)
    store.complete_run(
        r1,
        changed=True,
        version="v1",
        total_count=1,
        added_count=1,
        updated_count=0,
        removed_count=0,
        geocoded_count=1,
        ungeocoded_count=0,
        elapsed_seconds=1.0,
        geocode_stats=GeocodeStats(total=1, cache_hits=0, api_calls=1, succeeded=1, failed=0),
        merged_stores=[s1],
        added_ids={"s1"},
        updated_ids=set(),
        removed_stores=[],
        finished_at=t0 + timedelta(seconds=1),
    )
    s1_changed = _store("s1", "여수서점", category="ARTS_EXPERIENCE")
    r2 = store.start_run(mode="full", started_at=t0 + timedelta(days=1))
    store.complete_run(
        r2,
        changed=True,
        version="v2",
        total_count=1,
        added_count=0,
        updated_count=0,
        removed_count=0,
        geocoded_count=1,
        ungeocoded_count=0,
        elapsed_seconds=1.0,
        geocode_stats=GeocodeStats(total=1, cache_hits=1, api_calls=0, succeeded=1, failed=0),
        merged_stores=[s1_changed],
        added_ids=set(),
        updated_ids=set(),  # 의도적으로 비워서 전달해도 DB 내용 변경 감지
        removed_stores=[],
        finished_at=t0 + timedelta(days=1, seconds=1),
    )
    detail = store.get_store_detail("s1")
    assert detail is not None
    assert detail["store"]["category"] == "ARTS_EXPERIENCE"
    r2_changes = store.list_run_changes(r2)
    assert r2_changes is not None
    assert r2_changes["changeCounts"]["updated"] == 1

    # H-1: min_age_seconds=10.0 지정 시 30초 전 고아 회차만 정리되고 방금 시작한 회차는 유지
    now = t0 + timedelta(days=2)
    old_run = store.start_run(mode="full", trigger_source="cli", started_at=now - timedelta(seconds=30))
    fresh_run = store.start_run(mode="full", trigger_source="cli", started_at=now - timedelta(seconds=2))
    reclaimed = store.mark_interrupted_runs(now=now, min_age_seconds=10.0)
    assert reclaimed == 1
    assert store.get_run(old_run)["status"] == "failed"  # type: ignore[index]
    assert store.get_run(fresh_run)["status"] == "running"  # type: ignore[index]


def test_no_change_backfill_status_consistency_index_and_streaming_csv(tmp_path: Path):
    """history.db 단독 초기화 후 changed=False 수집 시 status='success' 정합성,
    idx_sync_runs_failure_ref 부분 인덱스 및 청크 CSV 스트리밍을 검증한다."""
    import sqlite3

    db_path = tmp_path / "history" / "audit_history.db"
    store = HistoryStore(db_path)

    # 1. 부분 인덱스 idx_sync_runs_failure_ref 존재 확인
    conn = sqlite3.connect(str(db_path))
    try:
        idx_names = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='index'"
            ).fetchall()
        }
        assert "idx_sync_runs_failure_ref" in idx_names
    finally:
        conn.close()

    # 2. history.db가 빈 상태에서 changed=False로 complete_run 호출 시
    #    stores_master 백필(added_count=1)과 일치하도록 status='success'로 보정되어야 함
    t0 = datetime(2026, 12, 7, 10, 0, 0, tzinfo=KST)
    s_fail = _store("sf1", "실패서점", lat=None, lng=None)
    geo_stats = GeocodeStats(
        total=1,
        cache_hits=1,
        api_calls=0,
        succeeded=0,
        failed=1,
        failures=(
            GeocodeFailureRecord(
                store_id="sf1",
                source_seq_no=1,
                sigungu="여수시",
                name="실패서점",
                category="EDUCATION",
                address=s_fail.address,
                reason_code=FAIL_REASON_NO_RESULT,
                reason_detail="결과 없음",
                attempted_queries=("stage1_official:여수시",),
            ),
        ),
        store_results={
            "sf1": GeocodeResult(
                None,
                None,
                stage="failed",
                fail_reason_code=FAIL_REASON_NO_RESULT,
                fail_reason_detail="결과 없음",
                attempted_queries=("stage1_official:여수시",),
            )
        },
    )
    run_id = store.start_run(mode="full", trigger_source="scheduler", started_at=t0)
    store.complete_run(
        run_id,
        changed=False,
        version="v1",
        total_count=1,
        added_count=0,
        updated_count=0,
        removed_count=0,
        geocoded_count=0,
        ungeocoded_count=1,
        elapsed_seconds=0.5,
        geocode_stats=geo_stats,
        merged_stores=[s_fail],
        added_ids=set(),
        updated_ids=set(),
        removed_stores=[],
        finished_at=t0 + timedelta(seconds=1),
    )
    run_info = store.get_run(run_id)
    assert run_info is not None
    assert run_info["addedCount"] == 1
    assert run_info["status"] == "success"

    # 3. 청크 CSV 스트리밍 출력 검증
    target_id, chunks = store.iter_geocode_failures_csv_chunks(run_id=run_id, batch_size=50)
    assert target_id == run_id
    chunk_list = list(chunks)
    assert len(chunk_list) >= 2  # 헤더 청크 + 데이터 청크
    csv_text = b"".join(chunk_list).decode("utf-8-sig")
    assert "실패서점" in csv_text
    assert "NO_RESULT" in csv_text


def test_csv_stream_unstarted_close_snapshot_and_history_dedup_improvements(tmp_path: Path):
    """1-2(미시작 CSV 스트림 커넥션 정리·단일 WAL 스냅샷) 및
    2-4(이미 삭제 매장 중복 기록 방어, changed=True 회차 실패 참조 공유, 상세 드로어 최신 실패 회차 ID 매핑) 검증."""
    import sqlite3

    db_path = tmp_path / "history" / "edumap_history.db"
    store = HistoryStore(db_path)
    t0 = datetime(2026, 12, 1, 9, 0, 0, tzinfo=KST)

    s_ok = _store("s_ok", "여수서점", lat=34.7604, lng=127.6622)
    s_new = _store("s_new", "순천서점", lat=34.9506, lng=127.4872)
    s_del = _store("s_del", "폐업서점", lat=34.8000, lng=126.4000)
    s_fail = _store("s_fail", "실패서점", lat=None, lng=None)
    fail_rec = GeocodeFailureRecord(
        store_id="s_fail",
        source_seq_no=4,
        sigungu="여수시",
        name="실패서점",
        category="EDUCATION",
        address=s_fail.address,
        reason_code=FAIL_REASON_NO_RESULT,
        reason_detail="결과 없음",
        attempted_queries=("stage1_official:여수시",),
    )
    fail_res = GeocodeResult(
        None,
        None,
        stage="failed",
        fail_reason_code=FAIL_REASON_NO_RESULT,
        fail_reason_detail="결과 없음",
        attempted_queries=("stage1_official:여수시",),
    )

    # r1: 초기 수집 (s_ok, s_del, s_fail)
    r1 = store.start_run(mode="initial", trigger_source="scheduler", started_at=t0)
    store.complete_run(
        r1,
        changed=True,
        version="v1",
        total_count=3,
        added_count=3,
        updated_count=0,
        removed_count=0,
        geocoded_count=2,
        ungeocoded_count=1,
        elapsed_seconds=1.0,
        geocode_stats=GeocodeStats(
            total=3,
            cache_hits=0,
            api_calls=3,
            succeeded=2,
            failed=1,
            failures=(fail_rec,),
            store_results={
                "s_ok": GeocodeResult(34.7604, 127.6622, stage="stage1_official"),
                "s_del": GeocodeResult(34.8000, 126.4000, stage="stage1_official"),
                "s_fail": fail_res,
            },
        ),
        merged_stores=[s_ok, s_del, s_fail],
        added_ids={"s_ok", "s_del", "s_fail"},
        updated_ids=set(),
        removed_stores=[],
        finished_at=t0 + timedelta(seconds=1),
    )

    # r2: changed=True (s_new 추가 + s_del 삭제), 하지만 실패 목록은 r1과 100% 동일
    r2 = store.start_run(mode="full", trigger_source="scheduler", started_at=t0 + timedelta(days=7))
    store.complete_run(
        r2,
        changed=True,
        version="v2",
        total_count=3,
        added_count=1,
        updated_count=0,
        removed_count=1,
        geocoded_count=2,
        ungeocoded_count=1,
        elapsed_seconds=1.0,
        geocode_stats=GeocodeStats(
            total=3,
            cache_hits=2,
            api_calls=1,
            succeeded=2,
            failed=1,
            failures=(fail_rec,),
            store_results={
                "s_ok": GeocodeResult(34.7604, 127.6622, stage="stage1_official"),
                "s_new": GeocodeResult(34.9506, 127.4872, stage="stage1_official"),
                "s_fail": fail_res,
            },
        ),
        merged_stores=[s_ok, s_new, s_fail],
        added_ids={"s_new"},
        updated_ids=set(),
        removed_stores=[s_del],
        finished_at=t0 + timedelta(days=7, seconds=1),
    )

    # 2-4(b): changed=True 회차에서도 실패 집합이 동일하면 geocode_failures 중복 INSERT 없이 참조 포인터 공유
    conn = sqlite3.connect(str(db_path))
    try:
        assert conn.execute("SELECT COUNT(*) FROM geocode_failures").fetchone()[0] == 1
        ref_id = conn.execute("SELECT failure_ref_run_id FROM sync_runs WHERE id = ?", (r2,)).fetchone()[0]
        assert ref_id == r1
    finally:
        conn.close()

    # 2-4(c): 상세 드로어(get_store_detail)는 참조 원본(r1)이 아닌 최신 완료 회차(r2)를 runId로 반환
    detail_fail = store.get_store_detail("s_fail")
    assert detail_fail is not None
    assert detail_fail["latestGeocodeFailure"] is not None
    assert detail_fail["latestGeocodeFailure"]["runId"] == r2

    # 2-4(a): 이미 status='deleted'인 s_del이 removed_stores로 다시 넘어와도 deleted_at 덮어쓰기·중복 removed 기록 차단
    del_before = store.get_store_detail("s_del")
    assert del_before is not None
    orig_deleted_at = del_before["store"]["deletedAt"]

    r3 = store.start_run(mode="full", trigger_source="scheduler", started_at=t0 + timedelta(days=14))
    store.complete_run(
        r3,
        changed=True,
        version="v3",
        total_count=3,
        added_count=0,
        updated_count=0,
        removed_count=1,
        geocoded_count=2,
        ungeocoded_count=1,
        elapsed_seconds=1.0,
        geocode_stats=GeocodeStats(
            total=3,
            cache_hits=3,
            api_calls=0,
            succeeded=2,
            failed=1,
            failures=(fail_rec,),
            store_results={
                "s_ok": GeocodeResult(34.7604, 127.6622, stage="stage1_official"),
                "s_new": GeocodeResult(34.9506, 127.4872, stage="stage1_official"),
                "s_fail": fail_res,
            },
        ),
        merged_stores=[s_ok, s_new, s_fail],
        added_ids=set(),
        updated_ids=set(),
        removed_stores=[s_del],
        finished_at=t0 + timedelta(days=14, seconds=1),
    )
    del_after = store.get_store_detail("s_del")
    assert del_after is not None
    assert del_after["store"]["deletedAt"] == orig_deleted_at
    r3_changes = store.list_run_changes(r3, change_type="removed")
    assert r3_changes is not None
    assert r3_changes["total"] == 0

    # 1-2: 미시작 CSV 스트림을 컨텍스트 종료/close()해도 내부 DB 커넥션이 즉시 안전 종료됨
    with store.open_geocode_failures_csv_stream(run_id=r2) as (tid, stream):
        assert tid == r2
        assert stream._conn is not None
    assert stream._conn is None
    assert stream._closed is True

    # 1-2: 스트림을 열어둔 상태에서 다른 연결이 DB를 수정해도 기존 WAL 스냅샷으로 일관된 CSV 반환
    with store.open_geocode_failures_csv_stream(run_id=r2) as (tid, stream):
        assert tid == r2
        first_chunk = next(stream)
        assert first_chunk.startswith(b"\xef\xbb\xbf")
        # 스트림 중간에 새 완료 회차 기록
        r4 = store.start_run(mode="full", trigger_source="scheduler", started_at=t0 + timedelta(days=21))
        store.complete_run(
            r4,
            changed=False,
            version="v3",
            total_count=3,
            added_count=0,
            updated_count=0,
            removed_count=0,
            geocoded_count=2,
            ungeocoded_count=1,
            elapsed_seconds=0.5,
            geocode_stats=GeocodeStats(
                total=3,
                cache_hits=3,
                api_calls=0,
                succeeded=2,
                failed=1,
                failures=(fail_rec,),
                store_results={
                    "s_ok": GeocodeResult(34.7604, 127.6622, stage="stage1_official"),
                    "s_new": GeocodeResult(34.9506, 127.4872, stage="stage1_official"),
                    "s_fail": fail_res,
                },
            ),
            merged_stores=[s_ok, s_new, s_fail],
            added_ids=set(),
            updated_ids=set(),
            removed_stores=[],
            finished_at=t0 + timedelta(days=21, seconds=1),
        )
        rest_chunks = list(stream)
        full_csv = (first_chunk + b"".join(rest_chunks)).decode("utf-8-sig")
        assert "실패서점" in full_csv
    assert stream._conn is None


def test_no_change_drift_recovers_coordinates_and_failures_pruned_flag_exposed(tmp_path: Path):
    """P0 #3(no_change 빠른 경로의 좌표/내용 드리프트 자동 복구) 및 P1 #12(failuresPruned 플래그 노출) 검증."""
    db_path = tmp_path / "history" / "drift_pruned.db"
    store = HistoryStore(db_path, max_history_runs=200, max_failure_runs=1)
    t0 = datetime(2026, 12, 1, 9, 0, 0, tzinfo=KST)

    # 1. r1: 좌표 미확인 상태로 초기 저장
    s_null = _store("d1", "드리프트서점", lat=None, lng=None)
    fail_rec = GeocodeFailureRecord(
        store_id="d1",
        source_seq_no=1,
        sigungu="여수시",
        name="드리프트서점",
        category="EDUCATION",
        address=s_null.address,
        reason_code=FAIL_REASON_NO_RESULT,
        reason_detail="결과 없음",
        attempted_queries=("stage1_official:여수시",),
    )
    r1 = store.start_run(mode="initial", trigger_source="scheduler", started_at=t0)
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
            api_calls=1,
            succeeded=0,
            failed=1,
            failures=(fail_rec,),
            store_results={"d1": GeocodeResult(None, None, stage="failed", fail_reason_code=FAIL_REASON_NO_RESULT)},
        ),
        merged_stores=[s_null],
        added_ids={"d1"},
        updated_ids=set(),
        removed_stores=[],
        finished_at=t0 + timedelta(seconds=1),
    )

    # 2. r2: 번들에는 좌표가 이미 반영되어 changed=False(no_change)로 들어왔지만 DB에는 lat/lng=NULL인 드리프트 상태
    s_fixed = _store("d1", "드리프트서점", lat=34.7604, lng=127.6622)
    r2 = store.start_run(mode="full", trigger_source="scheduler", started_at=t0 + timedelta(days=7))
    store.complete_run(
        r2,
        changed=False,
        version="v2",
        total_count=1,
        added_count=0,
        updated_count=0,
        removed_count=0,
        geocoded_count=1,
        ungeocoded_count=0,
        elapsed_seconds=0.5,
        geocode_stats=GeocodeStats(
            total=1,
            cache_hits=1,
            api_calls=0,
            succeeded=1,
            failed=0,
            store_results={"d1": GeocodeResult(34.7604, 127.6622, stage="stage1_official")},
        ),
        merged_stores=[s_fixed],
        added_ids=set(),
        updated_ids=set(),
        removed_stores=[],
        finished_at=t0 + timedelta(days=7, seconds=1),
    )

    # geocode_status='geocoded'와 함께 실제 latitude/longitude가 NULL 없이 완전 복구되어야 함
    import pytest

    detail = store.get_store_detail("d1")
    assert detail is not None
    assert detail["store"]["geocodeStatus"] == "geocoded"
    assert detail["store"]["latitude"] == pytest.approx(34.7604)
    assert detail["store"]["longitude"] == pytest.approx(127.6622)

    # 3. max_failure_runs=1 정책으로 r1의 실패 상세가 정리되면 failuresPruned=True를 노출
    r1_info = store.get_run(r1)
    assert r1_info is not None
    assert r1_info["failuresPruned"] is True
    r1_failures = store.list_geocode_failures(run_id=r1)
    assert r1_failures["failuresPruned"] is True
    assert r1_failures["items"] == []

    r2_failures = store.list_geocode_failures(run_id=r2)
    assert r2_failures["failuresPruned"] is False


def test_apply_batch_geocode_results_updates_atomically_and_refreshes_summary(tmp_path: Path):
    """일괄 지오코딩 결과 반영이 단일 트랜잭션으로 마스터·실패 이력·회차 통계를 일괄 갱신하는지 검증한다."""
    import pytest

    db_path = tmp_path / "batch_geo.db"
    store = HistoryStore(db_path)
    t0 = datetime(2026, 12, 10, 9, 0, 0, tzinfo=KST)
    s1 = _store("b1", "실패서점1", address="전남광주통합특별시 여수시 없는길 1", lat=None, lng=None)
    s2 = _store("b2", "실패서점2", address="전남광주통합특별시 여수시 없는길 2", lat=None, lng=None)
    failures = (
        GeocodeFailureRecord("b1", 1, "여수시", "실패서점1", "EDUCATION", s1.address, FAIL_REASON_NO_RESULT, "없음"),
        GeocodeFailureRecord("b2", 2, "여수시", "실패서점2", "EDUCATION", s2.address, FAIL_REASON_NO_RESULT, "없음"),
    )
    geo = GeocodeStats(
        total=2,
        cache_hits=0,
        api_calls=2,
        succeeded=0,
        failed=2,
        failures=failures,
        store_results={
            "b1": GeocodeResult(None, None, stage="failed", fail_reason_code=FAIL_REASON_NO_RESULT),
            "b2": GeocodeResult(None, None, stage="failed", fail_reason_code=FAIL_REASON_NO_RESULT),
        },
    )
    rid = store.start_run(mode="initial", started_at=t0)
    store.complete_run(
        rid,
        changed=True,
        version="v1",
        total_count=2,
        added_count=2,
        updated_count=0,
        removed_count=0,
        geocoded_count=0,
        ungeocoded_count=2,
        elapsed_seconds=1.0,
        geocode_stats=geo,
        merged_stores=[s1, s2],
        added_ids={"b1", "b2"},
        updated_ids=set(),
        removed_stores=[],
        finished_at=t0 + timedelta(seconds=1),
    )

    applied = store.apply_batch_geocode_results(
        [
            ("b1", GeocodeResult(34.7604, 127.6622, matched_query="여수시 1", stage="stage1_official")),
            ("b2", GeocodeResult(34.7610, 127.6630, matched_query="여수시 2", stage="stage1_official")),
            ("missing_id", GeocodeResult(34.76, 127.66, stage="stage1_official")),
        ],
        now=t0 + timedelta(minutes=5),
    )
    assert applied == 2
    run_info = store.get_run(rid)
    assert run_info is not None
    assert run_info["geocodedCount"] == 2
    assert run_info["ungeocodedCount"] == 0
    assert run_info["geocodeFailedCount"] == 0
    assert store.list_geocode_failures(run_id=rid)["total"] == 0
    d1 = store.get_store_detail("b1")
    assert d1 is not None
    assert d1["store"]["latitude"] == pytest.approx(34.7604)
    assert d1["store"]["geocodeStatus"] == "geocoded"
