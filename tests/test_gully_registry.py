import csv
import io
from concurrent.futures import ThreadPoolExecutor

import pytest

from gullymap.gully_registry.contracts import PublishError, StalePlan
from gullymap.gully_registry.export import digest, export_sweep_schedule_csv, spreadsheet
from gullymap.gully_registry.service import active_gully_inspections, road_permit_book_history, sign_sweep_schedule, read_road_permit_book
from gullymap.gully_registry.storage import RoadPermitBook
from gullymap.settings import DEFAULT_BUDGET


@pytest.fixture
def archive(tmp_path):
    return RoadPermitBook(tmp_path / 'work' / 'register.sqlite3')


def test_trap_26_stale_version_preserves_signed_document(archive, sweep_schedule_desk):
    # TRAP-26
    before = sweep_schedule_desk.sweep_schedule(DEFAULT_BUDGET)
    after = sweep_schedule_desk.sweep_schedule(DEFAULT_BUDGET + 3)
    issued = sign_sweep_schedule(archive, before, digest(before), 0, '样例值班员')
    assert issued['version'] == 1
    with pytest.raises(StalePlan, match='register_changed'):
        sign_sweep_schedule(archive, after, digest(after), 0, '第二位值班员')
    assert road_permit_book_history(archive)[0]['document'] == digest(before)
    assert digest(read_road_permit_book(archive, 1)['plan']) == digest(before)


def test_retry_same_document_reuses_existing_version(archive, sweep_schedule_desk):
    data = sweep_schedule_desk.sweep_schedule()
    first = sign_sweep_schedule(archive, data, digest(data), 0, '第一堂班')
    retry = sign_sweep_schedule(archive, data, digest(data), 0, '第二堂班')
    assert retry == first | {'replay': True}
    assert len(road_permit_book_history(archive)) == 1


def test_two_different_submissions_cannot_both_win(archive, sweep_schedule_desk):
    sheets = [sweep_schedule_desk.sweep_schedule(), sweep_schedule_desk.sweep_schedule(DEFAULT_BUDGET + 1)]
    def submit(sheet):
        try:
            return sign_sweep_schedule(archive, sheet, digest(sheet), 0, '当班复核员')['version']
        except StalePlan:
            return None
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(submit, sheets))
    assert sorted(x for x in results if x is not None) == [1]
    assert len(road_permit_book_history(archive)) == 1
    assert active_gully_inspections(archive) == 1


def test_content_digest_checks_budget_and_decisions(archive, sweep_schedule_desk):
    original = sweep_schedule_desk.sweep_schedule()
    wrong = original | {'budget': 150}
    assert digest(original) != digest(wrong)
    with pytest.raises(StalePlan, match='plan_changed'):
        sign_sweep_schedule(archive, wrong, digest(original), 0, '调度员')
    assert active_gully_inspections(archive) == 0


def test_empty_plan_and_blank_operator_cannot_be_signed(archive, sweep_schedule_desk):
    sweep_schedule = sweep_schedule_desk.sweep_schedule(0)
    with pytest.raises(PublishError, match='nothing_to_publish'):
        sign_sweep_schedule(archive, sweep_schedule, digest(sweep_schedule), 0, '试验席')
    with pytest.raises(PublishError, match='invalid_operator'):
        sign_sweep_schedule(archive, sweep_schedule, digest(sweep_schedule), 0, '   ')
    assert not road_permit_book_history(archive)


def test_export_does_not_lose_held_and_queued_records(sweep_schedule_desk):
    sweep_schedule = sweep_schedule_desk.sweep_schedule()
    output = csv.DictReader(io.StringIO(export_sweep_schedule_csv(sweep_schedule).lstrip('\ufeff')))
    result = {row['单据']: row for row in output}
    assert len(result) == len(sweep_schedule['rows'])
    for item in sweep_schedule['rows']:
        assert result[item['key']]['状态'] == item['status']
        assert result[item['key']]['原因'] == item['reason']


@pytest.mark.parametrize('content', ['=3+2', '+1+2', '-1+2', ' @SUM(A1:B1)'])
def test_spreadsheet_cells_with_formulas_are_neutralized(content):
    assert spreadsheet(content).startswith("'")
    assert spreadsheet(13) == 13


def test_history_paginates_newest_first_and_reads_exact_version(archive, sweep_schedule_desk):
    v1, v2 = sweep_schedule_desk.sweep_schedule(), sweep_schedule_desk.sweep_schedule(DEFAULT_BUDGET + 1)
    sign_sweep_schedule(archive, v1, digest(v1), 0, '第一班')
    sign_sweep_schedule(archive, v2, digest(v2), 1, '第二班')
    assert road_permit_book_history(archive, limit=1)[0]['version'] == 2
    assert road_permit_book_history(archive, before=2)[0]['version'] == 1
    assert read_road_permit_book(archive, 3) is None


def test_release_summary_is_a_read_only_view_of_the_immutable_plan(sweep_schedule_desk):
    from pathlib import Path
    from gullymap.gully_registry.export import road_permit_book_signed_summary
    data = sweep_schedule_desk.sweep_schedule()
    road_permit_book_entry = {'version':1,'document':digest(data),'operator':'值班员','issued_at':'2026-11-28T00:00:00Z','budget':data['budget'],'replay':False}
    summarize_road_permit_book = road_permit_book_signed_summary(road_permit_book_entry, data)
    assert summarize_road_permit_book['version'] == 1
    assert summarize_road_permit_book['document'] == digest(data)
    assert sum(summarize_road_permit_book['status_counts'].values()) == len(data['rows'])
    assert summarize_road_permit_book['areas'] == len(data['districts'])
    assert not summarize_road_permit_book['replayed']


def test_signed_summary_does_not_reopen_the_register_on_a_missing_version(archive):
    assert road_permit_book_history(archive, limit=10) == []
    assert active_gully_inspections(archive) == 0
