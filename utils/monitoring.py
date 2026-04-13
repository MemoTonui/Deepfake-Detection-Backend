from flask import request
from prometheus_client import Counter, Histogram
from functools import wraps
import time

# Metrics setup
REQUEST_COUNT = Counter(
    'court_requests_total',
    'Total API requests count',
    ['endpoint', 'method', 'status']
)

REQUEST_LATENCY = Histogram(
    'court_request_latency_seconds',
    'API request latency in seconds',
    ['endpoint']
)

def track_requests(f):
    """Decorator to track API requests and latency"""
    @wraps(f)
    def wrapper(*args, **kwargs):
        start_time = time.time()
        endpoint = request.endpoint
        method = request.method
        
        try:
            response = f(*args, **kwargs)
            status_code = response[1] if isinstance(response, tuple) else 200
            REQUEST_COUNT.labels(endpoint, method, status_code).inc()
            REQUEST_LATENCY.labels(endpoint).observe(time.time() - start_time)
            return response
        except Exception as e:
            status_code = getattr(e, 'code', 500)
            REQUEST_COUNT.labels(endpoint, method, status_code).inc()
            REQUEST_LATENCY.labels(endpoint).observe(time.time() - start_time)
            raise
    
    return wrapper