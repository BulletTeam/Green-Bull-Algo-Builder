"""HTTPS-only identity API. Intentionally does not mount the legacy trading app."""
import asyncio
from collections import deque
import json
from time import monotonic
import os
import re
from uuid import UUID
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID

from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.responses import HTMLResponse, JSONResponse, StreamingResponse
from starlette.routing import Route

from desk_auth import DEFAULT_DB, DeskAuth, Denied, SESSION_TTL

COOKIE = '__Host-gb_session'
MAX_BODY = 8192
STRATEGY_SAVE = '/api/workspace/strategies/save'
QUANT_STARTUP = '/api/workspace/quant-lab/startup'
QUANT_MARKET = '/api/workspace/quant-lab/market-intelligence'
QUANT_WARM = '/api/workspace/quant-lab/preload'
QUANT_WARM_HEALTH = '/api/admin/quant-lab/preload'
QUANT_BROKER_ENROLL = '/api/workspace/brokers/enroll'


def quant_lab_home_watchlist(auth, token):
    """Use the canonical per-account reader; don't substitute another watchlist."""
    read=getattr(auth,'watchlist',None)
    if not callable(read):
        return {'state':'unavailable','items':[]}
    result=read(token)
    items=result.get('items') if isinstance(result,dict) else None
    if not isinstance(items,list):
        return {'state':'unavailable','items':[]}
    instruments=[]
    for item in items[:8]:
        if (not isinstance(item,dict) or item.get('exchange') not in ('NSE','BSE')
                or not isinstance(item.get('symbol'),str) or not re.fullmatch(r'[A-Z0-9][A-Z0-9&._-]{0,39}',item['symbol'])):
            return {'state':'unavailable','items':[]}
        instruments.append({'exchange':item['exchange'],'symbol':item['symbol']})
    return {'state':'available','items':instruments}


