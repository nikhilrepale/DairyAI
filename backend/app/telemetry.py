"""Optional, bounded OTLP exporters. Only explicitly selected safe fields leave the app."""
import os
import logging
import time
from .request_metrics import current_sql
from .observability import RELEASE
from opentelemetry import trace

class Telemetry:
    def __init__(self):
        self.enabled = False

    def start(self):
        if self.enabled or not os.getenv('OTEL_EXPORTER_OTLP_ENDPOINT') or not os.getenv('OTEL_EXPORTER_OTLP_HEADERS'):
            return
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.metrics import MeterProvider
        from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor
        from opentelemetry.sdk.trace.sampling import ParentBased, TraceIdRatioBased
        from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
        from opentelemetry.sdk._logs import LoggerProvider, LoggingHandler
        from opentelemetry.sdk._logs.export import BatchLogRecordProcessor
        from opentelemetry.exporter.otlp.proto.http._log_exporter import OTLPLogExporter
        resource = Resource.create({'service.name': os.getenv('OTEL_SERVICE_NAME', 'dairyai-backend'), 'service.version': RELEASE})
        self.providers = []
        try:
            self.metrics = MeterProvider(resource=resource, metric_readers=[PeriodicExportingMetricReader(OTLPMetricExporter(timeout=5))])
            self.providers.append(self.metrics)
            meter = self.metrics.get_meter('dairyai')
            self.requests = meter.create_counter('dairyai.api.requests')
            self.duration = meter.create_histogram('dairyai.api.duration', unit='ms', explicit_bucket_boundaries_advisory=[5,10,25,50,100,200,300,500,750,1000,1500,2000,2500,3000,3500,4000,5000,10000,30000])
            self.db_duration = meter.create_histogram('dairyai.db.duration', unit='ms', explicit_bucket_boundaries_advisory=[1,2,5,10,20,50,100,200,500,1000,5000])
            self.sql_count = meter.create_histogram('dairyai.api.sql.count', explicit_bucket_boundaries_advisory=[0,1,2,5,10,20,50,100,250,500,1000])
            self.sql_selects = meter.create_histogram('dairyai.api.sql.selects', explicit_bucket_boundaries_advisory=[0,1,2,5,10,20,50,100,250,500,1000])
            self.sql_time = meter.create_histogram('dairyai.api.sql.duration', unit='ms', explicit_bucket_boundaries_advisory=[1,5,10,25,50,100,250,500,1000,5000,30000])
            latency_buckets = [1,5,10,25,50,100,250,500,1000,1500,2000,2500,3000,3500,4000,5000,10000]
            self.admission_wait = meter.create_histogram('dairyai.api.admission.wait', unit='ms', explicit_bucket_boundaries_advisory=latency_buckets)
            self.admission_rejections = meter.create_counter('dairyai.api.admission.rejections')
            for kind in ('read','write','sync','report'):
                for reason in ('queue_full','wait_timeout','busy'):
                    self.admission_rejections.add(0, {'kind':kind,'reason':reason})
            self.admission_rejections.add(0, {'kind':'sync','reason':'tenant_queue_full'})
            self.request_phases = {name: meter.create_histogram('dairyai.api.phase.'+name, unit='ms', explicit_bucket_boundaries_advisory=latency_buckets)
                                   for name in ('hold','hold_max','commit','rollback','close','response_start','password_verify')}
            self.request_pool_time = meter.create_histogram('dairyai.api.pool.acquire', unit='ms', explicit_bucket_boundaries_advisory=latency_buckets)
            self.pool_acquisition = meter.create_histogram('dairyai.db.pool.acquire', unit='ms', explicit_bucket_boundaries_advisory=latency_buckets)
            self.pool_hold = meter.create_histogram('dairyai.db.pool.hold', unit='ms', explicit_bucket_boundaries_advisory=latency_buckets)
            self.pool_occupancy = meter.create_histogram('dairyai.db.pool.occupancy', explicit_bucket_boundaries_advisory=[0,1,2,3,4,5,8,10,20,50])
            from opentelemetry.metrics import Observation
            from .database import engine
            def admission_snapshot(index):
                gate = getattr(self, 'admission_gate', None)
                if gate is None:
                    return []
                return [Observation(value, {'kind': kind}) for kind,value in gate.snapshot()[index].items()]
            meter.create_observable_gauge('dairyai.api.admission.active', callbacks=[lambda _: admission_snapshot(0)])
            meter.create_observable_gauge('dairyai.api.admission.waiting', callbacks=[lambda _: admission_snapshot(1)])
            def rss(_):
                try:
                    with open('/proc/self/statm') as f:
                        return [Observation(int(f.read().split()[1])*os.sysconf('SC_PAGE_SIZE'))]
                except (OSError, ValueError, IndexError):
                    return []
            meter.create_observable_gauge('dairyai.process.rss', callbacks=[rss], unit='By')
            meter.create_observable_counter('dairyai.process.cpu', callbacks=[lambda _: [Observation(time.process_time())]], unit='s')
            def checked_out(_):
                method = getattr(engine.pool, 'checkedout', None)
                return [Observation(method())] if method else []
            meter.create_observable_gauge('dairyai.db.pool.checkedout', callbacks=[checked_out])
            def capacity(_):
                method = getattr(engine.pool, 'size', None)
                return [Observation(method())] if method else []
            meter.create_observable_gauge('dairyai.db.pool.capacity', callbacks=[capacity])
            self.db_errors = meter.create_counter('dairyai.db.errors')
            self.sync_entries = meter.create_counter('dairyai.sync.entries')
            self.sync_disposition = meter.create_counter('dairyai.sync.disposition')
            for result in ('confirmed','review'):
                self.sync_entries.add(0, {'result':result})
            for result in ('inserted','corrected','replayed'):
                self.sync_disposition.add(0, {'result':result})
            self.sync_batches = meter.create_counter('dairyai.sync.batches')
            self.queue_metrics = {name: meter.create_histogram('dairyai.sync.queue.'+name) for name in ('pending','oldest_age_seconds','retries','failed','drain_seconds')}
            self.traces = TracerProvider(resource=resource, sampler=ParentBased(TraceIdRatioBased(float(os.getenv('OTEL_TRACES_SAMPLER_ARG','0.05')))))
            self.providers.append(self.traces)
            self.traces.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(timeout=5), max_queue_size=512, max_export_batch_size=128))
            self.tracer = self.traces.get_tracer('dairyai')
            self.logs = LoggerProvider(resource=resource)
            self.providers.append(self.logs)
            self.logs.add_log_record_processor(BatchLogRecordProcessor(OTLPLogExporter(timeout=5), max_queue_size=512, max_export_batch_size=128))
            self.handler = LoggingHandler(logger_provider=self.logs)
            from .observability import _log
            _log.addHandler(self.handler)
            self.enabled = True
        except Exception:
            self.stop()
            logging.getLogger('dairyai.telemetry').warning('OTLP initialization failed; local logging remains available')

    def stop(self):
        self.enabled = False
        from .observability import _log
        if hasattr(self, 'handler'):
            _log.removeHandler(self.handler)
        for provider in getattr(self, 'providers', []):
            try: provider.shutdown()
            except Exception: pass
        self.providers = []

    def record_sync(self, total, confirmed, queue_metrics=None, dispositions=None):
        if self.enabled:
            self.sync_entries.add(confirmed, {'result': 'confirmed'})
            self.sync_entries.add(total-confirmed, {'result': 'review'})
            self.sync_batches.add(1, {'result': 'complete' if total == confirmed else 'partial'})
            for name, count in (dispositions or {}).items():
                self.sync_disposition.add(count, {'result': name})
            if queue_metrics is not None:
                for name, value in queue_metrics.model_dump().items():
                    self.queue_metrics[name].record(value)

    def record(self, method, route, status, elapsed):
        if self.enabled:
            attrs = {'http.request.method': method, 'http.route': route, 'http.response.status_code': status}
            self.requests.add(1, attrs)
            self.duration.record(elapsed, attrs)
            stats = current_sql.get()
            if stats is not None:
                self.sql_count.record(stats.count, attrs)
                self.sql_selects.record(stats.selects, attrs)
                self.sql_time.record(stats.milliseconds, attrs)
                for name, value in [('hold',stats.pool_hold_ms),('hold_max',stats.pool_hold_max_ms),
                                    ('commit',stats.commit_ms),('rollback',stats.rollback_ms),('password_verify',stats.password_verify_ms),
                                    ('close',stats.session_close_ms),('response_start',stats.response_start_ms)]:
                    if value > 0:
                        self.request_phases[name].record(value, {'http.route':route})
                if stats.admission_kind:
                    self.admission_wait.record(stats.admission_ms, {**attrs, 'kind': stats.admission_kind})
                if stats.pool_acquisitions:
                    self.request_pool_time.record(stats.pool_acquire_ms, attrs)
                if stats.rejection_reason:
                    self.admission_rejections.add(1, {'reason': stats.rejection_reason, 'kind': stats.admission_kind or 'other'})

