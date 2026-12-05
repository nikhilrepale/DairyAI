"""Optional, bounded OTLP exporters. Only explicitly selected safe fields leave the app."""
import os
import logging
import time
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
        resource = Resource.create({'service.name': os.getenv('OTEL_SERVICE_NAME', 'dairyai-backend'), 'service.version': '390'})
        self.providers = []
        try:
            self.metrics = MeterProvider(resource=resource, metric_readers=[PeriodicExportingMetricReader(OTLPMetricExporter(timeout=5))])
            self.providers.append(self.metrics)
            meter = self.metrics.get_meter('dairyai')
            self.requests = meter.create_counter('dairyai.api.requests')
            self.duration = meter.create_histogram('dairyai.api.duration', unit='ms', explicit_bucket_boundaries_advisory=[5,10,25,50,100,200,300,500,750,1000,2000,5000,10000,30000])
            self.db_duration = meter.create_histogram('dairyai.db.duration', unit='ms')
            self.db_errors = meter.create_counter('dairyai.db.errors')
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

    def record(self, method, route, status, elapsed):
        if self.enabled:
            attrs = {'http.request.method': method, 'http.route': route, 'http.response.status_code': status}
            self.requests.add(1, attrs)
            self.duration.record(elapsed, attrs)

telemetry = Telemetry()

def install_database_metrics(engine):
    from sqlalchemy import event
    @event.listens_for(engine, 'before_cursor_execute')
    def before(conn, cursor, statement, parameters, context, executemany):
        context._dairyai_started = time.perf_counter()
    @event.listens_for(engine, 'after_cursor_execute')
    def after(conn, cursor, statement, parameters, context, executemany):
        if telemetry.enabled:
            telemetry.db_duration.record((time.perf_counter()-context._dairyai_started)*1000)
    @event.listens_for(engine, 'handle_error')
    def error(context):
        if telemetry.enabled:
            telemetry.db_errors.add(1)