def unique_json_object(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError('Duplicate JSON key')
        obj[key] = value
    return obj


def reject_json_constant(value):
    raise ValueError('Invalid JSON constant')


# This is the Desk contract; the PostgreSQL grant store is delivered by core_068.
# Until that store is present, do not reuse the note vault or object-share grants.
PROFILE_PATH = '/api/workspace/profile/sharing'
PROFILE_CATEGORIES = frozenset(('strategies', 'paper_runs', 'research', 'watchlist', 'portfolio'))
PROFILE_COMMANDS = {
    PROFILE_PATH + '/search': ('profile_sharing_search', {'prefix'}),
    PROFILE_PATH + '/toggle': ('profile_sharing_toggle', {'enabled', 'revision'}),
    PROFILE_PATH + '/grant': ('profile_sharing_grant', {'recipient', 'categories', 'revision'}),
    PROFILE_PATH + '/revoke': ('profile_sharing_revoke', {'grant_id', 'revision'}),
}
NOTIFICATION_PATH = '/api/workspace/notifications/preferences'
NOTICE_COMMANDS = {
    NOTIFICATION_PATH + '/save': ('save_notice_preference', {'category', 'enabled'}),
    '/api/workspace/notifications/quiet-hours/save': ('save_quiet_hours', {'start_minute', 'end_minute'}),
    '/api/admin/announcements/create': ('announcement_create', {'message', 'severity', 'expires_hours'}),
    '/api/admin/announcements/withdraw': ('announcement_withdraw', {'announcement_id'}),
}


def _sharing_body(method, body):
    if 'revision' in body and (type(body['revision']) is not int or not 0 <= body['revision'] < 2**53-1):
        raise ValueError("invalid sharing revision")
    part = body.get('recipient', body.get('prefix'))
    if method in ('profile_sharing_search', 'profile_sharing_grant'):
        if type(part) is not str or not re.fullmatch(r'[a-zA-Z0-9_]{3,32}', part, re.ASCII):
            raise ValueError("invalid recipient search")
    if method == 'profile_sharing_toggle' and type(body['enabled']) is not bool:
        raise ValueError("invalid sharing toggle")
    if method == 'profile_sharing_grant':
        cats = body['categories']
        if (type(cats) is not list or not 1 <= len(cats) <= len(PROFILE_CATEGORIES)
                or any(type(x) is not str or x not in PROFILE_CATEGORIES for x in cats)
                or len(set(cats)) != len(cats)):
            raise ValueError("invalid sharing categories")
    if method == 'profile_sharing_revoke':
        key = body['grant_id']
        if type(key) is not str or len(key) != 36 or str(UUID(key)) != key:
            raise ValueError("invalid sharing grant")
    return {k: v.lower() if k in ('prefix', 'recipient') else v for k, v in body.items()}


def create_app(db, origin, clock=None, *, auth=None, lifespan=None, quant_test_build=False,
               long_backtest_test_api=None,long_backtest_supervisor_api=None):
    from .private_upstox_status import (PATH as intake_status_path, PRIVATE_DATES_PATH, owner_archive_dates, owner_status)
    parsed = urlsplit(origin)
    if parsed.scheme != 'https' or not parsed.hostname or parsed.path or parsed.query or parsed.fragment or parsed.username or parsed.password:
        raise ValueError('Set an exact HTTPS origin, with no trailing slash')
    auth = auth if auth is not None else DeskAuth(db, **({'clock': clock} if clock else {}))
    private_workspace=all(hasattr(auth,k) for k in ('notes','add_note','delete_note','deactivate'))
    admin_panel=private_workspace and all(hasattr(auth,k) for k in ('admin_users','reactivate','imports','import_snapshot'))

    operational=admin_panel and hasattr(auth,'holdings')
    if type(quant_test_build) is not bool:raise ValueError("Invalid Quant Lab test flag")
    if quant_test_build and (not operational or getattr(auth,"market_reader",None) is None or
                            getattr(auth,"live_execution_enabled",False) is not False):
        raise ValueError("Quant Lab browser test needs canonical PostgreSQL and disabled Live execution")
    from .desk.long_backtest import (LongBacktestHttp, SupervisorLongBacktestHttp,
        PATHS as LONG_PATHS, bounded_response as long_response, job_error)
    if long_backtest_test_api is not None and (not quant_test_build or type(long_backtest_test_api) is not LongBacktestHttp):
        raise ValueError("Long Backtest disposable test registration requires Quant Lab test build")
    if long_backtest_supervisor_api is not None and (
            long_backtest_test_api is not None or type(long_backtest_supervisor_api) is not SupervisorLongBacktestHttp
            or not operational or getattr(auth,"market_reader",None) is None):
        raise ValueError("Long Backtest production registration requires dedicated supervisor and canonical PostgreSQL")
    # Production registration is independent of the disposable browser-test
    # admission hook. It does not create or start the historical worker.
    long_backtest_api=(long_backtest_supervisor_api if long_backtest_supervisor_api is not None
                       else long_backtest_test_api)
    # A bounded, anonymous in-process aggregate. Persist neither user identity
    # nor instrument in samples. The short-lived rate bucket is not reported.
    warm_slots=asyncio.Semaphore(2)
    warm_samples={surface:deque(maxlen=128) for surface in ("instrument","builder","portfolio")}
    warm_budget={}
    enroll_slots=asyncio.Semaphore(2)
    enroll_budget={}
    share_ready=operational and all(callable(getattr(auth, k, None))
        for k in ('profile_sharing_state', *(method for method, _ in PROFILE_COMMANDS.values())))
    notice_ready=operational and all(callable(getattr(auth, k, None))
        for k in ('notice_preferences', 'announcements', *(method for method, _ in NOTICE_COMMANDS.values())))
    # These routes don't register a legacy bypass when a plugin is absent.
    # Capability discovery is authenticated and doesn't count device delivery.
    feature_get=(PROFILE_PATH,NOTIFICATION_PATH,'/api/announcements','/api/admin/features')
    get_ops={'/api/workspace/holdings':'holdings','/api/workspace/watchlist':'watchlist','/api/workspace/brokers':'broker_accounts','/api/admin/data-center':'market_status'}
    post_ops={'/api/workspace/orders/preview':('preview_order',{'account_id','symbol','exchange','side','quantity','limit_price'}),
              '/api/workspace/holdings/save':('save_holding',{'symbol','exchange','quantity','average_price'}),
              '/api/workspace/holdings/delete':('remove_holding',{'id','revision'}),
              '/api/workspace/watchlist/add':('add_watch',{'symbol','exchange'}),
              '/api/workspace/watchlist/delete':('remove_watch',{'id'}),
              '/api/admin/brokers/assign':('assign_broker',{'username','provider','account'}),
              '/api/workspace/brokers/token':('set_broker_token',{'id','access_token'}),
              '/api/workspace/brokers/clear':('clear_broker_token',{'id'})}

    if quant_test_build and callable(getattr(auth,"enroll_my_broker",None)):
        post_ops[QUANT_BROKER_ENROLL]=('enroll_my_broker',{'provider','subject','access_token','totp_secret','mobile','mpin'})

    if operational and all(hasattr(auth,method) for method in (
            'profile_sharing_status','profile_sharing_toggle','profile_sharing_search','profile_sharing_grant','profile_sharing_revoke')):
        sharing='/api/workspace/profile-sharing'
        get_ops[sharing]='profile_sharing_status'
        post_ops[sharing+'/list']=('profile_sharing_status',{'after'})
        post_ops[sharing+'/toggle']=('profile_sharing_toggle',{'enabled'})
        post_ops[sharing+'/search']=('profile_sharing_search',{'prefix'})
        post_ops[sharing+'/grant']=('profile_sharing_grant',{'recipient_id','categories'})
        post_ops[sharing+'/revoke']=('profile_sharing_revoke',{'grant_id'})
        if all(hasattr(auth,method) for method in (
                'profile_sharing_publish','profile_sharing_incoming','profile_sharing_read')):
            post_ops[sharing+'/publish']=('profile_sharing_publish',{'grant_id','consent_version'})
            post_ops[sharing+'/incoming']=('profile_sharing_incoming',{'after'})
            post_ops[sharing+'/read']=('profile_sharing_read',{'grant_id','offset'})

    if operational and hasattr(auth,'market_archive_dates'):
        get_ops['/api/admin/data-center/archive-dates']='market_archive_dates'

    if operational and hasattr(auth,'market_reference_status'):
        get_ops['/api/admin/data-center/reference']='market_reference_status'
        post_ops['/api/admin/data-center/inspect']=('market_inspection',{'first','last','isins','indices'})
        post_ops['/api/admin/data-center/actions']=('market_action_search',{'symbol','first','last','after'})

    if operational and hasattr(auth,'data_scheduler_status') and hasattr(auth,'data_scheduler_control'):
        get_ops['/api/admin/data-center/scheduler']='data_scheduler_status'
        post_ops['/api/admin/data-center/scheduler']=('data_scheduler_control',{'action'})

    if operational and hasattr(auth,'derivative_archive_status'):
        get_ops['/api/admin/data-center/derivatives']='derivative_archive_status'
        post_ops['/api/admin/data-center/derivatives/catalog']=('derivative_archive_catalog',{'archive','identity_kind','underlying','instrument_kind','expiry','security_id','after'})
        post_ops['/api/admin/data-center/derivatives/inspect']=('derivative_archive_inspect',{'series_id','first','last','as_of'})
        post_ops['/api/admin/data-center/derivatives/bars']=('derivative_archive_bars',{'series_id','first','last','as_of','after'})
        post_ops['/api/admin/data-center/derivatives/receipt']=('derivative_archive_receipt',{'digest'})

    desk_ai={}
    if operational and all(hasattr(auth,k) for k in ('workspace','gb_ai_command','instrument_research')):
        from .desk_gb_ai import desk_ai_request
        desk_ai={f'/api/workspace/gb-ai/{op}':op for op in ('query','history','forget','popup-settings','popup-settings-save')}
        if hasattr(auth,'_stored_instrument_research'):
            desk_ai.update({f'/api/workspace/gb-ai/{op}':op for op in ('blind-lock','blind-reveal','blind-forget')})
            desk_ai['/api/admin/gb-ai/blind-research']='blind-audit'

    if operational and hasattr(auth,'gb_ai_command'):
        post_ops['/api/workspace/gb-ai/command']=('gb_ai_command',{'command','context'})

    if operational and hasattr(auth,'record_gb_analysis'):
        get_ops['/api/workspace/gb-ai/journal']='gb_analysis_journal'
        get_ops['/api/workspace/gb-ai/scorecard']='gb_analysis_scorecard'
        post_ops['/api/workspace/gb-ai/journal']=('record_gb_analysis',{'symbol','exchange'})
        post_ops['/api/workspace/gb-ai/journal/evaluate']=('evaluate_gb_analysis',{'entry_id'})

    if operational and hasattr(auth,'instrument_research'):
        post_ops['/api/workspace/instrument/research']=('instrument_research',{'symbol','exchange'})

    if operational and hasattr(auth,'workspace_index_provider_minutes'):
        post_ops['/api/workspace/charts/index-provider-minutes']=('workspace_index_provider_minutes',{'symbol'})

    if operational and hasattr(auth,'market_stress_preview'):
        post_ops['/api/workspace/charts/stress']=('market_stress_preview',{'id'})
    if operational and hasattr(auth,'market_stress_bundle'):
        post_ops['/api/workspace/charts/stress-bundle']=('market_stress_bundle',set())
    if operational and hasattr(auth,'historical_stress_replay'):
        post_ops['/api/workspace/charts/stress-replay']=('historical_stress_replay',{'instrument','day','source'})
    if operational and hasattr(auth,'guardian_reconnect_chart'):
        post_ops['/api/workspace/charts/guardian-reconnect']=('guardian_reconnect_chart',{'id'})

    if operational and hasattr(auth,'guardian_status'):
        get_ops['/api/admin/guardian']='guardian_status'
        post_ops['/api/admin/guardian/acknowledge']=('guardian_acknowledge',{'incident_id'})
        if all(hasattr(auth,method) for method in ('guardian_assign','guardian_resolve','guardian_playbook_policy')):
            post_ops['/api/admin/guardian/assign']=('guardian_assign',{'incident_id','username'})
            post_ops['/api/admin/guardian/resolve']=('guardian_resolve',{'incident_id'})
            post_ops['/api/admin/guardian/playbook-policy']=('guardian_playbook_policy',{'playbook','enabled'})
        if hasattr(auth,'guardian_invalidate_public_cache'):
            post_ops['/api/admin/guardian/invalidate-public-cache']=('guardian_invalidate_public_cache',set())

    if operational and hasattr(auth,'notification_list'):
        post_ops['/api/workspace/notifications/list']=('notification_list',{'before'})
        post_ops['/api/workspace/notifications/mark']=('notification_mark',{'event_id','read'})
        if hasattr(auth,'notification_delivery_claim') and hasattr(auth,'notification_delivery_receipt'):
            post_ops['/api/workspace/notifications/delivery/claim']=('notification_delivery_claim',set())
            post_ops['/api/workspace/notifications/delivery/receipt']=('notification_delivery_receipt',{'items'})

    if operational and hasattr(auth,'notice_preferences'):
        get_ops['/api/workspace/notifications/preferences']='notice_preferences'
        post_ops['/api/workspace/notifications/preferences/save']=('save_notice_preference',{'category','enabled'})
        post_ops['/api/workspace/notifications/quiet-hours/save']=('save_quiet_hours',{'start_minute','end_minute'})
        get_ops['/api/announcements']='announcements'
        post_ops['/api/admin/announcements/create']=('announcement_create',{'message','severity','expires_hours'})
        post_ops['/api/admin/announcements/withdraw']=('announcement_withdraw',{'announcement_id'})

    if operational and hasattr(auth,'stress_policies'):
        get_ops['/api/workspace/stress/policies']='stress_policies'
        post_ops['/api/workspace/stress/policies/save']=('save_stress_policy',{'id','mode','authorized'})

    if operational and hasattr(auth,'chart_drawings'):
        post_ops['/api/workspace/charts/drawings/read']=('chart_drawings',{'instrument_id'})
        post_ops['/api/workspace/charts/drawings/save']=('save_chart_drawings',{'instrument_id','revision','drawings'})

    if operational and hasattr(auth,'adopt_legacy_portfolio'):
        post_ops['/api/workspace/imports/adopt']=('adopt_legacy_portfolio',{'source_id','snapshot_hash','holding_ids','watchlist_ids'})

    if operational and hasattr(auth,'lab_layout'):
        get_ops['/api/workspace/labs/layout']='lab_layout'
        if hasattr(auth,'lab_strategy_citation'):
            post_ops['/api/workspace/labs/citations/strategy']=('lab_strategy_citation',{'strategy_id','snapshot_hash'})
        if hasattr(auth,'lab_chart_drawing_citations') and hasattr(auth,'lab_chart_drawing_citation'):
            get_ops['/api/workspace/labs/citations/chart-drawings']='lab_chart_drawing_citations'
            post_ops['/api/workspace/labs/citations/chart-drawing']=('lab_chart_drawing_citation',{'instrument_id','revision','evidence_sha256','created_at'})
        if hasattr(auth,'lab_scan_match_citations') and hasattr(auth,'lab_scan_match_citation'):
            post_ops['/api/workspace/labs/citations/scan-matches']=('lab_scan_match_citations',{'report_id'})
            post_ops['/api/workspace/labs/citations/scan-match']=('lab_scan_match_citation',{'report_id','instrument_id','evidence_sha256','row_sha256','created_at'})
        get_ops['/api/workspace/labs/projects']='lab_projects'
        post_ops['/api/workspace/labs/projects/read']=('read_lab_project',{'project_id'})
        post_ops['/api/workspace/labs/projects/save']=('save_lab_project',{'project_id','name','revision','layout'})
        if hasattr(auth,'save_lab_chart_preferences'):
            post_ops['/api/workspace/labs/projects/chart-preferences']=(
                'save_lab_chart_preferences',{'project_id','mode','crosshair','timeframe'})
        if hasattr(auth,'lab_project_history'):
            post_ops['/api/workspace/labs/projects/history']=('lab_project_history',{'project_id'})
            post_ops['/api/workspace/labs/projects/revision']=('read_lab_project_revision',{'project_id','revision'})
        if hasattr(auth,'lab_project_package'):
            post_ops['/api/workspace/labs/projects/package']=('lab_project_package',{'project_id','revision','project_sha256','selections','expected_sha256'})
        if hasattr(auth,'lab_linked_replay_prepare') and hasattr(auth,'lab_linked_replay_reopen'):
            post_ops['/api/workspace/labs/replay/prepare']=('lab_linked_replay_prepare',{'project_id','project_revision','project_sha256','lab_id','group_id','panels'})
            post_ops['/api/workspace/labs/replay/reopen']=('lab_linked_replay_reopen',{'file'})
        if hasattr(auth,'lab_acquired_replay_prepare') and hasattr(auth,'lab_acquired_replay_reopen'):
            post_ops['/api/workspace/labs/replay/acquired/prepare']=('lab_acquired_replay_prepare',{'project_id','project_revision','project_sha256','lab_id','group_id','panels'})
            post_ops['/api/workspace/labs/replay/acquired/reopen']=('lab_acquired_replay_reopen',{'file'})
        if hasattr(auth,'create_lab_attachment'):
            attachment_base='/api/workspace/labs/attachments'
            attachment_scope={'project_id','lab_id','panel_id'}
            post_ops[attachment_base+'/create']=('create_lab_attachment',attachment_scope|{'revision','attachment_id','filename','content_type','data'})
            post_ops[attachment_base+'/list']=('list_lab_attachments',attachment_scope)
            post_ops[attachment_base+'/read']=('read_lab_attachment',{'attachment_id'})
            post_ops[attachment_base+'/delete']=('delete_lab_attachment',{'attachment_id','sha256'})
        if hasattr(auth,'lab_portfolio_import'):
            post_ops['/api/workspace/labs/portfolio/import']=('lab_portfolio_import',{'holding_ids'})
        post_ops['/api/workspace/labs/options/catalog']=('lab_option_catalog',{'underlying','expiry','prefix','after'})
        post_ops['/api/workspace/labs/options/model']=('lab_option_model',{'draft'})
        if hasattr(auth,'lab_option_risk'):
            post_ops['/api/workspace/labs/options/risk']=('lab_option_risk',{'draft','terms'})
        if hasattr(auth,'lab_historical_options'):
            post_ops['/api/workspace/labs/options/history/expiries']=('lab_historical_expiries',{'account_id','underlying','year','month'})
            post_ops['/api/workspace/labs/options/history/contracts']=('lab_historical_contracts',{'account_id','underlying','expiry','prefix','after'})
            post_ops['/api/workspace/labs/options/history/read']=('lab_historical_options',{'account_id','underlying','expiry','contracts','day','assumptions'})
        if hasattr(auth,'lab_option_archive_snapshot'):
            post_ops['/api/workspace/labs/options/history/snapshot']=('lab_option_archive_snapshot',{'underlying','expiry','contracts','day','expected_sha256'})
        if hasattr(auth,'lab_option_term_compare'):
            post_ops['/api/workspace/labs/options/history/term']=('lab_option_term_compare',{'reports','strike','side','rate_pct','expiry_cutoff'})
        if hasattr(auth,'lab_option_depth'):
            post_ops['/api/workspace/labs/options/depth']=('lab_option_depth',{'account_id','underlying','expiry','option_type','strike','exchange_token','side','quantity'})
        post_ops['/api/workspace/labs/sheet']=('lab_sheet',{'kind','members','cells'})
        post_ops['/api/workspace/labs/sheet/snapshot']=('lab_sheet_snapshot',{'kind','members','cells','report_ids'})
        if hasattr(auth,'lab_sheet_graph'):
            post_ops['/api/workspace/labs/sheet/graph']=('lab_sheet_graph',{'lab'})
            post_ops['/api/workspace/labs/sheet/graph/xlsx']=('lab_sheet_graph_export',{'lab','expected_sha256'})

        if hasattr(auth,'lab_sheet_model_iv'):
            post_ops['/api/workspace/labs/sheet/model-iv']=('lab_sheet_model_iv',{'report_id','series_id','close_ms','rate_pct','expiry_cutoff_ist','expected_sha256'})
        post_ops['/api/workspace/labs/sheet/import']=('lab_sheet_import',{'csv'})
        if hasattr(auth,'lab_sheet_xlsx_import'):
            post_ops['/api/workspace/labs/sheet/xlsx/import']=('lab_sheet_xlsx_import',{'workbook'})
            if hasattr(auth,'lab_sheet_xlsx_preview_workbook'):
                post_ops['/api/workspace/labs/sheet/xlsx/preview-workbook']=('lab_sheet_xlsx_preview_workbook',{'workbook'})
            post_ops['/api/workspace/labs/sheet/xlsx/export']=('lab_sheet_xlsx_export',{'kind','members','cells','report_ids'})
        post_ops['/api/workspace/labs/dataset']=('lab_dataset',{'report_id','start','end'})
        if hasattr(auth,'lab_dataset_transform'):
            post_ops['/api/workspace/labs/dataset/transform']=('lab_dataset_transform',{'report_id','report_sha256','exchange','symbol','start','end','min_close','max_close','volume_state','group_by','metrics'})
        if hasattr(auth,'lab_dataset_correlation'):
            post_ops['/api/workspace/labs/dataset/correlation']=('lab_dataset_correlation',{'left','right','start','end'})
        post_ops['/api/workspace/labs/scenario/board']=('lab_scenario_board',{'kind','members','draft','branches'})
        post_ops['/api/workspace/labs/save']=('save_lab_layout',{'revision','layout'})
        post_ops['/api/workspace/labs/catalog']=('lab_catalog',{'prefix','exchange'})
        post_ops['/api/workspace/labs/data']=('lab_data',{'kind','members','strategy'})
        post_ops['/api/workspace/labs/evidence']=('lab_evidence',{'kind','members'})
        if hasattr(auth,'lab_engines'):
            post_ops['/api/workspace/labs/engines']=('lab_engines',{'kind','members','scope'})
        post_ops['/api/workspace/labs/scenario']=('lab_scenario',{'kind','members','draft','assumptions'})
        post_ops['/api/workspace/labs/equation']=('lab_equation',{'kind','members','assumptions'})
        post_ops['/api/workspace/labs/financial-history']=('lab_financial_history',{'member'})
        post_ops['/api/workspace/labs/cost']=('lab_transaction_cost',{'assumptions'})
        if hasattr(auth,'lab_execution_quality'):
            post_ops['/api/workspace/labs/execution-quality']=('lab_execution_quality',{'run_id','reference_prices'})

    if operational and hasattr(auth,'run_advanced_scan'):
        get_ops['/api/workspace/scans/library']='advanced_scan_library'
        post_ops['/api/workspace/scans/run']=('run_advanced_scan',{'criteria','scan_id','after'})
        if hasattr(auth,'save_scan_result_snapshot'):
            post_ops['/api/workspace/scans/snapshot']=('save_scan_result_snapshot',{'criteria','scan_id','after','expected_page_sha256','selected_ids'})
            post_ops['/api/workspace/labs/dataset/scan']=('lab_scan_dataset_mapping',{'kind','members','report_id','report_sha256'})
        post_ops['/api/workspace/scans/history']=('advanced_scan_history',{'criteria','scan_id','after','start','end'})
        post_ops['/api/workspace/scans/save']=('save_advanced_scan',{'name','criteria'})
        post_ops['/api/workspace/scans/archive']=('archive_advanced_scan',{'scan_id'})
        if hasattr(auth,'saved_scan_alert_list'):
            get_ops['/api/workspace/scans/alerts']='saved_scan_alert_list'
            post_ops['/api/workspace/scans/alerts/set']=('saved_scan_alert_set',{'scan_id','digest','enabled'})
        if hasattr(auth,'configured_alert_rules'):
            get_ops['/api/workspace/alerts/rules']='configured_alert_rules'
            post_ops['/api/workspace/alerts/create']=('configured_alert_create',{'name','exchange','symbol','field','operator','threshold','params'})
        if hasattr(auth,'strategy_setup_scan'):
            post_ops['/api/workspace/scans/strategy-setup']=('strategy_setup_scan',{'strategy_id','snapshot_hash','start','end'})
            if hasattr(auth,'strategy_setup_export'):
                post_ops['/api/workspace/scans/strategy-setup/export']=('strategy_setup_export',{'strategy_id','snapshot_hash','start','end','expected_evidence_sha256'})

    if operational and hasattr(auth,'research_library'):
        get_ops['/api/workspace/research/library']='research_library'
        post_ops['/api/workspace/research/save']=('save_research',{'selection','evidence_sha256'})
        post_ops['/api/workspace/research/read']=('read_research',{'report_id'})
        post_ops['/api/workspace/research/compare']=('compare_research',{'left','right'})
        if hasattr(auth,'share_research'):
            get_ops['/api/workspace/research/shares']='research_shares'
            post_ops['/api/workspace/research/shares/create']=('share_research',{'report_id','recipient'})
            post_ops['/api/workspace/research/shares/read']=('read_shared_research',{'share_id'})
            post_ops['/api/workspace/research/shares/revoke']=('revoke_research_share',{'share_id'})

    if operational and hasattr(auth,'workspace_research'):
        post_ops['/api/workspace/research']=('workspace_research',{'symbol','exchange','timeframe','window'})
    if operational and hasattr(auth,'workspace_xray_prefix'):
        post_ops['/api/workspace/research/xray']=('workspace_xray_prefix',{'selection','evidence_sha256','report_id','day'})
    if operational and hasattr(auth,'workspace_calendar_chart_studies'):
        post_ops['/api/workspace/research/chart/calendar-studies']=('workspace_calendar_chart_studies',
            {'symbol','exchange','timeframe','window','evidence_sha256','studies'})
    if operational and hasattr(auth,'workspace_chart_research'):
        if hasattr(auth,'workspace_chart_indicator_catalog'):
            get_ops['/api/workspace/research/chart/indicators']='workspace_chart_indicator_catalog'
        post_ops['/api/workspace/research/chart']=('workspace_chart_research',
            {'source','instrument','timeframe_seconds','window','anchor_ms','generation'})

    if operational and hasattr(auth,'order_intents'):
        get_ops['/api/workspace/orders/intents']='order_intents'
        post_ops['/api/workspace/orders/intents']=('record_order_intent',{'request_id','account_id','symbol','exchange','side','quantity','limit_price'})

    if operational and hasattr(auth,'central_data_sharing'):
        get_ops['/api/admin/data-sharing']='central_data_sharing'
        post_ops['/api/admin/data-sharing']=('save_central_data_sharing',{'requested','revision'})

    if operational and hasattr(auth,'routing_preferences'):
        from routing_preferences import FIELDS
        get_ops['/api/workspace/routing']='routing_preferences'
        post_ops['/api/workspace/routing']=('save_routing_preferences',FIELDS)

    if operational and hasattr(auth,'review_strategy_revision'):
        post_ops['/api/workspace/strategies/review']=('review_strategy_revision',{'strategy_id','snapshot_hash'})

    if operational and hasattr(auth,'builder_history'):
        post_ops['/api/workspace/backtest/history/inspect']=('builder_history',{'instrument','first','last','spot_source','option_archive'})
    if operational and hasattr(auth,'backtest_saved_strategy'):
        post_ops['/api/workspace/backtest/saved']=('backtest_saved_strategy',{'strategy_id','snapshot_hash','days','coverage_token'})
        post_ops['/api/workspace/backtest/coverage']=('backtest_saved_strategy',{'strategy_id','snapshot_hash'})
    if operational and hasattr(auth,'saved_backtest_reports'):
        post_ops['/api/workspace/backtest/reports']=('saved_backtest_reports',{'strategy_id','snapshot_hash'})
        post_ops['/api/workspace/backtest/report']=('read_backtest_report',{'run_id'})
        post_ops['/api/workspace/backtest/report/chart']=('read_backtest_chart',{'run_id','trade_index','leg_index'})
    if operational and hasattr(auth,'preview_saved_strategy_payoff'):
        post_ops['/api/workspace/backtest/payoff']=('preview_saved_strategy_payoff',{'strategy_id','snapshot_hash','day','expiry','case'})
    if operational and hasattr(auth,'strategy_library'):
        get_ops['/api/workspace/strategies']='strategy_library'
        post_ops['/api/workspace/strategies/save']=('save_library_strategy',{'name','instrument','settings'})
        post_ops['/api/workspace/strategies/adopt']=('adopt_library_strategy',{'source_id','strategy_id','snapshot_hash'})
        post_ops['/api/workspace/strategies/visibility']=('set_strategy_visibility',{'strategy_id','is_public','visibility_revision'})
        if hasattr(auth,'archive_library_strategy'):
            post_ops['/api/workspace/strategies/archive']=('archive_library_strategy',{'strategy_id','visibility_revision'})
        post_ops['/api/workspace/strategies/import']=('import_strategy_code',{'code'})
        post_ops['/api/workspace/strategies/export']=('export_library_strategy',{'strategy_id'})

    if operational and hasattr(auth,'create_run_share'):
        get_ops['/api/workspace/run-shares']='list_run_shares'
        post_ops['/api/workspace/run-shares/create']=('create_run_share',{'run_id','recipient'})
        post_ops['/api/workspace/run-shares/import']=('import_run_share',{'code'})
        post_ops['/api/workspace/run-shares/read']=('read_shared_run',{'share_id'})
        post_ops['/api/workspace/run-shares/revoke']=('revoke_run_share',{'share_id'})

    if operational and hasattr(auth,'bound_paper_runs'):
        get_ops['/api/workspace/trading/runs']='bound_paper_runs'
        post_ops['/api/workspace/trading/chart']=('bound_paper_chart',{'run_id'})
        if hasattr(auth,'reconcile_live_run_attempt'):
            post_ops['/api/workspace/trading/reconcile']=('reconcile_live_run_attempt',{'run_id','attempt_id'})
        if hasattr(auth,'read_live_run_history'):
            post_ops['/api/workspace/trading/history']=('read_live_run_history',{'run_id'})
        if hasattr(auth,'create_strategy_chart_observation'):
            post_ops['/api/workspace/trading/observe']=('create_strategy_chart_observation',
                {'source_id','strategy_id','snapshot_hash','route','confirm_observation'})
        if hasattr(auth,'start_run_observation'):
            post_ops['/api/workspace/trading/stream/start']=('start_run_observation',{'run_id'})
            post_ops['/api/workspace/trading/stream/read']=('read_run_observation',{'run_id'})
            post_ops['/api/workspace/trading/stream/stop']=('stop_run_observation',{'run_id'})
        post_ops['/api/workspace/trading/stop']=('stop_bound_paper_run',{'run_id'})
        if hasattr(auth,'stop_only_paper_checkpoint'):
            post_ops['/api/workspace/trading/paper/stop']=('stop_only_paper_checkpoint',{'run_id'})
        post_ops['/api/workspace/trading/recover']=('recover_bound_paper_run',{'run_id','version'})
        if hasattr(auth,'guardian_recover_checkpoint'):
            post_ops['/api/workspace/trading/guardian-recover']=('guardian_recover_checkpoint',{'run_id','version'})
        post_ops['/api/workspace/trading/interrupt']=('interrupt_bound_paper_run',{'run_id','version'})
        if hasattr(auth,'start_paper_template'):
            get_ops['/api/workspace/trading/templates']='paper_strategy_templates'
            post_ops['/api/workspace/trading/start']=('start_paper_template',{'source_id','strategy_id','snapshot_hash','route'})
            if hasattr(auth,'paper_primary_readiness'):
                post_ops['/api/workspace/trading/paper/preflight']=('paper_primary_readiness',{'source_id','strategy_id','snapshot_hash'})
            if hasattr(auth,'live_start_readiness'):
                post_ops['/api/workspace/trading/live-preflight']=('live_start_readiness',{'source_id','strategy_id','snapshot_hash','route'})
            if hasattr(auth,'start_live_template'):
                post_ops['/api/workspace/trading/live-start']=('start_live_template',{'source_id','strategy_id','snapshot_hash','route','confirm_live'})
    if operational and hasattr(auth,'paper_feed_probe'):
        post_ops['/api/workspace/paper/feed-probe']=('paper_feed_probe',
            {'id','routing_revision','exchange','spot_symbol','spot_token','min_dte'})

    if operational and hasattr(auth,'safety_policies'):
        get_ops['/api/workspace/safety']='safety_policies'
        post_ops['/api/workspace/safety/limits']=('save_safety_policy',{'id','max_quantity','max_gross'})
        post_ops['/api/workspace/safety/latch']=('latch_emergency',{'id'})

    broker_portfolio_path='/api/workspace/brokers/portfolio'
    broker_portfolio_enabled=operational and callable(getattr(auth,'broker_portfolio',None))
    broker_portfolio_slots=asyncio.Semaphore(2)

    if operational and hasattr(auth,'save_broker_profile'):
        post_ops['/api/workspace/brokers/profile']=('save_broker_profile',{'id','access_token','totp_secret','mobile','mpin','auto_connect'})
        post_ops['/api/workspace/brokers/connect']=('connect_saved_broker',{'id'})

    if operational and hasattr(auth,'start_groww_chart'):
        post_ops['/api/workspace/charts/groww/start']=('start_groww_chart',{'id','exchange','segment','exchange_token','interval_seconds'})
        if hasattr(auth,'start_groww_market_chart'):
            post_ops['/api/workspace/charts/groww/market-start']=('start_groww_market_chart',{'id','exchange','segment','exchange_token','interval_seconds'})
        post_ops['/api/workspace/charts/groww/snapshot']=('groww_chart_snapshot',{'id'})
        post_ops['/api/workspace/charts/groww/stop']=('stop_groww_chart',{'id'})

    if operational and hasattr(auth,'groww_snapshot'):
        post_ops['/api/workspace/groww/snapshot']=('groww_snapshot',{'id'})

    if operational and hasattr(auth,'kotak_snapshot'):
        post_ops['/api/workspace/kotak/snapshot']=('kotak_snapshot',{'id','mobile','mpin','totp'})
        post_ops['/api/workspace/kotak/start']=('kotak_session_start',{'id','mobile','mpin','totp'})
        post_ops['/api/workspace/kotak/refresh']=('kotak_session_refresh',{'id'})
        post_ops['/api/workspace/kotak/stop']=('kotak_session_stop',{'id'})

    # Each HTTP window is independently authorized, bounded in duration and
    # concurrency. Its inner reads access only the existing process-local feed.
    chart_stream_path='/api/workspace/charts/groww/updates'
    chart_stream_enabled=operational and hasattr(auth,'groww_chart_stream_reader')
    stream_slots=asyncio.Semaphore(8)

    async def chart_updates(reader,first,deadline):
        prior=None
        result=first
        while True:
            chart=result.get('chart')
            frame=None
            if result!=prior:
                # A current-candle change needs no retransmission of history.
                if (prior is not None and chart and prior.get('chart') and
                    {k:v for k,v in result.items() if k!='chart'}=={k:v for k,v in prior.items() if k!='chart'} and
                    chart.get('generation')==prior['chart'].get('generation') and
                    chart.get('closed')==prior['chart'].get('closed')):
                    frame={'kind':'current','chart':{k:v for k,v in chart.items() if k!='closed'}}
                else:frame={'kind':'snapshot','result':result}
            if frame is not None:
                yield json.dumps(frame,allow_nan=False,separators=(',',':'))+'\n'
                prior=result
            if result.get('state') not in ('connecting','receiving') or monotonic()+.1>=deadline:
                break
            await asyncio.sleep(.1)
            if monotonic()>=deadline:break
            try:result=await run_in_threadpool(reader)
            except Exception:
                yield '{"kind":"error"}\n'
                return
        yield '{"kind":"end"}\n'

    def response(body, status=200):
        return JSONResponse(body, status, headers={'Cache-Control':'no-store','X-Content-Type-Options':'nosniff'})

    async def warm_inputs(body,token,expected):
        surface=body.get("surface")
        if surface not in ("instrument","builder","portfolio") or set(body)!={"surface","selection"}:
            return response({"error":"invalid_request"},400)
        me=await run_in_threadpool(auth.me,token)
        if not expected or expected!=me["uid"] or me.get("role") not in ("owner","trader","researcher","team_lead"):
            return response({"error":"profile_session_changed"},409)
        selection=body["selection"]
        if surface in ("builder","portfolio"):
            if selection is not None:return response({"error":"invalid_request"},400)
        elif (not isinstance(selection,dict) or set(selection)!={"exchange","symbol"} or
              selection["exchange"] not in ("NSE","BSE") or not isinstance(selection["symbol"],str) or
              not re.fullmatch(r"[A-Z0-9][A-Z0-9&._-]{0,39}",selection["symbol"])):
            return response({"error":"invalid_request"},400)
        now=monotonic()
        if len(warm_budget)>=256:
            for k,stamp in tuple(warm_budget.items()):
                if now-stamp>=60:del warm_budget[k]
        key=(me["uid"],surface)
        if (key in warm_budget and now-warm_budget[key]<60 or
                key not in warm_budget and len(warm_budget)>=256 or warm_slots.locked()):
            return response({"error":"preload_busy"},429)
        warm_budget[key]=now
        async with warm_slots:
            begun=monotonic()
            outcome="failed"
            try:
                if surface=="instrument":
                    watch=await run_in_threadpool(quant_lab_home_watchlist,auth,token)
                    if selection not in watch["items"]:
                        return response({"error":"not_found"},404)
                    data=await run_in_threadpool(auth.instrument_research,token,selection)
                    outcome="ready" if data.get("bars") and data.get("live") is False else "unavailable"
                elif surface=="builder":
                    data=await run_in_threadpool(auth.strategy_library,token)
                    outcome="ready" if isinstance(data.get("items"),list) and len(data["items"])<=100 else "unavailable"
                else:
                    h=await run_in_threadpool(auth.holdings,token)
                    w=await run_in_threadpool(auth.watchlist,token)
                    data={"holdings":h,"watchlist":w}
                    outcome="ready" if (h.get("source")=="manual_unverified" and
                        all(isinstance(x.get("items"),list) and len(x["items"])<=100 for x in (h,w))) else "unavailable"
                # No private cache payload on a changed/revoked session or an oversized response.
                current=await run_in_threadpool(auth.me,token)
                if current["uid"]!=expected or current.get("role")!=me["role"]:
                    outcome="failed"
                    return response({"error":"profile_session_changed"},409)
                if outcome=="ready" and len(json.dumps(data,separators=(",",":"),allow_nan=False).encode())>512*1024:
                    outcome="unavailable"
                return response({"surface":surface,"data":data if outcome=="ready" else None,"outcome":outcome})
            finally:
                finished=monotonic()
                duration=(finished-begun)*1000
                warm_samples[surface].append((finished,outcome if duration<=30000 else "failed",duration))

    def warm_health():
        cutoff=monotonic()-3600
        groups={}
        for scope,samples in warm_samples.items():
            visible=[(status,ms) for stamp,status,ms in samples if stamp>=cutoff]
            ready=[ms for status,ms in visible if status=="ready"]
            groups[scope]=dict(ready=len(ready),not_ready=len(visible)-len(ready),
                average_ready_ms=round(sum(ready)/len(ready),2) if ready else None)
        return {"scope":"this_process_last_hour","preload_inputs_only":True,
                "groups":groups,"live_orders_enabled":False}

    async def dispatch(request):
        if request.url.scheme != 'https' or request.headers.get('host') != parsed.netloc:
            return response({'error':'https_origin_required'},403)
        if request.headers.get('sec-fetch-site')=='cross-site' or request.headers.get('origin') not in (None,origin):
            return response({'error':'same_origin_required'},403)
        path = request.url.path
        token = request.cookies.get(COOKIE, '')
        try:
            # The integrated shell binds account-scoped drafts and research to
            # the principal displayed in this browser, even if another tab signs in.
            expected=request.headers.get('x-gb-principal')
            bound_ops=get_ops if request.method=='GET' else post_ops if request.method=='POST' else {}
            account_bound=(path in bound_ops and (
                path in {'/api/workspace/strategies','/api/workspace/holdings','/api/workspace/watchlist','/api/workspace/brokers',
                         '/api/workspace/routing','/api/workspace/brokers/connect',QUANT_BROKER_ENROLL,
                         '/api/workspace/trading/runs','/api/workspace/trading/templates','/api/workspace/trading/chart',
                         '/api/workspace/charts/stress-bundle',
                         '/api/workspace/trading/start','/api/workspace/trading/paper/preflight','/api/workspace/trading/live-preflight',
                         '/api/workspace/trading/paper/stop','/api/workspace/trading/interrupt',
                         '/api/workspace/instrument/research','/api/workspace/research','/api/workspace/charts/stress-replay',
                         '/api/workspace/strategies/save','/api/workspace/strategies/export',
                         '/api/workspace/backtest/coverage','/api/workspace/backtest/saved','/api/workspace/backtest/payoff',
                         '/api/workspace/backtest/reports','/api/workspace/backtest/report','/api/workspace/backtest/report/chart',
                         '/api/workspace/gb-ai/command','/api/workspace/gb-ai/scorecard',
                         '/api/workspace/gb-ai/journal','/api/workspace/gb-ai/journal/evaluate',
                         '/api/workspace/safety','/api/workspace/safety/limits','/api/workspace/safety/latch',
                         '/api/admin/guardian'}
                or path.startswith(('/api/workspace/scans/','/api/workspace/labs/','/api/workspace/research/',
                                    '/api/workspace/strategies/','/api/workspace/holdings/','/api/workspace/watchlist/',
                                    '/api/workspace/notifications/','/api/workspace/alerts/'))) or
                request.method=='POST' and (path in desk_ai or (long_backtest_api is not None and path in LONG_PATHS)))
            admin_bound=path in {'/api/admin/users','/api/admin/invites','/api/admin/data-center',
                                 '/api/admin/data-center/scheduler','/api/admin/data-center/archive-dates',
                                 '/api/announcements','/api/admin/announcements/create','/api/admin/announcements/withdraw'}
            if operational and (account_bound or admin_bound or path==QUANT_MARKET) and expected is not None:
                actual=await run_in_threadpool(auth.me,token)
                if actual['uid']!=expected:
                    return response({'error':'profile_session_changed'},409)
            if request.method == 'GET':
                if path==QUANT_WARM_HEALTH and quant_test_build:
                    adm=await run_in_threadpool(auth.me,token)
                    if adm["role"]!="owner":raise Denied("forbidden")
                    if expected is not None and expected!=adm["uid"]:
                        return response({"error":"profile_session_changed"},409)
                    return response(warm_health())
                if operational and path == PRIVATE_DATES_PATH:
                    result = await run_in_threadpool(owner_archive_dates, auth, token, expected)
                    return response({'error':'profile_session_changed'},409) if result is None else response(result)
                if operational and path == intake_status_path:
                    result = await run_in_threadpool(owner_status, auth, token, expected)
                    if result is None:
                        return response({'error':'profile_session_changed'},409)
                    return response(result)
                if path == QUANT_MARKET:
                    await run_in_threadpool(auth.me,token)
                    reader=getattr(auth,'market_reader',None)
                    if reader is None:
                        return response({'error':'canonical_market_reader_unavailable'},503)
                    from gb_backend.database.builder_history import quant_market_intelligence
                    return response(await run_in_threadpool(quant_market_intelligence,reader))
                if path == QUANT_STARTUP:
                    user=await run_in_threadpool(auth.me,token)
                    reader=getattr(auth,'market_reader',None)
                    if reader is None:
                        return response({'error':'canonical_market_reader_unavailable'},503)
                    from .desk.routes import builder_rule_metadata
                    from gb_backend.database.builder_history import quant_lab_spot_inventory
                    rules=await run_in_threadpool(builder_rule_metadata)
                    spot=await run_in_threadpool(quant_lab_spot_inventory,reader)
                    watchlist=await run_in_threadpool(quant_lab_home_watchlist,auth,token)
                    return response({'product':'Green Bull The Quant Analysis Lab','session':{
                        'uid':user['uid'],'username':user['username'],'role':user['role']},
                        'metadata':rules,'spot':spot,'home':{'watchlist':watchlist,'market_session':'unverified'},
                        'manual_download_required':False,
                        'execution_eligible':False})
                if path in feature_get:
                    me=await run_in_threadpool(auth.me,token)
                    if path=='/api/admin/features':
                        if me.get('role')!='owner':raise Denied('forbidden')
                        return response({'community':bool(admin_panel),'data_center':bool(operational),
                            'broker_admin':bool(operational and callable(getattr(auth,'assign_broker',None))),
                            'blind_research': '/api/admin/gb-ai/blind-research' in desk_ai,
                            'profile_sharing':'available' if share_ready else 'schema_unavailable',
                            'notification_settings':'available' if notice_ready else 'schema_unavailable',
                            'android_delivery':'unverified_device', 'execution_eligible':False})
                    if path==PROFILE_PATH:
                        if not share_ready:return response({'error':'profile_sharing_unavailable'},503)
                        return response(await run_in_threadpool(auth.profile_sharing_state,token))
                    if not notice_ready:return response({'error':'notification_settings_unavailable'},503)
                    method=auth.notice_preferences if path==NOTIFICATION_PATH else auth.announcements
                    return response(await run_in_threadpool(method,token))
                if operational and path in get_ops:return response(await run_in_threadpool(getattr(auth,get_ops[path]),token))
                if admin_panel:
                    if path=='/api/admin/users':
                        return response(await run_in_threadpool(auth.admin_users,token,request.query_params.get('after','')))
                    if path=='/api/workspace/history':
                        return response(await run_in_threadpool(auth.history_imports,token))
                    if path=='/api/workspace/history/snapshot':
                        return response(await run_in_threadpool(auth.history_snapshot,token,request.query_params.get('source_id',''),request.query_params.get('category','')))
                    if path=='/api/workspace/imports':
                        return response(await run_in_threadpool(auth.imports,token))
                    if path=='/api/workspace/imports/snapshot':
                        return response(await run_in_threadpool(auth.import_snapshot,token,request.query_params.get('source_id','')))
                if path=='/api/workspace/notes' and private_workspace:
                    return response(await run_in_threadpool(auth.notes,token))
                return response(await run_in_threadpool(auth.me, token))
            if request.headers.get('origin') != origin:
                return response({'error':'same_origin_required'},403)
            if request.headers.get('content-type','').split(';')[0].strip().lower() != 'application/json':
                return response({'error':'json_required'},415)
            raw = bytearray()
            # Large bodies are restricted to the authenticated, bounded editors.
            body_limit=32768 if path=='/api/workspace/labs/projects/save' and operational and hasattr(auth,'save_lab_project') else MAX_BODY
            if path=='/api/workspace/labs/replay/reopen' and path in post_ops:
                await run_in_threadpool(auth.me,token)
                body_limit=32768
            if path==STRATEGY_SAVE and path in post_ops:
                await run_in_threadpool(auth.me,token)
                body_limit=132000
            if path=='/api/workspace/notifications/delivery/receipt' and path in post_ops:body_limit=18432
            if path in ('/api/workspace/labs/sheet','/api/workspace/labs/sheet/snapshot','/api/workspace/labs/sheet/xlsx/export') and path in post_ops:body_limit=16384
            if path in ('/api/workspace/labs/sheet/graph','/api/workspace/labs/sheet/graph/xlsx') and path in post_ops:body_limit=96000
            if path=='/api/workspace/labs/scenario/board' and path in post_ops:body_limit=32768
            if path in ('/api/workspace/labs/sheet/xlsx/import','/api/workspace/labs/sheet/xlsx/preview-workbook') and path in post_ops and operational:body_limit=44000
            if path=='/api/workspace/labs/attachments/create' and operational and hasattr(auth,'create_lab_attachment'):
                from gb_backend.database.lab_attachments import MAX_ENCODED
                body_limit=MAX_ENCODED+4096
            async for chunk in request.stream():
                if len(raw)+len(chunk)>body_limit:
                    return response({'error':'body_too_large'},413)
                raw.extend(chunk)
            body = json.loads(raw, object_pairs_hook=unique_json_object, parse_constant=reject_json_constant)
            if not isinstance(body, dict):
                raise ValueError('invalid body')
            if long_backtest_api is not None and path in LONG_PATHS:
                if not token:return response({'error':'authentication_required'},401)
                if not expected:return response({'error':'profile_session_changed'},409)
                try:
                    status,result=await run_in_threadpool(long_backtest_api.handle,auth,token,path,body)
                    return long_response(result,status)
                except Denied as exc:
                    mapped=job_error(exc.code)
                    if mapped is not None:return mapped
                    raise
            if long_backtest_api is not None and path=='/api/workspace/backtest/report':
                try:await run_in_threadpool(long_backtest_api.reject_legacy,auth,token,body)
                except Denied as exc:
                    mapped=job_error(exc.code)
                    if mapped is not None:return mapped
                    raise
            if path==QUANT_WARM and quant_test_build:
                return await warm_inputs(body,token,expected)
            if path == '/api/auth/login' and set(body)=={'username','password'}:
                raw_token = await run_in_threadpool(auth.login,body['username'],body['password'],request.client.host if request.client else 'unknown')
                user = await run_in_threadpool(auth.me,raw_token)
                res = response(user)
                res.set_cookie(COOKIE,raw_token,max_age=SESSION_TTL,path='/',secure=True,httponly=True,samesite='strict')
                return res
            if path == '/api/auth/signup' and set(body)=={'username','password','invite'}:
                return response(await run_in_threadpool(auth.signup,body['username'],body['password'],body['invite']),201)
            if path == '/api/admin/invites' and set(body)=={'username','role'}:
                invite = await run_in_threadpool(auth.invite,token,body['username'],body['role'])
                return response({'invite':invite},201)
            if path in ('/api/auth/logout','/api/auth/logout-all') and not body:
                await run_in_threadpool(auth.logout,token,path.endswith('logout-all'))
                res = response({'ok':True})
                res.delete_cookie(COOKIE,path='/',secure=True,httponly=True,samesite='strict')
                return res
            if broker_portfolio_enabled and path==broker_portfolio_path:
                if not token:return response({'error':'authentication_required'},401)
                ids=body.get('account_ids')
                if (set(body)!={'account_ids'} or not isinstance(ids,list) or not 1<=len(ids)<=6
                        or any(not isinstance(i,str) or len(i)!=36 for i in ids)):
                    return response({'error':'invalid_request'},400)
                canonical=[str(UUID(i)) for i in ids]
                if len(set(canonical))!=len(canonical):
                    return response({'error':'invalid_request'},400)
                # A report may contact multiple read-only adapters. Reject overload
                # before entering their owner-scoped DB check and bounded I/O.
                if broker_portfolio_slots.locked():return response({'error':'rate_limited'},429)
                async with broker_portfolio_slots:
                    report=await run_in_threadpool(auth.broker_portfolio,token,{'account_ids':canonical})
                return response(report)
            if chart_stream_enabled and path==chart_stream_path:
                if set(body)!={'id'}:return response({'error':'invalid_request'},400)
                # No waiting queue for expensive readers; fail closed.
                if stream_slots.locked():return response({'error':'rate_limited'},429)
                await stream_slots.acquire()
                try:
                    deadline=monotonic()+1.0
                    reader=await run_in_threadpool(auth.groww_chart_stream_reader,token,body)
                    first=await run_in_threadpool(reader)
                except BaseException:
                    stream_slots.release()
                    raise
                async def frames():
                    if monotonic()>=deadline:
                        yield '{"kind":"error"}\n'
                    else:
                        async for frame in chart_updates(reader,first,deadline):
                            if monotonic()>=deadline:break
                            yield frame

                class BoundedChartResponse(StreamingResponse):
                    async def __call__(self,scope,receive,send):
                        try:await super().__call__(scope,receive,send)
                        finally:stream_slots.release()
                return BoundedChartResponse(frames(),media_type='application/x-ndjson',
                    headers={'Cache-Control':'no-store','X-Content-Type-Options':'nosniff','X-Accel-Buffering':'no'})
            if path in PROFILE_COMMANDS or path in NOTICE_COMMANDS:
                me=await run_in_threadpool(auth.me,token)
                if path.startswith('/api/admin/') and me.get('role')!='owner':
                    raise Denied('forbidden')
                sharing=path in PROFILE_COMMANDS
                method,keys=(PROFILE_COMMANDS if sharing else NOTICE_COMMANDS)[path]
                if set(body)!=keys:return response({'error':'invalid_request'},400)
                if sharing:body=_sharing_body(method,body)
                if sharing and not share_ready:return response({'error':'profile_sharing_unavailable'},503)
                if not sharing and not notice_ready:return response({'error':'notification_settings_unavailable'},503)
                return response(await run_in_threadpool(getattr(auth,method),token,body))
            if path in desk_ai:
                return response(await run_in_threadpool(desk_ai_request,auth,token,desk_ai[path],body))
            if operational and path in post_ops:
                method,keys=post_ops[path]
                allowed=(set(body)==keys or (method=='configured_alert_create' and set(body) in (keys|{'timeframe'},{'name','run_id','operator','threshold','timeframe'}))
                         or (method=='save_holding' and set(body)==keys|{'id','revision'})
                         or (path==STRATEGY_SAVE and set(body)==keys|{'principal_uid'} and isinstance(body['principal_uid'],str) and len(body['principal_uid'])==36)
                         or (method=='gb_ai_command' and set(body)==keys|{'through_day'})
                         or (method=='lab_financial_history' and set(body) in (keys|{'through_day'},keys|{'include_reviewed_actions'},keys|{'through_day','include_reviewed_actions'}))
                         or (method in ('strategy_setup_scan','strategy_setup_export') and keys<=set(body)<=keys|{'context_start','spot_source'})
                         or (method in ('lab_sheet','lab_sheet_snapshot','lab_sheet_xlsx_export') and set(body)==keys|{'sheet_settings'})
                         or (method=='market_inspection' and set(body)==keys|{'index_source'})
                         or (method=='workspace_chart_research' and set(body)==keys|{'studies'})
                         or (method=='lab_project_package' and set(body)==keys|{'citation_selections'})
                         or (method=='backtest_saved_strategy' and keys<=set(body)<=keys|{'archive_end','archive_source'}|({'run_id'} if path=='/api/workspace/backtest/saved' else set())
                             and ('archive_end' not in body or isinstance(body['archive_end'],str))
                             and ('archive_source' not in body or body['archive_source'] in
                                  ('existing_archive','private_upstox','private_legacy')))
                         or (method=='workspace_calendar_chart_studies' and set(body)==keys|{'view'})
                         or (method=='lab_data' and keys<=set(body)<=keys|{'benchmark','book'} and body.get('kind')=='portfolio')
                         or (method=='groww_snapshot' and set(body)==keys|{'valuation_exchange'})
                         or (method=='preview_order' and keys<=set(body)<=keys|{'protection','asset_kind'})
                         or (method=='save_safety_policy' and set(body)==keys|{'max_account_gross','max_daily_loss','daily_cost_reserve','max_spread_bps'})
                         or (method=='paper_feed_probe' and keys<=set(body)<=keys|{'source_role','route_override'}))
                if not allowed:return response({'error':'invalid_request'},400)
                if path==QUANT_BROKER_ENROLL:
                    if not expected:return response({'error':'profile_session_changed'},409)
                    now=monotonic()
                    for nid,stamp in tuple(enroll_budget.items()):
                        if now-stamp>=45:del enroll_budget[nid]
                    if expected in enroll_budget or len(enroll_budget)>=256 or enroll_slots.locked():
                        return response({'error':'rate_limited'},429)
                    enroll_budget[expected]=now
                    async with enroll_slots:
                        return response(await run_in_threadpool(auth.enroll_my_broker,token,body),201)
                if path=='/api/workspace/backtest/coverage':
                    return response(await run_in_threadpool(auth.backtest_saved_strategy,token,body,coverage_only=True))
                return response(await run_in_threadpool(getattr(auth,method),token,body))
            if admin_panel and path=='/api/admin/reactivate' and set(body)=={'username'}:
                return response(await run_in_threadpool(auth.reactivate,token,body['username']))
            if private_workspace:
                if path=='/api/admin/deactivate' and set(body)=={'username'}:
                    return response(await run_in_threadpool(auth.deactivate,token,body['username']))
                if path=='/api/workspace/notes' and set(body)=={'text'}:
                    return response(await run_in_threadpool(auth.add_note,token,body['text']),201)
                if path=='/api/workspace/notes/delete' and set(body)=={'id'}:
                    return response(await run_in_threadpool(auth.delete_note,token,body['id']))
            return response({'error':'invalid_request'},400)
        except Denied as exc:
            code = exc.code
            if code in ('invalid_token','authentication_required','invalid_credentials'):
                return response({'error':'authentication_required'},401)
            return response({'error':code},429 if code=='rate_limited' else 403 if code=='forbidden' else 404 if code=='not_found' else 400)
        except (ValueError,TypeError,RecursionError):
            return response({'error':'invalid_request'},400)
        except Exception:
            return response({'error':'identity_service_unavailable'},503)

    async def quant_browser_test(request):
        if request.url.scheme!="https" or request.headers.get("host")!=parsed.netloc:
            return response({'error':'https_required'},403)
        from .desk.quant_lab_shell import quant_lab_preview_document
        from .desk.routes import SECURITY_HEADERS
        doc,policy=await run_in_threadpool(quant_lab_preview_document,True) if long_backtest_api is not None else await run_in_threadpool(quant_lab_preview_document)
        return HTMLResponse(doc,headers={**SECURITY_HEADERS,"Content-Security-Policy":policy,
                                         "X-Robots-Tag":"noindex, nofollow"})

    routes = [Route('/api/auth/me',dispatch,methods=['GET'])]
    if quant_test_build:
        routes.extend([Route('/quant-lab',quant_browser_test,methods=['GET']),
                       Route(QUANT_WARM,dispatch,methods=['POST']),Route(QUANT_WARM_HEALTH,dispatch,methods=['GET'])])
    routes += [Route(p,dispatch,methods=['GET']) for p in feature_get]
    routes += [Route(p,dispatch,methods=['POST']) for p in (*PROFILE_COMMANDS,*NOTICE_COMMANDS)]
    routes += [Route(p,dispatch,methods=['POST']) for p in ('/api/auth/login','/api/auth/signup','/api/auth/logout','/api/auth/logout-all','/api/admin/invites')]
    if private_workspace:
        routes.extend([Route('/api/workspace/notes',dispatch,methods=['GET','POST']),Route('/api/workspace/notes/delete',dispatch,methods=['POST']),Route('/api/admin/deactivate',dispatch,methods=['POST'])])
    if admin_panel:
        from pg_admin_panel import panel_routes
        routes.extend([Route('/api/admin/users',dispatch,methods=['GET']),Route('/api/admin/reactivate',dispatch,methods=['POST']),
                       Route('/api/workspace/imports',dispatch,methods=['GET']),Route('/api/workspace/imports/snapshot',dispatch,methods=['GET'])])
        routes.extend([Route('/api/workspace/history',dispatch,methods=['GET']),Route('/api/workspace/history/snapshot',dispatch,methods=['GET'])])
        if operational:
            routes.extend(Route(p,dispatch,methods=['GET']) for p in (QUANT_STARTUP,QUANT_MARKET,intake_status_path,PRIVATE_DATES_PATH))
            routes.extend(Route(p,dispatch,methods=['GET']) for p in get_ops)
            routes.extend(Route(p,dispatch,methods=['POST']) for p in (*post_ops,*desk_ai))
            if long_backtest_api is not None:routes.extend(Route(p,dispatch,methods=['POST']) for p in sorted(LONG_PATHS))
            if chart_stream_enabled:routes.append(Route(chart_stream_path,dispatch,methods=['POST']))
            if broker_portfolio_enabled:routes.append(Route(broker_portfolio_path,dispatch,methods=['POST']))
        routes.extend(panel_routes(origin))
    if quant_test_build and callable(getattr(auth,"_enroll_hosted_upstox",None)):
        import requests
        from .upstox_oauth_routes import routes as hosted_routes
        routes.extend(hosted_routes(auth,origin,getattr(auth,"upstox_hosted_oauth",None),requests.Session))
    return Starlette(routes=routes,debug=False,lifespan=lifespan)


def app_factory():
    return create_app(Path(os.environ.get('GB_AUTH_DB', DEFAULT_DB)),os.environ['GB_AUTH_ORIGIN'])