telemetry = Telemetry()

def install_database_metrics(engine):
    from sqlalchemy import event
    @event.listens_for(engine, 'checkout')
    def checkout(_connection, record, _proxy):
        record.record_info['dairyai_checkout'] = (time.perf_counter(), current_sql.get())
        checkedout = getattr(engine.pool, 'checkedout', None)
        if telemetry.enabled and checkedout:
            telemetry.pool_occupancy.record(checkedout())

    @event.listens_for(engine, 'checkin')
    def checkin(_connection, record):
        started = record.record_info.pop('dairyai_checkout', None)
        if started is not None:
            when, stats = started
            elapsed = (time.perf_counter()-when)*1000
            if stats is not None:
                stats.pool_hold_ms += elapsed
                stats.pool_hold_max_ms = max(stats.pool_hold_max_ms, elapsed)
            if telemetry.enabled:
                telemetry.pool_hold.record(elapsed)

    @event.listens_for(engine, 'before_cursor_execute')
    def before(conn, cursor, statement, parameters, context, executemany):
        context._dairyai_started = time.perf_counter()
        stats = current_sql.get()
        if stats is not None:
            stats.count += 1
            if statement.lstrip().upper().startswith(('SELECT', 'WITH')):
                stats.selects += 1
    @event.listens_for(engine, 'after_cursor_execute')
    def after(conn, cursor, statement, parameters, context, executemany):
        elapsed = (time.perf_counter()-context._dairyai_started)*1000
        stats = current_sql.get()
        if stats is not None:
            stats.milliseconds += elapsed
        if telemetry.enabled:
            telemetry.db_duration.record(elapsed)
    @event.listens_for(engine, 'handle_error')
    def error(context):
        stats = current_sql.get()
        started = getattr(context.execution_context, '_dairyai_started', None)
        if stats is not None and started is not None:
            stats.milliseconds += (time.perf_counter()-started)*1000
        if telemetry.enabled:
            telemetry.db_errors.add(1)
