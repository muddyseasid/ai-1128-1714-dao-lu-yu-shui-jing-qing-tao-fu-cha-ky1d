import os
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field, StrictInt

from .gully_inspections.service import import_gully_inspections
from .gully_registry.contracts import PublishError, StalePlan
from .gully_registry.export import export_sweep_schedule_csv
from .gully_registry.service import compare_road_permit_book_entries, active_gully_inspections, summarize_road_permit_book, road_permit_book_history, sign_sweep_schedule, read_road_permit_book
from .gully_registry.storage import RoadPermitBook
from .settings import DEFAULT_BUDGET, TITLE
from .workflow import SweepScheduleDesk


def _versions(sweep_schedule_desk):
    from .road_cutoffs.vintages import index_gully_inspections
    return [rows for key, rows in sorted(index_gully_inspections(sweep_schedule_desk.gully_inspection_intake.records).items()) if key in sweep_schedule_desk.active_gully_inspections]
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse

class PublishRequest(BaseModel):
    budget: StrictInt = Field(ge=0, le=150)
    expected_version: StrictInt = Field(ge=0)
    document: str = Field(pattern=r'^[0-9a-f]{64}$')
    operator: str = Field(min_length=1, max_length=40)


def create_app(sweep_schedule_desk=None, road_permit_book=None):
    sweep_schedule_desk = sweep_schedule_desk if sweep_schedule_desk is not None else SweepScheduleDesk()
    road_permit_book = road_permit_book if road_permit_book is not None else RoadPermitBook(Path(os.environ.get('APP_STATE', '.state')) / 'registrar.sqlite3')
    app = FastAPI(title=TITLE, version='1.0.0', description='样例训练、业务裁决与签发登记')
    static = Path(__file__).resolve().parents[2] / 'frontend'
    app.mount('/assets', StaticFiles(directory=static), name='assets')

    @app.get('/', include_in_schema=False)
    def index():
        return FileResponse(static / 'index.html')


    @app.get('/healthz')
    def health():
        return {'status': 'ok', 'service': TITLE, 'live': len(sweep_schedule_desk.active_gully_inspections), 'version': active_gully_inspections(road_permit_book)}

    @app.get('/api/plan')
    def sweep_schedule(budget: int = Query(DEFAULT_BUDGET, ge=0, le=150)):
        return {**sweep_schedule_desk.preview_sweep_schedule(budget), 'version': active_gully_inspections(road_permit_book)}

    @app.get('/api/inbox')
    def inbox():
        return sweep_schedule_desk.survey()

    @app.post('/api/inbox/check')
    async def check_csv(request: Request):
        content = bytearray()
        async for chunk in request.stream():
            content.extend(chunk)
            if len(content) > 256 * 1024:
                raise HTTPException(413, '本次校验最多接收 256 KiB 文本')
        try:
            occupancy_review_report = import_gully_inspections(content.decode('utf-8-sig'))
        except (UnicodeDecodeError, ValueError) as exc:
            raise HTTPException(422, str(exc)) from exc
        return {'accepted': len(occupancy_review_report.records), 'rejected': occupancy_review_report.gully_inspection_rejections, 'retries': occupancy_review_report.gully_inspection_retries}

    @app.get('/api/tickets/{key}')
    def detail(key: str):
        item = sweep_schedule_desk.detail(key)
        if item is None:
            raise HTTPException(404, '未找到可见单据')
        return item

    @app.get('/api/tickets/{key}/observations')
    def timestamps(key: str):
        if sweep_schedule_desk.detail(key) is None:
            raise HTTPException(404, '未找到可见单据')
        return {'key': key, 'events': sweep_schedule_desk.stamps(key)}

    @app.get('/api/tickets/{key}/sensitivity')
    def sediment_estimate_sensitivity(key: str):
        item = sweep_schedule_desk.sediment_estimate_stability(key)
        if item is None:
            raise HTTPException(404, '未找到当前单据')
        return item

    @app.get('/api/model/population')
    def population():
        return sweep_schedule_desk.occupancy_review_signal_summary()

    @app.get('/api/plan/compare')
    def budget_replay(before: int = Query(DEFAULT_BUDGET, ge=0, le=150), after: int = Query(0, ge=0, le=150)):
        return sweep_schedule_desk.alternatives(before, after)

    @app.get('/api/release-compare')
    def release_replay(before: int = Query(ge=1), after: int = Query(ge=1)):
        changes = compare_road_permit_book_entries(road_permit_book, before, after)
        if changes is None:
            raise HTTPException(404, '至少一份签发版本不存在')
        return changes

    @app.get('/api/dispatch-history')
    def gully_inspection_dispatch_history(carriageway: str = Query(min_length=1, max_length=32, alias='area')):
        from .road_cutoffs.service import gully_inspection_dispatch_history as history_of_area
        return history_of_area(sweep_schedule_desk.gully_inspection_population, sweep_schedule_desk.gully_inspection_intake.records, carriageway)

    @app.get('/api/model/dispersion')
    def dispersion():
        from .runoff_signals.service import dispersion_report
        return dispersion_report(sweep_schedule_desk.gully_inspection_population)

    @app.get('/api/model/worst-cases')
    def sediment_estimate_residuals(limit: int = Query(6, ge=1, le=20)):
        from .fill_boost.service import worst_cases
        return {'rows': worst_cases(sweep_schedule_desk.sediment_estimate_model, sweep_schedule_desk.gully_inspection_population.occupancy_review_holdout, limit)}

    @app.get('/api/model/release-gate')
    def release_gate_gate():
        from .gully_holdout.service import road_permit_book_eligibility
        return road_permit_book_eligibility(sweep_schedule_desk.occupancy_review_report)

    @app.get('/api/plan/unmet')
    def unmet_review():
        from .sweep_permits.service import sweep_schedule_unmet
        from .sweep_permits.service import prepare_sweep_schedule, propose_sweep_schedule_line
        candidates = [propose_sweep_schedule_line(row, sweep_schedule_desk.forecasts[key], sweep_schedule_desk.permit_revision_window.permit_revision_frozen_at) for key, row in sweep_schedule_desk.active_gully_inspections.items()]
        return {'rows': sweep_schedule_unmet(candidates, prepare_sweep_schedule(candidates, sweep_schedule_desk.sweep_schedule_capacity(DEFAULT_BUDGET)))}

    @app.get('/api/budget-curve')
    def curve(maximum: int = Query(30, ge=5, le=80), step: int = Query(5, ge=1, le=15)):
        from .street_balance.service import sweep_schedule_budget_curve
        return {'rows': sweep_schedule_budget_curve(sweep_schedule_desk.sediment_estimate_model, sweep_schedule_desk.occupancy_review_report, sweep_schedule_desk.gully_inspection_population.occupancy_review_holdout, maximum, step)}

    @app.get('/api/releases/{version}/summary')
    def release_summary(version: int):
        result = summarize_road_permit_book(road_permit_book, version)
        if result is None:
            raise HTTPException(404, '未找到签发版本')
        return result

    @app.get('/api/vintages')
    def vintage_overview():
        from .road_cutoffs.service import compare_permit_revisions
        found = next((rows for rows in _versions(sweep_schedule_desk) if len(rows) > 1), None)
        if not found:
            raise HTTPException(404, '没有可供比较的修订')
        return compare_permit_revisions(*sorted(found, key=lambda row: row.inspection_revision))

    @app.get('/api/plan/channels')
    def sweep_schedule_channels():
        return sweep_schedule_desk.sweep_schedule_channel_audit()

    @app.get('/api/ledger/rule')
    def ledger_rule():
        from .gully_registry.tax_rule import market_share
        candidates = tuple(sweep_schedule_desk.active_gully_inspections.values())
        scheduled = {item['key'] for item in sweep_schedule_desk.sweep_schedule()['rows'] if item['status'] == 'scheduled'}
        return {'rule': '市场占比',
                'rows': [{'key': row.key, 'share': market_share(row, row.key in scheduled)} for row in candidates]}

    @app.get('/api/model/reference')
    def gully_inspection_reference():
        return sweep_schedule_desk.features()

    @app.get('/api/model/backcheck')
    def validation():
        return sweep_schedule_desk.occupancy_review_report.serialize()

    @app.get('/api/plan.csv')
    def csv_plan(budget: int = Query(DEFAULT_BUDGET, ge=0, le=150)):
        body = export_sweep_schedule_csv(sweep_schedule_desk.sweep_schedule(budget))
        return Response(body, media_type='text/csv; charset=utf-8', headers={
            'Content-Disposition': 'attachment; filename="gullymap-plan.csv"', 'Cache-Control': 'no-store',
        })

    @app.get('/api/releases')
    def releases(limit: int = Query(30, ge=1, le=100), before: int | None = Query(None, ge=1)):
        return {'version': active_gully_inspections(road_permit_book), 'items': road_permit_book_history(road_permit_book, limit, before)}

    @app.get('/api/releases/{version}')
    def released(version: int):
        data = read_road_permit_book(road_permit_book, version)
        if data is None:
            raise HTTPException(404, '未找到签发版本')
        return data

    @app.post('/api/releases')
    def issue(request: PublishRequest):
        try:
            return sign_sweep_schedule(road_permit_book, sweep_schedule_desk.sweep_schedule(request.budget), request.document, request.expected_version, request.operator)
        except StalePlan as exc:
            raise HTTPException(409, str(exc)) from exc
        except PublishError as exc:
            raise HTTPException(422, str(exc)) from exc

    return app
